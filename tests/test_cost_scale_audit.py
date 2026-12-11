"""The cost scale's classification audit is derived from the selector.

update/build_catalog.py writes it (``--audit``) on each catalog refresh, and the
refresh gate (update/automation_integrity.py) admits only that table or main's
copy. It went stale for weeks while the curation pass was asked to rewrite it
and the gate held every rewrite for review: Gemini 4 Argon sat at $10 / Medium
after Google raised it to $20 / High.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "update"))
import automation_integrity as guard  # noqa: E402
import build_catalog  # noqa: E402

SELECTOR = (ROOT / guard.SELECTOR).read_text()
# Main's table as the generator writes it, so these tests never depend on
# whether the committed copy has caught up with a retirement yet.
COST = build_catalog.with_classification_audit((ROOT / guard.COST).read_text(), SELECTOR)
# Mistral Small 4's element, up to its output price.
SMALL_4 = re.search(
    r'<model id="mistral-small-4"[^>]*?output-price-per-1m="\$0\.60"', SELECTOR
).group(0)  # type: ignore[union-attr]

OPTIONS = """<model-options>
  <tier cost="very-high">
      <model id="big" name="Big" input-price-per-1m="$10.00" output-price-per-1m="$80.00" />
  </tier>
  <tier cost="medium">
      <model id="cheap" name="Cheap" input-price-per-1m="$1.00" output-price-per-1m="$2.00" />
      <model id="mid" name="Mid" input-price-per-1m="$8.00" output-price-per-1m="$20.00" />
      <model id="gone" name="Gone" input-price-per-1m="$2.00" output-price-per-1m="$12.00"
             retired-on="2026-12-01" />
  </tier>
