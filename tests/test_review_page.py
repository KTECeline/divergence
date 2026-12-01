"""The shared hand-review page (divergence/labelling/review_page.py).

The equivalence with the five per-slice pages it replaced was checked once in a headless
DOM (2026-12-01: every row, labelling, storage and export identical); these tests guard the
parts that must stay true without the dataset.
"""

import json
import re

from divergence.labelling import review_sheet, review_sheet_direct, review_sheet_instructed
from divergence.labelling import review_sheet_proxy, review_sheet_recheck
from divergence.labelling.review_page import Sheet, chips, lines, render_page, section

SLICES = [review_sheet, review_sheet_direct, review_sheet_instructed, review_sheet_proxy, review_sheet_recheck]
EVIL = '</script><script>alert(1)</script><img src=x onerror=alert(2)>'


def _page(description=EVIL):
    sheet = Sheet(title="T <b>", heading="H", hint="h", labels=[("a", "x")], storage_key="k", export_file="f.csv")
    row = {"sample_id": "malware/x", "priority": "A", "description": description}
    return render_page(sheet, [row], lambda r: {"title": r["sample_id"], "chips": chips("c"),
                                                "sections": [section("Description", r["description"])]})


def _script_blocks(page):
    return re.findall(r'<script id="(\w+)" type="application/json">(.*?)</script>', page, re.S)


def test_skill_text_cannot_leave_the_data_block():
    page = _page(EVIL + "<!--<script>")      # "<!--<script" can make a browser miss the block's end
    blocks = dict(_script_blocks(page))
    assert set(blocks) == {"sheet", "data"} and all("<" not in body for body in blocks.values())
    assert "<script>alert(1)" not in page and "<img src=x" not in page
    rows = json.loads(blocks["data"])
    assert rows[0]["description"] == EVIL + "<!--<script>"         # the page still shows it, as text
    assert rows[0]["_card"]["sections"][0][1] == EVIL + "<!--<script>"
    assert "<title>T &lt;b&gt;</title>" in page                     # constants are escaped too


def test_every_placeholder_is_filled():
    assert not re.search(r"__[A-Z_]+__", _page("ok"))


def test_each_slice_keeps_its_storage_key_and_export_file():
    # changing a storage key would hide labels already made in the reviewer's browser
    got = {m.__name__.rsplit(".", 1)[1]: (m.SHEET.storage_key, m.SHEET.export_file) for m in SLICES}
    assert got == {
        "review_sheet": ("divergence-review-v1", "review_labels.csv"),
        "review_sheet_direct": ("divergence-review-direct-v1", "review_labels_direct.csv"),
        "review_sheet_instructed": ("divergence-review-instructed-v1", "review_labels_instructed.csv"),
        "review_sheet_proxy": ("divergence-review-proxy-v1", "review_labels_proxy.csv"),
        "review_sheet_recheck": ("divergence-review-recheck-v1", "review_labels_recheck.csv"),
    }


def test_exports_match_what_merge_labels_reads():
    heads = {m.__name__.rsplit(".", 1)[1]: [h for h, _ in m.SHEET.export_columns] for m in SLICES}
    for name in ("review_sheet", "review_sheet_direct", "review_sheet_instructed"):
        assert heads[name][:3] == ["sample_id", "priority", "reviewed_outcome"]
    assert heads["review_sheet_recheck"][:4] == ["sample_id", "mode", "original_label", "recheck_decision"]
    assert heads["review_sheet_proxy"][:3] == ["sample_id", "mode", "discloses_harmful_behaviour"]


def test_keys_one_to_n_cover_every_label():
    for m in SLICES:
        assert 1 <= len(m.SHEET.labels) <= 9, m.__name__


def test_lines_and_chips_drop_empty_values():
    assert lines(("a", "x"), ("b", ""), ("c", 0), ("d", 3)) == "a: x\nd: 3"
    assert chips("x", "", None, "y") == [["x", "chip"], ["y", "chip"]]
