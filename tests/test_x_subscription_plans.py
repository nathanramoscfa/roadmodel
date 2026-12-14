"""Grok Build's plans (2026-12-14, issue #1810).

Cursor's docs became Grok Build's, and new customers buy The X Subscription:
Plus, Premium, Super and Ultra. Their weekly pool covers only Grok Build's own
models (the page's "Included models" sentence); third-party models bill at API
list price from prepaid credit, and Plus has none. The legacy Cursor plans
(Pro, Pro+, Ultra) keep their Other Models pool, so they still cover every
model on the surface. update/extract_cursor_models.py --plans writes each X
Subscription plan's list into update/plan-models.json, and funding skips such
a plan for a model it leaves out.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from roadmodel import cost, scoring

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import automation_integrity as ai  # noqa: E402
import extract_cursor_models as cx  # noqa: E402

CATALOG = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text(encoding="utf-8"))
METHODS = {m["id"]: m for m in CATALOG["access_methods"]}
TIERS = {t["tier"]: t for t in CATALOG["subscription_tiers"]}
SELECTOR = (REPO_ROOT / "docs" / "model-selector.txt").read_text(encoding="utf-8")
COST_SCALE = (REPO_ROOT / "docs" / "model-tier-cost-scale.md").read_text(encoding="utf-8")
POOL_MODELS = ["composer-2.5", "grok-4.7"]

PAGE = """#### Models

# Models & pricing

Grok Build supports frontier models from Anthropic, Google, SpaceXSI, and more.

## Plans

| Plan | Included usage | Third-party models |
| --- | --- | --- |
| **Plus** | Base | Not available |
| **Premium** | 4x Plus | API list price, from prepaid credit |

* **Plus.** Agent with Grok Build's own models (Grok 4.7, Grok 4.6, Grok 4.5, and Composer 2.5) at fixed settings.

## Included usage

Each paid plan includes one pool of usage for included models.

### Included models

The pool covers Grok 4.7, Grok 4.6, Grok 4.5, and Composer 2.5. On Teams and Enterprise plans, the router picks among included models.

* Composer 2.5 (SpaceXSI): input $0.5/M, cache write -, cache read $0.2/M, output $2.5/M

* Grok 4.7 (SpaceXSI): input $2/M, cache write -, cache read $0.5/M, output $6/M

## Third-party models

Third-party models like Claude and Gemini aren't part of the included pool.

* Claude Opus 5.5 (Anthropic): input $4/M, cache write $5/M, cache read $0.4/M, output $20/M
"""

LEGACY_ONLY_COST_SCALE = """## Subscription Tiers and Access Methods

