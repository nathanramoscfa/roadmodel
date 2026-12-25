"""Cursor's effort dial is read from Grok Build's model pages (issue #1814).

Cursor became Grok Build in 2026-12, and each model's page under
``/build/agents-window/models/`` says in one sentence which effort levels it
runs at and which is the default. update/extract_cursor_effort.py reads that
sentence from every page the site map lists into update/cursor-effort.json,
and the plan bullet that fixes Plus at one level. It never guesses: a count
that differs from its list, an unknown level word or two statements that
disagree are errors, which keep the committed entry and queue a review.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import build_catalog  # noqa: E402
import extract_cursor_effort as ce  # noqa: E402
import extract_cursor_models as cx  # noqa: E402

PREFIX = ce.MODEL_PAGE_PREFIX

GROK = """# Grok 4.7

Grok 4.7 is SpaceXSI's flagship coding model.

## Effort levels

Grok 4.7 supports four effort levels: xhigh, high (default), medium, and low. Higher effort gives the model more time to work through difficult tasks.

Fast is the default speed tier on Premium and higher. On Plus and on the legacy [Start plan](/build/agents-window/account/pricing/legacy-cursor-plans#start-india-only) (India only), Grok 4.7 is fixed at medium effort at standard speed.
"""

SOL = """# GPT-6.2 Sol

GPT-6.2 Sol supports five reasoning effort levels: `low`, `medium` (default), `high`, `xhigh`, and `max`.
"""

GLM = """# GLM-5.3

GLM 5.3 is Z.ai's latest open-weight coding model. It supports a 1M-token context window and three reasoning levels (Low, High, and Max), with High as the default. Add it from **Grok Build Settings > Models**.
"""

COMPOSER = """# Composer 2.5

Composer 2.5 is Grok Build's fast agentic model. Use a higher effort model for hard problems.
"""

PRICING = """# Models & pricing

## Plans

* **Plus.** Agent with Grok Build's own models (Grok 4.7, Grok 4.6, Grok 4.5, and Composer 2.5) at fixed settings: Fast is off, effort is medium, and Grok 4.7 uses the 256k context window.
* **Premium.** Everything in Plus with 4x the usage, Fast on, and any effort level.
"""


def _sitemap(*slugs: str) -> str:
    urls = "".join(f"<url><loc>{PREFIX}{s}</loc></url>" for s in slugs)
    pricing = "<url><loc>https://docs.grok.com/build/agents-window/models-and-pricing</loc></url>"
    return f'<?xml version="1.0"?><urlset>{urls}{pricing}</urlset>'


PAGES = {"grok-4-7": GROK, "gpt-6-2-sol": SOL, "glm-5-3": GLM, "cursor-composer-2-5": COMPOSER}
CATALOG_NAMES = ["Grok 4.7", "GPT-6.2 Sol", "GLM-5.3", "Composer 2.5", "Grok 4.6"]


def _fetcher(
    pages: dict[str, str] | None = None,
    *,
    sitemap: str | None = None,
    pricing: str = PRICING,
    fail: dict[str, Exception] | None = None,
) -> Callable[[str], str]:
    pages = PAGES if pages is None else pages
    fail = fail or {}

    def fetch(url: str) -> str:
        if url in fail:
            raise fail[url]
        if url == ce.SITEMAP_URL:
            return sitemap if sitemap is not None else _sitemap(*pages)
        if url == cx.pricing_url():
            return pricing
        slug = url.removeprefix(PREFIX).removesuffix(".md")
        return pages[slug]

    return fetch


def _page(slug: str) -> str:
    return f"{PREFIX}{slug}.md"


# --- one page ------------------------------------------------------------------


def test_a_counted_list_with_a_marked_default() -> None:
    assert ce.parse_page(GROK) == ("Grok 4.7", ["low", "medium", "high", "xhigh"], "high")


def test_a_list_in_backticks_reads_lowest_first() -> None:
    assert ce.parse_page(SOL) == (
        "GPT-6.2 Sol",
        ["low", "medium", "high", "xhigh", "max"],
        "medium",
    )


def test_a_list_in_parentheses_with_the_default_after_it() -> None:
    assert ce.parse_page(GLM) == ("GLM-5.3", ["low", "high", "max"], "high")


def test_an_uncounted_effort_setting_list() -> None:
    page = "# Muse Spark 1.3\n\nThe effort setting controls depth: minimal, low, medium, high, extra high, and max.\n"
    assert ce.parse_page(page) == (
        "Muse Spark 1.3",
        ["minimal", "low", "medium", "high", "xhigh", "max"],
        None,
    )


def test_a_page_that_states_no_levels_gives_no_dial() -> None:
    assert ce.parse_page(COMPOSER) == ("Composer 2.5", None, None)


def test_two_statements_that_agree_read_as_one() -> None:
    page = SOL + "\nThe reasoning effort setting accepts: low, medium, high, xhigh, and max.\n"
    assert ce.parse_page(page)[1:] == (["low", "medium", "high", "xhigh", "max"], "medium")


@pytest.mark.parametrize(
    "page",
    [
        # The count says three, the list names four.
        "# M\n\nM supports three effort levels: low, medium, high, and max.\n",
        # A word outside the known levels.
        "# M\n\nM supports three effort levels: low, medium, and turbo.\n",
        # Two statements that disagree.
        "# M\n\nM supports two effort levels: low and high. M supports three effort levels: low, medium, and high.\n",
        # A default that is not one of the levels.
        "# M\n\nM supports three reasoning levels (Low, High, and Max), with Medium as the default.\n",
        # Two defaults in one list.
        "# M\n\nM supports three effort levels: low (default), medium, and high (default).\n",
        # No title.
        "M supports two effort levels: low and high.\n",
    ],
)
def test_a_page_this_reader_cannot_settle_is_an_error(page: str) -> None:
    with pytest.raises(ce.ExtractError):
        ce.parse_page(page)


def test_extra_high_reads_as_xhigh() -> None:
    assert ce._level("Extra High") == "xhigh"
    assert ce._level("`xhigh`") == "xhigh"


# --- plans ---------------------------------------------------------------------


def test_the_plus_bullet_fixes_effort_at_medium() -> None:
    assert ce.parse_plan_efforts(PRICING) == {"X Subscription Plus": "medium"}


def test_a_bullet_for_a_plan_the_tiers_do_not_list_is_ignored() -> None:
    page = "* **Basic.** Agent at fixed settings: effort is low.\n"
    assert ce.parse_plan_efforts(page) == {}


def test_a_model_page_names_the_plans_that_fix_it() -> None:
    assert ce.page_plan_efforts(GROK) == {"Plus": "medium"}
    other = "# M\n\nOn Plus, M runs at a fixed low effort level.\n"
    assert ce.page_plan_efforts(other) == {"Plus": "low"}
    with pytest.raises(ce.ExtractError):
        ce.page_plan_efforts(GROK + "\n" + other)


def test_the_pricing_page_and_the_model_pages_must_agree() -> None:
    assert ce._plans(PRICING, {"Plus": {"medium"}, "Start": {"low"}}) == {
        "X Subscription Plus": "medium"
    }
    with pytest.raises(ce.ExtractError):
        ce._plans(PRICING, {"Plus": {"low"}})
    with pytest.raises(ce.ExtractError):
        ce._plans(PRICING, {"Plus": {"medium", "low"}})


# --- the site map and names ----------------------------------------------------


def test_the_site_map_lists_the_model_pages_only() -> None:
    assert ce.model_slugs(_sitemap("grok-4-7", "cursor-composer-2-5")) == [
        "cursor-composer-2-5",
        "grok-4-7",
    ]
    with pytest.raises(ce.ExtractError):
        ce.model_slugs(_sitemap())


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Claude Opus 5.5", "claude-opus-5-5"),
        ("Opus 5.5", "claude-opus-5-5"),
        ("Composer 2.5", "cursor-composer-2-5"),
        ("GLM-5.3", "glm-5-3"),
        ("GPT-6.2 Sol", "gpt-6-2-sol"),
    ],
)
def test_a_name_and_a_slug_match_spelling_free(a: str, b: str) -> None:
    assert ce._key(a) == ce._key(b)


# --- a refresh -----------------------------------------------------------------


def test_a_refresh_reads_every_page_under_the_catalogs_names() -> None:
    ok: set[str] = set()
    snapshot, review = ce.refresh({}, _fetcher(), CATALOG_NAMES, CATALOG_NAMES, ok)
    assert review == []
    assert snapshot["per_model_effort"] == {
        "GLM-5.3": ["low", "high", "max"],
        "GPT-6.2 Sol": ["low", "medium", "high", "xhigh", "max"],
        "Grok 4.7": ["low", "medium", "high", "xhigh"],
    }
    assert snapshot["default_effort"] == {
        "GLM-5.3": "high",
        "GPT-6.2 Sol": "medium",
        "Grok 4.7": "high",
    }
    assert snapshot["effort_levels"] == ["low", "medium", "high", "xhigh", "max"]
    assert snapshot["plan_effort"] == {"X Subscription Plus": "medium"}
    assert ok == {"models", "plans", "Grok 4.7", "GPT-6.2 Sol", "GLM-5.3", "Composer 2.5"}


def test_a_page_title_the_catalog_lacks_keeps_its_own_name() -> None:
    snapshot, _ = ce.refresh({}, _fetcher(), ["Grok 4.7"], ["Grok 4.7"])
    assert "GLM-5.3" in snapshot["per_model_effort"]


PREVIOUS: dict[str, Any] = {
    "per_model_effort": {"Grok 4.7": ["low", "high"], "Grok 4.6": ["low", "high"]},
    "default_effort": {"Grok 4.7": "low"},
    "plan_effort": {"X Subscription Plus": "low"},
}


def test_a_blip_on_a_page_keeps_its_entry_without_a_review() -> None:
    fetch = _fetcher(fail={_page("grok-4-7"): requests.Timeout("slow")})
    snapshot, review = ce.refresh(PREVIOUS, fetch, CATALOG_NAMES, ["Grok 4.7", "GLM-5.3"])
    assert snapshot["per_model_effort"]["Grok 4.7"] == ["low", "high"]
    assert snapshot["default_effort"]["Grok 4.7"] == "low"
    assert review == []


def test_a_page_that_does_not_parse_keeps_its_entry_and_queues_a_review() -> None:
    pages = dict(PAGES, **{"grok-4-7": "# Grok 4.7\n\nThree effort levels: low and high.\n"})
    ok: set[str] = set()
    snapshot, review = ce.refresh(PREVIOUS, _fetcher(pages), CATALOG_NAMES, ["Grok 4.7"], ok)
    assert snapshot["per_model_effort"]["Grok 4.7"] == ["low", "high"]
    assert [title for title, _ in review] == [
        "chore(cursor-effort): could not read Grok Build's page for Grok 4.7"
    ]
    assert "Grok 4.7" not in ok


def test_a_current_model_whose_page_stops_stating_levels_queues_a_review() -> None:
    _, review = ce.refresh(PREVIOUS, _fetcher(), CATALOG_NAMES, CATALOG_NAMES)
    assert [title for title, _ in review] == [
        'chore(cursor-effort): Grok Build no longer states levels for "Grok 4.6"'
    ]


def test_a_model_the_catalog_just_added_is_not_reported_as_losing_its_dial() -> None:
    """A page's model is kept under the page's own name until the catalog has
    it. The run after that moves the entry to the catalog's name, and that
    rename is not a page that stopped stating levels (#1920, #1921)."""
    page = """# Claude Opus 5.6

Claude Opus 5.6 supports three effort levels: low, medium (default), and high.
"""
    fetch = _fetcher({"claude-opus-5-6": page})
    before, review = ce.refresh({}, fetch, ["Grok 4.7"], ["Grok 4.7"])
    assert list(before["per_model_effort"]) == ["Claude Opus 5.6"]
    assert review == []
    after, review = ce.refresh(before, fetch, ["Opus 5.6"], ["Opus 5.6"])
    assert after["per_model_effort"] == {"Opus 5.6": ["low", "medium", "high"]}
    assert after["default_effort"] == {"Opus 5.6": "medium"}
    assert review == []


def test_a_retired_model_dropping_out_queues_nothing() -> None:
    snapshot, review = ce.refresh(PREVIOUS, _fetcher(), CATALOG_NAMES, ["Grok 4.7"])
    assert review == []
    assert "Grok 4.6" not in snapshot["per_model_effort"]


def test_a_site_map_blip_keeps_everything_without_a_review() -> None:
    fetch = _fetcher(fail={ce.SITEMAP_URL: requests.ConnectionError("down")})
    snapshot, review = ce.refresh(PREVIOUS, fetch, CATALOG_NAMES, CATALOG_NAMES)
    assert snapshot["per_model_effort"] == PREVIOUS["per_model_effort"]
    assert snapshot["plan_effort"] == PREVIOUS["plan_effort"]
    assert review == []


def test_a_site_map_with_no_model_page_keeps_everything_and_queues_a_review() -> None:
    snapshot, review = ce.refresh(
        PREVIOUS, _fetcher(sitemap=_sitemap()), CATALOG_NAMES, CATALOG_NAMES
    )
    assert snapshot["per_model_effort"] == PREVIOUS["per_model_effort"]
    assert [title for title, _ in review] == [
        "chore(cursor-effort): could not read Grok Build's model list"
    ]


def test_plan_settings_that_disagree_keep_the_last_and_queue_a_review() -> None:
    pricing = PRICING.replace("effort is medium", "effort is low")
    ok: set[str] = set()
    snapshot, review = ce.refresh(
        PREVIOUS, _fetcher(pricing=pricing), CATALOG_NAMES, ["Grok 4.7"], ok
    )
    assert snapshot["plan_effort"] == {"X Subscription Plus": "low"}
    assert [title for title, _ in review] == [
        "chore(cursor-effort): could not read Grok Build's plan settings"
    ]
    assert "plans" not in ok


# --- settling review issues ----------------------------------------------------


def test_a_clean_read_settles_its_could_not_read_issue() -> None:
    title = "chore(cursor-effort): could not read Grok Build's page for Grok 4.7"
    assert ce.settled(title, {}, {"Grok 4.7"}, []) is not None
    assert ce.settled(title, {}, set(), []) is None
    assert ce.settled(
        "chore(cursor-effort): could not read Grok Build's model list", {}, {"models"}, []
    )
    assert ce.settled(
        "chore(cursor-effort): could not read Grok Build's plan settings", {}, {"plans"}, []
    )


def test_a_stopped_naming_issue_settles_when_levels_return_or_the_model_retires() -> None:
    title = 'chore(cursor-effort): Grok Build no longer states levels for "Grok 4.6"'
    back = {"per_model_effort": {"Grok 4.6": ["low", "high"]}}
    assert ce.settled(title, back, set(), ["Grok 4.6"]) is not None
    assert ce.settled(title, {}, set(), ["Grok 4.7"]) is not None
    assert ce.settled(title, {}, set(), ["Grok 4.6"]) is None
    assert ce.settled("chore(effort): something else", {}, set(), []) is None


def test_main_writes_the_file_and_appends_what_it_settles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "cursor-effort.json"
    issues = tmp_path / "issues.json"
    issues.write_text(
        json.dumps(
            [
                {
                    "number": 7,
                    "title": "chore(cursor-effort): could not read Grok Build's page for Grok 4.7",
                },
                {"number": 8, "title": "chore(effort): unrelated"},
            ]
        )
    )
    settled = tmp_path / "settled.tsv"
    settled.write_text("3\tan earlier job's line\n")
    monkeypatch.setattr(ce, "fetch_text", _fetcher())
    monkeypatch.setattr(ce, "_catalog_names", lambda: CATALOG_NAMES)
    monkeypatch.setattr(ce, "_current_names", lambda: CATALOG_NAMES)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extract_cursor_effort.py",
            "--output",
            str(output),
            "--open-issues",
            str(issues),
            "--settled",
            str(settled),
        ],
    )
    assert ce.main() == 0
    assert json.loads(output.read_text())["per_model_effort"]["Grok 4.7"] == [
        "low",
        "medium",
        "high",
        "xhigh",
    ]
    lines = settled.read_text().splitlines()
    assert lines[0] == "3\tan earlier job's line"
    assert [line.split("\t")[0] for line in lines[1:]] == ["7"]


