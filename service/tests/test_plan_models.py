"""A held plan funds only the models it runs (2026-12-13).

A tier's ``models_included`` (update/build_catalog.py) lists the models a plan
runs when it runs fewer than its surfaces offer: Copilot Pro funds `copilot`
but runs no Claude Opus. The service's reachable set, its access guard, its
funding-claims guard and the user-context it renders all honour it, as the
package (roadmodel.cost.tier_runs_model) and the site (web/lib/subscriptions.ts
subscriptionRunsModel) do.
"""

from __future__ import annotations

from typing import Any

from app import funding

_CATALOG: dict[str, Any] = {
    "subscription_tiers": [
        {
            "provider": "GitHub",
            "tier": "Copilot Pro",
            "monthly_usd": 10.0,
            "surface_funded": ["copilot"],
            "models_included": ["haiku"],
            "notes": "",
        },
        {
            "provider": "GitHub",
            "tier": "Copilot Pro+",
            "monthly_usd": 39.0,
            "surface_funded": ["copilot"],
            "notes": "",
        },
    ],
    "access_methods": [
        {
            "id": "copilot",
            "provider": "github",
            "billing": "subscription-pool",
            "name": "GitHub Copilot",
            "provider_jurisdiction": "us",
            "supports_models": ["haiku", "opus"],
        },
        {
            "id": "anthropic-api",
            "provider": "anthropic",
            "billing": "per-token",
            "name": "Anthropic API",
            "provider_jurisdiction": "us",
            "supports_models": ["haiku", "opus"],
        },
    ],
    "models": [
        {"id": "haiku", "name": "Haiku 5.5", "jurisdiction": "us", "output_price_per_1m": 0.5},
        {"id": "opus", "name": "Opus 5.5", "jurisdiction": "us", "output_price_per_1m": 20.0},
    ],
}
TIERS = _CATALOG["subscription_tiers"]
PRO, PRO_PLUS = "github-copilot-pro", "github-copilot-pro-plus"


def test_tier_ids_are_the_sites() -> None:
    assert funding._tier_id("GitHub", "Copilot Pro") == PRO
    assert funding._tier_id("GitHub", "Copilot Pro+") == PRO_PLUS


def test_claude_pro_reaches_no_fable_in_the_shipped_catalog() -> None:
    catalog = funding.load_catalog()
    fable = {m["id"] for m in catalog["models"] if m["id"].startswith("claude-fable-")}
    assert fable
    pro = funding.accessible_model_ids(["anthropic-claude-pro"], [], catalog=catalog)
    assert pro and not pro & fable
    with_key = funding.accessible_model_ids(
        ["anthropic-claude-pro"], ["anthropic"], catalog=catalog
    )
    assert with_key and fable <= with_key


def test_held_plans_map_each_surface_to_the_models_they_run() -> None:
    assert funding._held_plan_models(TIERS, {PRO}) == {"copilot": {"haiku"}}
    # A plan that runs every model widens the surface to all of them.
    assert funding._held_plan_models(TIERS, {PRO, PRO_PLUS}) == {"copilot": None}
    assert funding._held_plan_models(TIERS, set()) == {}
    assert funding._funded_surface_ids(TIERS, {PRO}) == {"copilot"}


def test_copilot_pro_reaches_only_the_models_it_runs() -> None:
    assert funding.accessible_model_ids([PRO], [], catalog=_CATALOG) == {"haiku"}
    assert funding.accessible_model_ids([PRO_PLUS], [], catalog=_CATALOG) == {"haiku", "opus"}
    # A key reaches what the plan leaves out, on the key's own surface.
    assert funding.accessible_model_ids([PRO], ["anthropic"], catalog=_CATALOG) == {"haiku", "opus"}


def _guard(subs: list[str], apis: list[str]) -> funding.AccessGuard:
    acc = funding.accessible_model_ids(subs, apis, catalog=_CATALOG) or set()
    plans = funding._held_plan_models(TIERS, set(subs))
    return funding.AccessGuard(acc, apis, set(plans), catalog=_CATALOG, plan_models=plans)


def test_the_access_guard_labels_a_left_out_model_with_the_key_surface() -> None:
    guard = _guard([PRO], ["anthropic"])
    assert guard.platform_for("Haiku 5.5") == "GitHub Copilot"
    assert guard.platform_for("Opus 5.5") == "Anthropic API"
    assert guard._funded_model_ids == {"haiku"}


def test_the_access_guard_without_plan_models_keeps_the_surface_rule() -> None:
    acc = funding.accessible_model_ids([PRO], ["anthropic"], catalog=_CATALOG) or set()
    guard = funding.AccessGuard(acc, ["anthropic"], {"copilot"}, catalog=_CATALOG)
    assert guard._funded_model_ids == {"haiku", "opus"}


def _sections(effort: str) -> dict[str, str]:
    return {"task": "Refactor.", "pick": "Strong coder.", "effort": effort}


def test_the_funding_guard_corrects_a_plan_claim_for_a_model_it_leaves_out() -> None:
    guard = funding.FundingGuard([PRO], [], catalog=_CATALOG)
    claim = _sections("Runs at $0 on your Copilot Pro plan.")
    _, kept = guard.sanitize("GitHub Copilot", None, claim, model="Haiku 5.5")
    assert kept == claim
    _, fixed = guard.sanitize("GitHub Copilot", None, claim, model="Opus 5.5")
    assert fixed is not None
    assert fixed["effort"] == (
        "Your Copilot Pro plan does not include Opus 5.5 on GitHub Copilot, "
        "so running this pick requires access you have not declared."
    )
    # Without a model the guard checks the surface alone, as before.
    assert guard.sanitize("GitHub Copilot", None, claim)[1] == claim
    # A wider plan held alongside runs it.
    wide = funding.FundingGuard([PRO, PRO_PLUS], [], catalog=_CATALOG)
    assert wide.sanitize("GitHub Copilot", None, claim, model="Opus 5.5")[1] == claim


def test_the_user_context_names_the_models_a_narrowed_plan_runs() -> None:
    text = funding.build_user_context([PRO, PRO_PLUS], [], catalog=_CATALOG) or ""
    pro = next(line for line in text.splitlines() if line.startswith("- **Copilot Pro**"))
    assert pro.endswith("This plan runs only these models there: Haiku 5.5.")
    plus = next(line for line in text.splitlines() if line.startswith("- **Copilot Pro+**"))
    assert "runs only" not in plus
