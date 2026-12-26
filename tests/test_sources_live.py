"""Live integration tests for each upstream source.

These tests hit real URLs. They guard against the highest-probability
project failure: an upstream provider changing how they serve data,
after which the Monday refresh would silently produce stale or empty
docs. A failure here means a real upstream regression, not a project
bug — the fix is usually adjusting `update/sources.json` or a parser
helper.

Network blips are absorbed by retry-with-backoff. Validation failures
are hard fails because they represent real shape changes.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import pytest
import requests
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "update"))

import update_models as um  # noqa: E402

SOURCES = json.loads((REPO_ROOT / "update" / "sources.json").read_text())
SOURCE_LIST: list[tuple[str, dict]] = [("pricing", SOURCES["pricing"])]
SOURCE_LIST.extend(("benchmark", s) for s in SOURCES["benchmarks"])


def _retry_fetch(url: str, attempts: int = 3) -> str:
    last_exc: Exception | None = None
    for i in range(attempts):
        try:
            return um.fetch(url)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            last_exc = exc
            time.sleep(2**i)
    assert last_exc is not None
    raise last_exc


@pytest.fixture(scope="module")
def cursor_md() -> str:
    return _retry_fetch(SOURCES["pricing"]["url"])


@pytest.fixture(scope="module")
def aider_yaml_raw() -> str:
    aider = next(s for s in SOURCES["benchmarks"] if "Aider" in s["name"])
    return _retry_fetch(aider["url"])


@pytest.mark.parametrize(
    "kind,src",
    SOURCE_LIST,
    ids=[src["name"] for _, src in SOURCE_LIST],
)
def test_source_passes_full_pipeline(kind: str, src: dict) -> None:
    """Each source must fetch, normalize/transform, and pass its
    validate rules.

    This is the canonical "is the data being obtained" check — it runs
    the exact same pipeline the weekly refresh runs (including any
    `transform` registered in update_models.TRANSFORMS), so a pass here
    means Monday's refresh will receive non-empty content for this
    source.
    """
    if src.get("transform") == "aa_api" and not os.environ.get("AA_API_KEY"):
        pytest.skip(
            "AA_API_KEY not set; skipping live AA API check. The weekly "
            "cron must have AA_API_KEY in its environment for this "
            "source to fetch."
        )
    transform_name = src.get("transform")
    if transform_name:
        content = um.TRANSFORMS[transform_name](src["url"])
    else:
        raw = _retry_fetch(src["url"])
        max_bytes = src.get("max_bytes", um.DEFAULT_MAX_BYTES)
        content = um.normalize_content(raw, max_bytes)
    reason = um.validate_content(content, src.get("validate"))
    assert reason is None, f"{src['name']} failed validation: {reason}"
    assert content.strip(), f"{src['name']} normalized to empty content"


# One priced model per line: a bullet since Grok Build's page (2026-12), a
# table row before.
_CURSOR_PRICE_LINE = re.compile(
    r"^(?:[*-]\s+.+?\s+\([^()]+\):\s+input\s|\|[^|\n]+\|\s*"
    r"(?:Anthropic|Cursor|Google|OpenAI|xAI|Moonshot|SpaceXSI)\s*\|)",
    re.MULTILINE,
)


def test_cursor_md_prices_claude_models(cursor_md: str) -> None:
    """Anchor assertion on Cursor pricing: catches a moved page, a new
    format, or Claude models leaving it. Since 2026-12 the URL redirects to
    Grok Build's page (docs.grok.com), headed "Models & pricing"."""
    assert re.search(r"^# Models & pricing\s*$", cursor_md, re.MULTILINE | re.IGNORECASE), (
        "H1 missing — Cursor docs page may have moved"
    )
    assert re.search(
        r"^[*-]\s+Claude [^(\n]+\(Anthropic\):\s+input \$[\d.]+/M", cursor_md, re.MULTILINE
    ), "no Claude model priced as a bullet — the pricing format may have changed"


