"""Each LMArena figure is read at the effort its own board measured it at, and
COST and BALANCED meet the task's bar whenever a model off the frontier does.

LMArena's boards test a model at an effort of their own choosing: Opus 5.6 ran
at High on WebDev and Agent and at Medium on Text, GPT-6.3 Astra at Max. A row
holds one figure per board under one ``effort``, the highest any source
measured, and the scorer works lower efforts out from there. Read as if every
board had run at that top, Opus 5.6 lost two effort levels it never had (#1891).
"""

from __future__ import annotations

import copy
import importlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from roadmodel import recommend, scoring

ROOT = Path(__file__).resolve().parents[1]
UPDATE_DIR = ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))
from test_ladder_frontier import BENCH, BOTH, CATALOG, _model, _picks  # noqa: E402

fetch: Any = importlib.import_module("fetch_open_benchmarks")
ROWS: dict[str, Any] = json.loads((ROOT / "docs" / "benchmarks.json").read_text())["models"]


def _row(effort: str | None, names: dict[str, str], **evals: float) -> dict[str, Any]:
    return {"effort": effort, "lmarena_names": names, "evaluations": dict(evals)}


# Two models each board measured twice: WebDev's step is 10 a level, Agent's 0.02.
PAIR = {
    **_row(
        "max",
        {"webdev": "Pair (Max)", "agent": "Pair (Max)"},
        lmarena_webdev=1700.0,
        lmarena_agent=0.20,
    ),
    "effort_variants": {
        "high": {"evaluations": {"lmarena_webdev": 1680.0}},
        "medium": {"evaluations": {"lmarena_agent": 0.14}},
    },
}


# --------------------------------------------------------------------------- #
# The effort a board measured at
# --------------------------------------------------------------------------- #


def test_the_effort_label_is_read_as_the_refresh_reads_it() -> None:
    names = [n for row in ROWS.values() for n in (row.get("lmarena_names") or {}).values()]
    names += [
        "Claude Opus 5.6 (Medium)",
        "GPT-5.6 Sol (xHigh, Codex Harness)",
        "Some Model (Extra High)",
        "Some Model (x-high)",
        "some-model-high",
        "some-model-xhigh",
        "some_model_low",
        "Some Model (Minimal)",
        "GLM-5.3-Flash",
        "Gemini 3.5 Flash-Lite",
    ]
    assert len(names) > 20
    for name in names:
        parsed = fetch.parse_effort(name)
        expected = parsed if parsed in scoring.EFFORT_LADDER else None
        assert scoring.named_effort(name) == expected, name
    assert scoring.named_effort(None) is None


def test_every_board_the_refresh_reads_is_mapped() -> None:
    assert scoring.LMARENA_BOARDS == {key: split for split, _, _, key in fetch.LMARENA_SERIES}


def test_a_step_is_the_median_per_level_of_the_models_measured_twice() -> None:
    def twice(top: float, high: float) -> dict[str, Any]:
        row = _row("max", {"agent": "M (Max)"}, lmarena_agent=top)
        return {**row, "effort_variants": {"high": {"evaluations": {"lmarena_agent": high}}}}

    # 0.01, 0.02 and 0.06 a level (High to Max is two).
    steps = scoring.board_effort_steps(
        {"a": twice(0.20, 0.18), "b": twice(0.20, 0.16), "c": twice(0.20, 0.08)}
    )
    assert steps["lmarena_agent"] == pytest.approx(0.02)
    # A board that measured no model twice says nothing about effort.
    assert steps["lmarena_webdev"] == 0.0
    # More effort never counts against a model.
    assert scoring.board_effort_steps({"a": twice(0.10, 0.20)})["lmarena_agent"] == 0.0


def test_each_board_is_moved_from_its_own_effort() -> None:
    # One row, three boards, three efforts: WebDev at High (two levels short of
    # the row's max), Agent at Max (none), Text at Medium, a board with no step.
    mixed = _row(
        "max",
        {"webdev": "Mix (High)", "agent": "Mix (Max)", "text": "Mix (Medium)"},
        lmarena_webdev=1600.0,
        lmarena_agent=0.10,
        lmarena_text=1450.0,
        eci=170.0,
    )
    raw = {"pair": PAIR, "mixed": mixed}
    before = copy.deepcopy(raw)
    evals = scoring.with_unmeasured(raw, {"models": []})["mixed"]["evaluations"]
    assert evals == {
        "lmarena_webdev": 1620.0,
        "lmarena_agent": 0.10,
        "lmarena_text": 1450.0,
        "eci": 170.0,
    }
    assert raw == before  # the layer itself is left as measured