</model-options>"""


def _repriced() -> str:
    assert SELECTOR.count(SMALL_4) == 1
    return SELECTOR.replace(
        SMALL_4, SMALL_4.replace('output-price-per-1m="$0.60"', 'output-price-per-1m="$0.80"')
    )


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def test_one_row_per_current_model_by_block_then_price() -> None:
    header, rule, *rows = build_catalog.classification_audit(OPTIONS)
    assert _cells(header) == list(build_catalog.AUDIT_HEADER)
    assert set(_cells(rule)[0]) == {"-"}
    # No effort data names these ids, so each adjusted price is the plain
    # 3:1 blend: (3 x input + output) / 4.
    assert [_cells(row) for row in rows] == [
        ["big", "$10.00", "$80.00", "$27.50", "Very High", "Very High", "✓"],
        ["mid", "$8.00", "$20.00", "$11.00", "Medium", "Medium", "✓"],
        # Priced for Low but sitting in Medium: the audit says so.
        ["cheap", "$1.00", "$2.00", "$1.25", "Low", "Medium", "✗"],
    ]
    assert len({len(line) for line in (header, rule, *rows)}) == 1


def test_the_audit_span_is_the_table_under_its_heading() -> None:
    lines = COST.split("\n")
    first, end = build_catalog.audit_span(lines)
    assert lines[first:end] == build_catalog.classification_audit(SELECTOR)
    assert build_catalog.audit_span(["# Other", "| a |"]) == (2, 2)
    assert build_catalog.audit_span([build_catalog.AUDIT_HEADING, "", "## Next"]) == (1, 1)


def test_the_gate_admits_the_table_the_refresh_derives() -> None:
    selector = _repriced()
    proposed = build_catalog.with_classification_audit(COST, selector)
    assert proposed != COST
    assert "| $0.80" in proposed
    guard.costscale(COST, proposed, selector)


def test_the_gate_admits_a_table_that_grows_or_shrinks() -> None:
    selector = SELECTOR.replace(SMALL_4, SMALL_4 + ' retired-on="2026-12-09"')
    proposed = build_catalog.with_classification_audit(COST, selector)
    assert len(proposed.splitlines()) == len(COST.splitlines()) - 1
    guard.costscale(COST, proposed, selector)
    guard.costscale(proposed, COST, SELECTOR)


def test_the_gate_keeps_admitting_mains_table() -> None:
    """A lane that retires a model cannot write the cost scale; the next
    catalog refresh rewrites the table."""
    guard.costscale(COST, COST, _repriced())


def test_the_gate_refuses_a_table_derived_from_another_selector() -> None:
    proposed = build_catalog.with_classification_audit(COST, _repriced())
    with pytest.raises(ValueError, match="costscale_audit_requires_review"):
        guard.costscale(COST, proposed, SELECTOR)


@pytest.mark.parametrize(
    "edit",
    [
        lambda row: row.replace("✓", "✗"),
        lambda row: row.replace("$0.60", "$0.30"),
        lambda row: row + "\n| AUDIT_SENTINEL | $0.00 | Low | Low | ✓ |",
    ],
)
def test_the_gate_refuses_a_hand_written_audit_row(edit) -> None:  # type: ignore[no-untyped-def]
    row = next(r for r in build_catalog.classification_audit(SELECTOR) if "mistral-small-4" in r)
    assert COST.count(row) == 1
    with pytest.raises(ValueError, match="costscale_audit_requires_review"):
        guard.costscale(COST, COST.replace(row, edit(row)), SELECTOR)


def test_the_prose_around_the_table_stays_fixed() -> None:
    proposed = COST.replace("Status is ✓ when", "AUDIT_SENTINEL Status is ✓ when", 1)
    assert proposed != COST
    with pytest.raises(ValueError, match="costscale_prose_requires_review"):
        guard.costscale(COST, proposed, SELECTOR)


def _paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cost: str) -> tuple[Path, Path]:
    (tmp_path / "selector.txt").write_text(SELECTOR)
    (tmp_path / "cost.md").write_text(cost)
    monkeypatch.setattr(build_catalog, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(build_catalog, "SELECTOR_PATH", tmp_path / "selector.txt")
    monkeypatch.setattr(build_catalog, "COST_SCALE_PATH", tmp_path / "cost.md")
    monkeypatch.setattr(build_catalog, "CATALOG_PATH", tmp_path / "catalog.json")
    return tmp_path / "cost.md", tmp_path / "catalog.json"


def test_the_audit_flag_writes_the_table_then_the_catalog_that_hashes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = build_catalog.with_classification_audit(COST, _repriced())
    cost, catalog = _paths(tmp_path, monkeypatch, stale)
    assert build_catalog.main(["--audit"]) == 0
    assert cost.read_text() == COST
    digest = hashlib.sha256(cost.read_bytes()).hexdigest()
    assert json.loads(catalog.read_text())["source_doc_sha256"]["model-tier-cost-scale.md"] == (
        digest
    )


def test_without_the_flag_the_cost_scale_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = build_catalog.with_classification_audit(COST, _repriced())
    cost, _ = _paths(tmp_path, monkeypatch, stale)
    assert build_catalog.main([]) == 0
    assert cost.read_text() == stale


def test_the_refresh_rebuilds_the_table_after_the_split_and_before_the_gate() -> None:
    text = (ROOT / ".github/workflows/update-models.yml").read_text()
    split = text.index("python update/split_identity.py --base-dir")
    audit = text.index("python update/build_catalog.py --audit")
    gate = text.index("python update/automation_integrity.py", split)
    assert split < audit < gate


def test_the_curation_pass_leaves_the_table_to_code() -> None:
    prompt = (ROOT / "update/prompt.md").read_text()
    assert "build_catalog.py --audit" in prompt
    assert 'Regenerate the "Existing model-selector.txt Classification Audit"' not in prompt


def test_the_prose_guard_holds_a_curation_pass_that_rewrites_the_table() -> None:
    """The curation pass leaves the table to code, so the guard quarantines a
    pass that writes it, even as the selector would derive it."""
    import prose_guard

    path = "docs/model-tier-cost-scale.md"
    proposed = build_catalog.with_classification_audit(COST, _repriced())
    assert prose_guard.scan(path, COST, proposed)
    # A price cell is still the pass's to change.
    priced = COST.replace("| $0.50 |", "| $0.55 |", 1)
    assert priced != COST
    assert prose_guard.scan(path, COST, priced) == []
