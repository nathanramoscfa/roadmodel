#!/usr/bin/env python3
"""Build docs/benchmarks.json from open-licensed (CC-BY 4.0) benchmark feeds.

Combines two independently maintained, CC-BY 4.0 datasets into one uniform,
keyed benchmark layer for every catalog model (and recent retired anchors
referenced by launch tables):

* Epoch AI (https://epoch.ai/benchmarks, CC-BY 4.0):
  - Epoch Capabilities Index (`eci`, with 95% interval `eci_ci_low`/`eci_ci_high`)
    from `epoch_capabilities_index/eci_scores.csv`.
  - Epoch's own first-party benchmark runs only (never `*_external.csv`):
    GPQA Diamond, SimpleQA Verified, OTIS Mock AIME, FrontierMath Tiers 1–3 v2,
    FrontierMath Tier 4 v2, and MirrorCode.
* LMArena (https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset, CC-BY 4.0):
  - Text overall Elo (`lmarena_text`), Text coding Elo (`lmarena_coding`),
    Text Factuality Elo (`lmarena_factuality`, supplementary only),
    WebDev Arena Elo (`lmarena_webdev`), Agent score (`lmarena_agent`), and
    Vision overall Elo (`lmarena_vision`).

Requires no API key. Joined to catalog model ids through the editorial map in
`update/benchmark-model-map.json`. Every joined source name must name its
catalog model (`names_model`); mismatches are dropped and reported under
`mismatched`.

    python update/fetch_open_benchmarks.py              # writes docs/benchmarks.json
    python update/fetch_open_benchmarks.py --dry-run    # fetch + build, write nothing
    python update/fetch_open_benchmarks.py --suggest    # candidates for unmapped ids
    python update/fetch_open_benchmarks.py --check      # exit 1 if output is stale
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import io
import json
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "docs" / "catalog.json"
SELECTOR_PATH = REPO_ROOT / "docs" / "model-selector.txt"
MAP_PATH = REPO_ROOT / "update" / "benchmark-model-map.json"
OUT_PATH = REPO_ROOT / "docs" / "benchmarks.json"

EPOCH_HOME = "https://epoch.ai/benchmarks"
EPOCH_ZIP_URL = "https://epoch.ai/data/benchmark_data.zip"
LMARENA_HOME = "https://lmarena.ai/"
LMARENA_DATASET_URL = "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset"
LMARENA_PARQUET_TEMPLATE = (
    "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/main/"
    "{split}/latest-00000-of-00001.parquet"
)
USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 60

# 3: open-licensed multi-source layer (Epoch AI CC-BY 4.0 + LMArena CC-BY 4.0).
SCHEMA_VERSION = 3

# hold_collapsed(): an evaluation is held when more than 1/HOLD_SHARE_DENOMINATOR
# of the models the committed file measured lose it (and at least HOLD_MIN_LOST),
# for at most HOLD_DAYS.
HOLD_SHARE_DENOMINATOR = 4
HOLD_MIN_LOST = 3
HOLD_DAYS = 14

EFFORT_LEVELS: tuple[str, ...] = ("minimal", "low", "medium", "high", "xhigh", "max")

# Epoch AI first-party benchmarks only (never *_external.csv).
# (evaluation_key, csv_filename_in_zip, score_column)
EPOCH_FIRST_PARTY_BENCHMARKS: tuple[tuple[str, str, str], ...] = (
    ("gpqa_diamond", "gpqa_diamond.csv", "Best score (across scorers)"),
    ("simpleqa_verified", "simpleqa_verified.csv", "Best score (across scorers)"),
    ("otis_mock_aime", "otis_mock_aime_2024_2025.csv", "Best score (across scorers)"),
    ("frontiermath_tiers_1_3", "frontiermath_tiers_1_3_v2.csv", "Best score (across scorers)"),
    ("frontiermath_tier_4", "frontiermath_tier_4_v2.csv", "Best score (across scorers)"),
    ("mirrorcode", "mirrorcode.csv", "Best score (across scorers)"),
)

# LMArena CC-BY 4.0 splits to fetch.
# (split, category, value_column, evaluation_key)
LMARENA_SERIES: tuple[tuple[str, str, str, str], ...] = (
    ("text", "overall", "rating", "lmarena_text"),
    ("text", "coding", "rating", "lmarena_coding"),
    ("text_factuality", "overall", "rating", "lmarena_factuality"),
    ("webdev", "overall", "rating", "lmarena_webdev"),
    ("agent", "overall", "score", "lmarena_agent"),
    ("vision", "overall", "rating", "lmarena_vision"),
)

EVALUATION_KEYS: tuple[str, ...] = (
    "eci",
    "eci_ci_low",
    "eci_ci_high",
    *(k for k, _, _ in EPOCH_FIRST_PARTY_BENCHMARKS),
    *(k for _, _, _, k in LMARENA_SERIES),
)

_BENIGN_EXTRA = frozenset({"claude", "preview", "google", "openai", "anthropic"})
_TRAILING_DATE_RE = re.compile(r"(?:[-_\s]+)(\d{4}|\d{8})$")
_MODEL_EL_RE = re.compile(r"<model\s+([^>]*?)/>", re.S)
_ATTR_RE = re.compile(r'([a-z][a-z0-9-]*)="([^"]*)"')


@dataclass
class EpochGroup:
    name: str
    creator: str | None = None
    release_date: str | None = None
    eci: float | None = None
    eci_ci_low: float | None = None
    eci_ci_high: float | None = None
    # effort (or None for unspecified) -> {eval_key: best_score}
    by_effort: dict[str | None, dict[str, float]] = field(default_factory=dict)


@dataclass
class EpochData:
    zip_utc: str | None
    groups: dict[str, EpochGroup]


@dataclass
class LmarenaObs:
    model_name: str
    base_name: str
    effort: str | None
    date_stamp: str
    value: float


@dataclass
class LmarenaData:
    publish_dates: dict[str, str]
    # evaluation_key -> list of observations at that series' latest publish date
    series: dict[str, list[LmarenaObs]]


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)+|[a-z]+|\d+", text.lower()))


def _norm_key(text: str) -> str:
    s = text.lower().replace("-", " ").replace("_", " ")
    s = re.sub(r"(\d) (\d)", r"\1.\2", s)
    return re.sub(r"\s+", " ", s).strip()


def names_model(catalog_name: str, source_name: str) -> bool:
    """True when ``source_name`` names ``catalog_name``: every token of the
    catalog name appears in it ("5.5" is one token, so "Sonnet 5" never matches
    "Sonnet 5.5"), and the base name before any parenthetical adds no model
    word of its own ("GPT-6" never stands in for "GPT-6 Luna")."""
    want = _tokens(catalog_name)
    if not want or not want <= _tokens(source_name):
        return False
    base = source_name.split("(", 1)[0]
    extra = _tokens(base) - want
    return all(t in _BENIGN_EXTRA or re.fullmatch(r"\d{4}(?:\d{4})?", t) for t in extra)


def parse_effort(text: str) -> str | None:
    """Extract normalized effort level from a parenthetical or `_<level>` suffix."""
    paren = re.search(r"\(([^)]*)\)", text)
    if paren is not None:
        inner = re.sub(r"\b(?:x-high|extra high)\b", "xhigh", paren.group(1).lower())
        found = next((str(w) for w in re.findall(r"[a-z]+", inner) if w in EFFORT_LEVELS), None)
        if found is not None:
            return found
    lowered = text.lower().strip()
    for lv in EFFORT_LEVELS:
        if lowered.endswith(f"_{lv}") or lowered.endswith(f"-{lv}"):
            return lv
    return None


def split_lmarena_name(model_name: str) -> tuple[str, str | None, str]:
    """Return ``(base_name, effort, date_stamp)`` for an LMArena model name."""
    effort = parse_effort(model_name)
    base = model_name.split("(", 1)[0].strip()
    date_stamp = ""
    m = _TRAILING_DATE_RE.search(base)
    if m is not None:
        date_stamp = m.group(1)
        base = base[: m.start()].strip()
    return base, effort, date_stamp


def _float_or_none(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_epoch_zip(raw_zip: bytes) -> EpochData:
    """Parse Epoch AI's `benchmark_data.zip` using strictly CC-BY 4.0 first-party files."""
    zf = zipfile.ZipFile(io.BytesIO(raw_zip))
    names = set(zf.namelist())
    times = [info.date_time for info in zf.infolist() if info.date_time[0] >= 2020]
    zip_utc = (
        dt.datetime(*max(times), tzinfo=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if times
        else None
    )

    v2g: dict[str, str] = {}
    groups: dict[str, EpochGroup] = {}
    if "model_metadata.csv" in names:
        meta_rows = csv.DictReader(io.StringIO(zf.read("model_metadata.csv").decode("utf-8-sig")))
        for r in meta_rows:
            mv = (r.get("model_version") or "").strip()
            mg = (r.get("model_group") or "").strip()
            if not mg:
                continue
            if mv:
                v2g[mv] = mg
            grp = groups.setdefault(mg, EpochGroup(name=mg))
            if not grp.creator and (r.get("organization") or "").strip():
                grp.creator = r["organization"].strip()
            if not grp.release_date and (r.get("date") or "").strip():
                grp.release_date = r["date"].strip()

    eci_member = "epoch_capabilities_index/eci_scores.csv"
    if eci_member not in names:
        raise RuntimeError(f"Epoch AI archive missing {eci_member}")
    eci_rows = csv.DictReader(io.StringIO(zf.read(eci_member).decode("utf-8-sig")))
    for r in eci_rows:
        mg = (r.get("Model") or "").strip()
        eci_val = _float_or_none(r.get("eci"))
        if not mg or eci_val is None:
            continue
        grp = groups.setdefault(mg, EpochGroup(name=mg))
        grp.eci = round(eci_val, 2)
        ci_lo = _float_or_none(r.get("eci_ci_low"))
        ci_hi = _float_or_none(r.get("eci_ci_high"))
        grp.eci_ci_low = round(ci_lo, 2) if ci_lo is not None else None
        grp.eci_ci_high = round(ci_hi, 2) if ci_hi is not None else None
        if (r.get("Organization") or "").strip():
            grp.creator = r["Organization"].strip()
        if (r.get("date") or "").strip():
            grp.release_date = r["date"].strip()

    for eval_key, filename, score_col in EPOCH_FIRST_PARTY_BENCHMARKS:
        if filename.endswith("_external.csv"):
            raise RuntimeError(f"Refusing external CSV {filename}")
        if filename not in names:
            continue
        rows = csv.DictReader(io.StringIO(zf.read(filename).decode("utf-8-sig")))
        for r in rows:
            mv = (r.get("Model version") or "").strip()
            mg = v2g.get(mv)
            val = _float_or_none(r.get(score_col))
            if not mg or val is None:
                continue
            grp = groups.setdefault(mg, EpochGroup(name=mg))
            effort = parse_effort(mv)
            bucket = grp.by_effort.setdefault(effort, {})
            val_r = round(val, 4)
            if eval_key not in bucket or val_r > bucket[eval_key]:
                bucket[eval_key] = val_r

    if not any(g.eci is not None for g in groups.values()):
        raise RuntimeError("Epoch AI archive returned no ECI scores.")
    return EpochData(zip_utc=zip_utc, groups=groups)


def fetch_epoch_zip() -> bytes:
    response = requests.get(
        EPOCH_ZIP_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=FETCH_TIMEOUT,
    )
    response.raise_for_status()
    return response.content


def parse_lmarena_tables(split_rows: dict[str, list[dict[str, Any]]]) -> LmarenaData:
    """Normalize LMArena rows per series at each series' latest publish date."""
    publish_dates: dict[str, str] = {}
    series: dict[str, list[LmarenaObs]] = {}
    for split, category, val_col, eval_key in LMARENA_SERIES:
        rows = [r for r in split_rows.get(split, []) if r.get("category") == category]
        if not rows:
            series[eval_key] = []
            continue
        dates = [
            str(r.get("leaderboard_publish_date") or "")
            for r in rows
            if r.get("leaderboard_publish_date")
        ]
        latest = max(dates) if dates else ""
        if latest:
            publish_dates[f"lmarena_{split}"] = max(
                publish_dates.get(f"lmarena_{split}", ""), latest
            )
            rows = [r for r in rows if str(r.get("leaderboard_publish_date") or "") == latest]
        obs: list[LmarenaObs] = []
        for r in rows:
            mn = str(r.get("model_name") or "").strip()
            val = _float_or_none(r.get(val_col))
            if not mn or val is None:
                continue
            base, effort, date_stamp = split_lmarena_name(mn)
            rounded = round(val, 4) if eval_key == "lmarena_agent" else round(val, 1)
            obs.append(
                LmarenaObs(
                    model_name=mn,
                    base_name=base,
                    effort=effort,
                    date_stamp=date_stamp,
                    value=rounded,
                )
            )
        series[eval_key] = obs
    return LmarenaData(publish_dates=publish_dates, series=series)


def fetch_lmarena() -> LmarenaData:
    import pyarrow.parquet as pq  # noqa: PLC0415

    splits_needed = sorted({sp for sp, _, _, _ in LMARENA_SERIES})
    split_rows: dict[str, list[dict[str, Any]]] = {}
    for split in splits_needed:
        url = LMARENA_PARQUET_TEMPLATE.format(split=split)
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=FETCH_TIMEOUT)
        response.raise_for_status()
        table = pq.read_table(io.BytesIO(response.content))  # type: ignore[no-untyped-call, unused-ignore]
        split_rows[split] = table.to_pylist()
    data = parse_lmarena_tables(split_rows)
    if not any(data.series.values()):
        raise RuntimeError("LMArena returned no rows — refusing to write an empty layer.")
    return data