| Subscription | Monthly | Annual | Provider | Access methods unlocked | Coverage |
| --- | --- | --- | --- | --- | --- |
| Cursor Pro | $20 | $192 | Cursor | cursor | Legacy plan. |
"""


# --- the reader --------------------------------------------------------------


def test_the_included_models_sentence_is_read_in_page_order() -> None:
    assert cx.included_names(PAGE) == ["Grok 4.7", "Grok 4.6", "Grok 4.5", "Composer 2.5"]


@pytest.mark.parametrize(
    ("sentence", "names"),
    [
        ("The pool covers Grok 4.7 and Composer 2.5.", ["Grok 4.7", "Composer 2.5"]),
        ("The pool covers Grok 4.8.", ["Grok 4.8"]),
        (
            "The weekly pool covers Grok 5, Composer 3 and Grok 4.7. More text.",
            ["Grok 5", "Composer 3", "Grok 4.7"],
        ),
    ],
)
def test_a_version_number_does_not_end_the_sentence(sentence: str, names: list[str]) -> None:
    page = f"### Included models\n\n{sentence}\n\n## Third-party models\n"
    assert cx.included_names(page) == names


def test_a_page_without_the_sentence_or_section_reads_as_nothing() -> None:
    assert cx.included_names("### Included models\n\nNothing here.\n") == []
    # The Plus bullet names the same models, but outside the section.
    assert cx.included_names(PAGE.replace("### Included models", "### Rates")) == []


def test_each_x_subscription_plan_runs_the_catalogued_pool_models() -> None:
    found = cx.plan_models(PAGE, SELECTOR, COST_SCALE)
    assert found == {tier: POOL_MODELS for tier in cx.POOL_PLANS}
    # Grok 4.6 is retired and Grok 4.5 was never catalogued: neither is listed.
    assert "grok-4.6" not in POOL_MODELS


def test_the_legacy_cursor_plans_get_no_entry() -> None:
    found = cx.plan_models(PAGE, SELECTOR, COST_SCALE)
    assert found is not None
    assert not {"Cursor Pro", "Cursor Pro+", "Cursor Ultra"} & found.keys()
    assert cx.plan_models(PAGE, SELECTOR, LEGACY_ONLY_COST_SCALE) is None


def test_a_sentence_naming_no_catalogued_model_writes_nothing() -> None:
    page = "### Included models\n\nThe pool covers Grok 9 and Composer 9.\n"
    assert cx.plan_models(page, SELECTOR, COST_SCALE) is None
    assert cx.plan_models("# Models & pricing\n", SELECTOR, COST_SCALE) is None


def test_the_plans_mode_writes_the_file_and_keeps_it_on_a_failed_read(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(PAGE)
    plans = tmp_path / "plan-models.json"
    plans.write_text('{"Copilot Pro": ["a"], "X Subscription Plus": ["old"]}\n')
    assert cx.main(["--input", str(page), "--plans", str(plans)]) == 0
    written = json.loads(plans.read_text())
    assert written["Copilot Pro"] == ["a"]
    assert all(written[tier] == POOL_MODELS for tier in cx.POOL_PLANS)
    assert list(written) == sorted(written)
    before = plans.read_text()
    # A second read changes nothing; a failed read keeps the file.
    assert cx.main(["--input", str(page), "--plans", str(plans)]) == 0
    assert plans.read_text() == before
    assert cx.main(["--input", str(tmp_path / "missing.md"), "--plans", str(plans)]) == 0
    assert plans.read_text() == before
    page.write_text("# Models & pricing\n")
    assert cx.main(["--input", str(page), "--plans", str(plans)]) == 0
    assert plans.read_text() == before


def test_the_catalog_cron_reads_signs_and_ships_the_x_subscription_lists() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    gate = 'python update/extract_cursor_models.py --plans "$RUNNER_TEMP/plan-models.json" || true'
    assert gate in wf
    assert wf.index('cp update/plan-models.json "$RUNNER_TEMP') < wf.index(gate)
    assert wf.index(gate) < wf.index("python update/check_sources.py")
    # Written after the cursor sync, so a model synced today is weighed.
    write = "python update/extract_cursor_models.py --plans update/plan-models.json || true"
    assert write in wf
    assert wf.index("--sync-method cursor") < wf.index(write)


def test_the_source_is_grok_builds_page() -> None:
    url = json.loads((UPDATE_DIR / "sources.json").read_text())["pricing"]["url"]
    assert url == "https://docs.grok.com/build/agents-window/models-and-pricing.md"


# --- the committed data and the catalog ---------------------------------------


def test_the_catalog_lists_the_x_subscription_plans_with_their_pool_models() -> None:
    prices = {
        "X Subscription Plus": (8, 80),
        "X Subscription Premium": (30, 300),
        "X Subscription Super": (100, 1000),
        "X Subscription Ultra": (200, 2000),
    }
    for name, (monthly, annual) in prices.items():
        tier = TIERS[name]
        assert (tier["monthly_usd"], tier["annual_usd"]) == (monthly, annual), name
        assert tier["provider"] == "Cursor" and tier["surface_funded"] == ["cursor"], name
        assert tier["models_included"] == POOL_MODELS, name
    assert set(prices) == set(cx.POOL_PLANS)


def test_the_legacy_cursor_plans_keep_every_model_and_their_ids() -> None:
    for name in ("Cursor Pro", "Cursor Pro+", "Cursor Ultra"):
        assert "models_included" not in TIERS[name], name
        assert TIERS[name]["notes"].startswith("Legacy Grok Build plan"), name


def test_the_pool_models_are_on_the_cursor_method() -> None:
    assert set(POOL_MODELS) <= set(METHODS["cursor"]["supports_models"])


# --- the refresh boundary ----------------------------------------------------


def _check(base: dict[str, list[str]], new: object) -> None:
    ai.plan_models(json.dumps(base), json.dumps(new), SELECTOR, COST_SCALE)


def test_a_refresh_may_write_an_x_subscription_plan() -> None:
    assert "cursor" in ai.PLAN_MODEL_SURFACES
    _check({}, {"X Subscription Premium": POOL_MODELS})
    _check({"X Subscription Premium": POOL_MODELS}, {"X Subscription Premium": ["grok-4.7"]})
    _check({"X Subscription Premium": POOL_MODELS}, {})


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        ({"X Subscription Premium": ["no-such-model"]}, "plan_models_identity"),
        ({"X Subscription Premium": ["grok-4.7", "composer-2.5"]}, "plan_models_value"),
        ({"X Subscription Max": ["grok-4.7"]}, "plan_models_requires_review"),
        ({"claude.ai Max ($200)": ["grok-4.7"]}, "plan_models_requires_review"),
    ],
)
def test_a_refresh_may_not_name_what_cursor_lacks_or_an_unknown_plan(
    new: object, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        _check({}, new)


# --- funding -----------------------------------------------------------------


def _context(*rows: str) -> str:
    return (
        "## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n"
        "| --- | --- | --- | --- |\n"
        + "".join(f"{row}\n" for row in rows)
        + "\n## Active API keys\n\n"
        "| Provider | Key present | Notes |\n| --- | --- | --- |\n"
    )


PREMIUM = "| X Subscription Premium | $30 | Cursor | Grok Build |"
LEGACY_ULTRA = "| Cursor Ultra | $200 | Cursor | Cursor |"
OPUS = next(m for m in METHODS["cursor"]["supports_models"] if m.startswith("claude-opus"))


def test_an_x_subscription_plan_funds_its_pool_models_and_not_third_party_ones() -> None:
    text = _context(PREMIUM)
    cursor = METHODS["cursor"]
    assert cost._resolve_funding(cost._with_model(cursor, "grok-4.7"), CATALOG, text)[0] == (
        "subscription-pool"
    )
    # Claude bills at API list price from prepaid credit: per-token, never $0.
    assert cost._resolve_funding(cost._with_model(cursor, OPUS), CATALOG, text) == (
        "per-token",
        None,
    )
    funding, _, _, note = scoring._funding_for(
        cost._with_model(cursor, OPUS), CATALOG, text, "headroom", []
    )
    assert funding == "unfunded" and note == "X Subscription Premium does not include it"


def test_a_legacy_cursor_plan_still_funds_third_party_models() -> None:
    funding, tier = cost._resolve_funding(
        cost._with_model(METHODS["cursor"], OPUS), CATALOG, _context(LEGACY_ULTRA, PREMIUM)
    )
    assert funding == "subscription-pool" and tier is not None and tier["tier"] == "Cursor Ultra"