# --- the committed snapshot ----------------------------------------------------


def test_the_committed_snapshot_is_well_formed() -> None:
    snap = json.loads((UPDATE_DIR / "cursor-effort.json").read_text())
    order = build_catalog.LEVEL_ORDER
    models = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())["models"]
    by_key = {ce._key(m["name"]): m["name"] for m in models}
    # A model the catalog added this week may still carry the page's title: the
    # snapshot was read before the catalog had it, and the daily refresh
    # respells it (Opus 5.6, 2026-12-23). build_catalog matches either way.
    cutoff = dt.date.today() - dt.timedelta(days=7)
    new = {
        ce._key(m["name"])
        for m in models
        if m.get("added_on") and dt.date.fromisoformat(m["added_on"]) >= cutoff
    }
    assert snap["per_model_effort"], "the reader found no model with levels"
    for name, levels in snap["per_model_effort"].items():
        # A model the catalog lacks keeps its page's title; one it has is
        # keyed by the catalog's spelling, which build_catalog matches on.
        if ce._key(name) not in new:
            assert by_key.get(ce._key(name), name) == name, name
        assert levels == sorted(set(levels), key=order.index), name
    assert {"Grok 4.7", "GPT-6.2 Sol"} <= set(snap["per_model_effort"])
    for name, default in snap["default_effort"].items():
        assert default in snap["per_model_effort"][name], name
    assert snap["effort_levels"] == sorted(
        {lv for levels in snap["per_model_effort"].values() for lv in levels}, key=order.index
    )
    for tier, level in snap["plan_effort"].items():
        assert tier in cx.POOL_PLANS and level in order, tier


