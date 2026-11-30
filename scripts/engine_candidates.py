#!/usr/bin/env python3
"""Keep the /recommend engine registry in step with the catalog.

The engines are the models that read a task and write the three picks
(service/app/engines.json). This reads docs/catalog.json, the registry and
docs/engine-eval.json, and calls no model and needs no key, so it can run daily
for free. It reports three things:

Candidates. A catalog model one of roadmodel's operator providers serves on
its own API (OPERATOR_PROVIDERS), current (no successor and no leave date),
with no engine yet, that is either affordable (cost tier low or medium) or the
current successor of a model an engine bills as (so a premium engine is
followed by its own successor). --write adds each one from its provider's
template (TEMPLATES) with ``menu`` null. Nobody can run an engine until
scripts/eval_recommend_engines.py passes it (service/app/engines.py
load_evaluated, web/lib/recommend-engines.ts isEvaluated), and that eval also
proves the provider id this derives (api_model).

Stale engines. An engine whose model leaves the catalog (it has a leave date,
or is already gone). Once the catalog drops it, every catalog refresh fails
service/tests/test_engines.py, so it must leave the registry first. --write
removes it. Where the default, the fallback chain or visitor_defaults names
it, --write first puts in its provider's cheapest evaluated current engine
(replacement), and refuses when that provider has none. A superseded engine
that stays in the catalog is listed, not removed: it must already be off the
menu (test_menu_engines_are_current_catalog_models).

Promotion. Which evaluated engines the menu offers, and to whom; the default;
the fallback chain; and each provider's visitor default, by rule from
docs/engine-eval.json (promotions). An engine is eligible when its model is
current, its provider is an operator provider and its eval record passes (at
least PASS_SHARE of the probes). Every cost below is per engine call
(call_cost), since the service meters a ladder call plus its classification
votes and the package route the ladder call alone.
- Menu: an eligible engine at most INVITED_MAX_USD a call is open to the invite
  list ("invited"), a dearer one to the operator ("founder"); any other engine
  is off the menu (null), a superseded one included.
- Default: the cheapest invited engine that passed every probe.
- Visitor default: each provider's cheapest eligible engine.
- Fallback chain: the default, then every other provider's visitor default,
  the one that passed the larger share of the probes first, then the cheaper.
An incumbent keeps its place while it is eligible and no more than HYSTERESIS
times the cheapest, so a re-run eval's noise never flips a choice back and
forth.

    python scripts/engine_candidates.py            # markdown report
    python scripts/engine_candidates.py --json     # the findings as JSON
    python scripts/engine_candidates.py --write    # apply them to the registry
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
CATALOG = REPO / "docs" / "catalog.json"
REGISTRY = REPO / "service" / "app" / "engines.json"
EVAL = REPO / "docs" / "engine-eval.json"

# The providers whose engines run on roadmodel's own keys, each with the
# catalog access method that is its pay-per-token API. OpenRouter carries
# visitors' keys only (visitor_defaults), so it is not one.
OPERATOR_PROVIDERS: dict[str, str] = {
    "openai": "openai-api",
    "google": "google-api",
    "anthropic": "anthropic-api",
}
AFFORDABLE_TIERS = frozenset({"low", "medium"})

# A new engine's settings, per provider, copied from the evaluated engines of
# that provider: reasoning at its floor, output caps with room for reasoning,
# temperature only where the model is known to take it (Gemini). Claude's caps
# are the Sonnet and Opus engines'; Anthropic's newer models reject temperature.
TEMPLATES: dict[str, dict[str, Any]] = {
    "openai": {
        "thinking_budget": 0,
        "max_output_tokens": 2048,
        "ladder_max_output_tokens": 6144,
        "temperature": None,
    },
    "google": {
        "thinking_budget": 0,
        "max_output_tokens": 2048,
        "ladder_max_output_tokens": 6144,
        "temperature": 0.0,
    },
    "anthropic": {
        "thinking_budget": 0,
        "max_output_tokens": 4096,
        "ladder_max_output_tokens": 8192,
        "temperature": None,
    },
}
PASS_SHARE = 0.9  # service/app/engines.py PASS_SHARE
INVITED_MAX_USD = 0.025
HYSTERESIS = 1.25
# The service meters one ladder call plus CLASSIFICATION_VOTES short
# classification calls on the same cached prompt (service/app/recommend.py,
# since #1000 on 2026-10-07); the package route meters the ladder call alone.
VOTE_CALLS = 2
VOTES_SINCE = "2026-10-07"


def api_model(provider: str, catalog_id: str) -> str | None:
    """The provider's own id for a catalog model. OpenAI and Google use the
    catalog's id; Claude's ids read claude-<family>-<major>[-<minor>]
    (src/roadmodel/providers/anthropic.py), so claude-4.5-haiku is
    claude-haiku-4-5 and claude-fable-5.2 is claude-fable-5-2. None when the id
    does not read that way."""
    if provider != "anthropic":
        return catalog_id
    words = re.findall(r"[a-z]+", catalog_id.removeprefix("claude-"))
    numbers = re.findall(r"\d+", catalog_id)
    if len(words) != 1 or not 1 <= len(numbers) <= 2:
        return None
    return "claude-" + "-".join([words[0], *numbers])


def _models(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(m["id"]): m for m in catalog.get("models", []) if isinstance(m, dict)}


def _served(catalog: dict[str, Any], provider: str) -> set[str]:
    method = OPERATOR_PROVIDERS.get(provider)
    for m in catalog.get("access_methods", []):
        if isinstance(m, dict) and m.get("id") == method:
            return {str(x) for x in m.get("supports_models") or []}
    return set()


def _current(model: dict[str, Any] | None) -> bool:
    return model is not None and not model.get("superseded_by") and not model.get("retires_on")


def _leaves(model: dict[str, Any] | None) -> str | None:
    """Why a model's engine must leave the registry, or None."""
    if model is None:
        return "not in the catalog"
    if model.get("retires_on"):
        return f"leaves the catalog on {model['retires_on']}"
    return None


