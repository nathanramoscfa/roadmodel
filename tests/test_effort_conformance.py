"""Tests for the Claude Code effort/thinking docs extractor + conformance gate.

Covers ``update/extract_claude_code_effort.py`` (deterministic parse of the
in-scope docs sections, offline, against a committed sample slice) and
``update/validate_effort_conformance.py`` (the per-PR gate that the selector's
Claude Code effort/thinking vocabulary stays consistent with the docs):

- Extractor parses the per-model effort matrix + ultracode/ultrathink facts
  from the sample model-config.md slice.
- Extractor fails loudly when the docs are restructured.
- Conformance PASSES on the committed selector + committed docs snapshot
  (this is the real CI gate — a drifting selector edit makes it red).
- Conformance FAILS on an undocumented value in the EFFORT enum (check A1), an
  effort word smuggled back into the THINKING toggle (check A2 — the v1
  ``THINKING: Max`` regression), an unsupported per-model effort claim
  (check B), and ultracode/ultrathink conflation (check C).
- ``Ultracode`` passes check A only while the docs snapshot still documents
  ultracode as a real ``/effort`` setting — the acceptance is evidence-based,
  not a hardcoded allowance.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
EXTRACTOR = UPDATE_DIR / "extract_claude_code_effort.py"
CONFORMANCE = UPDATE_DIR / "validate_effort_conformance.py"
SAMPLE_MD = REPO_ROOT / "tests" / "fixtures" / "model-config-sample.md"
# The live in-scope span as published 2026-09-04, captured verbatim. The docs
# reworded the ultrathink pass-through sentence in mid-August, which the
# extractor's prose-fragment anchor treated as a restructure — it failed every
# day from 2026-08-12 to 2026-09-04 over a rewrite that changed no fact it
# parses. SAMPLE_MD keeps the older wording, so the pair pins both.
LIVE_MD = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-09.md"

# The real committed artifacts the per-PR gate runs against.
REAL_SELECTOR = REPO_ROOT / "docs" / "model-selector.txt"
REAL_SNAPSHOT = UPDATE_DIR / "claude-code-effort.json"


def _load_extractor():
    sys.path.insert(0, str(UPDATE_DIR))
    try:
        mod = importlib.import_module("extract_claude_code_effort")
        return importlib.reload(mod)
    finally:
        sys.path.pop(0)


def _load_conformance():
    sys.path.insert(0, str(UPDATE_DIR))
    try:
        mod = importlib.import_module("validate_effort_conformance")
        return importlib.reload(mod)
    finally:
        sys.path.pop(0)


def _run_conformance(selector: Path, snapshot: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(CONFORMANCE),
            "--selector",
            str(selector),
            "--snapshot",
            str(snapshot),
        ],
        capture_output=True,
        text=True,
    )


# --------------------------------------------------------------------------- #
# Extractor
# --------------------------------------------------------------------------- #


def test_extractor_parses_in_scope_sections() -> None:
    mod = _load_extractor()
    snapshot = mod.build_snapshot(SAMPLE_MD.read_text(), source_url="file://sample")

    assert snapshot["per_model_effort"] == {
        "Fable 5": ["low", "medium", "high", "xhigh", "max"],
        "Opus 4.8": ["low", "medium", "high", "xhigh", "max"],
        "Opus 4.7": ["low", "medium", "high", "xhigh", "max"],
        "Opus 4.6": ["low", "medium", "high", "max"],
        "Sonnet 4.6": ["low", "medium", "high", "max"],
    }
    # Sonnet 4.6 / Opus 4.6 do NOT support xhigh — the exact drift the gate guards.
    assert "xhigh" not in snapshot["per_model_effort"]["Sonnet 4.6"]
    assert snapshot["effort_levels"] == ["low", "medium", "high", "xhigh", "max"]

    assert snapshot["default_effort"]["Opus 4.7"] == "xhigh"
    assert snapshot["default_effort"]["Sonnet 4.6"] == "high"

    ultracode = snapshot["ultracode"]
    assert ultracode["is_setting"] is True
    assert ultracode["is_effort_level"] is False
    assert ultracode["sends_effort"] == "xhigh"
    assert ultracode["session_only"] is True
    assert ultracode["orchestrates_workflows"] is True

    ultrathink = snapshot["ultrathink"]
    assert ultrathink["is_per_turn_keyword"] is True
    assert ultrathink["changes_session_effort"] is False
    assert "think hard" in ultrathink["not_recognized"]

    assert snapshot["extended_thinking"]["cannot_disable_on"] == ["Fable 5"]
    assert "Option+T" in snapshot["extended_thinking"]["on_off_controls"]
    assert len(snapshot["section_sha256"]) == 64


def test_parse_effort_table_splits_oxford_comma_list() -> None:
    """Regression: the live docs (2026-07-14) list a row's models as an
    Oxford-comma list ("Sonnet 5, Opus 4.8, and Opus 4.7"), not just "and".
    Splitting on "and" alone left the bogus name "Sonnet 5, Opus 4.8," which
    the tracker flagged as a new model every day (11 dup issues). Each named
    model must become its own key; no comma-joined fragment survives."""
    mod = _load_extractor()
    table = (
        "| Model | Levels |\n"
        "| --- | --- |\n"
        "| Sonnet 5, Opus 4.8, and Opus 4.7 | `low`, `high`, `max` |\n"
        "| Opus 4.6 and Sonnet 4.6 | `low`, `high` |\n"
    )
    per_model = mod.parse_effort_table(table)

    assert set(per_model) == {"Sonnet 5", "Opus 4.8", "Opus 4.7", "Opus 4.6", "Sonnet 4.6"}
    assert not any("," in name for name in per_model), (
        f"comma-joined name survived: {list(per_model)}"
    )
    assert per_model["Sonnet 5"] == ["low", "high", "max"]
    assert per_model["Opus 4.7"] == ["low", "high", "max"]
    assert per_model["Sonnet 4.6"] == ["low", "high"]


def test_extractor_cli_writes_snapshot(tmp_path: Path) -> None:
    out = tmp_path / "effort.json"
    result = subprocess.run(
        [
            sys.executable,
            str(EXTRACTOR),
            "--input",
            str(SAMPLE_MD),
            "--output",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(out.read_text())
    assert data["per_model_effort"]["Opus 4.8"] == ["low", "medium", "high", "xhigh", "max"]


def test_extractor_raises_on_restructured_docs() -> None:
    mod = _load_extractor()
    # Missing the "### Adjust effort level" start heading entirely.
    with pytest.raises(mod.ExtractError):
        mod.build_snapshot("# Some other page\n\nNo effort section here.\n", source_url="x")


# --------------------------------------------------------------------------- #
# Conformance gate
# --------------------------------------------------------------------------- #


def test_conformance_passes_on_committed_artifacts() -> None:
    """The real gate: committed selector must conform to the committed snapshot."""
    result = _run_conformance(REAL_SELECTOR, REAL_SNAPSHOT)
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"
    assert "PASS" in result.stdout


def test_conformance_flags_undocumented_effort_level(tmp_path: Path) -> None:
    """Check A1: an undocumented value in the EFFORT enum → FAIL.

    Output contract v2 moved the reasoning scale out of THINKING and into
    EFFORT, so EFFORT is the enum the vocabulary check must police.
    """
    drifted = REAL_SELECTOR.read_text().replace(
        "EFFORT: [Low/Medium/High/XHigh/Max/Ultracode]",
        "EFFORT: [Low/Medium/High/XHigh/Max/Ultracode/Ultra]",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "check A" in result.stderr
    assert "Ultra" in result.stderr


def test_conformance_flags_effort_word_in_thinking_toggle(tmp_path: Path) -> None:
    """Check A2: an effort word back in the THINKING enum → FAIL.

    ``THINKING: Max`` is the v1 bug the EFFORT/THINKING split exists to kill: no
    surface's thinking toggle has a `Max` position, so it is a setting no
    operator can apply. A cron re-merging the two fields must go red.
    """
    drifted = REAL_SELECTOR.read_text().replace(
        "THINKING: [On/Off]",
        "THINKING: [On/Off/Max]",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "check A (thinking toggle)" in result.stderr
    assert "Max" in result.stderr


def test_conformance_ultracode_acceptance_is_snapshot_gated(tmp_path: Path) -> None:
    """``Ultracode`` is accepted in EFFORT only on the snapshot's own evidence.

    It is not a row in the docs' effort table — it is the session SETTING set
    through the same `/effort` command. Demote it in the snapshot (docs retire
    it) and the selector's `Ultracode` value must fail check A rather than ride
    a hardcoded allowance.
    """
    snapshot = json.loads(REAL_SNAPSHOT.read_text())
    assert snapshot["ultracode"]["is_setting"] is True  # the fact being relied on
    snapshot["ultracode"]["is_setting"] = False
    drifted_snapshot = tmp_path / "effort.json"
    drifted_snapshot.write_text(json.dumps(snapshot))

    result = _run_conformance(REAL_SELECTOR, drifted_snapshot)
    assert result.returncode == 1
    assert "check A (effort vocabulary)" in result.stderr
    assert "Ultracode" in result.stderr


def test_conformance_flags_unsupported_per_model_effort(tmp_path: Path) -> None:
    """Check B: tying Sonnet 4.6 to xhigh (which it does not support) → FAIL."""
    drifted = REAL_SELECTOR.read_text().replace(
        "</thinking-context>",
        "    Sonnet 4.6 always runs at xhigh effort.\n  </thinking-context>",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "check B" in result.stderr
    assert "Sonnet 4.6" in result.stderr


def test_conformance_flags_ultracode_ultrathink_conflation(tmp_path: Path) -> None:
    """Check C: dropping the ultrathink distinction entirely → FAIL."""
    drifted = REAL_SELECTOR.read_text().replace("ultrathink", "ultracode")
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "check C" in result.stderr
    assert "ultrathink" in result.stderr


def test_extract_block_anchors_to_real_tag() -> None:
    """The inline `<orchestration-context>` reference inside <thinking-context>
    must not be mistaken for the element's opening tag."""
    mod = _load_conformance()
    selector = REAL_SELECTOR.read_text()
    orch = mod.extract_block(selector, "orchestration-context")
    think = mod.extract_block(selector, "thinking-context")
    assert orch.strip().startswith("Orchestration (Claude Code's Dynamic Workflows")
    assert "</thinking-context>" not in orch
    assert "ultrathink" in think


