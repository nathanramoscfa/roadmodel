"""update/fetch_open_benchmarks.py — open-licensed (CC-BY 4.0) benchmark layer tests.

Pure unit tests over Epoch AI zip parsing, LMArena parquet normalization,
model-name validation, effort selection, auto-mapping, coverage-collapse holds,
and first-party-only CSV enforcement (never reading *_external.csv).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "update") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "update"))

_spec = importlib.util.spec_from_file_location(
    "fetch_open_benchmarks", REPO_ROOT / "update" / "fetch_open_benchmarks.py"
)
assert _spec is not None and _spec.loader is not None
fob = importlib.util.module_from_spec(_spec)
sys.modules["fetch_open_benchmarks"] = fob
_spec.loader.exec_module(fob)

NOW = dt.datetime(2026, 12, 21, 15, 0, tzinfo=dt.timezone.utc)


def _make_epoch_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 21, 14, 11, 52))
            zf.writestr(info, content.encode("utf-8"))
    return buf.getvalue()


def _sample_epoch_zip() -> bytes:
    return _make_epoch_zip(
        {
            "model_metadata.csv": (
                "model_version,model_group,date,display_name,organization,country,accessibility,training_compute_flop\n"
                "claude-opus-5-5_max,Claude Opus 5.5,2026-09-22,Claude Opus 5.5 (max),Anthropic,US,API,\n"
                "claude-opus-5-5_high,Claude Opus 5.5,2026-09-22,Claude Opus 5.5 (high),Anthropic,US,API,\n"
                "gemini-helium_xhigh,Gemini Helium,2026-12-18,Gemini Helium (xhigh),Google DeepMind,US,API,\n"
            ),
            "epoch_capabilities_index/eci_scores.csv": (
                "Model,Display name,eci,eci_ci_low,eci_ci_high,date,Organization\n"
                "Claude Opus 5.5,Claude Opus 5.5,168.18,165.52,171.17,2026-09-22,Anthropic\n"
                "Other Model,Other Model,140.0,137.0,143.0,2026-01-01,Other\n"
            ),
            "gpqa_diamond.csv": (
                "Model version,Best score (across scorers)\n"
                "claude-opus-5-5_max,0.9407\n"
                "claude-opus-5-5_high,0.9100\n"
            ),
            "mirrorcode.csv": (
                "Model version,Best score (across scorers)\n"
                "claude-opus-5-5_max,0.9556\n"
                "claude-opus-5-5_high,0.7889\n"
            ),
            # External file present in the archive must NEVER be read.
            "scicode_external.csv": (
                "Model version,Best score (across scorers)\nclaude-opus-5-5_max,0.9999\n"
            ),
        }
    )


def _sample_lmarena() -> Any:
    return fob.parse_lmarena_tables(
        {
            "text_factuality": [
                {
                    "model_name": "Gemini Helium (Max)",
                    "category": "overall",
                    "rating": 1499.74,
                    "leaderboard_publish_date": "2026-12-19",
                },
            ],
            "text": [
                {
                    "model_name": "Claude Opus 5.5 (High)",
                    "category": "overall",
                    "rating": 1510.8,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "Claude Opus 5.5 (High)",
                    "category": "coding",
                    "rating": 1538.6,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "Gemini Helium (xHigh)",
                    "category": "overall",
                    "rating": 1502.8,
                    "leaderboard_publish_date": "2026-12-18",
                },
                # Older date must be ignored when a newer date exists for the series.
                {
                    "model_name": "Gemini Helium (xHigh)",
                    "category": "overall",
                    "rating": 1400.0,
                    "leaderboard_publish_date": "2026-12-10",
                },
            ],
            "webdev": [
                {
                    "model_name": "Claude Opus 5.5 (Max)",
                    "category": "overall",
                    "rating": 1818.7,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "Gemini Helium (xHigh)",
                    "category": "overall",
                    "rating": 1755.2,
                    "leaderboard_publish_date": "2026-12-18",
                },
            ],
            "agent": [
                {
                    "model_name": "Claude Opus 5.5 (Max)",
                    "category": "overall",
                    "score": 0.2755,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "Claude Opus 5.5 (High)",
                    "category": "overall",
                    "score": 0.184,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "Gemini Helium (xHigh)",
                    "category": "overall",
                    "score": 0.1828,
                    "leaderboard_publish_date": "2026-12-18",
                },
            ],
            "vision": [],
        }
    )


def test_only_first_party_epoch_csvs_are_configured() -> None:
    """External CSVs inside Epoch's archive carry upstream licenses and must stay excluded."""
    for _, filename, _ in fob.EPOCH_FIRST_PARTY_BENCHMARKS:
        assert not filename.endswith("_external.csv"), filename


