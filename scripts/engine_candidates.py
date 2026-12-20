#!/usr/bin/env python3
"""Keep the /recommend engine registry in step with the catalog.

The engines are the models that read a task and write the three picks
(service/app/engines.json). This reads docs/catalog.json, the registry and
docs/engine-eval.json, and calls no model and needs no key, so it runs daily
for free and inside the catalog and benchmark refreshes. The rules live in
update/engine_rules.py, with the check the refresh boundary runs on what they
write: candidates (current models an operator provider serves on its own API,
affordable or the successor of an engine's model, added off the menu), stale
engines (one whose model leaves the catalog is removed, its references moved
to its provider's cheapest evaluated current engine first) and promotion (the
menu, default, fallback chain and visitor defaults, by rule from the eval; the
default also needs a score from scripts/eval_engine_accuracy.py).

--write applies one run of the rules, after checking the result the way the
boundary will (engine_rules.check), so a refresh never carries a registry
change it would refuse. With nothing to write it changes nothing.

    python scripts/engine_candidates.py            # markdown report
    python scripts/engine_candidates.py --json     # the findings as JSON
    python scripts/engine_candidates.py --write    # apply them to the registry
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
if str(REPO / "update") not in sys.path:
    sys.path.insert(0, str(REPO / "update"))

import engine_rules  # noqa: E402
from engine_rules import (  # noqa: E402, F401  (re-exported for callers and tests)
    AFFORDABLE_TIERS,
    HYSTERESIS,
    INVITED_MAX_USD,
    OPERATOR_PROVIDERS,
    PASS_SHARE,
    TEMPLATES,
    VOTE_CALLS,
    VOTES_SINCE,
    _evaluated,
    _share,
    api_model,
    apply,
    apply_promotions,
    call_cost,
    candidates,
    promotions,
    stale,
)

CATALOG = REPO / "docs" / "catalog.json"
REGISTRY = REPO / engine_rules.REGISTRY
EVAL = REPO / engine_rules.EVAL


def awaiting(catalog: dict[str, Any], registry: dict[str, Any], evals: dict[str, Any]) -> list[str]:
    """Operator engines on a current model with no eval record: nobody can run
    them until the eval (scripts/eval_recommend_engines.py --registry-candidates)
    passes them. The daily run tests the ones the deployed service already
    runs, under its budget."""
    models = {str(m["id"]): m for m in catalog.get("models", []) if isinstance(m, dict)}
    records = evals.get("engines") or {}
    return [
        e["hint"]
        for e in registry.get("engines", [])
        if e["provider"] in OPERATOR_PROVIDERS
        and engine_rules._current(models.get(e["catalog_id"]))
        and e["hint"] not in records
    ]


def report(
    adds: list[dict[str, Any]],
    old: list[dict[str, Any]],
    promoted: dict[str, Any] | None = None,
    blocked: list[str] | None = None,
    waiting: list[str] | None = None,
) -> str:
    lines = ["## Recommender engine registry", ""]
    changes = (promoted or {}).get("changes") or []
    blocked = blocked if blocked is not None else (promoted or {}).get("blocked") or []
    waiting = waiting or []
    unread = (promoted or {}).get("accuracy_wanted") or []
    held = (promoted or {}).get("held") or []
    if not any((adds, old, changes, blocked, waiting, unread, held)):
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
                action = "**blocked: kept, off the menu, until an engine of this provider passes**"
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
    if waiting:
        lines += [
            f"**{len(waiting)} engine(s) awaiting the eval** (off the menu until it passes them; "
            "the daily run tests each one the deployed service runs, within its budget):",
            "",
            *(f"- `{h}`" for h in waiting),
            "",
        ]
    if unread:
        lines += [
            f"**{len(unread)} engine(s) awaiting the accuracy check** (the default stays until the "
            "daily run has asked each one the accuracy questions):",
            "",
            *(f"- `{h}`" for h in unread),
            "",
        ]
    if held:
        lines += ["**Cheaper than the default, but kept from it:**", "", *(f"- {h}" for h in held)]
        lines.append("")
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
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    run = engine_rules.step(catalog, registry, evals, day)
    updated = run["registry"]
    waiting = awaiting(catalog, updated, evals)
    # The engines the deployed service runs now (the registry as committed)
    # that no eval has passed or failed: the daily run's eval tests these.
    deployed = awaiting(catalog, registry, evals)
    if args.json:
        print(
            json.dumps(
                {
                    "candidates": run["candidates"],
                    "stale": run["stale"],
                    "promotions": run["promotions"]["changes"],
                    "blocked": run["blocked"],
                    "awaiting_eval": waiting,
                    "deployed_awaiting_eval": deployed,
                    "awaiting_accuracy": run["promotions"]["accuracy_wanted"],
                    "changes": updated != registry,
                },
                indent=2,
            )
        )
    elif args.write:
        if updated == registry:
            print("No changes.")
            return 0
        try:
            engine_rules.check(registry, updated, catalog, evals)
        except (ValueError, KeyError, TypeError) as exc:
            print(
                f"engine_rules.check refused this run's registry ({exc}); "
                f"{REGISTRY.relative_to(REPO)} is left as it is.",
                file=sys.stderr,
            )
            return 1
        REGISTRY.write_text(
            json.dumps(updated, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
        )
        print(f"Wrote {REGISTRY.relative_to(REPO)}")
    else:
        print(report(run["candidates"], run["stale"], run["promotions"], run["blocked"], waiting))
    return 0


if __name__ == "__main__":
    sys.exit(main())
