"""Claude Pro's usage limits leave Fable out (2026-12-25).

Pro, Max and Ultra fund the same surfaces, but on Pro every Fable request bills
usage credits at list price. update/extract_claude_plans.py reads that from
Anthropic's "Claude Fable models on your plan" article into
update/plan-models.json, and funding skips Pro for a Fable model as it skips
Copilot Pro for an Opus (tests/test_copilot_plan_models.py).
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
import extract_claude_plans as ecp  # noqa: E402

CATALOG = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text(encoding="utf-8"))
METHODS = {m["id"]: m for m in CATALOG["access_methods"]}
SURFACES = ("claude-code", "claude-web")
CLAUDE_MODELS = METHODS["claude-code"]["supports_models"]
FABLE = next(m for m in CLAUDE_MODELS if m.startswith("claude-fable-"))
OPUS = next(m for m in CLAUDE_MODELS if m.startswith("claude-opus-"))

INCLUDED = "Fable models are included as a standard part of your plan. Use up to 50%."
EXCLUDED = "Fable models aren\u2019t included in your plan's usage limits. Use credits."


def _page(max_text: str = INCLUDED, pro_text: str = EXCLUDED) -> str:
    return (
        "# Claude Fable models on your plan\n\n"
        "- **Pro plans:** Fable models are included until the promotion ends.\n\n"
        "## How Fable models work on each plan\n\n"
        f"- **Max and Ultra plans, and premium seats on Team plans:** {max_text}\n\n"
        f"- **Pro plans and standard seats on Team plans:** {pro_text}\n\n"
        "- **Claude API:** Access to Fable models is billed at standard API rates.\n\n"
        "## How to access Claude Fable models\n\n"
        "- **Pro plans:** Fable models are included in the model picker.\n"
    )


SELECTOR = (
    "<model-options>\n"
    '<model id="claude-fable-5.2" name="Fable 5.2"/>\n'
    '<model id="claude-fable-5.1" name="Fable 5.1" retired-on="2026-12-08"/>\n'
    '<model id="claude-opus-5-6" name="Opus 5.6"/>\n'
    '<model id="claude-opus-5" name="Opus 5" retired-on="2026-11-01"/>\n'
    '<model id="claude-haiku-5-5" name="Haiku 5.5"/>\n'
    "</model-options>\n<access-methods>\n"
    '<method id="claude-code" name="Claude Code"'
    ' supports-models="claude-fable-5.2, claude-fable-5.1, claude-opus-5-6, claude-opus-5"/>\n'
    '<method id="claude-web" name="claude.ai"'
    ' supports-models="claude-fable-5.2, claude-haiku-5-5"/>\n'
    "</access-methods>\n"
)
COST_SCALE = (
    "## Subscription Tiers and Access Methods\n\n"
    "| Subscription | Monthly | Annual | Provider | Access methods unlocked | Coverage |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| Claude Pro | $20 | $200 | Anthropic | claude-code, claude-web | x |\n"
    "| claude.ai Max ($100) | $100 | — | Anthropic | claude-code, claude-web | x |\n"
    "| claude.ai Max ($200) | $200 | — | Anthropic | claude-code, claude-web | x |\n"
    "| ChatGPT Plus | $20 | — | OpenAI | codex-cli | x |\n"
)
MAX, ULTRA = "claude.ai Max ($100)", "claude.ai Max ($200)"
OTHERS = ["claude-haiku-5-5", "claude-opus-5-6"]


# --- reading the article -------------------------------------------------------


def test_only_the_per_plan_section_decides() -> None:
    assert ecp.fable_marks(_page()) == {"Claude Pro": False, MAX: True, ULTRA: True}
    assert ecp.fable_marks("# Claude Fable models on your plan\n") == {}


def test_a_plan_without_fable_lists_the_live_models_left() -> None:
    assert ecp.plan_models(_page(), SELECTOR, COST_SCALE) == {
        "Claude Pro": OTHERS,
        MAX: None,
        ULTRA: None,
    }


def test_a_change_on_the_page_widens_or_narrows_a_plan() -> None:
    found = ecp.plan_models(_page(max_text=EXCLUDED, pro_text=INCLUDED), SELECTOR, COST_SCALE)
    assert found == {"Claude Pro": None, MAX: OTHERS, ULTRA: OTHERS}


def test_a_reworded_bullet_decides_nothing() -> None:
    assert "Claude Pro" not in ecp.fable_marks(_page(pro_text="Fable models work differently."))
    # Two bullets that disagree say nothing either.
    both = _page().replace(
        "- **Claude API:** ", f"- **Pro plans:** {INCLUDED}\n\n- **Claude API:** "
    )
    assert "Claude Pro" not in ecp.fable_marks(both)


def test_the_file_is_merged_and_kept_on_a_failed_read(tmp_path: Path) -> None:
    page, selector, scale = tmp_path / "page.md", tmp_path / "sel.txt", tmp_path / "scale.md"
    page.write_text(_page(), encoding="utf-8")
    selector.write_text(SELECTOR)
    scale.write_text(COST_SCALE, encoding="utf-8")
    target = tmp_path / "plan-models.json"
    target.write_text('{"Copilot Pro": ["claude-haiku-5-5"]}\n')
    args = ["--selector", str(selector), "--cost-scale", str(scale), "--plans", str(target)]
    assert ecp.main(["--input", str(page), *args]) == 0
    written = target.read_text()
    assert json.loads(written) == {"Claude Pro": OTHERS, "Copilot Pro": ["claude-haiku-5-5"]}
    assert ecp.main(["--input", str(tmp_path / "missing.md"), *args]) == 0
    page.write_text("# Moved\n")
    assert ecp.main(["--input", str(page), *args]) == 0
    assert target.read_text() == written
    # Fable back in Pro's limits: the entry goes, the other vendor's stays.
    page.write_text(_page(pro_text=INCLUDED), encoding="utf-8")
    assert ecp.main(["--input", str(page), *args]) == 0
    assert json.loads(target.read_text()) == {"Copilot Pro": ["claude-haiku-5-5"]}


def test_the_catalog_cron_reads_the_article_for_the_gate_and_the_refresh() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    gate = 'python update/extract_claude_plans.py --plans "$RUNNER_TEMP/plan-models.json" || true'
    write = "python update/extract_claude_plans.py --plans update/plan-models.json || true"
    assert wf.index('cp update/plan-models.json "$RUNNER_TEMP') < wf.index(gate)
    assert wf.index(gate) < wf.index("python update/check_sources.py")
    # After both Claude surfaces gain this run's models, so a new one is listed.
    assert wf.index("--sync-method claude-web") < wf.index(write)


def test_a_refresh_may_change_a_claude_plan() -> None:
    plans = {"Claude Pro": OTHERS}
    ai.plan_models("{}", json.dumps(plans), SELECTOR, COST_SCALE)
    ai.plan_models(json.dumps(plans), "{}", SELECTOR, COST_SCALE)
    with pytest.raises(ValueError, match="plan_models_identity"):
        ai.plan_models("{}", json.dumps({"Claude Pro": ["gpt-6-luna"]}), SELECTOR, COST_SCALE)


# --- funding -------------------------------------------------------------------

PRO = "| Claude Pro | $20 | Anthropic | Claude |"
MAX_ROW = "| Claude Max | $100 | Anthropic | Claude |"


def _context(*rows: str, key: bool = False) -> str:
    return (
        "## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n"
        "| --- | --- | --- | --- |\n"
        + "".join(f"{row}\n" for row in rows)
        + "\n## Active API keys\n\n"
        "| Provider | Key present | Notes |\n| --- | --- | --- |\n"
        + ("| Anthropic | Yes | |\n" if key else "")
    )


def _funding(surface: str, model: str, text: str) -> tuple[str, str, float, str]:
    return scoring._funding_for(
        cost._with_model(METHODS[surface], model), CATALOG, text, "headroom", []
    )


@pytest.mark.parametrize("surface", SURFACES)
def test_pro_funds_every_claude_model_but_fable(surface: str) -> None:
    text = _context(PRO)
    for model in METHODS[surface]["supports_models"]:
        funding, _, _, note = _funding(surface, model, text)
        if model.startswith("claude-fable-"):
            assert (funding, note) == ("unfunded", "Claude Pro does not include it"), model
        else:
            assert funding == "subscription", model


@pytest.mark.parametrize("surface", SURFACES)
def test_max_still_funds_fable(surface: str) -> None:
    assert _funding(surface, FABLE, _context(MAX_ROW))[0] == "subscription"
    assert _funding(surface, FABLE, _context(PRO, MAX_ROW))[0] == "subscription"


def test_a_key_pays_for_fable_beside_pro_at_list_price() -> None:
    funding, _, scarcity, _ = _funding("claude-code", FABLE, _context(PRO, key=True))
    assert (funding, scarcity) == ("api-key", scoring.SCARCITY["api-key"])
    assert _funding("claude-code", OPUS, _context(PRO, key=True))[0] == "subscription"


@pytest.mark.parametrize("complexity", ["low", "medium", "high"])
@pytest.mark.parametrize("budget", ["cheap", "balanced", "best"])
def test_no_pro_ranking_leads_with_fable(complexity: str, budget: str) -> None:
    task = scoring.Task(category="coding", complexity=complexity, budget=budget)
    ranking = scoring.rank(task, _context(PRO), catalog=CATALOG)
    funded = [c for c in ranking.candidates if c.funding != "unfunded"]
    assert funded and not [c for c in funded if c.model_id.startswith("claude-fable-")]
    assert ranking.candidates[0].funding == "subscription"