def test_conformance_flags_wrapped_per_model_effort(tmp_path: Path) -> None:
    """Check B must catch a per-model claim whose model name and effort token
    fall on different (hard-wrapped) lines."""
    drifted = REAL_SELECTOR.read_text().replace(
        "</thinking-context>",
        "    On Sonnet 4.6 the recommender may emit\n"
        "    THINKING `XHigh` here.\n  </thinking-context>",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "check B" in result.stderr
    assert "Sonnet 4.6" in result.stderr


def test_conformance_allows_docs_faithful_fallback_prose(tmp_path: Path) -> None:
    """A correct fallback statement naming a model + an unsupported level
    (mirroring the docs) must NOT be flagged."""
    drifted = REAL_SELECTOR.read_text().replace(
        "</thinking-context>",
        "    On Opus 4.6, an xhigh request falls back to high "
        "(it has no xhigh tier).\n  </thinking-context>",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 0, f"stdout={result.stdout}\nstderr={result.stderr}"


def test_conformance_flags_semantic_conflation(tmp_path: Path) -> None:
    """Check C must catch ultrathink described with ultracode's session /
    orchestration semantics even when per-turn decoy markers remain."""
    drifted = REAL_SELECTOR.read_text().replace(
        "on that turn only;",
        "on that turn only; it is ALSO a session setting that sends `xhigh` "
        "for the whole session and orchestrates Dynamic Workflows, exactly "
        "like ultracode;",
    )
    selector = tmp_path / "selector.txt"
    selector.write_text(drifted)

    result = _run_conformance(selector, REAL_SNAPSHOT)
    assert result.returncode == 1
    assert "conflation" in result.stderr


def test_extractor_parses_the_current_live_docs_wording() -> None:
    """Regression for the 24-day outage: the 2026-09 docs must parse.

    The docs reworded '... are not recognized as keywords' to '... doesn't
    recognize them as keywords'. The extractor anchored on the prose fragment
    rather than the fact, so it exited 4 ("expected docs anchors missing
    (restructure?)") every day while the facts it extracts were unchanged.
    """
    mod = _load_extractor()
    snapshot = mod.build_snapshot(LIVE_MD.read_text(), source_url="file://live")

    # Every model row the current table lists, including the two added since
    # the older fixture was captured.
    assert snapshot["per_model_effort"]["Fable 5.1"] == ["low", "medium", "high", "xhigh", "max"]
    assert snapshot["per_model_effort"]["Opus 5"] == ["low", "medium", "high", "xhigh", "max"]
    assert snapshot["per_model_effort"]["Sonnet 4.6"] == ["low", "medium", "high", "max"]
    assert snapshot["effort_levels"] == ["low", "medium", "high", "xhigh", "max"]

    # The reworded sentence still yields the pass-through keyword facts.
    assert snapshot["ultrathink"]["is_per_turn_keyword"] is True
    assert snapshot["ultrathink"]["changes_session_effort"] is False
    assert "think hard" in snapshot["ultrathink"]["not_recognized"]

    # ultracode stays a setting that sends xhigh — the gate depends on it.
    assert snapshot["ultracode"]["is_setting"] is True
    assert snapshot["ultracode"]["sends_effort"] == "xhigh"

    # Both no-disable models, not just the last one in the sentence.
    assert snapshot["extended_thinking"]["cannot_disable_on"] == ["Fable 5.1", "Fable 5"]

    # The docs moved the default-effort fact from a sentence into a list item;
    # "*" is the blanket default, with per-model carve-outs beside it.
    assert snapshot["default_effort"] == {"*": "high", "Opus 4.7": "xhigh"}

    # Every model in this table is catalogued now (Fable 5.1, Opus 5.5 and
    # Sonnet 5.5 joined KNOWN_MODELS on 2026-09-29), so none is handed to the
    # catalog cron; test_extractor_flags_unexpected_model covers a new one.
    assert snapshot["unexpected_models"] == []


def test_extractor_survives_prose_rewording_around_its_facts() -> None:
    """Anchors must track facts, not sentence grammar.

    Paraphrasing the sentences that carry the in-scope facts, while leaving
    the facts themselves intact, must NOT read as a restructure.
    """
    mod = _load_extractor()
    md = (
        LIVE_MD.read_text()
        .replace(
            "Claude Code passes other phrases such as",
            "Claude Code treats other phrases, among them",
        )
        .replace("and doesn't recognize them as keywords.", "as plain text.")
    )
    snapshot = mod.build_snapshot(md, source_url="x")
    assert "think hard" in snapshot["ultrathink"]["not_recognized"]


def test_extractor_raises_when_ultracode_xhigh_link_lost() -> None:
    """The extractor must fail loud (not emit sends_effort=None) if the docs
    reword the ultracode→xhigh phrasing — that would silently disable the gate."""
    mod = _load_extractor()
    md = SAMPLE_MD.read_text().replace(
        "it sends `xhigh` to the model", "it sends extra-high effort"
    )
    with pytest.raises(mod.ExtractError):
        mod.build_snapshot(md, source_url="x")


def test_extractor_flags_unexpected_model() -> None:
    """A new model row is FLAGGED (catalog cron's lane), parsed but recorded
    in unexpected_models rather than silently absorbed."""
    mod = _load_extractor()
    md = SAMPLE_MD.read_text().replace(
        "| Fable 5                 | `low`, `medium`, `high`, `xhigh`, `max` |",
        "| Fable 5                 | `low`, `medium`, `high`, `xhigh`, `max` |\n"
        "| Haiku 5                 | `low`, `medium`                         |",
    )
    snap = mod.build_snapshot(md, source_url="x")
    assert "Haiku 5" in snap["unexpected_models"]
    assert "Haiku 5" in snap["per_model_effort"]


# --------------------------------------------------------------------------- #
# Provider-bullet locators (issue #517)
#
# Checks D/E/F used to find each provider's enumeration by grepping a prose
# phrase out of the whole <thinking-context>. That prose is written by the same
# cron Opus pass the checks gate, so a legitimate reword ("reasoning-effort
# knob" -> "`reasoning_effort` knob") made the anchor miss, check D report
# "could not find the enumeration", and the Codex lane deadlock: the gate is
# fatal and runs BEFORE the PR-open step, so every later run retried the same
# edit and failed the same way.
#
# These pin the two properties that fix requires: TOLERANT to rewording, still
# STRICT about content.
# --------------------------------------------------------------------------- #

# A miniature <thinking-context> with the same bullet shape as the real one:
# a dial-description list, then an output-mapping list.
_BULLETS = """    - OpenAI (Codex, OpenAI API): {openai_dial} — `minimal`, `low`,
      `medium`, `high`, `xhigh` (the top tier; model-dependent).
    - Gemini (Google API, Gemini CLI): a discrete {gemini_dial} —
      `low`, `medium`, `high` — across generations.
    - DeepSeek (DeepSeek API): a thinking toggle (`enabled` /
      `disabled`, default `enabled`) plus a {deepseek_dial} —
      `high`, `max` (default `high`).
    - OpenAI `minimal` \u2192 `Off`; `low` \u2192 `Low`; `medium` \u2192 `Medium`;
      `high` \u2192 `High`; `xhigh` (e.g. `gpt-5.3-codex-high`) \u2192 `XHigh`.
"""


def _thinking(
    openai_dial="reasoning-effort knob",
    gemini_dial="thinking-level knob",
    deepseek_dial="reasoning-effort enum",
):
    mod = _load_conformance()
    text = _BULLETS.format(
        openai_dial=openai_dial, gemini_dial=gemini_dial, deepseek_dial=deepseek_dial
    )
    return mod, mod._collapse(text)


@pytest.mark.parametrize(
    "dial",
    [
        "reasoning-effort knob",  # the original wording
        "`reasoning_effort` knob",  # the exact reword that deadlocked the lane
        "reasoning_effort control",
        "reasoning effort levels",
        "reasoning-effort dial",
    ],
)
def test_codex_enumeration_survives_dial_rewording(dial: str) -> None:
    mod, flat = _thinking(openai_dial=dial)
    assert mod.openai_bullet_reasoning_tokens(flat) == {
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
    }, f"dial wording {dial!r} broke the OpenAI enumeration locator"


@pytest.mark.parametrize(
    "dial",
    [
        "thinking-level knob",
        "thinking level control",
        "`thinking_level` setting",
        "thinking levels",
    ],
)
def test_gemini_enumeration_survives_dial_rewording(dial: str) -> None:
    mod, flat = _thinking(gemini_dial=dial)
    assert mod.gemini_level_tokens(flat) == {"low", "medium", "high"}


def test_deepseek_enumeration_survives_rename_that_collides_with_openai() -> None:
    """DeepSeek renamed to OpenAI's noun must NOT pick up OpenAI's levels.

    The old code told the two apart by "knob" (OpenAI) vs "enum" (DeepSeek), so
    this rename would have silently cross-contaminated them. Bullet scoping
    makes the noun irrelevant.
    """
    mod, flat = _thinking(deepseek_dial="reasoning-effort knob")
    assert mod.deepseek_effort_tokens(flat) == {"high", "max"}
    assert mod.openai_bullet_reasoning_tokens(flat) == {
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
    }


def test_deepseek_toggle_scoped_to_its_own_bullet() -> None:
    mod, flat = _thinking()
    assert mod.deepseek_toggle_tokens(flat) == {"enabled", "disabled"}


def test_openai_mapping_not_pinned_to_vocabulary_endpoints() -> None:
    """The mapping locator must not hardcode the first/last level.

    The old anchor was ``OpenAI `minimal` ... \u2192 `XHigh```, so adding a tier at
    either end emptied the set and the check reported "could not find the
    mapping" instead of the real disagreement.
    """
    mod, flat = _thinking()
    assert mod.openai_mapping_reasoning_tokens(flat) == {
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
    }


def test_enumeration_falls_back_when_no_dial_phrase_matches() -> None:
    """An unrecognisable dial noun degrades to the structural locator, not to empty.

    Empty is what deadlocked the lane; a slightly-less-precise read keeps it moving.
    """
    mod, flat = _thinking(openai_dial="wibble")
    assert mod.openai_bullet_reasoning_tokens(flat) == {
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
    }


def test_fallback_ignores_lone_backticked_non_levels() -> None:
    """A single backticked config key or model id is not an enumeration."""
    mod = _load_conformance()
    assert (
        mod._fallback_enumeration("- Foo (bar): set `MAX_THINKING_TOKENS=0` to disable.") == set()
    )
    assert mod._fallback_enumeration("- Foo (bar): `low`, `high` are the levels.") == {
        "low",
        "high",
    }


def test_missing_provider_bullet_is_still_a_failure() -> None:
    """Tolerance is about WORDING only — a genuinely absent bullet must be caught."""
    mod = _load_conformance()
    flat = mod._collapse("    - Gemini (Google API): a thinking-level knob — `low`, `high`.\n")
    assert mod.openai_bullet_reasoning_tokens(flat) == set()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


def test_extractor_reads_the_2_1_284_ultracode_wording() -> None:
    """Claude Code 2.1.284 made ultracode a toggle that keeps the session's
    effort; only `claude --effort ultracode` also sets xhigh. The one-phrase
    anchor ("sends `xhigh`") failed the tracker on the reworded docs
    (2026-09-29). The xhigh link must still be found, and the new fact kept."""
    mod = _load_extractor()
    md = SAMPLE_MD.read_text().replace(
        "it sends `xhigh` to the model",
        "at whichever effort level the session is at. Turning ultracode on or off "
        "with `/effort` or the `ultracode` setting leaves the effort level unchanged. "
        "The `--effort ultracode` flag and the Agent SDK `effortLevel` value turn it "
        "on and also set the level to `xhigh`",
    )
    assert "sends `xhigh`" not in md
    ultracode = mod.build_snapshot(md, source_url="x")["ultracode"]
    assert ultracode["sends_effort"] == "xhigh"
    assert ultracode["keeps_session_effort"] is True
    assert ultracode["xhigh_via"] == "claude --effort ultracode"
    # Before 2.1.284 the /effort command itself set xhigh.
    old = mod.build_snapshot(SAMPLE_MD.read_text(), source_url="x")["ultracode"]
    assert (old["keeps_session_effort"], old["xhigh_via"]) == (False, "/effort ultracode")


def test_template_says_how_to_reach_ultracode_after_2_1_284() -> None:
    flat = " ".join(
        (REPO_ROOT / "docs" / "templates" / "phase-roadmap-template.md").read_text().split()
    )
    assert "reached by launching `claude --effort ultracode`" in flat
    assert "`/effort xhigh` then `/effort ultracode`" in flat
    prompt = " ".join((REPO_ROOT / "update" / "prompt-claude-code.md").read_text().split())
    assert "Never write that `/effort ultracode` alone sets `xhigh`" in prompt


LIVE_MD_0929 = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-09-29.md"


def test_extractor_reads_the_2026_09_29_docs() -> None:
    """The Claude Code docs as of 2.1.284-2.1.285. Two misses on this page
    reached the selector on 2026-09-29: ultracode's reworded xhigh link failed
    the tracker, and the plural carve-out "Opus 5.5 and Sonnet 5.5 default to
    `medium`" went unread, so the next run struck Opus 5.5's true default."""
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_0929.read_text(), source_url="file://live")
    assert snap["default_effort"] == {
        "*": "high",
        "Opus 5.5": "medium",
        "Sonnet 5.5": "medium",
        "Opus 4.7": "xhigh",
    }
    assert snap["per_model_effort"]["Sonnet 5.5"] == ["low", "medium", "high", "xhigh", "max"]
    assert snap["ultracode"]["sends_effort"] == "xhigh"
    assert snap["ultracode"]["keeps_session_effort"] is True
    assert snap["unexpected_models"] == []


def test_check_g_refuses_a_default_written_into_the_selector() -> None:
    """A vendor's default reaches the catalog through the snapshot. A copy in the
    prose would strand its next change, since a refresh may not edit prose."""
    gate = _load_conformance()
    snapshot = json.loads(REAL_SNAPSHOT.read_text())
    assert gate.check_default_effort(REAL_SELECTOR.read_text(), snapshot) == []
    written = (
        "<thinking-context>\nDefault effort is `high` on every model that supports\n"
        "effort, except Opus 4.7 (`xhigh`) and Opus 5.5 (`medium`).\n"
        "</thinking-context>\n"
    )
    failures = gate.check_default_effort(written, snapshot)
    assert any("'Opus 5.5'" in f for f in failures), failures
    assert any("'Opus 4.7'" in f for f in failures), failures
    # Naming a model and the word "default" is fine without a level.
    plain = "<thinking-context>\nOpus 5.5 is the new default Opus model.\n</thinking-context>\n"
    assert gate.check_default_effort(plain, snapshot) == []
    # No map, nothing to check.
    assert gate.check_default_effort(written, {}) == []


LIVE_MD_1106 = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-11-06.md"


def test_extractor_reads_two_defaults_in_one_sentence() -> None:
    """The docs put both exceptions in one sentence on 2026-10-30, and the second
    default bled into the first clause: Opus 5.5 and Sonnet 5.5 read `xhigh`."""
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_1106.read_text(), source_url="file://live")
    assert snap["default_effort"] == {
        "*": "high",
        "Opus 5.5": "medium",
        "Sonnet 5.5": "medium",
        "Haiku 5.5": "medium",
        "Opus 4.7": "xhigh",
    }


