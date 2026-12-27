"""update/derive_ratings.py — the six measurable ratings as a function of data.

Pure tests over the banding, the derivation, the selector edit, and the
coding S-tier enumeration regeneration, plus the consistency gate: the
committed selector's derived tier-* letters must equal what the committed docs/benchmarks.json derives
(both crons run --write before opening a PR, so this only fails on a hand
edit — and the failure message says how to regenerate).
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "derive_ratings", REPO_ROOT / "update" / "derive_ratings.py"
)
assert _spec is not None and _spec.loader is not None
dr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dr)


def _bench(**rows: dict[str, float | None]) -> dict[str, dict[str, object]]:
    return {cid: {"aa_name": cid, "evaluations": ev} for cid, ev in rows.items()}


SELECTOR = """<selector>
<model-options>
  <tier cost="low">
      <model id="cheap-one" name="Cheap One"
             input-price-per-1m="$0.5" output-price-per-1m="$2"
             tier-coding="B" tier-planning="B" tier-agentic="B"
             tier-multimodal="B" tier-long-context="B" tier-knowledge="B"
             tier-speed="S"
             best-for="placeholder" />
  </tier>
  <tier cost="very-high">
      <model id="leader" name="Leader"
             input-price-per-1m="$10" output-price-per-1m="$50"
             tier-coding="S" tier-planning="S" tier-agentic="S"
             tier-multimodal="S" tier-long-context="S" tier-knowledge="S"
             tier-speed="D"
             best-for="the frontier" />
      <model id="unmeasured" name="Unmeasured"
             input-price-per-1m="$5" output-price-per-1m="$25"
             tier-coding="S" tier-planning="A" tier-agentic="A"
             tier-multimodal="D" tier-long-context="B" tier-knowledge="B"
             tier-speed="B"
             best-for="no AA row" />
  </tier>
</model-options>
<selection-algorithm>
    Guardrails:
      - For PRIMARY = `multimodal`, only consider models with tier-multimodal
        of S or A (currently: stale-name at S).
      - For PRIMARY = `coding` at S-tier requirement, the candidate set is
        leader, unmeasured; cost tie-breaker favors
        unmeasured when the ratings are equivalent for the prompt.
      - Default to something else otherwise.
