# tests/test_cost.py
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from roadmodel.cost import (  # noqa: E402
    SessionCostEstimate,
    canonical_model_name,
    canonical_platform_name,
    compare_alternatives,
    estimate_session_cost,
)
from roadmodel.errors import AlternativeRejectedError  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures"
FIXTURE_CATALOG = FIXTURES / "cost_catalog.json"
FIXTURE_USER_CONTEXT = FIXTURES / "cost_user_context.md"


@pytest.fixture(autouse=True)
def _fixture_catalog_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ROADMODEL_CATALOG_PATH", str(FIXTURE_CATALOG))
    monkeypatch.setenv("ROADMODEL_USER_CONTEXT", str(FIXTURE_USER_CONTEXT))


def test_canonical_model_name_resolves_id_or_name_to_display() -> None:
    # #174: the recommender LLM emits the model as either the catalog id/slug
    # or the display name; canonicalize both to the display name so the header,
    # settings, and comparison table agree.
    assert canonical_model_name("opus-test") == "Opus Test"
    assert canonical_model_name("Opus Test") == "Opus Test"


def test_a_renamed_model_resolves_by_the_name_its_id_spells() -> None:
    """Google renamed Gemini 4 Carbon to Gemini Carbon with the same id, and
    roadmaps written before that name it the old way."""
    from roadmodel import cost

    catalog = {"models": [{"id": "gemini-4-carbon", "name": "Gemini Carbon"}]}
    for ref in ("Gemini 4 Carbon", "Gemini Carbon", "gemini-4-carbon", "Google Gemini 4 Carbon"):
        assert cost._resolve_model(ref, catalog)["id"] == "gemini-4-carbon"
    with pytest.raises(ValueError):
        cost._resolve_model("Gemini 3 Carbon", catalog)


def test_canonical_platform_name_resolves_id_or_name_to_display() -> None:
    assert canonical_platform_name("codex-test") == "Codex"
    assert canonical_platform_name("Codex") == "Codex"


def test_canonical_names_passthrough_and_never_raise_on_unknown() -> None:
    # A label that is neither an id nor a catalog name is returned unchanged
    # (never raises) so a catalog miss degrades gracefully (#174).
    assert canonical_model_name("totally-made-up-model") == "totally-made-up-model"
    assert canonical_platform_name("Totally Made Up Platform") == "Totally Made Up Platform"