def test_a_sentence_the_level_table_contradicts_stops_the_run() -> None:
    """The refresh publishes defaults with no human step, so the sentence and the
    table, which do not share a parser, must agree first."""
    mod = _load_extractor()
    text = LIVE_MD_1106.read_text()
    moved = text.replace("Haiku 5.5 default to `medium`", "Haiku 5.5 default to `low`")
    assert moved != text
    with pytest.raises(mod.ExtractError, match="default effort"):
        mod.build_snapshot(moved, source_url="file://live")


def test_a_reworded_default_sentence_stops_the_run() -> None:
    mod = _load_extractor()
    text = LIVE_MD_1106.read_text()
    gone = text.replace("The model's default effort: `high` on every model", "Models start")
    gone = gone.replace("default to `medium`", "start at `medium`")
    gone = gone.replace("defaults to `", "starts at `")
    with pytest.raises(mod.ExtractError):
        mod.build_snapshot(gone, source_url="file://live")


def test_a_default_the_docs_stop_stating_is_routed_for_review() -> None:
    mod = _load_extractor()
    old = {"default_effort": {"*": "high", "Opus 4.7": "xhigh"}}
    new = {"default_effort": {"*": "high"}}
    assert mod.snapshot_shrink(old, new) == ["default_effort: Opus 4.7"]
    # A moved value is the vendor's change to make, not a removal.
    assert mod.snapshot_shrink(old, {"default_effort": {"*": "max", "Opus 4.7": "low"}}) == []


