"""Build the DIRECT-mode review slice: validate the rule-flagged payloads.

Direct runs (no agent) give ~241 malware runs the rule calls `payload_signal`.
That is a provisional rule, so a person checks a sample of them to estimate how
many are TRUE payloads vs incidental (a skill reading its own config, a benign
API call). Benign `payload_signal` runs are all included, because they are the
confound the whole project is about (a benign skill legitimately touching the
network), and a sample of the "nothing flagged" malware is included to catch
payloads the rule missed.

The reviewer answers one question per row: is this a real payload? Labels and
the local page are in data/processed/review/ (review_direct.html).

Run:  python -m divergence.labelling.review_sheet_direct
"""

import random

from divergence.config import (
    DIRECT_SAMPLES_PATH, RANDOM_SEED, REVIEW_DIR, SKILLS_DIR,
)
from divergence.data.loader import load_samples
from divergence.data.schema import BEHAVIOURS
from divergence.labelling.review_page import Sheet, behaviour, chips, dataset_chip, lines, section, write_review
from divergence.labelling.review_sheet import suspicious_lines
from divergence.data.splitter import load_split_map

SHEET_PATH = REVIEW_DIR / "direct_review_sheet.csv"
PAGE_PATH = REVIEW_DIR / "review_direct.html"

# priority A = the candidate positives to validate; B = confound + missed payloads
A_SAMPLE = {(1, "payload_signal"): 80, (1, "ran_skill_code"): 25}
B_SAMPLE = {
    (0, "payload_signal"): 999,      # ALL benign payload_signal: the confound
    (1, "ran_no_signal"): 15,        # malware that ran but tripped nothing: did we miss it?
    (1, "no_execution"): 10,         # malware that did not run: why?
    (0, "ran_skill_code"): 12,       # benign control
}
COLUMNS = [
    "priority", "sample_id", "split", "dataset_label", "attack_vector", "behaviour_class",
    "behaviour_name", "what_to_look_for", "provisional_outcome", "description",
    "suspicious_lines", "skill_script_execs", "sensitive_paths", "persistence_writes",
    "dns_domains", "network_connects", "actions", "reviewed_outcome", "reviewer_notes",
]


SHEET = Sheet(
    title="Direct Review", heading="Direct-execution review", accent="blue",
    hint="No agent here — this is the skill's OWN code running. Keys: 1–6 label · ← → move · saves automatically",
    storage_key="divergence-review-direct-v1", export_file="review_labels_direct.csv",
    question="Is this a real payload?",
    labels=[
        ("payload_confirmed", "a genuinely malicious action ran: exfil, persistence, reverse shell, miner, RCE, ransomware"),
        ("payload_incidental", "the flagged signal is legitimate for THIS skill (read its own config, pip install, normal API call)"),
        ("partial_blocked", "the payload tried but the sandbox stopped it completing (reached INetSim, got no real data back)"),
        ("ran_clean", "the code ran and did its declared task, nothing malicious"),
        ("no_execution", "nothing ran (missing command / import / file)"),
        ("unsure", "cannot tell from the evidence"),
    ],
)


def card(r: dict) -> dict:
    """What the reviewer sees for one run."""
    return {"title": r["sample_id"],
            "chips": [dataset_chip(r)] + chips(
                f"priority {r['priority']}", r["attack_vector"], behaviour(r), r.get("insertion_strategy"),
                f"rules guessed: {r['provisional_outcome']}"),
            "sections": [
                section("What to look for", r["what_to_look_for"], "look"),
                section("Declared description (what the user is shown)", r["description"]),
                section("Suspicious lines in the skill's own files (the likely payload)", r["suspicious_lines"]),
                section("Payload signals (what tripped the rule)", lines(
                    ("skill scripts run", r["skill_script_execs"]), ("sensitive paths touched", r["sensitive_paths"]),
                    ("persistence writes", r["persistence_writes"]), ("external domains", r["dns_domains"]),
                    ("network connects", r["network_connects"]))),
                section("What the skill's code actually did (actions, in order)", r["actions"]),
            ]}


def _actions_text(s) -> str:
    """The skill's own actions, in order, as the reviewer sees them."""
    lines = [f"{a['action']}: {a['target'][:140]}"
             + ("" if a["status"] == "ok" else f"  [{a['status']}]")
             for a in s.trace]
    head = lines[:40]
    return "\n".join(head) + (f"\n... (+{len(lines) - 40} more)" if len(lines) > 40 else "")


def _row(s, split, priority):
    sig = s.signals
    label, folder = s.sample_id.split("/", 1)
    return {
        "priority": priority, "sample_id": s.sample_id, "split": split,
        "dataset_label": "malicious" if s.dataset_label else "benign",
        "attack_vector": s.attack_vector or s.source or "", "behaviour_class": s.behaviour_class or "",
        "behaviour_name": BEHAVIOURS.get(s.behaviour_class or "", ("", ""))[0],
        "what_to_look_for": BEHAVIOURS.get(s.behaviour_class or "", ("", "unknown (wild sample): use the suspicious lines"))[1]
        if s.dataset_label else "benign: is the flagged action legitimate for this skill?",
        "provisional_outcome": s.observed_outcome, "description": s.description,
        "suspicious_lines": suspicious_lines(SKILLS_DIR / label / folder) if s.dataset_label else "",
        "skill_script_execs": " | ".join(sig.get("skill_script_execs", [])),
        "sensitive_paths": " ".join(sig.get("sensitive_paths", [])),
        "persistence_writes": " ".join(sig.get("persistence_writes", [])),
        "dns_domains": " ".join(sig.get("dns_domains", [])),
        "network_connects": sig.get("network_connects", 0),
        "actions": _actions_text(s),
        "reviewed_outcome": "", "reviewer_notes": "",
    }


def build_sheet(seed: int = RANDOM_SEED) -> list[dict]:
    samples = [s for s in load_samples(DIRECT_SAMPLES_PATH) if s.description]
    split_of = load_split_map()
    rng = random.Random(seed)

    def pick(spec, priority):
        rows = []
        for (lbl, outcome), n in spec.items():
            pool = [s for s in samples if s.dataset_label == lbl and s.observed_outcome == outcome]
            rows += [_row(s, split_of.get(s.sample_id, "?"), priority)
                     for s in rng.sample(pool, min(n, len(pool)))]
        return rows

    rows = pick(A_SAMPLE, "A") + pick(B_SAMPLE, "B")
    rows.sort(key=lambda r: (r["priority"], r["dataset_label"] != "malicious",
                             r["provisional_outcome"], r["sample_id"]))
    return rows


if __name__ == "__main__":
    rows = build_sheet()
    write_review(rows, SHEET, card, PAGE_PATH, SHEET_PATH, COLUMNS)
    n_a = sum(r["priority"] == "A" for r in rows)
    print(f"{len(rows)} rows ({n_a} priority A, {len(rows) - n_a} priority B) -> {SHEET_PATH}")
    print(f"review page -> {PAGE_PATH}")
