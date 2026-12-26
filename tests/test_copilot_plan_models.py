"""A plan can run fewer models than its surface offers (2026-12-13).

Copilot Pro, Pro+ and Max all fund the `copilot` surface, but Copilot Pro runs
no Claude Opus, no Fable and none of the larger GPT and Gemini 4 models.
GitHub's "Supported AI models per Copilot plan" table marks each model
"Included" or "Not included" per plan; update/extract_copilot_models.py
--plans reads it into update/plan-models.json, the catalog publishes each
narrowed plan's list as that tier's `models_included`, and funding skips a
plan for a model it leaves out.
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
import build_catalog  # noqa: E402
import check_sources  # noqa: E402
import extract_copilot_models as cp  # noqa: E402

CATALOG = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text(encoding="utf-8"))
METHODS = {m["id"]: m for m in CATALOG["access_methods"]}

YES = (
    '<svg class="octicon octicon-check" aria-label="Included" role="img"><path d="M1"></path></svg>'
)
NO = (
    '<svg class="octicon octicon-x" aria-label="Not included" role="img"><path d="M2"></path></svg>'
)


def _row(name: str, *cells: str) -> str:
    return "| " + " | ".join([name, *cells]) + " |\n|  |  |  |  |\n"


PLANS_PAGE = (
    "# Supported AI models in GitHub Copilot\n\n"
    "## Supported AI models per client\n\n"
    "| Available models | Copilot Pro | Copilot Pro+ | Copilot Max |\n"
    "| --- | --- | --- | --- |\n" + _row("Claude Opus 5.5", NO, NO, NO) + "\n"
    "## Supported AI models per Copilot plan\n\n"
    "> [!NOTE] Copilot Free users have access to models through auto model selection only.\n\n"
    '<div class="ghd-tool rowheaders">\n\n'
    "| Available models | Copilot Pro | Copilot Pro+ | Copilot Max | Copilot Business |\n"
    "| ---------------- | ----------- | ------------ | ----------- | ---------------- |\n"
    "|  |  |  |  |  |\n"
    + _row("Claude Haiku 5.5", YES, YES, YES, YES)
    + _row("Claude Opus 5.5", NO, YES, YES, YES)
    + _row("Claude Fable 5.2[^claude-fable-5]", NO, YES, YES, YES)
    + _row("Claude Sonnet 4.6[^claude-sonnet-46-plans]", YES, YES, NO, NO)
    + _row("Claude Sonnet 5.5", YES, YES, YES, YES)
    + _row("GPT-6.2 Sol", NO, YES, YES, YES)
    + _row("GPT-5.4 nano", NO, YES, YES, NO)
    + _row("MAI Code 2", YES, YES, YES, YES)
    + "\n</div>\n\n## Fallback and long-term support (LTS) models\n\n"
    "| Available models | Copilot Pro |\n| --- | --- |\n" + _row("GPT-6.2 Sol", YES)
)


def _model(mid: str, name: str, extra: str = "") -> str:
    return f'<model id="{mid}" name="{name}" input-price-per-1m="$1.00"{extra}/>'


COPILOT_MODELS = ["claude-fable-5.2", "claude-haiku-5-5", "claude-opus-5-5", "gpt-6.2-sol"]
SELECTOR = (
    "<model-options>\n"
    + "\n".join(
        [
            _model("claude-haiku-5-5", "Haiku 5.5"),
            _model("claude-opus-5-5", "Opus 5.5"),
            _model("claude-fable-5.2", "Fable 5.2"),
            _model("claude-sonnet-5-5", "Sonnet 5.5"),
            _model("sonnet-4.6", "Sonnet 4.6", ' retired-on="2026-11-06"'),
            _model("gpt-6.2-sol", "GPT-6.2 Sol"),
        ]
    )
    + "\n</model-options>\n<access-methods>\n"
    f'<method id="copilot" name="GitHub Copilot" supports-models="{",".join(COPILOT_MODELS)}"/>\n'
    '<method id="claude-code" name="Claude Code" supports-models="claude-opus-5-5,claude-haiku-5-5"/>\n'
    "</access-methods>\n"
)

COST_SCALE = (
    "## Subscription Tiers and Access Methods\n\n"
    "| Subscription | Monthly | Annual | Provider | Access methods unlocked | Coverage |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| claude.ai Max ($200) | $200 | — | Anthropic | claude-code, claude-web | Claude. |\n"
    "| ChatGPT Plus | $20 | — | OpenAI | codex-cli | ChatGPT. |\n"
    "| Copilot Pro | $10 | — | GitHub | copilot | Pro. |\n"
    "| Copilot Pro+ | $39 | — | GitHub | copilot | Pro+. |\n"
    "| Copilot Max | $100 | — | GitHub | copilot | Max. |\n"
)


# --- the reader --------------------------------------------------------------


def test_the_per_plan_table_is_read_by_its_marks() -> None:
    marks = cp.plan_marks(PLANS_PAGE)
    # Only the per-plan section: the per-client table above it and the LTS
    # table below it are other tables.
    assert set(marks) == {"Copilot Pro", "Copilot Pro+", "Copilot Max", "Copilot Business"}
    pro = marks["Copilot Pro"]
    assert pro["Claude Opus 5.5"] is False and pro["Claude Haiku 5.5"] is True
    # The footnote marker is not part of the name.
    assert pro["Claude Fable 5.2"] is False
    assert marks["Copilot Max"]["Claude Sonnet 4.6"] is False


def test_a_table_too_short_to_be_the_plan_table_reads_as_nothing() -> None:
    short = PLANS_PAGE.split(_row("Claude Sonnet 5.5", YES, YES, YES, YES))[0]
    assert cp.plan_marks(short) == {}
    assert cp.plan_marks("# Supported AI models\n\nNo table here.\n") == {}


def test_a_plan_that_leaves_out_a_surface_model_gets_the_list_it_runs() -> None:
    found = cp.plan_models(PLANS_PAGE, SELECTOR, ["Copilot Pro", "Copilot Pro+", "Copilot Max"])
    assert found == {
        # Opus, Fable and GPT-6.2 Sol are "Not included"; MAI Code 2 is not
        # catalogued and Sonnet 4.6 is retired, so neither counts.
        "Copilot Pro": ["claude-haiku-5-5"],
        # Max leaves out only the retired Sonnet 4.6: it runs every model the
        # copilot method offers.
        "Copilot Pro+": None,
        "Copilot Max": None,
    }


def test_a_model_the_table_does_not_name_yet_is_not_excluded() -> None:
    """Only an explicit "Not included" narrows a plan: a model GitHub prices
    before its per-plan row appears stays in every plan."""
    selector = SELECTOR.replace(
        'supports-models="claude-fable', 'supports-models="claude-sonnet-5-5,claude-fable'
    )
    page = PLANS_PAGE.replace(_row("Claude Sonnet 5.5", YES, YES, YES, YES), "")
    found = cp.plan_models(page, selector, ["Copilot Pro"])
    assert found == {"Copilot Pro": ["claude-haiku-5-5", "claude-sonnet-5-5"]}


@pytest.mark.parametrize("mark", [YES, NO], ids=["included", "not-included"])
def test_a_retired_model_is_in_no_plans_list(mark: str) -> None:
    """The copilot method still names a model after it retires. GitHub marked
    Gemini 4 Argon "Not included" in Copilot Pro on its leave day, and the
    reader put it in Pro's list, because only live names match a mark (#1824)."""
    selector = SELECTOR.replace(
        'supports-models="claude-fable', 'supports-models="sonnet-4.6,claude-fable'
    )
    assert "sonnet-4.6" in cp.method_models(selector)
    assert cp.retired_models(selector) == {"sonnet-4.6"}
    row = _row("Claude Sonnet 4.6[^claude-sonnet-46-plans]", YES, YES, NO, NO)
    assert row in PLANS_PAGE
    page = PLANS_PAGE.replace(
        row, _row("Claude Sonnet 4.6[^claude-sonnet-46-plans]", mark, mark, mark, mark)
    )
    found = cp.plan_models(page, selector, ["Copilot Pro", "Copilot Pro+"])
    # A plan that leaves out only a retired model runs every live one.
    assert found == {"Copilot Pro": ["claude-haiku-5-5"], "Copilot Pro+": None}