def test_cursor_md_has_at_least_20_priced_models(cursor_md: str) -> None:
    """Sanity check on catalog size: fewer than 20 priced lines means the
    pricing list is partly missing, e.g. a section failed to render."""
    lines = _CURSOR_PRICE_LINE.findall(cursor_md)
    assert len(lines) >= 20, f"Expected at least 20 priced models, found {len(lines)}"


def test_cursor_md_price_lines_carry_every_rate(cursor_md: str) -> None:
    """Each bullet names all four rates, which the curation pass reads: a
    format that drops one would leave prices unverified."""
    bullets = re.findall(r"^[*-]\s+.+?\([^()]+\):\s+(input .+)$", cursor_md, re.MULTILINE)
    assert bullets, "no priced bullets found"
    for rates in bullets:
        assert re.fullmatch(
            r"input [^,]+, cache write [^,]+, cache read [^,]+, output [^,]+", rates.strip()
        ), rates


def test_aider_yaml_loads_with_recent_entries(aider_yaml_raw: str) -> None:
    """Aider's YAML must load and contain the expected keys.
    Catches repo restructure or schema rename in the upstream YAML.
    """
    data = yaml.safe_load(aider_yaml_raw)
    assert isinstance(data, list), "Expected a YAML list of leaderboard entries"
    assert len(data) >= 50, f"Expected at least 50 entries, got {len(data)}"
    sample = data[0]
    for required in ("model", "pass_rate_2"):
        assert required in sample, f"Aider entry missing required key '{required}': {sample}"


# ---------------------------------------------------------------------------
# Anchor assertions for raw-data benchmark sources. These mirror the depth
# of the Cursor/Aider checks above: not just "did the URL respond" but "is
# the data shape we depend on still present." A failure here means the
# upstream file moved, was renamed, or had its schema changed — adjust the
# corresponding entry in update/sources.json or the matching transform in
# update/update_models.py.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def mmmu_json() -> dict:
    src = next(s for s in SOURCES["benchmarks"] if "MMMU" in s["name"])
    return json.loads(_retry_fetch(src["url"]))


@pytest.fixture(scope="module")
def swebench_json() -> dict:
    src = next(s for s in SOURCES["benchmarks"] if "SWE-bench" in s["name"])
    return json.loads(_retry_fetch(src["url"]))


def test_mmmu_has_validation_overall_scores(mmmu_json: dict) -> None:
    """MMMU JSON must keep the `validation.overall` shape we read.
    Catches a schema rename or split rename in the github.io repo.
    """
    entries = mmmu_json.get("leaderboardData")
    assert isinstance(entries, list) and len(entries) >= 30, (
        f"Expected ≥30 leaderboard entries, got {len(entries) if entries else 0}"
    )
    sample = entries[0]
    assert "info" in sample and "validation" in sample, (
        f"Entry missing required keys (info/validation): {sample}"
    )
    assert "overall" in sample["validation"], (
        f"Entry validation missing 'overall' score: {sample['validation']}"
    )


def test_swebench_has_verified_split_with_resolved_field(swebench_json: dict) -> None:
    """SWE-bench's data file must keep the Verified split with `resolved`
    as the score field. Catches split renames or score-field renames.
    """
    boards = swebench_json.get("leaderboards")
    assert isinstance(boards, list), "Expected leaderboards list at top level"
    names = {lb.get("name") for lb in boards}
    assert "Verified" in names, f"'Verified' split missing; saw: {names}"
    verified = next(lb for lb in boards if lb["name"] == "Verified")
    results = verified.get("results", [])
    assert len(results) >= 50, f"Verified has only {len(results)} results"
    assert "resolved" in results[0], (
        f"Verified result missing 'resolved' field: {list(results[0].keys())}"
    )


