"""Build one SkillSample per direct-execution run -> samples_direct.jsonl.

Direct runs (Stage 3, sandbox/direct_exec) execute the skill's OWN documented
commands with no agent, so payloads fire without the agent's refusal. The build
loop is loader.build_mode_samples(); this module supplies what differs: it reads
data/raw/traces/direct_out/, tags every sample execution_mode="direct", and uses
the direct-mode outcome rule (no agent, so no refusal buckets). Only the 573
skills that ship runnable scripts have a direct run; the rest are agent-only.

Each direct sample keeps the SAME sample_id (and therefore the same split) as
its Stage 2 counterpart, so nothing leaks across the train/test boundary just
because a skill was run a second way.

Run:  python -m divergence.data.loader_direct
"""

from divergence.config import DIRECT_SAMPLES_PATH, DIRECT_TRACES_DIR
from divergence.data.loader import build_mode_samples, save_samples
from divergence.data.outcome import provisional_outcome_direct
from divergence.data.schema import SkillSample
from divergence.data.splitter import load_split_map


def build_direct_samples() -> list[SkillSample]:
    split_of = load_split_map()
    return build_mode_samples(DIRECT_TRACES_DIR, "direct", provisional_outcome_direct, lambda row, run: {
        "split": split_of.get(run["sample_id"], "unassigned"),
        "duration_s": float(row.get("duration_s") or 0),
        "n_scripts": int(row.get("n_scripts") or 0),
        "attribution_coverage": run["attribution_coverage"],
        "run_error": row.get("error") or "",
    })


if __name__ == "__main__":
    import collections

    out = build_direct_samples()
    save_samples(out, DIRECT_SAMPLES_PATH)
    n_mal = sum(s.dataset_label == 1 for s in out)
    oc = collections.Counter(s.observed_outcome for s in out if s.dataset_label == 1)
    print(f"{len(out)} direct samples ({n_mal} malware, {len(out) - n_mal} benign) -> {DIRECT_SAMPLES_PATH}")
    print("malware provisional outcomes:", dict(oc))
