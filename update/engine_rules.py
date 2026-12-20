"""The rules that keep the /recommend engine registry in step, and the check
that admits a registry change only when the rules made it.

The engines are the models that read a task and write the three picks
(service/app/engines.json). The rules read docs/catalog.json, the registry and
docs/engine-eval.json; they call no model and need no key.
scripts/engine_candidates.py applies them (daily, and inside the catalog and
benchmark refreshes), and this module's :func:`check` is how the refresh
boundary (update/automation_integrity.py, scripts/security_catalog.py) admits
the result without review. It is a validator file: a change to a rule here
needs a baseline admission, as a change to update/lifecycle_rules.py does.

Candidates. A catalog model one of roadmodel's operator providers serves on
its own API (OPERATOR_PROVIDERS), current (no successor and no leave date),
with no engine yet, that is either affordable (cost tier low or medium) or the
current successor of a model an engine bills as (so a premium engine is
followed by its own successor). Each is added from its provider's template
(TEMPLATES) with ``menu`` null. Nobody can run an engine until
scripts/eval_recommend_engines.py passes it (service/app/engines.py
load_evaluated, web/lib/recommend-engines.ts isEvaluated), and that eval also
proves the provider id this derives (api_model).

Stale engines. An engine whose model leaves the catalog (it has a leave date,
or is already gone) is removed: once the catalog drops it, every refresh fails
service/tests/test_engines.py. Where the default, the fallback chain or
visitor_defaults names it, its provider's cheapest evaluated current engine
takes its place first (replacement). With no replacement it stays, off the
menu and still runnable until it leaves, and the daily issue asks for an eval.
A superseded engine that stays in the catalog stays too, off the menu.

Promotion. Which evaluated engines the menu offers, and to whom; the default;
the fallback chain; and each provider's visitor default, from
docs/engine-eval.json. An engine is eligible when its model is current, its
provider is an operator provider and its eval record passes (at least
PASS_SHARE of the probes). Every cost below is per engine call (call_cost),
since the service meters a ladder call plus its classification votes and the
package route the ladder call alone.
- Menu: an eligible engine at most INVITED_MAX_USD a call is open to the invite
  list ("invited"), a dearer one to the operator ("founder"); any other engine
  is off the menu (null), a superseded one included.
- Default: the cheapest invited engine that passed every probe and reads tasks
  well enough (Accuracy).
- Visitor default: each provider's cheapest eligible engine, less any whose
  accuracy is known to fall short.
- Fallback chain: the default, then every other provider's visitor default,
  the one that passed the larger share of the probes first, then the cheaper.
An incumbent keeps its place while it is eligible and no more than HYSTERESIS
times the cheapest, so a re-run eval's noise never flips a choice back and
forth.

Accuracy. The probes above show that an engine answers in full, not that it
read the task correctly. So an engine takes the default only with a score on
scripts/accuracy_questions.json (the ``accuracy`` records of the eval file,
written by scripts/eval_engine_accuracy.py): at least ACCURACY_FLOOR of 100,
and no more than ACCURACY_MARGIN points behind the engine it replaces. The
floor stops small losses adding up over several moves. An engine about to
become the default with no score, or a default with none to compare against, is
``accuracy_wanted``: the daily run asks it the questions, and until then the
default stays. An engine that leaves the catalog is replaced whatever the
scores, by one not known to fall short where there is one.

The check admits a change from a base registry to a head registry, given the
head's catalog and evals, when every difference is one the rules make, along
any sequence of daily runs: an added engine is exactly a template entry for a
catalog model; a removed one's model leaves the catalog; a kept one changes
nothing but its menu; a changed menu, default or visitor default is one the
rules allow now; and a changed chain is the one the head's default and visitor
defaults give. It never asks that the head be fully in step: a catalog refresh
that makes the registry behind must still merge, so the next run can catch up.

The engine eval (docs/engine-eval.json and its copy beside the registry) is
data too, written by scripts/eval_recommend_engines.py --auto and
scripts/eval_engine_accuracy.py in the daily run: :func:`check_evals` admits a
new record of either kind, typed figures only, for an operator engine that had
none, and nothing else. A re-test of an engine that already has
a record changes what the menu shows, so it still needs review.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

REGISTRY = "service/app/engines.json"
EVAL = "docs/engine-eval.json"
# The copy the service reads beside its registry (it deploys from service/).
EVAL_MIRROR = "service/app/engine-eval.json"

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
# In points of 100 questions (module docstring, Accuracy).
ACCURACY_FLOOR = 80
ACCURACY_MARGIN = 5
# The service meters one ladder call plus CLASSIFICATION_VOTES short
# classification calls on the same cached prompt (service/app/recommend.py,
# since #1000 on 2026-10-07); the package route meters the ladder call alone.
VOTE_CALLS = 2
VOTES_SINCE = "2026-10-07"

MENUS = (None, "invited", "founder")
ENTRY_KEYS = frozenset(
    {"hint", "catalog_id", "provider", "model", "menu", "notes", *TEMPLATES["openai"]}
)
CHOICES = ("default", "fallback_chain", "visitor_defaults")
MANAGED = frozenset({"engines", *CHOICES})
CATALOG_ID = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
NOTE = re.compile(
    r"Added \d{4}-\d{2}-\d{2} by scripts/engine_candidates\.py "
    r"\((?:successor of [a-z0-9][a-z0-9.-]{0,63}|current (?:low|medium)-cost model)\)\. "
    r"Off the menu until scripts/eval_recommend_engines\.py passes it\."
)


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
    if (
        isinstance(probes, int)
        and isinstance(passed, int)
        and not isinstance(probes, bool)
        and not isinstance(passed, bool)
        and probes > 0
    ):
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


def _records(evals: dict[str, Any]) -> dict[str, Any]:
    records = evals.get("engines") or {}
    if not isinstance(records, dict):
        raise ValueError("engine_eval_records")
    return records


def _scores(evals: dict[str, Any]) -> dict[str, float]:
    """Hint -> its accuracy score: the points of 100 it read correctly."""
    records = evals.get("accuracy") or {}
    if not isinstance(records, dict):
        raise ValueError("engine_accuracy_records")
    out: dict[str, float] = {}
    for hint, rec in records.items():
        if not isinstance(rec, dict):
            continue
        asked, right = rec.get("questions"), rec.get("right")
        if isinstance(asked, int) and isinstance(right, int) and 0 <= right <= asked and asked:
            out[str(hint)] = round(100 * right / asked, 2)
    return out


def _misreads(scores: dict[str, float], hint: str, incumbent: Any) -> bool:
    """Whether an engine's score keeps it out of ``incumbent``'s place (or, for
    the incumbent itself, fails the floor). An engine with no score passes
    here: :func:`promotions` decides who must have one."""
    score = scores.get(hint)
    if score is None:
        return False
    was = scores.get(incumbent) if incumbent != hint else None
    return score < ACCURACY_FLOOR or (was is not None and score < was - ACCURACY_MARGIN)


def _evaluated(evals: dict[str, Any]) -> dict[str, float]:
    """Passing hint -> its measured cost per engine call (inf if none)."""
    return {
        str(hint): call_cost(rec)
        for hint, rec in _records(evals).items()
        if _share(rec) >= PASS_SHARE
    }


def _eligible(
    engines: dict[str, dict[str, Any]],
    models: dict[str, dict[str, Any]],
    records: dict[str, Any],
) -> list[str]:
    """The operator engines whose model is current and whose eval passes."""
    return [
        h
        for h, e in engines.items()
        if e.get("provider") in OPERATOR_PROVIDERS
        and _current(models.get(str(e.get("catalog_id"))))
        and _share(records.get(h)) >= PASS_SHARE
    ]


def _chain(
    default: Any,
    visitor: dict[str, Any],
    engines: dict[str, dict[str, Any]],
    records: dict[str, Any],
    eligible: list[str],
) -> list[Any]:
    """The default, then every other operator provider's eligible visitor
    default, the larger pass share first, then the cheaper."""
    lead = (engines.get(default) or {}).get("provider")
    others = [visitor[p] for p in OPERATOR_PROVIDERS if p != lead and visitor.get(p) in eligible]
    others.sort(key=lambda h: (-_share(records[h]), call_cost(records[h]), h))
    return [default, *others]


def candidates(catalog: dict[str, Any], registry: dict[str, Any]) -> list[dict[str, Any]]:
    """The engines the rules add, as registry entries plus a ``reason``."""
    models = _models(catalog)
    engines = registry.get("engines", [])
    have = {(e["provider"], e["catalog_id"]) for e in engines}
    hints = {e["hint"] for e in engines}
    successors: dict[str, str] = {}
    for e in engines:
        nxt = _successor(models, e["catalog_id"])
        if nxt is not None:
            successors.setdefault(nxt, e["catalog_id"])
    out: list[dict[str, Any]] = []
    for provider in OPERATOR_PROVIDERS:
        for cid in sorted(_served(catalog, provider)):
            model = models.get(cid)
            if model is None or not _current(model) or (provider, cid) in have:
                continue
            if CATALOG_ID.fullmatch(cid) is None:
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
    passing, scores = _evaluated(evals), _scores(evals)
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
                (_misreads(scores, e["hint"], row["hint"]), passing[e["hint"]], e["hint"])
                for e in registry.get("engines", [])
                if e["provider"] == row["provider"]
                and e["hint"] in passing
                and e["hint"] not in leaving
                and _current(models.get(e["catalog_id"]))
            ]
            row["replacement"] = min(options)[2] if options else None
    return rows


def apply(
    registry: dict[str, Any], adds: list[dict[str, Any]], old: list[dict[str, Any]], day: str
) -> dict[str, Any]:
    """The registry with the candidates added and the leaving engines removed,
    every reference to one moved to its replacement first. A leaving engine the
    registry names with no replacement stays (``blocked`` in :func:`stale`'s
    row): it keeps running until it leaves, and promotion takes it off the menu."""
    out: dict[str, Any] = json.loads(json.dumps(registry))
    for row in old:
        if not row["leaves"]:
            continue
        if row["refs"] and row["replacement"] is None:
            continue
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


def blocked_stale(old: list[dict[str, Any]]) -> list[str]:
    """One line per leaving engine the registry names with no replacement."""
    return [
        f"`{row['hint']}` {row['why']}, and the registry names it ({', '.join(row['refs'])}), "
        f"but no other {row['provider']} engine is current and evaluated to replace it"
        for row in old
        if row["leaves"] and row["refs"] and row["replacement"] is None
    ]


def promotions(
    catalog: dict[str, Any], registry: dict[str, Any], evals: dict[str, Any]
) -> dict[str, Any]:
    """The menu, default, fallback chain and visitor defaults the rules give
    (module docstring, Promotion), with ``changes``: what differs from
    ``registry``, one line each; ``blocked``: a choice the rules could not
    make, which keeps its current value; ``accuracy_wanted``: the engines the
    default waits on an accuracy score for; and ``held``: the cheaper engines
    their score keeps from the default."""
    models = _models(catalog)
    records, scores = _records(evals), _scores(evals)
    engines = {
        e["hint"]: e for e in registry.get("engines", []) if e["provider"] in OPERATOR_PROVIDERS
    }
    eligible = _eligible(engines, models, records)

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

    wanted: list[str] = []

    def choose(incumbent: Any, pool: list[str]) -> str | None:
        """The rules' pick among the engines that read well enough, or None.
        One still waiting on its score takes nobody's place."""
        readers = [
            h
            for h in pool
            if not _misreads(scores, h, incumbent) and (h == incumbent or h not in wanted)
        ]
        return keep_or_cheapest(incumbent, readers) if readers else None

    menu: dict[str, str | None] = {
        h: ("invited" if call_cost(records[h]) <= INVITED_MAX_USD else "founder")
        if h in eligible
        else None
        for h in engines
    }
    blocked: list[str] = []
    full = [h for h in eligible if menu[h] == "invited" and _share(records[h]) == 1.0]
    default = registry.get("default")
    best = choose(default, full)
    if best is not None:
        wanted = [h for h in dict.fromkeys((default, best)) if h in full and h not in scores]
        if not wanted:
            default = best
    elif full:
        blocked.append("default: every invited engine that passed every probe misreads tasks")
    else:
        blocked.append("default: no invited engine passed every probe")
    held = [
        f"`{h}` read {scores[h]:g} of 100 tasks correctly"
        + (f", the default `{default}` {scores[default]:g}" if default in scores else "")
        for h in full
        if h != default
        and _misreads(scores, h, default)
        and (default not in records or call_cost(records[h]) < call_cost(records[default]))
    ]
    visitor = dict(registry.get("visitor_defaults") or {})
    for provider in OPERATOR_PROVIDERS:
        pool = [h for h in eligible if engines[h]["provider"] == provider]
        mine = choose(visitor.get(provider), pool)
        if mine is not None:
            visitor[provider] = mine
        elif any(_misreads(scores, h, visitor.get(provider)) for h in pool):
            blocked.append(f"visitor_defaults.{provider}: no {provider} engine reads tasks well")
        elif not pool:
            blocked.append(f"visitor_defaults.{provider}: no eligible {provider} engine")
    chain = _chain(default, visitor, engines, records, eligible)

    changes: list[str] = []
    for e in registry.get("engines", []):
        h = e["hint"]
        if h in menu and e.get("menu") != menu[h]:
            changes.append(f"`{h}`: menu {e.get('menu') or 'off'} → {menu[h] or 'off'}")
    if default != registry.get("default"):
        read = ""
        if default in scores:
            was = scores.get(str(registry.get("default")))
            read = f" (read {scores[default]:g} of 100 tasks correctly"
            read += f", was {was:g})" if was is not None else ")"
        changes.append(f"default: `{registry.get('default')}` → `{default}`{read}")
    if chain != list(registry.get("fallback_chain", [])):
        before = ", ".join(f"`{h}`" for h in registry.get("fallback_chain", []))
        changes.append(f"fallback_chain: {before} → " + ", ".join(f"`{h}`" for h in chain))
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
        "accuracy_wanted": wanted,
        "held": held,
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


