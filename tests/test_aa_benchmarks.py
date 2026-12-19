"""update/fetch_aa_benchmarks.py — the structured benchmark layer.

Pure tests over build(): the join from catalog ids to Artificial Analysis
rows through update/aa-model-map.json, and the two failure-tolerant edges
(a catalog id missing from the map, a mapped slug AA no longer serves) that
must be REPORTED, not fatal, so a cron-added model degrades to dashes on
/models instead of stalling the refresh.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "update") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "update"))
from build_catalog import _parse_attrs  # noqa: E402
from selector_re import MODEL_RE  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "fetch_aa_benchmarks", REPO_ROOT / "update" / "fetch_aa_benchmarks.py"
)
assert _spec is not None and _spec.loader is not None
fab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fab)

NOW = dt.datetime(2026, 9, 21, 22, 0, tzinfo=dt.timezone.utc)

AA = [
    {
        "id": "u1",
        "name": "Claude Opus 5 (Adaptive Reasoning, Max Effort)",
        "slug": "claude-opus-5",
        "release_date": "2026-08-05",
        "model_creator": {"name": "Anthropic"},
        "evaluations": {"artificial_analysis_intelligence_index": 50.8, "hle": 0.549, "lcr": None},
        "median_output_tokens_per_second": 58.29,
        "median_time_to_first_token_seconds": 30.1,
    },
    {
        "id": "u2",
        "name": "Some other model",
        "slug": "other-model",
        "model_creator": {"name": "X"},
        "evaluations": {"artificial_analysis_intelligence_index": 10.0},
        "median_output_tokens_per_second": 0,
        "median_time_to_first_token_seconds": 0,
    },
]


def test_build_joins_mapped_rows_and_keeps_every_evaluation() -> None:
    doc = fab.build(["claude-opus-5"], {"claude-opus-5": "claude-opus-5"}, AA, now=NOW)
    assert doc["schema_version"] == fab.SCHEMA_VERSION
    assert doc["generated_at_utc"] == "2026-09-21T22:00:00Z"
    assert doc["model_count"] == 1
    row = doc["models"]["claude-opus-5"]
    assert row["aa_slug"] == "claude-opus-5"
    assert row["aa_creator"] == "Anthropic"
    # Nulls are preserved (a column the web may add later, without a re-fetch).
    assert row["evaluations"] == {
        "artificial_analysis_intelligence_index": 50.8,
        "hle": 0.549,
        "lcr": None,
    }
    assert row["median_output_tokens_per_second"] == 58.29
    assert doc["source"]["url"] == "https://artificialanalysis.ai/"
    assert doc["unmapped"] == [] and doc["missing_slugs"] == []


def test_null_map_entry_means_confirmed_unmeasured_not_unmapped() -> None:
    doc = fab.build(["codestral"], {"codestral": None}, AA, now=NOW)
    assert doc["models"] == {}
    assert doc["unmapped"] == []


def test_missing_map_entry_is_reported_not_fatal() -> None:
    doc = fab.build(
        ["brand-new-model", "claude-opus-5"], {"claude-opus-5": "claude-opus-5"}, AA, now=NOW
    )
    assert doc["unmapped"] == ["brand-new-model"]
    assert set(doc["models"]) == {"claude-opus-5"}


def test_retired_slug_is_reported_not_fatal() -> None:
    doc = fab.build(["opus-4.7"], {"opus-4.7": "claude-opus-4-7"}, AA, now=NOW)
    assert doc["models"] == {}
    assert doc["missing_slugs"] == ["opus-4.7 -> claude-opus-4-7"]


def test_a_row_that_names_a_different_model_is_left_out_and_reported() -> None:
    """A wrong map entry would put another model's scores under this name, so
    the row degrades to dashes and the PR body names the entry."""
    mapping = {"claude-opus-5": "claude-opus-5", "sonnet-5": "claude-opus-5"}
    doc = fab.build(
        ["claude-opus-5", "sonnet-5"],
        mapping,
        AA,
        now=NOW,
        names={"claude-opus-5": "Opus 5", "sonnet-5": "Sonnet 5"},
    )
    assert set(doc["models"]) == {"claude-opus-5"}
    assert doc["mismatched"] == [
        "sonnet-5 -> claude-opus-5 (Claude Opus 5 (Adaptive Reasoning, Max Effort))"
    ]


def test_a_row_keeping_a_version_the_catalog_name_dropped_still_joins() -> None:
    aa = [{"id": "1", "slug": "gemini-4-carbon", "name": "Gemini 4 Carbon (high)"}]
    ids = {"gemini-4-carbon": "gemini-4-carbon"}
    names = {"gemini-4-carbon": "Gemini Carbon"}
    doc = fab.build(["gemini-4-carbon"], ids, aa, now=NOW, names=names)
    assert doc["mismatched"] == [] and "gemini-4-carbon" in doc["models"]


def test_names_model_matches_whole_version_tokens_and_model_words() -> None:
    ok = [
        ("Sonnet 5.5", "Claude Sonnet 5.5 (Adaptive Reasoning, Max Effort, Default Fallback)"),
        ("Haiku 4.5", "Claude 4.5 Haiku (Reasoning)"),
        ("Gemini 3 Flash", "Gemini 3 Flash Preview (Reasoning)"),
        ("DeepSeek-V4-Pro", "DeepSeek V4 Pro 0813 (Reasoning, Max Effort)"),
        ("GPT-5.1 Codex Mini", "GPT-5.1 Codex mini (high)"),
        ("gpt-oss-120b", "gpt-oss-120b (high)"),
    ]
    for catalog_name, aa_name in ok:
        assert fab.names_model(catalog_name, aa_name), (catalog_name, aa_name)
    wrong = [
        ("Sonnet 5", "Claude Sonnet 5.5 (Adaptive Reasoning, Max Effort)"),
        ("Opus 5.5", "Claude Sonnet 5.5 (Adaptive Reasoning, Max Effort)"),
        ("Gemini 3 Pro", "Gemini 3.1 Pro Preview"),
        ("GPT-5", "GPT-5 mini (high)"),
        ("GPT-5", "GPT-5.5 (xhigh)"),
    ]
    for catalog_name, aa_name in wrong:
        assert not fab.names_model(catalog_name, aa_name), (catalog_name, aa_name)


def test_committed_rows_name_their_catalog_model() -> None:
    """Every committed row is AA's figure for the model it sits under — the
    guarantee behind reading a surprising score as AA's, not a join slip."""
    doc = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())
    names = {
        m["id"]: m["name"]
        for m in json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())["models"]
    }
    for cid, row in doc["models"].items():
        if cid in names:
            spellings = (names[cid], cid.replace("-", " "))  # AA may keep a dropped version
            assert any(fab.names_model(s, row["aa_name"]) for s in spellings), (cid, row["aa_name"])