</selection-algorithm>
</selector>
"""


def test_bands_are_gap_to_leader() -> None:
    assert dr.letter_for_gap(0) == "S"
    assert dr.letter_for_gap(5) == "S"
    assert dr.letter_for_gap(5.1) == "A"
    assert dr.letter_for_gap(15) == "A"
    assert dr.letter_for_gap(15.1) == "B"
    assert dr.letter_for_gap(25) == "B"
    assert dr.letter_for_gap(25.1) == "C"
    assert dr.letter_for_gap(35) == "C"
    assert dr.letter_for_gap(35.1) == "D"
    # Coding and agentic count LMArena points, in wider bands.
    tasks = dr.GAP_BANDS["agentic"]
    assert tasks == dr.GAP_BANDS["coding"]
    gaps = (0, 10, 10.1, 20, 20.1, 30, 30.1, 40, 40.1)
    assert "".join(dr.letter_for_gap(g, tasks) for g in gaps) == "SSAABBCCD"


def test_derive_scales_fractions_to_points_and_skips_nulls() -> None:
    bench = _bench(
        leader={
            "eci": 170.0,
            "gpqa_diamond": 0.95,
            "simpleqa_verified": 0.80,
            "lmarena_webdev": 1800.0,
            "lmarena_agent": 0.30,
        },
        cheap_one={
            "eci": 160.0,
            "gpqa_diamond": 0.80,
            "simpleqa_verified": None,
            "lmarena_webdev": 1600.0,
            "lmarena_agent": None,
        },
    )
    d = dr.derive(bench)
    # ECI gap 10.0 → A.
    assert d["planning"]["cheap_one"]["letter"] == "A"
    # Knowledge composite requires both GPQA Diamond and SimpleQA Verified.
    assert "cheap_one" not in d["knowledge"]
    assert d["knowledge"]["leader"]["value"] == 100.0 and d["knowledge"]["leader"]["letter"] == "S"
    assert "cheap_one" not in d["agentic"]
    # Coding takes both of its parts too: (1800 ÷ 10 + 30) ÷ 2.
    assert "cheap_one" not in d["coding"]
    assert d["coding"]["leader"]["value"] == 105.0 and d["coding"]["leader"]["letter"] == "S"


def test_the_knowledge_composite_is_the_mean_percentile_of_its_parts() -> None:
    bench = _bench(
        a={"gpqa_diamond": 0.90, "simpleqa_verified": 0.10},
        b={"gpqa_diamond": 0.80, "simpleqa_verified": 0.60},
        c={"gpqa_diamond": 0.70, "simpleqa_verified": 0.30},
        d={"gpqa_diamond": 0.95},  # one part only: no composite
    )
    out = dr.with_composites(bench)
    composite = {cid: row["evaluations"].get("knowledge_composite") for cid, row in out.items()}
    # GPQA Diamond ranks a > b > c, SimpleQA Verified ranks b > c > a.
    assert composite == {"a": 0.5, "b": 0.75, "c": 0.25, "d": None}
    assert "knowledge_composite" not in bench["a"]["evaluations"]  # a copy, not a mutation


def test_scores_a_test_cannot_tell_apart_tie() -> None:
    # Two 95% runs of GPQA Diamond's 198 questions stand 2.2 points apart by
    # chance alone; on SimpleQA Verified's 1,000, two 75% runs 1.9.
    assert dr.same_result("gpqa_diamond", 0.96, 0.94)
    assert dr.same_result("gpqa_diamond", 0.94, 0.96)
    assert not dr.same_result("gpqa_diamond", 0.97, 0.94)
    assert dr.same_result("simpleqa_verified", 0.75, 0.735)
    assert not dr.same_result("simpleqa_verified", 0.75, 0.72)
    assert dr.same_result("gpqa_diamond", 1.0, 1.0)
    # A figure with no question count ties only when equal.
    assert not dr.same_result("lmarena_agent", 0.300, 0.301)
    assert set(dr.TEST_QUESTIONS) == {p for parts in dr.COMPOSITES.values() for p in parts}


def test_a_near_tie_counts_half_on_that_test_alone() -> None:
    bench = _bench(
        a={"gpqa_diamond": 0.965, "simpleqa_verified": 0.70},
        b={"gpqa_diamond": 0.955, "simpleqa_verified": 0.90},
        c={"gpqa_diamond": 0.80, "simpleqa_verified": 0.30},
    )
    out = dr.with_composites(bench)
    composite = {cid: row["evaluations"]["knowledge_composite"] for cid, row in out.items()}
    # GPQA Diamond ties a and b above c (0.75 each); SimpleQA Verified ranks b > a > c.
    assert composite == {"a": 0.625, "b": 0.875, "c": 0.0}


def test_coding_is_the_mean_of_both_boards_in_points() -> None:
    bench = _bench(
        a={"lmarena_webdev": 1800.0, "lmarena_agent": 0.30},
        b={"lmarena_webdev": 1700.0, "lmarena_agent": 0.20},
        c={"lmarena_webdev": 1500.0, "lmarena_agent": -0.10},
        d={"lmarena_webdev": 1900.0},  # one part only: no composite
    )
    out = dr.with_composites(bench)
    points = {cid: row["evaluations"].get("coding_points") for cid, row in out.items()}
    assert points == {"a": 105.0, "b": 95.0, "c": 70.0, "d": None}
    rows = dr.derive(bench)["coding"]
    # A gap on a band's edge keeps the better letter.
    assert {cid: (r["gap"], r["letter"]) for cid, r in rows.items()} == {
        "a": (0.0, "S"),
        "b": (10.0, "S"),
        "c": (35.0, "C"),
    }


def test_plan_apply_and_enumeration_round_trip() -> None:
    index = "eci"
    bench = _bench(
        leader={
            "gpqa_diamond": 0.95,
            "simpleqa_verified": 0.80,
            "lmarena_webdev": 1800.0,
            "lmarena_agent": 0.30,
            index: 170.0,
        },
        **{
            "cheap-one": {
                "gpqa_diamond": 0.70,
                "simpleqa_verified": 0.40,
                "lmarena_webdev": 1500.0,
                "lmarena_agent": 0.10,
                index: 140.0,  # gap 30 → C on ECI bands (5/15/25/35)
            }
        },
    )
    changes, unmeasured = dr.plan_changes(SELECTOR, bench)
    by = {(c["id"], c["category"]): (c["from"], c["to"]) for c in changes}
    # Placeholder B → derived C on planning; the leader keeps its S everywhere.
    assert by[("cheap-one", "planning")] == ("B", "C")  # gap 30
    # 20 points behind on Agent is A; 25 on the mean of both boards holds its B.
    assert by[("cheap-one", "agentic")] == ("B", "A")
    assert ("cheap-one", "coding") not in by
    # Knowledge is by rank: second of two measured holds its B.
    assert ("cheap-one", "knowledge") not in by
    assert not any(c["id"] == "leader" for c in changes)
    # The unmeasured model is reported and keeps its estimates, except that
    # an S takes a measurement.
    assert all("unmeasured" in ids for ids in unmeasured.values())
    assert [(c["category"], c["from"], c["to"]) for c in changes if c["id"] == "unmeasured"] == [
        ("coding", "S", "A")
    ]

    updated = dr.apply_changes(SELECTOR, changes)
    tiers = dr.current_tiers(updated)
    assert tiers["cheap-one"]["planning"] == "C"
    assert tiers["unmeasured"]["coding"] == "A"
    # An S in speed takes a measurement too.
    assert by[("cheap-one", "speed")] == ("S", "A") and tiers["cheap-one"]["speed"] == "A"
    # Untouched curated attributes survive verbatim.
    assert 'tier-long-context="B"' in updated and 'tier-multimodal="D"' in updated
    assert dr.plan_changes(updated, bench)[0] == []

    # The coding S-tier enumeration lists every tier-coding="S" model,
    # cheapest first, with the cheapest as the tie-breaker.
    regen = dr.regenerate_coding_enumeration(updated)
    assert (
        "the candidate set is\n        leader; cost tie-breaker favors\n"
        "        leader when the ratings are equivalent for the prompt."
    ) in regen
    assert dr.regenerate_coding_enumeration(regen) == regen
    # The multimodal list: every S, then every A, each cheapest first.
    multimodal = dr.regenerate_multimodal_enumeration(regen)
    assert "of S or A (currently: leader at S).\n" in multimodal
    assert dr.regenerate_multimodal_enumeration(multimodal) == multimodal


def test_report_names_changes_caps_and_estimates() -> None:
    bench = _bench(**{"cheap-one": {"eci": 150.0}})
    changes, unmeasured = dr.plan_changes(SELECTOR, bench)
    text = dr.render_report(changes, unmeasured, {"cheap-one": "Cheap One"})
    assert (
        "| Cheap One | planning | Epoch Capabilities Index | 150.0 | 150.0 | 0.0 | — | B | **S** |"
        in text
    )
    # Every unmeasured S in a derived category is capped, and said so.
    assert "- leader: coding S → A" in text and "- unmeasured: coding S → A" in text
    assert "- leader: planning S → A" in text
    assert "**multimodal, long-context**: always curated" in text or "**multimodal**" in text
    assert "speed = output tokens/s, S ≥ 150, A ≥ 100, B ≥ 50, C ≥ 25, else D" in text
    assert "planning, multimodal" not in text
    # Names come from the catalog map when present, else the id.
    assert "**coding**: Cheap One, leader, unmeasured" in text


def test_knowledge_letters_by_rank_hold_the_spread() -> None:
    """Of every 40 measured models: 8 S, 19 A, 6 B, 2 C, the rest D — by rank
    on the evidence, whatever its scale."""
    assert set(dr.RANK_SHARES) == {"knowledge"}
    shares = dr.RANK_SHARES["knowledge"]
    n = 40
    letters = [dr.letter_for_rank(better, 1, n, shares) for better in range(n)]
    assert [letters.count(x) for x in "SABCD"] == [8, 19, 6, 2, 5]
    assert letters == sorted(letters, key="SABCD".index)
    # A tie group shares its mean position, so it never splits: eight models
    # tied at the bottom of 40 (positions 32–39) are all D.
    assert dr.letter_for_rank(32, 8, n, shares) == "D"
    # The top-ranked model is S however few are measured.
    assert dr.letter_for_rank(0, 1, 2, shares) == "S"
    assert dr.letter_for_rank(1, 1, 2, shares) == "B"


def test_derive_reports_a_rank_for_knowledge_and_a_gap_for_the_rest() -> None:
    bench = _bench(
        **{
            f"m{i:02d}": {"gpqa_diamond": 0.9 - i / 100, "simpleqa_verified": 0.8 - i / 100}
            for i in range(40)  # m00 best
        }
    )
    d = dr.derive(bench)["knowledge"]
    # A point apart is a near-tie: m00 ties the next three on GPQA Diamond and
    # the next one on SimpleQA Verified, half a win each, and still leads.
    top = pytest.approx(100 * ((36 + 3 / 2) / 39 + (38 + 1 / 2) / 39) / 2)
    assert d["m00"] == {
        "value": top,
        "leader": top,
        "gap": 0.0,
        "rank": 1,
        "of": 40,
        "letter": "S",
    }
    assert d["m07"]["letter"] == "S" and d["m08"]["letter"] == "A"
    assert d["m26"]["letter"] == "A" and d["m27"]["letter"] == "B"
    assert d["m34"]["letter"] == "C" and d["m35"]["letter"] == "D"
    agentic = dr.derive(_bench(a={"lmarena_agent": 0.3}, b={"lmarena_agent": 0.17}))["agentic"]
    assert agentic["b"] == {"value": 17.0, "leader": 30.0, "gap": 13.0, "letter": "A"}


def test_near_ties_share_a_letter() -> None:
    """By rank, 0.20 was B, 0.17 C and -0.01 D while 24 models were measured."""
    field = {f"m{i}": {"lmarena_agent": 0.42 - i / 100} for i in range(20)}
    rows = dr.derive(_bench(**field, a={"lmarena_agent": 0.20}, b={"lmarena_agent": 0.17}))
    assert rows["agentic"]["a"]["letter"] == rows["agentic"]["b"]["letter"] == "B"


def _line_field(**extra: dict[str, float | None]) -> dict[str, dict[str, object]]:
    """Nine models on one line: 0.01 of LMArena Agent a point of ECI."""
    line = {f"m{i}": {"eci": 140.0 + 2 * i, "lmarena_agent": 0.10 + 0.02 * i} for i in range(9)}
    return _bench(**line, **extra)


def test_index_lines_ignore_an_outlier_and_need_enough_models() -> None:
    bench = _line_field(odd={"eci": 141.0, "lmarena_agent": 0.90}, few={"gpqa_diamond": 0.9})
    lines = dr.index_lines(bench)
    assert set(lines) == {"lmarena_agent"}  # one GPQA Diamond result is no line
    line = lines["lmarena_agent"]
    assert line.at(145.0) == 0.15
    assert line.best == 0.90
    # Never above the best measured, and WebDev to a tenth.
    assert dr.IndexLine("lmarena_agent", -1.3, 0.01, 0.26).at(170.0) == 0.26
    assert dr.IndexLine("lmarena_webdev", 100.0, 10.0, 2000.0).at(150.123) == 1601.2
    # An accuracy stops at 0; an Agent score can be negative.
    assert dr.IndexLine("simpleqa_verified", -3.25, 0.02, 0.9).at(150.0) == 0.0
    assert dr.IndexLine("lmarena_agent", -3.25, 0.02, 0.9).at(150.0) == -0.25
    # A figure that falls as ECI rises says nothing.
    falling = {f"m{i}": {"eci": 140.0 + i, "lmarena_agent": 0.5 - i / 100} for i in range(9)}
    assert dr.index_lines(_bench(**falling)) == {}


def test_a_missing_figure_comes_from_the_launch_table_then_from_eci() -> None:
    lines = dr.index_lines(_line_field())
    guess = {"index": 150.0, "figures": {"lmarena_agent": 0.05}}
    # Epoch AI measured it: its own ECI places it, and the launch table is not read.
    measured = {"evaluations": {"eci": 144.0}}
    assert dr.filled_figures(measured, guess, lines) == {"eci": 144.0, "lmarena_agent": 0.14}
    # No measured ECI: the launch table first, then the line at its estimate.
    assert dr.filled_figures(None, guess, lines) == {"eci": 150.0, "lmarena_agent": 0.05}
    assert dr.filled_figures(None, {"index": 150.0}, lines)["lmarena_agent"] == 0.2
    # A measured figure always stands, and with no ECI at all nothing is filled.
    row = {"evaluations": {"lmarena_agent": 0.01}}
    assert dr.filled_figures(row, {"index": 150.0}, lines)["lmarena_agent"] == 0.01
    assert dr.filled_figures(row, None, lines) == {"lmarena_agent": 0.01}


def test_a_partly_measured_model_takes_an_estimate_not_its_old_letter() -> None:
    """Gemini 3.5 Flash-Lite, measured on ECI alone, kept a leftover B in
    coding above Gemini 3.8 Flash's measured C at a higher ECI (2026-12-26)."""
    field = {
        cid: {**row, "evaluations": {**row["evaluations"], "lmarena_webdev": 1500.0 + 20 * i}}  # type: ignore[dict-item]
        for i, (cid, row) in enumerate(_line_field().items())
    }
    field["lite"] = {"aa_name": "lite", "evaluations": {"eci": 130.0}}
    letters = dr.estimated_letters(field, {}, set(field))
    # 0.00 of Agent and 1400 of WebDev, 26 and 26 points behind on each half.
    assert letters == {"lite": {"coding": "B", "agentic": "B"}}
    # Placed alone, it moves no measured model.
    without = dr.derive({k: v for k, v in field.items() if k != "lite"})
    assert {c: rows for c, rows in dr.derive(field).items() if c == "coding"}["coding"] == without[
        "coding"
    ]


