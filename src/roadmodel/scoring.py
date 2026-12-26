"""Deterministic scoring core: rank (model, platform, effort) candidates in code.

This is the first slice of moving the selector's decision out of prose and into
a scoring function. The LLM's job shrinks to what only it can do — classify the
task (category, complexity, whether it is a novel / proof-like problem) and
write the rationale — while everything that is arithmetic over published data
and the operator's declared funding happens here, where it is testable,
explainable term by term, and cannot contradict itself.

Score, per candidate (model reached through a specific access method)::

    score = quality − requirement_penalty − λ · K · decades(effective cost)

- ``quality`` (0–100) is the model's standing in the task's category: the
  Artificial Analysis evidence figure for that category, min-max scaled across
  the measured catalog (by rank for coding and agentic, see ``RANK_SCALED``) and blended
  70/30 with the S→D letter, or the letter alone when AA has not measured the
  model (``quality_source`` says which).
- ``requirement_penalty`` is a steep linear penalty for falling short of the
  quality the task's complexity requires (Low → C, Medium → B, High → A, High
  plus a novel / multi-step-proof problem → S). Soft, not a hard filter, so a
  thin candidate set still ranks instead of returning nothing.
- ``effective cost`` is the blended list price (3 input : 1 output) scaled by a
  *scarcity* factor for the platform that would run it — 0 on a subscription
  pool the operator never exhausts, a fraction on a pool they can exhaust,
  full list price on pay-per-token or an exhausted pool (usage credits bill at
  list price) — and by the expected token multiplier of the chosen effort.
  ``decades`` is log10 of that cost above a floor, so a 10× price step costs
  the same points anywhere on the range and $0 is not infinitely good.
- ``K`` is the market exchange rate between price and quality: the slope of an
  OLS fit of the AA Intelligence Index on log10(price) over the catalog (≈ 16
  index points per decade today), recomputed from the bundled data. λ scales
  it by budget posture (``cheap`` values a decade of spend more than the market
  does, ``best`` much less, ``balanced`` sits near the market line) and by the
  stakes (a hard or novel task weighs cost less, because a failed attempt
  costs more than the price gap).

Hard filters run first: availability, supersession (a superseded model
leaves while its successor is available, as it leaves the recommender's),
allowed jurisdictions, the operator's platform allow / deny lists. Funding is read from the user-context exactly as
:mod:`roadmodel.cost` reads it (Active subscriptions / Active API keys / Local
models) plus the ``Consumption headroom`` line and the ``Usage-pool status``
table; an unfunded platform is never chosen while a funded one exists.

The BACKUP is the best candidate from a *different provider that the operator
can actually reach*; when no other provider is funded the result carries a
warning instead of an unreachable name (issue #642).

Every constant below is a PRIOR, named so a usage ledger can replace it with a
measured value later — the calibration path is the point of writing this in
code. Nothing here calls a model.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Final, NamedTuple

from roadmodel import cost as _cost
from roadmodel import data_files as _data
from roadmodel import ladder_layout as _layout
from roadmodel import series as _series

# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #

CATEGORIES: Final[tuple[str, ...]] = (
    "coding",
    "planning",
    "agentic",
    "multimodal",
    "long-context",
    "knowledge",
    "speed",
)
COMPLEXITIES: Final[tuple[str, ...]] = ("low", "medium", "high")
BUDGETS: Final[tuple[str, ...]] = ("cheap", "balanced", "best")
EFFORT_LADDER: Final[tuple[str, ...]] = ("low", "medium", "high", "xhigh", "max")
# Level names across every documented effort dial, lowest first: the scorer's
# five plus the words some surfaces add below or above them (Gemini's
# `minimal`, Codex's `ultra`). Orders and compares native levels; each
# surface's own list comes from the catalog's `effort_levels`, which
# update/build_catalog.py reads from the trackers' snapshots of its docs.
LEVEL_ORDER: Final[tuple[str, ...]] = (
    "none",
    "minimal",
    "low",
    "medium",
    "high",
    "xhigh",
    "max",
    "ultra",
)

# The Artificial Analysis evidence figure per category. For the six derived
# categories it is the evidence update/derive_ratings.py letters from, and the
# web catalog's too (tests/test_derived_ratings.py holds the three together).
# ``speed`` reads the top-level tokens/s field, measured on the maker's own
# endpoint at the headline (top measured) effort. ``None`` = the letter only (multimodal: AA runs
# no multimodal evaluation). A ``COMPOSITES`` key is computed by
# ``with_composites``.
CATEGORY_EVIDENCE: Final[dict[str, str | None]] = {
    "coding": "coding_composite",
    "planning": "eci",
    "agentic": "lmarena_agent",
    "multimodal": None,
    "long-context": None,
    "knowledge": "knowledge_composite",
    "speed": "median_output_tokens_per_second",
}

# Categories whose evidence enters quality by RANK among the measured catalog
# (0 = lowest, 100 = highest, ties share their mean rank) instead of min-max.
# Mirrors update/derive_ratings.py RANK_SHARES.
RANK_SCALED: Final[frozenset[str]] = frozenset({"coding", "agentic", "knowledge"})

# Composite evidence: the mean of a model's mid-rank percentiles (0–1) on each
# part, among the models measured on every part. Mirrors update/derive_ratings.py
# COMPOSITES and web/lib/benchmark-grid.ts COMPOSITE_DERIVATION.
COMPOSITES: Final[dict[str, tuple[str, ...]]] = {
    "coding_composite": ("lmarena_webdev", "lmarena_agent"),
    "knowledge_composite": ("gpqa_diamond", "simpleqa_verified"),
}
_RANK_SCALED_KEYS: Final[frozenset[str]] = frozenset(
    key for cat in RANK_SCALED if (key := CATEGORY_EVIDENCE[cat]) is not None
)

# --- Priors (calibration targets for the usage ledger) ----------------------

# Editorial letter → quality points. Midpoints of five equal bands.
LETTER_QUALITY: Final[dict[str, float]] = {"S": 90.0, "A": 70.0, "B": 50.0, "C": 30.0, "D": 10.0}
# When AA has measured the model in speed: weight on the scaled evidence vs
# the letter. The letter is derived from tokens/s too, except where an
# open-weight host sets the speed (gpt-oss on Groq): there it carries what AA's
# figure, another endpoint's, does not.
EVIDENCE_WEIGHT: Final[float] = 0.7
# The derived categories but speed (EVIDENCE_WEIGHT): update/derive_ratings.py
# letters them from the very benchmark CATEGORY_EVIDENCE names, so a measured model's letter there
# is a staircase of evidence already counted. Blending it in adds no
# information, only a cliff at each band edge: GPT-6 Astra's 52.7 on the AA
# Index reads S and GPT-6.1 Sol's 51.8 reads A, six quality points for 0.9
# of index. A model measured there is scored on its evidence alone; its
# letter stands in only where AA has not measured it.
DERIVED_LETTER_CATEGORIES: Final[frozenset[str]] = frozenset(
    {"coding", "planning", "agentic", "knowledge"}
)
# A letter with no AA measurement behind it is an editorial prior, not
# evidence: discount it so a measured model wins an otherwise-tied letter.
UNMEASURED_DISCOUNT: Final[float] = 5.0
# Quality a task requires by complexity (in the same 0–100 points); a novel /
# multi-step-proof High task raises the bar to the S band.
REQUIREMENT: Final[dict[str, float]] = {"low": 30.0, "medium": 50.0, "high": 70.0}
REQUIREMENT_NOVEL: Final[float] = 85.0
# Points lost per point of shortfall below the requirement (steep, but soft).
SHORTFALL_SLOPE: Final[float] = 1.5
# Benchmark differences within run-to-run noise, in the scaled evidence's
# points (0–100 across the measured catalog): two candidates this close in a
# category stand level there, and the general measure (the AA Index) decides
# between them. Measured from the cases where AA scores a model lower at a
# higher effort: on its long-context test (LCR) 90% of the 32 such drops fall
# within 5.6 points (about 3 points of LCR); on the other benchmarks they stay
# within about 4.
TIE_BAND: Final[dict[str, float]] = {}
DEFAULT_TIE_BAND: Final[float] = 4.0
# The LMArena board each figure comes from. A row's ``lmarena_names`` names the
# run behind it board by board, its effort included.
# Mirrors update/fetch_open_benchmarks.py LMARENA_SERIES.
LMARENA_BOARDS: Final[dict[str, str]] = {
    "lmarena_text": "text",
    "lmarena_coding": "text",
    "lmarena_factuality": "text_factuality",
    "lmarena_webdev": "webdev",
    "lmarena_agent": "agent",
    "lmarena_vision": "vision",
}
# Per-effort ECI step when the benchmark layer carries a single headline ECI
# row per model (calibrated across 7 LMArena agent multi-effort pairs: median
# 1.11, mean 1.14 ECI points per effort rung).
EFFORT_STEP_INDEX: Final[float] = 1.2
# λ: the share of the market's exchange rate K this operator applies to a
# decade of spend. λ = 1 ranks purely by value (the market-line residual, the
# same quantity the /models Score shows); λ → 0 ranks purely by quality. It is
# the product of a budget-posture factor and a stakes factor. With today's
# K ≈ 35 quality points per decade, `balanced` works out to roughly 30 / 18 /
# 10 / 5 points per decade of spend for Low / Medium / High / High+novel — a
# routine task is a value decision, a novel hard one is a quality decision.
BUDGET_LAMBDA: Final[dict[str, float]] = {"cheap": 0.9, "balanced": 0.5, "best": 0.1}
# The stakes scale the cost term: a failed attempt at a hard task costs far
# more (retries, rework, review) than the price gap between two models, so a
# decade of spend weighs less as complexity rises. Multiplies the budget λ.
COMPLEXITY_COST_WEIGHT: Final[dict[str, float]] = {"low": 1.6, "medium": 1.0, "high": 0.55}
NOVEL_COST_WEIGHT: Final[float] = 0.27
# Scarcity: the share of list price a token effectively costs on each funding
# path. Subscription pools: `uncapped` headroom is free; `capped` (default)
# draws a pool the operator can run out of; `tight` / `exhausted` per the
# Usage-pool status table (an exhausted pool's overflow bills at list price).
SCARCITY: Final[dict[str, float]] = {
    "local": 0.0,
    "subscription-uncapped": 0.0,
    "subscription-headroom": 0.35,
    "subscription-tight": 0.7,
    "subscription-exhausted": 1.0,
    "api-key": 1.0,
    "unfunded": 1.0,
}
# Expected output tokens by effort level, relative to a typical model at high:
# the fallback for a model and effort docs/effort-tokens.json has not measured
# (token_multiplier). Measured, models differ more from each other than this
# table's steps: at medium, Sonnet 5.5 drew 1.7x GPT-6.1 Sol's tokens.
EFFORT_TOKEN_MULTIPLIER: Final[dict[str, float]] = {
    "low": 0.6,
    "medium": 0.8,
    "high": 1.0,
    "xhigh": 1.6,
    "max": 2.5,
}
# Floor for the cost log so a $0 path is "free", not −∞ (USD per 1M blended).
COST_FLOOR_USD: Final[float] = 0.02
# Last-resort exchange rate when no market fit can be computed at all (quality
# points per decade); a category with no positive slope (speed) first falls
# back to the general-intelligence (planning) fit.
DEFAULT_K: Final[float] = 30.0
# Coding-agent surfaces get a nudge on coding / agentic / planning work (that
# is where roadmap steps run) when costs tie; chat apps and raw APIs do not.
AGENT_SURFACES: Final[frozenset[str]] = frozenset(
    {"claude-code", "codex-cli", "cursor", "copilot", "gemini-cli", "antigravity"}
)
# Interactive coding-agent surfaces funded by consumer/team subscriptions.
# Unlike AGENT_SURFACES, omits per-token CLIs (gemini-cli) so roadmap ladders
# do not silently spill onto API-key billing when an operator holds agent
# subscriptions. Used as the default pool for settings_ladder() when
# user-context.md omits `platforms.roadmap`.
ROADMAP_AGENT_SURFACES: Final[frozenset[str]] = frozenset(
    {"claude-code", "codex-cli", "cursor", "copilot", "antigravity"}
)
AGENT_CATEGORIES: Final[frozenset[str]] = frozenset({"coding", "agentic", "planning"})
# Platform tie-break when scores are equal: a paid-for subscription surface,
# then the operator's own hardware, then a pay-per-token key.
FUNDING_PREFERENCE: Final[dict[str, int]] = {
    "subscription": 0,
    "local": 1,
    "api-key": 2,
    "unfunded": 3,
}
# Baseline allowed jurisdictions when the user-context declares none.
BASELINE_JURISDICTIONS: Final[tuple[str, ...]] = ("us", "eu", "uk", "ca", "au", "jp", "kr")

BUNDLED_BENCHMARKS_PATH = _data.data_file("benchmarks.json")
BUNDLED_CONTEXT_PATH = _data.data_file("context-windows.json")
BUNDLED_EFFORT_TOKENS_PATH = _data.data_file("effort-tokens.json")
BUNDLED_ESTIMATES_PATH = _data.data_file("index-estimates.json")
# Index points a model AA has not measured is ranked below roadmodel's estimate
# of its AA Index (roadmodel.estimate, docs/index-estimates.json): half the
# estimate's error band to a tenth of a point, the index's own precision, so
# 1.8 for an estimate from the model's own launch table (estimate.BAND, 3.5
# points) and 2.5 for one from later launches' tables (estimate.OTHER_BAND, 5).
# A new model then wins a pick only by clearing a measured one by more than
# that, and loses a near tie, where the estimate could as easily be high as
# low. Its printed index stays the estimate itself. This is the default for an
# estimate that states no band.
ESTIMATE_PENALTY: Final[float] = 1.8
# A context window must hold the task's material plus the instructions and the
# answer: 10% above the material's own size.
CONTEXT_HEADROOM: Final[float] = 1.1


# --------------------------------------------------------------------------- #
# Result types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Task:
    category: str
    complexity: str
    novel: bool = False
    budget: str = "balanced"

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"unknown category {self.category!r}; expected one of {CATEGORIES}")
        if self.complexity not in COMPLEXITIES:
            raise ValueError(
                f"unknown complexity {self.complexity!r}; expected one of {COMPLEXITIES}"
            )
        if self.budget not in BUDGETS:
            raise ValueError(f"unknown budget {self.budget!r}; expected one of {BUDGETS}")


@dataclass
class Candidate:
    model_id: str
    model_name: str
    provider: str
    platform_id: str
    platform_name: str
    funding: str  # local | subscription | api-key | unfunded
    pool_state: str  # uncapped | headroom | tight | exhausted | n/a
    quality: float
    quality_source: str  # "aa:<key>+letter" | "letter"
    letter: str
    requirement: float
    requirement_penalty: float
    blended_price_usd: float
    # How much of that price is output tokens: the part an effort scales
    # (effort_price).
    output_share: float
    scarcity: float
    effort: str
    effort_multiplier: float
    effective_cost_usd: float
    cost_decades: float
    cost_penalty: float
    score: float
    notes: list[str] = field(default_factory=list)
    # The effort AA measured the quality evidence at; this candidate runs at
    # it. None: the model's headline figure, at the posture's effort.
    evidence_level: str | None = None
    # The category's evidence on its 0–100 scale (EvidenceScale.points), the
    # figure ties are judged on; None when AA has not measured it there or the
    # category has no evidence (multimodal).
    evidence_points: float | None = None
    # The earlier version whose AA row stands for this model until AA
    # measures it (inherit_unmeasured); None for AA's own measurement.
    aa_inherited_from: str | None = None
    # Whether its AA Index is roadmodel's estimate (with_estimates), ranked
    # aa_estimate_penalty below the figure it prints.
    aa_estimated: bool = False
    aa_estimate_penalty: float = 0.0
    # The native level the funding plan fixes this platform's dial at (a
    # tier's ``fixed_effort``: Grok Build's Plus runs its models at medium);
    # None where the user sets the level. A pick on it runs there only.
    fixed_effort: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Ranking:
    task: Task
    k_points_per_decade: float
    lam: float
    primary: Candidate | None
    backup: Candidate | None
    backup_warning: str | None
    candidates: list[Candidate]
    excluded: list[dict[str, str]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": asdict(self.task),
            "k_points_per_decade": self.k_points_per_decade,
            "lambda": self.lam,
            "primary": self.primary.to_dict() if self.primary else None,
            "backup": self.backup.to_dict() if self.backup else None,
            "backup_warning": self.backup_warning,
            "candidates": [c.to_dict() for c in self.candidates],
            "excluded": self.excluded,
        }


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #


def _load_benchmarks() -> dict[str, Any]:
    try:
        raw = json.loads(BUNDLED_BENCHMARKS_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return {}
    models = raw.get("models") if isinstance(raw, dict) else None
    return models if isinstance(models, dict) else {}


def _inherited_from(row: Any) -> str | None:
    """The model whose row ``row`` copies (:func:`inherit_unmeasured`); None
    for a row AA measured."""
    source = row.get("inherited_from") if isinstance(row, dict) else None
    return source if isinstance(source, str) and source else None


def inherit_unmeasured(bench: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """``bench`` with a row for every catalog model AA has not measured that is
    a later version of one it has (:mod:`roadmodel.series`): a copy of the
    newest such version's row, marked ``inherited_from``, shown ≈ wherever its
    AA Index is printed. The operator's rule, as for the rating letters a new
    version starts on: until AA measures Fable 5.2 it stands where Fable 5.1
    measured, instead of leaving the series off the frontier (:func:`rank`
    drops Fable 5.1 wherever Fable 5.2 runs). A new series has no earlier
    version and stays unmeasured. The copies are figures for their own model
    only: composites, evidence scales, the market line and effort shifts are
    read over the rows AA measured."""
    measured = [
        m
        for m, row in bench.items()
        if isinstance(row, dict) and not _unmeasured(row) and _headline_index(row) is not None
    ]
    out = dict(bench)
    for model in catalog.get("models", []):
        mid = str(model.get("id", "")) if isinstance(model, dict) else ""
        if not mid or (mid in bench and _headline_index(bench[mid]) is not None):
            continue
        older = [m for m in measured if _series.is_newer(m, mid)]
        if older:
            source = max(older, key=lambda m: (_series.version(m), m))
            copied = {**bench[source], "inherited_from": source}
            existing = bench.get(mid)
            if isinstance(existing, dict):
                own_evals = {
                    k: v
                    for k, v in (existing.get("evaluations") or {}).items()
                    if v is not None and k != FRONTIER_INDEX
                }
                copied["evaluations"] = {**(copied.get("evaluations") or {}), **own_evals}
            out[mid] = copied
    return out


def _estimated(row: Any) -> bool:
    """Whether ``row`` stands on roadmodel's estimate (:func:`with_estimates`)."""
    return isinstance(row, dict) and isinstance(row.get("estimated"), dict)