def test_estimate_per_token_path() -> None:
    estimate = estimate_session_cost(
        "grok-test",
        "xai-api-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )

    assert isinstance(estimate, SessionCostEstimate)
    assert estimate.funding_source == "per-token"
    assert estimate.subscription_label is None
    assert math.isclose(estimate.input_usd, 3.0)
    assert math.isclose(estimate.output_usd, 15.0)
    assert math.isclose(estimate.total_usd, 18.0)
    assert estimate.notes == []


def test_estimate_subscription_included() -> None:
    estimate = estimate_session_cost(
        "opus-test",
        "claude-code-test",
        input_tokens=500_000,
        output_tokens=250_000,
    )

    assert estimate.funding_source == "subscription-included"
    assert estimate.subscription_label is not None
    assert "claude.ai Max" in estimate.subscription_label
    assert math.isclose(estimate.input_usd, 5.0)
    assert math.isclose(estimate.output_usd, 12.5)
    assert math.isclose(estimate.total_usd, 17.5)


def test_estimate_subscription_pool() -> None:
    estimate = estimate_session_cost(
        "gpt-test",
        "cursor-test",
        input_tokens=1_000_000,
        output_tokens=500_000,
    )

    assert estimate.funding_source == "subscription-pool"
    assert estimate.subscription_label is not None
    assert "Cursor Ultra" in estimate.subscription_label


def test_estimate_subscription_or_key() -> None:
    estimate = estimate_session_cost(
        "gpt-test",
        "codex-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )

    assert estimate.funding_source == "subscription-or-key"
    assert estimate.subscription_label is not None
    assert "ChatGPT Pro" in estimate.subscription_label


def test_max_mode_2x_input_applied() -> None:
    baseline = estimate_session_cost(
        "gpt-test",
        "cursor-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        max_mode=False,
    )
    with_max = estimate_session_cost(
        "gpt-test",
        "cursor-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        max_mode=True,
    )

    assert math.isclose(baseline.input_usd, 2.0)
    assert math.isclose(with_max.input_usd, 4.0)
    assert math.isclose(with_max.output_usd, baseline.output_usd)
    assert math.isclose(with_max.total_usd, baseline.total_usd + baseline.input_usd)
    assert "Max Mode 2x input pricing applied" in with_max.notes


def test_max_mode_no_op_outside_cursor() -> None:
    baseline = estimate_session_cost(
        "opus-test",
        "claude-code-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        max_mode=False,
    )
    with_max = estimate_session_cost(
        "opus-test",
        "claude-code-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        max_mode=True,
    )

    assert math.isclose(with_max.input_usd, baseline.input_usd)
    assert math.isclose(with_max.total_usd, baseline.total_usd)
    assert any("Max Mode" in note and "Cursor" in note for note in with_max.notes)


def test_fast_variant_rejected() -> None:
    with pytest.raises(AlternativeRejectedError) as excinfo:
        estimate_session_cost(
            "Opus Test Fast",
            "claude-code-test",
            input_tokens=1_000,
            output_tokens=1_000,
        )

    err = excinfo.value
    assert err.model_id == "Opus Test Fast"
    assert err.standard_id == "Opus Test"
    assert "Opus Test" in str(err)


def test_compare_default_alternatives_ranking() -> None:
    estimates = compare_alternatives(
        "opus-test",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )

    assert len(estimates) == 3
    platform_ids = [est.platform_id for est in estimates]
    assert len(set(platform_ids)) == 3
    assert set(platform_ids) == {"claude-code-test", "cursor-test", "anthropic-api-test"}

    totals = [est.total_usd for est in estimates]
    assert totals == sorted(totals)
    assert estimates[0].total_usd == min(totals)


def test_compare_custom_alternatives() -> None:
    requested = ["openai-api-test", "cursor-test", "codex-test"]
    estimates = compare_alternatives(
        "gpt-test",
        input_tokens=2_000_000,
        output_tokens=1_000_000,
        alternatives=requested,
    )

    assert [est.platform_id for est in estimates] == requested


def test_unknown_model() -> None:
    with pytest.raises(ValueError) as excinfo:
        estimate_session_cost(
            "no-such-model",
            "claude-code-test",
            input_tokens=1_000,
            output_tokens=1_000,
        )
    assert "no-such-model" in str(excinfo.value)


def test_unknown_platform() -> None:
    with pytest.raises(ValueError) as excinfo:
        estimate_session_cost(
            "opus-test",
            "no-such-platform",
            input_tokens=1_000,
            output_tokens=1_000,
        )
    assert "no-such-platform" in str(excinfo.value)


def test_active_tier_matches_an_operator_parenthetical_by_name_and_price() -> None:
    """An operator may label a plan "(5x)" where the catalog says "($100)": the
    trailing parenthetical is not part of the tier's identity — the name stem
    AND the monthly price must match."""
    from roadmodel import cost as cost_module

    tiers = [
        {"provider": "OpenAI", "tier": "ChatGPT Pro ($100)", "monthly_usd": 100.0},
        {"provider": "OpenAI", "tier": "ChatGPT Pro ($200)", "monthly_usd": 200.0},
    ]
    assert cost_module._canonical_tier_name("ChatGPT Pro (5x)") == "chatgpt pro"
    assert cost_module._canonical_tier_name("ChatGPT Pro ($100)") == "chatgpt pro"
    matched = cost_module._match_active_tier(tiers, [("ChatGPT Pro (5x)", "openai", 100.0)])
    assert matched is not None and matched["tier"] == "ChatGPT Pro ($100)"
    # Same stem, wrong price -> no match (the price disambiguates the tiers).
    assert cost_module._match_active_tier(tiers, [("ChatGPT Pro (5x)", "openai", 150.0)]) is None


def test_active_tier_matches_a_price_the_operator_rounded() -> None:
    """The operator's user-context listed Google AI Pro at "$20"; the catalog
    has $19.99. Exact matching left the subscription funding nothing (the
    Gemini app and Antigravity both read as unfunded). A rounded price still
    matches, and the price still tells same-name tiers apart."""
    from roadmodel import cost as cost_module

    tiers = [
        {"provider": "Google", "tier": "Google AI Pro", "monthly_usd": 19.99},
        {"provider": "Google", "tier": "Google AI Ultra ($100)", "monthly_usd": 99.99},
        {"provider": "Google", "tier": "Google AI Ultra ($200)", "monthly_usd": 199.99},
    ]
    pro = cost_module._match_active_tier(tiers, [("Google AI Pro", "google", 20.0)])
    assert pro is not None and pro["tier"] == "Google AI Pro"
    ultra = cost_module._match_active_tier(tiers, [("Google AI Ultra", "google", 100.0)])
    assert ultra is not None and ultra["tier"] == "Google AI Ultra ($100)"
    ultra = cost_module._match_active_tier(tiers, [("Google AI Ultra", "google", 200.0)])
    assert ultra is not None and ultra["tier"] == "Google AI Ultra ($200)"
    assert cost_module._match_active_tier(tiers, [("Google AI Pro", "google", 25.0)]) is None


@pytest.mark.parametrize(
    ("name", "monthly", "tier"),
    [
        ("Claude Ultra", 200.0, "claude.ai Max ($200)"),
        ("Claude Max", 100.0, "claude.ai Max ($100)"),
        ("claude.ai Max (20x)", 200.0, "claude.ai Max ($200)"),
    ],
)
def test_claude_plans_match_by_old_and_new_names(name: str, monthly: float, tier: str) -> None:
    """Anthropic renamed Max 20x to Ultra on 2026-10-30; the catalog keeps
    the old keys, so either name must fund Claude Code."""
    from roadmodel import cost as cost_module

    tiers = [
        {"provider": "Anthropic", "tier": "claude.ai Max ($100)", "monthly_usd": 100.0},
        {"provider": "Anthropic", "tier": "claude.ai Max ($200)", "monthly_usd": 200.0},
    ]
    matched = cost_module._match_active_tier(tiers, [(name, "anthropic", monthly)])
    assert matched is not None and matched["tier"] == tier
    # Another maker's plan of the same word stays its own.
    assert cost_module._match_active_tier(tiers, [("Copilot Max", "github", 100.0)]) is None


def _staying_models() -> list[dict[str, object]]:
    """Catalog models with no leave date. Each test picks its examples here, so
    a retirement (Fable 5.1 and GPT-6.1 Sol left on 2026-12-01 and 12-03) never
    breaks it."""
    import json

    catalog = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())
    return [m for m in catalog["models"] if not m.get("retires_on")]


def _first(models: list[dict[str, object]], prefix: str, name_start: str) -> dict[str, object]:
    for m in models:
        if str(m["id"]).startswith(prefix) and str(m["name"]).startswith(name_start):
            return m
    raise AssertionError(f"the catalog has no staying {prefix}{name_start} model")


def test_maker_prefixed_names_resolve_to_the_catalog_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Engines name picks with the maker in front ("Claude Fable 5.2"), and the
    pick resolved to nothing: no cost table, tier or backup guard (#623)."""
    from roadmodel import cost

    monkeypatch.setenv("ROADMODEL_CATALOG_PATH", str(REPO_ROOT / "docs" / "catalog.json"))
    models = _staying_models()
    claude = _first(models, "claude-", "")
    name, mid = str(claude["name"]), str(claude["id"])
    gpt = str(_first(models, "gpt-", "GPT-")["name"])
    gemini = str(_first(models, "gemini-", "Gemini ")["name"])

    assert cost.canonical_model_name(f"Claude {name}") == name
    assert cost.model_id_of(f"Claude {name}") == mid
    assert cost.model_provider(f"Claude {name}") == "anthropic"
    assert cost.canonical_model_name(f"Anthropic Claude {name}") == name
    assert cost.canonical_model_name(f"OpenAI {gpt}") == gpt
    assert cost.canonical_model_name(f"Google {gemini}") == gemini
    # Only a leading maker word is dropped, and only after an exact miss.
    for ref in ("Claude", "Claude Nonexistent 9", f"Cursor {name}", f"{name} Claude"):
        assert cost.model_id_of(ref) is None, ref


def test_always_thinks_resolves_ids_names_and_the_claude_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from roadmodel.cost import always_thinks

    monkeypatch.setenv("ROADMODEL_CATALOG_PATH", str(REPO_ROOT / "docs" / "catalog.json"))
    models = _staying_models()
    thinking = [m for m in models if m["always_thinks"]]
    assert thinking, "the catalog marks no staying model always_thinks"
    for m in thinking:
        refs = [str(m["id"]), str(m["name"])]
        if str(m["id"]).startswith("claude-"):
            refs.append(f"Claude {m['name']}")
        for ref in refs:
            assert always_thinks(ref) is True, ref
    others = [str(m["name"]) for m in models if not m["always_thinks"]]
    assert others, "every staying model always thinks"
    # Retired ids and names resolve to nothing, so they read False too.
    for ref in (*others, "Opus 5", "claude-opus-5", "Opus 4.8", "", "not a model"):
        assert always_thinks(ref) is False, ref