def test_an_effort_never_measured_reads_the_missing_figure_at_its_own_eci() -> None:
    bench = _line_field()
    bench["cheap-one"] = {
        "effort": "high",
        "evaluations": {"eci": 150.0},
        "effort_variants": {"medium": {"evaluations": {"eci": 146.0}}},
    }
    selector = SELECTOR
    for i in range(9):
        selector = selector.replace(
            "  </tier>\n  <tier",
            f'      <model id="m{i}" name="M{i}" output-price-per-1m="$1" />\n  </tier>\n  <tier',
        )
    figures = dr.effort_figures(selector, bench, {})["cheap-one"]
    assert figures["medium"] == {"eci": 146.0, "lmarena_agent": 0.16}


def test_a_retired_models_row_never_shifts_a_letter() -> None:
    """A retired model keeps its selector element and, for a day, its
    benchmark row; ranks and leaders use the catalog's live models only."""
    retired = SELECTOR.replace(
        'id="unmeasured" name="Unmeasured"',
        'id="unmeasured" name="Unmeasured" retired-on="2026-10-01"',
    )
    assert dr.live_ids(retired) == {"cheap-one", "leader"}
    bench = _bench(
        leader={"eci": 160.0},
        **{"cheap-one": {"eci": 148.0}},
        unmeasured={"eci": 190.0},  # would lead ECI if it counted
    )
    changes, _ = dr.plan_changes(retired, bench)
    by = {(c["id"], c["category"]): c for c in changes}
    assert by[("cheap-one", "planning")]["leader"] == 160.0
    assert ("leader", "planning") not in by  # still the leader: S