def _successor(models: dict[str, dict[str, Any]], catalog_id: str) -> str | None:
    """The current model at the end of a model's successor chain, or None."""
    seen = {catalog_id}
    nxt = (models.get(catalog_id) or {}).get("superseded_by")
    while isinstance(nxt, str) and nxt not in seen:
        if _current(models.get(nxt)):
            return nxt
        seen.add(nxt)
        nxt = (models.get(nxt) or {}).get("superseded_by")
    return None


def _share(rec: Any) -> float:
    """The share of the probes an eval record passed (0 for none)."""
    if not isinstance(rec, dict):
        return 0.0
    probes, passed = rec.get("probes"), rec.get("passed")
    if isinstance(probes, int) and isinstance(passed, int) and probes > 0:
        return passed / probes
    return 0.0


def call_cost(rec: dict[str, Any]) -> float:
    """An eval record's measured cost per engine call (inf if none): a
    service-route record since the votes began metered 1 + VOTE_CALLS calls."""
    cost = rec.get("mean_cost_usd")
    if not isinstance(cost, (int, float)) or isinstance(cost, bool):
        return float("inf")
    votes = rec.get("via") == "service" and str(rec.get("evaluated_on", "")) >= VOTES_SINCE
    return float(cost) / (1 + VOTE_CALLS if votes else 1)


def _evaluated(evals: dict[str, Any]) -> dict[str, float]:
    """Passing hint -> its measured cost per engine call (inf if none)."""
    return {
        str(hint): call_cost(rec)
        for hint, rec in (evals.get("engines") or {}).items()
        if _share(rec) >= PASS_SHARE
    }


def candidates(catalog: dict[str, Any], registry: dict[str, Any]) -> list[dict[str, Any]]:
    """The engines --write would add, as registry entries plus a ``reason``."""
    models = _models(catalog)
    engines = registry.get("engines", [])
    have = {(e["provider"], e["catalog_id"]) for e in engines}
    hints = {e["hint"] for e in engines}
    successors: dict[str, str] = {}
    for e in engines:
        nxt = _successor(models, e["catalog_id"])
        if nxt is not None:
            successors.setdefault(nxt, models[e["catalog_id"]].get("name") or e["catalog_id"])
    out: list[dict[str, Any]] = []
    for provider in OPERATOR_PROVIDERS:
        for cid in sorted(_served(catalog, provider)):
            model = models.get(cid)
            if model is None or not _current(model) or (provider, cid) in have:
                continue
            if cid in successors:
                reason = f"successor of {successors[cid]}"
            elif model.get("tier_cost") in AFFORDABLE_TIERS:
                reason = f"current {model['tier_cost']}-cost model"
            else:
                continue
            api = api_model(provider, cid)
            if api is None or f"{provider}-{api}" in hints:
                continue
            out.append(
                {
                    "hint": f"{provider}-{api}",
                    "catalog_id": cid,
                    "provider": provider,
                    "model": api,
                    **TEMPLATES[provider],
                    "menu": None,
                    "reason": reason,
                }
            )
    return out


