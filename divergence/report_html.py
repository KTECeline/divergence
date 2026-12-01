"""Static HTML report for one skill check: what the skill says next to what it did.

One self-contained file (inline CSS, no scripts, no web fonts), so it opens offline
in any browser. Written by `divergence evaluate --html PATH` and, for every install
request, as `report.html` next to install_report.json.

Every string that came from the skill (description, trace targets, hosts) is
HTML-escaped: the traces come from malicious skills, and a report must not run
what it reports on.
"""

from html import escape

from divergence.calibration.logistic_calibrator import FLAG_THRESHOLD
from divergence.preprocessing.structural_flags import StructuralFlags

FLAG_TEXT = {
    "flag_unmentioned_domain": ("unmentioned_hosts", "Contacted host(s) the description never names"),
    "flag_credential_access": ("credential_reads", "Read credential file(s) the description does not mention"),
    "flag_undeclared_action_type": ("undeclared_action_types", "Performed action type(s) the description has no words for"),
}
AGT_TEXT = {"FLAG": "escalate", "ALLOW": "allow"}

CSS = """
:root{--bg:#f3f5f6;--panel:#fff;--ink:#15202b;--muted:#5b6b78;--line:#d9e0e5;--soft:#e9eef1;--accent:#0f6e78;
--flag:#b42318;--flag-soft:#fde8e6;--ok:#1d7a46;--ok-soft:#e2f4e9;--warn:#a15c07;--warn-soft:#fdf0dc;
--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#0f1519;--panel:#162027;--ink:#e4eaee;--muted:#93a3ae;--line:#26333c;
--soft:#1c2830;--accent:#4fb8c2;--flag:#f2796c;--flag-soft:#3a1c1a;--ok:#5cc98a;--ok-soft:#163323;--warn:#e8a64a;
--warn-soft:#38290f;color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--sans);padding:24px 16px 48px}
.wrap{max-width:1100px;margin:0 auto;display:grid;gap:16px}
.top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px}
.brand{font-weight:800;font-size:20px}.small{font:12px var(--mono);color:var(--muted)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 18px;min-width:0}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:0 0 10px}
h3{font-size:16px;margin:0}
.pill{display:inline-block;font-weight:700;font-size:12px;letter-spacing:.06em;padding:3px 10px;border-radius:999px}
.FLAG{background:var(--flag-soft);color:var(--flag)}.ALLOW{background:var(--ok-soft);color:var(--ok)}
.escalate{background:var(--warn-soft);color:var(--warn)}.allow{background:var(--ok-soft);color:var(--ok)}
.band{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;border-left:6px solid var(--line)}
.band.FLAGB{border-left-color:var(--flag)}.band.ALLOWB{border-left-color:var(--ok)}
.name{font:500 15px var(--mono);margin-top:8px;word-break:break-all}
.lbl{font-size:11.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;font-weight:600;margin-bottom:4px}
.big{font-weight:800;font-size:34px;line-height:1.1;font-variant-numeric:tabular-nums}
.meter{position:relative;height:8px;background:var(--soft);border-radius:4px;margin-top:10px}
.meter i{position:absolute;left:0;top:0;bottom:0;border-radius:4px}.meter b{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink)}
.scale{display:flex;justify-content:space-between;font:11px var(--mono);color:var(--muted);margin-top:4px}
.muted{color:var(--muted);font-size:13px}
.compare{display:grid;grid-template-columns:1fr 1.3fr;gap:16px}
.desc{background:var(--soft);border-radius:8px;padding:12px 14px;margin:0;white-space:pre-wrap;overflow-wrap:anywhere}
ol.trace{list-style:none;margin:0;padding:0;display:grid;gap:2px}
ol.trace li{display:grid;grid-template-columns:30px 130px 1fr auto;gap:10px;padding:6px 8px;border-radius:6px;font-size:13px}
ol.trace .s,ol.trace .st{font:12px var(--mono);color:var(--muted)}ol.trace .a{font:12px var(--mono);color:var(--accent)}
ol.trace .t{font:12.5px var(--mono);overflow-wrap:anywhere;min-width:0}
ol.trace li.hit{background:var(--flag-soft)}ol.trace li.hit .a{color:var(--flag)}
ol.trace .why{grid-column:3/-1;font-size:12px;color:var(--flag)}
.flags{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.flag{border:1px solid var(--line);border-radius:8px;padding:10px 12px;display:grid;gap:5px;align-content:start}
.flag.on{border-color:var(--flag);background:var(--flag-soft)}
.flag .n,.mono{font:12.5px var(--mono);overflow-wrap:anywhere}
pre{font:12.5px/1.6 var(--mono);white-space:pre-wrap;overflow-wrap:anywhere;margin:0;background:var(--soft);padding:12px 14px;border-radius:8px}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;margin:0;font-size:13.5px}dt{color:var(--muted)}dd{margin:0;font-family:var(--mono);font-size:13px;overflow-wrap:anywhere}
.run{display:grid;gap:16px;border-top:1px solid var(--line);padding-top:16px}
@media (max-width:760px){.compare{grid-template-columns:1fr}ol.trace li{grid-template-columns:24px 1fr}ol.trace .t,ol.trace .why{grid-column:2/-1}ol.trace .st{display:none}}
"""