def _ts_block(source: str, name: str) -> str:
    """The body of `export const <name> ... = { ... };` in a TypeScript file."""
    m = re.search(rf"export const {name}\b.*?= \{{(.*?)\n\}};", source, re.S)
    assert m, f"{name} not found"
    return m.group(1)


def test_web_and_scoring_mirror_the_derivation() -> None:
    """The /models tooltips (web/lib/benchmark-grid.ts) must explain the rule
    the letters follow, and the scoring core must read the same evidence."""
    from roadmodel import scoring

    grid = (REPO_ROOT / "web" / "lib" / "benchmark-grid.ts").read_text(encoding="utf-8")
    gaps = _ts_block(grid, "GAP_DERIVATION")
    assert set(re.findall(r"\n  (\w+): \[", gaps)) == set(dr.GAP_BANDS)
    for cat, expected in dr.GAP_BANDS.items():
        body = re.search(rf"\n  {cat}: \[(.*?)\],", gaps, re.S)
        assert body, f"GAP_DERIVATION lacks {cat}"
        bands = re.findall(r'\{ max: (\d+), letter: "([SABCD])" \}', body.group(1))
        assert [(float(m), letter) for m, letter in bands] == expected
    scales = re.findall(r"(\w+): ([\d.]+),", _ts_block(grid, "POINT_SCALES"))
    assert {key: float(v) for key, v in scales} == dr.POINT_SCALES
    questions = re.findall(r"(\w+): (\d+),", _ts_block(grid, "TEST_QUESTIONS"))
    assert {key: int(n) for key, n in questions} == dr.TEST_QUESTIONS
    inputs = (REPO_ROOT / "web" / "lib" / "grade-inputs.ts").read_text(encoding="utf-8")
    line_min = re.search(r"export const LINE_MIN = (\d+);", inputs)
    assert line_min and int(line_min.group(1)) == dr.LINE_MIN
    letter_figures = re.search(
        r"LETTER_FIGURES: readonly BenchKey\[\] =\s*\[(.*?)\];", inputs, re.S
    )
    assert letter_figures
    assert tuple(re.findall(r'"(\w+)"', letter_figures.group(1))) == dr.LETTER_FIGURES
    out_of = re.search(r"export const RANK_OUT_OF = (\d+);", grid)
    assert out_of and out_of.group(1) == str(dr.RANK_OUT_OF)
    ranks = _ts_block(grid, "RANK_DERIVATION")
    assert set(re.findall(r"\n  (\w+): \[", ranks)) == set(dr.RANK_SHARES)
    for cat, shares in dr.RANK_SHARES.items():
        body = re.search(rf"\n  {re.escape(cat)}: \[(.*?)\],", ranks, re.S)
        assert body, f"RANK_DERIVATION lacks {cat}"
        pairs = re.findall(r'letter: "([SABCD])", count: (\d+)', body.group(1))
        assert [(letter, int(c)) for letter, c in pairs] == shares
    speed = re.search(r"export const SPEED_BANDS.*?= \[(.*?)\n\];", grid, re.S)
    assert speed, "SPEED_BANDS not found"
    pairs = re.findall(r'least: (\d+), letter: "([SABCD])"', speed.group(1))
    assert [(float(least), letter) for least, letter in pairs] == dr.SPEED_BANDS
    rows = (REPO_ROOT / "web" / "lib" / "catalog-models.ts").read_text(encoding="utf-8")
    hosts = re.search(r"const HOST_METHODS: readonly string\[\] = \[(.*?)\];", rows)
    assert hosts and tuple(re.findall(r'"([\w-]+)"', hosts.group(1))) == dr.HOST_METHODS
    ceiling = re.search(r'export const ESTIMATE_CEILING: Rating = "([SABCD])";', grid)
    assert ceiling and ceiling.group(1) == dr.ESTIMATE_CEILING
    composites = _ts_block(grid, "COMPOSITE_DERIVATION")
    pairs_of = {**dr.COMPOSITES, **dr.POINT_MEANS}
    for cat, (key, _scale, _label) in dr.CATEGORY_EVIDENCE.items():
        # The scoring core reads the same evidence, and ranks on coding's two
        # boards what the letter averages in points.
        scored = scoring.CATEGORY_EVIDENCE[cat]
        assert scored == ("coding_composite" if key == "coding_points" else key)
        if key in pairs_of:
            # Two benchmarks: the same pair in the scoring core and on the page.
            parts = pairs_of[key]
            assert scoring.COMPOSITES[scored] == parts
            body = re.search(
                rf"\n  {re.escape(cat)}: \{{.*?parts: \[(.*?)\] \}},", composites, re.S
            )
            assert body, f"COMPOSITE_DERIVATION lacks {cat}"
            assert tuple(re.findall(r'"(\w+)"', body.group(1))) == parts
        else:
            # A single evidence column carries the category's `category` tag.
            block = re.search(rf'key: "{key}",(.*?)\n  \}}', grid, re.S)
            assert block and f'category: "{cat}"' in block.group(1), f"{key} is not tagged {cat}"
    assert set(dr.RANK_SHARES) <= scoring.RANK_SCALED
    derived = re.search(r"export const DERIVED_CATEGORIES[^\[]*\[(.*?)\]\);", grid, re.S)
    assert derived, "DERIVED_CATEGORIES not found"
    assert set(re.findall(r'"([a-z-]+)"', derived.group(1))) == set(dr.CATEGORY_EVIDENCE)