def _penalty(row: Any) -> float:
    """The index points ``row`` is ranked below the estimate it prints: 0 for
    anything but roadmodel's estimate."""
    if not _estimated(row):
        return 0.0
    value = row["estimated"].get("penalty")
    return float(value) if isinstance(value, (int, float)) else ESTIMATE_PENALTY


def estimate_penalty(band: Any) -> float:
    """Half an estimate's error band, to a tenth of a point (so the figure a
    ladder prints, the ranked one plus this, is the estimate exactly);
    ESTIMATE_PENALTY when it states none."""
    if isinstance(band, (int, float)) and not isinstance(band, bool) and band > 0:
        return round(float(band) / 2, 1)
    return ESTIMATE_PENALTY


def _unmeasured(row: Any) -> bool:
    """Whether ``row`` is anything but a direct frontier-index measurement: a
    copy of an earlier version's row or an estimate."""
    return _inherited_from(row) is not None or _estimated(row)


def _unmeasured_for(row: Any, key: str | None) -> bool:
    """Whether ``row`` is unmeasured on ``key``: inherited rows are always
    unmeasured; estimated-ECI rows are unmeasured on ``FRONTIER_INDEX`` while
    preserving any direct non-ECI evaluations (e.g. launch-day LMArena)."""
    if _inherited_from(row) is not None:
        return True
    return key == FRONTIER_INDEX and _estimated(row)