def test_a_name_without_an_effort_and_a_row_without_one_stay_as_measured() -> None:
    raw = {
        "pair": PAIR,
        "unnamed": _row("max", {"webdev": "Unnamed"}, lmarena_webdev=1600.0),
        "no-effort": _row(None, {"webdev": "NoEffort (High)"}, lmarena_webdev=1600.0),
    }
    rows = scoring.with_unmeasured(raw, {"models": []})
    for mid in ("unnamed", "no-effort"):
        assert rows[mid]["evaluations"]["lmarena_webdev"] == 1600.0


def test_a_copied_figure_is_read_at_its_sources_effort_and_an_own_one_at_its_own() -> None:
    # Gem 2 has no index yet: it stands on Gem 1's row (measured at High under
    # a max row), beside its own Agent score, measured at xHigh.
    raw = {
        "pair": PAIR,
        "gem-1": _row(
            "max",
            {"webdev": "Gem 1 (High)", "agent": "Gem 1 (High)"},
            eci=160.0,
            lmarena_webdev=1600.0,
            lmarena_agent=0.10,
        ),
        "gem-2": _row("xhigh", {"agent": "Gem 2 (xHigh)"}, lmarena_agent=0.15),
    }
    catalog = {"models": [{"id": "gem-1", "name": "Gem 1"}, {"id": "gem-2", "name": "Gem 2"}]}
    row = scoring.with_unmeasured(raw, catalog)["gem-2"]
    assert row["inherited_from"] == "gem-1" and row["effort"] == "max"
    assert row["evaluations"]["lmarena_webdev"] == 1620.0  # Gem 1's, from High
    assert row["evaluations"]["lmarena_agent"] == pytest.approx(0.17)  # its own, from xHigh


def test_two_equal_models_measured_at_different_efforts_stand_level() -> None:
    # The same model twice: Alpha measured at Max, Beta at High, two steps lower.
    raw = {
        "pair": PAIR,
        "alpha": _row("max", {"agent": "Alpha (Max)"}, eci=170.0, lmarena_agent=0.30),
        "beta": _row("max", {"agent": "Beta (High)"}, eci=170.0, lmarena_agent=0.26),
    }
    rows = scoring.with_unmeasured(raw, {"models": []})
    assert rows["beta"]["evaluations"]["lmarena_agent"] == pytest.approx(
        rows["alpha"]["evaluations"]["lmarena_agent"]
    )


# --------------------------------------------------------------------------- #
# COST and BALANCED meet the bar
# --------------------------------------------------------------------------- #


def _off_frontier_catalog(nova: bool = True) -> tuple[dict[str, Any], dict[str, Any]]:
    # High multimodal needs 70. Every frontier model rates B (50) and misses
    # it. Astra ($20, S) and Nova ($6, A) reach it from off the frontier:
    # Sonnet and Opus beat both on the index for less.
    cat, bench = copy.deepcopy(CATALOG), copy.deepcopy(BENCH)
    next(m for m in cat["models"] if m["id"] == "astra")["tiers"]["multimodal"] = "S"
    if nova:
        model = _model("nova", "Nova", 3.0, 15.0, "S", "openai")
        model["tiers"]["multimodal"] = "A"
        cat["models"].append(model)
        cat["access_methods"][1]["supports_models"].append("nova")
        bench["nova"] = {"evaluations": {"eci": 54}}
    return cat, bench


def _multimodal(complexity: str, nova: bool = True) -> scoring.Ladder:
    cat, bench = _off_frontier_catalog(nova)
    lad = scoring.ladder(
        scoring.Task("multimodal", complexity), BOTH, catalog=cat, benchmarks=bench
    )
    assert lad is not None
    return lad