def test_stable_fields_ignore_the_timestamp_only() -> None:
    a = fab.build(["claude-opus-5"], {"claude-opus-5": "claude-opus-5"}, AA, now=NOW)
    b = fab.build(
        ["claude-opus-5"],
        {"claude-opus-5": "claude-opus-5"},
        AA,
        now=NOW + dt.timedelta(days=1),
    )
    assert a != b
    assert fab.stable_fields(a) == fab.stable_fields(b)


def test_committed_layer_matches_the_committed_map_and_catalog() -> None:
    """docs/benchmarks.json must be keyed by CURRENT catalog ids through the
    committed map — a renamed catalog id would otherwise ship a silent gap."""
    doc = json.loads((REPO_ROOT / "docs" / "benchmarks.json").read_text())
    mapping = json.loads((REPO_ROOT / "update" / "aa-model-map.json").read_text())
    catalog_ids = {
        m["id"] for m in json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())["models"]
    }
    # A retired model (update/supersede.py) leaves catalog.json but keeps its
    # measurements until the map drops it; it is still a real catalog id.
    retired_ids = {
        attrs["id"]
        for m in MODEL_RE.finditer((REPO_ROOT / "docs" / "model-selector.txt").read_text())
        if (attrs := _parse_attrs(m.group(1))).get("retired-on") and attrs.get("id")
    }
    assert set(doc["models"]) <= catalog_ids | retired_ids
    for cid, row in doc["models"].items():
        # The headline is the top measured effort: the mapped row, or that
        # row's `<slug>-<level>` sibling when AA's default is a lower level.
        assert row["aa_slug"] in (mapping.get(cid), f"{mapping.get(cid)}-{row['aa_effort']}")
    assert doc["model_count"] == len(doc["models"]) > 0
    assert doc["source"]["url"] == "https://artificialanalysis.ai/"


