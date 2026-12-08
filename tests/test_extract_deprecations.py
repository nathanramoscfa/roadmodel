"""Each maker's deprecations page, read into its price snapshot
(update/extract_deprecations.py).

The pages below are short synthetic copies of each maker's format: Google's
Markdoc tables, OpenAI's pipe table of upcoming shutdowns, Anthropic's model
status table beside its deprecation history, Mistral's HTML table of
deprecated models, xAI's models page with a migration guide, and DeepSeek's
change log.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import extract_deprecations as ed  # noqa: E402

GOOGLE = """# Gemini deprecations

## Gemini 4 models  {% id="gemini-4-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-4-carbon`
  * November 10, 2026
  * No shutdown date announced
  *

  ---

  * `gemini-4-argon`
  * October 13, 2026
  * December 15, 2026
  * `gemini-4-carbon` (requests route to `gemini-4-carbon`; consider `gemini-4-neon`.)
{% /table %}
"""

OPENAI = """# Deprecations

## Upcoming deprecations

| Shutdown date    | Affected model                  | Status     | Recommended replacement | Notice date  |
| ---------------- | ------------------------------- | ---------- | ----------------------- | ------------ |
| **Dec 11, 2026** | `gpt-6-luna`, `gpt-6-luna-2026-08-07` | Deprecated | `gpt-7-luna`        | Jun 11, 2026 |
| **Jan 6, 2027**  | `tts-1`                         | Deprecated | `gpt-realtime-2.1-mini` | Oct 1, 2026  |

## Feature and endpoint deprecations

| Shutdown date    | Affected feature or endpoint | Status     | Recommended replacement | Notice date  |
| ---------------- | ---------------------------- | ---------- | ----------------------- | ------------ |
| **Feb 26, 2027** | `/v1/audio/translations`     | Deprecated | `/v1/realtime`          | Aug 26, 2026 |
"""

ANTHROPIC = """## Model status

| API model name | Current state | Deprecated | Tentative retirement date |
| :---- | :---- | :---- | :---- |
| claude-opus-5-5 | Active | N/A | Not sooner than September 22, 2027 |
| claude-haiku-4-5-20251001 | Deprecated | November 23, 2026 | January 22, 2027 |
| claude-mythos-preview | Deprecated | June 9, 2026 | To be announced |

## Deprecation history

| Retirement date | Deprecated model | Recommended replacement |
| ----- | ----- | ----- |
| January 22, 2027 | `claude-haiku-4-5-20251001` | `claude-haiku-5-5` |
"""

MISTRAL = """<html><body><h2>Deprecated &amp; retired models</h2>
<p>Older models that have been deprecated or retired.</p>
<table><thead><tr><th>Model</th><th>Version</th><th>API</th><th>Deprecation</th>
<th>Retirement</th><th>Alternative</th></tr></thead>
<tbody>
<tr><td><a href="/models/codestral">Codestral</a></td><td>25.08</td>
<td><code>codestral-2508</code> <code>codestral-latest</code></td>
<td>Nov 30, 2026</td><td>Dec 31, 2026</td><td>-</td></tr>
<tr><td>Mistral Medium 3.5</td><td>26.04</td><td>mistral-medium-3-5 mistral-medium-latest</td>
<td>Oct 31, 2026</td><td>Apr 30, 2027</td><td>Mistral Large 4</td></tr>
<tr><td>Codestral 25.01</td><td>25.01</td><td>codestral-2501</td>
<td>Nov 6, 2025</td><td>Nov 30, 2025</td><td>Codestral</td></tr>
<tr><td>Mathstral 7B</td><td>0.1</td><td>-</td><td>-</td><td>-</td><td>Mistral Small 4</td></tr>
</tbody></table></body></html>
"""

XAI = """#### Models

# Models and pricing

| Model | Context | Input / 1M tokens | Output / 1M tokens |
| --- | --- | --- | --- |
| grok-4.7 (< 200k prompt tokens) | 500k | $2.00 | $6.00 |
| grok-4.6 — Deprecated | 500k | $2.00 | $6.00 |

| Mode | Cost |
| --- | --- |
| Speech to Speech (grok-voice-2.0) — Deprecated | $0.08 / min |


#### Migration guides

# Grok model retirement on May 15, 2026