def test_lmarena_parquet_loads_with_expected_schema() -> None:
    """LMArena's HF parquet must keep the columns we read in the
    transform. Catches a schema change in the dataset (e.g. rename of
    `model_name` or `rating`).
    """
    pq = pytest.importorskip("pyarrow.parquet")
    src = next(s for s in SOURCES["benchmarks"] if "LMArena" in s["name"])
    body = um.fetch_bytes(src["url"])
    table = pq.read_table(__import__("io").BytesIO(body))
    required = {
        "model_name",
        "organization",
        "rating",
        "rank",
        "category",
        "leaderboard_publish_date",
    }
    missing = required - set(table.column_names)
    assert not missing, f"LMArena parquet missing columns: {missing}"
    assert table.num_rows >= 100, f"LMArena parquet has only {table.num_rows} rows"


def test_lmarena_transform_produces_every_board_it_is_configured_to_keep() -> None:
    """End-to-end smoke of the LMArena transform: EVERY (subset, category)
    in the transform's own keep map must come back with rows.

    Derived from the keep map rather than a literal list, so retiring a board
    is a one-line config edit instead of a test that goes red on a change
    that is not a regression. What it still catches is what it should: a
    sibling-subset URL going 404, and a board silently emitting nothing
    (the 2026-09 webdev case — see tests/test_lmarena_transform.py).
    """
    src = next(s for s in SOURCES["benchmarks"] if "LMArena" in s["name"])
    payload = json.loads(um.TRANSFORMS[src["transform"]](src["url"]))
    rows = payload.get("leaderboard", [])
    assert rows, "LMArena transform produced no leaderboard rows"
    pairs = {(r["subset"], r["category"]) for r in rows}
    configured = set(um.LMARENA_KEEP)
    missing = configured - pairs
    assert not missing, (
        f"LMArena transform kept no rows for {sorted(missing)}. Either the "
        f"subset URL is failing, or that board's category was renamed "
        f"upstream — check update/update_models.py's LMARENA_KEEP."
    )


@pytest.mark.skipif(
    not os.environ.get("AA_API_KEY"),
    reason="AA_API_KEY not set; skipping AA-specific live checks.",
)
def test_aa_filtered_payload_intersects_cursor_catalog() -> None:
    """The AA transform intersects the API response with Cursor's
    pricing catalog. Verify it (a) keeps the headline current models
    we track, (b) drops obviously off-catalog entries (Llama, Gemma,
    open-weight families), and (c) stays well under the prompt
    budget. Catches a regression in the Cursor markdown row regex
    (e.g. a row format change) or in _name_tokens drift.
    """
    src = next(s for s in SOURCES["benchmarks"] if "Artificial" in s["name"])
    content = um.TRANSFORMS[src["transform"]](src["url"])
    payload = json.loads(content)
    assert isinstance(payload, list) and len(payload) >= 30, (
        f"Expected ≥30 filtered AA models, got {len(payload) if hasattr(payload, '__len__') else '?'}"
    )
    assert len(content) < 200_000, (
        f"Filtered AA payload is {len(content)} bytes; expected <200 KB. "
        "If this fires, the Cursor-intersect filter likely stopped working."
    )
    slugs = {(m.get("slug") or "").lower() for m in payload}
    names = {(m.get("name") or "").lower() for m in payload}
    # At least one variant of each headline frontier model must survive.
    for needle in ("claude-opus-4-7", "gpt-5-5", "gemini-3-1-pro"):
        assert any(needle in s for s in slugs), (
            f"Filtered AA payload is missing any '{needle}' variant"
        )
    # Open-weight families that aren't in Cursor pricing must NOT survive.
    for excluded in ("llama-3", "llama-4", "gemma-", "gpt-oss-"):
        assert not any(excluded in s for s in slugs), (
            f"Filtered AA payload still contains '{excluded}' models — "
            "filter is letting non-Cursor models through"
        )
    del names  # silence ruff if needed; kept for future probes