def test_a_tier_without_a_column_is_left_as_it_was() -> None:
    assert cp.plan_models(PLANS_PAGE, SELECTOR, ["Copilot Ultra"]) is None
    found = cp.plan_models(PLANS_PAGE, SELECTOR, ["Copilot Pro", "Copilot Ultra"])
    assert found is not None and set(found) == {"Copilot Pro"}


def test_merging_replaces_found_tiers_and_keeps_every_other_entry() -> None:
    current = {"ChatGPT Go": ["gpt-6-luna"], "Copilot Pro": ["old"], "Copilot Max": ["old"]}
    found: dict[str, list[str] | None] = {"Copilot Pro": ["claude-haiku-5-5"], "Copilot Max": None}
    assert cp.merged_plan_models(current, found) == {
        "ChatGPT Go": ["gpt-6-luna"],
        "Copilot Pro": ["claude-haiku-5-5"],
    }


def test_the_plans_mode_writes_the_file_and_keeps_it_on_a_failed_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page, selector, scale = tmp_path / "page.md", tmp_path / "sel.txt", tmp_path / "scale.md"
    page.write_text(PLANS_PAGE)
    selector.write_text(SELECTOR)
    scale.write_text(COST_SCALE)
    target = tmp_path / "plan-models.json"
    target.write_text('{\n  "ChatGPT Go": [\n    "gpt-6-luna"\n  ]\n}\n')
    args = ["--selector", str(selector), "--cost-scale", str(scale), "--plans", str(target)]
    assert cp.main(["--input", str(page), *args]) == 0
    assert json.loads(target.read_text()) == {
        "ChatGPT Go": ["gpt-6-luna"],
        "Copilot Pro": ["claude-haiku-5-5"],
    }
    # Nothing goes to stdout: the plans mode is not the model list.
    assert capsys.readouterr().out == ""
    written = target.read_text()
    # A missing page, or one without the table, leaves the file as it is.
    assert cp.main(["--input", str(tmp_path / "missing.md"), *args]) == 0
    page.write_text("# Supported AI models in GitHub Copilot\n")
    assert cp.main(["--input", str(page), *args]) == 0
    assert target.read_text() == written