LIVE_MD_1112 = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-11-12.md"
ALL_LEVELS = ["low", "medium", "high", "xhigh", "max"]


def test_extractor_reads_the_2026_11_10_docs() -> None:
    """The docs added Fable 5.2 on 2026-11-10 and reworded both default
    statements: the table row says "the Fable 5.2, ..., and Haiku 5.5 models" and
    the blanket default became "Other models ... default to `high`". Neither
    parser read its new form, the two disagreed, and the tracker stopped, so
    Fable 5.2 never reached Claude Code. The effort table now has a family row,
    "Fable models", which stands for the versions the page names."""
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_1112.read_text(), source_url="file://live")
    assert snap["default_effort"] == {
        "*": "high",
        "Fable 5.2": "medium",
        "Opus 5.5": "medium",
        "Sonnet 5.5": "medium",
        "Haiku 5.5": "medium",
        "Opus 4.7": "xhigh",
    }
    assert snap["per_model_effort"]["Fable 5.2"] == ALL_LEVELS
    assert snap["per_model_effort"]["Fable 5.1"] == ALL_LEVELS
    assert "Fable models" not in snap["per_model_effort"]
    assert snap["extended_thinking"]["cannot_disable_on"] == [
        "Opus 5.5",
        "Sonnet 5.5",
        "Haiku 5.5",
        "Fable 5.2",
        "Fable 5.1",
    ]
    assert snap["unexpected_models"] == []


