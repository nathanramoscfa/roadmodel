# src/roadmodel/engines.py
"""Which model roadmodel runs for its own work when the caller names none.

The hosted service keeps a registry of engines (``service/app/engines.json``):
the models that may write a recommendation, with the settings each one was
tested at. A daily job adds new models, tests them and moves the defaults by
rule (update/engine_rules.py). The package ships that registry with the test
results (``docs/engine-eval.json``) and picks from them, so the CLI, the MCP
server and an SDK caller follow the same evidence as the website, and no model
id is written into this code.

:func:`ranked` lists the engines a set of providers offers, best first. For a
recommendation:

1. Tested engines (at least PASS_SHARE of the probes) before untested ones.
2. Current models before ones the catalog calls superseded or leaving.
3. Each provider's registry default (``visitor_defaults``, the engine the rules
   chose for someone paying with their own key) before its other engines.
4. The larger share of the probes passed, then the cheaper per call.

This is the order of the registry's own fallback chain. The test covers
recommendations only, so for a phase roadmap (``job="roadmap"``), which is
planning work, steps 3 and 4 are the catalog's planning rating, then the
measured cost.

A provider the test does not cover offers its current catalog models: the
strongest at planning, then at knowledge, then the cheapest. A model hosted
outside ``jurisdictions`` comes after every model inside them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from roadmodel import cost as _cost
from roadmodel import data_files as _data
from roadmodel.errors import BundledDocNotFoundError, ProviderCallError
from roadmodel.providers.registry import COMPATIBLE_PROVIDERS, MODEL_ENV

Job = Literal["recommend", "roadmap"]

REGISTRY_FILE: Final = "engines.json"
EVAL_FILE: Final = "engine-eval.json"

# The share of the probes an engine must pass, and how a record's cost becomes
# one per call: the service meters a ladder call plus its classification votes.
# SOURCE OF TRUTH: update/engine_rules.py PASS_SHARE, VOTE_CALLS, VOTES_SINCE;
# tests/test_engines.py holds these to it.
PASS_SHARE: Final = 0.9
VOTE_CALLS: Final = 2
VOTES_SINCE: Final = "2026-10-07"

# Each provider's pay-per-token access method in the catalog: what the
# user-context's `platforms.excluded` names, and where its jurisdiction is.
API_METHODS: Final[dict[str, str]] = {
    "anthropic": "anthropic-api",
    "openai": "openai-api",
    "google": "google-api",
    "deepseek": "deepseek-api",
    "xai": "xai-api",
    "groq": "groq-api",
    "mistral": "mistral-api",
    "zai": "zai-api",
    "openrouter": "openrouter",
}
# The providers whose API takes the catalog's model id, after this prefix. The
# registry names the others' ids itself.
_CATALOG_ID_PREFIX: Final[dict[str, str]] = {
    "deepseek": "",
    "xai": "",
    "groq": "openai/",
    "mistral": "",
    "zai": "",
}
_LABELS: Final[dict[str, str]] = {"anthropic": "Anthropic", "openai": "OpenAI", "google": "Google"}
_TIERS: Final = "SABCDF"


@dataclass(frozen=True)
class Engine:
    provider: str
    model: str
    name: str
    thinking_budget: int | None = None
    temperature: float | None = None
    tested: bool = False


@dataclass(frozen=True)
class Used:
    """The engine that answered, and why each better-placed one did not."""

    provider: str
    model: str
    name: str
    # None when the caller named the model.
    tested: bool | None = None
    skipped: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "name": self.name,
            "tested": self.tested,
            "skipped": list(self.skipped),
        }

    def sentence(self) -> str:
        """``Picked by GPT-6 Luna (OpenAI).``, with anything the reader should
        know about how it was chosen."""
        parts = [f"Picked by {self.name} ({label(self.provider)})."]
        if self.tested is False:
            parts.append("roadmodel has not tested this model for recommendations.")
        return " ".join([*parts, *self.skipped])


_USED: ContextVar[Used | None] = ContextVar("roadmodel_engine_used", default=None)


def record(used: Used | None) -> None:
    _USED.set(used)


def last() -> Used | None:
    """The engine behind the most recent answer in this context, if any."""
    return _USED.get()


def label(provider: str) -> str:
    spec = COMPATIBLE_PROVIDERS.get(provider)
    return spec.label if spec is not None else _LABELS.get(provider, provider)


def _read(name: str) -> dict[str, Any]:
    try:
        doc = json.loads(_data.data_file(name).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BundledDocNotFoundError(name) from exc
    return doc if isinstance(doc, dict) else {}


@_data.cached_on(REGISTRY_FILE)
def _registry() -> dict[str, Any]:
    return _read(REGISTRY_FILE)


@_data.cached_on(EVAL_FILE)
def _records() -> dict[str, Any]:
    records = _read(EVAL_FILE).get("engines")
    return records if isinstance(records, dict) else {}


def pass_share(rec: dict[str, Any]) -> float:
    """The share of the probes an eval record passed (0 for none)."""
    probes, passed = rec.get("probes"), rec.get("passed")
    if not isinstance(probes, int) or not isinstance(passed, int) or probes <= 0:
        return 0.0
    return passed / probes


def call_cost(rec: dict[str, Any]) -> float:
    """An eval record's measured cost per engine call (inf if none)."""
    usd = rec.get("mean_cost_usd")
    if not isinstance(usd, (int, float)) or isinstance(usd, bool):
        return float("inf")
    votes = rec.get("via") == "service" and str(rec.get("evaluated_on", "")) >= VOTES_SINCE
    return float(usd) / (1 + VOTE_CALLS if votes else 1)


