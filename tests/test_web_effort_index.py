"""The site estimates the AA Index at an unmeasured effort as the scorer does.

/models shows a model's AA Index at every effort it offers: Artificial
Analysis's figure where it ran the model there, else the estimate
web/lib/effort-index.ts estimatedAaIndex reads from the efforts it did, a copy
of scoring.estimated_aa_index. Both copies must give the cases in
web/tests/fixtures/effort-index-cases.json (web/tests/effort-ladder.spec.ts
checks the web's).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from roadmodel import scoring

FIXTURE = (
    Path(__file__).resolve().parents[1] / "web" / "tests" / "fixtures" / "effort-index-cases.json"
)
DOC = json.loads(FIXTURE.read_text(encoding="utf-8"))
ORDER = ["minimal", *scoring.EFFORT_LADDER]


def _bench() -> dict[str, dict]:
    """Each fixture model as an AA row: its top level the headline, the rest
    its effort variants."""
    out = {}
    for mid, levels in DOC["models"].items():
        top = max(levels, key=ORDER.index)
        out[mid] = {
            "aa_effort": top,
            "evaluations": {scoring.FRONTIER_INDEX: levels[top]},
            "effort_variants": {
                lv: {"evaluations": {scoring.FRONTIER_INDEX: v}}
                for lv, v in levels.items()
                if lv != top
            },
        }
    return out


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: f"{c['model']}@{c['level']}")
def test_the_scorer_gives_every_shared_case(case: dict) -> None:
    assert scoring.estimated_aa_index(_bench(), case["model"], case["level"]) == case["expected"]


def test_the_cases_cover_each_branch_of_the_rule() -> None:
    """Read between two measured efforts, moved above and below them all, and
    none: no other model says how two efforts differ, or no ladder effort."""
    models = DOC["models"]
    estimated = [
        c
        for c in DOC["cases"]
        if c["expected"] is not None and c["level"] not in models[c["model"]]
    ]
    rank = ORDER.index

    def between(c: dict) -> bool:
        own = [rank(lv) for lv in models[c["model"]]]
        return min(own) < rank(c["level"]) < max(own)

    assert any(between(c) for c in estimated)
    assert any(
        not between(c) and rank(c["level"]) > max(map(rank, models[c["model"]])) for c in estimated
    )
    assert any(
        not between(c) and rank(c["level"]) < min(map(rank, models[c["model"]])) for c in estimated
    )
    assert any(c["expected"] is None and c["level"] in scoring.EFFORT_LADDER for c in DOC["cases"])


@pytest.mark.parametrize(("value", "expected"), DOC["rounding"])
def test_the_rounding_cases_are_pythons(value: float, expected: float) -> None:
    """web/lib/effort-index.ts round1 copies round(x, 1), ties to the even tenth."""
    assert round(value, 1) == expected