# --------------------------------------------------------------------------- #
# Auto-map: a new catalog id links itself to an exact AA slug match
# --------------------------------------------------------------------------- #

_AA = [
    {"slug": "claude-opus-5-5"},
    {"slug": "grok-4-7"},
    {"slug": "gpt-5-high"},
    {"slug": "codestral-2508"},
]


def test_a_new_id_with_an_exact_slug_match_is_mapped() -> None:
    added = fab.auto_map(["claude-opus-5-5", "grok-4.7"], {}, _AA)
    assert added == {"claude-opus-5-5": "claude-opus-5-5", "grok-4.7": "grok-4-7"}


def test_anything_short_of_exact_stays_unmapped() -> None:
    """`gpt-5` is not `gpt-5-high`, and `codestral` is not `codestral-2508`:
    close is a person's call, so those stay on the unmapped list."""
    assert fab.auto_map(["gpt-5", "codestral"], {}, _AA) == {}


def test_an_existing_entry_is_never_touched() -> None:
    """A deliberate `null` (AA has not measured it) and an explicit slug both
    stand, even when an exact match exists."""
    mapping = {"claude-opus-5-5": None, "grok-4.7": "grok-4-6"}
    assert fab.auto_map(["claude-opus-5-5", "grok-4.7"], mapping, _AA) == {}