def test_parse_epoch_zip_ignores_external_csvs_and_reads_eci_and_efforts() -> None:
    epoch = fob.parse_epoch_zip(_sample_epoch_zip())
    assert epoch.zip_utc == "2026-12-21T14:11:52Z"
    opus = epoch.groups["Claude Opus 5.5"]
    assert opus.eci == 168.18
    assert opus.eci_ci_low == 165.52
    assert opus.eci_ci_high == 171.17
    assert opus.creator == "Anthropic"
    assert opus.release_date == "2026-09-22"
    assert opus.by_effort["max"]["gpqa_diamond"] == 0.9407
    assert opus.by_effort["high"]["mirrorcode"] == 0.7889
    assert "scicode" not in opus.by_effort["max"]


def test_build_joins_epoch_and_lmarena_and_preserves_effort_variants() -> None:
    epoch = fob.parse_epoch_zip(_sample_epoch_zip())
    lmarena = _sample_lmarena()
    mapping = {
        "claude-opus-5-5": {"epoch": "Claude Opus 5.5", "lmarena": "Claude Opus 5.5"},
        "gemini-helium": {"epoch": "Gemini Helium", "lmarena": "Gemini Helium"},
        "composer-2.5": None,
    }
    doc = fob.build(
        ["claude-opus-5-5", "gemini-helium", "composer-2.5"],
        mapping,
        epoch,
        lmarena,
        now=NOW,
        names={
            "claude-opus-5-5": "Opus 5.5",
            "gemini-helium": "Gemini Helium",
            "composer-2.5": "Composer 2.5",
        },
    )
    assert doc["schema_version"] == 3
    assert doc["model_count"] == 2
    assert doc["unmapped"] == []
    assert doc["missing_entries"] == []
    assert doc["mismatched"] == []
    assert {s["license"] for s in doc["sources"]} == {"CC-BY-4.0"}

    opus = doc["models"]["claude-opus-5-5"]
    assert opus["effort"] == "max"
    assert opus["evaluations"]["eci"] == 168.18
    assert opus["evaluations"]["gpqa_diamond"] == 0.9407
    assert opus["evaluations"]["lmarena_webdev"] == 1818.7
    assert opus["evaluations"]["lmarena_agent"] == 0.2755
    assert opus["effort_variants"]["high"]["evaluations"]["lmarena_agent"] == 0.184
    assert opus["effort_variants"]["high"]["evaluations"]["mirrorcode"] == 0.7889

    helium = doc["models"]["gemini-helium"]
    # A supplementary Max run does not reset the model's headline effort.
    assert helium["evaluations"]["lmarena_factuality"] == 1499.7
    assert helium["lmarena_names"]["text_factuality"] == "Gemini Helium (Max)"
    assert doc["source_dates"]["lmarena_text_factuality"] == "2026-12-19"
    assert helium["effort"] == "xhigh"
    assert helium["release_date"] == "2026-12-18"
    assert helium["evaluations"]["eci"] is None
    assert helium["evaluations"]["lmarena_text"] == 1502.8
    assert helium["evaluations"]["lmarena_webdev"] == 1755.2
    assert helium["evaluations"]["lmarena_agent"] == 0.1828


def test_mismatched_source_names_are_dropped_and_reported() -> None:
    epoch = fob.parse_epoch_zip(_sample_epoch_zip())
    lmarena = _sample_lmarena()
    doc = fob.build(
        ["claude-sonnet-5-5"],
        {"claude-sonnet-5-5": {"epoch": "Claude Opus 5.5", "lmarena": "Claude Opus 5.5"}},
        epoch,
        lmarena,
        now=NOW,
        names={"claude-sonnet-5-5": "Sonnet 5.5"},
    )
    assert doc["models"] == {}
    assert len(doc["mismatched"]) == 2


def test_names_model_rules() -> None:
    assert fob.names_model("Opus 5.5", "Claude Opus 5.5")
    assert fob.names_model("DeepSeek-V4.1-Flash", "DeepSeek V4.1 Flash 1017")
    assert fob.names_model("DeepSeek-V4.1-Flash", "DeepSeek-V4.1-Flash-20261214 (Max)")
    assert fob.names_model("Gemini 4 Carbon", "Gemini 4 Carbon (High)")
    assert not fob.names_model("Sonnet 5", "Claude Sonnet 5.5")
    assert not fob.names_model("GPT-6", "GPT-6 Luna")