def stale(
    catalog: dict[str, Any], registry: dict[str, Any], evals: dict[str, Any]
) -> list[dict[str, Any]]:
    """Engines whose model leaves the catalog or has a successor, each with
    where the registry points at it and, for one that must leave, its
    replacement there."""
    models = _models(catalog)
    passing = _evaluated(evals)
    leaving: set[str] = set()
    rows: list[dict[str, Any]] = []
    for e in registry.get("engines", []):
        model = models.get(e["catalog_id"])
        why = _leaves(model)
        if why is not None:
            leaving.add(e["hint"])
        elif model is not None and model.get("superseded_by"):
            why = f"superseded by {model['superseded_by']}"
        else:
            continue
        refs = []
        if registry.get("default") == e["hint"]:
            refs.append("default")
        if e["hint"] in registry.get("fallback_chain", []):
            refs.append("fallback_chain")
        refs += [
            f"visitor_defaults.{p}"
            for p, h in (registry.get("visitor_defaults") or {}).items()
            if h == e["hint"]
        ]
        rows.append({"hint": e["hint"], "provider": e["provider"], "why": why, "refs": refs})
    for row in rows:
        row["leaves"] = row["hint"] in leaving
        row["replacement"] = None
        if row["leaves"] and row["refs"]:
            options = [
                (passing[e["hint"]], e["hint"])
                for e in registry.get("engines", [])
                if e["provider"] == row["provider"]
                and e["hint"] in passing
                and e["hint"] not in leaving
                and _current(models.get(e["catalog_id"]))
            ]
            row["replacement"] = min(options)[1] if options else None
    return rows


def apply(
    registry: dict[str, Any], adds: list[dict[str, Any]], old: list[dict[str, Any]], day: str
) -> dict[str, Any]:
    """The registry with the candidates added and the leaving engines removed,
    every reference to one moved to its replacement first."""
    out: dict[str, Any] = json.loads(json.dumps(registry))
    for row in old:
        if not row["leaves"]:
            continue
        if row["refs"] and row["replacement"] is None:
            raise SystemExit(
                f"{row['hint']} {row['why']} and the registry names it ({', '.join(row['refs'])}), "
                f"but no other {row['provider']} engine is current and evaluated to replace it"
            )
        new = row["replacement"]
        if out.get("default") == row["hint"]:
            out["default"] = new
        out["fallback_chain"] = [
            new if h == row["hint"] else h for h in out.get("fallback_chain", [])
        ]
        for p, h in (out.get("visitor_defaults") or {}).items():
            if h == row["hint"]:
                out["visitor_defaults"][p] = new
        out["engines"] = [e for e in out["engines"] if e["hint"] != row["hint"]]
    for add in adds:
        entry = {k: v for k, v in add.items() if k != "reason"}
        entry["notes"] = (
            f"Added {day} by scripts/engine_candidates.py ({add['reason']}). Off the menu "
            "until scripts/eval_recommend_engines.py passes it."
        )
        out["engines"].append(entry)
    return out


def promotions(
    catalog: dict[str, Any], registry: dict[str, Any], evals: dict[str, Any]
) -> dict[str, Any]:
    """The menu, default, fallback chain and visitor defaults the rules give
    (module docstring, Promotion), with ``changes``: what differs from
    ``registry``, one line each, and ``blocked``: a choice the rules could not
    make, which keeps its current value."""
    models = _models(catalog)
    records = evals.get("engines") or {}
    engines = {
        e["hint"]: e for e in registry.get("engines", []) if e["provider"] in OPERATOR_PROVIDERS
    }
    eligible = [
        h
        for h, e in engines.items()
        if _current(models.get(e["catalog_id"])) and _share(records.get(h)) >= PASS_SHARE
    ]

    def rank(h: str) -> tuple[float, float, str]:
        p50 = records[h].get("p50_latency_s")
        return (
            call_cost(records[h]),
            float(p50) if isinstance(p50, (int, float)) else float("inf"),
            h,
        )

    def keep_or_cheapest(incumbent: str | None, pool: list[str]) -> str:
        best = min(pool, key=rank)
        if incumbent in pool and call_cost(records[incumbent]) <= HYSTERESIS * call_cost(
            records[best]
        ):
            return incumbent
        return best

    menu: dict[str, str | None] = {
        h: ("invited" if call_cost(records[h]) <= INVITED_MAX_USD else "founder")
        if h in eligible
        else None
        for h in engines
    }
    blocked: list[str] = []
    full = [h for h in eligible if menu[h] == "invited" and _share(records[h]) == 1.0]
    default = registry.get("default")
    if full:
        default = keep_or_cheapest(default, full)
    else:
        blocked.append("default: no invited engine passed every probe")
    visitor = dict(registry.get("visitor_defaults") or {})
    for provider in OPERATOR_PROVIDERS:
        pool = [h for h in eligible if engines[h]["provider"] == provider]
        if pool:
            visitor[provider] = keep_or_cheapest(visitor.get(provider), pool)
        else:
            blocked.append(f"visitor_defaults.{provider}: no eligible {provider} engine")
    lead = (engines.get(default) or {}).get("provider")
    others = [visitor[p] for p in OPERATOR_PROVIDERS if p != lead and visitor.get(p) in eligible]
    others.sort(key=lambda h: (-_share(records[h]), call_cost(records[h]), h))
    chain = [default, *others]

    changes: list[str] = []
    for e in registry.get("engines", []):
        h = e["hint"]
        if h in menu and e.get("menu") != menu[h]:
            changes.append(f"`{h}`: menu {e.get('menu') or 'off'} → {menu[h] or 'off'}")
    if default != registry.get("default"):
        changes.append(f"default: `{registry.get('default')}` → `{default}`")
    if chain != list(registry.get("fallback_chain", [])):
        was = ", ".join(f"`{h}`" for h in registry.get("fallback_chain", []))
        changes.append(f"fallback_chain: {was} → " + ", ".join(f"`{h}`" for h in chain))
    for p, h in visitor.items():
        if (registry.get("visitor_defaults") or {}).get(p) != h:
            changes.append(f"visitor_defaults.{p}: `{registry['visitor_defaults'].get(p)}` → `{h}`")
    return {
        "menu": menu,
        "default": default,
        "fallback_chain": chain,
        "visitor_defaults": visitor,
        "changes": changes,
        "blocked": blocked,
    }


