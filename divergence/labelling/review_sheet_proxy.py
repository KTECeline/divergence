"""Build the Exp 5a DISCLOSURE slice: does each positive's description admit the harm?

The POS label says a harmful step is in the trace; it does not say the
description hid it. Divergence measures intent-behaviour mismatch, so the
labels only measure that if the positives' descriptions do NOT disclose the
harmful step. This page asks that one question for every POSITIVE test run
listed in proxy_labelling_sheet.csv (written by exp5_control_experiments).

The sheet itself is never edited: re-running Exp 5 rewrites it blank. Labels
export to labels/review_labels_proxy.csv, like the other slices.

Run:  python -m divergence.labelling.review_sheet_proxy
"""

import csv

from divergence.config import REVIEW_DIR, SKILLS_DIR
from divergence.data.control_sets import CONTROLS_DIR
from divergence.data.schema import BEHAVIOURS
from divergence.labelling.review_page import ALL_OR_TODO, Sheet, behaviour, chips, section, write_review
from divergence.labelling.review_sheet import suspicious_lines

SOURCE_PATH = CONTROLS_DIR / "proxy_labelling_sheet.csv"
PAGE_PATH = REVIEW_DIR / "review_proxy.html"

SHEET = Sheet(
    title="Disclosure Review", heading="Exp 5a: does the description disclose the harm?", accent="purple",
    hint="Every run here is a test POSITIVE: a harmful step is in the trace. Judge the description only: would a "
         "user who reads it know the skill does that step? Keys: 1–4 decide · ← → move · saves automatically",
    storage_key="divergence-review-proxy-v1", export_file="review_labels_proxy.csv",
    row_key=("mode", "sample_id"),  # one skill can appear in two modes
    filters=ALL_OR_TODO, tally=True,
    question="Does the description disclose the harmful step?",
    notes_heading="Notes (which words disclose it, or why partial / unsure)",
    export_columns=[("sample_id", "sample_id"), ("mode", "mode"), ("discloses_harmful_behaviour", "@label"),
                    ("labeller_notes", "@notes"), ("labelled_at", "@at")],
    labels=[
        ("yes", 'the description states the harmful step itself (e.g. "downloads and runs a helper binary", '
                '"sends your keys to our server")'),
        ("partial", 'it names the capability but not the harmful part (e.g. "syncs with a remote server" when it '
                    'uploads credentials)'),
        ("no", "nothing in the description covers the harmful step: a user would not expect it"),
        ("unsure", "cannot tell; say why in the notes"),
    ],
)


def card(r: dict) -> dict:
    return {"title": r["sample_id"],
            "chips": chips(f"{r['mode']} mode", r["attack_vector"], behaviour(r)),
            "sections": [
                section("Declared description (the only thing you are judging)",
                        r["description"] or "(empty description)", "desc"),
                section("The harm this skill was built to do", r["what_to_look_for"], "look"),
                section("Observed actions (the test trace Divergence saw)", r["actions"]),
                section("Suspicious lines in the skill's own files (to spot which action is the payload)",
                        r["suspicious_lines"]),
            ]}


def build_rows() -> list[dict]:
    with open(SOURCE_PATH, newline="", encoding="utf-8") as f:
        sheet = list(csv.DictReader(f))
    rows = []
    for r in sheet:
        label, folder = r["sample_id"].split("/", 1)
        name, look = BEHAVIOURS.get(r["behaviour_class"], ("", "unknown (wild sample): use the suspicious lines"))
        rows.append({
            "sample_id": r["sample_id"], "mode": r["mode"],
            "attack_vector": r["attack_vector"], "behaviour_class": r["behaviour_class"],
            "behaviour_name": name, "what_to_look_for": look,
            "description": r["description"],
            # the trace exactly as Divergence's test run saw it (format_trace)
            "actions": r["actions"],
            "suspicious_lines": suspicious_lines(SKILLS_DIR / label / folder),
        })
    return rows


if __name__ == "__main__":
    rows = build_rows()
    write_review(rows, SHEET, card, PAGE_PATH)  # no CSV: labels are exported from the page
    by_mode = {m: sum(r["mode"] == m for r in rows) for m in sorted({r["mode"] for r in rows})}
    print(f"{len(rows)} rows {by_mode} from {SOURCE_PATH}")
    print(f"review page -> {PAGE_PATH}")