| Model being retired | Redirect target after May 15 |
|---|---|
| `grok-4-0709` | `grok-4.3` with `low` reasoning effort |
| `grok-4.3-mini` | `grok-4.7` with `none` reasoning effort |
"""

DEEPSEEK = """# Change Log

## Date: 2026-09-10

### DeepSeek-V4.1-Flash Release

Change the model name to `deepseek-flash` to call the latest V4.1 Flash model. The
previous-generation models V4 Flash and V4 Flash Vision Exp have been retired; for
compatibility, the model names `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp`
are temporarily routed to V4.1 Flash.

`deepseek-v4-pro` has been retired; calls now go to `deepseek-flash`.

## Date: 2026-04-24

### DeepSeek-V4

The model parameter should be set to `deepseek-v4-pro` or `deepseek-v4-flash`.

The two legacy API model names, `deepseek-chat` and `deepseek-reasoner`, will be
discontinued in three months (2026-07-24).
"""

CATALOG = {
    "gemini-4-argon": "google",
    "gemini-4-carbon": "google",
    "gemini-4-neon": "google",
    "gpt-6-luna": "openai",
    "claude-4.5-haiku": "anthropic",
    "claude-haiku-5-5": "anthropic",
    "claude-opus-5-5": "anthropic",
    "codestral": "mistral",
    "mistral-medium-3.5": "mistral",
    "mistral-small-4": "mistral",
    "grok-4.6": "xai",
    "grok-4.7": "xai",
    "grok-4.3-mini": "xai",
    "deepseek-flash": "deepseek",
    "deepseek-v4-pro": "deepseek",
}
NAMES = {
    "codestral": "codestral",
    "mistral medium 3.5": "mistral-medium-3.5",
    "mistral small 4": "mistral-small-4",
}


def test_google_markdoc_tables() -> None:
    found = ed.parse_page(GOOGLE)
    assert found["gemini-4-argon"] == ed.Entry("2026-12-15", "gemini-4-carbon")
    assert "gemini-4-carbon" not in found  # no shutdown date, no replacement
    assert ed.deprecations("google", GOOGLE, CATALOG) == [
        {
            "id": "gemini-4-argon",
            "shutdown": "2026-12-15",
            "replacement": "gemini-4-carbon",
            "replacement_api": "gemini-4-carbon",
        }
    ]


def test_openai_pipe_table_maps_dated_aliases_and_skips_non_catalog_rows() -> None:
    found = ed.parse_page(OPENAI)
    assert found["gpt-6-luna"] == ed.Entry("2026-12-11", "gpt-7-luna")
    assert found["gpt-6-luna-2026-08-07"] == ed.Entry("2026-12-11", "gpt-7-luna")
    assert "/v1/audio/translations" not in found  # a feature, not a model
    # The replacement is not in the catalog yet: it is named, not mapped.
    assert ed.deprecations("openai", OPENAI, CATALOG) == [
        {
            "id": "gpt-6-luna",
            "shutdown": "2026-12-11",
            "replacement": None,
            "replacement_api": "gpt-7-luna",
        }
    ]


def test_anthropic_status_and_history_combine() -> None:
    found = ed.parse_page(ANTHROPIC)
    assert found["claude-haiku-4-5-20251001"] == ed.Entry("2027-01-22", "claude-haiku-5-5")
    assert "claude-opus-5-5" not in found  # Active; "not sooner than" is no date
    assert "claude-mythos-preview" not in found  # deprecated, date to be announced
    # The API's dated id maps to the catalog's own spelling.
    assert ed.deprecations("anthropic", ANTHROPIC, CATALOG) == [
        {
            "id": "claude-4.5-haiku",
            "shutdown": "2027-01-22",
            "replacement": "claude-haiku-5-5",
            "replacement_api": "claude-haiku-5-5",
        }
    ]


def test_mistral_html_table_matches_display_names() -> None:
    found = ed.parse_page(MISTRAL, marked=True)
    assert found["codestral-2508"] == ed.Entry("2026-12-31", None, "Codestral", True)
    assert found["mistral-medium-3-5"].replacement == "Mistral Large 4"
    # A row with no API id is keyed by its display name, still marked.
    assert found["Mathstral 7B"] == ed.Entry(None, "Mistral Small 4", "Mathstral 7B", True)
    assert ed.deprecations("mistral", MISTRAL, CATALOG, NAMES) == [
        {
            "id": "codestral",
            "shutdown": "2026-12-31",
            "replacement": None,
            "replacement_api": None,
        },
        {
            "id": "mistral-medium-3.5",
            "shutdown": "2027-04-30",
            "replacement": None,
            "replacement_api": "Mistral Large 4",
        },
    ]


def test_xai_guides_date_retirements_and_the_models_page_marks_undated_ones() -> None:
    found = ed.parse_xai(XAI)
    assert found["grok-4-0709"] == ed.Entry("2026-05-15", "grok-4.3", None, True)
    assert found["grok-4.6"] == ed.Entry(None, None, None, True)
    assert found["grok-voice-2.0"].marked
    assert "grok-4.7" not in found  # a priced row with no mark
    assert ed.deprecations("xai", XAI, CATALOG) == [
        {
            "id": "grok-4.3-mini",
            "shutdown": "2026-05-15",
            "replacement": "grok-4.7",
            "replacement_api": "grok-4.7",
        },
        {"id": "grok-4.6", "shutdown": None, "replacement": None, "replacement_api": None},
    ]


def test_xai_page_without_a_models_table_is_a_failure() -> None:
    with pytest.raises(ed.ExtractError):
        ed.parse_xai("# Models\n\nRestyled into cards.\n")


def test_xai_guides_come_from_the_docs_index(monkeypatch: pytest.MonkeyPatch) -> None:
    index = (
        "- [Migration Guides — Model Retirement (May 15, 2026)]"
        "(https://docs.grok.com/developers/migration/may-15-retirement.md)\n"
        "- [Models](https://docs.grok.com/developers/models.md)\n"
    )
    pages = {
        ed.SOURCES["xai"]: "models",
        ed.XAI_INDEX: index,
        "https://docs.grok.com/developers/migration/may-15-retirement.md": "guide",
    }
    monkeypatch.setattr(ed, "fetch", lambda url, html=False: pages[url])
    assert ed.fetch_xai() == "models\n\nguide"


def test_deepseek_change_log_prose() -> None:
    found = ed.parse_changelog(DEEPSEEK)
    assert found["deepseek-chat"] == ed.Entry("2026-07-24", None, None, True)
    assert found["deepseek-reasoner"].shutdown == "2026-07-24"
    # Past tense with no date: the entry's own date, and "to" names the replacement.
    assert found["deepseek-v4-pro"] == ed.Entry("2026-09-10", "deepseek-flash", None, True)
    # Names a call goes to, or that a clause with no leave word routes, never leave.
    assert "deepseek-flash" not in found
    assert "deepseek-v4-flash" not in found
    assert ed.deprecations("deepseek", DEEPSEEK, CATALOG) == [
        {
            "id": "deepseek-v4-pro",
            "shutdown": "2026-09-10",
            "replacement": "deepseek-flash",
            "replacement_api": "deepseek-flash",
        },
    ]


def test_a_change_log_with_no_dated_entry_is_a_failure() -> None:
    with pytest.raises(ed.ExtractError):
        ed.parse_changelog("# Change Log\n\nMoved to the blog.\n")


def test_the_big_three_still_skip_undated_rows() -> None:
    # Anthropic's "To be announced" row names no shutdown and no replacement:
    # no notice, as before.
    assert "claude-mythos-preview" not in ed.parse_page(ANTHROPIC)


def test_the_catalog_carries_a_replacement_by_id_or_name() -> None:
    selector = (
        "<model-options>\n"
        '<model id="mistral-small-4" name="Mistral Small 4" />\n'
        '<model id="claude-haiku-5-5" name="Claude Haiku 5.5" />\n'
        '<model id="mistral-large-3" name="Mistral Large 3" retired-on="2026-11-01" />\n'
        "</model-options>\n"
    )
    assert ed.carries("Mistral Small 4", selector)
    assert ed.carries("claude-haiku-5-5-20261001", selector)
    assert not ed.carries("Mistral Large 4", selector)
    assert not ed.carries("Mistral Large 3", selector)  # retired


@pytest.mark.parametrize(
    ("api_id", "provider", "expected"),
    [
        ("claude-haiku-4-5-20251001", "anthropic", "claude-4.5-haiku"),
        ("claude-opus-5-5", "anthropic", "claude-opus-5-5"),
        ("gpt-6-luna-2026-08-07", "openai", "gpt-6-luna"),
        ("gemini-4-argon", "google", "gemini-4-argon"),
        ("gemini-4-argon", "openai", None),  # another maker's model
        ("claude-opus-5", "anthropic", None),  # 5 is not 5.5
    ],
)
def test_api_ids_map_to_catalog_ids(api_id: str, provider: str, expected: str | None) -> None:
    assert ed.to_catalog(api_id, provider, CATALOG) == expected


@pytest.mark.parametrize(
    ("cell", "day"),
    [
        ("December 15, 2026", "2026-12-15"),
        ("**Dec 11, 2026**", "2026-12-11"),
        ("Sept 3, 2027", "2027-09-03"),
        ("2027-01-22", "2027-01-22"),
        ("Not sooner than September 22, 2027", None),
        ("No shutdown date announced", None),
        ("To be announced", None),
        ("N/A", None),
    ],
)
def test_dates(cell: str, day: str | None) -> None:
    assert ed.parse_date(cell) == day


def test_a_page_with_no_deprecation_table_is_a_failure() -> None:
    with pytest.raises(ed.ExtractError):
        ed.parse_page("# Deprecations\n\nNothing tabulated here.\n")


PAGES = {
    "google": GOOGLE,
    "openai": OPENAI,
    "anthropic": ANTHROPIC,
    "mistral": MISTRAL,
    "xai": XAI,
    "deepseek": DEEPSEEK,
}
DISPLAY = {"codestral": "Codestral", "mistral-medium-3.5": "Mistral Medium 3.5"}


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    update = tmp_path / "update"
    update.mkdir()
    for provider in PAGES:
        (update / f"catalog-{provider}.json").write_text(
            json.dumps({"provider": provider, "models": []})
        )
    selector = tmp_path / "selector.txt"
    selector.write_text(
        "<model-options>\n"
        + "\n".join(f'<model id="{mid}" name="{DISPLAY.get(mid, mid)}" />' for mid in CATALOG)
        + '\n<model id="gemini-3-pro" name="old" retired-on="2026-10-28" />\n</model-options>\n'
    )
    return update, selector


def test_every_maker_the_reader_knows_has_a_page() -> None:
    assert set(ed.SOURCES) == set(PAGES)


def test_the_cli_writes_each_snapshot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    update, selector = _workspace(tmp_path)
    args = ["--selector", str(selector), "--update-dir", str(update)]
    for provider, text in PAGES.items():
        page = tmp_path / f"{provider}.md"
        page.write_text(text)
        args += ["--input", f"{provider}={page}"]
    assert ed.main(args) == 0
    google = json.loads((update / "catalog-google.json").read_text())
    assert google["deprecations"][0]["id"] == "gemini-4-argon"
    assert google["deprecations_source_url"] == ed.SOURCES["google"]
    assert google["models"] == []  # the price reader's fields stay
    mistral = json.loads((update / "catalog-mistral.json").read_text())
    assert [row["id"] for row in mistral["deprecations"]] == ["codestral", "mistral-medium-3.5"]
    out = capsys.readouterr().out
    assert "DEPRECATED gemini-4-argon: shuts down 2026-12-15" in out
    assert "DEPRECATED grok-4.6: no shutdown day, replacement (not in the catalog: None)" in out


def test_an_unreadable_page_keeps_the_committed_list_and_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    update, selector = _workspace(tmp_path)
    kept = [{"id": "gemini-4-argon", "shutdown": "2026-12-15", "replacement": None}]
    monkeypatch.setattr(ed, "committed", lambda path: {"deprecations": kept})
    bad = tmp_path / "bad.md"
    bad.write_text("restyled page with no tables")
    args = ["--selector", str(selector), "--update-dir", str(update), "--provider", "google"]
    assert ed.main([*args, "--input", f"google={bad}"]) == 1
    assert "FAILED google" in capsys.readouterr().out
    assert json.loads((update / "catalog-google.json").read_text())["deprecations"] == kept


def test_the_snapshot_fields_are_plain_data_the_refresh_gate_admits() -> None:
    import automation_integrity

    for provider, text in PAGES.items():
        automation_integrity._plain(ed.deprecations(provider, text, CATALOG, NAMES))
        automation_integrity._plain(ed.SOURCES[provider])