def test_cost_and_balanced_leave_a_frontier_that_misses_the_bar() -> None:
    lad = _multimodal("high")
    assert not any(p.candidate.requirement_penalty == 0 for p in lad.points)
    assert lad.bar_off_frontier
    # QUALITY is the specialist, as before; the other two take the cheapest
    # model that reaches the bar instead of a frontier model that does not.
    assert _picks(lad) == {
        "cost": ("Nova", "medium"),
        "balanced": ("Nova", "high"),
        "quality": ("Astra", "xhigh"),
    }
    assert lad.rungs["quality"].specialist
    assert all(r.candidate.requirement_penalty == 0 for r in lad.rungs.values())
    assert [p.candidate.model_id for p in lad.adequate] == ["nova"]


def test_one_model_that_reaches_the_bar_takes_all_three_picks() -> None:
    lad = _multimodal("high", nova=False)
    assert lad.bar_off_frontier
    assert _picks(lad) == {
        "cost": ("Astra", "medium"),
        "balanced": ("Astra", "high"),
        "quality": ("Astra", "xhigh"),
    }


def test_a_frontier_that_meets_the_bar_keeps_cost_and_balanced() -> None:
    lad = _multimodal("medium")
    assert not lad.bar_off_frontier
    on_frontier = {p.candidate.model_id for p in lad.points}
    assert {lad.rungs[t].candidate.model_id for t in ("cost", "balanced")} <= on_frontier
    assert lad.rungs["quality"].specialist


def test_quality_never_moves_when_no_specialist_clears_the_bar() -> None:
    # Everything rates B for multimodal: no model reaches 70, on the frontier
    # or off it, so the strongest frontier point stands alone as before.
    lad = scoring.ladder(
        scoring.Task("multimodal", "high"), BOTH, catalog=CATALOG, benchmarks=BENCH
    )
    assert lad is not None
    assert not lad.bar_off_frontier
    assert {r.candidate.model_name for r in lad.rungs.values()} == {"Opus"}


def test_the_wording_never_puts_an_off_frontier_pick_on_the_frontier() -> None:
    lad = _multimodal("high")
    cost = recommend._rung_pick_sentence(lad, "cost")
    balanced = recommend._rung_pick_sentence(lad, "balanced")
    for text in (cost, balanced):
        assert "none on your cost/quality frontier does" in text
        assert "on your cost/quality frontier that" not in text
        assert "on your cost/quality frontier between" not in text
    assert cost.startswith("Nova is the cheapest model you can run that reaches this task's bar")
    table = scoring.render_ladder_table({"multimodal/high": lad})
    row = next(line for line in table.splitlines() if line.startswith("multimodal/high:"))
    assert "COST = Nova @ Codex · medium (off the frontier)" in row
    assert "BALANCED = Nova @ Codex · high (off the frontier)" in row
    assert "QUALITY = Astra @ Codex · xhigh (top for multimodal work)" in row
    # Where the frontier meets the bar, both keep their place on it.
    usual = _multimodal("medium")
    assert "on your cost/quality frontier that meets" in recommend._rung_pick_sentence(
        usual, "cost"
    )
    row = scoring.render_ladder_table({"multimodal/medium": usual}).splitlines()[-2]
    assert "(off the frontier)" not in row


def test_an_off_frontier_pick_too_small_for_the_material_leaves_the_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lad = _multimodal("high")
    cat, bench = _off_frontier_catalog()
    real = scoring.ladder
    monkeypatch.setattr(
        scoring, "ladder", lambda *a, **k: real(*a, **{**k, "catalog": cat, "benchmarks": bench})
    )
    for small in ("nova", "astra"):  # COST and BALANCED's model, then QUALITY's
        monkeypatch.setattr(scoring, "too_small_for", lambda n, windows=None, s=small: [s])
        monkeypatch.setattr(scoring, "nothing_fits", lambda n, windows=None: False)
        row, report = recommend._fit_row_to_input(lad, 300000, BOTH, None)
        assert report["excluded"] == [small]
        assert small not in {r.candidate.model_id for r in row.rungs.values()}


def test_no_pick_misses_a_bar_another_model_reaches_on_the_shipped_data() -> None:
    text = (ROOT / "docs" / "user-context.example.md").read_text(encoding="utf-8")
    table = scoring.ladder_table(text)
    assert table
    for key, lad in table.items():
        reach = {c.model_id for c in lad.settings if c.requirement_penalty == 0}
        if lad.rungs["quality"].candidate.model_id not in reach:
            continue
        for tier in ("cost", "balanced"):
            assert lad.rungs[tier].candidate.model_id in reach, f"{key} {tier}"