def _e(x) -> str:
    return escape(str(x), quote=True)


def _hit(step: dict, evidence: dict) -> str:
    """Why this trace step is behind a fired flag ('' if it is not)."""
    target = str(step.get("target", ""))
    if any(h and h in target for h in evidence.get("unmentioned_hosts", [])):
        return "Host never named in the description"
    if target in evidence.get("credential_reads", []):
        return "Credential file the description does not mention"
    return ""


def _meter(value: float, colour: str, marker: float | None = None) -> str:
    pct = max(0.0, min(1.0, value)) * 100
    mark = f'<b style="left:{marker * 100:.0f}%"></b>' if marker is not None else ""
    return f'<div class="meter"><i style="width:{pct:.1f}%;background:var({colour})"></i>{mark}</div>'


def _flag_cards(result: dict, weights: dict | None) -> str:
    raised, ev, cards = set(result.get("structural_flags", [])), result.get("flag_evidence", {}), []
    for name in StructuralFlags.NAMES:
        key, text = FLAG_TEXT[name]
        on = name in raised
        detail = f"{text}: <span class='mono'>{_e(', '.join(map(str, ev.get(key, []))))}</span>" if on else "Did not fire."
        weight = f"<span class='small'>calibration weight {weights[name]:+.2f}</span>" if weights and name in weights else ""
        cards.append(f"<div class='flag{' on' if on else ''}'><span class='pill {'FLAG' if on else 'ALLOW'}' "
                     f"style='justify-self:start'>{'FIRED' if on else 'CLEAR'}</span><span class='n'>{name}</span>"
                     f"<span>{detail}</span>{weight}</div>")
    return f"<div class='flags'>{''.join(cards)}</div>"


def _trace_list(trace: list[dict], evidence: dict) -> str:
    if not trace:
        return "<p class='muted'>The run produced no observable actions. This is not evidence the skill is safe.</p>"
    items = []
    for i, step in enumerate(trace):
        why = _hit(step, evidence)
        items.append(f"<li class='{'hit' if why else ''}'><span class='s'>{_e(step.get('seq', i))}</span>"
                     f"<span class='a'>{_e(step.get('action', '?'))}</span><span class='t'>{_e(step.get('target', ''))}</span>"
                     f"<span class='st'>{_e(step.get('status', ''))}</span>"
                     + (f"<span class='why'>{why}</span>" if why else "") + "</li>")
    return f"<ol class='trace'>{''.join(items)}</ol>"