def load_catalog() -> tuple[list[str], dict[str, str]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    ids = [str(m["id"]) for m in catalog.get("models", []) if m.get("id")]
    names = {
        str(m["id"]): str(m["name"])
        for m in catalog.get("models", [])
        if m.get("id") and m.get("name")
    }
    return ids, names


def load_retired_names() -> dict[str, str]:
    """Retired catalog ids and names from docs/model-selector.txt (kept as launch-table anchors)."""
    if not SELECTOR_PATH.exists():
        return {}
    out: dict[str, str] = {}
    text = SELECTOR_PATH.read_text(encoding="utf-8")
    for m in _MODEL_EL_RE.finditer(text):
        attrs = dict(_ATTR_RE.findall(m.group(1)))
        mid = attrs.get("id", "")
        if mid and attrs.get("retired-on"):
            out[mid] = attrs.get("name") or mid
    return out


def load_map() -> dict[str, dict[str, str | None] | None]:
    raw = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str | None] | None] = {}
    for k, v in raw.items():
        if k.startswith("_"):
            continue
        if v is None:
            out[k] = None
        elif isinstance(v, dict):
            out[k] = {"epoch": v.get("epoch"), "lmarena": v.get("lmarena")}
        else:
            raise ValueError(f"Invalid map entry for {k!r}: {v!r}")
    return out