def test_tau2_manifest_has_active_submissions() -> None:
    """τ²-bench manifest must list submissions in the expected
    bucket names. Catches an upstream rename of submission folders or
    a path change to /web/leaderboard/public/submissions/.
    """
    src = next(s for s in SOURCES["benchmarks"] if "Sierra" in s["name"])
    manifest = json.loads(_retry_fetch(src["url"]))
    assert "submissions" in manifest, f"manifest missing 'submissions': {list(manifest)}"
    assert len(manifest["submissions"]) >= 5, (
        f"Expected ≥5 active τ²-bench submissions, got {len(manifest['submissions'])}"
    )


def test_tau2_transform_produces_scored_submissions() -> None:
    """End-to-end smoke of the τ²-bench transform: each submission in
    the active bucket must include results with at least one of
    airline / retail / banking_knowledge populated.
    """
    src = next(s for s in SOURCES["benchmarks"] if "Sierra" in s["name"])
    payload = json.loads(um.TRANSFORMS[src["transform"]](src["url"]))
    subs = payload.get("submissions") or []
    assert subs, "τ²-bench transform produced no submissions"
    domains_seen: set[str] = set()
    for sub in subs:
        results = sub.get("results") or {}
        domains_seen.update(results.keys())
    expected = {"airline", "retail"}
    missing = expected - domains_seen
    assert not missing, f"τ²-bench transform never saw domains {missing}; saw: {domains_seen}"


def test_livecodebench_aggregate_ranks_models() -> None:
    """End-to-end smoke of the LiveCodeBench transform: must produce
    ≥10 ranked models, each with a numeric pass1_overall.
    """
    src = next(s for s in SOURCES["benchmarks"] if "LiveCodeBench" in s["name"])
    rows = json.loads(um.TRANSFORMS[src["transform"]](src["url"]))
    assert len(rows) >= 10, f"Expected ≥10 ranked models, got {len(rows)}"
    for row in rows:
        assert isinstance(row.get("pass1_overall"), (int, float)), (
            f"pass1_overall not numeric: {row}"
        )
    overalls = [r["pass1_overall"] for r in rows]
    assert overalls == sorted(overalls, reverse=True), (
        "LiveCodeBench rows are not sorted by pass1_overall descending"
    )


def test_extract_cursor_models_live_fetches_and_maps() -> None:
    """extract_cursor_models.fetch_text must succeed against the live .md URL
    (guards against content-negotiation 404s that only surface without --input)."""
    import extract_cursor_models as cx

    md = cx.fetch_text(cx.pricing_url())
    ids = cx.cursor_ids(md, (REPO_ROOT / "docs" / "model-selector.txt").read_text())
    assert len(ids) >= 15, f"Expected >=15 catalogued Cursor models, got {len(ids)}: {ids}"


def test_extract_cursor_plans_live_reads_the_included_models() -> None:
    """Grok Build's page names the models The X Subscription's weekly pool
    covers ("The pool covers Grok 4.7, ..."); a reworded sentence would freeze
    the X Subscription plans' lists in update/plan-models.json."""
    import extract_cursor_models as cx

    md = cx.fetch_text(cx.pricing_url())
    assert len(cx.included_names(md)) >= 2, cx.included_names(md)
    found = cx.plan_models(
        md,
        (REPO_ROOT / "docs" / "model-selector.txt").read_text(),
        (REPO_ROOT / "docs" / "model-tier-cost-scale.md").read_text(),
    )
    assert found is not None and set(found) == set(cx.POOL_PLANS), found
    for models in found.values():
        assert [m for m in models if m.startswith("grok-")], models
        assert not [m for m in models if m.startswith("claude-")], models


