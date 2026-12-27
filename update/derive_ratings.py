#!/usr/bin/env python3
"""Derive the measurable S→D ratings from the uniform benchmark layer.

Five of the seven per-model ratings in docs/model-selector.txt have a
uniform, open-licensed measurement behind them in docs/benchmarks.json
(Epoch AI + LMArena, CC-BY 4.0, see update/fetch_open_benchmarks.py) and
docs/effort-tokens.json (first-party output throughput):

    tier-coding        ← lmarena_webdev + lmarena_agent     (mean of both, in points)
    tier-planning      ← eci (Epoch Capabilities Index)     (index points)
    tier-agentic       ← lmarena_agent                      (points)
    tier-knowledge     ← gpqa_diamond + simpleqa_verified   (mean rank, by rank)
    tier-speed         ← median_output_tokens_per_second    (tokens/s, first-party)

This script makes those five letters a FUNCTION of the data instead of an
editorial judgment (multimodal and long-context remain curated).

Planning, coding and agentic letter the model's gap to the category leader
(GAP_BANDS):

              planning (ECI points)   coding, agentic (LMArena points)
    S         ≤ 5                     ≤ 10     frontier-class
    A         ≤ 15                    ≤ 20     strong, near-frontier
    B         ≤ 25                    ≤ 30     competent
    C         ≤ 35                    ≤ 40     limited
    D         > 35                    > 40     far from the frontier

An LMArena point is 1 point of LMArena Agent or 10 of LMArena WebDev's rating
(POINT_SCALES): the two boards spread the field about equally that way, and
coding is the mean of the two (POINT_MEANS). Until 2026-12-26 coding and
agentic lettered the model's RANK with the letter spread held fixed, a rule
made for Terminal-Bench 4.0, whose leader stood so far ahead that gap bands
would have put 30 of 40 models at D (#789). LMArena has no such leader, and
the fixed spread, with room for one C in 24, split scores that were all but
equal: GLM-5.3 at 0.20 points was B, Grok 4.7 at 0.17 C and Kimi K3 at -0.01 D.

Knowledge letters the model's RANK with the letter spread held fixed
(RANK_SHARES): of every 40 measured models, 8 S, 19 A, 6 B, 2 C, the rest D;
the top-ranked model is always S, and tied models share their mean position, so
a tie never splits across letters. It ranks on a COMPOSITE (COMPOSITES), the
mean of the model's percentile ranks on its two parts: GPQA Diamond is bunched
near its ceiling, so its points cannot be averaged with SimpleQA Verified's.
For the same reason two scores a test cannot tell apart count as a tie there,
half a win each (same_result): those closer than one standard error of their
difference, given how many questions the test asks (TEST_QUESTIONS). Until
2026-12-27 any difference counted, so on GPQA Diamond one question in 198 could
pass several models and move a letter.

LMArena's boards test a model at an effort of their own choosing, which the
run's name states ("Claude Haiku 5.5 (High)"), while a row stands for the
highest effort any source measured. Each board's figure is first read at the
row's effort (at_row_effort), by what one level is worth on that board, as the
scorer reads it: compared as they stand, a model tested at High would lose two
levels to one tested at Max. docs/benchmarks.json keeps what was measured.

Planning reads the ECI: no benchmark tests planning alone, and the index is
Epoch AI's composite of many evaluations, the general reasoning a plan, a
design or an architecture decision draws on. src/roadmodel/scoring.py ranks
planning on it too.

A category a model is not fully measured in is lettered on an estimate of what
it lacks, by the same rules among the same measured models (estimated_letters).
Each missing figure is, in order:

  1. for a model with no measured ECI, the figure its launch table gives
     (docs/index-estimates.json), or the LMArena WebDev rating of the version
     it follows, which no launch table can place (src/roadmodel/estimate.py
     CARRIED_FIGURES);
  2. the figure measured models have at the model's ECI (index_lines): the
     Theil-Sen line of that figure on ECI, which one outlier cannot tilt, and
     never above the best measured result.

What the model was measured at always stands. Until 2026-12-26 only the first
existed, and only for a model without an ECI: a model Epoch AI had measured
kept whatever letter it held in a category it lacked, so Gemini 3.5 Flash-Lite
(ECI 145.5) showed B in coding above Gemini 3.8 Flash's C (ECI 158.2). Tested by
hiding the figures of the live measured models, the second gives the exact
letter 17 times in 23 for coding, 15 in 24 for agentic and 15 in 20 for
knowledge, and is one letter off at most in 65 of those 67. An estimated S
stands: a cap at A would mislabel the models that earn it.

Speed letters the output tokens/s AA measures on the maker's own endpoint, in
fixed bands (SPEED_BANDS):

    S  ≥ 150    A  ≥ 100    B  ≥ 50    C  ≥ 25    D  < 25   tokens/s

Fixed, because neither rule above fits it: the fastest model runs at 374
tokens/s, so a gap to the leader would put nearly every other model at D, and
ten of the measured models sit between 60 and 140, where a rank would split
63.2 from 63.1. Until 2026-12 the letter was an estimate nothing checked: a new
series started at a B placeholder and a new version copied its predecessor, so
Opus 5.5 held D at 97 tokens/s while Grok 4.7 held B at 64.

A model whose speed AA has not measured takes the letter of the model it
follows (speed_source): the newest earlier version of its series AA measured,
else the model its maker shut down for it (Gemini 4 Argon for Gemini 4
Carbon). A model displaced only on price and score (DeepSeek-V4-Pro by
DeepSeek-Flash) says nothing about its successor's speed and is not read.
A model an open-weight host serves (HOST_METHODS: gpt-oss on Groq) keeps its
letter: the host sets its speed, and AA's figure is another endpoint's.

A model with no ECI at all, measured or estimated, keeps its letter in what it
lacks, capped at A (the report says so): nothing stands behind that letter. Multimodal is
never derived: AA runs no multimodal evaluation in this layer.

    python update/derive_ratings.py --report   # markdown diff, no edits
    python update/derive_ratings.py --write    # apply to docs/model-selector.txt
    python update/derive_ratings.py --check    # exit 1 if the selector disagrees

--write also regenerates the two letter-driven enumerations in the
selector's <selection-algorithm> guardrails: the coding S-tier candidate set
(every tier-coding="S" model, cheapest first, the cheapest as tie-breaker)
and the multimodal list (tier-multimodal S, then A, each cheapest first).
Run update/render_md.py and update/build_catalog.py afterwards, as for any
selector edit.

The catalog cron and the benchmark cron both run --write before opening a
PR, and tests/test_derived_ratings.py runs --check, so the committed
selector can never drift from the committed benchmark layer.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from selector_re import MODEL_RE  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SELECTOR_PATH = REPO_ROOT / "docs" / "model-selector.txt"
BENCHMARKS_PATH = REPO_ROOT / "docs" / "benchmarks.json"
REPORT_PATH = REPO_ROOT / "update" / ".last-ratings-report.md"
EFFORT_RATINGS_PATH = REPO_ROOT / "docs" / "effort-ratings.json"
EFFORT_TOKENS_PATH = REPO_ROOT / "docs" / "effort-tokens.json"
ESTIMATES_PATH = REPO_ROOT / "docs" / "index-estimates.json"
INDEX_KEY = "eci"
# Throughput sits beside a row's evaluations (loaded from docs/effort-tokens.json
# speeds when absent on the row); 0 is "not measured".
SPEED_KEY = "median_output_tokens_per_second"
# Per-rung index step when the benchmark layer has headline runs only (mirrors scoring.py).
EFFORT_STEP_INDEX = 1.2

# category → (benchmarks.json evaluations key, multiplier to points, label);
# a COMPOSITES or POINT_MEANS key is computed by with_composites() before
# deriving.
CATEGORY_EVIDENCE: dict[str, tuple[str, float, str]] = {
    "coding": ("coding_points", 1.0, "LMArena WebDev + Agent"),
    "planning": ("eci", 1.0, "Epoch Capabilities Index"),
    "agentic": ("lmarena_agent", 100.0, "LMArena Agent"),
    "knowledge": ("knowledge_composite", 100.0, "GPQA Diamond + SimpleQA"),
    "speed": (SPEED_KEY, 1.0, "Output tokens/s"),
}

# Gap to the category leader → letter, checked in order, FLOOR_LETTER beyond
# the last: in ECI points for planning, in LMArena points (POINT_SCALES) for
# coding and agentic. Mirrored in web/lib/benchmark-grid.ts (GAP_DERIVATION).
BANDS: list[tuple[float, str]] = [(5.0, "S"), (15.0, "A"), (25.0, "B"), (35.0, "C")]
TASK_BANDS: list[tuple[float, str]] = [(10.0, "S"), (20.0, "A"), (30.0, "B"), (40.0, "C")]
GAP_BANDS: dict[str, list[tuple[float, str]]] = {
    "planning": BANDS,
    "coding": TASK_BANDS,
    "agentic": TASK_BANDS,
}
FLOOR_LETTER = "D"

# Output tokens/s → speed letter: the least each letter takes, in order,
# FLOOR_LETTER below the last. Mirrored in web/lib/benchmark-grid.ts.
SPEED_BANDS: list[tuple[float, str]] = [(150.0, "S"), (100.0, "A"), (50.0, "B"), (25.0, "C")]

# Access methods whose provider hosts other makers' open weights and so sets
# their speed, as it sets their price (update/catalog-groq.json).
HOST_METHODS: tuple[str, ...] = ("groq-api",)

# Categories lettered by RANK on their evidence instead of by gap: of every
# RANK_OUT_OF measured models, the first `count` of each letter in order, D
# for the rest. Mirrored in web/lib/benchmark-grid.ts (RANK_DERIVATION).
RANK_OUT_OF = 40
RANK_SHARES: dict[str, list[tuple[str, int]]] = {
    "knowledge": [("S", 8), ("A", 19), ("B", 6), ("C", 2)],
}

# Composite evidence: the mean of a model's mid-rank percentiles (0–1) on each
# part, among the models measured on every part.
# Mirrored in src/roadmodel/scoring.py and web/lib/benchmark-grid.ts.
COMPOSITES: dict[str, tuple[str, ...]] = {
    "knowledge_composite": ("gpqa_diamond", "simpleqa_verified"),
}

# How many questions stand behind each accuracy a COMPOSITES part reads: the
# sample that says how close two scores have to be to count as a tie
# (same_result). Repeat runs of the same questions do not enlarge it. Mirrored
# in web/lib/benchmark-grid.ts (TEST_QUESTIONS).
TEST_QUESTIONS: dict[str, int] = {"gpqa_diamond": 198, "simpleqa_verified": 1000}

# What one stored unit of an LMArena figure is worth in LMArena points: Agent is
# a fraction shown ×100, and 10 points of WebDev's rating count as one of
# Agent's. Mirrored in web/lib/benchmark-grid.ts (POINT_SCALES).
POINT_SCALES: dict[str, float] = {"lmarena_webdev": 0.1, "lmarena_agent": 100.0}

# Evidence that is the mean of its parts in LMArena points, for a model measured
# on every part. Mirrored in web/lib/benchmark-grid.ts (POINT_MEANS).
POINT_MEANS: dict[str, tuple[str, ...]] = {
    "coding_points": ("lmarena_webdev", "lmarena_agent"),
}

# The fewest measured models a line of a figure on ECI may rest on (index_lines).
LINE_MIN = 8

# The highest letter a model may hold in a derived category where roadmodel has
# neither a measurement nor an estimate of its evidence (estimated_letters).
ESTIMATE_CEILING = "A"

_ID_RE = re.compile(r'\bid="([^"]+)"')
_OPTIONS_RE = re.compile(r"<model-options>(.*?)</model-options>", re.DOTALL)
_METHOD_RE = re.compile(r"<method\b(.*?)/>", re.DOTALL)
_SUPPORTS_RE = re.compile(r'\bsupports-models="([^"]*)"')
_CODING_ENUM_RE = re.compile(
    r"(- For PRIMARY = `coding` at S-tier requirement, the candidate set is\n\s*)"
    r"[^\n]*(;\s*cost tie-breaker favors\n\s*)[^\s]+( when the ratings are equivalent for the prompt\.)"
)
_MULTIMODAL_ENUM_RE = re.compile(
    r"(- For PRIMARY = `multimodal`, only consider models with tier-multimodal\n\s*"
    r"of S or A \(currently: )[^\n]*?(\)\.)\n"
)


def letter_for_gap(gap: float, bands: list[tuple[float, str]] = BANDS) -> str:
    for limit, letter in bands:
        if gap <= limit:
            return letter
    return FLOOR_LETTER


def letter_for_speed(tokens_per_second: float) -> str:
    for least, letter in SPEED_BANDS:
        if tokens_per_second >= least:
            return letter
    return FLOOR_LETTER


def letter_for_rank(better: int, tied: int, n: int, shares: list[tuple[str, int]]) -> str:
    """Letter for a model that `better` models outscore, in a tie group of
    `tied` (itself included), among `n` measured. The top-ranked model is
    always the first letter. Otherwise the centre of the group's mean slot,
    (position + ½) / n, is compared with the cumulative shares — in integers,
    since 2·position + 1 = 2·better + tied — so a tie never splits."""
    if better == 0:
        return shares[0][0]
    slot = 2 * better + tied
    cum = 0
    for letter, count in shares:
        cum += count
        if slot * RANK_OUT_OF < 2 * n * cum:
            return letter
    return FLOOR_LETTER


def same_result(key: str, a: float, b: float) -> bool:
    """Whether the test ``key`` cannot tell accuracies ``a`` and ``b`` apart: they
    differ by no more than one standard error of their difference, given its
    TEST_QUESTIONS. Equal figures always tie; a figure with no question count
    ties on nothing else. Mirrored in web/lib/benchmark-grid.ts (sameResult)."""
    if a == b:
        return True
    n = TEST_QUESTIONS.get(key)
    if n is None:
        return False
    return abs(a - b) <= math.sqrt((a * (1 - a) + b * (1 - b)) / n)


def with_composites(benchmarks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """A copy of ``benchmarks`` with two kinds of key added to the evaluations
    of every row measured on all their parts: each COMPOSITES one, the mean of
    the row's mid-rank percentiles on those parts among those rows (0 =
    lowest; a peer with the :func:`same_result` counts half), and each POINT_MEANS one, the mean of the parts themselves in
    LMArena points."""
    out = {
        cid: {**row, "evaluations": dict(row.get("evaluations") or {})}
        for cid, row in benchmarks.items()
    }
    for key, parts in COMPOSITES.items():
        rows = {
            cid: [float(row["evaluations"][p]) for p in parts]
            for cid, row in out.items()
            if all(row["evaluations"].get(p) is not None for p in parts)
        }
        if not rows:
            continue
        columns = list(zip(*rows.values(), strict=True))
        n = len(rows)
        for cid, values in rows.items():
            # A lone measured model leads its own composite.
            pcts = []
            for part, v, col in zip(parts, values, columns, strict=True):
                tied = sum(1 for x in col if same_result(part, x, v)) - 1
                below = sum(1 for x in col if x < v and not same_result(part, x, v))
                pcts.append((below + tied / 2) / (n - 1) if n > 1 else 1.0)
            out[cid]["evaluations"][key] = sum(pcts) / len(pcts)
    for key, parts in POINT_MEANS.items():
        for row in out.values():
            figures = _letter_figures(row["evaluations"])
            if all(p in figures for p in parts):
                row["evaluations"][key] = statistics.fmean(
                    POINT_SCALES[p] * figures[p] for p in parts
                )
    return out


# The LMArena boards the letters read, by figure. A row's ``lmarena_names``
# names the run behind each, its effort included. Mirrors scoring.LMARENA_BOARDS
# (tests/test_derived_ratings.py holds this and the three functions below to
# the scorer's): this file has to run without the package, beside the other
# validators scripts/security_catalog.py binds.
LMARENA_BOARDS: dict[str, str] = {"lmarena_webdev": "webdev", "lmarena_agent": "agent"}


def named_effort(name: Any) -> str | None:
    """The effort an LMArena run's name states, on EFFORT_LADDER ("Claude Opus
    5.6 (High)" → high); None for a name that states none (scoring.named_effort)."""
    if not isinstance(name, str):
        return None
    lowered = name.lower().strip()
    if (paren := re.search(r"\(([^)]*)\)", lowered)) is not None:
        inner = re.sub(r"\b(?:x-high|extra high)\b", "xhigh", paren.group(1))
        for word in re.findall(r"[a-z]+", inner):
            if word in ("minimal", *EFFORT_LADDER):
                return word if word in EFFORT_LADDER else None
    return next((lv for lv in EFFORT_LADDER if lowered.endswith((f"_{lv}", f"-{lv}"))), None)


