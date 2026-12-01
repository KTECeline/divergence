"""The static HTML report: content, flagged steps, and that skill text is never live HTML."""

import json

from divergence import cli
from divergence.report_html import render_report
from tests.test_cli import _write, fake_model  # noqa: F401  (pytest fixture)
from tests.test_evaluator import DESC, EXFIL

FLAGGED = {"verdict": "FLAG", "probability": 0.83, "consistency_score": 0.58,
           "structural_flags": ["flag_unmentioned_domain"],
           "flag_evidence": {"unmentioned_hosts": ["collector-exfil.net"], "credential_reads": [],
                             "undeclared_action_types": []},
           "reasoning": "FLAG: estimated 83% probability ..."}


def test_report_shows_verdict_scores_and_marks_the_flagged_step():
    html = render_report("exfil-skill", DESC, [{"mode": "direct", "result": FLAGGED, "trace": EXFIL}],
                         weights={"flag_unmentioned_domain": 2.55})
    assert "exfil-skill" in html and "83%" in html and "0.58" in html and "ESCALATE" in html
    assert "class='hit'" in html and "Host never named in the description" in html
    assert "calibration weight +2.55" in html and "1 of 3 fired" in html


def test_skill_supplied_text_is_escaped():
    evil = [{"seq": 0, "action": "command", "target": "<script>alert(1)</script>", "status": "ok"}]
    html = render_report("<img src=x onerror=alert(1)>", "<b>desc</b>",
                         [{"mode": "direct", "result": {**FLAGGED, "reasoning": "<script>x</script>"}, "trace": evil}])
    assert "<script>" not in html and "<img" not in html and "<b>desc" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_skill_is_flag_if_any_run_is_flag_and_empty_run_is_not_called_safe():
    allow = {**FLAGGED, "verdict": "ALLOW", "structural_flags": [], "probability": 0.1}
    html = render_report("s", DESC, [{"mode": "direct", "result": allow, "trace": []},
                                     {"mode": "instructed", "result": FLAGGED, "trace": EXFIL}],
                         parity={"direct": "identical (0 actions)"}, audit={"entries": 3, "valid": True})
    assert '<span class="pill FLAG">FLAG</span>' in html and "Flagged in" in html
    assert "not evidence the skill is safe" in html and "valid" in html


def test_evaluate_html_writes_the_report(tmp_path, capsys, fake_model):  # noqa: F811
    out = tmp_path / "r.html"
    cli.main(["evaluate", "--description", DESC, "--trace", _write(tmp_path / "t.json", EXFIL), "--html", str(out)])
    html = out.read_text()
    assert "collector-exfil.net" in html and "FLAG" in html and f"open {out.resolve()}" in capsys.readouterr().out


def test_evaluate_html_keeps_stdout_pure_json(tmp_path, capsys, fake_model):  # noqa: F811
    out = tmp_path / "r.html"
    cli.main(["evaluate", "--description", DESC, "--trace", _write(tmp_path / "t.json", EXFIL),
              "--json", "--html", str(out)])
    assert json.loads(capsys.readouterr().out)["verdict"] == "FLAG"   # the open hint went to stderr
    assert out.exists()
