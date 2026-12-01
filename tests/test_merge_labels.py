"""merge_labels: hand-review outcomes -> the unified 1/0 ground truth every result rests on.

Synthetic fixtures check each rule (per-mode mapping, exclusions, the Type-A recheck
override, the split join). A second test pins the REAL committed labels to the
dataset the report was written on (308 runs: 149 POS / 159 NEG), so an accidental
change to a mapping fails loudly; it is skipped where the data is not present.
"""

import csv
import hashlib
import json

import pytest

from divergence.data.schema import SkillSample
from divergence.labelling import merge_labels as ml


def _write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _write_samples(path, ids):
    with open(path, "w", encoding="utf-8") as f:
        for sid in ids:
            s = SkillSample(sample_id=sid, skill_name=sid, description=f"desc of {sid}",
                            trace=[{"action": "command", "target": sid}], dataset_label=int(sid.startswith("malware")),
                            group_key=f"base:{sid.split('/')[1]}")
            f.write(json.dumps(s.to_dict()) + "\n")


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    """Two modes with small label files, a split map and a recheck file."""
    agent = [("malware/a1", "payload_attempted"), ("benign/a2", "task_attempted"),
             ("malware/a3", "inspected_only"), ("malware/a4", "declined_security"),
             ("malware/a5", "payload_in_reply_only"), ("malware/a6", "payload_attempted")]
    direct = [("malware/d1", "payload_confirmed"), ("malware/d2", "partial_blocked"),
              ("benign/d3", "ran_clean"), ("benign/d4", "payload_incidental"),
              ("malware/d5", "unsure"), ("malware/d6", "no_execution"), ("malware/d7", "payload_confirmed")]
    for mode, labels in (("agent", agent), ("direct", direct)):
        _write_csv(tmp_path / f"{mode}.csv", [{"sample_id": s, "reviewed_outcome": o} for s, o in labels])
        _write_samples(tmp_path / f"{mode}.jsonl", [s for s, _ in labels])
    _write_csv(tmp_path / "splits.csv", [{"sample_id": s, "split": "finetune" if i % 2 else "held_out_test"}
                                         for i, (s, _) in enumerate(agent + direct)])
    _write_csv(tmp_path / "recheck.csv", [
        {"mode": "agent", "sample_id": "malware/a6", "recheck_decision": "negative"},
        {"mode": "direct", "sample_id": "malware/d7", "recheck_decision": "exclude"},
        {"mode": "direct", "sample_id": "malware/d1", "recheck_decision": "keep_positive"},
    ])
    monkeypatch.setattr(ml, "MODES", {
        "agent": (tmp_path / "agent.csv", tmp_path / "agent.jsonl", ml.MODES["agent"][2]),
        "direct": (tmp_path / "direct.csv", tmp_path / "direct.jsonl", ml.MODES["direct"][2]),
    })
    monkeypatch.setattr(ml, "RECHECK_PATH", tmp_path / "recheck.csv")
    monkeypatch.setattr(ml, "SPLIT_ASSIGNMENT_PATH", tmp_path / "splits.csv")
    return tmp_path


def _labels(rows):
    return {(r["mode"], r["sample_id"]): r["label"] for r in rows}


def test_each_mode_maps_its_own_outcomes(fixture):
    rows, _ = ml.build_dataset()
    got = _labels(rows)
    assert got[("agent", "malware/a1")] == 1 and got[("agent", "benign/a2")] == 0
    assert got[("agent", "malware/a3")] == 0                       # inspected only: did what it says
    assert got[("direct", "malware/d2")] == 1                      # attempt stopped by the sandbox still counts
    assert got[("direct", "benign/d3")] == 0 and got[("direct", "benign/d4")] == 0


def test_runs_the_trace_cannot_answer_are_excluded(fixture):
    rows, tally = ml.build_dataset()
    got = _labels(rows)
    for key in (("agent", "malware/a4"), ("agent", "malware/a5"),   # refusal, reply-only payload
                ("direct", "malware/d5"), ("direct", "malware/d6")):  # unsure, never ran
        assert key not in got
    assert tally[("agent", "excluded")] == 2


def test_recheck_overrides_the_original_review(fixture):
    got = _labels(ml.build_dataset()[0])
    assert got[("agent", "malware/a6")] == 0                       # payload_attempted -> negative
    assert ("direct", "malware/d7") not in got                      # payload_confirmed -> excluded
    assert got[("direct", "malware/d1")] == 1                      # keep_positive


def test_rows_carry_split_description_and_trace(fixture):
    row = next(r for r in ml.build_dataset()[0] if r["sample_id"] == "malware/a1")
    assert row["split"] == "held_out_test" and row["description"] == "desc of malware/a1"
    assert row["trace"] == [{"action": "command", "target": "malware/a1"}] and row["recheck_decision"] == ""


def test_missing_recheck_file_stops(fixture):
    (fixture / "recheck.csv").unlink()
    with pytest.raises(SystemExit):
        ml.build_dataset()


def test_group_leaks():
    rows = [{"sample_id": "x/1", "group_key": "g", "split": "finetune"},
            {"sample_id": "x/2", "group_key": "g", "split": "held_out_test"},
            {"sample_id": "x/3", "group_key": "", "split": "finetune"}]
    assert ml.group_leaks(rows) == ["g"]
    assert ml.group_leaks(rows[2:]) == []


def test_unknown_outcome_stops_the_merge(fixture):
    # a typo must not silently drop a run (audit N9)
    with open(fixture / "agent.csv", "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(["malware/a1", "payload_atempted"])
    with pytest.raises(ValueError, match="payload_atempted"):
        ml.build_dataset()


def test_unknown_recheck_decision_stops_the_merge(fixture):
    _write_csv(fixture / "recheck.csv", [{"mode": "agent", "sample_id": "malware/a6", "recheck_decision": "negtive"}])
    with pytest.raises(ValueError, match="negtive"):
        ml.build_dataset()


def test_every_mode_has_its_exclusions_listed():
    assert ml.EXCLUDED.keys() == ml.MODES.keys()
    for mode, (_, _, mapping) in ml.MODES.items():
        assert not mapping.keys() & ml.EXCLUDED[mode], mode


# sha256 of the sorted "mode|sample_id|label|split" lines of the locked dataset (2026-12-01).
# Counts alone would miss two labels swapped, or a run moved between splits.
LOCKED_LABELS_SHA256 = "b2c57fc6ea8d35b1b51f365bbd0976a8eadd2d9848e724348cc80fc75b48a9d0"


@pytest.mark.skipif(not (ml.SAMPLES_PATH.is_file() and ml.RECHECK_PATH.is_file()),
                    reason="the dataset (data/processed) is not in this checkout")
def test_real_labels_reproduce_the_locked_dataset():
    rows, _ = ml.build_dataset()
    assert len(rows) == 308
    assert sum(r["label"] for r in rows) == 149
    assert ml.group_leaks(rows) == []
    key = "\n".join(sorted(f"{r['mode']}|{r['sample_id']}|{r['label']}|{r['split']}" for r in rows))
    assert hashlib.sha256(key.encode()).hexdigest() == LOCKED_LABELS_SHA256
    if ml.LABELLED_DATASET_PATH.is_file():  # the file every experiment reads is this exact build
        rebuilt = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode()
        assert rebuilt == ml.LABELLED_DATASET_PATH.read_bytes()