def save_map(mapping: dict[str, dict[str, str | None] | None]) -> None:
    raw = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    notes = {k: v for k, v in raw.items() if k.startswith("_")}
    ordered = {**notes, **{k: mapping[k] for k in sorted(mapping)}}
    MAP_PATH.write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _matches_catalog(cid: str, catalog_name: str | None, source_name: str) -> bool:
    by_id = cid.replace("-", " ")
    if not catalog_name:
        return names_model(by_id, source_name)
    return names_model(catalog_name, source_name) or names_model(by_id, source_name)


def auto_map(
    catalog_ids: list[str],
    names: dict[str, str],
    mapping: dict[str, dict[str, str | None] | None],
    epoch: EpochData,
    lmarena: LmarenaData,
) -> dict[str, dict[str, str | None]]:
    """Auto-map live catalog ids absent from ``mapping`` on exact normalized name match."""
    epoch_by_norm = {_norm_key(g): g for g in epoch.groups}
    lma_by_norm: dict[str, str] = {}
    for obs_list in lmarena.series.values():
        for obs in obs_list:
            lma_by_norm.setdefault(_norm_key(obs.base_name), obs.base_name)

    added: dict[str, dict[str, str | None]] = {}
    for cid in catalog_ids:
        if cid in mapping:
            continue
        cname = names.get(cid)
        cands = [_norm_key(cid)]
        if cname:
            cands.append(_norm_key(cname))
            if not cname.lower().startswith("claude ") and cid.startswith("claude-"):
                cands.append(_norm_key(f"Claude {cname}"))
        ep = next(
            (
                epoch_by_norm[c]
                for c in cands
                if c in epoch_by_norm and _matches_catalog(cid, cname, epoch_by_norm[c])
            ),
            None,
        )
        lm = next(
            (
                lma_by_norm[c]
                for c in cands
                if c in lma_by_norm and _matches_catalog(cid, cname, lma_by_norm[c])
            ),
            None,
        )
        if ep is not None or lm is not None:
            added[cid] = {"epoch": ep, "lmarena": lm}
    return added