def test_a_family_row_the_page_names_no_version_of_stops_the_run() -> None:
    mod = _load_extractor()
    table = "| Model | Levels |\n| :- | :- |\n| Nova models | `low` |\n| Opus 5.5 | `low` |\n"
    with pytest.raises(mod.ExtractError, match="Nova models"):
        mod.parse_effort_table(table)


# --------------------------------------------------------------------------- #
# Always-thinking models (2026-10-20)
#
# The docs reworded "Thinking cannot be turned off on X" to "You can't turn
# thinking off on X, ..., or the Fable models". The extractor read only the old
# wording, so from #585 (2026-09-10) the snapshot's cannot_disable_on was [] and
# nothing noticed — while Claude Code 2.1.281 / 2.1.300 stopped offering the
# Thinking switch on those models at all.
# --------------------------------------------------------------------------- #

LIVE_MD_1020 = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-10-20.md"
ALWAYS_THINKING = ["Opus 5.5", "Sonnet 5.5", "Haiku 5.5", "Fable 5.1", "Fable 5"]
ALWAYS_THINKING_IDS = (
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "claude-fable-5.1",
    "claude-fable-5",
)


def _live_listed(selector: str) -> list[str]:
    """The ALWAYS_THINKING_IDS the selector still offers. Check H skips a
    retired model, and each one retires on its own date (Fable 5 on
    2026-10-28, Fable 5.1 on 2026-12-01), so a fixed count or name breaks the
    day the next one leaves."""
    gate = _load_conformance()
    live = {a.get("id") for a in gate.selector_models(selector) if "retired-on" not in a}
    return [mid for mid in ALWAYS_THINKING_IDS if mid in live]