def test_split_lmarena_name_and_dated_snapshot_preference() -> None:
    assert fob.split_lmarena_name("DeepSeek-V4.1-Flash-20261214 (Max)") == (
        "DeepSeek-V4.1-Flash",
        "max",
        "20261214",
    )
    assert fob.split_lmarena_name("Gemini Helium (xHigh)") == ("Gemini Helium", "xhigh", "")
    lm = fob.parse_lmarena_tables(
        {
            "webdev": [
                {
                    "model_name": "DeepSeek-V4.1-Flash-20260910 (Max)",
                    "category": "overall",
                    "rating": 1650.0,
                    "leaderboard_publish_date": "2026-12-18",
                },
                {
                    "model_name": "DeepSeek-V4.1-Flash-20261214 (Max)",
                    "category": "overall",
                    "rating": 1709.6,
                    "leaderboard_publish_date": "2026-12-18",
                },
            ]
        }
    )
    picked = fob._pick_lmarena_rows(lm.series["lmarena_webdev"], "DeepSeek-V4.1-Flash")
    assert picked["max"].value == 1709.6
    assert picked["max"].date_stamp == "20261214"


def test_auto_map_only_adds_missing_exact_matches() -> None:
    epoch = fob.parse_epoch_zip(_sample_epoch_zip())
    lmarena = _sample_lmarena()
    existing: dict[str, dict[str, str | None] | None] = {"gemini-helium": None}
    added = fob.auto_map(
        ["claude-opus-5-5", "gemini-helium", "unknown-model"],
        {
            "claude-opus-5-5": "Opus 5.5",
            "gemini-helium": "Gemini Helium",
            "unknown-model": "Unknown Model",
        },
        existing,
        epoch,
        lmarena,
    )
    assert added == {"claude-opus-5-5": {"epoch": "Claude Opus 5.5", "lmarena": "Claude Opus 5.5"}}


def test_hold_collapsed_preserves_dropped_metric_up_to_hold_days() -> None:
    committed: dict[str, Any] = {
        "schema_version": 3,
        "models": {
            f"m{i}": {"evaluations": {"eci": 150.0 + i}, "effort_variants": {}} for i in range(4)
        },
    }
    fresh: dict[str, Any] = {
        "schema_version": 3,
        "models": {
            f"m{i}": {"evaluations": {"eci": None}, "effort_variants": {}} for i in range(4)
        },
    }
    held = fob.hold_collapsed(fresh, committed, dt.date(2026, 12, 21))
    assert "eci" in held
    assert fresh["models"]["m0"]["evaluations"]["eci"] == 150.0

    # Expired hold (>14 days) lifts cleanly.
    committed_old = {**committed, "held": {"eci": {"since": "2026-12-01"}}}
    fresh2: dict[str, Any] = {
        "schema_version": 3,
        "models": {
            f"m{i}": {"evaluations": {"eci": None}, "effort_variants": {}} for i in range(4)
        },
    }
    assert fob.hold_collapsed(fresh2, committed_old, dt.date(2026, 12, 21)) == {}
    assert fresh2["models"]["m0"]["evaluations"]["eci"] is None


# Days a newly added model may stay unmapped: auto-mapping adds a model only
# once Epoch AI or LMArena list it, and they take a while (Opus 5.6, 2026-12-23).
NEW_MODEL_GRACE_DAYS = 30


def _recently_added() -> set[str]:
    catalog = json.loads(fob.CATALOG_PATH.read_text(encoding="utf-8"))
    cutoff = dt.date.today() - dt.timedelta(days=NEW_MODEL_GRACE_DAYS)
    return {
        str(m["id"])
        for m in catalog.get("models", [])
        if m.get("added_on") and dt.date.fromisoformat(str(m["added_on"])) >= cutoff
    }


def test_committed_benchmark_map_covers_every_live_catalog_model() -> None:
    catalog_ids, names = fob.load_catalog()
    mapping = fob.load_map()
    new = _recently_added()
    missing = [cid for cid in catalog_ids if cid not in mapping and cid not in new]
    assert missing == [], f"Live catalog models missing from benchmark-model-map.json: {missing}"
    for cid in catalog_ids:
        entry = mapping.get(cid)
        if entry is None:
            continue
        for src_name in (entry.get("epoch"), entry.get("lmarena")):
            if src_name:
                assert fob._matches_catalog(cid, names.get(cid), src_name), (cid, src_name)


def test_stable_fields_ignore_generated_timestamp_only() -> None:
    epoch = fob.parse_epoch_zip(_sample_epoch_zip())
    lmarena = _sample_lmarena()
    mapping = {"claude-opus-5-5": {"epoch": "Claude Opus 5.5", "lmarena": "Claude Opus 5.5"}}
    a = fob.build(["claude-opus-5-5"], mapping, epoch, lmarena, now=NOW)
    b = fob.build(["claude-opus-5-5"], mapping, epoch, lmarena, now=NOW + dt.timedelta(days=1))
    assert a != b
    assert fob.stable_fields(a) == fob.stable_fields(b)