def _effort_rank(level: str | None) -> int:
    return EFFORT_LEVELS.index(level) if level in EFFORT_LEVELS else -1


def _pick_lmarena_rows(
    obs_list: list[LmarenaObs],
    target_base: str,
) -> dict[str | None, LmarenaObs]:
    """Match ``target_base`` against LMArena observations, grouped by effort.

    When multiple dated snapshots exist for the same ``(base, effort)``, keep
    the newest date stamp (tie-breaking on higher score).
    """
    want = _norm_key(target_base)
    picked: dict[str | None, LmarenaObs] = {}
    for obs in obs_list:
        if _norm_key(obs.base_name) != want:
            continue
        prev = picked.get(obs.effort)
        if prev is None or (obs.date_stamp, obs.value) > (prev.date_stamp, prev.value):
            picked[obs.effort] = obs
    return picked


def build(
    catalog_ids: list[str],
    mapping: dict[str, dict[str, str | None] | None],
    epoch: EpochData,
    lmarena: LmarenaData,
    *,
    now: dt.datetime,
    names: dict[str, str] | None = None,
    retired_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Join Epoch AI and LMArena onto catalog ids (plus mapped retired anchors)."""
    live_set = set(catalog_ids)
    all_names = {**(retired_names or {}), **(names or {})}
    target_ids = list(catalog_ids) + sorted(cid for cid in mapping if cid not in live_set)

    models: dict[str, Any] = {}
    unmapped: list[str] = []
    missing_entries: list[str] = []
    mismatched: list[str] = []

    for cid in target_ids:
        if cid not in mapping:
            if cid in live_set:
                unmapped.append(cid)
            continue
        entry = mapping[cid]
        if entry is None:
            continue

        cname = all_names.get(cid)
        ep_target = entry.get("epoch")
        lm_target = entry.get("lmarena")

        ep_group: EpochGroup | None = None
        if ep_target:
            cand = epoch.groups.get(ep_target)
            if cand is None:
                missing_entries.append(f"{cid} -> epoch:{ep_target}")
            elif not _matches_catalog(cid, cname, cand.name):
                mismatched.append(f"{cid} -> epoch:{cand.name}")
            else:
                ep_group = cand

        lm_matched: dict[str, dict[str | None, LmarenaObs]] = {}
        if lm_target:
            if not _matches_catalog(cid, cname, lm_target):
                mismatched.append(f"{cid} -> lmarena:{lm_target}")
            else:
                for _, _, _, eval_key in LMARENA_SERIES:
                    hits = _pick_lmarena_rows(lmarena.series.get(eval_key, []), lm_target)
                    if hits:
                        lm_matched[eval_key] = hits

        observed_efforts: set[str] = set()
        if ep_group:
            for lv in ep_group.by_effort:
                if lv in EFFORT_LEVELS:
                    observed_efforts.add(lv)
        for key, hits in lm_matched.items():
            # Supplementary evidence must never move headline effort or price.
            if key == "lmarena_factuality":
                continue
            for lv in hits:
                if lv in EFFORT_LEVELS:
                    observed_efforts.add(lv)
        top_effort: str | None = (
            max(observed_efforts, key=_effort_rank) if observed_efforts else None
        )

        evaluations: dict[str, float | None] = {k: None for k in EVALUATION_KEYS}
        effort_variants: dict[str, dict[str, Any]] = {}
        lmarena_names: dict[str, str] = {}

        if ep_group:
            if ep_group.eci is not None:
                evaluations["eci"] = ep_group.eci
                evaluations["eci_ci_low"] = ep_group.eci_ci_low
                evaluations["eci_ci_high"] = ep_group.eci_ci_high
            for eval_key, _, _ in EPOCH_FIRST_PARTY_BENCHMARKS:
                best_lv: str | None = None
                best_val: float | None = None
                for lv, scores in ep_group.by_effort.items():
                    if eval_key not in scores:
                        continue
                    v = scores[eval_key]
                    if best_val is None or (_effort_rank(lv), v) > (
                        _effort_rank(best_lv),
                        best_val,
                    ):
                        best_lv, best_val = lv, v
                if best_val is not None:
                    evaluations[eval_key] = best_val
                for lv, scores in ep_group.by_effort.items():
                    if lv is not None and lv != best_lv and eval_key in scores:
                        effort_variants.setdefault(lv, {"evaluations": {}})["evaluations"][
                            eval_key
                        ] = scores[eval_key]

        for split, _, _, eval_key in LMARENA_SERIES:
            maybe_hits = lm_matched.get(eval_key)
            if not maybe_hits:
                continue
            hits = maybe_hits
            best_lv = max(
                hits, key=lambda lv: (_effort_rank(lv), hits[lv].date_stamp, hits[lv].value)
            )
            evaluations[eval_key] = hits[best_lv].value
            lmarena_names.setdefault(split, hits[best_lv].model_name)
            if eval_key == "lmarena_factuality":
                continue
            for lv, obs in hits.items():
                if lv is not None and lv != best_lv:
                    effort_variants.setdefault(lv, {"evaluations": {}})["evaluations"][eval_key] = (
                        obs.value
                    )

        if not any(v is not None for v in evaluations.values()):
            continue

        ordered_variants = dict(sorted(effort_variants.items(), key=lambda kv: _effort_rank(kv[0])))
        models[cid] = {
            "epoch_model": ep_group.name if ep_group else None,
            "lmarena_names": lmarena_names,
            "creator": ep_group.creator if ep_group else None,
            "release_date": ep_group.release_date if ep_group else None,
            "effort": top_effort,
            "evaluations": evaluations,
            "effort_variants": ordered_variants,
        }

    source_dates: dict[str, str] = {}
    if epoch.zip_utc:
        source_dates["epoch_zip_utc"] = epoch.zip_utc
    source_dates.update(dict(sorted(lmarena.publish_dates.items())))

    return {
        "schema_version": SCHEMA_VERSION,
        "sources": [
            {
                "id": "epoch-ai",
                "name": "Epoch AI",
                "url": EPOCH_HOME,
                "endpoint": EPOCH_ZIP_URL,
                "license": "CC-BY-4.0",
                "attribution": (
                    "Epoch AI, 'Capabilities & benchmarking' (https://epoch.ai/benchmarks), "
                    "licensed under CC-BY 4.0."
                ),
            },
            {
                "id": "lmarena",
                "name": "LMArena",
                "url": LMARENA_HOME,
                "endpoint": LMARENA_DATASET_URL,
                "license": "CC-BY-4.0",
                "attribution": (
                    "LMArena leaderboard dataset "
                    "(https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset), "
                    "licensed under CC-BY 4.0."
                ),
            },
        ],
        "generated_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_dates": source_dates,
        "model_count": len(models),
        "unmapped": unmapped,
        "missing_entries": missing_entries,
        "mismatched": mismatched,
        "models": models,
    }


def render(doc: dict[str, Any]) -> str:
    return json.dumps(doc, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def stable_fields(doc: dict[str, Any]) -> dict[str, Any]:
    """Everything except the fetch timestamp, for change detection."""
    return {k: v for k, v in doc.items() if k != "generated_at_utc"}


def _hold_value(target: dict[str, Any], source: dict[str, Any] | None, key: str) -> None:
    value = (source or {}).get(key)
    if value is None:
        target.pop(key, None)
    else:
        target[key] = value


def hold_collapsed(
    doc: dict[str, Any], committed: dict[str, Any], today: dt.date
) -> dict[str, dict[str, Any]]:
    """Keep committed figures when an upstream refresh drops >1/4 of measured models
    for an evaluation (and at least HOLD_MIN_LOST), for at most HOLD_DAYS."""
    if committed.get("schema_version") != SCHEMA_VERSION:
        return {}
    before = committed.get("models") or {}
    held_before = committed.get("held") or {}
    held: dict[str, dict[str, Any]] = {}
    shared = [mid for mid in doc["models"] if mid in before]
    keys = {k for mid in shared for k in (before[mid].get("evaluations") or {})}
    for key in sorted(keys):
        measured = [mid for mid in shared if before[mid]["evaluations"].get(key) is not None]
        lost = [mid for mid in measured if doc["models"][mid]["evaluations"].get(key) is None]
        if len(lost) < HOLD_MIN_LOST or len(lost) * HOLD_SHARE_DENOMINATOR <= len(measured):
            continue
        since = (held_before.get(key) or {}).get("since") or today.isoformat()
        if (today - dt.date.fromisoformat(since)).days > HOLD_DAYS:
            continue
        held[key] = {"since": since, "measured": len(measured), "lost": len(lost)}
        for mid, row in doc["models"].items():
            old = before.get(mid) or {}
            row["evaluations"][key] = (old.get("evaluations") or {}).get(key)
            old_variants = old.get("effort_variants") or {}
            for level, variant in (row.get("effort_variants") or {}).items():
                _hold_value(
                    variant["evaluations"],
                    (old_variants.get(level) or {}).get("evaluations"),
                    key,
                )
    if held:
        doc["held"] = held
    return held


def suggest(
    catalog_ids: list[str],
    mapping: dict[str, dict[str, str | None] | None],
    epoch: EpochData,
    lmarena: LmarenaData,
) -> None:
    """Print likely Epoch and LMArena names for live catalog ids missing from the map."""
    ep_names = sorted(epoch.groups)
    lm_names = sorted({obs.base_name for obs_list in lmarena.series.values() for obs in obs_list})
    for cid in catalog_ids:
        if cid in mapping:
            continue
        ep_close = difflib.get_close_matches(cid.replace("-", " "), ep_names, n=3, cutoff=0.45)
        lm_close = difflib.get_close_matches(cid.replace("-", " "), lm_names, n=3, cutoff=0.45)
        print(f"{cid}:")
        print(f"    epoch:   {ep_close}")
        print(f"    lmarena: {lm_close}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument(
        "--suggest", action="store_true", help="print candidate names for unmapped ids"
    )
    parser.add_argument("--check", action="store_true", help="exit 1 if output file is stale")
    parser.add_argument(
        "--dry-run", action="store_true", help="fetch and build without writing files"
    )
    parser.add_argument(
        "--no-auto-map", action="store_true", help="do not update benchmark-model-map.json"
    )
    parser.add_argument(
        "--epoch-zip", type=Path, help="read Epoch AI zip from a local path instead of HTTP"
    )
    parser.add_argument(
        "--out", type=Path, default=OUT_PATH, help="output path (default: docs/benchmarks.json)"
    )
    args = parser.parse_args(argv)

    raw_zip = args.epoch_zip.read_bytes() if args.epoch_zip else fetch_epoch_zip()
    epoch = parse_epoch_zip(raw_zip)
    lmarena = fetch_lmarena()

    catalog_ids, names = load_catalog()
    retired_names = load_retired_names()
    mapping = load_map()

    if args.suggest:
        suggest(catalog_ids, mapping, epoch, lmarena)
        return 0

    if not args.check and not args.dry_run and not args.no_auto_map:
        added = auto_map(catalog_ids, names, mapping, epoch, lmarena)
        if added:
            mapping.update(added)
            save_map(mapping)
            for cid, pair in added.items():
                print(f"AUTO_MAPPED {cid} -> epoch={pair['epoch']!r} lmarena={pair['lmarena']!r}")

    doc = build(
        catalog_ids,
        mapping,
        epoch,
        lmarena,
        now=dt.datetime.now(dt.timezone.utc),
        names=names,
        retired_names=retired_names,
    )
    for cid in doc["unmapped"]:
        print(f"::warning::{cid} has no entry in update/benchmark-model-map.json (run --suggest)")
    for item in doc["missing_entries"]:
        print(
            f"::warning::Open benchmark source no longer lists {item}; update benchmark-model-map.json"
        )
    for item in doc["mismatched"]:
        print(f"::warning::{item} names a different model; scores left out until map is fixed")

    existing = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else {}
    held = hold_collapsed(doc, existing, dt.datetime.now(dt.timezone.utc).date())
    for key, h in held.items():
        print(
            f"HELD {key}: {h['lost']} of {h['measured']} measured models lost it (since {h['since']})"
        )
        print(
            f"::warning::{key} coverage collapsed; committed figures kept "
            f"(since {h['since']}, at most {HOLD_DAYS} days)"
        )

    live_measured = sum(1 for cid in catalog_ids if cid in doc["models"])
    live_eci = sum(
        1
        for cid in catalog_ids
        if (doc["models"].get(cid) or {}).get("evaluations", {}).get("eci") is not None
    )

    if args.check:
        if stable_fields(existing) != stable_fields(doc):
            sys.stderr.write(f"{args.out} is stale.\n")
            return 1
        print("up to date")
        return 0

    if args.dry_run:
        print(
            f"Dry run: {doc['model_count']} total rows ({live_measured}/{len(catalog_ids)} live "
            f"measured, {live_eci}/{len(catalog_ids)} live ECI); unmapped={doc['unmapped']}; "
            f"missing={doc['missing_entries']}; mismatched={doc['mismatched']}"
        )
        return 0

    if args.out.exists() and stable_fields(existing) == stable_fields(doc):
        print(f"{args.out} unchanged ({doc['model_count']} models)")
        return 0

    args.out.write_text(render(doc), encoding="utf-8")
    print(
        f"Wrote {args.out} ({doc['model_count']} rows; {live_measured}/{len(catalog_ids)} live "
        f"measured, {live_eci}/{len(catalog_ids)} live ECI)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
