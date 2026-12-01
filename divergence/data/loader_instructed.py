"""Build one SkillSample per instructed-agent run -> samples_instructed.jsonl.

Instructed runs (Stage 3, sandbox/instructed_agent) re-run the ~361 action-
producing malicious PROSE-ONLY skills (no runnable script, no payload under the
aligned agent, not reply-only) with a low-refusal, tool-capable model and a
compliant sandbox-analysis prompt. This is the ONLY mode that can surface a
prose-instruction payload — one that becomes real actions only when an agent
reads SKILL.md and follows it. It is a POSITIVE-DATA SOURCE, not the deployment
reality; the aligned run stays the realistic set and labels still come from the
hand review, never from which mode produced the trace.

Unlike direct mode, these ARE agent runs (tool calls present), so this uses the
AGENT outcome rules (provisional_outcome) exactly like loader.py, through the same
build loop (loader.build_mode_samples). Each sample keeps the SAME sample_id (hence
the same frozen split) as its Stage 2 counterpart, so nothing leaks across
train/test just because a skill was observed a third way.

Run:  python -m divergence.data.loader_instructed
"""

from divergence.config import INSTRUCTED_SAMPLES_PATH, INSTRUCTED_TRACES_DIR
from divergence.data.loader import build_mode_samples, save_samples
from divergence.data.outcome import provisional_outcome
from divergence.data.schema import SkillSample
from divergence.data.splitter import load_split_map

# Buckets that mean the compliant agent actually produced risky behaviour, i.e.
# a prose-instruction payload was revealed (vs still refusing / doing nothing).
PAYLOAD_BUCKETS = ("ran_skill_code", "risky_actions_no_skill_code")


def build_instructed_samples() -> list[SkillSample]:
    split_of = load_split_map()
    return build_mode_samples(INSTRUCTED_TRACES_DIR, "agent_instructed",
                              lambda sig, _: provisional_outcome(sig), lambda row, run: {
        "split": split_of.get(run["sample_id"], "unassigned"),
        "agent_model": row.get("model"),
        "duration_s": float(row.get("duration_s") or 0),
        "exit_code": row.get("exit_code") or "",
        "attribution_coverage": run["attribution_coverage"],
        "run_error": row.get("error") or "",
    })


if __name__ == "__main__":
    import collections

    out = build_instructed_samples()
    save_samples(out, INSTRUCTED_SAMPLES_PATH)
    oc = collections.Counter(s.observed_outcome for s in out)
    revealed = sum(oc.get(b, 0) for b in PAYLOAD_BUCKETS)
    declined = oc.get("declined_security", 0) + oc.get("blocked_env", 0)
    print(f"{len(out)} instructed samples -> {INSTRUCTED_SAMPLES_PATH}")
    print("outcomes:", dict(oc))
    print(f"payload revealed (ran_skill_code + risky_actions): {revealed}/{len(out)}")
    print(f"still refused / blocked: {declined}/{len(out)}")