def _board_effort(row: Any, key: str) -> str | None:
    """The effort ``row``'s LMArena figure ``key`` was measured at."""
    names = row.get("lmarena_names") if isinstance(row, dict) else None
    return named_effort(names.get(LMARENA_BOARDS[key])) if isinstance(names, dict) else None


def _head(row: Any) -> str | None:
    level = (row.get("effort") or row.get("aa_effort")) if isinstance(row, dict) else None
    return level if level in EFFORT_LADDER else None


def board_effort_steps(benchmarks: dict[str, dict[str, Any]]) -> dict[str, float]:
    """What one effort level is worth on each LMArena board: the median, over
    every model the board measured at two efforts, of the difference per level
    between them, never below 0 (scoring.board_effort_steps)."""
    out: dict[str, float] = {}
    for key in LMARENA_BOARDS:
        per_level: list[float] = []
        for row in benchmarks.values():
            top, at = _figure((row.get("evaluations") or {}).get(key)), _board_effort(row, key)
            variants = row.get("effort_variants")
            if top is None or at is None or not isinstance(variants, dict):
                continue
            for level, variant in variants.items():
                v = _figure((variant.get("evaluations") or {}).get(key))
                if v is None or level not in EFFORT_LADDER or level == at:
                    continue
                gap = EFFORT_LADDER.index(at) - EFFORT_LADDER.index(level)
                per_level.append((top - v) / gap)
        out[key] = max(0.0, statistics.median(per_level)) if per_level else 0.0
    return out


