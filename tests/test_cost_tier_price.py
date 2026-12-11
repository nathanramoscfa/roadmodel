"""The cost tier goes by the effort-adjusted price.

update/build_catalog.py ``adjusted_price`` is (3 x input + m x output) / 4,
where m is the output tokens a model draws at its headline effort relative to
a typical model at High: the Adj. price roadmodel.ai/models shows
(web/lib/pick-effort.ts headlinePrice). The refresh places each model by it
(update/merge_catalog.py --retier) and the gate admits exactly those moves
(update/automation_integrity.py tier_moves), whether a list price, an AA row,
an estimate or a token measurement moved the price.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "update"))
sys.path.insert(0, str(ROOT / "src"))
import automation_integrity as guard  # noqa: E402
import build_catalog  # noqa: E402
import merge_catalog  # noqa: E402

from roadmodel import series  # noqa: E402

INDEX = "artificial_analysis_intelligence_index"


def _data(
    bench: dict | None = None, estimates: dict | None = None, tokens: dict | None = None
) -> build_catalog.PriceData:
    return build_catalog.PriceData(bench or {}, estimates or {}, tokens or {})


def _measured(effort: str | None) -> dict:
    return {"aa_effort": effort, "evaluations": {INDEX: 50.0}}


def _levels(**multipliers: float) -> dict:
    return {"levels": {lv: {"multiplier": m} for lv, m in multipliers.items()}}


@pytest.mark.parametrize(
    ("data", "prose", "expected"),
    [
        # No headline effort: the plain 3:1 blend.
        (_data(), "", (3 * 2 + 10) / 4),
        # AA measured it at max, and its own max draw is measured.
        (
            _data({"m-1": _measured("max")}, tokens={"models": {"m-1": _levels(max=3.0)}}),
            "",
            (3 * 2 + 3.0 * 10) / 4,
        ),
        # Measured at xhigh with no draw of its own: the typical xhigh, 1.6.
        (_data({"m-1": _measured("xhigh")}), "", (3 * 2 + 1.6 * 10) / 4),
        # A derived draw stands in for a measured one.
        (
            _data({"m-1": _measured("high")}, tokens={"derived": {"m-1": {"high": 1.5}}}),
            "",
            (3 * 2 + 1.5 * 10) / 4,
        ),
        # A measured row without an effort: the plain blend.
        (_data({"m-1": _measured(None)}), "", (3 * 2 + 10) / 4),
        # Unmeasured: the estimate's effort.
        (_data(estimates={"m-1": {"effort": "medium"}}), "", (3 * 2 + 0.8 * 10) / 4),
        # Minimal reads as Low's draw.
        (_data({"m-1": _measured("minimal")}), "", (3 * 2 + 0.6 * 10) / 4),
        # Only its prose cites the index: no headline effort, as /models reads it.
        (
            _data(estimates={"m-1": {"effort": "max"}}),
            "AA Intelligence Index 50.1 (max); HLE 40%",
            (3 * 2 + 10) / 4,
        ),
    ],
)
def test_the_adjusted_price(data: build_catalog.PriceData, prose: str, expected: float) -> None:
    assert build_catalog.adjusted_price("m-1", 2.0, 10.0, prose, data) == pytest.approx(expected)


def test_an_unmeasured_version_draws_like_its_newest_measured_predecessor() -> None:
    tokens = {
        "models": {"gpt-7-sol": _levels(max=2.0), "gpt-7.1-sol": _levels(max=3.0)},
        "derived": {"gpt-7.1-sol": {"max": 9.0}},
    }
    data = _data(estimates={"gpt-7.2-sol": {"effort": "max"}}, tokens=tokens)
    # gpt-7.1-sol's measured max wins over its derived one and over gpt-7-sol's.
    assert build_catalog.token_multipliers("gpt-7.2-sol", data) == {"max": 3.0}
    assert build_catalog.adjusted_price("gpt-7.2-sol", 2.0, 10.0, "", data) == (6 + 30) / 4
    # Another series inherits nothing.
    assert build_catalog.token_multipliers("gpt-7.2-luna", data) == {}


@pytest.mark.parametrize(
    ("price", "tier"),
    [(9.99, "low"), (10.0, "medium"), (14.99, "medium"), (15.0, "high"), (25.0, "very-high")],
)
def test_the_boundaries_are_inclusive_below(price: float, tier: str) -> None:
    assert build_catalog.cost_tier_for_price(price) == tier


def test_a_routing_rate_places_no_model() -> None:
    attrs = {"id": "auto", "input-price-per-1m": "varies", "output-price-per-1m": "~$1.25"}
    assert build_catalog.cost_tier_for_model(attrs, _data()) is None


def test_the_validators_series_rule_is_the_packages() -> None:
    """build_catalog carries its own copy (the gate runs without the package);
    it must agree with src/roadmodel/series.py on every id the docs name."""
    docs = ROOT / "docs"
    ids = {m["id"] for m in json.loads((docs / "catalog.json").read_text())["models"]}
    ids |= set(json.loads((docs / "benchmarks.json").read_text())["models"])
    tokens = json.loads((docs / "effort-tokens.json").read_text())
    ids |= set(tokens.get("models", {})) | set(tokens.get("derived", {}))
    ids |= {"gpt-oss-20b", "gpt-oss-120b", "claude-opus-5-5", "opus-4.8", "gpt-6.1-sol"}
    for old in ids:
        assert build_catalog.series_version(old) == series.version(old)
        for new in ids:
            assert build_catalog.is_newer_version(old, new) == series.is_newer(old, new), (old, new)


SELECTOR = (ROOT / guard.SELECTOR).read_text()


def test_a_new_estimate_moves_a_model_with_no_price_change_and_the_gate_admits_it() -> None:
    """An estimate (or a token measurement) can move a model's price across a
    boundary while its list prices stand still: --retier places it, and the
    gate admits the move it reads off the same data."""
    docs = build_catalog.PriceData.from_docs()
    mid = next(
        m
        for m, attrs in guard.models(SELECTOR)[0].items()
        if build_catalog.cost_tier_for_model({**attrs, "id": m}, docs) == "low"
        and m not in docs.benchmarks
        and not build_catalog._CITED_AA_INDEX_RE.search(attrs.get("headline-benchmarks", ""))
        and attrs.get("retired-on")
    )
    attrs = {**guard.models(SELECTOR)[0][mid], "id": mid}
    # Draw enough output at max to cross into Very High at these list prices.
    out = float(attrs["output-price-per-1m"].lstrip("$"))
    inp = float(attrs["input-price-per-1m"].lstrip("$"))
    draw = (4 * 25 - 3 * inp) / out + 1
    data = build_catalog.PriceData(
        docs.benchmarks,
        {**docs.estimates, mid: {"effort": "max", "index": 40.0}},
        {
            **docs.effort_tokens,
            "models": {**docs.effort_tokens.get("models", {}), mid: _levels(max=draw)},
        },
    )
    moved, moves = merge_catalog.apply_tier_moves(SELECTOR, data)
    assert moves == [f"{mid}: low -> very-high"]
    spans = guard.models(moved)
    assert guard.tier_moves(
        SELECTOR, guard.models(SELECTOR)[1], moved, spans[1], spans[0], data
    ) == {mid}
    # Without the new draw, the same move is refused.
    with pytest.raises(ValueError, match="selector_tier_requires_review"):
        guard.tier_moves(SELECTOR, guard.models(SELECTOR)[1], moved, spans[1], spans[0], docs)


def test_the_audit_and_the_selector_agree_on_main() -> None:
    """Every current model sits in the block its effort-adjusted price sets."""
    rows = build_catalog.classification_audit(SELECTOR)[2:]
    assert rows and all(row.rstrip(" |").endswith("✓") for row in rows), "\n".join(
        r for r in rows if "✗" in r
    )