def test_extractor_reads_the_2026_10_20_no_disable_wording() -> None:
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_1020.read_text(), source_url="file://live")
    assert snap["extended_thinking"]["cannot_disable_on"] == ALWAYS_THINKING
    assert snap["extended_thinking"]["on_off_controls"] == [
        "Option+T",
        "Alt+T",
        "alwaysThinkingEnabled",
        "MAX_THINKING_TOKENS=0",
    ]
    assert snap["unexpected_models"] == []  # Haiku 5.5 is catalogued (#1151)


def test_extractor_expands_the_family_in_the_2026_09_29_wording() -> None:
    """ "You can't turn thinking off on Opus 5.5, Sonnet 5.5, or the Fable
    models" — the sentence the old regex missed from 2026-09-29 on."""
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_0929.read_text(), source_url="file://live")
    assert snap["extended_thinking"]["cannot_disable_on"] == [
        "Opus 5.5",
        "Sonnet 5.5",
        "Fable 5.1",
        "Fable 5",
    ]


@pytest.mark.parametrize(
    "sentence, expected",
    [
        ("Thinking cannot be turned off on Fable 5.1 or Fable 5.", ["Fable 5.1", "Fable 5"]),
        # A family expands in effort-table order (here Fable 5 before Fable 5.1).
        (
            "You can’t turn thinking off on Haiku 5.5 and Fable models.",
            ["Haiku 5.5", "Fable 5", "Fable 5.1"],
        ),
        ("THINKING CAN'T BE TURNED OFF ON Opus 5.5.", ["Opus 5.5"]),
        ("You cannot turn off thinking on the Fable 5 models.", ["Fable 5", "Fable 5.1"]),
    ],
)
def test_extractor_reads_the_fact_in_any_wording(sentence: str, expected: list[str]) -> None:
    mod = _load_extractor()
    table = ["Fable 5", "Fable 5.1", "Opus 5.5", "Haiku 5.5"]
    got = mod.parse_extended_thinking(sentence + "\n", table)["cannot_disable_on"]
    assert got == expected