def test_save_map_keeps_the_files_layout(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "aa-model-map.json"
    path.write_text(json.dumps({"_comment": "keep me", "b": "b", "a": None}, indent=2) + "\n")
    monkeypatch.setattr(fab, "MAP_PATH", path)
    fab.save_map({"b": "b", "a": None, "c": "c-1"})
    assert list(json.loads(path.read_text())) == ["_comment", "a", "b", "c"]
    assert json.loads(path.read_text())["_comment"] == "keep me"


def test_aa_effort_reads_the_level_from_the_name() -> None:
    assert fab.aa_effort("GPT-6 Luna (Xhigh)") == "xhigh"
    assert fab.aa_effort("Claude Sonnet 5.5 (Max, Default Fallback)") == "max"
    assert fab.aa_effort("Claude Opus 5 (Adaptive Reasoning, Max Effort)") == "max"
    assert fab.aa_effort("Gemini 3.8 Flash (High)") == "high"
    assert fab.aa_effort("Gemini 3 Flash Preview (Reasoning)") is None
    assert fab.aa_effort("GPT-6 Luna (Non-reasoning)") is None
    assert fab.aa_effort("Mistral Small 4") is None


def _level_row(slug: str, name: str, aa: float) -> dict[str, object]:
    return {
        "id": slug,
        "name": name,
        "slug": slug,
        "model_creator": {"name": "Anthropic"},
        "evaluations": {"artificial_analysis_intelligence_index": aa, "lcr": None},
        "median_output_tokens_per_second": 0,
    }


def test_build_carries_the_models_rows_at_its_other_efforts() -> None:
    aa = [
        *AA,
        _level_row("claude-opus-5-xhigh", "Claude Opus 5 (Xhigh)", 49.0),
        _level_row("claude-opus-5-low", "Claude Opus 5 (Low)", 40.0),
        # Another model whose slug starts with this one's, and a level row whose
        # name names another model: neither is Opus 5's.
        _level_row("claude-opus-5-5-xhigh", "Claude Opus 5.5 (Xhigh)", 56.0),
        _level_row("claude-opus-5-medium", "Claude Haiku 5 (Medium)", 30.0),
        # The non-reasoning row is not an effort on the model's dial.
        _level_row("claude-opus-5-non-reasoning", "Claude Opus 5 (Non-reasoning)", 20.0),
    ]
    doc = fab.build(
        ["claude-opus-5"],
        {"claude-opus-5": "claude-opus-5"},
        aa,
        now=NOW,
        names={"claude-opus-5": "Opus 5"},
    )
    row = doc["models"]["claude-opus-5"]
    assert row["aa_effort"] == "max"
    assert sorted(row["effort_variants"]) == ["low", "xhigh"]
    xhigh = row["effort_variants"]["xhigh"]
    assert xhigh["aa_slug"] == "claude-opus-5-xhigh"
    # Only measured figures ride along on a level row.
    assert xhigh["evaluations"] == {"artificial_analysis_intelligence_index": 49.0}


def test_the_headline_is_the_top_effort_aa_measured() -> None:
    """AA's default row for Grok 4.6 is High though it measured XHigh: the
    headline re-bases on XHigh, and the default row becomes a level."""
    aa = [
        {**_level_row("grok-4-6", "Grok 4.6 (High)", 44.3), "model_creator": {"name": "xAI"}},
        _level_row("grok-4-6-xhigh", "Grok 4.6 (Xhigh)", 44.2),
        _level_row("grok-4-6-low", "Grok 4.6 (Low)", 35.1),
    ]
    doc = fab.build(
        ["grok-4.6"], {"grok-4.6": "grok-4-6"}, aa, now=NOW, names={"grok-4.6": "Grok 4.6"}
    )
    row = doc["models"]["grok-4.6"]
    assert (row["aa_effort"], row["aa_slug"]) == ("xhigh", "grok-4-6-xhigh")
    assert row["evaluations"]["artificial_analysis_intelligence_index"] == 44.2
    assert list(row["effort_variants"]) == ["low", "high"]
    assert row["effort_variants"]["high"]["aa_slug"] == "grok-4-6"


INDEX = "artificial_analysis_intelligence_index"
HELD_DAY = dt.date(2026, 10, 28)


def _layer(index: dict[str, float | None], variant_index: float | None = None) -> dict[str, Any]:
    """A benchmark layer: one row per id with its AA Index and HLE, and an
    xhigh effort row on `m0`."""
    models: dict[str, Any] = {
        mid: {"aa_name": mid, "evaluations": {INDEX: value, "hle": 0.5}, "effort_variants": {}}
        for mid, value in index.items()
    }
    if variant_index is not None:
        models["m0"]["effort_variants"] = {"xhigh": {"evaluations": {INDEX: variant_index}}}
    return {"model_count": len(models), "models": models}


def test_a_collapsed_evaluation_keeps_the_committed_figures_on_one_scale() -> None:
    """#1312: AA re-scored its Index for some models (on a new scale) and
    returned null for the rest. Every model keeps its committed figure, effort
    rows included, and the other evaluations still refresh."""
    committed = _layer({f"m{i}": 40.0 + i for i in range(8)}, variant_index=38.0)
    fresh = _layer({"m0": 30.0, "m1": 31.0, **{f"m{i}": None for i in range(2, 8)}}, 29.0)
    fresh["models"]["m0"]["evaluations"]["hle"] = 0.6
    held = fab.hold_collapsed(fresh, committed, HELD_DAY)
    assert held == {INDEX: {"since": "2026-10-28", "measured": 8, "lost": 6}}
    assert fresh["held"] == held
    assert [fresh["models"][f"m{i}"]["evaluations"][INDEX] for i in range(8)] == [
        40.0 + i for i in range(8)
    ]
    assert fresh["models"]["m0"]["effort_variants"]["xhigh"]["evaluations"] == {INDEX: 38.0}
    assert fresh["models"]["m0"]["evaluations"]["hle"] == 0.6


def test_a_model_new_to_a_held_evaluation_waits_with_it() -> None:
    committed = _layer({f"m{i}": 40.0 for i in range(8)})
    fresh = _layer({"m0": 30.0, **{f"m{i}": None for i in range(1, 8)}, "new": 25.0})
    fab.hold_collapsed(fresh, committed, HELD_DAY)
    # Its figure is on the new scale; it ships when the hold lifts.
    assert fresh["models"]["new"]["evaluations"][INDEX] is None


def test_ordinary_churn_and_retired_rows_are_not_a_collapse() -> None:
    committed = _layer({f"m{i}": 40.0 for i in range(12)})
    # Four rows left with their models' retirement (not losses), and two of
    # the eight that stayed lose it: a quarter, not more.
    fresh = _layer({**{f"m{i}": 41.0 for i in range(6)}, "m6": None, "m7": None})
    before = json.loads(json.dumps(fresh))
    assert fab.hold_collapsed(fresh, committed, HELD_DAY) == {}
    assert fresh == before


def test_a_hold_lifts_when_coverage_recovers_or_after_its_days() -> None:
    committed = {
        **_layer({f"m{i}": 40.0 for i in range(8)}),
        "held": {INDEX: {"since": "2026-10-20", "measured": 8, "lost": 6}},
    }
    recovered = _layer({f"m{i}": 30.0 for i in range(7)} | {"m7": None})
    assert fab.hold_collapsed(recovered, committed, HELD_DAY) == {}
    assert "held" not in recovered
    assert recovered["models"]["m0"]["evaluations"][INDEX] == 30.0

    still = _layer({"m0": 30.0, **{f"m{i}": None for i in range(1, 8)}})
    assert fab.hold_collapsed(still, committed, HELD_DAY)[INDEX]["since"] == "2026-10-20"
    expired = _layer({"m0": 30.0, **{f"m{i}": None for i in range(1, 8)}})
    late = HELD_DAY + dt.timedelta(days=fab.HOLD_DAYS)
    assert fab.hold_collapsed(expired, committed, late) == {}
    assert expired["models"]["m1"]["evaluations"][INDEX] is None


def _timed(speed: float, first_token: float, effort_speed: float) -> dict[str, Any]:
    return {
        fab.SPEED_KEY: speed,
        fab.LATENCY_KEY: first_token,
        "effort_variants": {"xhigh": {fab.SPEED_KEY: effort_speed}},
    }


def test_a_model_aa_stops_timing_keeps_its_last_measured_speed() -> None:
    """#1359: AA zeroed GPT-5.6 Terra on every effort row. A 0 leaves the
    selector's Output Speed clause as it stood, which the security gate rebuilt
    differently from its baseline, so every refresh was refused."""
    committed = {"models": {"m0": _timed(120.5, 80.5, 100.5)}}
    fresh = {"models": {"m0": _timed(0, 0, 0)}}
    assert fab.keep_measured_speed(fresh, committed) == ["m0"]
    assert fresh["models"]["m0"] == committed["models"]["m0"]


def test_a_measured_speed_still_refreshes_and_an_unmeasured_model_stays_unmeasured() -> None:
    committed = {"models": {"m0": _timed(120.5, 80.5, 100.5), "m1": _timed(0, 0, 0)}}
    fresh = {"models": {"m0": _timed(90.5, 70.5, 0), "m1": _timed(0, 0, 0)}}
    before = json.loads(json.dumps(fresh))
    assert fab.keep_measured_speed(fresh, committed) == []
    assert fresh == before


def test_a_model_new_to_the_layer_has_no_speed_to_keep() -> None:
    fresh = {"models": {"new": _timed(0, 0, 0)}}
    assert fab.keep_measured_speed(fresh, {}) == []
    assert fresh["models"]["new"][fab.SPEED_KEY] == 0


def test_the_benchmark_refresh_reports_a_hold_in_its_pr() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "update-benchmarks.yml").read_text()
    assert 'd.get("held")' in text


def _gone(status: int) -> Any:
    response = fab.requests.Response()
    response.status_code = status

    def fetch(_key: str) -> list[dict[str, Any]]:
        raise fab.requests.HTTPError(f"{status}", response=response)

    return fetch


def test_a_retired_endpoint_keeps_the_layer_and_lets_the_refresh_go_on(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """AA answers 410 Gone since 2026-11-04. The run keeps the committed layer
    and exits 0, so the ratings, retirements and the unmeasured-effort flag
    after it still run; any other HTTP error still fails the run."""
    monkeypatch.setenv("AA_API_KEY", "synthetic")
    monkeypatch.setattr(fab.sys, "argv", ["fetch_aa_benchmarks.py"])
    monkeypatch.setattr(fab, "save_map", lambda *_: pytest.fail("wrote the map"))
    monkeypatch.setattr(fab, "fetch_aa_models", _gone(410))
    assert fab.main() == 0
    assert "410 Gone" in capsys.readouterr().out

    monkeypatch.setattr(fab, "fetch_aa_models", _gone(500))
    with pytest.raises(fab.requests.HTTPError):
        fab.main()