def _tier(model: dict[str, Any], category: str) -> int:
    letter = str((model.get("tiers") or {}).get(category) or "")[:1]
    return _TIERS.index(letter) if letter and letter in _TIERS else len(_TIERS)


def _current(model: dict[str, Any] | None) -> bool:
    return model is not None and not model.get("superseded_by") and not model.get("retires_on")


def _price(model: dict[str, Any]) -> float:
    """What a call mostly costs: it sends the whole catalog and gets back a
    short answer, so the input price decides."""
    usd = model.get("input_price_per_1m")
    return float(usd) if isinstance(usd, (int, float)) else float("inf")


def ranked(
    providers: Iterable[str],
    *,
    job: Job = "recommend",
    jurisdictions: set[str] | None = None,
) -> list[Engine]:
    """The engines ``providers`` offer for ``job``, best first (module
    docstring). Empty when none of them has one (an aggregator or a local
    server whose models the caller must name)."""
    catalog = _cost._load_catalog()
    models = {str(m["id"]): m for m in catalog.get("models", [])}
    methods = {str(m["id"]): m for m in catalog.get("access_methods", [])}
    defaults = set((_registry().get("visitor_defaults") or {}).values())
    found: list[tuple[tuple[float, ...], Engine]] = []
    for provider in dict.fromkeys(providers):
        method = methods.get(API_METHODS.get(provider, ""), {})
        outside = jurisdictions is not None and (
            str(method.get("provider_jurisdiction", "us")).lower() not in jurisdictions
        )
        tested = False
        for entry in _registry().get("engines", []):
            rec = _records().get(entry.get("hint"))
            if entry.get("provider") != provider or not isinstance(rec, dict):
                continue
            if pass_share(rec) < PASS_SHARE:
                continue
            tested = True
            model = models.get(str(entry.get("catalog_id")))
            choice: tuple[float, float] = (
                (_tier(model or {}, "planning"), 0.0)
                if job == "roadmap"
                else (entry["hint"] not in defaults, -pass_share(rec))
            )
            found.append(
                (
                    (outside, 0, not _current(model), *choice, call_cost(rec)),
                    Engine(
                        provider=provider,
                        model=str(entry["model"]),
                        name=str((model or {}).get("name") or entry["model"]),
                        thinking_budget=entry.get("thinking_budget"),
                        temperature=entry.get("temperature"),
                        tested=True,
                    ),
                )
            )
        if tested or provider not in _CATALOG_ID_PREFIX:
            continue
        for model_id in method.get("supports_models") or []:
            model = models.get(str(model_id))
            if model is None or not _current(model):
                continue
            found.append(
                (
                    (
                        outside,
                        1,
                        0,
                        _tier(model, "planning"),
                        _tier(model, "knowledge"),
                        _price(model),
                    ),
                    Engine(
                        provider=provider,
                        model=_CATALOG_ID_PREFIX[provider] + str(model_id),
                        name=str(model.get("name") or model_id),
                    ),
                )
            )
    return [engine for _, engine in sorted(found, key=lambda row: row[0])]


def resolve(
    provider: str, model: str | None, thinking_budget: int | None, temperature: float | None
) -> tuple[str, int | None, float | None]:
    """The model and settings an adapter sends. A named model runs with what
    the caller passed; with none, the provider's first engine runs at the
    settings it was tested at, unless the caller set its own."""
    if model:
        return model, thinking_budget, temperature
    engine = next(iter(ranked([provider])), None)
    if engine is None:
        raise ProviderCallError(
            f"Provider {provider!r} has no default model: pass --model or set {MODEL_ENV}."
        )
    return (
        engine.model,
        engine.thinking_budget if thinking_budget is None else thinking_budget,
        engine.temperature if temperature is None else temperature,
    )
