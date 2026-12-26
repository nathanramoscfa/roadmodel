# update/build_catalog.py
#!/usr/bin/env python3
"""Deterministic catalog.json generator for roadmodel.

Reads docs/model-selector.txt and docs/model-tier-cost-scale.md and emits
docs/catalog.json — a machine-consumable view of the same data the prose
docs carry. The cron in .github/workflows/update-models.yml runs this
after the Opus-driven prose refresh and commits the JSON in the same PR;
hatch_build.py invokes it at wheel-build time when the JSON is missing.

Determinism contract:
    Two consecutive runs against unchanged source docs MUST produce
    byte-identical output. ``generated_at_utc`` is derived from the
    newest source-doc mtime (or SOURCE_DATE_EPOCH when set) rather than
    wall-clock time so the workflow's determinism guard passes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Sibling import (update/ is not a package) — ONE definition of how to match a
# selector element; see update/selector_re.py for why prose broke the old one.
_UPDATE_DIR = Path(__file__).resolve().parent
if str(_UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(_UPDATE_DIR))
# E402/I001 are expected after the path guard above.
from selector_re import (  # noqa: E402, I001
    METHOD_OPEN_RE,
    METHOD_RE,
    MODEL_OPEN_RE,
    MODEL_RE,
    assert_no_element_lost,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
SELECTOR_PATH = DOCS_DIR / "model-selector.txt"
COST_SCALE_PATH = DOCS_DIR / "model-tier-cost-scale.md"
CATALOG_PATH = DOCS_DIR / "catalog.json"
# The cost tier's inputs beyond the selector's prices (PriceData): AA's
# measured rows, roadmodel's index estimates, and each model's measured output
# tokens per effort.
BENCHMARKS_PATH = DOCS_DIR / "benchmarks.json"
INDEX_ESTIMATES_PATH = DOCS_DIR / "index-estimates.json"
EFFORT_TOKENS_PATH = DOCS_DIR / "effort-tokens.json"

# Bumped 2->3 when the catalog SHAPE changed: <method> elements gained an
# `exposes_orchestration` key and the document gained the top-level
# `output_contract_version` key (v2 of the emission contract). Bumped 3->4
# when a method gained `effort_levels` / `effort_levels_by_model`. Bumped 4->5
# when a method gained `default_effort_by_model`. Consumers that pin the schema
# version must be updated in the same change. An optional key a reader may
# ignore without misreading anything else (a tier's `models_included`, which
# an older reader skips and so treats the plan as running all of its
# surfaces' models; a tier's `fixed_effort`, which it skips and so offers the
# surface's whole dial) adds no version: installed copies refuse live data of
# a schema they don't know.
SCHEMA_VERSION = "5"

# The models a plan runs, for each plan that runs fewer than its surfaces
# offer, keyed by the plan's name in the subscription tiers table. Written by
# code from each vendor's own pages (Copilot's per-plan table, Grok Build's
# included models and Anthropic's article on Fable per plan:
# update/extract_copilot_models.py, update/extract_cursor_models.py and
# update/extract_claude_plans.py, each with --plans), checked by
# update/automation_integrity.py, published as the tier's `models_included`.
PLAN_MODELS_FILE = "plan-models.json"

# Each access method's effort dial, read ONLY from the tracker snapshots the
# daily jobs refresh from each surface's own docs; a level list is never
# written by hand. Per source: the snapshot file, the access methods its docs
# document, the key of its level list, and the key of its per-model map when
# the docs distinguish models. A method no source documents gets no
# `effort_levels`, and the recommender's engine maps the scorer's level to its
# dial itself.
EFFORT_SOURCES: tuple[tuple[str, tuple[str, ...], str, str | None], ...] = (
    ("claude-code-effort.json", ("claude-code",), "effort_levels", "per_model_effort"),
    ("codex-reasoning.json", ("codex-api", "codex-cli"), "reasoning_effort", None),
    ("gemini-thinking.json", ("google-api",), "thinking_levels", "per_model_levels"),
    ("deepseek-thinking.json", ("deepseek-api",), "reasoning_effort", None),
    ("cursor-effort.json", ("cursor",), "effort_levels", "per_model_effort"),
    # No dial of its own: DEFAULT_SOURCES reads it. A row here makes it a
    # refresh input (update/automation_integrity.py SNAPSHOTS).
    ("default-efforts.json", (), "", None),
)
# Each access method's default effort, as its vendor states it, read ONLY from
# the tracker snapshots: (snapshot, key, methods). No value lives in this repo
# by hand, so a vendor's change lands with the tracker's next refresh. Defaults
# differ by surface for one model, so each surface reads its own source. A
# method no source covers (a chat app, a pass-through like OpenRouter) has no
# `default_effort_by_model`.
DEFAULT_SOURCES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("claude-code-effort.json", "default_effort", ("claude-code",)),
    ("gemini-thinking.json", "level_defaults", ("google-api",)),
    ("deepseek-thinking.json", "effort_default", ("deepseek-api",)),
    ("cursor-effort.json", "default_effort", ("cursor",)),
    ("default-efforts.json", "anthropic-api", ("anthropic-api",)),
    ("default-efforts.json", "openai-api", ("openai-api",)),
    ("default-efforts.json", "codex", ("codex-api", "codex-cli")),
    ("default-efforts.json", "xai-api", ("xai-api",)),
    ("default-efforts.json", "groq-api", ("groq-api",)),
    ("default-efforts.json", "zai-api", ("zai-api",)),
    ("default-efforts.json", "mistral-api", ("mistral-api",)),
)
# The level a plan fixes every dialled model at, read ONLY from a tracker
# snapshot: (snapshot, key, the surface whose dial the plan fixes). Grok Build's
# Plus runs its models "at fixed settings: … effort is medium". Published as the
# tier's `fixed_effort`, on a tier that funds that surface only.
PLAN_EFFORT_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("cursor-effort.json", "plan_effort", "cursor"),
)
# The order level names run in, lowest first, across every documented dial: a
# snapshot lists levels in its docs' order, which is not always lowest first
# (DeepSeek's table reads high, max, low). Mirrors roadmodel.scoring
# LEVEL_ORDER. A dial with a word outside it is left unordered and gets no
# `effort_levels` until the word is placed here.
LEVEL_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")

# Days a superseded model stays before it retires (update/supersede.py).
RETIRE_AFTER_DAYS = 14

TASK_CATEGORIES = (
    "coding",
    "planning",
    "agentic",
    "multimodal",
    "long-context",
    "knowledge",
    "speed",
)

# Maps selector model ids to their cost-scale display name so cache-read
# values can be cross-referenced and selector<->cost-scale prices are forced
# in sync (update/merge_catalog.py). Mirrors tests/test_doc_schema.py.
#
# ONLY models Cursor lists on its pricing page belong here. A provider-direct
# model that Cursor does NOT list is EXEMPT: its price comes from its own
# provider-direct snapshot (update/catalog-*.json), enforced selector-side
# only. Keeping such a model here makes the cost-scale overlay hard-fail
# ("no table row found") the day Opus drops its Cursor-page row — which stalled
# the catalog cron for a week when xAI was delisted from Cursor on 2026-07-14.
# Currently exempt: DeepSeek (never on Cursor) and grok-4.3 (xAI delisted
# 2026-07-14; still reachable provider-direct via the xai-api method).
SELECTOR_TO_COST_SCALE_NAME = {
    "opus-4.7": "Claude 4.7 Opus",
    "opus-4.8": "Claude Opus 4.8",
    "gpt-5.5": "GPT-5.5",
    "sonnet-4.6": "Claude 4.6 Sonnet",
    "gpt-5.4": "GPT-5.4",
    "gpt-5.3-codex": "GPT-5.3 Codex",
    "gpt-5.2": "GPT-5.2",
    "gpt-5.1-codex": "GPT-5.1 Codex",
    "gpt-5": "GPT-5",
    "gemini-3.1-pro": "Gemini 3.1 Pro",
    "gemini-3-pro": "Gemini 3 Pro",
    "gemini-3-flash": "Gemini 3 Flash",
    "gemini-2.5-flash": "Gemini 2.5 Flash",
    "composer-2": "Composer 2",
    "composer-2.5": "Composer 2.5",
    "kimi-k2.5": "Kimi K2.5",
    "claude-4.5-haiku": "Claude 4.5 Haiku",
    "gpt-5.4-mini": "GPT-5.4 Mini",
    "gpt-5-mini": "GPT-5 Mini",
    "gpt-5.4-nano": "GPT-5.4 Nano",
}

CURSOR_2X_PHRASE = "Long context (Max Mode) supports up to 1M tokens with 2x input pricing"


def cost_tier_for_price(price: float) -> str:
    """The ``<tier cost>`` block an effort-adjusted price per 1M tokens
    (:func:`adjusted_price`) belongs in, per docs/model-tier-cost-scale.md:
    Low < $10; Medium $10-14.99; High $15-24.99; Very High >= $25, inclusive
    on each tier's lower bound.

    The refresh moves a model whose price crosses a boundary
    (update/merge_catalog.py), and the refresh gate admits exactly that move
    (update/automation_integrity.py), so both read the boundaries here.
    """
    if price < 10:
        return "low"
    if price < 15:
        return "medium"
    if price < 25:
        return "high"
    return "very-high"


# The output tokens a typical model draws at each effort, relative to High:
# the multiplier of a model with none measured or derived. The same table as
# roadmodel.scoring EFFORT_TOKEN_MULTIPLIER and web/lib/pick-effort.ts.
EFFORT_TOKEN_MULTIPLIER = {"low": 0.6, "medium": 0.8, "high": 1.0, "xhigh": 1.6, "max": 2.5}
_AA_INDEX = "eci"
# A headline-benchmarks citation of the index (web/lib/benchmark-scores.ts):
# the phrase, then a figure before the clause ends.
_CITED_AA_INDEX_RE = re.compile(
    r"(?:Epoch Capabilities Index|ECI|(?:Artificial Analysis|AA) Intelligence Index)[^;]*?\d"
)


@dataclass(frozen=True)
class PriceData:
    """What a model's effort-adjusted price reads besides its list prices:
    docs/benchmarks.json's ``models`` (AA's measured index and the effort it
    ran at), docs/index-estimates.json's ``models`` (roadmodel's estimate and
    its effort, for a model AA has not measured) and docs/effort-tokens.json
    (each model's measured and derived output-token multiplier per effort)."""

    benchmarks: dict[str, Any]
    estimates: dict[str, Any]
    effort_tokens: dict[str, Any]

    @classmethod
    def from_texts(cls, benchmarks: str, estimates: str, effort_tokens: str) -> PriceData:
        def models(text: str) -> dict[str, Any]:
            doc = json.loads(text)
            rows = doc.get("models") if isinstance(doc, dict) else None
            return rows if isinstance(rows, dict) else {}

        tokens = json.loads(effort_tokens)
        return cls(
            models(benchmarks), models(estimates), tokens if isinstance(tokens, dict) else {}
        )

    @classmethod
    def from_docs(cls) -> PriceData:
        return cls.from_texts(
            BENCHMARKS_PATH.read_text(encoding="utf-8"),
            INDEX_ESTIMATES_PATH.read_text(encoding="utf-8"),
            EFFORT_TOKENS_PATH.read_text(encoding="utf-8"),
        )


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def headline_effort(model_id: str, prose: str, data: PriceData) -> str | None:
    """The effort a model's AA Index figure stands for, as /models reads it
    (web/lib/catalog-models.ts ``aa_index_effort``): AA's own run when AA
    measured the model; none when only its headline-benchmarks prose cites the
    index; else roadmodel's estimate's effort; else none."""
    row = data.benchmarks.get(model_id)
    evaluations = row.get("evaluations") if isinstance(row, dict) else None
    if isinstance(evaluations, dict) and (
        _number(evaluations.get(_AA_INDEX))
        or _number(evaluations.get("artificial_analysis_intelligence_index"))
    ):
        effort = row.get("effort") or row.get("aa_effort")  # type: ignore[union-attr]
        return str(effort) if effort else None
    if _CITED_AA_INDEX_RE.search(prose):
        return None
    estimate = data.estimates.get(model_id)
    effort = estimate.get("effort") if isinstance(estimate, dict) else None
    return str(effort) if effort else None


# A model's series and version, read off its id: src/roadmodel/series.py's
# rule, copied because the gate runs these validators without the package
# installed (scripts/security_catalog.validate_with_bound_code).
# tests/test_cost_tier_price.py holds the two copies equal.
_SIZE_RE = re.compile(r"(?<![a-z0-9.])a?\d+(?:\.\d+)?[bmk](?![a-z0-9])")


def _series_words(model_id: str) -> frozenset[str]:
    text = model_id.lower()
    rest, sizes = _SIZE_RE.sub(" ", text), sorted(_SIZE_RE.findall(text))
    words = frozenset(re.findall(r"[a-z]+", rest)) - {"claude"}
    return words | frozenset(f"size:{s}" for s in sizes) if words else frozenset()


def series_version(model_id: str) -> tuple[int, ...]:
    """The id's version numbers, in order: ``gpt-6.1-sol`` -> (6, 1)."""
    return tuple(int(n) for n in re.findall(r"\d+", _SIZE_RE.sub(" ", model_id.lower())))


def is_newer_version(old: str, new: str) -> bool:
    """Whether ``new`` is a later version of ``old``'s series."""
    words = _series_words(old)
    return bool(words) and words == _series_words(new) and series_version(new) > series_version(old)


def token_multipliers(model_id: str, data: PriceData) -> dict[str, float]:
    """Each effort's output-token multiplier for ``model_id``
    (web/lib/pick-effort.ts resolveTokenMultipliers): its own measured over
    its own derived, else, per level, the newest same-series predecessor's
    measured over its derived."""
    measured = data.effort_tokens.get("models")
    derived = data.effort_tokens.get("derived")
    measured = measured if isinstance(measured, dict) else {}
    derived = derived if isinstance(derived, dict) else {}

    def put(out: dict[str, float], raw: Any, measured_row: bool) -> None:
        if measured_row:
            raw = raw.get("levels") if isinstance(raw, dict) else None
        for level, value in (raw if isinstance(raw, dict) else {}).items():
            if measured_row:
                value = value.get("multiplier") if isinstance(value, dict) else None
            if _number(value) and value > 0:
                out[str(level)] = float(value)

    older = sorted(
        (m for m in {*measured, *derived} if is_newer_version(m, model_id)),
        key=lambda m: (series_version(m), m),
    )
    out: dict[str, float] = {}
    for m in older:
        put(out, derived.get(m), False)
    for m in older:
        put(out, measured.get(m), True)
    put(out, derived.get(model_id), False)
    put(out, measured.get(model_id), True)
    return out


def adjusted_price(
    model_id: str, input_price: float, output_price: float, prose: str, data: PriceData
) -> float:
    """The effort-adjusted blended price per 1M tokens the cost tier goes by,
    the Adj. price /models shows (web/lib/pick-effort.ts headlinePrice):
    (3 x input + m x output) / 4, where m is the output tokens the model draws
    at its headline effort (:func:`headline_effort`) relative to a typical
    model at High. Without a headline effort m is 1, the plain 3:1 blend."""
    level = headline_effort(model_id, prose, data)
    share = 1.0
    if level:
        own = token_multipliers(model_id, data).get(level)
        if own is not None:
            share = own
        elif level in EFFORT_TOKEN_MULTIPLIER:
            share = EFFORT_TOKEN_MULTIPLIER[level]
        elif level == "minimal":
            share = EFFORT_TOKEN_MULTIPLIER["low"]
    return (3 * input_price + share * output_price) / 4


def cost_tier_for_model(attrs: dict[str, str], data: PriceData) -> str | None:
    """The ``<tier cost>`` block a selector ``<model>`` element belongs in, by
    its effort-adjusted price; ``None`` for a model without plain ``$X`` input
    and output prices (a routing rate stays where it is)."""
    prices = [_PLAIN_DOLLARS_RE.fullmatch(attrs.get(k, "")) for k in _PRICE_ATTRS]
    if not attrs.get("id") or None in prices:
        return None
    input_price, output_price = (float(m.group(1)) for m in prices)  # type: ignore[union-attr]
    return cost_tier_for_price(
        adjusted_price(
            attrs["id"], input_price, output_price, attrs.get("headline-benchmarks", ""), data
        )
    )


_PLAIN_DOLLARS_RE = re.compile(r"\$([0-9]+(?:\.[0-9]+)?)")
_PRICE_ATTRS = ("input-price-per-1m", "output-price-per-1m")


# docs/model-tier-cost-scale.md's classification audit: one row per current
# model, derived from the selector alone (classification_audit), so the catalog
# refresh rewrites it (``--audit``) and the refresh gate rebuilds it.
AUDIT_HEADING = "## Existing model-selector.txt Classification Audit"
AUDIT_HEADER = (
    "Model (file id)",
    "Input",
    "Output",
    "Adj. price",
    "Correct Tier",
    "Current Tier",
    "Status",
)
TIER_LABELS = {"very-high": "Very High", "high": "High", "medium": "Medium", "low": "Low"}


_OPTIONS_RE = re.compile(r"<model-options>(.*?)</model-options>", re.DOTALL)
_TIER_RE = re.compile(r'<tier\s+cost="([^"]+)"\s*>(.*?)</tier>', re.DOTALL)
_ACCESS_METHODS_RE = re.compile(r"<access-methods>(.*?)</access-methods>", re.DOTALL)
_MAX_MODE_CTX_RE = re.compile(r"<max-mode-context>(.*?)</max-mode-context>", re.DOTALL)
_OUTPUT_FORMAT_RE = re.compile(r"<output-format>(.*?)</output-format>", re.DOTALL)
_CONTRACT_VERSION_RE = re.compile(r"OUTPUT CONTRACT VERSION:\s*(\d+)")
# Attribute values may embed BACKSLASH-ESCAPED quotes — the claude-code
# method's best-for quotes a JSON snippet (`\"ultracode\": true`). A naive
# `"([^"]*)"` stops at the first inner quote and silently ships a value
# truncated to a third of its length, ending on a dangling backslash. Match
# escape sequences explicitly instead, then unescape via _unescape_attr.
_ATTR_RE = re.compile(r'([\w-]+)="((?:[^"\\]|\\.)*)"', re.DOTALL)
_ESCAPE_RE = re.compile(r"\\(.)", re.DOTALL)
_LEADING_DOLLAR_RE = re.compile(r"\$\s*(\d+(?:\.\d+)?)")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unescape_attr(value: str) -> str:
    r"""Turn source-level escape sequences into their literal characters.

    The doc only ever escapes the quote that would otherwise terminate the
    attribute (`\"` -> `"`), but the rule is applied generally so `\\` -> `\`
    also round-trips. Consumers get the text an operator would actually read.
    """
    return _ESCAPE_RE.sub(r"\1", value)


def _parse_attrs(blob: str) -> dict[str, str]:
    """Parse an element's attribute blob into {name: unescaped value}."""
    return {name: _unescape_attr(value) for name, value in _ATTR_RE.findall(blob)}


def _parse_price(value: str) -> float | None:
    """Return the leading dollar amount as a float, or None for routing rates.

    "$5.00" → 5.0
    "$0.20" → 0.2
    "~$1.25 (Auto + Composer pool)" → 1.25
    "varies (routes to top-tier model)" → None
    """
    if not value:
        return None
    match = _LEADING_DOLLAR_RE.search(value)
    if not match:
        return None
    return float(match.group(1))


def _parse_models(selector_text: str) -> list[dict[str, Any]]:
    options_match = _OPTIONS_RE.search(selector_text)
    if not options_match:
        raise ValueError("<model-options> block not found in selector text")
    models: list[dict[str, Any]] = []
    matched = 0
    for tier_m in _TIER_RE.finditer(options_match.group(1)):
        tier_cost = tier_m.group(1)
        for model_m in MODEL_RE.finditer(tier_m.group(2)):
            matched += 1
            attrs = _parse_attrs(model_m.group(1))
            tiers = {cat: attrs.get(f"tier-{cat}", "") for cat in TASK_CATEGORIES}
            models.append(
                {
                    "id": attrs.get("id", ""),
                    "name": attrs.get("name", ""),
                    "input_price_per_1m": _parse_price(attrs.get("input-price-per-1m", "")),
                    "output_price_per_1m": _parse_price(attrs.get("output-price-per-1m", "")),
                    "cache_read_per_1m": None,
                    "tier_cost": tier_cost,
                    "tiers": tiers,
                    "jurisdiction": attrs.get("jurisdiction", "unknown"),
                    "headline_benchmarks": attrs.get("headline-benchmarks", ""),
                    "pricing_notes": attrs.get("pricing-notes", ""),
                    "best_for": attrs.get("best-for", ""),
                    # The lifecycle tags update/supersede.py writes: the model
                    # a newer same-maker model beats on every count, and when.
                    "superseded_by": attrs.get("superseded-by") or None,
                    "superseded_on": attrs.get("superseded-on") or None,
                    # The day its maker shuts it down (its deprecations page,
                    # update/extract_deprecations.py); it caps retires_on below.
                    "shutdown_on": attrs.get("shutdown-on") or None,
                    "retired_on": attrs.get("retired-on") or None,
                    # The day the model joined the catalog (update/stamp_added.py);
                    # /models counts its New tag from it until AA dates the release.
                    "added_on": attrs.get("added-on") or None,
                    # A model whose extended thinking cannot be turned off on
                    # any surface: it carries no Thinking toggle in a Settings
                    # table (docs/settings-display.md).
                    "always_thinks": attrs.get("always-thinks") == "yes",
                }
            )
    assert_no_element_lost(options_match.group(1), matched, MODEL_OPEN_RE, "<model-options>")
    return models


def _parse_access_methods(selector_text: str) -> list[dict[str, Any]]:
    access_match = _ACCESS_METHODS_RE.search(selector_text)
    if not access_match:
        raise ValueError("<access-methods> block not found in selector text")
    methods: list[dict[str, Any]] = []
    for method_m in METHOD_RE.finditer(access_match.group(1)):
        attrs = _parse_attrs(method_m.group(1))
        supports = [s.strip() for s in attrs.get("supports-models", "").split(",") if s.strip()]
        methods.append(
            {
                "id": attrs.get("id", ""),
                "name": attrs.get("name", ""),
                "provider": attrs.get("provider", ""),
                "provider_jurisdiction": attrs.get("provider-jurisdiction", "unknown"),
                "billing": attrs.get("billing", ""),
                "requires": attrs.get("requires", ""),
                "supports_models": sorted(supports),
                "exposes_max_mode": attrs.get("exposes-max-mode", ""),
                "exposes_thinking": attrs.get("exposes-thinking", ""),
                # Output-contract v2 makes the ORCHESTRATION line conditional on
                # this attribute, so consumers need it in the machine-readable
                # view — not just in the prose.
                "exposes_orchestration": attrs.get("exposes-orchestration", ""),
                "best_for": attrs.get("best-for", ""),
            }
        )
    assert_no_element_lost(access_match.group(1), len(methods), METHOD_OPEN_RE, "<access-methods>")
    return methods


def _normalize_level(value: str) -> str:
    """A level name compared case- and spacing-free; "extra high" is xhigh."""
    level = re.sub(r"[\s_-]+", "", value.strip().lower())
    return {"extrahigh": "xhigh"}.get(level, level)


def _ordered_levels(raw: object) -> list[str] | None:
    """A snapshot's level list as lowest-first names, or None when it is not
    a non-empty list of names or names a level LEVEL_ORDER does not place."""
    if not isinstance(raw, list) or not raw:
        return None
    if not all(isinstance(x, str) and x.strip() for x in raw):
        return None
    levels = list(dict.fromkeys(_normalize_level(x) for x in raw))
    if any(level not in LEVEL_ORDER for level in levels):
        return None
    return sorted(levels, key=LEVEL_ORDER.index)


def _name_key(name: str) -> str:
    """A model display name as the docs and the selector both write it:
    "Opus 5.5" and "Claude Opus 5.5" key the same."""
    words = name.lower().split()
    return " ".join(words[1:] if words[:1] == ["claude"] else words)


def _model_keys(model: dict[str, Any]) -> list[str]:
    """The name keys a docs page may give a model: its display name's, then
    its id's. Cursor's page still writes "Gemini 4 Carbon" for
    ``gemini-4-carbon``, which Google has called "Gemini Carbon" since
    2026-12-18."""
    return [_name_key(str(model["name"])), _name_key(str(model["id"]).replace("-", " "))]


def _attach_effort_levels(
    methods: list[dict[str, Any]], models: list[dict[str, Any]], update_dir: Path
) -> None:
    """Give each method an EFFORT_SOURCES snapshot documents its
    ``effort_levels`` (native names, lowest first) and, where the docs
    distinguish models, ``effort_levels_by_model`` for the catalog models it
    supports. With a per-model map, a supported model the docs leave out has
    no documented dial. Fails open: a missing, malformed or unplaceable
    snapshot leaves its methods without levels."""
    by_name = {_model_keys(m)[0]: str(m["id"]) for m in models}
    for m in models:
        by_name.setdefault(_model_keys(m)[1], str(m["id"]))
    by_id = {str(m["id"]): m for m in methods}
    for filename, method_ids, levels_key, per_model_key in EFFORT_SOURCES:
        if not method_ids:
            continue
        try:
            snapshot = json.loads((update_dir / filename).read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(snapshot, dict):
            continue
        if snapshot.get("xhigh_model_dependent") is True:
            # The docs say xhigh depends on the model without saying which.
            print(
                f"build_catalog: {filename}: xhigh is model-dependent; no levels", file=sys.stderr
            )
            continue
        levels = _ordered_levels(snapshot.get(levels_key))
        if levels is None:
            print(
                f"build_catalog: {filename}: {levels_key} is unplaceable; no levels",
                file=sys.stderr,
            )
            continue
        per_model: dict[str, list[str]] | None = None
        if per_model_key is not None:
            raw = snapshot.get(per_model_key)
            if not isinstance(raw, dict) or not raw:
                print(f"build_catalog: {filename}: no {per_model_key}; no levels", file=sys.stderr)
                continue
            per_model = {}
            for name, model_levels in raw.items():
                model_id = by_name.get(_name_key(str(name)))
                ordered = _ordered_levels(model_levels)
                if model_id is not None and ordered is not None:
                    per_model[model_id] = ordered
        for method_id in method_ids:
            method = by_id.get(method_id)
            if method is None:
                continue
            method["effort_levels"] = levels
            if per_model is not None:
                supported = set(method["supports_models"])
                method["effort_levels_by_model"] = {
                    mid: per_model[mid] for mid in sorted(per_model) if mid in supported
                }


def _attach_default_efforts(
    methods: list[dict[str, Any]], models: list[dict[str, Any]], update_dir: Path
) -> None:
    """Give each method its vendor's stated default for the models it supports.

    A snapshot states a default per model, as a blanket under ``"*"``, or (one
    word) for every model. A method with documented levels takes only a level
    the model has: the snapshot's word is data from a vendor page, and a word
    outside LEVEL_ORDER never reaches the catalog. Fails open like
    ``_attach_effort_levels``: no usable source leaves the method without the
    key, which reads as "the vendor states none"."""
    names = {str(m["id"]): _model_keys(m) for m in models}
    by_id = {str(m["id"]): m for m in methods}
    for filename, key, method_ids in DEFAULT_SOURCES:
        try:
            snapshot = json.loads((update_dir / filename).read_text())
        except (OSError, ValueError):
            continue
        stated = snapshot.get(key) if isinstance(snapshot, dict) else None
        if isinstance(stated, str):
            stated = {"*": stated}
        if not isinstance(stated, dict):
            continue
        named = {_name_key(str(name)): level for name, level in stated.items()}
        for method_id in method_ids:
            method = by_id.get(method_id)
            if method is None:
                continue
            by_model = method.get("effort_levels_by_model")
            resolved: dict[str, str] = {}
            for mid in sorted(method["supports_models"]):
                levels = method.get("effort_levels") if by_model is None else by_model.get(mid)
                if by_model is not None and levels is None:
                    continue  # the docs give this model no dial
                key = next((k for k in names.get(mid, []) if k in named), "*")
                level = named.get(key)
                if level in LEVEL_ORDER and (levels is None or level in levels):
                    resolved[mid] = level
            if resolved:
                method["default_effort_by_model"] = resolved


def _parse_max_mode_rules(selector_text: str, models: list[dict[str, Any]]) -> dict[str, Any]:
    ctx_match = _MAX_MODE_CTX_RE.search(selector_text)
    if not ctx_match:
        raise ValueError("<max-mode-context> block not found in selector text")
    applies_to = sorted(
        m["id"] for m in models if CURSOR_2X_PHRASE in (m.get("pricing_notes") or "")
    )
    return {
        "cursor_2x_input": {
            "applies_to_models": applies_to,
            "rule": CURSOR_2X_PHRASE,
        }
    }


def _parse_output_contract_version(selector_text: str) -> int:
    """Return the emission-contract version <output-format> declares.

    The block opens with a literal ``OUTPUT CONTRACT VERSION: N`` line. It is
    emitted as an INT (not a string like ``schema_version``) precisely so a
    dual-accepting parser can branch on ``>= 2`` while still handling cached
    v1 blocks from older releases and previously-exported planning kits.
    """
    fmt_match = _OUTPUT_FORMAT_RE.search(selector_text)
    if not fmt_match:
        raise ValueError("<output-format> block not found in selector text")
    version_match = _CONTRACT_VERSION_RE.search(fmt_match.group(1))
    if not version_match:
        raise ValueError("'OUTPUT CONTRACT VERSION: N' not declared in <output-format>")
    return int(version_match.group(1))


def _parse_cost_scale_rows(cost_scale_text: str) -> dict[str, dict[str, str]]:
    """Walk every pricing table and return {model_name: {col: value}}.

    Identical-name rows (e.g. Composer 2 in both Auto+Composer pool and the
    Cursor Composer API pool) collapse to the last occurrence. Both rows
    carry the same Cache Read value, so this is safe for cache-read lookup.
    """
    out: dict[str, dict[str, str]] = {}
    in_table = False
    header: list[str] = []
    for line in cost_scale_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and cells[0] == "Model" and "Notes" in cells:
            header = cells
            in_table = True
            continue
        if not in_table:
            continue
        if cells and cells[0].startswith("---"):
            continue
        if len(cells) != len(header):
            continue
        row = dict(zip(header, cells, strict=True))
        out[row["Model"]] = row
    return out


def _attach_cache_read(models: list[dict[str, Any]], cost_scale_text: str) -> None:
    rows = _parse_cost_scale_rows(cost_scale_text)
    for model in models:
        cs_name = SELECTOR_TO_COST_SCALE_NAME.get(model["id"])
        if not cs_name or cs_name not in rows:
            continue
        cache_str = rows[cs_name].get("Cache Read", "")
        model["cache_read_per_1m"] = _parse_price(cache_str)


def _parse_subscription_tiers(cost_scale_text: str) -> list[dict[str, Any]]:
    """Parse the "Subscription Tiers and Access Methods" section.

    The header row is `Subscription | Monthly | Annual | Provider |
    Access methods unlocked | Coverage`. Each row maps to:
        tier            ← Subscription
        monthly_usd     ← Monthly (stripped of "$" / commas)
        annual_usd      ← Annual (stripped of "$" / commas; "—"/blank → null)
        provider        ← Provider
        surface_funded  ← Access methods unlocked (comma-split)
        notes           ← Coverage

    The Annual column is OPTIONAL and editorial (hand-seeded, not from the
    cron's web_search); a tier with no verified annual plan carries "—",
    which parses to ``annual_usd: None``. Parsing is therefore null-safe:
    a missing or unparseable Annual cell never breaks a tier (Phase 4.7 T2).
    """
    section_start = cost_scale_text.find("## Subscription Tiers")
    if section_start == -1:
        raise ValueError("'## Subscription Tiers' section not found")
    section = cost_scale_text[section_start:]
    next_h2 = section.find("\n## ", 1)
    if next_h2 != -1:
        section = section[:next_h2]

    tiers: list[dict[str, Any]] = []
    in_table = False
    header: list[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and cells[0] == "Subscription" and "Coverage" in cells:
            header = cells
            in_table = True
            continue
        if not in_table:
            continue
        if cells and cells[0].startswith("---"):
            continue
        if len(cells) != len(header):
            continue
        row = dict(zip(header, cells, strict=True))
        monthly_raw = row.get("Monthly", "").lstrip("$").replace(",", "").strip()
        try:
            monthly_usd: float | None = float(monthly_raw)
        except ValueError:
            monthly_usd = None
        annual_raw = row.get("Annual", "").lstrip("$").replace(",", "").strip()
        try:
            annual_usd: float | None = float(annual_raw)
        except ValueError:
            annual_usd = None
        surfaces = [
            s.strip() for s in row.get("Access methods unlocked", "").split(",") if s.strip()
        ]
        tiers.append(
            {
                "provider": row.get("Provider", ""),
                "tier": row.get("Subscription", ""),
                "monthly_usd": monthly_usd,
                "annual_usd": annual_usd,
                "surface_funded": sorted(surfaces),
                "notes": row.get("Coverage", ""),
            }
        )
    return tiers


def _attach_plan_models(tiers: list[dict[str, Any]], model_ids: set[str], update_dir: Path) -> None:
    """Give each tier ``PLAN_MODELS_FILE`` lists its ``models_included``: the
    catalogued ids it runs, sorted. A tier with no entry runs every model its
    surfaces offer and gets no key. Fails open like ``_attach_default_efforts``:
    an unreadable file narrows no plan."""
    try:
        plans = json.loads((update_dir / PLAN_MODELS_FILE).read_text())
    except (OSError, ValueError):
        return
    if not isinstance(plans, dict):
        return
    for tier in tiers:
        listed = plans.get(tier["tier"])
        if isinstance(listed, list):
            tier["models_included"] = sorted(
                {m for m in listed if isinstance(m, str) and m in model_ids}
            )


def _attach_plan_efforts(tiers: list[dict[str, Any]], update_dir: Path) -> None:
    """Give each tier a PLAN_EFFORT_SOURCES snapshot names its ``fixed_effort``:
    the level its plan runs every model with a dial at, on a tier that funds
    the snapshot's surface and no other. Fails open like ``_attach_plan_models``: an
    unreadable snapshot fixes no plan, and a word outside LEVEL_ORDER is
    never published."""
    for filename, key, surface in PLAN_EFFORT_SOURCES:
        try:
            snapshot = json.loads((update_dir / filename).read_text())
        except (OSError, ValueError):
            continue
        plans = snapshot.get(key) if isinstance(snapshot, dict) else None
        if not isinstance(plans, dict):
            continue
        for tier in tiers:
            level = plans.get(tier["tier"])
            if level in LEVEL_ORDER and tier.get("surface_funded") == [surface]:
                tier["fixed_effort"] = level


def _derive_generated_at() -> str:
    """Pick a timestamp that is stable across consecutive runs.

    Uses ``SOURCE_DATE_EPOCH`` when set (the reproducible-builds
    convention); otherwise the max mtime of the two source docs. Both
    produce identical output for identical inputs, which is what the
    workflow's determinism guard requires.
    """
    epoch_env = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch_env:
        epoch = int(epoch_env)
    else:
        epoch = int(max(SELECTOR_PATH.stat().st_mtime, COST_SCALE_PATH.stat().st_mtime))
    dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def audit_span(lines: list[str]) -> tuple[int, int]:
    """(first, end) of the audit table's lines: the table after
    AUDIT_HEADING, before the next heading. (len, len) when the heading is
    absent; an empty span just after it when it has no table."""
    try:
        heading = next(i for i, line in enumerate(lines) if line.strip() == AUDIT_HEADING)
    except StopIteration:
        return len(lines), len(lines)
    first = heading + 1
    while first < len(lines) and not lines[first].lstrip().startswith(("|", "#")):
        first += 1
    if first == len(lines) or lines[first].lstrip().startswith("#"):
        return heading + 1, heading + 1
    end = first
    while end < len(lines) and lines[end].lstrip().startswith("|"):
        end += 1
    return first, end


def classification_audit(selector_text: str, data: PriceData | None = None) -> list[str]:
    """The audit table's lines: every current model (retired ones have left the
    catalog), its list prices, its effort-adjusted price (:func:`adjusted_price`
    over ``data``, else the docs' own), the tier that price puts it in and the
    ``<tier cost>`` block it sits in. Most expensive block first, then by
    adjusted price, highest first, then by id."""
    data = data or PriceData.from_docs()
    order = list(TIER_LABELS)
    rows: list[tuple[int, float, str, tuple[str, ...]]] = []
    for m in _parse_models(selector_text):
        if m["retired_on"]:
            continue
        inp, out = m["input_price_per_1m"], m["output_price_per_1m"]
        adjusted = (
            None
            if inp is None or out is None
            else adjusted_price(m["id"], inp, out, m["headline_benchmarks"], data)
        )
        correct = "–" if adjusted is None else TIER_LABELS[cost_tier_for_price(adjusted)]
        current = TIER_LABELS.get(m["tier_cost"], m["tier_cost"])
        cells = (
            m["id"],
            "–" if inp is None else f"${inp:.2f}",
            "–" if out is None else f"${out:.2f}",
            "–" if adjusted is None else f"${adjusted:.2f}",
            correct,
            current,
            "✓" if correct == current else "✗",
        )
        block = order.index(m["tier_cost"]) if m["tier_cost"] in order else len(order)
        rows.append((block, -(adjusted or 0.0), m["id"], cells))
    rows.sort(key=lambda r: r[:3])
    table = [r[3] for r in rows]
    widths = [max(len(row[i]) for row in (AUDIT_HEADER, *table)) for i in range(len(AUDIT_HEADER))]

    def line(cells: tuple[str, ...]) -> str:
        return "| " + " | ".join(c.ljust(w) for c, w in zip(cells, widths, strict=True)) + " |"

    return [line(AUDIT_HEADER), line(tuple("-" * w for w in widths)), *map(line, table)]


def with_classification_audit(
    cost_scale_text: str, selector_text: str, data: PriceData | None = None
) -> str:
    """``cost_scale_text`` with its audit table rebuilt from ``selector_text``."""
    lines = cost_scale_text.split("\n")
    first, end = audit_span(lines)
    if first == len(lines):
        raise ValueError(f"{AUDIT_HEADING!r} not found in the cost scale")
    return "\n".join([*lines[:first], *classification_audit(selector_text, data), *lines[end:]])


def build_catalog() -> dict[str, Any]:
    selector_text = SELECTOR_PATH.read_text()
    cost_scale_text = COST_SCALE_PATH.read_text()

    models = _parse_models(selector_text)
    # A retired model (update/supersede.py) keeps its element in the selector as
    # the record of what replaced it, but leaves the catalog: the website, the
    # MCP catalog and every consumer of this file stop seeing it.
    retired = {m["id"] for m in models if m["retired_on"]}
    models = [
        {k: v for k, v in m.items() if k != "retired_on"} for m in models if m["id"] not in retired
    ]
    # The day a superseded or deprecated model leaves the catalog
    # (update/supersede.py owns the rule and the delay): RETIRE_AFTER_DAYS
    # after it was superseded, or its maker's shutdown day if that is sooner.
    for m in models:
        since, shutdown = m["superseded_on"], m["shutdown_on"]
        days = []
        if since:
            days.append(date.fromisoformat(since) + timedelta(days=RETIRE_AFTER_DAYS))
        if shutdown:
            days.append(date.fromisoformat(shutdown))
        m["retires_on"] = min(days).isoformat() if days else None
    _attach_cache_read(models, cost_scale_text)
    models.sort(key=lambda m: m["id"])

    access_methods = _parse_access_methods(selector_text)
    for method in access_methods:
        method["supports_models"] = [x for x in method["supports_models"] if x not in retired]
    access_methods.sort(key=lambda m: m["id"])
    _attach_effort_levels(access_methods, models, _UPDATE_DIR)
    _attach_default_efforts(access_methods, models, _UPDATE_DIR)

    max_mode_rules = _parse_max_mode_rules(selector_text, models)

    subscription_tiers = _parse_subscription_tiers(cost_scale_text)
    subscription_tiers.sort(key=lambda t: (t["provider"], t["tier"]))
    _attach_plan_models(subscription_tiers, {str(m["id"]) for m in models}, _UPDATE_DIR)
    _attach_plan_efforts(subscription_tiers, _UPDATE_DIR)

    return {
        "schema_version": SCHEMA_VERSION,
        "output_contract_version": _parse_output_contract_version(selector_text),
        "generated_at_utc": _derive_generated_at(),
        "source_doc_sha256": {
            "model-selector.txt": _sha256(SELECTOR_PATH),
            "model-tier-cost-scale.md": _sha256(COST_SCALE_PATH),
        },
        "models": models,
        "access_methods": access_methods,
        "max_mode_rules": max_mode_rules,
        "subscription_tiers": subscription_tiers,
    }


def render_json(catalog: dict[str, Any]) -> str:
    return json.dumps(catalog, indent=2, sort_keys=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write docs/catalog.json from the prose docs.")
    parser.add_argument(
        "--audit",
        action="store_true",
        help="first rebuild the cost scale's classification audit table from the selector",
    )
    args = parser.parse_args(argv)
    if args.audit:
        text = COST_SCALE_PATH.read_text()
        audited = with_classification_audit(text, SELECTOR_PATH.read_text())
        if audited != text:
            COST_SCALE_PATH.write_text(audited)
            print(f"Rebuilt the classification audit in {COST_SCALE_PATH.relative_to(REPO_ROOT)}")
    catalog = build_catalog()
    CATALOG_PATH.write_text(render_json(catalog))
    print(f"Wrote {CATALOG_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
