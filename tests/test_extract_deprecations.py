"""Each maker's deprecations page, read into its price snapshot
(update/extract_deprecations.py).

The pages below are short synthetic copies of each maker's format: Google's
Markdoc tables, OpenAI's pipe table of upcoming shutdowns, and Anthropic's
model status table beside its deprecation history.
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

CATALOG = {
    "gemini-4-argon": "google",
    "gemini-4-carbon": "google",
    "gemini-4-neon": "google",
    "gpt-6-luna": "openai",
    "claude-4.5-haiku": "anthropic",
    "claude-haiku-5-5": "anthropic",
    "claude-opus-5-5": "anthropic",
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


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    update = tmp_path / "update"
    update.mkdir()
    for provider in ("google", "openai", "anthropic"):
        (update / f"catalog-{provider}.json").write_text(
            json.dumps({"provider": provider, "models": []})
        )
    selector = tmp_path / "selector.txt"
    selector.write_text(
        "<model-options>\n"
        + "\n".join(f'<model id="{mid}" name="{mid}" />' for mid in CATALOG)
        + '\n<model id="gemini-3-pro" name="old" retired-on="2026-10-28" />\n</model-options>\n'
    )
    return update, selector


def test_the_cli_writes_each_snapshot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    update, selector = _workspace(tmp_path)
    pages = {"google": GOOGLE, "openai": OPENAI, "anthropic": ANTHROPIC}
    args = ["--selector", str(selector), "--update-dir", str(update)]
    for provider, text in pages.items():
        page = tmp_path / f"{provider}.md"
        page.write_text(text)
        args += ["--input", f"{provider}={page}"]
    assert ed.main(args) == 0
    google = json.loads((update / "catalog-google.json").read_text())
    assert google["deprecations"][0]["id"] == "gemini-4-argon"
    assert google["deprecations_source_url"] == ed.SOURCES["google"]
    assert google["models"] == []  # the price reader's fields stay
    assert "DEPRECATED gemini-4-argon: shuts down 2026-12-15" in capsys.readouterr().out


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

    rows = ed.deprecations("google", GOOGLE, CATALOG)
    automation_integrity._plain(rows)
    automation_integrity._plain(ed.SOURCES["google"])
