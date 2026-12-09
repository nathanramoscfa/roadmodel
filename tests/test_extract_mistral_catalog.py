"""Mistral's prices, read from the structured records on its models page
(update/extract_mistral_catalog.py)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
sys.path.insert(0, str(UPDATE_DIR))

import automation_integrity  # noqa: E402
import extract_deprecations  # noqa: E402
import extract_mistral_catalog as ext  # noqa: E402
from validate_catalog_conformance import check_snapshot_schema  # noqa: E402

SELECTOR = """<model-options>
<model id="mistral-small-4" name="Mistral Small 4" />
<model id="mistral-large-4" name="Mistral Large 4" />
<model id="mistral-medium-3.5" name="Mistral Medium 3.5" retired-on="2026-12-08" />
<model id="codestral" name="Codestral" retired-on="2026-12-08" />
<model id="glm-5.3" name="GLM-5.3" />
</model-options>
<access-methods>
<method id="mistral-api" supports-models="mistral-medium-3.5,mistral-small-4,codestral,mistral-large-4" />
<method id="zai-api" supports-models="glm-5.3" />
</access-methods>
"""
# The catalog's carried models, as update/discovery.py carried_ids keys them.
CARRIED = {"glm-5-3": "glm-5.3", "mistral-small-4": "mistral-small-4"}

_next_id = iter(range(1, 1000))


def _tokens(inp: float, out: float | None = None, cached: float | None = None) -> list[dict]:
    rows = [{"id": "a", "direction": "input", "priceUsd": inp, "unit": "/M Tokens"}]
    if out is not None:
        rows.append({"id": "b", "direction": "output", "priceUsd": out, "unit": "/M Tokens"})
    if cached is not None:
        rows.append(
            {"id": "c", "direction": "inputCached", "priceUsd": cached, "unit": "/M Tokens"}
        )
    return rows


def _record(
    slug: str,
    name: str,
    *,
    ids: tuple[str, ...] = (),
    status: str = "ga",
    group: str = "generalist",
    inputs: tuple[str, ...] = ("text",),
    outputs: tuple[str, ...] = ("text",),
    tags: tuple[str, ...] = (),
    pricing: list[dict] | None = None,
    deprecated: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": next(_next_id),
        "slug": slug,
        "version": "1",
        "status": status,
        "catalogGroup": group,
        "name": name,
        "modelIds": list(ids or (slug,)),
        "tags": list(tags),
        "inputs": list(inputs),
        "outputs": list(outputs),
        "pricing": [] if pricing is None else pricing,
        "deprecatedAt": deprecated,
        "retiredAt": None,
        **extra,
    }


SMALL_4 = _record(
    "mistral-small-4-0-26-03",
    "Mistral Small 4",
    ids=("mistral-small-2603", "mistral-small-latest"),
    inputs=("text", "image"),
    outputs=("reasoning", "text"),
    pricing=_tokens(0.15, 0.6),
)
LARGE_4 = _record(
    "mistral-large-4-0",
    "Mistral Large 4",
    ids=("mistral-large-4", "mistral-large-4-0", "mistral-large-latest"),
    inputs=("text", "image"),
    outputs=("reasoning", "text"),
    pricing=_tokens(0.7, 2.1, cached=0.07),
)
MEDIUM_3_5 = _record(
    "mistral-medium-3-5-26-04",
    "Mistral Medium 3.5",
    ids=("mistral-medium-3-5", "mistral-medium-latest"),
    status="deprecated",
    deprecated="2026-10-31T00:00:00.000Z",
    pricing=_tokens(1.5, 7.5),
    # A link to the replacement carries no pricing list: never read as a record.
    replacedBy={"id": 100, "slug": "mistral-large-4-0", "name": "Mistral Large 4"},
)
CODESTRAL = _record(
    "codestral-25-08",
    "Codestral",
    ids=("codestral-2508", "codestral-latest"),
    group="code",
    status="deprecated",
    deprecated="2026-11-30T12:00:00.000Z",
    pricing=_tokens(0.3, 0.9),
)
CATALOG_RECORDS = [SMALL_4, LARGE_4, MEDIUM_3_5, CODESTRAL]


def _page(records: list[dict[str, Any]], *, chunks: int = 2) -> str:
    """A models page as Next.js ships it: the data split across pushed strings."""
    data = '5:["$","div",null,{"models":' + json.dumps(records, separators=(",", ":")) + "}]\n"
    size = -(-len(data) // chunks)
    parts = [data[i : i + size] for i in range(0, len(data), size)]
    scripts = "".join(
        f"<script>self.__next_f.push([1,{json.dumps(part)}])</script>" for part in parts
    )
    return f"<!DOCTYPE html><html><body>{scripts}</body></html>"


def _snapshot(records: list[dict[str, Any]], carried: dict[str, str] | None = None) -> dict:
    return ext.build_snapshot(
        _page(records),
        source_url=ext.DOCS_URL,
        selector_text=SELECTOR,
        carried=CARRIED if carried is None else carried,
    )


def test_each_catalog_model_is_priced_from_its_record() -> None:
    snap = _snapshot(CATALOG_RECORDS)
    by_id = {m["id"]: m for m in snap["models"]}
    assert set(by_id) == {"mistral-small-4", "mistral-large-4", "mistral-medium-3.5", "codestral"}
    assert by_id["mistral-small-4"] == {
        "id": "mistral-small-4",
        "slug": "Mistral Small 4",
        "name": "Mistral Small 4",
        "input_price_per_1m": 0.15,
        "output_price_per_1m": 0.6,
        "cache_read_per_1m": None,
        "multimodal": True,
    }
    assert by_id["mistral-large-4"]["cache_read_per_1m"] == 0.07
    # Retired models on the method stay priced while the page lists them, so
    # the federation overlay keeps their elements.
    assert by_id["codestral"]["output_price_per_1m"] == 0.9
    assert by_id["codestral"]["multimodal"] is False
    assert snap["slug_to_id"]["Mistral Medium 3.5"] == "mistral-medium-3.5"
    assert snap["unexpected_slugs"] == [] and snap["missing_mapped_models"] == []


def test_a_record_maps_by_api_id_when_its_name_changes() -> None:
    renamed = {**LARGE_4, "name": "Mistral Large 4.0"}
    snap = _snapshot([SMALL_4, renamed, MEDIUM_3_5, CODESTRAL])
    assert "mistral-large-4" in snap["slug_to_id"].values()
    assert snap["unexpected_slugs"] == []


def test_another_makers_model_is_neither_priced_nor_flagged() -> None:
    hosted = [
        _record("zai-glm-5-3", "GLM 5.3", tags=("third-party",), pricing=_tokens(1.4, 4.4)),
        _record(
            "deepseek-v4-1-flash-1017",
            "DeepSeek V4.1 Flash 1017",
            tags=("third-party",),
            pricing=_tokens(0.3, 1.2),
        ),
    ]
    snap = _snapshot(CATALOG_RECORDS + hosted)
    assert snap["unexpected_slugs"] == []
    assert "glm-5.3" not in snap["slug_to_id"].values()


def test_a_new_generally_available_text_model_is_flagged_with_its_price() -> None:
    new = _record("mistral-medium-4-0", "Mistral Medium 4", pricing=_tokens(0.4, 2.0))
    snap = _snapshot(CATALOG_RECORDS + [new])
    assert snap["unexpected_slugs"] == ["Mistral Medium 4"]
    assert snap["discovered"] == [
        {"slug": "Mistral Medium 4", "input_price_per_1m": 0.4, "output_price_per_1m": 2.0}
    ]


@pytest.mark.parametrize(
    "record",
    [
        _record(
            "mistral-large-5-preview",
            "Mistral Large 5 Preview",
            status="publicPreview",
            pricing=_tokens(1, 3),
        ),
        _record(
            "mistral-large-2512",
            "Mistral Large 3",
            status="deprecated",
            deprecated="2026-10-31T00:00:00.000Z",
            pricing=_tokens(0.5, 1.5),
        ),
        _record("voxtral-small", "Voxtral Small", group="audio", pricing=_tokens(0.1, 0.3)),
        _record(
            "mistral-embed",
            "Mistral Embed",
            group="embedding",
            outputs=("embeddings",),
            pricing=_tokens(0.1),
        ),
        _record(
            "voxtral-mini-transcribe-3",
            "Voxtral Mini Transcribe 3",
            group="audio",
            pricing=[{"direction": "input", "priceUsd": 0.0035, "unit": "/Min"}],
        ),
        _record(
            "mistral-small-creative",
            "Mistral Small Creative",
            group="other-specialist",
            ids=("labs-mistral-small-creative",),
            pricing=_tokens(0.1, 0.3),
        ),
        _record("leanstral-1-5", "Leanstral 2", group="other-specialist", pricing=_tokens(0, 0)),
        _record("magistral-medium", "Magistral Medium", ids=(), pricing=[]),
    ],
    ids=["preview", "deprecated", "audio", "embedding", "per-minute", "labs", "free", "family"],
)
def test_what_the_catalog_does_not_rate_is_not_flagged(record: dict[str, Any]) -> None:
    if record["slug"] == "magistral-medium":
        record = {**record, "modelIds": []}
    assert _snapshot(CATALOG_RECORDS + [record])["unexpected_slugs"] == []


def test_a_model_the_catalog_carries_off_the_method_is_not_flagged() -> None:
    new = _record("mistral-medium-4-0", "Mistral Medium 4", pricing=_tokens(0.4, 2.0))
    carried = {**CARRIED, "mistral-medium-4": "mistral-medium-4"}
    snap = _snapshot(CATALOG_RECORDS + [new], carried=carried)
    assert snap["unexpected_slugs"] == [] and snap["discovered"] == []


def test_a_name_the_lifecycle_rules_refuse_reads_as_its_words() -> None:
    ministral = _record(
        "ministral-3-8b-25-12",
        "Ministral 3 (8B)",
        ids=("ministral-8b-2512", "ministral-8b-latest"),
        pricing=_tokens(0.15, 0.15),
    )
    snap = _snapshot(CATALOG_RECORDS + [ministral])
    assert snap["unexpected_slugs"] == ["Ministral 3 8B"]
    assert snap["discovered"][0]["slug"] == "Ministral 3 8B"


def test_copies_of_a_record_that_disagree_stop_the_read() -> None:
    other = {**SMALL_4, "pricing": _tokens(0.1, 0.3)}
    with pytest.raises(ext.ExtractError, match="two ways"):
        _snapshot(CATALOG_RECORDS + [other])


def test_repeated_copies_that_agree_are_one_record() -> None:
    snap = _snapshot(CATALOG_RECORDS + [dict(SMALL_4), dict(LARGE_4)])
    assert len(snap["models"]) == 4


def test_a_page_with_no_model_data_stops_the_read() -> None:
    with pytest.raises(ext.ExtractError, match="no server-rendered"):
        ext.build_snapshot("<html></html>", source_url=ext.DOCS_URL, selector_text=SELECTOR)


def test_a_page_that_prices_no_catalog_model_stops_the_read() -> None:
    unrelated = _record("voxtral-small", "Voxtral Small", group="audio", pricing=_tokens(0.1, 0.3))
    with pytest.raises(ext.ExtractError, match="prices none"):
        _snapshot([unrelated])


def test_a_method_model_the_page_stops_pricing_is_reported() -> None:
    snap = _snapshot([SMALL_4, LARGE_4, MEDIUM_3_5])
    assert snap["missing_mapped_models"] == ["codestral"]


def test_the_snapshot_passes_the_conformance_schema_and_is_plain_data() -> None:
    new = _record("mistral-medium-4-0", "Mistral Medium 4", pricing=_tokens(0.4, 2.0))
    snap = _snapshot(CATALOG_RECORDS + [new])
    assert check_snapshot_schema(Path("catalog-mistral.json"), snap) == []
    automation_integrity._plain(snap)
    facts = ext.canonical_facts(snap["models"])
    assert snap["section_sha256"] == hashlib.sha256(facts.encode("utf-8")).hexdigest()


def test_the_cli_writes_the_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page, selector, out = tmp_path / "models.html", tmp_path / "sel.txt", tmp_path / "out.json"
    page.write_text(_page(CATALOG_RECORDS))
    selector.write_text(SELECTOR)
    monkeypatch.setattr(ext, "CACHE_SNAPSHOT_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(ext, "carried_ids", lambda: CARRIED)
    argv = ["x", "--input", str(page), "--selector", str(selector), "--output", str(out)]
    monkeypatch.setattr(sys, "argv", argv)
    assert ext.main() == 0
    snap = json.loads(out.read_text())
    assert snap["provider"] == "mistral" and snap["overlay_mode"] == "whole-element"
    assert (tmp_path / "cache.json").read_text() == out.read_text()


def test_the_cli_reports_a_restructured_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = tmp_path / "models.html"
    page.write_text("<html>moved</html>")
    monkeypatch.setattr(ext, "CACHE_SNAPSHOT_PATH", tmp_path / "cache.json")
    monkeypatch.setattr(sys, "argv", ["x", "--input", str(page), "--output", str(tmp_path / "o")])
    assert ext.main() == 4
    assert not (tmp_path / "o").exists()


def test_the_price_and_deprecation_readers_read_one_page() -> None:
    assert ext.DOCS_URL == extract_deprecations.SOURCES["mistral"]


def test_the_refresh_runs_it_as_a_price_reader() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    loops = [line for line in wf.splitlines() if "for provider in anthropic openai" in line]
    assert len(loops) == 2 and all(line.rstrip().endswith("zai mistral; do") for line in loops)
    assert "drift-check flagged" not in wf.split("extract_groq_catalog.py")[0]


def test_the_committed_snapshot_is_the_readers() -> None:
    snap = json.loads((UPDATE_DIR / "catalog-mistral.json").read_text())
    assert "extract_mistral_catalog.py" in snap["_comment"]
    assert "price_maintenance" not in snap
    assert check_snapshot_schema(UPDATE_DIR / "catalog-mistral.json", snap) == []