def test_extractor_refuses_an_empty_list_when_the_docs_state_the_fact() -> None:
    """The fail-loud sanity check: the span still says thinking can't be
    turned off, but no list parsed — a reword, not a fact change."""
    mod = _load_extractor()
    md = LIVE_MD_1020.read_text().replace(
        "You can't turn thinking off on Opus 5.5, Sonnet 5.5, Haiku 5.5, or the Fable models.",
        "Some models keep thinking on whatever you set.",
    )
    assert "Thinking can't be turned off" in md  # the quoted UI string remains
    with pytest.raises(mod.ExtractError, match="cannot_disable_on"):
        mod.build_snapshot(md, source_url="x")
    # An unknown family is just as unreadable.
    with pytest.raises(mod.ExtractError, match="Mythos"):
        mod.parse_extended_thinking(
            "You can't turn thinking off on the Mythos models.\n", ["Opus 5.5"]
        )
    # Docs that never say it (no mention at all) are an honest empty list.
    plain = mod.parse_extended_thinking("Press `Option+T` to toggle thinking.\n", ["Opus 5.5"])
    assert plain["cannot_disable_on"] == []


def test_committed_snapshot_lists_the_always_thinking_models() -> None:
    """Every model the catalog marks always-thinking is in the snapshot. Read
    from the catalog, not a fixed list: a retired model may leave the docs, as
    Fable 5 did on 2026-11-10, and the refresh then failed on this pin."""
    snapshot = json.loads(REAL_SNAPSHOT.read_text())
    catalog = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())
    marked = {m["name"] for m in catalog["models"] if m.get("always_thinks")}
    assert marked
    assert marked <= set(snapshot["extended_thinking"]["cannot_disable_on"])


# --- shrink guard ---------------------------------------------------------- #


def test_snapshot_shrink_reports_dropped_entries() -> None:
    mod = _load_extractor()
    old = json.loads(REAL_SNAPSHOT.read_text())
    assert mod.snapshot_shrink(old, old) == []
    new = json.loads(json.dumps(old))
    new["extended_thinking"]["cannot_disable_on"].remove("Haiku 5.5")
    new["extended_thinking"]["cannot_disable_on"].append("Opus 6")  # growth is fine
    new["extended_thinking"]["on_off_controls"].remove("Alt+T")
    new["per_model_effort"]["Opus 4.8"].remove("max")
    del new["per_model_effort"]["Sonnet 4.6"]
    assert mod.snapshot_shrink(old, new) == [
        "extended_thinking.cannot_disable_on: Haiku 5.5",
        "extended_thinking.on_off_controls: Alt+T",
        "per_model_effort.Opus 4.8: max",
        "per_model_effort: Sonnet 4.6 (whole row)",
    ]
    # The empty list the old extractor wrote, against a full one, is the
    # removal this guard exists for.
    emptied = json.loads(json.dumps(old))
    emptied["extended_thinking"]["cannot_disable_on"] = []
    assert len(mod.snapshot_shrink(old, emptied)) == len(
        old["extended_thinking"]["cannot_disable_on"]
    )


def test_extractor_cli_queues_a_shrink_for_review(tmp_path: Path) -> None:
    # The baseline is the 2026-10-20 docs' own snapshot, not the committed one,
    # which moves with every docs change (Fable 5.2 in, Fable 5 out, 11-10).
    baseline = tmp_path / "committed.json"
    snap = _load_extractor().build_snapshot(LIVE_MD_1020.read_text(), source_url="file://live")
    baseline.write_text(json.dumps(snap))
    queue = tmp_path / "review.json"

    def run(md: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(EXTRACTOR),
                "--input",
                str(md),
                "--output",
                str(tmp_path / "out.json"),
                "--baseline",
                str(baseline),
                "--review-queue",
                str(queue),
            ],
            capture_output=True,
            text=True,
        )

    result = run(LIVE_MD_1020)
    assert result.returncode == 0, result.stderr
    assert not queue.exists(), "an unchanged fact list must queue nothing"

    # The 2026-09-04 docs list only the Fable models: three entries "dropped".
    result = run(LIVE_MD)
    assert result.returncode == 0, result.stderr
    assert "DROPS" in result.stderr
    titles = [item["title"] for item in json.loads(queue.read_text())]
    assert (
        'chore(claude-code): docs snapshot dropped extended_thinking.cannot_disable_on "Opus 5.5"'
        in titles
    )
    assert len([t for t in titles if "cannot_disable_on" in t]) == 3


# --- check H: always-thinks vs the docs ----------------------------------- #


def _mark_always_thinks(selector: str, ids: tuple[str, ...]) -> str:
    import re

    pattern = r'(<model id="(?:' + "|".join(map(re.escape, ids)) + r')" name="[^"]*")'
    marked, count = re.subn(pattern, r'\1 always-thinks="yes"', selector)
    assert count == len(ids)
    return marked


def _docs_1020() -> dict[str, object]:
    """The 2026-10-20 docs' snapshot, which lists ALWAYS_THINKING. Check H's
    tests read it rather than the committed snapshot, which moves with every
    docs change (Fable 5.2 in, Fable 5 out, 2026-11-10)."""
    snap: dict[str, object] = _load_extractor().build_snapshot(
        LIVE_MD_1020.read_text(), source_url="file://live"
    )
    return snap


def _docs_1020_file(tmp_path: Path) -> Path:
    path = tmp_path / "snapshot-1020.json"
    path.write_text(json.dumps(_docs_1020()))
    return path