def test_extract_cursor_effort_live_reads_every_model_page() -> None:
    """Grok Build's model pages state each model's effort levels, and the
    Grok pages say Plus fixes them at the level the plan bullet names; a
    reworded sentence or a moved site map would freeze update/cursor-effort.json
    while the refresh keeps the last file."""
    import extract_cursor_effort as ce

    catalog = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())
    names = [m["name"] for m in catalog["models"]]
    ok: set[str] = set()
    snapshot, review = ce.refresh({}, ce.fetch_text, names, names, ok)
    assert review == [], review
    assert {"models", "plans"} <= ok
    assert len(snapshot["per_model_effort"]) >= 10, snapshot["per_model_effort"]
    grok = [name for name in snapshot["per_model_effort"] if name.startswith("Grok ")]
    assert grok, snapshot["per_model_effort"]
    assert set(snapshot["plan_effort"]) == {"X Subscription Plus"}, snapshot["plan_effort"]
    # The Grok pages' "On Plus … fixed at <level> effort" sentences were read
    # and agree with the plan bullet (a disagreement would have queued a review).
    page = ce.fetch_text(f"{ce.MODEL_PAGE_PREFIX}grok-4-7.md")
    assert ce.page_plan_efforts(page).get("Plus") == snapshot["plan_effort"]["X Subscription Plus"]


def test_extract_copilot_models_live_fetches_and_maps() -> None:
    """GitHub's docs serve the Copilot pricing article as Markdown through the
    article API; a moved page or a reshaped table would leave the copilot
    method frozen while the refresh fails open."""
    import extract_copilot_models as cp

    md = cp.fetch_text()
    ids = cp.copilot_ids(md, (REPO_ROOT / "docs" / "model-selector.txt").read_text())
    assert len(ids) >= 10, f"Expected >=10 catalogued Copilot models, got {len(ids)}: {ids}"


def test_extract_copilot_plans_live_reads_the_per_plan_table() -> None:
    """GitHub's supported-models article marks each model "Included" or "Not
    included" per plan; a reshaped table would freeze update/plan-models.json
    while the refresh keeps the last file."""
    import extract_copilot_models as cp

    md = cp.fetch_text(cp.PLANS_URL)
    tiers = cp.copilot_tiers((REPO_ROOT / "docs" / "model-tier-cost-scale.md").read_text())
    found = cp.plan_models(md, (REPO_ROOT / "docs" / "model-selector.txt").read_text(), tiers)
    assert found is not None and set(tiers) <= set(found), found
    pro = found["Copilot Pro"]
    assert pro, "Copilot Pro should run fewer models than the copilot method offers"
    assert not [m for m in pro if m.startswith("claude-opus")], pro


def test_extract_claude_plans_live_reads_fable_per_plan() -> None:
    """Anthropic's article says per plan whether its usage limits include
    Fable; a moved page or a reworded bullet would freeze the Claude plans'
    lists in update/plan-models.json while the refresh keeps the last file.
    Which way each plan is marked is Anthropic's to change."""
    import extract_claude_plans as ecp

    marks = ecp.fable_marks(ecp.fetch_text(ecp.PLANS_URL))
    assert set(marks) == set(ecp.TIER_WORDS), marks


def test_mistral_models_page_still_prices_the_catalogs_mistral_models() -> None:
    """update/extract_mistral_catalog.py reads each model's structured record
    on docs.mistral.ai/models (the page's server-rendered data). A page that
    stops shipping those records, or stops pricing the catalog's Mistral
    models, would freeze Mistral's prices: the reader fails and the refresh
    keeps the committed snapshot."""
    import extract_mistral_catalog as emc
    from discovery import carried_ids

    snapshot = emc.build_snapshot(
        emc.fetch_text(emc.DOCS_URL),
        source_url=emc.DOCS_URL,
        selector_text=emc.SELECTOR_PATH.read_text(),
        carried=carried_ids(),
    )
    models = snapshot["models"]
    assert isinstance(models, list) and len(models) >= 2, models
    assert all(m["input_price_per_1m"] > 0 and m["output_price_per_1m"] > 0 for m in models)
