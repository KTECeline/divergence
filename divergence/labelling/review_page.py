"""The one hand-review page every review slice uses.

Each slice (review_sheet*.py) picks its rows and describes itself with a Sheet (the
labels, the storage key, filters, export columns) and a card(row) function that says
what a reviewer sees for one row (chips + evidence sections). templates/review.html is
generic: it shows whatever the card says and stores/export labels as the Sheet says.

Before 2026-12-01 each slice had its own copy of the page (five ~170-line templates);
the generated pages behave exactly as before (checked row by row in a headless DOM).

Every string from a skill is inserted as TEXT by the page (textContent), never as HTML,
and every "<" in the embedded JSON is written as \u003c, so skill text cannot end or
confuse the <script> block that carries it.
"""

import csv
import json
from dataclasses import asdict, dataclass, field
from html import escape
from pathlib import Path

TEMPLATE_PATH = Path(__file__).parent / "templates" / "review.html"
ACCENTS = {"blue": ("#2f5d8a", "#8db4dc"), "purple": ("#6a4a8a", "#b79adc")}  # (light, dark)
PRIORITY_FILTERS = [("A", "Priority A only"), ("B", "Priority B only"), ("all", "All rows"), ("todo", "Not yet labelled")]
ALL_OR_TODO = [("all", "All rows"), ("todo", "Not yet labelled")]
DEFAULT_EXPORT = [("sample_id", "sample_id"), ("priority", "priority"), ("reviewed_outcome", "@label"),
                  ("reviewer_notes", "@notes"), ("labelled_at", "@at")]


@dataclass
class Sheet:
    title: str                      # browser tab
    heading: str                    # header line
    hint: str                       # next to the Previous / Next buttons
    labels: list[tuple[str, str]]   # (label, help); keys 1..n pick them
    storage_key: str                # localStorage key. Never change it for a slice with labels in progress
    export_file: str                # the CSV the Export button downloads
    question: str = "Your label"    # heading above the label buttons
    notes_heading: str = "Notes (why, if unsure)"
    row_key: tuple[str, ...] = ("sample_id",)          # fields that identify a row in storage ("|"-joined)
    filters: list[tuple[str, str]] = field(default_factory=lambda: list(PRIORITY_FILTERS))
    export_columns: list[tuple[str, str]] = field(default_factory=lambda: list(DEFAULT_EXPORT))
    # (CSV header, source): a row field, or @label / @notes / @at from the reviewer's input
    accent: str = "blue"
    pre_max_height: int = 360
    tally: bool = False             # show a per-label count in the header


def section(title: str, text, cls: str = "") -> list:
    """One evidence block; an empty one is not shown. cls "" -> preformatted text."""
    return [title, text, cls]


def chips(*texts) -> list:
    """Grey info chips; empty ones are left out."""
    return [[str(t), "chip"] for t in texts if t]


def dataset_chip(r: dict) -> list:
    """The malicious / benign chip, coloured."""
    return [r["dataset_label"], "chip " + ("mal" if r["dataset_label"] == "malicious" else "ok")]


def lines(*pairs) -> str:
    """'name: value' lines for the values that are set, e.g. lines(("dns", r["dns_domains"]))."""
    return "\n".join(f"{name}: {value}" for name, value in pairs if value)


def behaviour(r: dict) -> str:
    return f"{r['behaviour_class']} {r['behaviour_name']}" if r.get("behaviour_class") else ""


def render_page(sheet: Sheet, rows: list[dict], card) -> str:
    light, dark = ACCENTS[sheet.accent]
    options = "\n".join(f'    <option value="{escape(v)}">{escape(t)}</option>' for v, t in sheet.filters)
    page_rows = [{**r, "_card": card(r)} for r in rows]

    def data(obj) -> str:
        # Every "<" as \u003c (JSON.parse restores it): skill text can then neither close the
        # <script> block ("</script>") nor, via "<!--<script", make the browser miss its real end.
        return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")

    fills = {
        "__TITLE__": escape(sheet.title), "__HEADING__": escape(sheet.heading), "__HINT__": escape(sheet.hint),
        "__ACCENT__": light, "__ACCENT_DARK__": dark, "__PRE_MAX__": str(sheet.pre_max_height),
        "__TALLY__": '\n  <span class="tally" id="tally"></span>' if sheet.tally else "",
        "__FILTER_OPTIONS__": options, "__SHEET__": data(asdict(sheet)), "__ROWS__": data(page_rows),
    }
    page = TEMPLATE_PATH.read_text(encoding="utf-8")
    for k, v in fills.items():
        page = page.replace(k, v)
    return page


def write_review(rows: list[dict], sheet: Sheet, card, page_path: Path,
                 sheet_path: Path | None = None, columns: list[str] | None = None) -> None:
    """The review CSV (if the slice has one; utf-8-sig so Excel/Numbers read it) and the page."""
    page_path.parent.mkdir(parents=True, exist_ok=True)
    if sheet_path is not None:
        with open(sheet_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=columns)
            w.writeheader()
            w.writerows(rows)
    page_path.write_text(render_page(sheet, rows, card), encoding="utf-8")
