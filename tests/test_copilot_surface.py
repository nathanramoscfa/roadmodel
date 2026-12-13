"""GitHub Copilot is a catalog surface (2026-12-13, #1799).

roadmodel installed its commands into Copilot (`~/.copilot/skills/`, 0.2.105)
but no catalog surface was Copilot, so no roadmap could assign a step to it and
`/roadmap-step` in a Copilot session stopped at every step. The catalog now has
a `copilot` method: a subscription pool, like Cursor's, that resells other
makers' models at their list prices, funded by Copilot's paid plans.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from roadmodel import cost, scoring

ROOT = Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "docs" / "catalog.json").read_text(encoding="utf-8"))
METHODS = {m["id"]: m for m in CATALOG["access_methods"]}
TIERS = {t["tier"]: t for t in CATALOG["subscription_tiers"] if t["provider"] == "GitHub"}


def _context(*rows: str) -> str:
    return (
        "## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n"
        "| --- | --- | --- | --- |\n"
        + "".join(f"{row}\n" for row in rows)
        + "\n## Active API keys\n\n"
        "| Provider | Key present | Notes |\n| --- | --- | --- |\n"
    )


def test_copilot_is_a_subscription_pool_reselling_other_makers_models() -> None:
    cp = METHODS["copilot"]
    assert cp["provider"] == "github" and cp["billing"] == "subscription-pool"
    model_ids = {m["id"] for m in CATALOG["models"]}
    assert set(cp["supports_models"]) <= model_ids
    # Several makers' models: it is a reseller, not a maker.
    makers = {cost.model_provider(mid, CATALOG) for mid in cp["supports_models"]}
    assert "github" not in makers and len(makers - {None}) >= 3, makers


def test_copilot_decides_no_models_maker() -> None:
    """A Claude model on Copilot is still Anthropic's, so a backup from the
    same maker is still caught."""
    claude = next(m for m in METHODS["copilot"]["supports_models"] if m.startswith("claude-"))
    assert cost.model_provider(claude, CATALOG) == "anthropic"
    assert "github" in cost._AGGREGATOR_PROVIDERS


def test_copilots_paid_plans_fund_it() -> None:
    assert {"Copilot Pro", "Copilot Pro+", "Copilot Max"} <= set(TIERS)
    for tier in TIERS.values():
        assert tier["surface_funded"] == ["copilot"], tier["tier"]
    text = _context("| Copilot Pro+ | $39 | GitHub | Copilot Chat and the Copilot CLI |")
    funding, tier = cost._resolve_funding(METHODS["copilot"], CATALOG, text)
    assert funding == "subscription-pool" and tier is not None
    assert tier["tier"] == "Copilot Pro+"
    # Without a plan, Copilot funds nothing (Copilot Free runs Auto only).
    assert cost._resolve_funding(METHODS["copilot"], CATALOG, _context())[0] != "subscription-pool"


def test_copilot_is_a_coding_agent_surface_for_roadmaps() -> None:
    assert "copilot" in scoring.AGENT_SURFACES
    assert "copilot" in scoring.ROADMAP_AGENT_SURFACES


def test_the_catalog_cron_keeps_copilot_current() -> None:
    prompt = re.sub(r"\s+", " ", (ROOT / "update" / "prompt.md").read_text(encoding="utf-8"))
    # The hardcoded provider → surfaces mapping, and GitHub's plans rebuilt.
    assert "`github` → `copilot`" in prompt
    assert "{anthropic, openai, google, cursor, github}" in prompt
    # The supports-models pass leaves the synced method alone.
    assert "`copilot` is synced by code after this pass" in prompt


def test_roadmap_step_names_copilot_among_the_surfaces() -> None:
    step = re.sub(r"\s+", " ", (ROOT / "docs" / "claude-commands" / "roadmap-step.md").read_text())
    assert "Antigravity, Cursor, GitHub Copilot, …" in step
    assert "GitHub Copilot: the model picker" in step