def test_every_committed_task_letter_has_a_figure_behind_it() -> None:
    """No live model with an ECI, measured or estimated, keeps a letter nothing
    derives: the leftovers that put a weaker model's letter above a stronger one's."""
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    layer = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    moved = dr.at_row_effort(layer)
    estimates = dr.estimates_at_row_effort(dr.load_estimates(), layer, moved)
    live = dr.live_ids(selector)
    measured = dr.derive({cid: row for cid, row in moved.items() if cid in live})
    estimated = dr.estimated_letters(moved, estimates, live)
    for mid in live:
        if dr.INDEX_KEY not in dr.filled_figures(moved.get(mid), estimates.get(mid), {}):
            continue
        for cat in ("coding", "planning", "agentic", "knowledge"):
            assert mid in measured[cat] or cat in estimated.get(mid, {}), f"{mid} {cat}"


def test_committed_selector_matches_committed_benchmark_layer() -> None:
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    bench = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    changes, _ = dr.plan_changes(selector, bench)
    assert changes == [], (
        "docs/model-selector.txt disagrees with docs/benchmarks.json on derived ratings: "
        + "; ".join(f"{c['id']} {c['category']} {c['from']}→{c['to']}" for c in changes)
        + " — run: python update/derive_ratings.py --write && python update/render_md.py && python update/build_catalog.py"
    )
    # And both letter-driven enumerations are exactly the regeneration.
    assert dr.regenerate_coding_enumeration(selector) == selector
    assert dr.regenerate_multimodal_enumeration(selector) == selector
    # No derived category holds an unmeasured S.
    assert not [c for c in changes if c.get("capped")]


def test_planning_letters_the_gap_to_the_leader_on_the_aa_intelligence_index() -> None:
    """Planning reads the Epoch Capabilities Index (ECI), in index points (no
    scaling), banded by gap to leader (5/15/25/35)."""
    key = "eci"
    assert dr.CATEGORY_EVIDENCE["planning"] == (key, 1.0, "Epoch Capabilities Index")
    bench = _bench(
        opus={key: 175.0},
        astra={key: 170.1},  # gap 4.9
        sol={key: 169.2},  # gap 5.8
        gemini={key: 157.1},  # gap 17.9
        haiku={key: 146.3},  # gap 28.7
        nano={key: 135.4},  # gap 39.6
        unmeasured={key: None},
    )
    letters = {cid: row["letter"] for cid, row in dr.derive(bench)["planning"].items()}
    assert letters == {
        "opus": "S",
        "astra": "S",
        "sol": "A",
        "gemini": "B",
        "haiku": "C",
        "nano": "D",
    }
    # Multimodal and long-context stay curated: nothing derives them.
    assert "multimodal" not in dr.CATEGORY_EVIDENCE
    assert "long-context" not in dr.CATEGORY_EVIDENCE


def _timed(**speeds: float | None) -> dict[str, dict[str, object]]:
    return {
        mid.replace("_", "-"): {"evaluations": {}, "median_output_tokens_per_second": v}
        for mid, v in speeds.items()
    }


def _speed_selector(*models: tuple[str, str, str], methods: str = "") -> str:
    """A selector of (id, speed letter, extra attributes) models."""
    rows = "\n".join(
        f'      <model id="{mid}" name="{mid}" tier-speed="{letter}" {extra}/>'
        for mid, letter, extra in models
    )
    return f"<model-options>\n{rows}\n</model-options>\n{methods}"


def _speeds(selector: str, bench: dict[str, dict[str, object]]) -> dict[str, tuple[str, str]]:
    """{id: (from, to)} for each speed letter plan_changes would move."""
    changes, _ = dr.plan_changes(selector, bench, {})
    return {c["id"]: (c["from"], c["to"]) for c in changes if c["category"] == "speed"}


def test_speed_letters_the_measured_tokens_per_second_in_fixed_bands() -> None:
    assert [dr.letter_for_speed(v) for v in (374, 150, 149.9, 100, 99.9, 50, 49.9, 25, 24.9)] == [
        *"SSAABBCCD"
    ]
    # Opus 5.5 held D at 97 tokens/s while Grok 4.7 held B at 64 (2026-12).
    selector = _speed_selector(("opus-5", "D", ""), ("grok-4", "B", ""))
    assert _speeds(selector, _timed(opus_5=96.7, grok_4=64.4)) == {"opus-5": ("D", "B")}


def test_an_untimed_model_takes_the_speed_of_the_version_it_follows() -> None:
    """The newest earlier version AA timed, skipping one it did not (0 is "not
    measured"), and only within the series; then, with no such version, the
    model its maker shut down for it."""
    selector = _speed_selector(("fable-5.2", "D", ""), ("carbon", "D", ""), ("luna-5.2", "D", ""))
    bench = _timed(**{"fable-4": 160.0, "fable-5": 69.2, "fable-5.1": 0, "argon": 81.0})
    assert _speeds(selector, bench) == {"fable-5.2": ("D", "B")}
    gone = ("argon", "B", 'superseded-by="carbon" shutdown-on="2026-12-15" retired-on="2026-12-15"')
    selector = _speed_selector(("carbon", "D", ""), gone)
    assert _speeds(selector, bench) == {"carbon": ("D", "B")}


def test_a_model_displaced_only_on_price_and_score_lends_no_speed() -> None:
    """DeepSeek-Flash displaced V4-Pro, a slower kind of model: its 73 tokens/s
    are no estimate of Flash's, so Flash keeps its letter."""
    gone = (
        "v4-pro",
        "C",
        'superseded-by="flash" superseded-on="2026-10-02" retired-on="2026-11-12"',
    )
    assert _speeds(_speed_selector(("flash", "A", ""), gone), _timed(v4_pro=73.5)) == {}


def test_a_speed_letter_with_nothing_behind_it_stops_at_a() -> None:
    selector = _speed_selector(("composer", "S", ""), ("spark", "B", ""))
    assert _speeds(selector, {}) == {"composer": ("S", "A")}