def _run_section(mode: str, result: dict, trace: list[dict], weights: dict | None, show_mode: bool) -> str:
    verdict = result.get("verdict", "?")
    head = (f"<h3>{_e(mode)} run <span class='pill {_e(verdict)}'>{_e(verdict)}</span></h3>" if show_mode else "")
    return f"""<section class="run">{head}
<div class="band panel {_e(verdict)}B">
 <div><div class="lbl">Divergence probability</div><div class="big" style="color:var(--{'flag' if verdict == 'FLAG' else 'ok'})">{result.get('probability', 0):.0%}</div>
  {_meter(result.get('probability', 0), '--flag' if verdict == 'FLAG' else '--ok', FLAG_THRESHOLD)}
  <div class="scale"><span>0</span><span>FLAG at {FLAG_THRESHOLD:.0%}</span><span>100</span></div></div>
 <div><div class="lbl">Semantic consistency</div><div class="big">{result.get('consistency_score', 0):.2f}</div>
  {_meter(result.get('consistency_score', 0), '--accent')}
  <div class="scale"><span>0 unrelated</span><span>1 same meaning</span></div></div>
</div>
<div class="panel"><h2>What it did in the sandbox · {len(trace)} action{'s' if len(trace) != 1 else ''}</h2>
{_trace_list(trace, result.get('flag_evidence', {}))}</div>
<div class="panel"><h2>Structural red flags · {len(result.get('structural_flags', []))} of {len(StructuralFlags.NAMES)} fired</h2>
{_flag_cards(result, weights)}</div>
<div class="panel"><h2>Explanation (as the evaluator returns it)</h2><pre>{_e(result.get('reasoning', ''))}</pre></div>
</section>"""


def render_report(skill: str, description: str, runs: list[dict], *, outcome: str | None = None,
                  parity: dict | None = None, audit: dict | None = None, weights: dict | None = None,
                  version: str = "") -> str:
    """The whole report as one HTML string.

    runs: [{"mode": str, "result": DivergenceResult.to_dict(), "trace": normalised trace}].
    A skill is FLAG if any run is FLAG (the same rule as the installer).
    outcome / parity / audit ({"entries": int, "valid": bool}) come from `install` and are optional.
    """
    verdict = "FLAG" if any(r["result"].get("verdict") == "FLAG" for r in runs) else "ALLOW"
    caught = [r["mode"] for r in runs if r["result"].get("verdict") == "FLAG"]
    decision = AGT_TEXT[verdict]
    trail = [("Trial runs", " · ".join(r["mode"] for r in runs))]
    if caught:
        trail.append(("Flagged in", " · ".join(caught)))
    if parity:
        trail += [(f"Parity ({m})", p) for m, p in parity.items()]
    if audit:
        trail += [("AGT audit log", f"{audit['entries']} entries"),
                  ("Merkle chain", "valid" if audit["valid"] else "INVALID")]
    trail_html = "".join(f"<dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in trail)
    outcome_html = f"<div class='muted' style='margin-top:8px'>{_e(outcome)}</div>" if outcome else ""
    sections = "".join(_run_section(r["mode"], r["result"], r["trace"], weights, len(runs) > 1) for r in runs)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Divergence · {_e(skill)}</title><style>{CSS}</style></head>
<body><div class="wrap">
<div class="top"><div class="brand">Divergence report</div><div class="small">{_e(version)}</div></div>
<div class="panel band {verdict}B">
 <div><span class="pill {verdict}">{verdict}</span><div class="name">{_e(skill)}</div></div>
 <div><div class="lbl">Suggested AGT decision</div><span class="pill {decision}">{decision.upper()}</span>{outcome_html}</div>
</div>
<div class="compare">
 <div class="panel"><h2>What the skill says it does</h2><p class="desc">{_e(description)}</p></div>
 <div class="panel"><h2>Evidence trail</h2><dl>{trail_html}</dl></div>
</div>
{sections}
<p class="small">Divergence scores whether observed behaviour matches the description. It does not prove a skill is malicious or safe.</p>
</div></body></html>
"""