def test_the_daily_default_effort_job_refreshes_and_ships_it() -> None:
    workflow = (REPO_ROOT / ".github" / "workflows" / "update-default-efforts.yml").read_text()
    assert "update/extract_cursor_effort.py" in workflow
    assert workflow.count("update/cursor-effort.json") >= 2
    import importlib

    scripts = REPO_ROOT / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    security_catalog = importlib.import_module("security_catalog")
    assert "update/cursor-effort.json" in security_catalog.DATA_PATHS


def test_a_page_titled_by_the_id_goes_by_the_catalogs_name() -> None:
    """Grok Build titles a page "GLM 5.3" by the id after the catalog renames
    the model: its levels land under the new name, and a blip keeps them."""
    ids = {"glm-5.3": "GLM Flagship"}
    names = ["Grok 4.7", "GPT-6.2 Sol", "GLM Flagship"]
    snapshot, review = ce.refresh({}, _fetcher(), names, names, None, ids)
    assert snapshot["per_model_effort"]["GLM Flagship"] == ["low", "high", "max"]
    assert "GLM-5.3" not in snapshot["per_model_effort"] and review == []
    fetch = _fetcher(fail={_page("glm-5-3"): requests.Timeout("slow")})
    kept, review = ce.refresh(snapshot, fetch, names, names, None, ids)
    assert kept["per_model_effort"]["GLM Flagship"] == ["low", "high", "max"] and review == []