def test_a_host_served_or_retired_model_keeps_its_speed_letter() -> None:
    """Groq sets gpt-oss's speed, so AA's figure for another endpoint does not
    letter it; a retired model's letters are the record of what it was."""
    methods = '<method id="groq-api" supports-models="gpt-oss-20b,gpt-oss-120b" />'
    selector = _speed_selector(
        ("gpt-oss-20b", "S", ""), ("old", "D", 'retired-on="2026-12-08"'), methods=methods
    )
    assert dr.host_served(selector) == {"gpt-oss-20b", "gpt-oss-120b"}
    assert _speeds(selector, _timed(gpt_oss_20b=137.7, old=200.0)) == {}


def test_the_committed_speed_letters_follow_the_rule() -> None:
    """Every live model's speed letter is its own tokens/s, the figure of the
    model it follows, or (with neither) at most A; only a host's models are
    exempt."""
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    bench = dr.with_speeds(
        json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    )
    tiers, hosted = dr.current_tiers(selector), dr.host_served(selector)
    assert hosted and hosted <= set(tiers)
    for mid in dr.live_ids(selector) - hosted:
        source = (
            mid
            if mid in bench and dr.points(bench[mid], "speed") is not None
            else dr.speed_source(mid, bench, dr.shut_down_for(selector))
        )
        if source is None:
            assert tiers[mid]["speed"] != "S", mid
        else:
            assert tiers[mid]["speed"] == dr.letter_for_speed(dr.points(bench[source], "speed")), (
                mid
            )


def test_a_lower_effort_is_lettered_against_the_live_headline_field() -> None:
    """A model's figures at another effort take its headline row's place among
    the live models and earn the letter derive() gives them there: measured run at
    that effort, and between two runs a figure read between them."""
    bench = {
        "leader": {
            "epoch_model": "leader",
            "evaluations": {"eci": 170.0},
            "effort": "max",
            "effort_variants": {"low": {"evaluations": {"eci": 130.0}}},
        },
        "cheap-one": {"epoch_model": "cheap-one", "evaluations": {"eci": 150.0}},
    }
    letters = dr.effort_letters(SELECTOR, bench, {})
    # At low the leader reads 130 against cheap-one's 150: 20 behind (B on
    # 5/15/25/35 bands). Medium 140 (gap 10 → A), high 150 (S), xhigh 160 (S).
    assert letters == {
        "leader": {
            "low": {"planning": "B"},
            "medium": {"planning": "A"},
            "high": {"planning": "S"},
            "xhigh": {"planning": "S"},
        }
    }


def test_an_effort_beyond_every_run_moves_by_the_median_shift() -> None:
    """Below every effort measured for a model, a figure is its nearest run moved
    by the median shift between those two efforts across the other models
    measured at both (scoring.estimated_aa_index), so its letter moves with it."""
    index = "eci"
    bench = {
        "leader": {"epoch_model": "leader", "effort": "max", "evaluations": {index: 168.0}},
        "cheap-one": {
            "epoch_model": "cheap-one",
            "effort": "max",
            "evaluations": {index: 160.0},
            "effort_variants": {"low": {"evaluations": {index: 140.0}}},
        },
    }
    figures = dr.effort_figures(SELECTOR, bench, {})
    # cheap-one drops 20 from max to low, so leader does too: 168 → 148. No
    # model measured at medium, high or xhigh says how far it drops there.
    assert figures["leader"] == {"low": {index: 148.0}}
    # cheap-one reads between its two runs.
    assert figures["cheap-one"] == {
        "low": {index: 140.0},
        "medium": {index: 145.0},
        "high": {index: 150.0},
        "xhigh": {index: 155.0},
    }
    # At headline (168) leader is S; at low, 148 against cheap-one's 160 is 12
    # behind: A.
    assert dr.effort_letters(SELECTOR, bench, {})["leader"] == {"low": {"planning": "A"}}


def test_an_unmeasured_model_is_lettered_below_its_estimates_effort() -> None:
    """A new series without open-benchmark scores stands on roadmodel's estimate
    at its top effort; below it every figure moves by the median shift."""
    index = "eci"
    bench = {
        "leader": {
            "epoch_model": "leader",
            "effort": "max",
            "evaluations": {index: 170.0, "lmarena_agent": 0.60},
            "effort_variants": {
                "high": {"evaluations": {index: 166.0, "lmarena_agent": 0.56}},
                "low": {"evaluations": {index: 150.0, "lmarena_agent": 0.40}},
            },
        },
        "cheap-one": {"epoch_model": "cheap-one", "evaluations": {index: 140.0}},
    }
    estimates = {
        "unmeasured": {
            "index": 168.0,
            "band": 3.0,
            "effort": "high",
            "figures": {"lmarena_agent": 0.50},
        }
    }
    figures = dr.effort_figures(SELECTOR, bench, estimates)
    # high → low moves leader 16 index points and 0.16 on lmarena_agent.
    assert figures["unmeasured"] == {"low": {index: 152.0, "lmarena_agent": 0.34}}
    letters = dr.effort_letters(SELECTOR, bench, estimates)
    # 152 against leader's 170: 18 behind (B); agentic 2nd of 2 measured: B.
    assert letters["unmeasured"] == {"low": {"planning": "B", "agentic": "B"}}
    # Without an estimate it has no figures, and keeps its headline letters.
    assert "unmeasured" not in dr.effort_letters(SELECTOR, bench, {})


def test_a_later_version_reads_its_predecessors_runs_moved_to_its_estimate() -> None:
    """A later version stands on its predecessor's runs, each figure moved by
    the gap between its estimate and the predecessor's headline run."""
    index = "eci"
    selector = SELECTOR.replace('id="unmeasured"', 'id="leader-2"')
    bench = {
        "leader": {
            "epoch_model": "leader",
            "effort": "max",
            "evaluations": {index: 160.0, "gpqa_diamond": 0.60},
            "effort_variants": {"low": {"evaluations": {index: 140.0, "gpqa_diamond": 0.30}}},
        },
    }
    estimates = {
        "leader-2": {
            "index": 164.0,
            "band": 3.0,
            "effort": "max",
            "figures": {"gpqa_diamond": 0.64},
        }
    }
    figures = dr.effort_figures(selector, bench, estimates)["leader-2"]
    assert figures["low"] == {index: 144.0, "gpqa_diamond": 0.34}
    assert figures["medium"] == {index: 149.0, "gpqa_diamond": 0.415}


