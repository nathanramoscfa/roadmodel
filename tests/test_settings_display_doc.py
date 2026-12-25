"""docs/settings-display.md is the OFFLINE contract for turning a selector block
into a surface's real controls.

It exists because those rules live in Python (`_structured_settings`) and
deliberately NOT in the selector — the daily effort/thinking conformance tracker
pins the selector's vocabulary and would revert them. So `read_catalog` / the
planning kit had no way to know that Claude Code's THINKING is a TOGGLE (with the
reasoning level in EFFORT, Ultracode topmost), and emitted raw selector
vocabulary ("Effort: Extra High / Thinking: XHigh") instead.

Since output contract v2 the division of labour is sharper: the SELECTOR owns the
EMISSION rule (which dials a platform exposes at all — a dial it lacks is an
ABSENT line, never "Off"/"N/A"), and this doc owns the DISPLAY rule (what to call
them per surface). Both shapes reach the parser — cached responses, older
releases and exported planning kits still emit v1 — so the table covers BOTH.

A hand-written doc rots. These pin every row of its conformance table to the real
`_structured_settings`, so the doc and the code cannot disagree.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from live_models import always_thinking

from roadmodel.recommend import _structured_settings

DOC = Path(__file__).resolve().parent.parent / "docs" / "settings-display.md"

_TABLE_RE = re.compile(
    r"<!-- conformance-table:start -->(?P<body>.*?)<!-- conformance-table:end -->",
    re.DOTALL,
)

# The table's marker for "the block carried NO such line" — the v2 signal that
# the platform has no such dial. Distinct from an explicit "Off"/"N/A" value,
# which means the dial exists and reads that way.
_ABSENT = "—"

# The table's marker for any model the catalog marks as always thinking.
_ALWAYS_THINKS = "*always thinks*"

# Input columns, in table order, mapped to the parsed-block keys they drive.
# MODEL matters because a model that always thinks has no Thinking toggle.
_INPUT_COLUMNS = ("model", "max_mode", "effort", "thinking", "orchestration")

Row = tuple[str, dict[str, str], dict[str, str]]


def _rows() -> list[Row]:
    """Parse the table into ``(platform, block_fields, expected_settings)``.

    ``block_fields`` holds ONLY the fields the row says the block carried, so an
    ``—`` cell produces a MISSING key rather than an empty string — exactly how
    `parse_response` represents an omitted line.
    """
    body = _TABLE_RE.search(DOC.read_text()).group("body")  # type: ignore[union-attr]
    rows: list[Row] = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 7 or cells[0] == "PLATFORM":
            continue
        platform, *inputs, expected_raw = cells
        block = {
            key: value
            for key, value in zip(_INPUT_COLUMNS, inputs, strict=True)
            if value != _ABSENT
        }
        expected = {}
        for pair in expected_raw.split(";"):
            key, _, value = pair.partition("=")
            expected[key.strip()] = value.strip()
        rows.append((platform, block, expected))
    return rows


def _row_id(row: Row) -> str:
    platform, block, _ = row
    dials = ",".join(f"{k}={v}" for k, v in block.items()) or "no-dials"
    return f"{platform}-{dials}"


def test_the_doc_actually_has_a_conformance_table() -> None:
    assert len(_rows()) >= 20, "conformance table missing or truncated"


def test_the_table_covers_both_contract_versions() -> None:
    """The table must exercise v2 (an explicit EFFORT line) AND v1 (no EFFORT,
    with the level hiding in THINKING) — a table that drifted to one shape would
    stop guarding the other, and both still arrive in production."""
    rows = _rows()
    assert any("effort" in block for _, block, _ in rows), "no v2 (explicit EFFORT) rows"
    assert any("effort" not in block and "thinking" in block for _, block, _ in rows), (
        "no v1 legacy rows (THINKING carrying the effort level)"
    )
    assert any("max_mode" not in block for _, block, _ in rows), (
        "no rows with an ABSENT MAX MODE line — the v2 D1 case is unguarded"
    )


def test_the_table_covers_models_with_and_without_a_thinking_toggle() -> None:
    """A model that always thinks shows no Thinking row; a model that can turn
    thinking off keeps it. Both must stay pinned, on Claude Code and off it."""
    rows = _rows()
    no_toggle = [(p, b) for p, b, e in rows if "model" in b and "thinking" not in e]
    toggle = [(p, b) for p, b, e in rows if "model" in b and "thinking" in e]
    assert {p for p, _ in no_toggle} >= {"Claude Code", "Anthropic API", "OpenRouter"}
    assert any(p == "Claude Code" for p, _ in toggle)


def _names(model: dict[str, object]) -> tuple[str, ...]:
    """Every way a block names a model: its name, its id, "Claude" and its name."""
    return str(model["name"]), str(model["id"]), f"Claude {model['name']}"


@pytest.mark.parametrize("row", _rows(), ids=_row_id)
def test_documented_mapping_matches_structured_settings(row: Row) -> None:
    platform, block, expected = row
    blocks = [block]
    if block.get("model") == _ALWAYS_THINKS:
        blocks = [{**block, "model": n} for m in always_thinking() for n in _names(m)]
    for fields in blocks:
        got = _structured_settings({"platform": platform, **fields})
        assert got == expected, (
            f"docs/settings-display.md says {platform} / {fields} -> {expected}, "
            f"but _structured_settings returned {got}"
        )


def test_claude_code_never_surfaces_a_max_mode_or_orchestration_row() -> None:
    """The two failure modes the doc exists to prevent (v1 legacy input)."""
    got = _structured_settings(
        {
            "platform": "Claude Code",
            "max_mode": "On",
            "thinking": "XHigh",
            "orchestration": "Ultracode",
        }
    )
    assert got == {"effort": "XHigh", "ultracode": "On", "thinking": "On"}
    assert got["thinking"] == "On"  # a toggle — never "XHigh"


def test_a_model_that_always_thinks_gets_no_thinking_key() -> None:
    """Claude Code 2.1.281 / 2.1.300: no Thinking switch on a model that always
    thinks, and a saved "off" has no effect — so neither an engine's On nor its
    Off may reach the display as a setting to apply."""
    for model in (name for m in always_thinking() for name in _names(m)):
        for thinking in ("On", "Off"):
            got = _structured_settings(
                {"platform": "Claude Code", "model": model, "effort": "High", "thinking": thinking}
            )
            assert got == {"effort": "High"}, (model, thinking, got)
    kept = _structured_settings(
        {"platform": "Claude Code", "model": "Opus 5", "effort": "High", "thinking": "Off"}
    )
    assert kept == {"effort": "High", "thinking": "Off"}


def test_claude_code_v2_block_has_no_max_mode_key() -> None:
    """D1 at the display layer: a v2 Claude Code block carries no MAX MODE line
    (Claude Code has no such control), so no max_mode key may appear."""
    got = _structured_settings(
        {"platform": "Claude Code", "effort": "Max", "thinking": "On", "orchestration": "None"}
    )
    assert got == {"effort": "Max", "thinking": "On"}
    assert "max_mode" not in got


def test_non_cursor_surface_without_a_max_mode_line_shows_no_max_mode() -> None:
    """The catch-all branch's D1 fix: v1 pinned MAX MODE to "Off" everywhere, so
    an Anthropic-API pick displayed a Max Mode row for a dial that surface does
    not have. With the line absent, the row must be absent too."""
    got = _structured_settings({"platform": "Anthropic API", "effort": "Max", "thinking": "On"})
    assert got == {"effort": "Max", "thinking": "On"}
    assert "max_mode" not in got


def test_openai_api_surfaces_intelligence_not_max_mode() -> None:
    """The dogfood display bug: a GPT pick on the direct OpenAI API showed a
    spurious "Max Mode: On" and hid its reasoning effort. OpenAI's reasoning
    surface must render as Intelligence (like Codex), with NO max_mode key —
    even if the selector erroneously emitted MAX MODE On."""
    got = _structured_settings(
        {"platform": "OpenAI API", "max_mode": "On", "thinking": "High", "orchestration": "None"}
    )
    assert got == {"intelligence": "High"}
    assert "max_mode" not in got


# --- Codex's dial, everywhere it is described (#700) --------------------------

_ROOT = DOC.parent.parent
_CODEX_LEVELS: list[str] = json.loads(
    (_ROOT / "update" / "codex-reasoning.json").read_text(encoding="utf-8")
)["reasoning_effort"]
# Codex's own labels (`reasoning_effort_label` in its TUI, v0.179.0).
_CODEX_LABELS = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra High",
    "max": "Max",
    "ultra": "Ultra",
}


def _between(path: str, start: str, end: str) -> str:
    text = (_ROOT / path).read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path}: {start!r} is not there exactly once"
    return " ".join(text.split(start)[1].split(end)[0].split())


def test_every_codex_level_has_a_label() -> None:
    assert set(_CODEX_LEVELS) == set(_CODEX_LABELS), (
        "Codex's dial changed: add the label its picker shows, then name the "
        "level in settings-display.md, the phase template and the example context"
    )


@pytest.mark.parametrize("level", _CODEX_LEVELS)
@pytest.mark.parametrize(
    ("path", "start", "end"),
    [
        ("docs/settings-display.md", "- Codex's levels are", ". `Ultra` is"),
        ("docs/templates/phase-roadmap-template.md", "the reasoning-effort dial; values are", "("),
        ("docs/templates/phase-roadmap-template.md", "INTELLIGENCE values:", ". Ultra is"),
        ("docs/templates/phase-roadmap-template.md", "| Intelligence |", "|"),
        ("docs/user-context.example.md", "Exposes Intelligence as the only", ")"),
    ],
)
def test_each_description_of_codex_names_every_level(
    path: str, start: str, end: str, level: str
) -> None:
    listed = {
        w.strip(" `").lower() for w in re.split(r"[/,(){}—]| and | or ", _between(path, start, end))
    }
    label = _CODEX_LABELS.get(level, level)
    assert {label.lower(), label.lower().replace("extra ", "x")} & listed, f"{path}: no {label}"


def test_codex_never_shows_claude_codes_word() -> None:
    for platform in ("Codex", "OpenAI API"):
        got = _structured_settings({"platform": platform, "effort": "Ultracode", "thinking": "On"})
        assert got == {"intelligence": "Ultra"}