def test_the_plan_source_is_githubs_supported_models_article() -> None:
    assert cp.PLANS_URL.startswith("https://docs.github.com/api/article/body?pathname=")
    assert cp.PLANS_URL.endswith("/copilot/reference/ai-models/supported-models")


def test_the_catalog_cron_reads_signs_and_ships_the_plan_lists() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    # Read into a copy for the source gate, which signs it.
    assert 'cp update/plan-models.json "$RUNNER_TEMP/plan-models.json"' in wf
    assert '--plans "$RUNNER_TEMP/plan-models.json"' in wf
    assert '--plan-models "$RUNNER_TEMP/plan-models.json"' in wf
    assert wf.index('--plans "$RUNNER_TEMP') < wf.index("python update/check_sources.py")
    # Written after the copilot sync, so a model synced today is weighed.
    write = "python update/extract_copilot_models.py --plans update/plan-models.json || true"
    assert write in wf
    assert wf.index("--sync-method copilot") < wf.index(write)
    # Committed and shipped with the refresh.
    for marker in (
        "REFRESH_PATHS:",
        "if git diff --quiet -- docs/",
        "git add docs/model-selector.txt",
    ):
        start = wf.index(marker)
        assert "update/plan-models.json" in wf[start : wf.index("\n", start)], marker