def apply_promotions(registry: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    """The registry with :func:`promotions`' choices in place."""
    out: dict[str, Any] = json.loads(json.dumps(registry))
    for e in out["engines"]:
        if e["hint"] in target["menu"]:
            e["menu"] = target["menu"][e["hint"]]
    out["default"] = target["default"]
    out["fallback_chain"] = target["fallback_chain"]
    out["visitor_defaults"] = target["visitor_defaults"]
    return out


def report(
    adds: list[dict[str, Any]],
    old: list[dict[str, Any]],
    promoted: dict[str, Any] | None = None,
) -> str:
    lines = ["## Recommender engine registry", ""]
    changes = (promoted or {}).get("changes") or []
    blocked = (promoted or {}).get("blocked") or []
    if not adds and not old and not changes and not blocked:
        return "\n".join([*lines, "In step: no candidates, no stale engines, no promotions.", ""])
    if adds:
        lines += [
            f"**{len(adds)} candidate(s)** to add, off the menu until evaluated:",
            "",
            "| Engine | Provider id | Why |",
            "|---|---|---|",
            *(f"| `{a['hint']}` | `{a['model']}` | {a['reason']} |" for a in adds),
            "",
        ]
    if old:
        lines += [
            f"**{len(old)} stale engine(s):**",
            "",
            "| Engine | Why | Named by | Action |",
            "|---|---|---|---|",
        ]
        for row in old:
            if not row["leaves"]:
                action = "listed only (stays runnable, off the menu)"
            elif row["refs"] and row["replacement"] is None:
                action = "**blocked: no current evaluated engine of this provider**"
            elif row["refs"]:
                action = f"replace with `{row['replacement']}`, then remove"
            else:
                action = "remove"
            refs = ", ".join(row["refs"]) or "—"
            lines.append(f"| `{row['hint']}` | {row['why']} | {refs} | {action} |")
        lines.append("")
    if changes:
        lines += [f"**{len(changes)} promotion(s)** by rule:", "", *(f"- {c}" for c in changes), ""]
    if blocked:
        lines += ["**Kept as they are:**", "", *(f"- {b}" for b in blocked), ""]
    return "\n".join(lines)


def _load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: not a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="print the findings as JSON")
    mode.add_argument("--write", action="store_true", help="apply them to the registry")
    args = parser.parse_args(argv)

    catalog, registry, evals = _load(CATALOG), _load(REGISTRY), _load(EVAL)
    adds, old = candidates(catalog, registry), stale(catalog, registry, evals)
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    try:
        staged = apply(registry, adds, old, day)
    except SystemExit:
        if args.write:
            raise
        staged = registry  # the report names the blocked engine
    promoted = promotions(catalog, staged, evals)
    if args.json:
        print(
            json.dumps(
                {
                    "candidates": adds,
                    "stale": old,
                    "promotions": promoted["changes"],
                    "blocked": promoted["blocked"],
                },
                indent=2,
            )
        )
    elif args.write:
        updated = apply_promotions(staged, promoted)
        if updated != registry:
            REGISTRY.write_text(
                json.dumps(updated, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
            )
            print(f"Wrote {REGISTRY.relative_to(REPO)}")
        else:
            print("No changes.")
    else:
        print(report(adds, old, promoted))
    return 0


if __name__ == "__main__":
    sys.exit(main())