def step(
    catalog: dict[str, Any], registry: dict[str, Any], evals: dict[str, Any], day: str
) -> dict[str, Any]:
    """One run of every rule: the candidates, the stale engines, the promotion
    and the ``registry`` they give."""
    adds, old = candidates(catalog, registry), stale(catalog, registry, evals)
    staged = apply(registry, adds, old, day)
    promoted = promotions(catalog, staged, evals)
    return {
        "candidates": adds,
        "stale": old,
        "promotions": promoted,
        "blocked": blocked_stale(old) + promoted["blocked"],
        "registry": apply_promotions(staged, promoted),
    }


# --- The check ---------------------------------------------------------------


def _entries(registry: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(registry, dict) or not isinstance(registry.get("engines"), list):
        raise ValueError("engine_registry_shape")
    out: dict[str, dict[str, Any]] = {}
    for e in registry["engines"]:
        if (
            not isinstance(e, dict)
            or not all(isinstance(e.get(k), str) for k in ("hint", "provider", "catalog_id"))
            or e["hint"] in out
        ):
            raise ValueError("engine_registry_entries")
        out[e["hint"]] = e
    return out


def _same(value: Any, want: Any) -> bool:
    """Equal and of the same JSON type, so false never passes for 0."""
    return type(value) is type(want) and value == want


def _check_added(e: dict[str, Any], models: dict[str, dict[str, Any]]) -> None:
    provider, cid = e.get("provider"), e.get("catalog_id")
    if (
        set(e) != ENTRY_KEYS
        or provider not in OPERATOR_PROVIDERS
        or not isinstance(cid, str)
        or CATALOG_ID.fullmatch(cid) is None
        or cid not in models
    ):
        raise ValueError("engine_registry_added_identity")
    api = api_model(provider, cid)
    if api is None or e["model"] != api or e["hint"] != f"{provider}-{api}":
        raise ValueError("engine_registry_added_identity")
    if not all(_same(e[k], v) for k, v in TEMPLATES[provider].items()):
        raise ValueError("engine_registry_added_settings")
    if not isinstance(e["notes"], str) or NOTE.fullmatch(e["notes"]) is None:
        raise ValueError("engine_registry_added_notes")


def _check_menu(e: dict[str, Any], eligible: list[str], records: dict[str, Any]) -> None:
    menu = e.get("menu")
    if menu not in MENUS:
        raise ValueError("engine_registry_menu")
    if menu is None:
        return
    if e["hint"] not in eligible:
        raise ValueError("engine_registry_menu_ineligible")
    if menu == "invited" and call_cost(records[e["hint"]]) > INVITED_MAX_USD:
        raise ValueError("engine_registry_menu_cost")


def check(base: Any, head: Any, catalog: dict[str, Any], evals: dict[str, Any]) -> None:
    """Raise ValueError unless every difference from ``base`` to ``head`` is
    one the rules make (module docstring), judged by the head's catalog and
    evals."""
    old, new = _entries(base), _entries(head)
    if set(base) != set(head) or not MANAGED <= set(head):
        raise ValueError("engine_registry_keys")
    if any(base[k] != head[k] for k in set(base) - MANAGED):
        raise ValueError("engine_registry_unmanaged_field")
    models = _models(catalog)
    records, scores = _records(evals), _scores(evals)
    operator = {h: e for h, e in new.items() if e.get("provider") in OPERATOR_PROVIDERS}
    eligible = _eligible(operator, models, records)

    for hint in old.keys() - new.keys():
        if _leaves(models.get(str(old[hint]["catalog_id"]))) is None:
            raise ValueError("engine_registry_removal")
    for hint, e in new.items():
        before = old.get(hint)
        if before is None:
            _check_added(e, models)
        elif {k: v for k, v in e.items() if k != "menu"} != {
            k: v for k, v in before.items() if k != "menu"
        }:
            raise ValueError("engine_registry_settings")
        if e.get("menu") != (before or {}).get("menu"):
            _check_menu(e, eligible, records)

    default, chain, visitor = (head.get(k) for k in CHOICES)
    was = base.get("visitor_defaults")
    if (
        not isinstance(default, str)
        or not isinstance(chain, list)
        or not isinstance(visitor, dict)
        or not all(isinstance(h, str) for h in [*chain, *visitor.values()])
        or not isinstance(was, dict)
        or not set(was) <= set(visitor) <= set(was) | set(OPERATOR_PROVIDERS)
    ):
        raise ValueError("engine_registry_choices")
    if any(h not in new for h in [default, *chain, *visitor.values()]):
        raise ValueError("engine_registry_dangling")
    if all(base.get(k) == head.get(k) for k in CHOICES):
        return
    # An engine no score clears takes a default only from one that had to leave:
    # the one the base names, or a later one, whose score outlives it.
    stays = {h for h, e in new.items() if _leaves(models.get(str(e["catalog_id"]))) is None}
    a_default_left = bool(scores.keys() - stays)
    if default != base.get("default"):
        full = [h for h in eligible if new[h].get("menu") == "invited" and _share(records[h]) == 1]
        if default not in (full or eligible):
            raise ValueError("engine_registry_default")
        if (
            scores.get(default, 0) < ACCURACY_FLOOR
            and base.get("default") in stays
            and not a_default_left
        ):
            raise ValueError("engine_registry_default_accuracy")
    for provider, hint in visitor.items():
        if was.get(provider) == hint:
            continue
        e = new[hint]
        if (
            e.get("provider") != provider
            or not _current(models.get(str(e.get("catalog_id"))))
            or _share(records.get(hint)) < PASS_SHARE
        ):
            raise ValueError("engine_registry_visitor_default")
        if (
            scores.get(hint, ACCURACY_FLOOR) < ACCURACY_FLOOR
            and was.get(provider, hint) in stays
            and not a_default_left
        ):
            raise ValueError("engine_registry_visitor_accuracy")
    if chain != _chain(default, visitor, operator, records, eligible):
        raise ValueError("engine_registry_chain")


# --- The engine eval ------------------------------------------------------------

EVAL_KEYS = frozenset({"_comment", "accuracy", "engines", "generated_at"})
RECORD_KEYS = frozenset(
    {
        "cached_share",
        "evaluated_on",
        "healthy_ladder",
        "mean_cost_usd",
        "mean_input_tokens",
        "p50_latency_s",
        "parsed",
        "passed",
        "probes",
        "quality_pick_blended_per_1m",
        "via",
    }
)
ACCURACY_KEYS = frozenset({"evaluated_on", "mean_cost_usd", "question_set", "questions", "right"})
MAX_QUESTIONS = 1000
# The digest of the questions a score was measured on (tests/test_engine_accuracy.py
# holds every score to the questions in the tree).
QUESTION_SET = re.compile(r"[0-9a-f]{12}")
HINT = re.compile(r"(?:openai|google|anthropic)-[a-z0-9][a-z0-9.-]{0,63}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# Each measured figure: None (not measured) or a finite number in [0, bound].
FIGURE_BOUNDS = {
    "cached_share": 1.0,
    "healthy_ladder": 1.0,  # a share of the probes, as the eval writes it
    "mean_cost_usd": 10.0,
    "mean_input_tokens": 2_000_000.0,
    "p50_latency_s": 600.0,
    "quality_pick_blended_per_1m": 10_000.0,
}


def _count(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _figure(value: Any, bound: float) -> bool:
    return value is None or (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= bound
    )


def _day(value: Any) -> bool:
    return isinstance(value, str) and DATE.fullmatch(value) is not None


def _check_record(rec: Any) -> None:
    if not isinstance(rec, dict) or set(rec) != RECORD_KEYS:
        raise ValueError("engine_eval_record_shape")
    probes = rec["probes"]
    if (
        not _count(probes, 1, 50)
        or not _count(rec["parsed"], 0, probes)
        or not _count(rec["passed"], 0, rec["parsed"])
        or rec["via"] != "service"
        or not _day(rec["evaluated_on"])
        or not all(_figure(rec[key], bound) for key, bound in FIGURE_BOUNDS.items())
    ):
        raise ValueError("engine_eval_record_values")


def _check_score(rec: Any) -> None:
    if not isinstance(rec, dict) or set(rec) != ACCURACY_KEYS:
        raise ValueError("engine_accuracy_shape")
    if (
        not _count(rec["questions"], 1, MAX_QUESTIONS)
        or not _count(rec["right"], 0, rec["questions"])
        or not isinstance(rec["question_set"], str)
        or QUESTION_SET.fullmatch(rec["question_set"]) is None
        or not _day(rec["evaluated_on"])
        or not _figure(rec["mean_cost_usd"], FIGURE_BOUNDS["mean_cost_usd"])
    ):
        raise ValueError("engine_accuracy_values")


def check_evals(base: Any, head: Any) -> None:
    """Raise ValueError unless ``head`` is ``base`` plus new records only: one
    per operator engine hint that had none, each written by the service-route
    eval with typed figures, and one accuracy score per engine with such a
    record and no score yet. Neither is ever changed or removed."""
    if (
        not isinstance(base, dict)
        or not isinstance(head, dict)
        or set(head) != set(base)
        or not set(head) <= EVAL_KEYS
        or head.get("_comment") != base.get("_comment")
    ):
        raise ValueError("engine_eval_keys")
    if "generated_at" in head and not _day(head["generated_at"]):
        raise ValueError("engine_eval_generated_at")
    old, new = base.get("engines"), head.get("engines")
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise ValueError("engine_eval_keys")
    for hint, rec in old.items():
        if new.get(hint) != rec:
            raise ValueError("engine_eval_record_changed")
    for hint in new.keys() - old.keys():
        if not isinstance(hint, str) or HINT.fullmatch(hint) is None:
            raise ValueError("engine_eval_record_hint")
        _check_record(new[hint])
    was, now = base.get("accuracy", {}), head.get("accuracy", {})
    if not isinstance(was, dict) or not isinstance(now, dict):
        raise ValueError("engine_eval_keys")
    if any(now.get(hint) != rec for hint, rec in was.items()):
        raise ValueError("engine_accuracy_changed")
    for hint in now.keys() - was.keys():
        if hint not in new or HINT.fullmatch(hint) is None:
            raise ValueError("engine_accuracy_hint")
        _check_score(now[hint])