def _load_estimates() -> dict[str, Any]:
    try:
        raw = json.loads(BUNDLED_ESTIMATES_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return {}
    models = raw.get("models") if isinstance(raw, dict) else None
    return models if isinstance(models, dict) else {}


def _headline_index(row: dict[str, Any]) -> float | None:
    evals = row.get("evaluations")
    v = evals.get(FRONTIER_INDEX) if isinstance(evals, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _shifted(row: dict[str, Any], delta: float) -> dict[str, Any]:
    """``row`` with its AA Index moved by ``delta`` on the headline row and at
    every effort it carries; its other figures as they were."""
    out = dict(row)
    evals = row.get("evaluations")
    if isinstance(evals, dict) and isinstance(evals.get(FRONTIER_INDEX), (int, float)):
        out["evaluations"] = {**evals, FRONTIER_INDEX: round(evals[FRONTIER_INDEX] + delta, 1)}
    variants = row.get("effort_variants")
    if isinstance(variants, dict):
        moved: dict[str, Any] = {}
        for level, v in variants.items():
            ev = v.get("evaluations") if isinstance(v, dict) else None
            if isinstance(ev, dict) and isinstance(ev.get(FRONTIER_INDEX), (int, float)):
                v = {
                    **v,
                    "evaluations": {**ev, FRONTIER_INDEX: round(ev[FRONTIER_INDEX] + delta, 1)},
                }
            moved[level] = v
        out["effort_variants"] = moved
    return out


def top_level(model_id: str, catalog: dict[str, Any]) -> str | None:
    """The highest scorer level any of the catalog's effort dials offers
    ``model_id``: the effort a vendor's launch table reports it at. None when
    no surface documents a dial for it."""
    best: str | None = None
    for method in catalog.get("access_methods", []):
        if not isinstance(method, dict) or model_id not in (method.get("supports_models") or []):
            continue
        levels = native_levels(str(method.get("id", "")), model_id, catalog=catalog)
        for native in levels or []:
            lv = _scorer_level(native)
            if best is None or EFFORT_LADDER.index(lv) > EFFORT_LADDER.index(best):
                best = lv
    return best


def _estimated_row(
    model_id: str, index: float, bench: dict[str, Any], catalog: dict[str, Any]
) -> dict[str, Any]:
    """A row for a new series AA has not measured: ``index`` at the top effort
    its dials offer, and at each lower effort that index moved by the median
    shift between the two efforts across the models AA measured at both (the
    rule :func:`estimated_aa_index` reads an unmeasured effort by)."""
    top = top_level(model_id, catalog)
    row: dict[str, Any] = {"evaluations": {FRONTIER_INDEX: round(index, 1)}, "effort": top}
    if top is None:
        return row
    measured = {m: _aa_by_level(bench, m) for m, r in bench.items() if not _unmeasured(r)}
    any_multi = any(len(by) > 1 for by in measured.values())
    variants: dict[str, Any] = {}
    top_i = EFFORT_LADDER.index(top)
    for level in EFFORT_LADDER[:top_i]:
        shifts = [by[level] - by[top] for by in measured.values() if level in by and top in by]
        if shifts:
            moved = round(index + statistics.median(shifts), 1)
            variants[level] = {"evaluations": {FRONTIER_INDEX: moved}}
        elif not any_multi:
            step_delta = EFFORT_STEP_INDEX * (EFFORT_LADDER.index(level) - top_i)
            variants[level] = {"evaluations": {FRONTIER_INDEX: round(index + step_delta, 1)}}
    row["effort_variants"] = variants
    return row


def with_estimates(
    bench: dict[str, Any], catalog: dict[str, Any], estimates: dict[str, Any] | None = None
) -> dict[str, Any]:
    """``bench`` with each catalog model AA has not measured that roadmodel
    estimates (roadmodel.estimate: its launch table placed against the measured
    models the vendor compares it with) standing at that estimate less half
    its band (:func:`estimate_penalty`), marked ``estimated``. A later version keeps the row
    :func:`inherit_unmeasured` copied from its previous version, its AA Index
    moved to the estimate at every effort; a new series gets a row of the index
    alone (:func:`_estimated_row`). Like the copies, the estimates are figures
    for their own model only: every scale and fit reads the measured rows."""
    est = estimates if estimates is not None else _load_estimates()
    ids = {str(m.get("id", "")) for m in catalog.get("models", []) if isinstance(m, dict)}
    out = dict(bench)
    for mid, e in est.items():
        row = bench.get(mid)
        value = e.get("index") if isinstance(e, dict) else None
        if mid not in ids or not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        if isinstance(row, dict) and not _inherited_from(row) and _headline_index(row) is not None:
            continue  # measured on the frontier index: its own figure stands
        penalty = estimate_penalty(e.get("band"))
        ranked = float(value) - penalty
        meta = {"index": float(value), "band": e.get("band"), "penalty": penalty}
        if isinstance(row, dict) and (head := _headline_index(row)) is not None:
            out[mid] = {**_shifted(row, ranked - head), "estimated": meta}
        else:
            est_row = _estimated_row(mid, ranked, bench, catalog)
            if isinstance(row, dict):
                own_evals = {
                    k: v
                    for k, v in (row.get("evaluations") or {}).items()
                    if v is not None and k != FRONTIER_INDEX
                }
                est_row["evaluations"] = {**own_evals, **est_row["evaluations"]}
                for keep in ("release_date", "median_output_tokens_per_second", "lmarena_names"):
                    if keep in row and keep not in est_row:
                        est_row[keep] = row[keep]
            out[mid] = {**est_row, "estimated": meta}
    return out


def with_unmeasured(bench: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """The rows the scorer ranks on: AA's measurements, then for each catalog
    model AA has not measured, roadmodel's estimate (:func:`with_estimates`)
    or, without one, its previous version's row (:func:`inherit_unmeasured`),
    each LMArena figure read at its row's effort (:func:`at_row_effort`)."""
    return at_row_effort(with_estimates(inherit_unmeasured(bench, catalog), catalog), bench)


def named_effort(name: Any) -> str | None:
    """The effort an LMArena run's name states, on EFFORT_LADDER ("Claude Opus
    5.6 (High)" → high, "GPT-5.6 Sol (xHigh, Codex Harness)" → xhigh); None
    for a name that states none. Reads what update/fetch_open_benchmarks.py
    ``parse_effort`` reads."""
    if not isinstance(name, str):
        return None
    lowered = name.lower().strip()
    if (paren := re.search(r"\(([^)]*)\)", lowered)) is not None:
        inner = re.sub(r"\b(?:x-high|extra high)\b", "xhigh", paren.group(1))
        for word in re.findall(r"[a-z]+", inner):
            if word in LEVEL_ORDER:
                return word if word in EFFORT_LADDER else None
    return next((lv for lv in EFFORT_LADDER if lowered.endswith((f"_{lv}", f"-{lv}"))), None)


def _board_effort(row: Any, key: str) -> str | None:
    """The effort ``row``'s LMArena figure ``key`` was measured at: the one its
    own board's run names. Each board tests a model at an effort of its own
    choosing, so one row can hold figures from several."""
    names = row.get("lmarena_names") if isinstance(row, dict) else None
    return named_effort(names.get(LMARENA_BOARDS[key])) if isinstance(names, dict) else None


def _figure(row: Any, key: str) -> float | None:
    evals = row.get("evaluations") if isinstance(row, dict) else None
    v = evals.get(key) if isinstance(evals, dict) else None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
        return None
    return float(v)


def board_effort_steps(bench: dict[str, Any]) -> dict[str, float]:
    """What one effort level is worth on each LMArena board, in the board's own
    points: the median, over every model the board measured at two efforts, of
    the difference per level between them. 0 for a board that measured no
    model twice, and never below 0."""
    out: dict[str, float] = {}
    for key in LMARENA_BOARDS:
        per_level: list[float] = []
        for row in bench.values():
            top, at = _figure(row, key), _board_effort(row, key)
            variants = row.get("effort_variants") if isinstance(row, dict) else None
            if top is None or at is None or not isinstance(variants, dict):
                continue
            for level, variant in variants.items():
                v = _figure(variant, key)
                if v is None or level not in EFFORT_LADDER or level == at:
                    continue
                gap = EFFORT_LADDER.index(at) - EFFORT_LADDER.index(level)
                per_level.append((top - v) / gap)
        out[key] = max(0.0, statistics.median(per_level)) if per_level else 0.0
    return out


def at_row_effort(rows: dict[str, Any], measured: dict[str, Any]) -> dict[str, Any]:
    """``rows`` (the scorer's, from ``measured``, the benchmark layer) with each
    LMArena figure moved from the effort its board measured it at to the row's
    own ``effort``, by that board's :func:`board_effort_steps`.

    A row holds one figure per board under one effort, the highest any source
    measured, and :func:`_at_level` works the lower efforts out from there. A
    board that measured the model lower down must not be read as if it had run
    at the top: LMArena ran Opus 5.6 at High and GPT-6.3 Astra at Max, and
    ranking the two as they stand took two effort levels off Opus 5.6 (#1891).
    A figure whose name states no effort, or that is already at the row's,
    stays as it is. An inherited figure is read at its source's effort."""
    steps = board_effort_steps(measured)
    out = dict(rows)
    for mid, row in rows.items():
        to = row.get("effort") if isinstance(row, dict) else None
        if to not in EFFORT_LADDER:
            continue
        moved: dict[str, float] = {}
        for key, step in steps.items():
            value = _figure(row, key)
            own = measured.get(mid)
            origin = (
                own if _figure(own, key) is not None else measured.get(_inherited_from(row) or "")
            )
            at = _board_effort(origin, key)
            if value is None or at is None or at == to or step == 0.0:
                continue
            levels = EFFORT_LADDER.index(to) - EFFORT_LADDER.index(at)
            moved[key] = round(value + step * levels, 4)
        if moved:
            out[mid] = {**row, "evaluations": {**row["evaluations"], **moved}}
    return out


def context_windows() -> dict[str, int]:
    """Each catalog model's context window in tokens (docs/context-windows.json,
    from OpenRouter's listing); empty when the file is missing or unreadable."""
    try:
        raw = json.loads(BUNDLED_CONTEXT_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return {}
    models = raw.get("models") if isinstance(raw, dict) else None
    if not isinstance(models, dict):
        return {}
    return {str(k): v for k, v in models.items() if isinstance(v, int) and v > 0}


@_data.cached_on("effort-tokens.json")
def _effort_tokens() -> dict[str, Any]:
    """docs/effort-tokens.json (update/measure_effort_tokens.py); empty when
    the file is missing or unreadable."""
    try:
        raw = json.loads(BUNDLED_EFFORT_TOKENS_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _positive(row: Any) -> dict[str, float]:
    if not isinstance(row, dict):
        return {}
    return {
        str(lv): float(v)
        for lv, v in row.items()
        if isinstance(v, int | float) and not isinstance(v, bool) and v > 0
    }


@_data.cached_on("effort-tokens.json")
def effort_token_multipliers() -> dict[str, dict[str, float]]:
    """Each measured model's output-token multiplier at each effort, relative
    to a typical model at high (docs/effort-tokens.json ``models``)."""
    models = _effort_tokens().get("models")
    if not isinstance(models, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for mid, row in models.items():
        levels = row.get("levels") if isinstance(row, dict) else None
        if not isinstance(levels, dict):
            continue
        by = _positive({lv: v.get("multiplier") for lv, v in levels.items() if isinstance(v, dict)})
        if by:
            out[str(mid)] = by
    return out


@_data.cached_on("effort-tokens.json")
def derived_token_multipliers() -> dict[str, dict[str, float]]:
    """The multiplier of each ladder model at each effort not measured,
    derived from its measured ones (docs/effort-tokens.json ``derived``)."""
    derived = _effort_tokens().get("derived")
    if not isinstance(derived, dict):
        return {}
    return {str(mid): by for mid, row in derived.items() if (by := _positive(row))}


@_data.cached_on("effort-tokens.json")
def settable_levels() -> dict[str, list[str]]:
    """The ladder levels each measured model's own API offers
    (docs/effort-tokens.json ``settable``): Gemini 4 Argon takes low, medium
    and high, and no surface sets it higher."""
    raw = _effort_tokens().get("settable")
    if not isinstance(raw, dict):
        return {}
    return {
        str(mid): [lv for lv in EFFORT_LADDER if lv in levels]
        for mid, levels in raw.items()
        if isinstance(levels, list) and levels
    }


@_data.cached_on("effort-tokens.json")
def effort_speeds() -> dict[str, float]:
    """First-party measured effective output throughput (tokens/s) per model
    from ``docs/effort-tokens.json`` ``speeds``."""
    raw = _effort_tokens().get("speeds")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for mid, row in raw.items():
        if not isinstance(row, dict):
            continue
        tps = row.get("median_output_tokens_per_second")
        if isinstance(tps, (int, float)) and not isinstance(tps, bool) and float(tps) > 0:
            out[str(mid)] = float(tps)
    return out


def _predecessor_token_multiplier(model_id: str, level: str) -> float | None:
    """The newest same-series predecessor's measured (else derived) output-token
    multiplier at ``level``, or ``None`` when no predecessor has one."""
    for table in (effort_token_multipliers(), derived_token_multipliers()):
        candidates = [
            old
            for old, mults in table.items()
            if level in mults and _series.is_newer(old, model_id)
        ]
        if candidates:
            best = max(candidates, key=lambda k: (_series.version(k), k))
            return table[best][level]
    return None


def token_use(model_id: str, level: str) -> tuple[float, bool]:
    """The output tokens ``model_id`` draws at ``level``, relative to a typical
    model at high, and whether that was measured: measured, else derived from
    the model's measured efforts, else inherited day-one from its newest
    measured/derived same-series predecessor, else the uniform
    EFFORT_TOKEN_MULTIPLIER."""
    measured = effort_token_multipliers().get(model_id, {})
    if level in measured:
        return measured[level], True
    derived = derived_token_multipliers().get(model_id, {})
    if level in derived:
        return derived[level], False
    predecessor = _predecessor_token_multiplier(model_id, level)
    if predecessor is not None:
        return predecessor, False
    return EFFORT_TOKEN_MULTIPLIER[level], False


def token_multiplier(
    model_id: str, level: str, measured: dict[str, dict[str, float]] | None = None
) -> float:
    """The output tokens ``model_id`` draws at ``level``, relative to a typical
    model at high (:func:`token_use`); with ``measured``, that table, else the
    uniform EFFORT_TOKEN_MULTIPLIER. A per-token price is the same at every
    effort; what a higher effort costs is these extra tokens."""
    if measured is not None:
        return measured.get(model_id, {}).get(level, EFFORT_TOKEN_MULTIPLIER[level])
    return token_use(model_id, level)[0]


def effort_price(blended: float, output_share: float, multiplier: float) -> float:
    """A model's price run at an effort, in USD per 1M blended tokens: its
    ``blended`` list price (3 input : 1 output tokens) with the output share
    (:func:`output_share`) scaled by ``multiplier`` (:func:`token_use`). An
    effort changes how much the model writes, not what it is sent, so the
    input stays: a typical model at high reads its list price, and a terse
    one is not discounted on the input it reads (2026-10-30)."""
    return blended * (1.0 - output_share + output_share * multiplier)


def nothing_fits(input_tokens: int, windows: dict[str, int] | None = None) -> bool:
    """True when no model with a known context window can hold
    ``input_tokens`` of material: the material is larger than any model
    takes, and a model whose window is unknown is no answer."""
    known = windows if windows is not None else context_windows()
    return bool(known) and len(too_small_for(input_tokens, known)) == len(known)


def too_small_for(input_tokens: int, windows: dict[str, int] | None = None) -> list[str]:
    """The catalog ids whose context window cannot hold ``input_tokens`` of
    material with CONTEXT_HEADROOM to spare. A model with no known window is
    kept: nothing says it cannot."""
    known = windows if windows is not None else context_windows()
    need = input_tokens * CONTEXT_HEADROOM
    return sorted(mid for mid, n in known.items() if n < need)


def with_composites(bench: dict[str, Any]) -> dict[str, Any]:
    """A copy of ``bench`` with each ``COMPOSITES`` key added to the
    evaluations of every row measured on all its parts: the mean of the row's
    mid-rank percentiles on those parts, among those rows (0 = lowest). A
    model's rows at other efforts (``effort_variants``) get the composite too,
    their percentiles taken among the headline rows. A row copied from an
    earlier version (:func:`inherit_unmeasured`) is not ranked: it takes that
    version's composites."""
    copies = {mid: source for mid, row in bench.items() if (source := _inherited_from(row))}
    out = _measured_composites({m: row for m, row in bench.items() if m not in copies})
    for mid, source in copies.items():
        merged = {**out.get(source, bench[mid]), "inherited_from": source}
        if _estimated(bench[mid]):
            # An estimate takes its source's composites and keeps its own index.
            own, theirs = _headline_index(bench[mid]), _headline_index(merged)
            if own is not None and theirs is not None:
                merged = _shifted(merged, own - theirs)
            merged["estimated"] = bench[mid]["estimated"]
        out[mid] = merged
    return out


def _measured_composites(bench: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for mid, row in bench.items():
        if isinstance(row, dict):
            evals = row.get("evaluations")
            out[mid] = {**row, "evaluations": dict(evals) if isinstance(evals, dict) else {}}
            variants = row.get("effort_variants")
            if isinstance(variants, dict):
                out[mid]["effort_variants"] = dict(variants)
        else:
            out[mid] = row
    for key, parts in COMPOSITES.items():
        rows: dict[str, list[float]] = {}
        for mid, row in out.items():
            if not isinstance(row, dict):
                continue
            vals = [row["evaluations"].get(p) for p in parts]
            if all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in vals):
                rows[mid] = [float(v) for v in vals]
        if not rows:
            continue
        columns = list(zip(*rows.values(), strict=True))
        n = len(rows)
        for mid, values in rows.items():
            # A lone measured model leads its own composite.
            pcts = [
                (sum(1 for x in col if x < v) + (sum(1 for x in col if x == v) - 1) / 2) / (n - 1)
                if n > 1
                else 1.0
                for v, col in zip(values, columns, strict=True)
            ]
            out[mid]["evaluations"][key] = sum(pcts) / len(pcts)
        # A model's row at another effort is placed among the headline rows,
        # so its composite reads on the same scale.
        for row in out.values():
            variants = row.get("effort_variants") if isinstance(row, dict) else None
            if not isinstance(variants, dict):
                continue
            for level, vrow in list(variants.items()):
                if not isinstance(vrow, dict):
                    continue
                evals = dict(vrow.get("evaluations") or {})
                vals = [evals.get(p) for p in parts]
                if not all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in vals):
                    continue
                pcts = [
                    (sum(1 for x in col if x < float(v)) + sum(1 for x in col if x == float(v)) / 2)
                    / len(col)
                    for v, col in zip(vals, columns, strict=True)
                ]
                evals[key] = sum(pcts) / len(pcts)
                variants[level] = {**vrow, "evaluations": evals}
    return out


def measured_levels(bench: dict[str, Any], model_id: str) -> dict[str, dict[str, Any]]:
    """The effort levels AA has measured ``model_id`` at, each with its row:
    the headline row at its own level (``aa_effort``) and every
    ``effort_variants`` row. Empty when AA names no level for the model (the
    row then stands for the model at whatever effort it runs)."""
    row = bench.get(model_id)
    if not isinstance(row, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    variants = row.get("effort_variants")
    if isinstance(variants, dict):
        out.update(
            {str(k): v for k, v in variants.items() if k in EFFORT_LADDER and isinstance(v, dict)}
        )
    level = row.get("effort") or row.get("aa_effort")
    if isinstance(level, str) and level in EFFORT_LADDER:
        out[level] = row
    return out


def _evidence(
    bench: dict[str, Any], model_id: str, key: str | None, level: str | None = None
) -> float | None:
    """The benchmark figure ``key`` for ``model_id``: its headline row's, or
    with ``level`` its row at that effort (None when unmeasured there)."""
    if key is None:
        return None
    row = bench.get(model_id)
    if key == "median_output_tokens_per_second":
        if isinstance(row, dict):
            v = row.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                if float(v) > 0:
                    return float(v)
        return effort_speeds().get(model_id)
    if not isinstance(row, dict):
        return None
    if level is not None:
        row = measured_levels(bench, model_id).get(level)
        if row is None:
            return None
    evals = row.get("evaluations")
    v = evals.get(key) if isinstance(evals, dict) else None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
        return None
    return float(v)


def blended_price(model: dict[str, Any]) -> float:
    inp = float(model.get("input_price_per_1m") or 0.0)
    out = float(model.get("output_price_per_1m") or 0.0)
    return (3.0 * inp + out) / 4.0


def output_share(model: dict[str, Any]) -> float:
    """How much of ``model``'s blended price its output tokens make up: the
    part an effort scales (:func:`effort_price`)."""
    inp = float(model.get("input_price_per_1m") or 0.0)
    out = float(model.get("output_price_per_1m") or 0.0)
    return out / (3.0 * inp + out) if 3.0 * inp + out > 0 else 0.0


def market_exchange_rate(
    catalog: dict[str, Any],
    bench: dict[str, Any],
    task: Task | None = None,
    scale: EvidenceScale | None = None,
) -> float:
    """K: the market's exchange rate between price and quality, in the SCORE'S
    OWN quality units — the OLS slope of this category's blended quality (the
    same ``_quality`` the score uses) on log10(blended price) over every
    measured catalog model. Fitting on raw AA-index units and applying it to a
    min-max-stretched quality would understate the market line by the stretch
    factor (2× and more), so the fit is done on the stretched values. Falls
    back to ``DEFAULT_K`` when fewer than three models are measured or the
    slope is not positive (speed: faster models are cheaper, so there is no
    market line to anchor on)."""
    if task is None:
        task = Task("planning", "medium")
    bench = with_composites(bench)
    key = CATEGORY_EVIDENCE[task.category]
    if scale is None:
        scale = _evidence_scale(catalog, bench, key)
    xs: list[float] = []
    ys: list[float] = []
    for m in catalog.get("models", []):
        if not isinstance(m, dict) or _unmeasured_for(bench.get(str(m.get("id", ""))), key):
            continue
        price = blended_price(m)
        if price <= 0:
            continue
        q, source, _letter = _quality(m, task, bench, scale)
        if source == "letter":
            continue
        xs.append(math.log10(price))
        ys.append(q)
    n = len(xs)
    slope: float | None = None
    if n >= 3:
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
        if sxx > 0:
            slope = sxy / sxx
    if slope is not None and slope > 0:
        return slope
    if task.category != "planning":
        # No usable market line in this category (too few measured models, or
        # price and quality anti-correlate as they do for speed): anchor on the
        # general-intelligence fit instead of a raw constant.
        return market_exchange_rate(catalog, bench, Task("planning", task.complexity))
    return DEFAULT_K


# --------------------------------------------------------------------------- #
# User-context readers (bounded regexes over Markdown; the text is untrusted)
# --------------------------------------------------------------------------- #

_HEADROOM_RE: Final = re.compile(
    r"\*\*Consumption headroom:\*\*\s*`?(uncapped|capped)`?", re.IGNORECASE
)
# Both documented forms: the template's fenced ``platforms.allowed:   a, b``
# and the bold ``**platforms.allowed:** `a`, `b```. Values must look like
# access-method ids; prose such as ``(none declared)`` is dropped.
_PLATFORMS_RE: Final = re.compile(
    r"(?:\*\*)?platforms\.(allowed|excluded)(?:\*\*)?[ \t]*:(?:\*\*)?(.*)",
    re.IGNORECASE,
)
_ROADMAP_PLATFORMS_RE: Final = re.compile(
    r"(?:\*\*)?platforms\.roadmap(?:\*\*)?[ \t]*:(?:\*\*)?(.*)",
    re.IGNORECASE,
)
_PLATFORM_ID_RE: Final = re.compile(r"[a-z0-9][a-z0-9-]*")
_JURIS_HEADING_RE: Final = re.compile(r"\*\*Allowed jurisdictions[^*\n]*\*\*", re.IGNORECASE)
_JURIS_LIST_RE: Final = re.compile(r"`?([a-z]{2,7}(?:[ \t]*,[ \t]*[a-z]{2,7})*)`?", re.IGNORECASE)
_POOL_STATE_RE: Final = re.compile(r"\b(headroom|tight|exhausted)\b", re.IGNORECASE)
_BUDGET_RE: Final = re.compile(
    r"\*\*Budget priority:\*\*\s*`?(cheap|cost|balanced|best|quality)`?", re.IGNORECASE
)
_BUDGET_ALIASES: Final[dict[str, str]] = {"cost": "cheap", "quality": "best"}


def consumption_headroom(text: str) -> str:
    m = _HEADROOM_RE.search(text)
    return m.group(1).lower() if m else "capped"


def declared_budget(text: str) -> str:
    """The user-context's ``Budget priority`` (cheap / balanced / best), with
    the selector's Cost / Quality labels accepted as aliases; ``balanced`` when
    absent."""
    m = _BUDGET_RE.search(text or "")
    if not m:
        return "balanced"
    value = m.group(1).lower()
    return _BUDGET_ALIASES.get(value, value)


def _parse_platform_ids(rest: str) -> set[str]:
    return {
        token.strip("`").lower()
        for token in re.split(r"[,\s]+", rest.strip(" \t"))
        if _PLATFORM_ID_RE.fullmatch(token.strip("`").lower())
    }


def platform_filters(text: str) -> tuple[set[str], set[str]]:
    allowed: set[str] = set()
    excluded: set[str] = set()
    for line in text.split("\n"):
        match = _PLATFORMS_RE.fullmatch(line.strip(" \t"))
        if match is None:
            continue
        kind, rest = match.groups()
        (allowed if kind.lower() == "allowed" else excluded).update(_parse_platform_ids(rest))
    return allowed, excluded


def roadmap_platforms(text: str) -> set[str]:
    """Access-method ids declared under ``platforms.roadmap`` for interactive
    roadmap ladders; empty when absent or placeholder (e.g. ``(none declared)``)."""
    ids: set[str] = set()
    for line in text.split("\n"):
        match = _ROADMAP_PLATFORMS_RE.fullmatch(line.strip(" \t"))
        if match is None:
            continue
        ids.update(_parse_platform_ids(match.group(1)))
    return ids


def allowed_jurisdictions(text: str) -> set[str]:
    for heading in _JURIS_HEADING_RE.finditer(text):
        pos = heading.end()
        # Consume each whitespace run once; adjacent regex stars can revisit
        # the same run polynomially when no jurisdiction follows it.
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        if pos < len(text) and text[pos] == ":":
            pos += 1
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        while pos < len(text) and text[pos] == "\n":
            pos += 1
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        values = _JURIS_LIST_RE.match(text, pos)
        if values:
            return {part.strip().lower() for part in values.group(1).split(",")}
    return set(BASELINE_JURISDICTIONS)


# The Resets cell of a Usage-pool row: "Tue 2026-09-22 20:00 EDT", "2026-09-22",
# or free text such as "rolling". Only a dated cell can expire a row.
_RESET_RE: Final = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[ T]+(\d{1,2}):(\d{2}))?(?:\s*([A-Z]{2,4}))?")
# The zones an operator writes by hand. An unlisted one is NOT guessed at.
_TZ_OFFSETS: Final[dict[str, int]] = {
    "UTC": 0,
    "GMT": 0,
    "Z": 0,
    "EDT": -4,
    "EST": -5,
    "CDT": -5,
    "CST": -6,
    "MDT": -6,
    "MST": -7,
    "PDT": -7,
    "PST": -8,
    "BST": 1,
    "CET": 1,
    "CEST": 2,
}


def _reset_passed(cell: str, now: datetime) -> bool:
    """True only when the Resets cell names a moment that is CERTAINLY past.

    The asymmetry is the point. Keeping a stale `exhausted` row costs
    quality — the selector routes work off a pool that has in fact reset
    (seen 2026-09-22: every coding step went to Codex a day after Claude's
    weekly pool rolled). Wrongly expiring a LIVE row costs money — an
    exhausted pool's overflow bills at list price, the failure that burned
    ~$500 in a day. So anything unreadable keeps its declared state, and a
    time in an unrecognised zone must be a full day past before it counts."""
    m = _RESET_RE.search(cell or "")
    if not m:
        return False
    try:
        day = datetime.strptime(m.group(1), "%Y-%m-%d")
    except ValueError:
        return False
    hour, minute, zone = m.group(2), m.group(3), (m.group(4) or "").upper()
    if hour is None:
        # A bare date: the reset is at some point that day, in some zone.
        return now >= day.replace(tzinfo=timezone.utc) + timedelta(days=2)
    local = day.replace(hour=int(hour), minute=int(minute))
    if zone in _TZ_OFFSETS:
        at = local.replace(tzinfo=timezone(timedelta(hours=_TZ_OFFSETS[zone])))
        return now >= at
    return now >= local.replace(tzinfo=timezone.utc) + timedelta(days=1)


def pool_states(text: str, *, now: datetime | None = None) -> list[tuple[str, str, str]]:
    """Rows of the ``Usage-pool status`` table as (pool name, state, notes).
    The State cell may be decorated (backticks, bold, a trailing note); the
    first headroom / tight / exhausted word wins.

    A `tight` / `exhausted` row whose Resets time has passed reads as
    `headroom`: the operator writes the row when a cap binds and cannot be
    relied on to flip it back when the window rolls, so the table must not
    outlive its own reset. The note records why, for the audit line. A fixed
    OpenRouter prepaid reserve never refills because a dated cell passed."""
    now = now or datetime.now(timezone.utc)
    section = _cost._extract_section(text, "Usage-pool status")
    rows: list[tuple[str, str, str]] = []
    for row in _cost._parse_markdown_table(section):
        if len(row) < 3:
            continue
        name = row[0].strip()
        m = _POOL_STATE_RE.search(row[2])
        notes = row[4].strip() if len(row) > 4 else ""
        if not m or name.lower() == "pool":
            continue
        state = m.group(1).lower()
        reset = row[3].strip() if len(row) > 3 else ""
        if (
            state in ("tight", "exhausted")
            and "openrouter" not in name.lower()
            and _reset_passed(reset, now)
        ):
            notes = f"declared {state}, but its reset ({reset}) has passed"
            state = "headroom"
        rows.append((name, state, notes))
    return rows


_PLAN_WORDS: Final[frozenset[str]] = frozenset(
    {"max", "pro", "plus", "ultra", "go", "team", "premium"}
)


def _family_words(catalog: dict[str, Any]) -> set[str]:
    """Lower-case first words of catalog model names ("fable", "opus", "gpt-5.6",
    …) — the vocabulary a pool row uses to scope itself to one model family."""
    words: set[str] = set()
    for m in catalog.get("models", []):
        if not isinstance(m, dict):
            continue
        first = str(m.get("name", "")).split(" ")[0].strip().lower()
        if len(first) >= 3:
            words.add(first)
    return words


def _pool_state_for(
    tier: dict[str, Any] | None,
    pools: list[tuple[str, str, str]],
    *,
    model_name: str = "",
    family_words: frozenset[str] | set[str] = frozenset(),
    platform_id: str = "",
) -> tuple[str, str]:
    """Worst declared state among pool rows that belong to this subscription
    tier, and that row's notes. A row belongs to the tier when its name
    contains the tier's name minus its price tag (a "claude.ai Max — weekly"
    row matches "claude.ai Max ($200)"), or names the provider together with a
    plan word ("Anthropic Max weekly"). Collector labels can also name the
    funded surface (Codex, Antigravity, Claude subscription).
    A row that names a model family ("…
    Fable 50% sub-cap") applies only to models of that family. Unknown →
    headroom."""
    if tier is None or not pools:
        return "headroom", ""
    tier_name = str(tier.get("tier", "")).lower()
    provider = str(tier.get("provider", "")).lower()
    stem = _cost._canonical_tier_name(tier_name)
    order = {"headroom": 0, "tight": 1, "exhausted": 2}
    model_low = model_name.lower()
    worst, worst_notes = "headroom", ""
    for name, state, notes in pools:
        low = _cost.catalog_plan_names(name.lower())
        tokens = set(re.split(r"[^a-z0-9.]+", low))
        by_stem = bool(stem) and stem in low
        by_provider = bool(provider) and provider in tokens and bool(tokens & _PLAN_WORDS)
        by_surface = (
            (platform_id == "codex-cli" and "codex" in tokens)
            or (platform_id == "antigravity" and "antigravity" in tokens)
            or (
                platform_id == "claude-code"
                and ("claude-code" in low or {"claude", "subscription"} <= tokens)
            )
        )
        if not (by_stem or by_provider or by_surface):
            continue
        scoped = tokens & set(family_words)
        if scoped and not any(w in model_low for w in scoped):
            continue  # a row about another model family on the same tier
        if order[state] > order[worst]:
            worst, worst_notes = state, notes
    return worst, worst_notes


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #


def effort_for(task: Task, headroom: str, scarcity: float) -> str:
    """The complexity ladder (the selector's <thinking-context> rule), with
    the same adjustments the prose makes: cross-cutting planning / knowledge
    bump one rung; `best` bumps one rung; `cheap` on a path that costs
    something drops one; `uncapped` headroom on a free path raises to max."""
    rung = {"low": 0, "medium": 1, "high": 2}[task.complexity]
    if task.complexity == "high" and task.novel:
        rung = 3
    if task.category in {"planning", "knowledge"} and task.complexity != "low":
        rung += 1
    if task.budget == "best":
        rung += 1
    if task.budget == "cheap" and scarcity > 0:
        rung -= 1
    free = headroom == "uncapped" and scarcity == 0
    if free:
        rung = 4
    rung = max(0, min(4 if free else 3, rung))
    return EFFORT_LADDER[rung]


def normalize_level(value: str) -> str:
    """An effort level name compared case- and spacing-free: "XHigh",
    "x-high" and "Extra high" are all ``xhigh``."""
    level = re.sub(r"[\s_-]+", "", value.strip().lower())
    return {"extrahigh": "xhigh"}.get(level, level)


def native_levels(
    platform: str, model: str, *, catalog: dict[str, Any] | None = None
) -> list[str] | None:
    """The levels ``platform``'s effort dial offers for ``model``, lowest
    first, as the catalog records them from that surface's own docs: the
    method's ``effort_levels_by_model`` entry where its docs distinguish
    models (a model they leave out has no documented dial), else its
    ``effort_levels``. None when the catalog documents no dial; the engine
    then maps the scorer's level to the surface itself."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    for method in cat.get("access_methods", []):
        if not isinstance(method, dict) or method.get("id") != platform:
            continue
        by_model = method.get("effort_levels_by_model")
        levels = by_model.get(model) if isinstance(by_model, dict) else method.get("effort_levels")
        if isinstance(levels, list) and levels and all(isinstance(x, str) for x in levels):
            return list(levels)
        return None
    return None


def native_level(
    platform: str, model: str, scorer_level: str, *, catalog: dict[str, Any] | None = None
) -> str | None:
    """The level to set on ``platform``'s dial for ``model`` when the scorer
    says ``scorer_level``: the native level of that name, else the highest
    native level below it, else the dial's lowest. None when the catalog
    documents no dial for the pair."""
    levels = native_levels(platform, model, catalog=catalog)
    if not levels:
        return None
    want = normalize_level(scorer_level)
    for level in levels:
        if normalize_level(level) == want:
            return level
    order = {name: i for i, name in enumerate(LEVEL_ORDER)}
    if want in order:
        below = [lv for lv in levels if order.get(normalize_level(lv), len(order)) < order[want]]
        if below:
            return max(below, key=lambda lv: order[normalize_level(lv)])
    return levels[0]


def candidate_levels(c: Candidate, catalog: dict[str, Any]) -> list[str] | None:
    """The levels a pick on ``c`` may be set at: the one its plan fixes the
    dial at (``fixed_effort``), else its platform's documented dial
    (:func:`native_levels`)."""
    if c.fixed_effort is not None:
        return [c.fixed_effort]
    return native_levels(c.platform_id, c.model_id, catalog=catalog)


def candidate_level(c: Candidate, scorer_level: str, catalog: dict[str, Any]) -> str | None:
    """:func:`native_level` for a pick on ``c``: the level its plan fixes the
    dial at wherever the plan fixes one."""
    if c.fixed_effort is not None:
        return c.fixed_effort
    return native_level(c.platform_id, c.model_id, scorer_level, catalog=catalog)


def _scorer_level(native: str) -> str:
    """The scorer level a native level stands for: the highest of
    EFFORT_LADDER at or below it, floored at ``low`` (Gemini's ``minimal``)
    and capped at ``max`` (Codex's ``ultra``)."""
    level = normalize_level(native)
    if level in EFFORT_LADDER:
        return level
    order = {name: i for i, name in enumerate(LEVEL_ORDER)}
    rank = order.get(level)
    if rank is None:
        return EFFORT_LADDER[0]
    at_or_below = [e for e in EFFORT_LADDER if order[e] <= rank]
    return at_or_below[-1] if at_or_below else EFFORT_LADDER[0]


def _quality(
    model: dict[str, Any],
    task: Task,
    bench: dict[str, Any],
    scale: EvidenceScale | None,
    level: str | None = None,
) -> tuple[float, str, str]:
    """The model's quality for the task's category: its headline evidence, or
    with ``level`` its evidence at that effort; in speed blended with its
    letter, in a derived category (:data:`DERIVED_LETTER_CATEGORIES`) alone."""
    raw_tiers = model.get("tiers")
    tiers: dict[str, Any] = raw_tiers if isinstance(raw_tiers, dict) else {}
    letter = str(tiers.get(task.category, "C")).upper()
    letter_q = LETTER_QUALITY.get(letter, 30.0)
    if scale is None:
        # No evidence exists for this category at all (multimodal): every model
        # is on its letter, so there is nothing to discount against.
        return letter_q, "letter", letter
    points = _evidence_points(str(model.get("id", "")), task, bench, scale, level)
    if points is None:
        return max(0.0, letter_q - UNMEASURED_DISCOUNT), "letter", letter
    if task.category in DERIVED_LETTER_CATEGORIES:
        return points, f"bench:{CATEGORY_EVIDENCE[task.category]}", letter
    q = EVIDENCE_WEIGHT * points + (1.0 - EVIDENCE_WEIGHT) * letter_q
    return q, f"bench:{CATEGORY_EVIDENCE[task.category]}+letter", letter


def _evidence_points(
    model_id: str,
    task: Task,
    bench: dict[str, Any],
    scale: EvidenceScale | None,
    level: str | None = None,
) -> float | None:
    """The category's evidence for ``model_id`` (at ``level`` when given) on
    its 0–100 scale, or None when unmeasured or the category has none."""
    if scale is None:
        return None
    key = CATEGORY_EVIDENCE[task.category]
    # Throughput is the endpoint's at any effort (AA leaves it unmeasured on
    # most of a model's other-effort rows, and its figures there are noise):
    # speed reads the headline row's.
    at = None if key == "median_output_tokens_per_second" else level
    v = _evidence(bench, model_id, key, at)
    return None if v is None else scale.points(v)


@dataclass(frozen=True)
class EvidenceScale:
    """Maps a raw AA figure onto 0–100 quality points across the measured
    catalog: min-max between ``lo`` and ``hi``, or, for a ``RANK_SCALED``
    category, the figure's mean rank among ``ranked`` (sorted ascending; ties
    share their mean rank), from 0 for the lowest to 100 for the highest."""

    lo: float
    hi: float
    ranked: tuple[float, ...] = ()

    def points(self, v: float) -> float:
        if self.ranked:
            below = sum(1 for x in self.ranked if x < v)
            tied = sum(1 for x in self.ranked if x == v)
            return 100.0 * (below + (tied - 1) / 2) / (len(self.ranked) - 1)
        return max(0.0, min(100.0, 100.0 * (v - self.lo) / (self.hi - self.lo)))


def _evidence_scale(
    catalog: dict[str, Any], bench: dict[str, Any], key: str | None
) -> EvidenceScale | None:
    """None when fewer than three catalog models are measured or they all score
    the same: every model then stands on its letter."""
    if key is None:
        return None
    vals = [
        v
        for m in catalog.get("models", [])
        if isinstance(m, dict) and not _unmeasured_for(bench.get(str(m.get("id", ""))), key)
        for v in [_evidence(bench, str(m.get("id", "")), key)]
        if v is not None
    ]
    if len(vals) < 3 or max(vals) <= min(vals):
        return None
    ranked = tuple(sorted(vals)) if key in _RANK_SCALED_KEYS else ()
    return EvidenceScale(min(vals), max(vals), ranked)


def _funding_for(
    method: dict[str, Any],
    catalog: dict[str, Any],
    text: str,
    headroom: str,
    pools: list[tuple[str, str, str]],
    *,
    model_name: str = "",
    family_words: frozenset[str] | set[str] = frozenset(),
) -> tuple[str, str, float, str]:
    """(funding class, pool state, scarcity, note) for one access method."""
    reserve = _cost._openrouter_reserve_state(text) if method.get("id") == "openrouter" else None
    if reserve == "exhausted":
        return (
            "unfunded",
            "exhausted",
            SCARCITY["unfunded"],
            "OpenRouter prepaid reserve exhausted; add credits",
        )
    kind, tier = _cost._resolve_funding(method, catalog, text)
    if kind == _cost.FUNDING_LOCAL:
        return "local", "n/a", SCARCITY["local"], ""
    if kind == _cost.FUNDING_UNFUNDED_LOCAL:
        return "unfunded", "n/a", SCARCITY["unfunded"], "local runtime or model not declared"
    if kind == "per-token":
        # `_resolve_funding` says per-token both for a real per-token method and
        # for a subscription surface the user holds no plan/key for; tell them
        # apart by the method's own billing.
        if str(method.get("billing", "")) == "per-token":
            api_keys = _cost._parse_active_api_keys(text)
            if api_keys.get(str(method.get("provider", "")).lower(), False):
                return (
                    "api-key",
                    reserve or "n/a",
                    SCARCITY["api-key"],
                    "reserve tight" if reserve == "tight" else "",
                )
            return "unfunded", "n/a", SCARCITY["unfunded"], "no API key declared"
        model_id = str(method.get("_model_id", "")).strip()
        held = model_id and _cost.plan_leaves_out(method, catalog, text, model_id)
        if held:
            return (
                "unfunded",
                "n/a",
                SCARCITY["unfunded"],
                f"{held.get('tier')} does not include it",
            )
        return "unfunded", "n/a", SCARCITY["unfunded"], "no subscription or key declared"
    if tier is None:
        # subscription-or-key satisfied by an API key.
        return "api-key", "n/a", SCARCITY["api-key"], ""
    state, notes = _pool_state_for(
        tier,
        pools,
        model_name=model_name,
        family_words=family_words,
        platform_id=str(method.get("id", "")),
    )
    if state == "exhausted" and "overflow off" in notes.lower():
        api_keys = _cost._parse_active_api_keys(text)
        if str(method.get("billing", "")) == "subscription-or-key" and api_keys.get(
            str(method.get("provider", "")).lower(), False
        ):
            return (
                "api-key",
                "exhausted",
                SCARCITY["api-key"],
                "pool exhausted (overflow off): running on the declared key at list price",
            )
        return "unfunded", "exhausted", SCARCITY["unfunded"], "pool exhausted, overflow off"
    if state == "exhausted":
        return (
            "subscription",
            "exhausted",
            SCARCITY["subscription-exhausted"],
            "pool exhausted: overflow bills at list price",
        )
    if state == "tight":
        return "subscription", "tight", SCARCITY["subscription-tight"], "pool tight"
    if headroom == "uncapped":
        return "subscription", "uncapped", SCARCITY["subscription-uncapped"], ""
    return "subscription", "headroom", SCARCITY["subscription-headroom"], ""


def _fixed_effort(
    method: dict[str, Any], model_id: str, catalog: dict[str, Any], text: str
) -> str | None:
    """The native level the held plan funding ``method`` fixes ``model_id``'s
    dial at: the funding tier's ``fixed_effort`` (Grok Build's Plus runs its
    models at medium), on a model the surface documents a dial for. A model
    with no dial there has no level to fix; None where the user sets it."""
    _, tier = _cost._resolve_funding(_cost._with_model(method, model_id), catalog, text)
    level = tier.get("fixed_effort") if isinstance(tier, dict) else None
    if not isinstance(level, str):
        return None
    return native_level(str(method.get("id", "")), model_id, level, catalog=catalog)


def _run_level(c: Candidate, task: Task, headroom: str) -> str:
    """The scorer level a pick on ``c`` runs at for ``task``'s posture: the
    effort AA measured it at, else the level its plan fixes the dial at,
    else the posture's (:func:`effort_for`)."""
    if c.evidence_level is not None:
        return c.evidence_level
    if c.fixed_effort is not None:
        return _scorer_level(c.fixed_effort)
    return effort_for(task, headroom, c.scarcity)


def _platform_key(
    c: Candidate, dial: bool = False, first_party: bool = True
) -> tuple[bool, float, int, int, int, int, str]:
    """A platform's standing for one model: funded first, then the score, the
    subscription over a key, the agent surface, the maker's own surface over
    a third-party host (so Claude models prefer Claude Code over Antigravity
    even when both expose a dial), then the surface whose effort dial the
    catalog documents for the model (``dial``), where a pick's effort can be
    set exactly."""
    return (
        c.funding == "unfunded",
        -c.score,
        FUNDING_PREFERENCE.get(c.funding, 3),
        0 if c.platform_id in AGENT_SURFACES else 1,
        0 if first_party else 1,
        0 if dial else 1,
        c.platform_id,
    )


def _candidate_aa(c: Candidate, bench: dict[str, Any]) -> float | None:
    direct = _evidence(bench, c.model_id, FRONTIER_INDEX, c.evidence_level)
    if direct is not None or c.evidence_level is None:
        return direct
    if _single_effort_frontier(bench):
        return estimated_aa_index(bench, c.model_id, c.evidence_level)
    return None


def rank(
    task: Task,
    user_context_text: str,
    *,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
    top: int | None = None,
    effort_aware: bool = True,
    latest_only: bool = True,
    neutral_pools: bool = False,
    allowed_platforms: set[str] | frozenset[str] | None = None,
) -> Ranking:
    """Rank every reachable (model, platform) pair for ``task``.

    With ``latest_only`` (the default) a model never stands on a platform that
    also offers a newer version of its series (:mod:`roadmodel.series`): the
    operator's rule is that a recommendation names the latest version, so
    GPT-6 Sol is never recommended where GPT-6.1 Sol runs. ``neutral_pools``
    reads every usage pool as `headroom`, for a recommendation meant to
    outlive today's pool states (a roadmap's Settings ladder).

    With ``effort_aware`` (the default), a model AA has measured at several
    efforts stands at the one that scores best for the task's posture, among
    those it may run (:func:`effort_settings`), its quality, requirement
    penalty (in the category and in general capability) and cost read there;
    a model measured only at efforts the task does not run is left out. Off,
    every model stands on its headline row at its posture's effort: the pool
    :func:`ladder` expands itself."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    raw_bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    bench = with_composites(raw_bench)
    text = user_context_text or ""
    headroom = consumption_headroom(text)
    pools = pool_states(text)
    if neutral_pools:
        pools = [(name, "headroom", "") for name, _, _ in pools]
    allowed_p, excluded_p = platform_filters(text)
    juris = allowed_jurisdictions(text)
    unavailable = {m.strip() for m in (unavailable_models or [])}
    scale = _evidence_scale(cat, bench, CATEGORY_EVIDENCE[task.category])
    k = market_exchange_rate(cat, bench, task, scale)
    lam = BUDGET_LAMBDA[task.budget] * (
        NOVEL_COST_WEIGHT
        if (task.novel and task.complexity == "high")
        else COMPLEXITY_COST_WEIGHT[task.complexity]
    )
    requirement = (
        REQUIREMENT_NOVEL
        if (task.novel and task.complexity == "high")
        else REQUIREMENT[task.complexity]
    )

    methods = [m for m in cat.get("access_methods", []) if isinstance(m, dict)]
    method_ids = {str(m.get("id", "")) for m in methods}
    families = frozenset(_family_words(cat))
    catalog_ids = {str(m.get("id", "")) for m in cat.get("models", []) if isinstance(m, dict)}
    candidates: list[Candidate] = []
    excluded: list[dict[str, str]] = []
    # A platform list is only as good as its ids: unknown tokens are reported
    # and ignored, and a list with no known id is treated as undeclared rather
    # than as "allow nothing".
    for label, ids in (("platforms.allowed", allowed_p), ("platforms.excluded", excluded_p)):
        for unknown in sorted(ids - method_ids):
            excluded.append(
                {"model": "", "reason": f"unknown access-method id in {label}: {unknown}"}
            )
    allowed_p &= method_ids
    excluded_p &= method_ids
    extra_allowed = set(allowed_platforms) & method_ids if allowed_platforms is not None else set()
    effective_allowed: set[str] | None
    if allowed_p and extra_allowed:
        effective_allowed = allowed_p & extra_allowed
    elif allowed_p:
        effective_allowed = allowed_p
    elif extra_allowed:
        effective_allowed = extra_allowed
    else:
        effective_allowed = None

    for model in cat.get("models", []):
        if not isinstance(model, dict):
            continue
        model_id = str(model.get("id", ""))
        if not model_id:
            continue
        if model_id in unavailable:
            excluded.append({"model": model_id, "reason": "unavailable"})
            continue
        # The successor is the same maker's, no dearer, and rated at least as
        # high everywhere; a benched successor keeps the older model in play.
        successor = str(model.get("superseded_by") or "")
        if latest_only and successor and successor in catalog_ids and successor not in unavailable:
            excluded.append({"model": model_id, "reason": f"superseded by {successor}"})
            continue
        if str(model.get("jurisdiction", "")).lower() not in juris:
            excluded.append({"model": model_id, "reason": "jurisdiction"})
            continue
        provider = _cost.model_provider(model_id, cat) or str(model.get("provider", "unknown"))
        quality, source, letter = _quality(model, task, bench, scale)
        points = _evidence_points(model_id, task, bench, scale)
        shortfall = max(0.0, requirement - quality)
        penalty = SHORTFALL_SLOPE * shortfall
        price = blended_price(model)

        best_for_model: Candidate | None = None
        best_dial = False
        best_first_party = False
        newer_here: list[str] = []
        for method in methods:
            supports = method.get("supports_models") or method.get("supports-models") or []
            if model_id not in supports:
                continue
            if latest_only:
                newer = [
                    m
                    for m in supports
                    if m in catalog_ids and m not in unavailable and _series.is_newer(model_id, m)
                ]
                if newer:
                    newer_here.extend(newer)
                    continue
            pid = str(method.get("id", ""))
            if effective_allowed is not None and pid not in effective_allowed:
                continue
            if pid in excluded_p:
                continue
            pj = str(method.get("provider_jurisdiction", "us")).lower()
            if pj != "local" and pj not in juris:
                continue  # `local` runs on the operator's hardware: passes every list
            if task.category == "speed" and str(method.get("billing", "")) == "local":
                # Speed evidence is the hosted providers' measured throughput;
                # the operator's own hardware runs at its own, unmeasured pace.
                continue
            funding, state, scarcity, note = _funding_for(
                _cost._with_model(method, model_id),
                cat,
                text,
                headroom,
                pools,
                model_name=str(model.get("name", model_id)),
                family_words=families,
            )
            fixed = (
                _fixed_effort(method, model_id, cat, text) if funding == "subscription" else None
            )
            effort = _scorer_level(fixed) if fixed else effort_for(task, headroom, scarcity)
            mult = token_multiplier(model_id, effort)
            share = output_share(model)
            eff_cost = effort_price(price, share, mult) * scarcity
            decades = math.log10(max(eff_cost, COST_FLOOR_USD) / COST_FLOOR_USD)
            cost_pen = lam * k * decades
            score = quality - penalty - cost_pen
            notes = [n for n in [note] if n]
            if funding == "unfunded":
                notes.append("UNFUNDED: not reachable with the declared subscriptions / keys")
            if task.category in AGENT_CATEGORIES and pid in AGENT_SURFACES:
                score += 0.5  # coding-agent surface nudge on an otherwise-tied cost
                notes.append("coding-agent surface")
            c = Candidate(
                model_id=model_id,
                model_name=str(model.get("name", model_id)),
                provider=provider,
                platform_id=pid,
                platform_name=str(method.get("name", pid)),
                funding=funding,
                pool_state=state,
                quality=round(quality, 2),
                quality_source=source,
                letter=letter,
                requirement=requirement,
                requirement_penalty=round(penalty, 2),
                blended_price_usd=round(price, 4),
                output_share=round(share, 4),
                scarcity=scarcity,
                effort=effort,
                effort_multiplier=mult,
                effective_cost_usd=round(eff_cost, 4),
                cost_decades=round(decades, 3),
                cost_penalty=round(cost_pen, 2),
                score=round(score, 2),
                notes=notes,
                evidence_points=None if points is None else round(points, 2),
                aa_inherited_from=_inherited_from(bench.get(model_id)),
                aa_estimated=_estimated(bench.get(model_id)),
                aa_estimate_penalty=_penalty(bench.get(model_id)),
                fixed_effort=fixed,
            )
            # One row per model: its best reachable platform. A funded platform
            # always beats an unfunded one regardless of score; equal scores go
            # to the subscription surface over a key, then to the agent surface,
            # then to the surface whose effort dial the catalog documents.
            dial = native_levels(pid, model_id, catalog=cat) is not None
            first_party = str(method.get("provider", "")).lower() == provider.lower()
            if best_for_model is None or _platform_key(c, dial, first_party) < _platform_key(
                best_for_model, best_dial, best_first_party
            ):
                best_dial = dial
                best_first_party = first_party
                best_for_model = c
        if best_for_model is None:
            reason = (
                f"a newer version ({max(set(newer_here), key=_series.version)}) runs "
                "on every platform that offers it"
                if newer_here
                else "no platform reaches it under the filters"
            )
            excluded.append({"model": model_id, "reason": reason})
            continue
        candidates.append(best_for_model)

    if effort_aware and candidates:
        settings = effort_settings(
            candidates, task, headroom, lam=lam, k=k, catalog=cat, benchmarks=raw_bench
        )
        best: dict[str, Candidate] = {}
        for c in settings:
            held = best.get(c.model_id)
            if held is None or (c.score, -c.effective_cost_usd) > (
                held.score,
                -held.effective_cost_usd,
            ):
                best[c.model_id] = c
        for c in candidates:
            if c.model_id not in best:
                excluded.append(
                    {
                        "model": c.model_id,
                        "reason": "measured only at efforts this task does not run",
                    }
                )
        candidates = [best[c.model_id] for c in candidates if c.model_id in best]

    # Funded first, then score, then cheaper, then id — deterministic.
    candidates.sort(
        key=lambda c: (c.funding == "unfunded", -c.score, c.effective_cost_usd, c.model_id)
    )
    primary = candidates[0] if candidates else None
    backup: Candidate | None = None
    warning: str | None = None
    if primary is not None:
        others = [
            c for c in candidates[1:] if c.provider != primary.provider and c.funding != "unfunded"
        ]
        if others:
            # The best-scoring other maker's model, else the cheapest one the
            # evidence cannot tell from it (:func:`_near_tied`), whatever the
            # posture: at budget best the score barely prices a model, and a
            # fraction of an AA point within noise would buy a dearer backup.
            ref = others[0]
            band = _aa_band(bench, cat)

            backup = min(
                (
                    c
                    for c in others
                    if _near_tied(
                        c,
                        _candidate_aa(c, bench),
                        ref,
                        _candidate_aa(ref, bench),
                        task.category,
                        band,
                    )
                ),
                key=lambda c: (c.effective_cost_usd, -c.score, c.model_id),
            )
        if backup is None:
            funded_providers = sorted({c.provider for c in candidates if c.funding != "unfunded"})
            warning = (
                "No cross-provider backup: the user-context funds only "
                f"{', '.join(funded_providers) or 'nothing'}. Add a second subscription or "
                "API key so an outage or an exhausted pool has somewhere to go."
            )
    if top is not None:
        candidates = candidates[: max(0, top)]
    return Ranking(
        task=task,
        k_points_per_decade=round(k, 2),
        lam=lam,
        primary=primary,
        backup=backup,
        backup_warning=warning,
        candidates=candidates,
        excluded=excluded,
    )


# --------------------------------------------------------------------------- #
# The Cost / Balanced / Quality ladder, read off the operator's own frontier
# --------------------------------------------------------------------------- #

LADDER_TIERS: Final[tuple[str, ...]] = ("cost", "balanced", "quality")
# The posture each rung's effort follows (effort_for).
TIER_BUDGET: Final[dict[str, str]] = {"cost": "cheap", "balanced": "balanced", "quality": "best"}
# The frontier's quality axis: the figure /models and /recommend plot.
FRONTIER_INDEX: Final[str] = "eci"


@dataclass(frozen=True)
class FrontierPoint:
    candidate: Candidate
    # The AA Intelligence Index; every frontier point has one, and only a
    # category specialist (off the frontier) may be unmeasured.
    aa_index: float | None
    # Blended list $/1M, the price /models plots. List price, not what the
    # operator pays: on a subscription every covered model costs them $0, which
    # would collapse the frontier to its top model; list price is what a pick
    # draws from a capped pool, and where the steps in capability are.
    price_usd: float


@dataclass(frozen=True)
class Backup:
    """A rung's cross-maker substitute, read off the frontier of the other
    makers' models (see :func:`ladder`)."""

    point: FrontierPoint
    effort: str
    native: str | None = None

    @property
    def candidate(self) -> Candidate:
        return self.point.candidate

    @property
    def level(self) -> str:
        return self.native or self.effort


@dataclass(frozen=True)
class Rung:
    tier: str
    point: FrontierPoint
    # The scorer's level (EFFORT_LADDER) this rung runs at.
    effort: str
    # The same level as the platform's own dial names it (native_level), or
    # None when the catalog documents no dial for the platform and model.
    native: str | None = None
    # The best cross-maker substitute at no higher list price; None when the
    # pool holds no other maker's model.
    backup: Backup | None = None
    # True for a QUALITY rung held by a category specialist off the frontier.
    specialist: bool = False

    @property
    def candidate(self) -> Candidate:
        return self.point.candidate

    @property
    def level(self) -> str:
        """The level the operator sets: the native word, else the scorer's."""
        return self.native or self.effort


@dataclass
class Ladder:
    task: Task
    # The operator's frontier over their models, as /models draws it: each at
    # its headline AA Index and list price.
    frontier: list[FrontierPoint]
    # Points whose quality in the task's category meets the complexity's
    # requirement, cheapest first, from ``points``; with ``bar_off_frontier``,
    # from the settings that meet it.
    adequate: list[FrontierPoint]
    rungs: dict[str, Rung]
    # Why a rung has no backup: the pool holds no other maker's model.
    backup_warning: str | None = None
    # The frontier the rungs are read from: each model at every effort AA
    # measured it at (:func:`effort_settings`). Equals ``frontier`` when no
    # model carries per-effort figures.
    points: list[FrontierPoint] = field(default_factory=list)
    # Every pool model at every effort it may run (:func:`effort_settings`):
    # the pool a rung's backup is read from.
    settings: list[Candidate] = field(default_factory=list)
    # True when no frontier point meets the task's bar and COST and BALANCED
    # were read off the models that do: neither is then on the frontier.
    bar_off_frontier: bool = False

    def to_dict(self) -> dict[str, Any]:
        def point(p: FrontierPoint) -> dict[str, Any]:
            c = p.candidate
            return {
                "model_id": c.model_id,
                "model_name": c.model_name,
                "platform_id": c.platform_id,
                "platform_name": c.platform_name,
                "index": p.aa_index,
                "aa_index": p.aa_index,
                "price_usd": p.price_usd,
                "list_price_usd": c.blended_price_usd,
                "quality": c.quality,
                "evidence_level": c.evidence_level,
            }

        return {
            "task": asdict(self.task),
            "frontier": [point(p) for p in self.frontier],
            "points": [point(p) for p in self.points],
            "adequate": list(dict.fromkeys(p.candidate.model_id for p in self.adequate)),
            "rungs": {
                t: {
                    **point(r.point),
                    "effort": r.effort,
                    "native_effort": r.native,
                    "specialist": r.specialist,
                    "backup": (
                        {
                            **point(r.backup.point),
                            "effort": r.backup.effort,
                            "native_effort": r.backup.native,
                        }
                        if r.backup is not None
                        else None
                    ),
                }
                for t, r in self.rungs.items()
            },
            "backup_warning": self.backup_warning,
        }


def frontier_price(c: Candidate) -> float:
    """Where ``c`` sits on the frontier's price axis: its price at the effort
    it runs (:func:`effort_price`) when that is a measured effort (a higher
    effort draws more output tokens of the same model, and models differ in
    how many they draw), else its blended list price."""
    if c.evidence_level is None:
        return c.blended_price_usd
    mult = token_multiplier(c.model_id, c.evidence_level)
    return round(effort_price(c.blended_price_usd, c.output_share, mult), 4)


def frontier(candidates: list[Candidate], bench: dict[str, Any]) -> list[FrontierPoint]:
    """The cost/quality frontier over ``candidates``, cheapest first: every
    candidate that scores higher on the AA Intelligence Index than every one
    at its price or less. The rule web/lib/benchmark-grid.ts paretoFrontier
    draws on /models: a tie on price goes to the higher index, a tie on index to
    the cheaper price. Unmeasured models have no place on it.

    A candidate at a measured effort (``evidence_level``) is placed by its
    index at that effort and its :func:`frontier_price`, so one model can
    hold several points, one per effort worth its price."""
    measured = [(c, aa) for c in candidates for aa in [_candidate_aa(c, bench)] if aa is not None]
    measured.sort(key=lambda m: (frontier_price(m[0]), -m[1], m[0].model_id))
    out: list[FrontierPoint] = []
    best = -math.inf
    for c, aa in measured:
        if aa > best:
            out.append(FrontierPoint(c, aa, frontier_price(c)))
            best = aa
    return out


def _strength(p: FrontierPoint) -> tuple[float, float, float]:
    """A point's standing for the task's category: its category quality, then
    the AA Index, then the cheaper price."""
    return (p.candidate.quality, -1.0 if p.aa_index is None else p.aa_index, -p.price_usd)


def _nearest(p: FrontierPoint) -> tuple[float, float, float, float]:
    """With no point meeting the task's bar: the one that falls shortest of
    it (in its category or in general capability), then the strongest."""
    return (-p.candidate.requirement_penalty, *_strength(p))


def _level_with(a: Candidate, b: Candidate, category: str) -> bool:
    """Whether ``a`` stands at least level with ``b`` in the category: its
    evidence no more than the noise band (``TIE_BAND``) below ``b``'s, or,
    where either is unmeasured there, its quality no lower."""
    if a.evidence_points is None or b.evidence_points is None:
        return a.quality >= b.quality
    return a.evidence_points >= b.evidence_points - TIE_BAND.get(category, DEFAULT_TIE_BAND)


def _near_tied(
    a: Candidate,
    a_aa: float | None,
    b: Candidate,
    b_aa: float | None,
    category: str,
    aa_band: float,
) -> bool:
    """Whether the evidence cannot tell ``a`` from ``b``: each level with the
    other in the category (:func:`_level_with`, both ways), and their AA
    Indexes (``a_aa``, ``b_aa``) no more than ``aa_band`` apart where both are
    measured. One-way levelness is not enough: every stronger model is level
    with a weaker one."""
    return (
        _level_with(a, b, category)
        and _level_with(b, a, category)
        and (a_aa is None or b_aa is None or abs(a_aa - b_aa) <= aa_band)
    )


def _aa_band(bench: dict[str, Any], catalog: dict[str, Any]) -> float:
    """The AA Index's noise band in its own points: DEFAULT_TIE_BAND on the
    0–100 scale it is read on, mapped back onto the index's measured range."""
    gscale = _evidence_scale(catalog, bench, FRONTIER_INDEX)
    return 0.0 if gscale is None else DEFAULT_TIE_BAND * (gscale.hi - gscale.lo) / 100.0


def _tie_break(p: FrontierPoint, category: str) -> tuple[float, float]:
    """Between points level in the category: the higher AA Index, then the
    cheaper. Speed work too: QUALITY is the ladder's top, and COST and
    BALANCED already take the lower efforts on price."""
    return (-1.0 if p.aa_index is None else p.aa_index, -p.price_usd)


def _top(points: list[FrontierPoint], category: str) -> FrontierPoint:
    """The strongest point for the category: of those level with its leader
    there (:func:`_level_with`), the one ahead on :func:`_tie_break`. A
    difference within run-to-run noise does not decide it."""
    leader = max(points, key=_strength)
    level = [p for p in points if _level_with(p.candidate, leader.candidate, category)]
    return max(level, key=lambda p: _tie_break(p, category))


# Letters from weakest to strongest.
LETTER_ORDER: Final[str] = "DCBAS"
# Categories whose evidence is something other than the AA Intelligence Index,
# the frontier's own axis: there a model off the frontier can be clearly
# stronger for the category (every category but planning).
SPECIALIST_CATEGORIES: Final[frozenset[str]] = frozenset(
    cat for cat, key in CATEGORY_EVIDENCE.items() if key != FRONTIER_INDEX
)


def _specialist(
    task: Task,
    pool: list[Candidate],
    front: list[FrontierPoint],
    top: FrontierPoint,
    bench: dict[str, Any],
) -> FrontierPoint | None:
    """A category specialist for QUALITY: the pool model off the frontier
    whose letter in the task's category is strictly above that of ``top``
    (the strongest adequate frontier point) and whose category quality is
    strictly above it too, and that meets the task's bar itself; the
    strongest such model, else None. Only for SPECIALIST_CATEGORIES."""
    if task.category not in SPECIALIST_CATEGORIES:
        return None
    on_front = {p.candidate.model_id for p in front}
    rank = LETTER_ORDER.find
    t = top.candidate
    stronger = [
        c
        for c in pool
        if c.model_id not in on_front
        and c.requirement_penalty == 0
        and rank(c.letter) > rank(t.letter)
        and c.quality > t.quality
        and not _level_with(t, c, task.category)
    ]
    if not stronger:
        return None

    def aa(c: Candidate) -> float:
        v = _candidate_aa(c, bench)
        return -1.0 if v is None else v

    # A category with no AA evidence (multimodal) rates a model's every effort
    # alike there; the stronger effort overall then takes QUALITY.
    best = max(
        stronger, key=lambda c: (c.quality, rank(c.letter), aa(c), -frontier_price(c), c.model_id)
    )
    return FrontierPoint(best, aa(best) if aa(best) >= 0 else None, frontier_price(best))


def _allowed_levels(c: Candidate, task: Task, headroom: str, catalog: dict[str, Any]) -> list[str]:
    """The scorer levels a pick on ``c``'s path may run at, lowest first: its
    platform's dial (every scorer level where the catalog documents none), up
    to the effort the best posture would run (:func:`effort_for`), which keeps
    a capped pool below max. A free path runs at the top only. A plan that
    fixes the dial runs at its level whatever the posture."""
    if c.fixed_effort is not None:
        return [_scorer_level(c.fixed_effort)]
    ceiling = EFFORT_LADDER.index(effort_for(replace(task, budget="best"), headroom, c.scarcity))
    dial = native_levels(c.platform_id, c.model_id, catalog=catalog)
    levels = dict.fromkeys(_scorer_level(n) for n in dial) if dial else dict.fromkeys(EFFORT_LADDER)
    return [lv for lv in levels if EFFORT_LADDER.index(lv) <= ceiling]


def _single_effort_frontier(bench: dict[str, Any]) -> bool:
    """True when no measured model in ``bench`` carries multiple effort rows
    for ``FRONTIER_INDEX`` (the Epoch AI ECI layout: one headline ECI row per
    model). False in multi-effort benchmark suites and synthetic fixtures."""
    return not any(
        len(_aa_by_level(bench, m)) > 1
        for m, r in bench.items()
        if isinstance(r, dict) and not _unmeasured(r)
    )


def _at_level(
    c: Candidate,
    level: str | None,
    model: dict[str, Any],
    task: Task,
    bench: dict[str, Any],
    scales: tuple[EvidenceScale | None, EvidenceScale | None],
    lam: float,
    k: float,
) -> Candidate:
    """``c`` run at ``level`` (None: its headline row, at the posture's
    effort): quality from the benchmark row at that effort (or scaled from the
    headline row via ``EFFORT_STEP_INDEX`` when the layer carries one headline
    index row per model), and the requirement penalty, effective cost and
    score that follow from it."""
    single_effort = level is not None and _single_effort_frontier(bench)
    est_eci = estimated_aa_index(bench, c.model_id, level) if single_effort and level else None
    head_eci = _evidence(bench, c.model_id, FRONTIER_INDEX) if single_effort else None
    delta_eci = (est_eci - head_eci) if (est_eci is not None and head_eci is not None) else 0.0
    eci_span = (
        max(scales[1].hi - scales[1].lo, 20.0)
        if scales[1] is not None and scales[1].hi > scales[1].lo
        else 40.0
    )

    quality, source, letter = _quality(model, task, bench, scales[0], level)
    points = _evidence_points(c.model_id, task, bench, scales[0], level)
    if single_effort and points is None and task.category != "speed":
        if task.category == "planning" and est_eci is not None and scales[1] is not None:
            points = scales[1].points(est_eci)
            quality = points
            source = f"bench:{FRONTIER_INDEX}"
        else:
            hq, hsrc, _ = _quality(model, task, bench, scales[0], None)
            hpts = _evidence_points(c.model_id, task, bench, scales[0], None)
            if hpts is not None:
                shift = delta_eci * (100.0 / eci_span)
                points = max(0.0, min(100.0, hpts + shift))
                quality = max(0.0, min(100.0, hq + shift))
                source = hsrc

    general, _, _ = _quality(model, replace(task, category="planning"), bench, scales[1], level)
    if (
        single_effort
        and est_eci is not None
        and scales[1] is not None
        and _evidence(bench, c.model_id, FRONTIER_INDEX, level) is None
    ):
        general = scales[1].points(est_eci)
    penalty = SHORTFALL_SLOPE * max(0.0, c.requirement - min(quality, general))
    if level is None:
        # The headline row: only the general bar can change the candidate.
        if round(penalty, 2) == c.requirement_penalty:
            return c
        return replace(
            c,
            requirement_penalty=round(penalty, 2),
            score=round(c.score + c.requirement_penalty - penalty, 2),
        )
    mult = token_multiplier(c.model_id, level)
    eff_cost = effort_price(c.blended_price_usd, c.output_share, mult) * c.scarcity
    decades = math.log10(max(eff_cost, COST_FLOOR_USD) / COST_FLOOR_USD)
    cost_pen = lam * k * decades
    nudge = 0.5 if task.category in AGENT_CATEGORIES and c.platform_id in AGENT_SURFACES else 0.0
    return replace(
        c,
        quality=round(quality, 2),
        quality_source=f"{source}@{level}",
        letter=letter,
        requirement_penalty=round(penalty, 2),
        effort=level,
        effort_multiplier=mult,
        effective_cost_usd=round(eff_cost, 4),
        cost_decades=round(decades, 3),
        cost_penalty=round(cost_pen, 2),
        score=round(quality - penalty - cost_pen + nudge, 2),
        evidence_level=level,
        evidence_points=None if points is None else round(points, 2),
    )


def effort_settings(
    pool: list[Candidate],
    task: Task,
    headroom: str,
    *,
    lam: float,
    k: float,
    catalog: dict[str, Any],
    benchmarks: dict[str, Any],
) -> list[Candidate]:
    """Every pool model at each effort it may run at (:func:`_allowed_levels`)
    that AA has measured it at, its quality and score read at that effort
    (:func:`_at_level`). A model's benchmark figures move with its effort
    (GPT-6 Luna reads 21.5 on the AA Index at low and 38.1 at max), so a pick
    is credited with what it scores at the effort it runs. A model AA names
    no effort for keeps its headline row and the posture's effort; one AA
    measured only at other efforts is left out."""
    models = {str(m.get("id", "")): m for m in catalog.get("models", []) if isinstance(m, dict)}
    bench = with_composites(benchmarks)
    scales = (
        _evidence_scale(catalog, bench, CATEGORY_EVIDENCE[task.category]),
        _evidence_scale(catalog, bench, CATEGORY_EVIDENCE["planning"]),
    )
    out: list[Candidate] = []
    for c in pool:
        model = models.get(c.model_id)
        if model is None:
            out.append(c)
            continue
        measured = measured_levels(benchmarks, c.model_id)
        allowed = _allowed_levels(c, task, headroom, catalog)
        levels: list[str | None] = [lv for lv in allowed if lv in measured]
        if measured and _single_effort_frontier(benchmarks):
            head_lv = (benchmarks.get(c.model_id) or {}).get("effort") or (
                benchmarks.get(c.model_id) or {}
            ).get("aa_effort")
            if (
                isinstance(head_lv, str)
                and head_lv in EFFORT_LADDER
                and _evidence(benchmarks, c.model_id, FRONTIER_INDEX) is not None
            ):
                head_i = EFFORT_LADDER.index(head_lv)
                levels = [lv for lv in allowed if EFFORT_LADDER.index(lv) <= head_i]
        if measured and not levels and c.fixed_effort is None:
            # Measured only at efforts this task does not run (Muse Spark 1.3
            # at xhigh and max, on a row capped at medium): nothing says how it
            # does at the ones it would. A plan that fixes the dial at a level
            # not measured (Grok 4.7 at medium on Plus) runs there anyway: its
            # headline row stands for it.
            continue
        if headroom == "uncapped" and c.scarcity == 0:
            levels = levels[-1:]  # a free path runs at its top effort
        out.extend(
            _at_level(c, lv, model, task, bench, scales, lam, k) for lv in (levels or [None])
        )
    return out


def ladder(
    task: Task,
    user_context_text: str,
    *,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
    neutral_pools: bool = False,
    allowed_platforms: set[str] | frozenset[str] | None = None,
) -> Ladder | None:
    """The Cost / Balanced / Quality picks for ``task``, read off the
    operator's own cost/quality frontier. ``neutral_pools`` reads every usage
    pool as `headroom` (:func:`rank`): the ladder a roadmap's Settings carry,
    which no pool's state steers.

    - Pool: :func:`rank`'s candidates, every hard filter applied, one per model
      on its best platform; the funded ones, or all of them when the
      user-context funds nothing (an anonymous caller sees the whole catalog).
    - Frontier: :func:`frontier` over the pool, at list price (``frontier``,
      as /models draws it), and over each pool model at every effort it may
      run that AA measured (:func:`effort_settings`, ``points``): the picks
      are read off the latter.
    - Adequate: points that meet the complexity's requirement in the task's
      category and in general capability (:func:`_at_level`); when none does,
      the one that falls shortest of it stands alone.
    - QUALITY is the adequate point that scores highest in the category (then
      the higher AA Index, then the cheaper), giving way to a cheaper model
      the evidence cannot tell from it, whoever makes it (:func:`_near_tied`);
      never a prepaid point to a per-token one. COST is the cheapest adequate
      point the operator has already paid for (a subscription with headroom,
      or local weights); a per-token point takes COST only when no prepaid
      point is adequate. BALANCED is the point strictly between them, stronger
      than COST in the task's category, with the best score at the balanced
      posture, a prepaid point ahead of any per-token one; with none, the COST
      or QUALITY model at the balanced posture's effort, whichever differs
      from both other rungs.
    - Each rung runs at its point's measured effort, else at
      :func:`effort_for` its posture (cheap / balanced / best), set on its
      platform's own dial (:func:`native_level`) where the catalog documents
      one. A lower rung on the same model and platform as
      the rung above runs at least one effort level below it
      (:func:`_below`), so the three picks stay distinct; at the dial's lowest
      level they may converge. On an `uncapped` pool every free rung runs at
      the top effort and two rungs on one model converge: a lower effort saves
      that operator nothing.
    - A category specialist (:func:`_specialist`) may take QUALITY in a
      category whose evidence is not the AA Index: a pool model off the
      frontier whose letter and category quality are both strictly above
      the strongest adequate frontier point's and that meets the bar itself.
      COST and BALANCED stay on the frontier, BALANCED then spanning every
      adequate point above COST, unless no frontier point meets the bar: the
      two are then read off the frontier of the settings that meet it
      (``bar_off_frontier``).
    - Each rung carries a BACKUP from another maker (:func:`_backup_for`):
      the cheapest point on the other makers' frontier that does the job as
      well as the rung, else the strongest substitute, giving way to a
      cheaper one the evidence cannot tell from it. ``backup_warning`` says
      why a rung has none.

    None when no pool model carries an AA Index (no frontier to read)."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    base = Task(task.category, task.complexity, task.novel, "balanced")
    ranking = rank(
        base,
        user_context_text,
        unavailable_models=unavailable_models,
        catalog=cat,
        benchmarks=bench,
        effort_aware=False,
        neutral_pools=neutral_pools,
        allowed_platforms=allowed_platforms,
    )
    funded = [c for c in ranking.candidates if c.funding != "unfunded"]
    pool = funded or ranking.candidates
    front = frontier(pool, bench)
    if not front:
        return None
    headroom = consumption_headroom(user_context_text or "")
    # The picks are read off the same frontier drawn over each model at every
    # effort AA measured it at, so an effort is part of the pick it prices.
    settings = effort_settings(
        pool,
        base,
        headroom,
        lam=ranking.lam,
        k=ranking.k_points_per_decade,
        catalog=cat,
        benchmarks=bench,
    )
    # Every model AA measured only at efforts this task does not run leaves
    # none: the picks then fall back to the models' frontier.
    points = frontier(settings, bench) or front

    aa_band = _aa_band(bench, cat)
    adequate = [p for p in points if p.candidate.requirement_penalty == 0]
    if not adequate:
        adequate = [max(points, key=_nearest)]
    raw_top = _top(adequate, task.category)
    # A model the evidence cannot tell from the strongest (within the category
    # and AA noise bands both ways, as in _backup_for) wins when it is cheaper,
    # whoever makes it: GPT-6.1 Sol at $4.00/1M is not passed over for GPT-6
    # Astra at $16.36/1M over 1.4 AA points, nor Opus 5.5, which AA measured,
    # for a dearer GPT-6.3 Astra whose estimate leads by 0.2 (#1795). Each
    # model is read at its own strongest effort in the band so a model's lower
    # effort does not displace its higher one on QUALITY.
    prepaid = raw_top.candidate.scarcity < 1.0
    peers = [
        p
        for p in points
        if (p.candidate.scarcity < 1.0 or not prepaid)
        and _near_tied(
            p.candidate, p.aa_index, raw_top.candidate, raw_top.aa_index, task.category, aa_band
        )
    ]
    by_model: dict[str, list[FrontierPoint]] = {}
    for p in peers:
        by_model.setdefault(p.candidate.model_id, []).append(p)
    top = min(
        (_top(ps, task.category) for ps in by_model.values()),
        key=lambda p: (p.price_usd, -p.candidate.score),
    )
    if top not in adequate:
        adequate = [p for p in points if p.candidate.requirement_penalty == 0 or p is top]
    span = adequate[: adequate.index(top) + 1]
    specialist = _specialist(task, settings, points, top, bench)
    # Nothing on the frontier meets the bar while the specialist, off it, does:
    # COST and BALANCED are then read off the frontier of the settings that
    # meet it, up to the specialist's price, instead of naming a model too weak
    # for the task (GPT-6.2 Sol, 62 on high-complexity knowledge work that asks
    # for 70, #1891). QUALITY is the specialist either way.
    cleared: list[FrontierPoint] = []
    if specialist is not None and top.candidate.requirement_penalty > 0:
        meets = frontier([c for c in settings if c.requirement_penalty == 0], bench)
        cleared = [p for p in meets if p.price_usd <= specialist.price_usd]
    if cleared:
        adequate = span = cleared
    by_level = {(c.model_id, c.evidence_level): c for c in settings if c.evidence_level}
    peak = (
        top
        if task.category == "speed"
        else _top([top, *_higher_efforts(top, settings, bench)], task.category)
    )

    def rung(tier: str, p: FrontierPoint) -> Rung:
        c = p.candidate
        effort = _run_level(
            c, Task(task.category, task.complexity, task.novel, TIER_BUDGET[tier]), headroom
        )
        return Rung(tier, p, effort, candidate_level(c, effort, cat))

    def same(a: Rung, b: Rung) -> bool:
        return a.candidate.model_id == b.candidate.model_id and a.level == b.level

    def step(p: FrontierPoint, by: int) -> FrontierPoint | None:
        """``p``'s model on its platform at its next measured effort up
        (``by`` 1) or down (-1) that meets the task's bar, else None."""
        c = p.candidate
        if c.evidence_level is None:
            return None
        here = EFFORT_LADDER.index(c.evidence_level)
        near = [
            s
            for s in settings
            if s.model_id == c.model_id
            and s.platform_id == c.platform_id
            and s.evidence_level is not None
            and s.requirement_penalty == 0
            and (EFFORT_LADDER.index(s.evidence_level) - here) * by > 0
        ]
        if not near:
            return None
        s = min(near, key=lambda s: abs(EFFORT_LADDER.index(s.evidence_level or "low") - here))
        return FrontierPoint(
            s, _evidence(bench, s.model_id, FRONTIER_INDEX, s.evidence_level), frontier_price(s)
        )

    def settle(r: Rung) -> Rung:
        """A rung :func:`_below` moved to another effort reads AA's row at that
        effort, where AA measured one."""
        c = r.candidate
        moved = by_level.get((c.model_id, r.effort))
        if c.evidence_level is None or r.effort == c.evidence_level or moved is None:
            return r
        aa = _evidence(bench, moved.model_id, FRONTIER_INDEX, moved.evidence_level)
        return replace(r, point=FrontierPoint(moved, aa, frontier_price(moved)))

    # COST is the cheapest adequate point already paid for: a subscription pool
    # with headroom or local weights (scarcity below list price) costs the
    # operator nothing new, while a per-token call is fresh spend.
    cost_point = next((p for p in span if p.candidate.scarcity < 1.0), span[0])
    lo = span.index(cost_point)
    cost_rung = rung("cost", cost_point)
    quality_rung = (
        replace(rung("quality", specialist), specialist=True)
        if specialist is not None
        else rung("quality", peak)
    )
    # With a specialist on QUALITY, BALANCED spans every adequate frontier point
    # above COST, the frontier's strongest included. A BALANCED point earns its
    # higher price only by standing at least level with COST in the task's own
    # category: the frontier is drawn on the AA Index, and a point above COST
    # on that axis can still trail it in the category the task needs. A gap
    # within run-to-run noise is level, and the AA Index then decides.
    # QUALITY off the frontier (a specialist, or the top's model at a higher
    # effort) leaves the frontier's strongest point to BALANCED too.
    off_front = specialist is not None or peak is not top
    between = span[lo + 1 :] if off_front else span[lo + 1 : -1]
    if cleared and specialist is not None:
        between = [p for p in between if p.candidate != specialist.candidate]
    between = [p for p in between if _level_with(p.candidate, cost_point.candidate, task.category)]
    # Like COST, BALANCED draws on what is already paid for first: a per-token
    # point stands between only when no prepaid one out-scores COST there.
    between = [p for p in between if p.candidate.scarcity < 1.0] or between
    if between:
        balanced_rung = rung(
            "balanced", max(between, key=lambda p: (p.candidate.score, -p.price_usd))
        )
    else:
        # No point between COST and QUALITY beats COST in the category:
        # BALANCED runs one of those two at the balanced posture, whichever
        # differs from both other rungs; it converges only when neither does.
        # A model run at its measured efforts moves to its next one that
        # still meets the bar instead (COST's up, QUALITY's down), so COST is
        # never pushed below the bar to stay distinct. Beside a specialist it
        # stays on the frontier.
        options = [rung("balanced", cost_point)]
        if (up := step(cost_point, 1)) is not None:
            options.append(rung("balanced", up))
        if specialist is None:
            options.append(rung("balanced", top))
            if (down := step(top, -1)) is not None:
                options.append(rung("balanced", down))
        balanced_rung = next(
            (r for r in options if not same(r, cost_rung) and not same(r, quality_rung)),
            options[0],
        )
    balanced_rung = settle(_below(balanced_rung, quality_rung, cat))
    cost_rung = settle(_below(cost_rung, balanced_rung, cat))
    rungs = {
        r.tier: replace(r, backup=_backup_for(r, settings, task, headroom, bench, cat, aa_band))
        for r in (cost_rung, balanced_rung, quality_rung)
    }
    warning: str | None = None
    if any(r.backup is None for r in rungs.values()):
        makers = sorted({c.provider for c in pool})
        warning = (
            f"No cross-provider backup: the models this user can run come from "
            f"{', '.join(makers) or 'no maker'} only. Add a second maker's subscription or "
            "API key so an outage or an exhausted pool has somewhere to go."
        )
    return Ladder(
        task=base,
        frontier=front,
        adequate=adequate,
        rungs=rungs,
        backup_warning=warning,
        points=points,
        settings=settings,
        bar_off_frontier=bool(cleared),
    )


def _higher_efforts(
    top: FrontierPoint, settings: list[Candidate], bench: dict[str, Any]
) -> list[FrontierPoint]:
    """``top``'s model on its platform at each higher effort it may run that
    meets the task's bar, as points. QUALITY is the strongest point for the
    category, and the frontier, drawn on the AA Index, can drop the top's own
    higher efforts: where the category rates a model's efforts alike
    (multimodal), a higher effort is only dearer, and another model's cheaper
    point out-scores it on the AA Index. QUALITY then reads these too
    (:func:`_top`). Speed work does not: there the lower effort is faster."""
    c = top.candidate
    if c.evidence_level is None:
        return []
    here = EFFORT_LADDER.index(c.evidence_level)
    return [
        FrontierPoint(
            s, _evidence(bench, s.model_id, FRONTIER_INDEX, s.evidence_level), frontier_price(s)
        )
        for s in settings
        if s.model_id == c.model_id
        and s.platform_id == c.platform_id
        and s.evidence_level is not None
        and s.requirement_penalty == 0
        and EFFORT_LADDER.index(s.evidence_level) > here
    ]


def _backup_for(
    rung: Rung,
    pool: list[Candidate],
    task: Task,
    headroom: str,
    bench: dict[str, Any],
    catalog: dict[str, Any],
    aa_band: float = 0.0,
    avoid: Callable[[Candidate], bool] | None = None,
) -> Backup | None:
    """The rung's backup: the substitute from another maker that does the job
    as well as the rung, for the least. ``avoid`` leaves out further
    candidates.

    Over the pool's models from a maker other than the rung model's, each at
    its measured efforts, draw the frontier and keep its adequate points,
    those already paid for ahead of per-token ones. A point matches the rung
    when it stands level with it in the task's category
    (:func:`_level_with`) and in general capability (an AA Index no more than
    ``aa_band`` below). The reference is the cheapest match; with none, the
    substitute the QUALITY rule would pick (:func:`_top`: strongest in the
    category, a near tie going to the higher AA Index); with no adequate
    point, the one that falls shortest of the bar. The backup is the cheapest
    of the points within the noise bands of the reference both ways
    (:func:`_near_tied`): the evidence cannot tell them apart, so paying more
    buys nothing it can show. It runs at its
    point's measured effort, else at the rung's posture's effort, on its own
    platform. None when the pool holds no other
    maker's model."""
    front = frontier(
        [
            c
            for c in pool
            if c.provider != rung.candidate.provider and (avoid is None or not avoid(c))
        ],
        bench,
    )
    if not front:
        return None
    adequate = [p for p in front if p.candidate.requirement_penalty == 0]
    r = rung.point

    def paid_first(points: list[FrontierPoint]) -> list[FrontierPoint]:
        return [p for p in points if p.candidate.scarcity < 1.0] or points

    def aa(p: FrontierPoint) -> float:
        return -1.0 if p.aa_index is None else p.aa_index

    if adequate:
        # The cheapest substitute level with the rung in the category and in
        # general capability; with none, the one the QUALITY rule would pick
        # among the substitutes (:func:`_top`).
        near = paid_first(adequate)
        matches = [
            p
            for p in near
            if _level_with(p.candidate, r.candidate, task.category)
            and (r.aa_index is None or aa(p) >= r.aa_index - aa_band)
        ]
        ref = (
            min(matches, key=lambda p: (p.price_usd, -aa(p)))
            if matches
            else _top(near, task.category)
        )
    else:
        ref = max(front, key=_nearest)
    # Of the points the evidence cannot tell from the reference, the cheapest:
    # a near-identical model at a quarter of the price is not passed over for
    # a fraction of an AA point. A peer may fall short of the bar where the
    # reference clears it, by less than the noise: a shortfall the evidence
    # cannot show. A prepaid reference keeps a prepaid backup.
    prepaid = ref.candidate.scarcity < 1.0
    peers = [
        p
        for p in front
        if (p.candidate.scarcity < 1.0 or not prepaid)
        and _near_tied(p.candidate, p.aa_index, ref.candidate, ref.aa_index, task.category, aa_band)
    ]
    chosen = min(peers, key=lambda p: (p.price_usd, -p.candidate.score))
    c = chosen.candidate
    t = Task(task.category, task.complexity, task.novel, TIER_BUDGET[rung.tier])
    effort = _run_level(c, t, headroom)
    return Backup(chosen, effort, candidate_level(c, effort, catalog))


def _model_ref_id(ref: str, catalog: dict[str, Any]) -> str:
    """The catalog id ``ref`` names, matched spelling-free as
    recommend._model_key does ("Claude Opus 5.5", "Opus 5.5" and
    "claude-opus-5-5" are one model); ``ref`` itself on a miss."""

    def key(text: str) -> str:
        words = re.split(r"[\s_.-]+", text.lower())
        return " ".join(sorted(w for w in words if w and w != "claude"))

    want = key(ref)
    for m in catalog.get("models", []):
        if isinstance(m, dict) and want in {key(str(m.get("id", ""))), key(str(m.get("name", "")))}:
            return str(m.get("id", ""))
    return ref


@dataclass(frozen=True)
class _Pick:
    """A pick made outside the ladder (a roadmap step's Settings), with the
    pool and scales it is read against (:func:`_pick`)."""

    candidate: Candidate  # the model, on the platform the pool reaches it best
    level: str  # the scorer's level it runs at
    ranking: Ranking
    base: Task
    models: dict[str, dict[str, Any]]
    bench: dict[str, Any]
    composite: dict[str, Any]
    scales: tuple[EvidenceScale | None, EvidenceScale | None]
    catalog: dict[str, Any]

    def at(self, c: Candidate, level: str | None) -> Candidate:
        """``c`` read at ``level`` (None: its headline row; see :func:`_at_level`)."""
        return _at_level(
            c,
            level,
            self.models[c.model_id],
            self.base,
            self.composite,
            self.scales,
            self.ranking.lam,
            self.ranking.k_points_per_decade,
        )

    def measured(self, model_id: str) -> bool:
        return self.level in measured_levels(self.bench, model_id)


def _pick(
    task: Task,
    user_context_text: str,
    model: str,
    effort: str,
    unavailable_models: list[str] | None,
    catalog: dict[str, Any] | None,
    benchmarks: dict[str, Any] | None,
) -> _Pick:
    """``model`` (catalog id or name) run at ``effort`` (a scorer or native
    level) for ``task``, over the pool /recommend ranks, which holds only the
    latest version of each series. An older version (a roadmap written
    before its successor shipped) is still found, on the platform it would
    run on, so it can be backed up and replaced. ValueError when the model
    is not one this user-context can reach."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    model_id = _model_ref_id(model, cat)
    base = Task(task.category, task.complexity, task.novel, "balanced")

    def ranked(latest_only: bool) -> Ranking:
        return rank(
            base,
            user_context_text,
            unavailable_models=unavailable_models,
            catalog=cat,
            benchmarks=bench,
            effort_aware=False,
            latest_only=latest_only,
        )

    ranking = ranked(True)
    picked = next((c for c in ranking.candidates if c.model_id == model_id), None)
    if picked is None:
        picked = next((c for c in ranked(False).candidates if c.model_id == model_id), None)
    models = {str(m.get("id", "")): m for m in cat.get("models", []) if isinstance(m, dict)}
    if picked is None or model_id not in models:
        raise ValueError(f"{model!r} is not a model this user-context can reach")
    composite = with_composites(bench)
    scales = (
        _evidence_scale(cat, composite, CATEGORY_EVIDENCE[base.category]),
        _evidence_scale(cat, composite, CATEGORY_EVIDENCE["planning"]),
    )
    return _Pick(
        picked, _scorer_level(effort), ranking, base, models, bench, composite, scales, cat
    )


def backup_for_pick(
    task: Task,
    user_context_text: str,
    model: str,
    effort: str,
    *,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> Backup | None:
    """The backup for a pick made outside the ladder (a roadmap step's
    Settings): ``model`` (catalog id or name) run at ``effort`` (a scorer or
    native level), backed up by the rule a /recommend rung follows
    (:func:`_backup_for`), over the same pool, so the two never disagree.
    ``task.budget`` sets the posture an unmeasured backup's effort follows.
    None when the pool holds no other maker's model. ValueError when the
    model is not one this user-context can reach."""
    p = _pick(task, user_context_text, model, effort, unavailable_models, catalog, benchmarks)
    funded = [c for c in p.ranking.candidates if c.funding != "unfunded"]
    pool = funded or p.ranking.candidates
    headroom = consumption_headroom(user_context_text or "")
    settings = effort_settings(
        pool,
        p.base,
        headroom,
        lam=p.ranking.lam,
        k=p.ranking.k_points_per_decade,
        catalog=p.catalog,
        benchmarks=p.bench,
    )
    model_id = p.candidate.model_id
    at = p.at(p.candidate, p.level if p.measured(model_id) else None)
    point = FrontierPoint(at, _candidate_aa(at, p.bench), frontier_price(at))
    tier = next(t for t, b in TIER_BUDGET.items() if b == task.budget)
    return _backup_for(
        Rung(tier, point, p.level),
        settings,
        task,
        headroom,
        p.bench,
        p.catalog,
        _aa_band(p.bench, p.catalog),
    )


@dataclass(frozen=True)
class Successor:
    """A newer version of a pick's model that runs in its place
    (:func:`successor_for_pick`)."""

    candidate: Candidate  # the newer model, read at the pick's effort
    effort: str  # the scorer's level
    native: str | None
    replaces: str  # the pick's model name

    @property
    def level(self) -> str:
        return self.native or self.effort


def successor_for_pick(
    task: Task,
    user_context_text: str,
    model: str,
    effort: str,
    *,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> Successor | None:
    """The latest version of ``model``'s series (:mod:`roadmodel.series`) that
    the pick's platform offers, when that is newer than ``model``: GPT-6.1 Sol
    for a pick of GPT-6 Sol on Codex, Opus 5.5 for Opus 5 on Claude Code. It
    runs at the pick's effort, on its own dial. None when ``model`` is the
    latest there. ValueError when ``model`` is not one this user-context can
    reach.

    The operator's rule, not a benchmark judgment: a recommendation names the
    latest version of a series, so a roadmap written before a release (or by
    the selector's letters, read at each model's top effort) never keeps an
    older one."""
    p = _pick(task, user_context_text, model, effort, unavailable_models, catalog, benchmarks)
    old = p.candidate
    unavailable = {m.strip() for m in (unavailable_models or [])}
    method = next(
        (
            m
            for m in p.catalog.get("access_methods", [])
            if isinstance(m, dict) and str(m.get("id", "")) == old.platform_id
        ),
        {},
    )
    supports = method.get("supports_models") or method.get("supports-models") or []
    newer = sorted(
        (
            m
            for m in supports
            if m in p.models and m not in unavailable and _series.is_newer(old.model_id, m)
        ),
        key=_series.version,
        reverse=True,
    )
    for model_id in newer:
        c = next((c for c in p.ranking.candidates if c.model_id == model_id), None)
        if c is None:
            continue
        now = p.at(c, p.level if p.measured(model_id) else None)
        native = candidate_level(c, p.level, p.catalog)
        return Successor(now, p.level, native, old.model_name)
    return None


# A platform's effort dial as a Settings table names it (docs/settings-display.md):
# Intelligence on OpenAI's reasoning surfaces, Effort elsewhere.
_DIAL_NAMES: Final[dict[str, str | None]] = {
    "codex-cli": "Intelligence",
    "codex-api": "Intelligence",
    "openai-api": "Intelligence",
}
# Surfaces whose dial exists only for the models their docs give one: Cursor
# (Grok Build) lists effort levels on a model's own page, and a model whose
# page lists none (Composer 2.5) has no level to set there.
_DOCUMENTED_DIAL_ONLY: Final[frozenset[str]] = frozenset({"cursor"})
# Surfaces with an effort dial but no Thinking toggle beside it.
_NO_THINKING_TOGGLE: Final[frozenset[str]] = frozenset({"cursor"})


def _dial_name(platform_id: str, native: str | None) -> str | None:
    """The Settings name of the dial a pick is set on (``Effort``,
    ``Intelligence``), or None where its surface has no level to set for
    the model: Cursor, for a model its docs give no dial (``native`` None)."""
    if platform_id in _DOCUMENTED_DIAL_ONLY and native is None:
        return None
    return _DIAL_NAMES.get(platform_id, "Effort")


_LEVEL_WORDS: Final[dict[str, str]] = {
    "minimal": "Minimal",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "XHigh",
    "max": "Max",
    "ultra": "Ultra",
}


def backup_cell(backup: Backup | Successor) -> str:
    """``backup`` as a roadmap Settings table's Backup cell:
    ``GPT-6.1 Sol — Codex · Intelligence XHigh``. A :class:`Successor` reads
    the same way, as the model the step runs."""
    c = backup.candidate
    dial = _dial_name(c.platform_id, backup.native)
    level = _LEVEL_WORDS.get(normalize_level(backup.level), backup.level)
    head = f"{c.model_name} — {c.platform_name}"
    return head if dial is None else f"{head} · {dial} {level}"


# Dial levels a roadmap never pins: Codex's `ultra` and Claude Code's
# Ultracode add parallel agents one planning document does not need.
_NEVER_PINNED: Final[frozenset[str]] = frozenset({"ultra", "ultracode"})


def _effort_cell(c: Candidate, level: str, catalog: dict[str, Any]) -> str:
    """The Effort row's cell for a ladder column: the platform's own dial and
    level (``Intelligence Medium``, ``Effort High``), or ``—`` where the
    surface has no level to set for the model (Cursor, for Composer 2.5)."""
    dial = _dial_name(c.platform_id, candidate_level(c, level, catalog))
    if dial is None:
        return "—"
    return f"{dial} {_LEVEL_WORDS.get(normalize_level(level), level)}"


def _thinking_cell(c: Candidate, catalog: dict[str, Any]) -> str:
    """On where the surface has a Thinking toggle for the model, ``—`` where
    it has none: Codex and the OpenAI API carry reasoning in Intelligence,
    Cursor sets effort alone, and a model that always thinks (the catalog's
    ``always_thinks``) has no toggle
    on any surface — Claude Code shows no Thinking switch for it."""
    if c.platform_id in _DIAL_NAMES or c.platform_id in _NO_THINKING_TOGGLE:
        return "—"
    model: dict[str, Any] = next(
        (m for m in catalog.get("models", []) if m.get("id") == c.model_id), {}
    )
    return "—" if model.get("always_thinks") else "On"


def _aa_by_level(bench: dict[str, Any], model_id: str) -> dict[str, float]:
    """The AA Intelligence Index AA measured ``model_id`` at, by effort."""
    out = {}
    for lv in measured_levels(bench, model_id):
        v = _evidence(bench, model_id, FRONTIER_INDEX, lv)
        if v is not None:
            out[lv] = v
    return out


def estimated_aa_index(bench: dict[str, Any], model_id: str, level: str) -> float | None:
    """The AA Intelligence Index ``model_id`` would read at ``level``, an
    effort AA has not measured it at, from the efforts it has: between two
    measured efforts, read between them; above or below them all, the nearest
    measured effort moved by the median shift between those two efforts
    across every model AA measured at both. Backtested against AA's own rows
    (2026-10-30, 21 models): about 0.8 points off between two efforts, 1.4 a
    level away, 2.5 further; adjacent efforts of one model sit about 3 apart.
    None when AA measured the model at no effort, or no other model measured
    at both efforts says how they differ."""
    have = _aa_by_level(bench, model_id)
    want = normalize_level(level)
    if not have or want not in EFFORT_LADDER:
        return None
    if want in have:
        return have[want]
    i = EFFORT_LADDER.index(want)
    lo = [lv for lv in have if lv in EFFORT_LADDER and EFFORT_LADDER.index(lv) < i]
    hi = [lv for lv in have if lv in EFFORT_LADDER and EFFORT_LADDER.index(lv) > i]
    if lo and hi:
        a, b = max(lo, key=EFFORT_LADDER.index), min(hi, key=EFFORT_LADDER.index)
        t = (i - EFFORT_LADDER.index(a)) / (EFFORT_LADDER.index(b) - EFFORT_LADDER.index(a))
        return round(have[a] + t * (have[b] - have[a]), 1)
    anchors = lo or hi
    if not anchors:
        return None  # measured only at levels off the ladder (Gemini's minimal)
    a = max(anchors, key=EFFORT_LADDER.index) if lo else min(anchors, key=EFFORT_LADDER.index)
    shifts = []
    any_multi = False
    for other in bench:
        if other == model_id or _unmeasured(bench[other]):
            continue
        row = _aa_by_level(bench, other)
        if len(row) > 1:
            any_multi = True
        if want in row and a in row:
            shifts.append(row[want] - row[a])
    if shifts:
        return round(have[a] + statistics.median(shifts), 1)
    if not any_multi:
        return round(have[a] + EFFORT_STEP_INDEX * (i - EFFORT_LADDER.index(a)), 1)
    return None


estimated_index = estimated_aa_index


def ladder_aa(
    bench: dict[str, Any], model_id: str, level: str, *, dial: bool = False
) -> tuple[float | None, bool]:
    """The AA Intelligence Index of ``model_id`` run at ``level``, and whether
    it is estimated: AA's row at that effort, else :func:`estimated_aa_index`.
    When AA names no level for the model, its one row stands for the model
    only on a surface with no dial for it (``dial`` false): where the
    operator sets a level, that row's effort is unknown, so it is no figure
    for ``level`` (Gemini 3 Flash's row on the Google API's dial). A row
    copied from an earlier version (:func:`inherit_unmeasured`) or estimated by
    roadmodel (:func:`with_estimates`) is an estimate too; roadmodel's estimate
    prints its own figure, not the one it is ranked at. None when AA has not
    measured the model at all."""
    row = bench.get(model_id)
    inherited = _unmeasured(row)
    back = _penalty(row)

    def shown(v: float | None) -> float | None:
        return None if v is None else round(v + back, 1)

    if measured_levels(bench, model_id):
        measured = _evidence(bench, model_id, FRONTIER_INDEX, normalize_level(level))
        if measured is not None:
            return shown(measured), inherited
        estimate = estimated_aa_index(bench, model_id, level)
        return shown(estimate), estimate is not None
    value = None if dial else _evidence(bench, model_id, FRONTIER_INDEX)
    return shown(value), inherited and value is not None


def ladder_aa_index(
    bench: dict[str, Any], model_id: str, level: str, *, dial: bool = False
) -> float | None:
    """:func:`ladder_aa`'s figure, measured or estimated."""
    return ladder_aa(bench, model_id, level, dial=dial)[0]


def _aa_cell(value: float | None, estimated: bool = False) -> str:
    if value is None:
        return "not measured"
    return f"{_layout.ESTIMATE_MARK if estimated else ''}{value:g}"


def ladder_price(model_id: str, level: str, catalog: dict[str, Any]) -> tuple[float, bool] | None:
    """What ``model_id`` costs run at ``level`` (:func:`effort_price`, USD per
    1M blended tokens), the frontier's price axis; and whether its token use
    there was measured (else derived, :func:`token_use`). None when the
    catalog has no such model."""
    model = next((m for m in catalog.get("models", []) if m.get("id") == model_id), None)
    if model is None:
        return None
    mult, measured = token_use(model_id, _scorer_level(level))
    return round(effort_price(blended_price(model), output_share(model), mult), 4), measured


def ladder_price_by_name(
    catalog: dict[str, Any],
) -> Callable[[str, str], tuple[float, bool] | None]:
    """:func:`ladder_price` keyed by a ladder's own cells, the model's display
    name and a level word (`XHigh`; `—` where the surface has no dial reads as
    high), for `roadmodel relayout`. None for a name the catalog no longer
    carries or a word that names no level."""
    models = catalog.get("models", [])
    ids = {str(m.get("name")): str(m.get("id")) for m in models}
    spelled = {_cost.spelled_id(str(m.get("id"))): str(m.get("id")) for m in models}

    def price(name: str, word: str) -> tuple[float, bool] | None:
        key = "high" if word == _layout.NONE else _layout.level_key(word)
        mid = ids.get(name) or spelled.get(name.lower())
        if mid is None or key is None:
            return None
        return ladder_price(mid, key, catalog)

    return price


def _option(
    c: Candidate,
    level: str,
    bench: dict[str, Any],
    catalog: dict[str, Any],
    *,
    stepped_down: bool = False,
) -> dict[str, Any]:
    """One ranked option of a ladder column: ``c`` run at ``level``, with its
    dial and level, its Thinking toggle, its AA Index and its price there;
    ``stepped_down`` when it is the Pick one or two levels lower, filling a
    rank no other maker could."""
    dial = _dial_name(c.platform_id, candidate_level(c, level, catalog))
    price = ladder_price(c.model_id, level, catalog)
    aa, aa_estimated = ladder_aa(
        bench,
        c.model_id,
        level,
        dial=bool(candidate_levels(c, catalog)),
    )
    return {
        "model_id": c.model_id,
        "model": c.model_name,
        "platform_id": c.platform_id,
        "platform": c.platform_name,
        "effort": normalize_level(level),
        "effort_cell": _effort_cell(c, level, catalog),
        "level_cell": (
            _layout.NONE if dial is None else _LEVEL_WORDS.get(normalize_level(level), level)
        ),
        "index": aa,
        "index_estimated": aa_estimated,
        "aa_index": aa,
        "aa_estimated": aa_estimated,
        "price_usd_per_1m": None if price is None else price[0],
        "price_measured": None if price is None else price[1],
        "thinking_cell": _thinking_cell(c, catalog),
        "stepped_down": stepped_down,
    }


def _layout_option(o: dict[str, Any] | None) -> _layout.Option | None:
    """A ranked option (:func:`_option`) as the ladder table prints it."""
    if o is None:
        return None
    return _layout.Option(
        model=str(o["model"]),
        platform=str(o["platform"]),
        level=str(o["level_cell"]),
        aa=_aa_cell(o["aa_index"], bool(o.get("aa_estimated"))),
        price=o["price_usd_per_1m"],
        price_measured=bool(o["price_measured"]),
        stepped_down=bool(o.get("stepped_down")),
    )


def suggested_line(settings: dict[str, Any], tier: str, rank: str) -> str:
    """The Suggested line (:func:`roadmodel.ladder_layout.suggested_line`)
    naming ``rank`` of the ``tier`` column in ``settings``
    (:func:`settings_ladder`); the column's Pick where that rank is empty."""
    column = settings["columns"][tier]
    ranked = None if rank == "pick" else _layout_option(column[rank])
    if ranked is not None:
        return _layout.suggested_line(ranked, tier, rank)
    pick = _layout_option(column)
    if pick is None:
        raise ValueError(f"the ladder's {tier} column has no Pick")
    return _layout.suggested_line(pick, tier, "pick")


def _dial(c: Candidate, catalog: dict[str, Any]) -> list[str]:
    """The levels a ladder may set ``c`` at: its surface's own dial
    (:func:`native_levels`), else the levels the model's own API offers
    (:func:`settable_levels`), else the scorer's whole ladder. Antigravity
    documents no dial, and Gemini 4 Argon has no level above high. A plan
    that fixes the dial offers its one level."""
    native = candidate_levels(c, catalog)
    return native or settable_levels().get(c.model_id) or list(EFFORT_LADDER)


def _step_down(c: Candidate, level: str, steps: int, catalog: dict[str, Any]) -> str | None:
    """``level`` on ``c``'s own dial, ``steps`` rungs lower (High → Medium);
    None below the dial's lowest rung, or on a surface with no dial."""
    if _dial_name(c.platform_id, candidate_level(c, level, catalog)) is None:
        return None
    levels = _dial(c, catalog)
    levels = [lv for lv in levels if normalize_level(lv) not in _NEVER_PINNED]
    names = [normalize_level(lv) for lv in levels]
    here = normalize_level(level)
    if here not in names or names.index(here) < steps:
        return None
    return levels[names.index(here) - steps]


def _deepest_level(c: Candidate, catalog: dict[str, Any]) -> str:
    """The top rung of ``c``'s dial a roadmap may pin (``max``)."""
    levels = _dial(c, catalog)
    pinnable = [lv for lv in levels if normalize_level(lv) not in _NEVER_PINNED]
    return pinnable[-1] if pinnable else levels[-1]


def _roadmap_allowed_platforms(text: str, catalog: dict[str, Any]) -> set[str] | None:
    """Platforms eligible for a roadmap Settings ladder: ``platforms.roadmap``
    when declared with at least one catalog access-method id, else the
    subscription-funded interactive coding-agent surfaces
    (:data:`ROADMAP_AGENT_SURFACES`) that pass ``platforms.allowed`` and
    ``platforms.excluded``. Returns None when neither applies (e.g. an
    API-only or anonymous user), leaving the full pool eligible."""
    methods = [m for m in catalog.get("access_methods", []) if isinstance(m, dict)]
    method_ids = {str(m.get("id", "")) for m in methods}
    allowed_p, excluded_p = platform_filters(text)
    allowed_p &= method_ids
    excluded_p &= method_ids
    declared = roadmap_platforms(text) & method_ids
    if declared:
        return declared
    funded_agents = {
        pid
        for method in methods
        if (pid := str(method.get("id", ""))) in ROADMAP_AGENT_SURFACES
        and pid not in excluded_p
        and (not allowed_p or pid in allowed_p)
        and _cost._resolve_funding(method, catalog, text)[1] is not None
    }
    return funded_agents or None


def ladder_points(lad: Ladder, benchmarks: dict[str, Any]) -> list[dict[str, Any]]:
    """Every setting ``lad`` weighed, as a chart plots it: each pool model at
    each effort it may run for the task (:func:`effort_settings`), with its AA
    Intelligence Index there, its price there (:func:`frontier_price`) and
    whether it meets the task's bar. The cost/quality frontier the picks are
    read from is drawn over exactly these, so a page that plots them shows a
    pick where the ladder found it.

    The index is the figure a ladder prints (:func:`ladder_aa`): roadmodel's
    estimate itself for a model AA has not measured. ``margin`` is how far
    below it the scorer ranks that estimate for its uncertainty (0 for AA's
    own measurement), so ``aa_index - margin`` is where the setting stands on
    the frontier, and the frontier drawn over those figures is the ladder's
    own. ``estimated`` marks a model AA has not measured. A setting with no
    AA Index (a category specialist's row) is left out."""
    out: list[dict[str, Any]] = []
    for c in lad.settings:
        aa = _candidate_aa(c, benchmarks)
        if aa is None:
            continue
        out.append(
            {
                "model_id": c.model_id,
                "platform_id": c.platform_id,
                "effort": c.evidence_level,
                "index": round(aa + c.aa_estimate_penalty, 1),
                "aa_index": round(aa + c.aa_estimate_penalty, 1),
                "margin": c.aa_estimate_penalty,
                "price_usd_per_1m": frontier_price(c),
                "adequate": c.requirement_penalty == 0,
                "estimated": c.aa_estimated or c.aa_inherited_from is not None,
            }
        )
    return out


class Ranked(NamedTuple):
    """:func:`ranked_columns`' answer: the ladder the picks are read from,
    each tier's Pick with its ``runner_up`` and ``backup``, and every setting
    the ladder weighed (:func:`ladder_points`)."""

    ladder: Ladder
    columns: dict[str, dict[str, Any]]
    points: list[dict[str, Any]]


def ranked_columns(
    task: Task,
    user_context_text: str,
    *,
    phase: bool = False,
    neutral_pools: bool = False,
    allowed_platforms: set[str] | frozenset[str] | None = None,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> Ranked | None:
    """The Cost / Balanced / Quality picks for ``task``, each ranked three
    deep: the ladder the picks are read from (:func:`ladder`), per tier the
    Pick (:func:`_option`) with its ``runner_up`` and ``backup``, and the
    settings that ladder weighed (:func:`ladder_points`).
    ``neutral_pools`` and ``allowed_platforms`` are :func:`ladder`'s: a
    roadmap's Settings read every pool at `headroom` on the coding-agent
    surfaces (:func:`settings_ladder`), /recommend reads the pools as they
    stand on every platform the operator can reach. ``phase`` is a
    phase-roadmap session: its Quality column runs at the deepest rung its
    dial allows.

    Each column ranks three options from three makers, each with its effort,
    its AA Intelligence Index (:func:`ladder_aa_index`) and its price there.
    For this operator a maker is a subscription, so an option from the Pick's
    own maker would offer no other subscription to run on (2026-10-25:
    Quality ranked Opus 5.5, then Fable 5.1):

    - Pick: the column's rung (:func:`ladder`).
    - Runner-up: the column's rung with every model of the Pick's maker off
      the table.
    - Backup: the column's rung with both makers above off the table.

    Where the pool holds too few makers, a missing rank is the Pick's own
    model one level lower on its dial (``stepped_down``; ↓ in the table),
    a cheaper run of the same model; with one maker, the Runner-up and Backup
    step down one and two levels. None below the dial's lowest level. A rank
    is a model the operator can run: with their funded makers off the table
    :func:`ladder` reads the whole catalog, as it does for a caller who funds
    nothing, and for an operator who funds something that is no rank of
    theirs (2026-11-23: a Claude Max holder was shown GPT-6.2 Sol on Codex).

    The ranks follow the column's own rule, not the AA Index: Cost ranks each
    maker's cheapest adequate option, so its AA Index may rise down the
    column. None when no pool model carries an AA Index."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    off = list(unavailable_models or [])
    seen: dict[frozenset[str], Ladder | None] = {}

    def read(without: list[str]) -> Ladder | None:
        key = frozenset([*off, *without])
        if key not in seen:
            seen[key] = ladder(
                task,
                user_context_text,
                unavailable_models=sorted(key),
                catalog=cat,
                benchmarks=bench,
                neutral_pools=neutral_pools,
                allowed_platforms=allowed_platforms,
            )
        return seen[key]

    lad = read([])
    if lad is None:
        return None
    # Every catalog model, by its maker: a rank leaves out the makers above
    # it. The whole catalog, not the pool: with GPT-6.1 Sol off the table the
    # pool takes GPT-6 Sol back, the same maker.
    by_maker: dict[str, set[str]] = {}
    for m in cat.get("models", []):
        mid = str(m.get("id", ""))
        maker = _cost.model_provider(mid, cat) or str(m.get("provider", "unknown"))
        by_maker.setdefault(maker, set()).add(mid)

    def level_of(tier: str, r: Rung) -> str:
        return _deepest_level(r.candidate, cat) if phase and tier == "quality" else r.level

    # The operator funds something: a rank read off the unfunded catalog is
    # not theirs to run.
    funds = any(c.funding != "unfunded" for c in lad.settings)
    columns: dict[str, dict[str, Any]] = {}
    for tier in LADDER_TIERS:
        rung = lad.rungs[tier]
        pick_level = level_of(tier, rung)
        pick = _option(rung.candidate, pick_level, bench, cat)
        ranked: list[dict[str, Any] | None] = [pick]
        makers = [rung.candidate.provider]
        while len(ranked) < 3:
            rest = read(sorted(m for maker in makers for m in by_maker.get(maker, ())))
            nxt = None if rest is None else rest.rungs[tier]
            if (
                nxt is None
                or nxt.candidate.provider in makers
                or (funds and nxt.candidate.funding == "unfunded")
            ):
                break
            ranked.append(_option(nxt.candidate, level_of(tier, nxt), bench, cat))
            makers.append(nxt.candidate.provider)
        steps = 1
        while len(ranked) < 3:
            lower = _step_down(rung.candidate, pick_level, steps, cat)
            ranked.append(
                None
                if lower is None
                else _option(rung.candidate, lower, bench, cat, stepped_down=True)
            )
            steps += 1
        columns[tier] = {**pick, "runner_up": ranked[1], "backup": ranked[2]}
    return Ranked(lad, columns, ladder_points(lad, bench))


def settings_ladder(
    task: Task,
    user_context_text: str,
    *,
    phase: bool = False,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """A roadmap's Settings as the full ladder: the Cost / Balanced / Quality
    picks /recommend shows, each ranked three deep (:func:`ranked_columns`).
    Read with every pool at `headroom` (``neutral_pools``): a pool's state is
    informational and never steers a roadmap's Settings, and on the
    coding-agent surfaces a roadmap step runs on
    (:func:`_roadmap_allowed_platforms`). The ladder names no column to run;
    the operator picks the option (2026-10-29). ``phase`` is a phase-roadmap
    session: its Quality column runs at the deepest rung its dial allows.

    Returns the columns and the ladder table's Markdown
    (:mod:`roadmodel.ladder_layout`); None when no pool model carries an AA
    Index."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    ranked = ranked_columns(
        task,
        user_context_text,
        phase=phase,
        neutral_pools=True,
        allowed_platforms=_roadmap_allowed_platforms(user_context_text or "", cat),
        unavailable_models=unavailable_models,
        catalog=cat,
        benchmarks=bench,
    )
    if ranked is None:
        return None
    lad, columns = ranked.ladder, ranked.columns
    table = _layout.ladder_markdown(
        {
            t: {
                "pick": _layout_option(columns[t]),
                "runner_up": _layout_option(columns[t]["runner_up"]),
                "backup": _layout_option(columns[t]["backup"]),
            }
            for t in LADDER_TIERS
        },
        conversation="New",
        ranked_for=(
            f"{task.category}, {task.complexity} complexity"
            + (", novel" if task.novel and task.complexity == "high" else "")
        ),
    )
    return {
        "task": asdict(task),
        "phase": phase,
        "columns": columns,
        "backup_warning": lad.backup_warning,
        "markdown": table,
    }


def _below(lower: Rung, upper: Rung, catalog: dict[str, Any]) -> Rung:
    """``lower`` run at least one effort level below ``upper`` when both name
    the same model on the same platform and that path costs something
    (scarcity > 0); floored at the dial's lowest level, where the two may
    converge. Three columns that read the same offer no choice, and on a
    capped pool a lower effort is a real, cheaper option. On a free path
    (`uncapped`) a lower effort saves nothing, so the rungs keep their
    posture's effort and converge.

    Levels are compared on the platform's own dial where the catalog
    documents one, since two scorer levels can land on one native level
    (Gemini's dial tops out at high, where the scorer's xhigh and max land
    too); elsewhere on the scorer's ladder."""
    lc, uc = lower.candidate, upper.candidate
    if (lc.model_id, lc.platform_id) != (uc.model_id, uc.platform_id) or lc.scarcity == 0:
        return lower
    levels = candidate_levels(lc, catalog)
    if levels and lower.native in levels and upper.native in levels:
        cap = max(0, levels.index(upper.native) - 1)
        if levels.index(lower.native) <= cap:
            return lower
        return Rung(lower.tier, lower.point, _scorer_level(levels[cap]), levels[cap])
    cap = max(0, EFFORT_LADDER.index(upper.effort) - 1)
    if EFFORT_LADDER.index(lower.effort) <= cap:
        return lower
    return Rung(lower.tier, lower.point, EFFORT_LADDER[cap])


def table_keys() -> list[tuple[str, str, bool]]:
    """Every task classification the ladder table covers: each category at each
    complexity, plus the novel variant of a high-complexity task."""
    return [
        (cat, cx, novel)
        for cat in CATEGORIES
        for cx in COMPLEXITIES
        for novel in ((False, True) if cx == "high" else (False,))
    ]


def table_key(category: str, complexity: str, novel: bool) -> str:
    return f"{category}/{complexity}" + ("/novel" if novel and complexity == "high" else "")


def ladder_table(
    user_context_text: str,
    *,
    unavailable_models: list[str] | None = None,
    catalog: dict[str, Any] | None = None,
    benchmarks: dict[str, Any] | None = None,
) -> dict[str, Ladder]:
    """The ladder for every classification in :func:`table_keys`, keyed by
    :func:`table_key`; a classification with no frontier is left out."""
    cat = catalog if catalog is not None else _cost._load_catalog()
    bench = benchmarks if benchmarks is not None else with_unmeasured(_load_benchmarks(), cat)
    out: dict[str, Ladder] = {}
    for category, complexity, novel in table_keys():
        lad = ladder(
            Task(category, complexity, novel),
            user_context_text,
            unavailable_models=unavailable_models,
            catalog=cat,
            benchmarks=bench,
        )
        if lad is not None:
            out[table_key(category, complexity, novel)] = lad
    return out


def aa_text(p: FrontierPoint) -> str:
    """A frontier point's AA Index as a pick prints it: AA's figure, else ≈ and
    the copied figure or roadmodel's estimate (not the figure it is ranked at)."""
    if p.aa_index is None:
        return "not measured"
    c = p.candidate
    value = round(p.aa_index + c.aa_estimate_penalty, 1) if c.aa_estimated else p.aa_index
    mark = _layout.ESTIMATE_MARK if (c.aa_inherited_from or c.aa_estimated) else ""
    return f"{mark}{value:g}"


def render_ladder_table(table: dict[str, Ladder]) -> str:
    """The table as the engine reads it: one row per classification, each rung
    as model, platform and effort, under the frontier it was read from."""
    if not table:
        return ""
    any_ladder = next(iter(table.values()))
    lines = [
        "<ladder-table>",
        "This user's cost/quality frontier (the models they can run that score higher on "
        "the Epoch Capabilities Index than any they can run for less), cheapest first:",
        "  "
        + " < ".join(
            f"{p.candidate.model_name} (ECI {aa_text(p)}, ${p.candidate.blended_price_usd:.2f}/1M list)"
            for p in any_ladder.frontier
        ),
        "Rows: <category>/<complexity>[/novel]: COST | BALANCED | QUALITY, each "
        "<model> @ <platform> · <effort>, the effort in the platform's own level words, "
        "then `backup <model> @ <platform>`: that pick's BACKUP. A QUALITY cell marked "
        "`(top for <category> work)` names a model off the frontier whose rating for that "
        "category is above every frontier model's. A COST or BALANCED cell marked "
        "`(off the frontier)` names a model that reaches that row's bar where no frontier "
        "model does: its rationale says so, never that the model is on the frontier.",
    ]

    def cell(t: str, r: Rung, lad: Ladder) -> str:
        text = f"{t.upper()} = {r.candidate.model_name} @ {r.candidate.platform_name} · {r.level}"
        if r.specialist:
            text += f" (top for {lad.task.category} work)"
        elif lad.bar_off_frontier:
            text += " (off the frontier)"
        if r.backup is not None:
            b = r.backup.candidate
            text += f", backup {b.model_name} @ {b.platform_name}"
        return text

    for key, lad in table.items():
        cells = " | ".join(cell(t, lad.rungs[t], lad) for t in LADDER_TIERS)
        lines.append(f"{key}: {cells}")
    lines.append("</ladder-table>")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def render_text(ranking: Ranking, *, limit: int = 12) -> str:
    t = ranking.task
    head = (
        f"task: {t.category} / {t.complexity}{' / novel' if t.novel else ''} · budget {t.budget}"
        f" · K {ranking.k_points_per_decade:.1f} pts/decade · λ {ranking.lam}"
    )
    lines = [head, ""]
    if ranking.primary:
        p = ranking.primary
        lines.append(
            f"PRIMARY  {p.model_name} — {p.platform_name} · effort {p.effort} · score {p.score:+.1f}"
        )
    if ranking.backup:
        b = ranking.backup
        lines.append(
            f"BACKUP   {b.model_name} — {b.platform_name} · effort {b.effort} · score {b.score:+.1f}"
        )
    elif ranking.backup_warning:
        lines.append(f"BACKUP   none — {ranking.backup_warning}")
    lines.append("")
    lines.append(
        f"{'model':22} {'platform':18} {'fund':12} {'pool':9} {'qual':>6} {'req-pen':>7} "
        f"{'$/1M eff':>9} {'cost-pen':>8} {'effort':>6} {'score':>7}"
    )
    for c in ranking.candidates[:limit]:
        lines.append(
            f"{c.model_name[:22]:22} {c.platform_name[:18]:18} {c.funding:12} {c.pool_state:9} "
            f"{c.quality:6.1f} {c.requirement_penalty:7.1f} {c.effective_cost_usd:9.2f} "
            f"{c.cost_penalty:8.1f} {c.effort:>6} {c.score:7.1f}"
        )
    if len(ranking.candidates) > limit:
        lines.append(f"… {len(ranking.candidates) - limit} more")
    return "\n".join(lines)