def test_effort_letters_read_the_aa_index_recommend_prints() -> None:
    """At every effort a live model is lettered at, the planning figure is the
    AA Index /recommend prints for it there (scoring.ladder_aa): its letters
    and its AA Index move together."""
    from roadmodel import scoring

    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    bench = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    catalog = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())
    ladder = scoring.with_estimates(scoring.inherit_unmeasured(bench, catalog), catalog)
    figures = dr.effort_figures(selector, bench)
    checked = 0
    for mid, levels in figures.items():
        for level, figs in levels.items():
            printed, _ = scoring.ladder_aa(ladder, mid, level)
            assert printed is not None, (mid, level)
            assert abs(printed - figs[dr.INDEX_KEY]) <= 0.15, (mid, level, printed, figs)
            checked += 1
    assert checked >= 50


def test_committed_effort_ratings_match_the_derivation() -> None:
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    bench = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    committed = (REPO_ROOT / "docs" / "effort-ratings.json").read_text()
    assert committed == dr.render_effort_ratings(dr.effort_letters(selector, bench)), (
        "docs/effort-ratings.json is stale — run: python update/derive_ratings.py --write"
    )


def test_an_unmeasured_model_is_lettered_on_its_estimate_s_included() -> None:
    """roadmodel's launch-table estimate of each category's evidence letters an
    unmeasured model by the same rules. Each estimate is placed alone, so it
    moves no measured model's letter."""
    index = "eci"
    bench = _bench(
        **{
            "leader": {
                index: 170.0,
                "gpqa_diamond": 0.90,
                "simpleqa_verified": 0.80,
                "lmarena_webdev": 1800.0,
                "lmarena_agent": 0.60,
            },
            "cheap-one": {
                index: 140.0,
                "gpqa_diamond": 0.60,
                "simpleqa_verified": 0.30,
                "lmarena_webdev": 1500.0,
                "lmarena_agent": 0.20,
            },
        }
    )
    estimates = {
        "unmeasured": {
            "index": 168.0,  # gap 2: S
            "band": 3.0,
            "method": "anchors",
            "figures": {"gpqa_diamond": 0.70, "simpleqa_verified": 0.40},  # 2nd of 3 -> A
        }
    }
    letters = dr.estimated_letters(bench, estimates, {"leader", "cheap-one", "unmeasured"})
    assert letters == {"unmeasured": {"planning": "S", "knowledge": "A"}}
    changes, unmeasured = dr.plan_changes(SELECTOR, bench, estimates)
    by = {(c["id"], c["category"]): (c["from"], c["to"]) for c in changes}
    # Its planning A becomes S: an estimated S stands.
    assert by[("unmeasured", "planning")] == ("A", "S")
    # Categories it has no estimate for keep their letter, capped at A.
    assert by[("unmeasured", "coding")] == ("S", "A")
    assert "unmeasured" in unmeasured["coding"] and "unmeasured" not in unmeasured["planning"]
    # The measured models' letters are the same with and without it.
    without = {
        (c["id"], c["category"]): c["to"]
        for c in dr.plan_changes(SELECTOR, bench, {})[0]
        if c["id"] != "unmeasured"
    }
    assert {k: v for k, v in by.items() if k[0] != "unmeasured"} == {
        k: (by[k][0], v) for k, v in without.items()
    }
    report = dr.render_report(changes, unmeasured, {"unmeasured": "Unmeasured"})
    assert "- Unmeasured: planning A → S" in report


def test_a_measured_model_ignores_an_estimate() -> None:
    index = "eci"
    bench = _bench(**{"leader": {index: 170.0}, "unmeasured": {index: 120.0}})
    estimates = {"unmeasured": {"index": 169.0, "band": 3.0, "method": "anchors"}}
    assert dr.estimated_letters(bench, estimates, {"leader", "unmeasured"}) == {}


def test_estimated_extra_letters_fill_multimodal_and_speed() -> None:
    """Fallback multimodal/speed letters from docs/index-estimates.json apply
    to unmeasured models without affecting measured ones."""
    index = "eci"
    bench = _bench(**{"leader": {index: 60.0}, "cheap-one": {index: 30.0}})
    estimates = {
        "unmeasured": {
            "index": 58.0,
            "band": 6.0,
            "method": "prior",
            "letters": {"multimodal": "C", "speed": "A"},
        },
        "leader": {
            "index": 10.0,
            "band": 6.0,
            "method": "prior",
            "letters": {"multimodal": "D", "speed": "D"},
        },
    }
    changes, _ = dr.plan_changes(SELECTOR, bench, estimates)
    by = {
        (c["id"], c["category"]): (c["from"], c["to"], c.get("estimated", False)) for c in changes
    }
    assert by[("unmeasured", "multimodal")] == ("D", "C", True)
    assert by[("unmeasured", "speed")] == ("B", "A", True)
    assert ("leader", "multimodal") not in by
    assert ("leader", "speed") not in by


def test_effort_figures_clamp_fractions_and_keep_sub_efforts_monotone() -> None:
    """An inverted single-model variant (xhigh > max) must never push estimated
    accuracy fractions above 1.0 or raise a lower effort above its headline, and
    cross-level shifts must stay non-decreasing across low..max."""
    bench = {
        "leader": {
            "epoch_model": "leader",
            "effort": "max",
            "evaluations": {
                "eci": 170.0,
                "gpqa_diamond": 0.95,
                "simpleqa_verified": 0.80,
                "lmarena_agent": 0.30,
            },
        },
        "cheap-one": {
            "epoch_model": "cheap-one",
            "effort": "max",
            "evaluations": {
                "eci": 160.0,
                "gpqa_diamond": 0.88,
                "simpleqa_verified": 0.30,
                "lmarena_agent": 0.10,
            },
        },
        # Retired/outlier model whose xhigh GPQA exceeded max by +10%
        "inverted-ref": {
            "epoch_model": "inverted-ref",
            "effort": "max",
            "evaluations": {"gpqa_diamond": 0.80, "simpleqa_verified": 0.34},
            "effort_variants": {
                "xhigh": {"evaluations": {"gpqa_diamond": 0.91, "simpleqa_verified": 0.33}},
            },
        },
        # Two models with cross-level lmarena_agent inversion: medium - max (-0.05) > high - max (-0.10)
        "med-ref": {
            "epoch_model": "med-ref",
            "effort": "max",
            "evaluations": {"lmarena_agent": 0.25},
            "effort_variants": {"medium": {"evaluations": {"lmarena_agent": 0.20}}},
        },
        "high-ref": {
            "epoch_model": "high-ref",
            "effort": "max",
            "evaluations": {"lmarena_agent": 0.25},
            "effort_variants": {"high": {"evaluations": {"lmarena_agent": 0.15}}},
        },
    }
    figs = dr.effort_figures(SELECTOR, bench, {})
    # GPQA at xhigh is clamped <= max (never 1.06 or 0.99), and never > 1.0.
    assert figs["leader"]["xhigh"]["gpqa_diamond"] <= 0.95
    assert figs["cheap-one"]["xhigh"]["gpqa_diamond"] <= 0.88
    # Cross-level lmarena_agent is non-decreasing: medium <= high <= max.
    assert (
        figs["cheap-one"]["medium"]["lmarena_agent"] <= figs["cheap-one"]["high"]["lmarena_agent"]
    )
    assert figs["cheap-one"]["high"]["lmarena_agent"] <= 0.10


