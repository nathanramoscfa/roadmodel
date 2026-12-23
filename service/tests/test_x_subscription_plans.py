"""The X Subscription's plans fund only Grok Build's own models (2026-12-14).

New Grok Build customers buy The X Subscription (Plus, Premium, Super, Ultra),
whose weekly pool covers only Grok Build's own models; third-party models bill
at API list price from prepaid credit. Each plan's tier carries that list as
``models_included`` (update/extract_cursor_models.py --plans). The legacy
Cursor plans keep covering every model. Checked against the repo's catalog.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app import funding

_CATALOG: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parents[2] / "docs" / "catalog.json").read_text(encoding="utf-8")
)
PREMIUM = "cursor-x-subscription-premium"
POOL = {"composer-2.5", "grok-4.7"}


def test_the_plan_ids_are_the_sites() -> None:
    assert funding._tier_id("Cursor", "X Subscription Premium") == PREMIUM
    assert funding._tier_id("Cursor", "X Subscription Plus") == "cursor-x-subscription-plus"
    assert funding._tier_id("Cursor", "Cursor Ultra") == "cursor-ultra"


def test_an_x_subscription_plan_reaches_only_its_pool_models() -> None:
    tiers = _CATALOG["subscription_tiers"]
    assert funding._held_plan_models(tiers, {PREMIUM}) == {"cursor": POOL}
    assert funding.accessible_model_ids([PREMIUM], [], catalog=_CATALOG) == POOL


def test_a_legacy_cursor_plan_still_reaches_third_party_models(
    claude_model: tuple[str, str],
) -> None:
    reached = funding.accessible_model_ids(["cursor-ultra"], [], catalog=_CATALOG) or set()
    assert claude_model[0] in reached and POOL <= reached
    tiers = _CATALOG["subscription_tiers"]
    assert funding._held_plan_models(tiers, {PREMIUM, "cursor-ultra"}) == {"cursor": None}


def test_the_funding_guard_corrects_a_zero_cost_claim_for_claude(
    claude_model: tuple[str, str],
) -> None:
    name = f"Claude {claude_model[1]}"
    guard = funding.FundingGuard([PREMIUM], [], catalog=_CATALOG)
    claim = {"task": "Refactor.", "pick": "Strong coder.", "effort": "Runs at $0 on your plan."}
    _, kept = guard.sanitize("Cursor", None, claim, model="Grok 4.7")
    assert kept == claim
    _, fixed = guard.sanitize("Cursor", None, claim, model=name)
    assert fixed is not None and fixed["effort"].startswith(
        f"Your X Subscription Premium plan does not include {name} on Cursor"
    )


def test_the_user_context_names_the_pool_models() -> None:
    text = funding.build_user_context([PREMIUM], [], catalog=_CATALOG) or ""
    line = next(row for row in text.splitlines() if row.startswith("- **X Subscription Premium**"))
    assert line.endswith("This plan runs only these models there: Composer 2.5, Grok 4.7.")