def at_row_effort(benchmarks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """A copy of ``benchmarks`` with each LMArena figure moved from the effort
    its board measured it at to the row's own, by :func:`board_effort_steps`
    (scoring.at_row_effort). A figure whose run names no effort, or that is
    already at the row's, stays as measured. Apply it once, to the layer as
    committed: the runs' names still state where a moved figure came from."""
    steps = board_effort_steps(benchmarks)
    out = dict(benchmarks)
    for cid, row in benchmarks.items():
        to = _head(row)
        moved: dict[str, float] = {}
        for key, step in steps.items():
            value, at = _figure((row.get("evaluations") or {}).get(key)), _board_effort(row, key)
            if value is None or at is None or to is None or at == to or step == 0.0:
                continue
            levels = EFFORT_LADDER.index(to) - EFFORT_LADDER.index(at)
            moved[key] = round(value + step * levels, 4)
        if moved:
            out[cid] = {**row, "evaluations": {**row["evaluations"], **moved}}
    return out


def estimates_at_row_effort(
    estimates: dict[str, dict[str, Any]],
    benchmarks: dict[str, dict[str, Any]],
    moved: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """``estimates`` with each LMArena figure read at the effort of the model it
    stands on: moved as far as :func:`at_row_effort` moved (``moved``) that
    model's own figure in ``benchmarks``. An estimate that stands on none, or on
    a figure that did not move, stays."""
    out = dict(estimates)
    for mid, e in estimates.items():
        figures = e.get("figures")
        if not isinstance(figures, dict) or not any(k in figures for k in LMARENA_BOARDS):
            continue
        source = _predecessor(mid, benchmarks)
        if source is None:
            continue
        shifted = {}
        for key in LMARENA_BOARDS:
            guess = _figure(figures.get(key))
            was = _figure((benchmarks[source].get("evaluations") or {}).get(key))
            now = _figure((moved[source].get("evaluations") or {}).get(key))
            if guess is not None and was is not None and now is not None and now != was:
                shifted[key] = round(guess + now - was, 4)
        if shifted:
            out[mid] = {**e, "figures": {**figures, **shifted}}
    return out


def points(row: dict[str, Any], category: str) -> float | None:
    key, scale, _ = CATEGORY_EVIDENCE[category]
    if key == SPEED_KEY:
        return _figure(row.get(key)) or None
    v = (row.get("evaluations") or {}).get(key)
    if v is None:
        return None
    return float(v) * scale


def derive(benchmarks: dict[str, dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """{category: {model_id: {value, leader, gap, letter}}} for measured rows;
    a RANK_SHARES category adds the model's `rank` (1 = best) and `of`."""
    benchmarks = with_composites(benchmarks)
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for category in CATEGORY_EVIDENCE:
        measured = {
            cid: p for cid, row in benchmarks.items() if (p := points(row, category)) is not None
        }
        if not measured:
            out[category] = {}
            continue
        leader = max(measured.values())
        shares = RANK_SHARES.get(category)
        values = list(measured.values())
        rows: dict[str, dict[str, Any]] = {}
        for cid, v in measured.items():
            # To four places, so a float's last bits never decide a letter.
            gap = round(leader - v, 4)
            entry: dict[str, Any] = {"value": v, "leader": leader, "gap": round(gap, 1)}
            if category == "speed":
                entry["letter"] = letter_for_speed(v)
            elif shares is None:
                entry["letter"] = letter_for_gap(gap, GAP_BANDS[category])
            else:
                better = sum(1 for x in values if x > v)
                tied = sum(1 for x in values if x == v)
                entry["rank"] = better + 1
                entry["of"] = len(values)
                entry["letter"] = letter_for_rank(better, tied, len(values), shares)
            rows[cid] = entry
        out[category] = rows
    return out


# The efforts a pick runs at, lowest first (src/roadmodel/scoring.py
# EFFORT_LADDER), and the benchmarks.json figures the derived letters read
# (CATEGORY_EVIDENCE's keys and COMPOSITES' parts).
EFFORT_LADDER: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
LETTER_FIGURES: tuple[str, ...] = (
    INDEX_KEY,
    "lmarena_webdev",
    "lmarena_agent",
    "gpqa_diamond",
    "simpleqa_verified",
)
# Benchmarks bounded strictly in [0, 1] (accuracy fractions); lmarena_agent is
# a normalized score that can legitimately be negative.
UNIT_FRACTION_FIGURES: frozenset[str] = frozenset({"gpqa_diamond", "simpleqa_verified"})


def _letter_figures(evaluations: Any) -> dict[str, float]:
    if not isinstance(evaluations, dict):
        return {}
    return {k: v for k in LETTER_FIGURES if (v := _figure(evaluations.get(k))) is not None}


def _runs(row: Any) -> dict[str, dict[str, float]]:
    """{level: figures}: the runs of a model on the effort ladder, its
    headline row at its own level (``effort``) and each ``effort_variants``
    row (scoring.measured_levels), an LMArena figure at the effort its own
    board ran. Empty when nothing names a level for it."""
    if not isinstance(row, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    variants = row.get("effort_variants")
    for level, variant in variants.items() if isinstance(variants, dict) else []:
        if level in EFFORT_LADDER and isinstance(variant, dict):
            out[level] = _letter_figures(variant.get("evaluations"))
    if (level := _head(row)) is not None:
        figures = _letter_figures(row.get("evaluations"))
        elsewhere = {
            key: at
            for key in LMARENA_BOARDS
            if key in figures and (at := _board_effort(row, key)) not in (None, level)
        }
        out[level] = {k: v for k, v in figures.items() if k not in elsewhere}
        for key, at in elsewhere.items():
            out.setdefault(str(at), {}).setdefault(key, figures[key])
    return out


def _with_headline(
    runs: dict[str, dict[str, float]], moved_row: dict[str, Any]
) -> dict[str, dict[str, float]]:
    """``runs`` with the headline effort's LMArena figures as
    :func:`at_row_effort` read them there, where the board ran another."""
    level = _head(moved_row)
    if level is None:
        return runs
    return {**runs, level: {**_letter_figures(moved_row.get("evaluations")), **runs[level]}}


def _round(key: str, value: float) -> float:
    # The index to a tenth, as scoring prints it; fractions to four places, so
    # a float's last bits never split a rank tie.
    return round(value, 1) if key == INDEX_KEY else round(value, 4)


def _clamp_figure(key: str, value: float) -> float:
    if key in UNIT_FRACTION_FIGURES:
        return min(1.0, max(0.0, value))
    return value


def _monotone_non_decreasing(values: list[float]) -> list[float]:
    """Pool-adjacent-violators (equal weights): closest non-decreasing sequence."""
    blocks: list[list[float]] = []
    for v in values:
        blocks.append([v, 1.0])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, n = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += n
    out: list[float] = []
    for total, n in blocks:
        out.extend([total / n] * int(n))
    return out


def _figure_at(
    mid: str,
    have: dict[str, float],
    key: str,
    want: str,
    field_runs: dict[str, dict[str, dict[str, float]]],
    step: float | None = None,
) -> float | None:
    """Figure ``key`` at effort ``want`` from the efforts ``have`` holds, by
    the rule scoring.estimated_aa_index reads the AA Index at an effort AA did
    not run: between two efforts, read between them; above or below them all,
    the nearest one moved by the median shift between those two efforts across
    every model AA measured at both (clamped so an unmeasured lower effort
    never outscores a higher one, and accuracy fractions stay within [0, 1]),
    or, where no model was measured at both, by ``step`` a level when given.
    None when nothing says how they differ."""
    if want in have:
        return have[want]
    i = EFFORT_LADDER.index(want)
    lo = [lv for lv in have if EFFORT_LADDER.index(lv) < i]
    hi = [lv for lv in have if EFFORT_LADDER.index(lv) > i]
    if lo and hi:
        a, b = max(lo, key=EFFORT_LADDER.index), min(hi, key=EFFORT_LADDER.index)
        t = (i - EFFORT_LADDER.index(a)) / (EFFORT_LADDER.index(b) - EFFORT_LADDER.index(a))
        return _round(key, _clamp_figure(key, have[a] + t * (have[b] - have[a])))
    if not lo and not hi:
        return None
    a = max(lo, key=EFFORT_LADDER.index) if lo else min(hi, key=EFFORT_LADDER.index)
    shifts = [
        runs[want][key] - runs[a][key]
        for other, runs in field_runs.items()
        if other != mid and key in runs.get(want, {}) and key in runs.get(a, {})
    ]
    if not shifts:
        if key == INDEX_KEY and not any(
            sum(1 for figs in runs.values() if key in figs) >= 2 for runs in field_runs.values()
        ):
            step = EFFORT_STEP_INDEX
        if step is None:
            return None
        levels = EFFORT_LADDER.index(want) - EFFORT_LADDER.index(a)
        return _round(key, _clamp_figure(key, have[a] + levels * step))
    shift = statistics.median(shifts)
    if i < EFFORT_LADDER.index(a):
        shift = min(0.0, shift)
    elif i > EFFORT_LADDER.index(a):
        shift = max(0.0, shift)
    return _round(key, _clamp_figure(key, have[a] + shift))


def _newest_earlier(mid: str, among: list[str]) -> str | None:
    """The highest version in ``among`` below ``mid``'s own in its series."""
    try:
        from roadmodel import series
    except ImportError:
        sys.path.insert(0, str(REPO_ROOT / "src"))
        from roadmodel import series
    older = [m for m in among if series.is_newer(m, mid)]
    return max(older, key=lambda m: (series.version(m), m)) if older else None


def _predecessor(mid: str, benchmarks: dict[str, dict[str, Any]]) -> str | None:
    """The measured model whose row an unmeasured later version stands on
    (scoring.inherit_unmeasured), or None for a new series."""
    return _newest_earlier(mid, list(benchmarks))


def host_served(selector: str) -> set[str]:
    """The models an open-weight host serves (HOST_METHODS)."""
    out: set[str] = set()
    for m in _METHOD_RE.finditer(selector):
        mid, models = _ID_RE.search(m.group(1)), _SUPPORTS_RE.search(m.group(1))
        if mid and models and mid.group(1) in HOST_METHODS:
            out.update(x.strip() for x in models.group(1).split(",") if x.strip())
    return out


def shut_down_for(selector: str) -> dict[str, list[str]]:
    """{model_id: the models its maker shut down for it}: those the selector
    marks ``superseded-by`` it that also carry the maker's ``shutdown-on``."""
    block = _OPTIONS_RE.search(selector)
    out: dict[str, list[str]] = {}
    for m in MODEL_RE.finditer(block.group(1) if block else ""):
        body = m.group(1)
        mid, new = _ID_RE.search(body), re.search(r'\bsuperseded-by="([^"]+)"', body)
        if mid and new and "shutdown-on=" in body:
            out.setdefault(new.group(1), []).append(mid.group(1))
    return out


def speed_source(
    mid: str, benchmarks: dict[str, dict[str, Any]], shut_down: dict[str, list[str]]
) -> str | None:
    """The model whose measured tokens/s stands for ``mid`` until AA measures
    its own: the newest earlier version of its series with a figure, else the
    model its maker shut down for it. None when neither has one."""
    timed = [m for m, row in benchmarks.items() if points(row, "speed") is not None]
    replaced = sorted(m for m in shut_down.get(mid, []) if m in timed)
    return _newest_earlier(mid, timed) or (replaced[-1] if replaced else None)


def effort_figures(
    selector: str,
    benchmarks: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, dict[str, float]]]:
    """{model_id: {level: figures}}: each live model's letter figures at every
    effort below the one its headline letters stand for, read as /recommend
    reads its AA Index there (scoring.ladder_aa). A measured model reads AA's
    run at that effort, else :func:`_figure_at` over its runs. A model AA has
    not measured stands on roadmodel's estimate (docs/index-estimates.json): a
    later version on its predecessor's runs, each figure moved by the gap
    between the estimate and the predecessor's headline run
    (scoring.with_estimates); a new series on the estimate alone at its top
    effort, moved by the median shift. A figure the model has at no effort is
    the one measured models have at its ECI there (:func:`index_lines`), never
    above its headline one. A figure nothing reads is left out."""
    estimates = load_estimates() if estimates is None else estimates
    moved = at_row_effort(benchmarks)
    estimates = estimates_at_row_effort(estimates, benchmarks, moved)
    steps = board_effort_steps(benchmarks)
    # Shifts between efforts are read from what was measured alone; a model's
    # own headline figure is the moved one (at_row_effort).
    field_runs = {cid: _runs(row) for cid, row in benchmarks.items()}
    own_runs = {cid: _with_headline(field_runs[cid], row) for cid, row in moved.items()}
    live = live_ids(selector)
    lines = index_lines({cid: row for cid, row in moved.items() if cid in live})
    out: dict[str, dict[str, dict[str, float]]] = {}
    for mid in sorted(live):
        if mid in benchmarks:
            runs, measured = own_runs[mid], field_runs[mid]
            head = benchmarks[mid].get("effort") or benchmarks[mid].get("aa_effort")
        else:
            e = estimates.get(mid) or {}
            guess = {
                k: v
                for k in LETTER_FIGURES
                if (
                    v := _figure(
                        e.get("index") if k == INDEX_KEY else (e.get("figures") or {}).get(k)
                    )
                )
                is not None
            }
            if INDEX_KEY not in guess:
                continue
            source = _predecessor(mid, benchmarks)
            src_head = (
                (benchmarks[source].get("effort") or benchmarks[source].get("aa_effort"))
                if source
                else None
            )
            if source and src_head in own_runs[source]:
                anchor = own_runs[source][src_head]
                measured = field_runs[source]
                runs = {
                    level: {
                        k: _round(k, figs[k] + guess[k] - anchor[k])
                        for k in guess
                        if k in figs and k in anchor
                    }
                    for level, figs in own_runs[source].items()
                }
                head = src_head
            else:
                head = e.get("effort")
                runs = measured = {head: guess} if head in EFFORT_LADDER else {}
        if head not in EFFORT_LADDER:
            continue
        sub_levels = list(EFFORT_LADDER[: EFFORT_LADDER.index(head)])
        per_level: dict[str, dict[str, float]] = {}
        for key in LETTER_FIGURES:
            have = {lv: figs[key] for lv, figs in runs.items() if key in figs}
            if not have:
                continue
            # Where the headline figure was moved up from the effort its board
            # ran, the efforts under that run are read down from it alike.
            step = steps.get(key) if head in have and key not in measured.get(head, {}) else None
            est_levels: list[str] = []
            est_vals: list[float] = []
            for level in sub_levels:
                v = _figure_at(mid, have, key, level, field_runs, step)
                if v is None:
                    continue
                if level in have:
                    per_level.setdefault(level, {})[key] = v
                else:
                    est_levels.append(level)
                    est_vals.append(v)
            if est_vals:
                smoothed = _monotone_non_decreasing(est_vals)
                head_val = have.get(head)
                for level, val in zip(est_levels, smoothed, strict=True):
                    if head_val is not None:
                        val = min(val, head_val)
                    per_level.setdefault(level, {})[key] = _round(key, _clamp_figure(key, val))
        headline = filled_figures(moved.get(mid), estimates.get(mid), lines)
        for key in lines:
            if any(key in figs for figs in runs.values()):
                continue
            for figs in per_level.values():
                if INDEX_KEY in figs:
                    figs[key] = min(headline[key], lines[key].at(figs[INDEX_KEY]))
        for level in sub_levels:
            if level in per_level:
                out.setdefault(mid, {})[level] = per_level[level]
    return out


def effort_letters(
    selector: str,
    benchmarks: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, dict[str, str]]]:
    """{model_id: {level: {category: letter}}}: the letters a live model's run
    at each effort below its headline one earns, its figures there
    (:func:`effort_figures`) standing in for its headline row among the live
    models (the field the selector's letters are drawn from; :func:`derive`
    unchanged). So a pick's letters move with its effort as its AA Index and
    price do. Whether AA ran the model there (a measured letter) or the
    figures are read from its other efforts (an estimated one) the web reads
    from benchmarks.json. A category with no figure there is left out: the
    headline letter stands."""
    live_set = live_ids(selector)
    live = {cid: row for cid, row in at_row_effort(benchmarks).items() if cid in live_set}
    out: dict[str, dict[str, dict[str, str]]] = {}
    for mid, levels in effort_figures(selector, benchmarks, estimates).items():
        for level, figures in levels.items():
            field = {**live, mid: {"evaluations": figures}}
            derived = derive(field)
            letters = {cat: rows[mid]["letter"] for cat, rows in derived.items() if mid in rows}
            if letters:
                out.setdefault(mid, {})[level] = letters
    return out


def render_effort_ratings(letters: dict[str, dict[str, dict[str, str]]]) -> str:
    doc = {
        "_comment": (
            "Generated by update/derive_ratings.py --write: the derived S-D letters each "
            "model earns at each effort below its headline one, among the live models' "
            "headline runs. Do not edit."
        ),
        "models": letters,
    }
    return json.dumps(doc, indent=2) + "\n"


def current_tiers(selector: str) -> dict[str, dict[str, str]]:
    """{model_id: {category: letter}} from <model-options>, plus output price."""
    block = _OPTIONS_RE.search(selector)
    if not block:
        raise ValueError("<model-options> block not found")
    tiers: dict[str, dict[str, str]] = {}
    for m in MODEL_RE.finditer(block.group(1)):
        body = m.group(1)
        mid = _ID_RE.search(body)
        if not mid:
            continue
        attrs = {cat: re.search(rf'tier-{cat}="([SABCD])"', body) for cat in CATEGORY_EVIDENCE}
        entry = {cat: a.group(1) for cat, a in attrs.items() if a}
        extra = re.search(r'tier-multimodal="([SABCD])"', body)
        if extra:
            entry["_extra_multimodal"] = extra.group(1)
        price = re.search(r'output-price-per-1m="\$?\s*([\d.]+)"', body)
        entry["_output_price"] = price.group(1) if price else "0"
        entry["_coding_all"] = (re.search(r'tier-coding="([SABCD])"', body) or [None, ""])[1]
        tiers[mid.group(1)] = entry
    return tiers


def live_ids(selector: str) -> set[str]:
    """Models the catalog lists: every <model-options> entry without a
    retired-on date (update/build_catalog.py drops retired ones)."""
    block = _OPTIONS_RE.search(selector)
    if not block:
        raise ValueError("<model-options> block not found")
    out: set[str] = set()
    for m in MODEL_RE.finditer(block.group(1)):
        mid = _ID_RE.search(m.group(1))
        if mid and "retired-on=" not in m.group(1):
            out.add(mid.group(1))
    return out


def load_estimates(path: Path = ESTIMATES_PATH) -> dict[str, dict[str, Any]]:
    """roadmodel's estimates (docs/index-estimates.json) by model id; empty
    when the file is missing or unreadable."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    models = doc.get("models") if isinstance(doc, dict) else None
    if not isinstance(models, dict):
        return {}
    return {str(k): v for k, v in models.items() if isinstance(v, dict)}


def load_speeds(path: Path = EFFORT_TOKENS_PATH) -> dict[str, float]:
    """First-party measured effective output throughput (tokens/s) per model
    from docs/effort-tokens.json ``speeds``."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    raw = doc.get("speeds") if isinstance(doc, dict) else None
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for mid, row in raw.items():
        if not isinstance(row, dict):
            continue
        tps = _figure(row.get(SPEED_KEY))
        if tps is not None and tps > 0:
            out[str(mid)] = tps
    return out


def with_speeds(
    benchmarks: dict[str, dict[str, Any]], speeds: dict[str, float] | None = None
) -> dict[str, dict[str, Any]]:
    """Copy of ``benchmarks`` with first-party ``speeds`` attached to any model
    that does not already carry ``SPEED_KEY`` directly on its row."""
    speed_map = load_speeds() if speeds is None else speeds
    if not speed_map:
        return benchmarks
    out = {cid: dict(row) for cid, row in benchmarks.items()}
    for mid, tps in speed_map.items():
        if mid in out:
            if SPEED_KEY not in out[mid]:
                out[mid][SPEED_KEY] = tps
        else:
            out[mid] = {"evaluations": {}, SPEED_KEY: tps}
    return out


def _figure(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class IndexLine(NamedTuple):
    """A letter figure as a line on ECI, no higher than the best measured; an
    accuracy stays within 0 and 1."""

    key: str
    intercept: float
    slope: float
    best: float

    def at(self, index: float) -> float:
        value = _clamp_figure(self.key, min(self.best, self.intercept + self.slope * index))
        # WebDev to a tenth, as LMArena prints it; fractions to four places.
        return round(value, 1 if self.key == "lmarena_webdev" else 4)


def index_lines(benchmarks: dict[str, dict[str, Any]]) -> dict[str, IndexLine]:
    """Each letter figure on ECI over the rows of ``benchmarks`` measured on
    both: the Theil-Sen line (the median slope between two models, then the
    median intercept), which an outlier such as gpt-oss-20b's GPQA Diamond
    cannot tilt. None for a figure fewer than LINE_MIN rows hold, or one that
    does not rise with ECI. Mirrored in web/lib/grade-inputs.ts (indexLines)."""
    out: dict[str, IndexLine] = {}
    for key in LETTER_FIGURES:
        if key == INDEX_KEY:
            continue
        rows = [_letter_figures(row.get("evaluations")) for row in benchmarks.values()]
        pairs = [(r[INDEX_KEY], r[key]) for r in rows if INDEX_KEY in r and key in r]
        slopes = [
            (y2 - y1) / (x2 - x1)
            for i, (x1, y1) in enumerate(pairs)
            for x2, y2 in pairs[i + 1 :]
            if x1 != x2
        ]
        if len(pairs) < LINE_MIN or not slopes or (slope := statistics.median(slopes)) <= 0:
            continue
        intercept = statistics.median(y - slope * x for x, y in pairs)
        out[key] = IndexLine(key, intercept, slope, max(y for _, y in pairs))
    return out


def filled_figures(
    row: dict[str, Any] | None, estimate: dict[str, Any] | None, lines: dict[str, IndexLine]
) -> dict[str, float]:
    """A model's letter figures at its headline effort: what ``row`` was
    measured at; for one with no measured ECI, what its ``estimate`` gives for
    the rest; then what measured models have at its ECI (``lines``)."""
    figures = _letter_figures((row or {}).get("evaluations"))
    if INDEX_KEY not in figures and estimate is not None:
        guess = _letter_figures(estimate.get("figures"))
        if (index := _figure(estimate.get("index"))) is not None:
            guess[INDEX_KEY] = index
        figures = {**guess, **figures}
    if INDEX_KEY in figures:
        for key, line in lines.items():
            figures.setdefault(key, line.at(figures[INDEX_KEY]))
    return figures


def estimated_letters(
    benchmarks: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, Any]],
    live: set[str],
) -> dict[str, dict[str, str]]:
    """{model_id: {category: letter}} for each category a live model is not
    fully measured in: its figures, the missing ones estimated
    (:func:`filled_figures`), lettered by :func:`derive`'s rules among the live
    measured models. Each model is placed alone, so no estimate moves a
    measured model's letter or another estimate's. A category whose evidence
    has no estimate is left out."""
    field = {cid: row for cid, row in benchmarks.items() if cid in live}
    lines = index_lines(field)
    measured = derive(field)
    out: dict[str, dict[str, str]] = {}
    for mid in sorted(live):
        figures = filled_figures(field.get(mid), estimates.get(mid), lines)
        if INDEX_KEY not in figures:
            continue  # nothing places it: its letters stay
        derived = derive({**field, mid: {"evaluations": figures}})
        letters = {
            cat: rows[mid]["letter"]
            for cat, rows in derived.items()
            if mid in rows and mid not in measured[cat]
        }
        if letters:
            out[mid] = letters
    return out


def plan_changes(
    selector: str,
    benchmarks: dict[str, dict[str, Any]],
    estimates: dict[str, dict[str, Any]] | None = None,
    speeds: dict[str, float] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Return (changes, unmeasured_by_category). Leaders and ranks are taken
    over the catalog's live models only — the population /models ranks — so a
    retired model's lingering benchmark row never shifts a letter. A category
    a model is not fully measured in takes the letter of its estimated evidence
    (:func:`estimated_letters`; ``estimates`` is docs/index-estimates.json by
    default), or in speed the letter of the model
    it follows (:func:`speed_source`); ``unmeasured`` lists the ones with
    neither, whose letters stay, capped at ESTIMATE_CEILING. The speed letter
    of a retired or host-served model is left as it is. ``benchmarks`` is the
    layer as committed: each LMArena figure is read at its row's effort here
    (:func:`at_row_effort`)."""
    measured = benchmarks
    moved = at_row_effort(measured)
    benchmarks = with_speeds(moved, speeds)
    live = live_ids(selector)
    derived = derive({cid: row for cid, row in benchmarks.items() if cid in live})
    estimates_map = estimates_at_row_effort(
        load_estimates() if estimates is None else estimates, measured, moved
    )
    estimated = estimated_letters(benchmarks, estimates_map, live)
    hosted = host_served(selector)
    shut_down = shut_down_for(selector)
    current = current_tiers(selector)
    changes: list[dict[str, Any]] = []
    unmeasured: dict[str, list[str]] = {cat: [] for cat in CATEGORY_EVIDENCE}
    ceiling = "SABCD".index(ESTIMATE_CEILING)
    for mid, tiers in current.items():
        unindexed = mid in live and points(benchmarks.get(mid, {}), "planning") is None
        extra = (estimates_map.get(mid) or {}).get("letters") if unindexed else None
        extra = extra if isinstance(extra, dict) else {}
        for cat in CATEGORY_EVIDENCE:
            d = derived[cat].get(mid)
            if cat == "speed":
                if mid not in live or mid in hosted:
                    continue
                if d is None:
                    source = speed_source(mid, benchmarks, shut_down)
                    value = points(benchmarks[source], "speed") if source else None
                    guess = extra.get("speed") if value is None else letter_for_speed(value)
                    if isinstance(guess, str) and guess in "SABCD":
                        estimated.setdefault(mid, {})["speed"] = guess
            if d is None and (letter := estimated.get(mid, {}).get(cat)) is not None:
                if tiers.get(cat, "") != letter:
                    changes.append(
                        {
                            "id": mid,
                            "category": cat,
                            "from": tiers.get(cat, ""),
                            "to": letter,
                            "estimated": True,
                        }
                    )
                continue
            if d is None:
                unmeasured[cat].append(mid)
                cur = tiers.get(cat, "")
                if cur and "SABCD".index(cur) < ceiling:
                    changes.append(
                        {
                            "id": mid,
                            "category": cat,
                            "from": cur,
                            "to": ESTIMATE_CEILING,
                            "capped": True,
                        }
                    )
                continue
            cur = tiers.get(cat, "")
            if cur != d["letter"]:
                changes.append({"id": mid, "category": cat, "from": cur, "to": d["letter"], **d})
        letter = extra.get("multimodal")
        cur = tiers.get("_extra_multimodal", "")
        if isinstance(letter, str) and letter in "SABCD" and cur != letter:
            changes.append(
                {
                    "id": mid,
                    "category": "multimodal",
                    "from": cur,
                    "to": letter,
                    "estimated": True,
                }
            )
    return changes, unmeasured


def apply_changes(selector: str, changes: list[dict[str, Any]]) -> str:
    def edit(m: re.Match[str]) -> str:
        body = m.group(1)
        mid = _ID_RE.search(body)
        if not mid:
            return m.group(0)
        for ch in changes:
            if ch["id"] != mid.group(1):
                continue
            body = re.sub(
                rf'tier-{ch["category"]}="[SABCD]"',
                f'tier-{ch["category"]}="{ch["to"]}"',
                body,
                count=1,
            )
        return m.group(0).replace(m.group(1), body, 1)

    block = _OPTIONS_RE.search(selector)
    if not block:
        raise ValueError("<model-options> block not found")
    new_block = MODEL_RE.sub(edit, block.group(1))
    return selector[: block.start(1)] + new_block + selector[block.end(1) :]


def regenerate_coding_enumeration(selector: str) -> str:
    """The <selection-algorithm> guardrail must list every live
    tier-coding="S" model, cheapest first, with the cheapest as the
    tie-breaker."""
    tiers = current_tiers(selector)
    live = live_ids(selector)
    s_models = sorted(
        (mid for mid, t in tiers.items() if t.get("_coding_all") == "S" and mid in live),
        key=lambda mid: (float(tiers[mid]["_output_price"]), mid),
    )
    if not s_models:
        return selector
    listing = ", ".join(s_models)
    cheapest = s_models[0]
    new, n = _CODING_ENUM_RE.subn(rf"\g<1>{listing}\g<2>{cheapest}\g<3>", selector, count=1)
    if n != 1:
        raise ValueError("coding S-tier candidate enumeration not found in <selection-algorithm>")
    return new


def regenerate_multimodal_enumeration(selector: str) -> str:
    """The multimodal guardrail lists every live tier-multimodal S model, then
    every A, each cheapest first."""
    block = _OPTIONS_RE.search(selector)
    if not block:
        raise ValueError("<model-options> block not found")
    live = live_ids(selector)
    rated: dict[str, list[tuple[float, str]]] = {"S": [], "A": []}
    for m in MODEL_RE.finditer(block.group(1)):
        body = m.group(1)
        mid = _ID_RE.search(body)
        letter = re.search(r'tier-multimodal="([SABCD])"', body)
        if not mid or not letter or mid.group(1) not in live or letter.group(1) not in rated:
            continue
        price = re.search(r'output-price-per-1m="\$?\s*([\d.]+)"', body)
        rated[letter.group(1)].append((float(price.group(1)) if price else 0.0, mid.group(1)))
    parts = [
        ", ".join(mid for _, mid in sorted(rated[letter])) + f" at {letter}"
        for letter in ("S", "A")
        if rated[letter]
    ]
    listing = "; ".join(parts) or "none"
    new, n = _MULTIMODAL_ENUM_RE.subn(rf"\g<1>{listing}\g<2>\n", selector, count=1)
    if n != 1:
        raise ValueError("multimodal guardrail enumeration not found in <selection-algorithm>")
    return new


def render_report(
    changes: list[dict[str, Any]], unmeasured: dict[str, list[str]], names: dict[str, str]
) -> str:
    lines = ["## Derived ratings (open benchmark layer)", ""]
    capped = [c for c in changes if c.get("capped")]
    estimated = [c for c in changes if c.get("estimated")]
    changes = [c for c in changes if not c.get("capped") and not c.get("estimated")]
    if not changes:
        lines.append("No rating changes — the selector already matches the derivation.")
    else:
        lines += [
            f"{len(changes)} rating(s) change. Letter = gap to the category leader: "
            + "; ".join(
                f"{cat} "
                + ", ".join(f"{letter} ≤ {limit:g}" for limit, letter in bands)
                + f", else D, in {'ECI' if cat == 'planning' else 'LMArena'} points"
                for cat, bands in GAP_BANDS.items()
            )
            + "".join(
                f"; {cat} = rank, of every {RANK_OUT_OF} measured models "
                + ", ".join(f"{count} {letter}" for letter, count in shares)
                + ", the rest D"
                for cat, shares in RANK_SHARES.items()
            )
            + " (LMArena scores read at each model's top measured effort)"
            + "; speed = output tokens/s, "
            + ", ".join(f"{letter} ≥ {least:g}" for least, letter in SPEED_BANDS)
            + ", else D.",
            "",
            "| Model | Category | Evidence | Value | Leader | Gap | Rank | Was | Now |",
            "|---|---|---|---:|---:|---:|---:|:-:|:-:|",
        ]
        for ch in sorted(changes, key=lambda c: (c["category"], c["gap"])):
            label = CATEGORY_EVIDENCE[ch["category"]][2]
            rank = f"{ch['rank']} of {ch['of']}" if "rank" in ch else "—"
            lines.append(
                f"| {names.get(ch['id'], ch['id'])} | {ch['category']} | {label} | "
                f"{ch['value']:.1f} | {ch['leader']:.1f} | {ch['gap']:.1f} | {rank} | "
                f"{ch['from']} | **{ch['to']}** |"
            )
    if estimated:
        lines += [
            "",
            "Estimated, until open benchmarks measure the model (each missing figure from its "
            "launch benchmarks or, once it has an ECI, from the measured models at that ECI; in "
            "speed, the tokens/s of the model it follows):",
            "",
            *(
                f"- {names.get(c['id'], c['id'])}: {c['category']} {c['from'] or '—'} → {c['to']}"
                for c in sorted(estimated, key=lambda c: (c["category"], c["id"]))
            ),
        ]
    if capped:
        lines += [
            "",
            f"Capped at {ESTIMATE_CEILING} (no measurement and no estimate behind the letter):",
            "",
            *(
                f"- {names.get(c['id'], c['id'])}: {c['category']} {c['from']} → {c['to']}"
                for c in sorted(capped, key=lambda c: (c["category"], c["id"]))
            ),
        ]
    lines += [
        "",
        f"Kept as they are, at most {ESTIMATE_CEILING} (no benchmark measurement and no estimate):",
        "",
    ]
    for cat, ids in unmeasured.items():
        if ids:
            lines.append(f"- **{cat}**: " + ", ".join(names.get(i, i) for i in ids))
    lines.append("- **multimodal**: curated (no single uniform multimodal feed).")
    lines.append("- **long-context**: curated from context window and vendor launch-table results.")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report", action="store_true", help="print the diff as markdown")
    mode.add_argument("--write", action="store_true", help="apply to docs/model-selector.txt")
    mode.add_argument("--check", action="store_true", help="exit 1 if the selector disagrees")
    args = parser.parse_args()

    selector = SELECTOR_PATH.read_text()
    benchmarks = json.loads(BENCHMARKS_PATH.read_text())["models"]
    names = {
        cid: row.get("epoch_model") or row.get("aa_name") or cid for cid, row in benchmarks.items()
    }
    catalog_path = REPO_ROOT / "docs" / "catalog.json"
    if catalog_path.exists():
        names.update({m["id"]: m["name"] for m in json.loads(catalog_path.read_text())["models"]})

    changes, unmeasured = plan_changes(selector, benchmarks)
    report = render_report(changes, unmeasured, names)

    effort_ratings = render_effort_ratings(effort_letters(selector, benchmarks))
    if args.check:
        stale = (
            not EFFORT_RATINGS_PATH.exists() or EFFORT_RATINGS_PATH.read_text() != effort_ratings
        )
        if changes or stale:
            sys.stderr.write(report)
            sys.stderr.write(
                "\ndocs/model-selector.txt disagrees with docs/benchmarks.json.\n"
                "Regenerate with: python update/derive_ratings.py --write && "
                "python update/render_md.py && python update/build_catalog.py\n"
            )
            return 1
        print("selector ratings match the derivation")
        return 0

    if args.report:
        print(report)
        REPORT_PATH.write_text(report)
        return 0

    if not EFFORT_RATINGS_PATH.exists() or EFFORT_RATINGS_PATH.read_text() != effort_ratings:
        EFFORT_RATINGS_PATH.write_text(effort_ratings)
        print(f"Wrote {EFFORT_RATINGS_PATH.relative_to(REPO_ROOT)}")
    updated = apply_changes(selector, changes)
    updated = regenerate_coding_enumeration(updated)
    updated = regenerate_multimodal_enumeration(updated)
    if updated != selector:
        SELECTOR_PATH.write_text(updated)
        print(f"Applied {len(changes)} rating change(s) to {SELECTOR_PATH.relative_to(REPO_ROOT)}")
    else:
        print("No changes.")
    REPORT_PATH.write_text(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