def test_check_h_warns_but_passes_without_the_attribute(tmp_path: Path) -> None:
    """The committed selector may not carry always-thinks yet: warnings only."""
    selector = REAL_SELECTOR.read_text()
    if 'always-thinks="yes"' in selector:
        selector = selector.replace(' always-thinks="yes"', "")
    path = tmp_path / "selector.txt"
    path.write_text(selector)
    queue = tmp_path / "review.json"
    result = subprocess.run(
        [
            sys.executable,
            str(CONFORMANCE),
            "--selector",
            str(path),
            "--snapshot",
            str(_docs_1020_file(tmp_path)),
            "--review-queue",
            str(queue),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout
    # Five models are listed; each retired one is skipped.
    live = _live_listed(selector)
    assert result.stdout.count("WARNING check H") == len(live)
    titles = [item["title"] for item in json.loads(queue.read_text())]
    assert sorted(titles) == sorted(
        f'chore(selector): "{mid}" always thinks in Claude Code but lacks always-thinks="yes"'
        for mid in live
    )


def test_check_h_is_silent_when_selector_and_docs_agree(tmp_path: Path) -> None:
    gate = _load_conformance()
    snapshot = _docs_1020()
    selector = REAL_SELECTOR.read_text().replace(' always-thinks="yes"', "")
    marked = _mark_always_thinks(selector, ALWAYS_THINKING_IDS)
    assert gate.check_always_thinks(marked, snapshot) == []
    path = tmp_path / "selector.txt"
    path.write_text(marked)
    result = _run_conformance(path, _docs_1020_file(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "WARNING" not in result.stdout


def test_check_h_warns_on_a_marked_model_the_docs_do_not_list() -> None:
    gate = _load_conformance()
    snapshot = _docs_1020()
    selector = REAL_SELECTOR.read_text().replace(' always-thinks="yes"', "")
    # Fable 5.2 is newer than the 2026-10-20 docs, so they do not list it.
    marked = _mark_always_thinks(selector, (*ALWAYS_THINKING_IDS, "claude-fable-5.2"))
    warnings = gate.check_always_thinks(marked, snapshot)
    assert len(warnings) == 1 and "'claude-fable-5.2'" in warnings[0]
    assert "do not list" in warnings[0]
    # A retired model is never offered: never a warning (opus-4.8 retired 2026-10-28).
    retired = _mark_always_thinks(selector, (*ALWAYS_THINKING_IDS, "opus-4.8"))
    assert gate.check_always_thinks(retired, snapshot) == []
    # A non-Claude model is outside these docs: never a warning.
    other = _mark_always_thinks(selector, (*ALWAYS_THINKING_IDS, "gemini-3-pro"))
    assert gate.check_always_thinks(other, snapshot) == []
    # And the stale empty list warns on every marked model, the other direction.
    stale = json.loads(json.dumps(snapshot))
    stale["extended_thinking"]["cannot_disable_on"] = []
    assert len(
        gate.check_always_thinks(_mark_always_thinks(selector, ALWAYS_THINKING_IDS), stale)
    ) == len(_live_listed(selector))
    items = gate.always_thinks_review_items(warnings)
    assert (
        items[0][0]
        == 'chore(selector): "claude-fable-5.2" is marked always-thinks="yes" but the docs let thinking turn off'
    )


def test_prompt_makes_removed_controls_drift_not_no_ops() -> None:
    prompt = " ".join((UPDATE_DIR / "prompt-claude-code.md").read_text().split())
    assert "is a contract change, never a `considered no-op`" in prompt
    assert '"needs_review"' in prompt
    assert (
        "`THINKING` is NOT a setting on the models in `extended_thinking.cannot_disable_on`"
        in prompt
    )
    assert "must never offer `THINKING: Off` for those models" in prompt


LIVE_MD_1223 = REPO_ROOT / "tests" / "fixtures" / "model-config-sample-2026-12-23.md"


def test_extractor_reads_the_2026_12_23_docs() -> None:
    """With Opus 5.6 and Sonnet 5.6 the docs grouped effort and thinking under
    "## Effort and thinking", raised "Extended context" to "##", wrote ranges
    ("Opus 4.7 and later") in place of each version, and listed the defaults
    one bullet per level. The tracker stopped on the end heading, so no second
    source named Opus 5.6 and the catalog held it back. A range covers every
    version of the family at or above it that the page names anywhere."""
    mod = _load_extractor()
    snap = mod.build_snapshot(LIVE_MD_1223.read_text(), source_url="file://live")
    for model in ("Opus 5.6", "Opus 5.5", "Opus 5", "Opus 4.8", "Opus 4.7", "Sonnet 5.6"):
        assert snap["per_model_effort"][model] == ALL_LEVELS
    assert snap["per_model_effort"]["Opus 4.6"] == ["low", "medium", "high", "max"]
    assert "later" not in snap["per_model_effort"]
    assert snap["default_effort"] == {
        "*": "high",
        "Fable 5.2": "medium",
        "Opus 5.6": "medium",
        "Opus 5.5": "medium",
        "Sonnet 5.6": "medium",
        "Sonnet 5.5": "medium",
        "Haiku 5.5": "medium",
        "Opus 4.7": "xhigh",
    }
    assert snap["extended_thinking"]["cannot_disable_on"] == [
        "Opus 5.6",
        "Opus 5.5",
        "Sonnet 5.6",
        "Sonnet 5.5",
        "Haiku 5.5",
        "Fable 5.2",
        "Fable 5.1",
    ]
    assert snap["unexpected_models"] == ["Opus 5.6", "Sonnet 5.6"]


def test_a_range_the_page_names_no_version_of_stops_the_run() -> None:
    mod = _load_extractor()
    table = "| Model | Levels |\n| :- | :- |\n| Nova 2 and later | `low` |\n| Opus 5.5 | `low` |\n"
    with pytest.raises(mod.ExtractError, match="Nova 2 and later"):
        mod.parse_effort_table(table)