def test_committed_effort_ratings_never_invert_above_headline_or_higher_effort() -> None:
    """In docs/effort-ratings.json, no live model earns a better letter at a
    lower effort than at its headline or a higher sub-effort."""
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    tiers = dr.current_tiers(selector)
    er = json.loads((REPO_ROOT / "docs" / "effort-ratings.json").read_text())["models"]
    rank = {ch: i for i, ch in enumerate("SABCD")}
    for mid, by_lv in er.items():
        if mid not in tiers:
            continue
        levels = [lv for lv in dr.EFFORT_LADDER if lv in by_lv]
        for cat in ("coding", "planning", "agentic", "knowledge"):
            head_letter = tiers[mid].get(cat)
            prev_rank: int | None = None
            for lv in levels:
                letter = by_lv[lv].get(cat)
                if letter is None:
                    continue
                r = rank[letter]
                if head_letter:
                    assert r >= rank[head_letter], (mid, lv, cat, letter, head_letter)
                if prev_rank is not None:
                    assert r <= prev_rank, (mid, lv, cat, letter)
                prev_rank = r


# --------------------------------------------------------------------------- #
# Each LMArena figure is read at the effort its own board measured it at
# --------------------------------------------------------------------------- #


def _run(
    effort: str | None, agent_name: str, agent: float, high: float | None = None
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "effort": effort,
        "lmarena_names": {"agent": agent_name},
        "evaluations": {"lmarena_agent": agent},
    }
    if high is not None:
        row["effort_variants"] = {"high": {"evaluations": {"lmarena_agent": high}}}
    return row


# LMArena ran "pair" at Max and High (0.02 a level), "low" at High alone.
BOARD_LAYER: dict[str, dict[str, Any]] = {
    "pair": _run("max", "Pair (Max)", 0.30, high=0.26),
    "low": _run("max", "Low (High)", 0.10),
    "top": _run("max", "Top (Max)", 0.12),
}


def test_the_board_effort_rule_is_the_scorers() -> None:
    """derive_ratings.py runs without the package, so it holds its own copy."""
    from roadmodel import scoring

    layer = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())["models"]
    assert dr.EFFORT_LADDER == scoring.EFFORT_LADDER
    names = [n for row in layer.values() for n in (row.get("lmarena_names") or {}).values()]
    names += ["M (Extra High)", "M (x-high)", "m-xhigh", "m_low", "M (Minimal)", "M", None]
    assert [dr.named_effort(n) for n in names] == [scoring.named_effort(n) for n in names]
    for bench in (layer, BOARD_LAYER):
        steps, moved = scoring.board_effort_steps(bench), scoring.at_row_effort(bench, bench)
        ours = dr.at_row_effort(bench)
        for key, board in dr.LMARENA_BOARDS.items():
            assert scoring.LMARENA_BOARDS[key] == board
            assert dr.board_effort_steps(bench)[key] == steps[key]
            for mid in bench:
                assert ours[mid]["evaluations"].get(key) == moved[mid]["evaluations"].get(key)


def test_a_model_tested_lower_down_is_not_lettered_as_if_at_its_top() -> None:
    before = json.dumps(BOARD_LAYER)
    moved = dr.at_row_effort(BOARD_LAYER)
    # High to Max is two levels: 0.10 reads 0.14, past the 0.12 measured at Max.
    assert moved["low"]["evaluations"]["lmarena_agent"] == 0.14
    assert moved["top"] is BOARD_LAYER["top"]
    gaps = [dr.derive(layer)["agentic"]["low"]["gap"] for layer in (BOARD_LAYER, moved)]
    assert gaps == [20.0, 16.0]
    assert json.dumps(BOARD_LAYER) == before  # the layer keeps what was measured


def test_a_run_counts_at_its_own_effort_and_the_rest_are_read_from_it() -> None:
    selector = "<model-options>" + "".join(f'<model id="{m}"/>' for m in BOARD_LAYER)
    figures = dr.effort_figures(selector + "</model-options>", BOARD_LAYER, {})["low"]
    assert {lv: f["lmarena_agent"] for lv, f in figures.items()} == {
        "low": 0.06,
        "medium": 0.08,
        "high": 0.10,  # as measured
        "xhigh": 0.12,
    }


def test_an_estimate_moves_with_the_figure_it_stands_on() -> None:
    layer = {
        "pair": BOARD_LAYER["pair"],
        "gem-1": {
            "effort": "max",
            "lmarena_names": {"agent": "Gem 1 (High)"},
            "evaluations": {"eci": 150.0, "lmarena_agent": 0.10},
        },
    }
    estimates = {"gem-2": {"index": 155.0, "figures": {"lmarena_agent": 0.13}}, "nova-1": {}}
    moved = dr.estimates_at_row_effort(estimates, layer, dr.at_row_effort(layer))
    assert moved["gem-2"]["figures"] == {"lmarena_agent": 0.17}
    assert estimates["gem-2"]["figures"] == {"lmarena_agent": 0.13}
    assert moved["nova-1"] == {}
    selector = '<model-options><model id="gem-2"/></model-options>'
    figures = dr.effort_figures(selector, layer, estimates)["gem-2"]
    assert figures["high"]["lmarena_agent"] == 0.13  # beside Gem 1's own run at High