def test_the_source_gate_signs_the_plan_lists(tmp_path: Path) -> None:
    update = tmp_path / "update"
    update.mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "catalog.json").write_text('{"models": []}')
    plans = tmp_path / "plans.json"
    plans.write_text('{"Copilot Pro": ["a"]}\n')
    first = check_sources.local_signature(update, None, plan_models=plans)
    assert "plans" in first
    plans.write_text('{"Copilot Pro": ["a", "b"]}\n')
    assert check_sources.local_signature(update, None, plan_models=plans)["plans"] != first["plans"]
    assert "plans" not in check_sources.local_signature(update, None)
    assert "plan's model list" in check_sources.summary(["plans"])


# --- the committed data and the catalog ---------------------------------------

# A model can retire after the plan lists were read: the refresh reads them
# before it retires models, and the benchmark refresh retires one without
# reading them. So until the next read the file may name a retired model, which
# build_catalog leaves out of the catalog. Any other uncatalogued id is an error.
RETIRED = cp.retired_models((REPO_ROOT / "docs" / "model-selector.txt").read_text())


def test_the_committed_plan_lists_name_copilot_tiers_and_copilot_models() -> None:
    plans = json.loads((UPDATE_DIR / "plan-models.json").read_text())
    tiers = {t["tier"]: t for t in CATALOG["subscription_tiers"]}
    for name, models in plans.items():
        assert name in tiers, name
        offered = set().union(
            *(set(METHODS[s]["supports_models"]) for s in tiers[name]["surface_funded"])
        )
        assert models == sorted(set(models)), name
        assert set(models) - RETIRED < offered, name
    # Copilot Pro runs neither Opus nor Fable (GitHub's table, 2026-12-13).
    pro = set(plans["Copilot Pro"])
    assert not {m for m in pro if m.startswith(("claude-opus", "claude-fable"))}


def test_the_catalog_publishes_each_narrowed_plan() -> None:
    plans = json.loads((UPDATE_DIR / "plan-models.json").read_text())
    for tier in CATALOG["subscription_tiers"]:
        if tier["tier"] in plans:
            listed = [m for m in plans[tier["tier"]] if m not in RETIRED]
            assert tier["models_included"] == listed, tier["tier"]
        else:
            assert "models_included" not in tier, tier["tier"]
    # No schema bump: an older reader ignores the key (build_catalog.SCHEMA_VERSION).
    assert CATALOG["schema_version"] == "5"


def test_the_build_keeps_only_catalogued_ids_and_fails_open(tmp_path: Path) -> None:
    tiers = [{"tier": "Copilot Pro"}, {"tier": "Copilot Max"}]
    (tmp_path / build_catalog.PLAN_MODELS_FILE).write_text(
        '{"Copilot Pro": ["b", "a", "retired", 3], "Copilot Max": "all"}'
    )
    build_catalog._attach_plan_models(tiers, {"a", "b"}, tmp_path)
    assert tiers == [
        {"tier": "Copilot Pro", "models_included": ["a", "b"]},
        {"tier": "Copilot Max"},
    ]
    fresh = [{"tier": "Copilot Pro"}]
    build_catalog._attach_plan_models(fresh, {"a"}, tmp_path / "missing")
    assert fresh == [{"tier": "Copilot Pro"}]


# --- the refresh boundary ----------------------------------------------------


def _check(base: dict[str, list[str]], new: object) -> None:
    ai.plan_models(json.dumps(base), json.dumps(new), SELECTOR, COST_SCALE)


def test_a_refresh_may_narrow_or_widen_a_copilot_plan() -> None:
    _check({}, {"Copilot Pro": ["claude-haiku-5-5"]})
    _check(
        {"Copilot Pro": ["claude-haiku-5-5"]}, {"Copilot Pro": ["claude-haiku-5-5", "gpt-6.2-sol"]}
    )
    _check({"Copilot Pro": ["claude-haiku-5-5"]}, {})
    # An unchanged entry for another plan is not the refresh's.
    _check({"ChatGPT Plus": ["claude-haiku-5-5"]}, {"ChatGPT Plus": ["claude-haiku-5-5"]})


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        ({"ChatGPT Plus": ["claude-haiku-5-5"]}, "plan_models_requires_review"),
        ({"Copilot Ultra": ["claude-haiku-5-5"]}, "plan_models_requires_review"),
        ({"Copilot Pro": ["claude-sonnet-5-5"]}, "plan_models_identity"),
        ({"Copilot Pro": ["gpt-6.2-sol", "claude-haiku-5-5"]}, "plan_models_value"),
        ({"Copilot Pro": ["claude-haiku-5-5", "claude-haiku-5-5"]}, "plan_models_value"),
        ({"Copilot Pro": []}, "plan_models_value"),
        ({"Copilot Pro": "claude-haiku-5-5"}, "plan_models_value"),
        (["Copilot Pro"], "plan_models_structure"),
    ],
)
def test_a_refresh_may_not_touch_another_plan_or_name_what_copilot_lacks(
    new: object, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        _check({}, new)


def test_the_plan_lists_are_typed_refresh_data() -> None:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import security_catalog

    assert ai.PLAN_MODELS == "update/plan-models.json"
    assert ai.PLAN_MODELS in ai.INPUTS
    assert ai.PLAN_MODELS in security_catalog.DATA_PATHS


# --- funding -----------------------------------------------------------------


def _context(*rows: str, keys: str = "") -> str:
    return (
        "## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n"
        "| --- | --- | --- | --- |\n"
        + "".join(f"{row}\n" for row in rows)
        + "\n## Active API keys\n\n"
        "| Provider | Key present | Notes |\n| --- | --- | --- |\n" + keys
    )


PRO = "| Copilot Pro | $10 | GitHub | Copilot |"
PRO_PLUS = "| Copilot Pro+ | $39 | GitHub | Copilot |"
OPUS = next(m for m in METHODS["copilot"]["supports_models"] if m.startswith("claude-opus"))
HAIKU = next(m for m in METHODS["copilot"]["supports_models"] if m.startswith("claude-haiku"))


def test_copilot_pro_funds_the_models_it_runs_and_not_the_others() -> None:
    text = _context(PRO)
    copilot = METHODS["copilot"]
    assert cost._resolve_funding(cost._with_model(copilot, HAIKU), CATALOG, text)[0] == (
        "subscription-pool"
    )
    assert cost._resolve_funding(cost._with_model(copilot, OPUS), CATALOG, text) == (
        "per-token",
        None,
    )
    # The surface itself is still funded: a roadmap may run a step on Copilot.
    assert cost._resolve_funding(copilot, CATALOG, text)[1] is not None


def test_a_wider_plan_held_alongside_funds_what_pro_leaves_out() -> None:
    funding, tier = cost._resolve_funding(
        cost._with_model(METHODS["copilot"], OPUS), CATALOG, _context(PRO, PRO_PLUS)
    )
    assert funding == "subscription-pool" and tier is not None and tier["tier"] == "Copilot Pro+"
    assert cost.plan_leaves_out(METHODS["copilot"], CATALOG, _context(PRO, PRO_PLUS), OPUS) is None


def test_the_scorer_says_which_plan_leaves_the_model_out() -> None:
    text = _context(PRO)
    held = cost.plan_leaves_out(METHODS["copilot"], CATALOG, text, OPUS)
    assert held is not None and held["tier"] == "Copilot Pro"
    funding, _, _, note = scoring._funding_for(
        cost._with_model(METHODS["copilot"], OPUS), CATALOG, text, "headroom", []
    )
    assert funding == "unfunded" and note == "Copilot Pro does not include it"
    funding, _, _, _ = scoring._funding_for(
        cost._with_model(METHODS["copilot"], HAIKU), CATALOG, text, "headroom", []
    )
    assert funding == "subscription"


def test_tier_runs_model_reads_models_included() -> None:
    assert cost.tier_runs_model({"tier": "x"}, "anything")
    assert cost.tier_runs_model({"models_included": ["a"]}, "a")
    assert not cost.tier_runs_model({"models_included": ["a"]}, "b")
