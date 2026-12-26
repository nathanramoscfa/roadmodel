# tests/test_roadmap_templates.py
"""Guards on the roadmap templates' step-completion contract.

0.2.32 introduced the verbatim "Step N is complete." line and, with it, a
"Follow-ups (non-blocking)" note the agent was told to place AFTER that
line. In practice that clause produced the exact "are we done or not?"
confusion it was meant to fix: every completion line arrived with a
trailer of undisposed findings. The contract now is dispose-before-
declare — every finding reaches its Triage destination first, and the
completion line is the last line of the response. These tests keep the
old allowance from creeping back into either template.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "docs" / "templates"
PHASE = TEMPLATES / "phase-roadmap-template.md"
PROJECT = TEMPLATES / "project-roadmap-template.md"

# Any sentence that tells the agent to put something AFTER the completion
# line is the regression. The prohibitions in the templates mention the
# phrase too ("no 'Follow-ups (non-blocking)'"), so match the *directive*
# shape, not the bare phrase.
_TRAILER_DIRECTIVE = re.compile(
    r"(note|report|put|place)[^.]{0,80}"
    r"(\"|“)?Follow-ups\s*\(non-blocking\)(\"|”)?[^.]{0,80}AFTER",
    re.IGNORECASE | re.DOTALL,
)


@pytest.mark.parametrize("path", [PHASE, PROJECT], ids=["phase", "project"])
def test_no_trailer_after_completion_line(path: Path) -> None:
    text = path.read_text()
    hit = _TRAILER_DIRECTIVE.search(text)
    assert hit is None, (
        f"{path.name} tells the agent to place a note AFTER the completion "
        f"line again: {hit.group(0)[:120]!r}. Findings are disposed of "
        "BEFORE the line; nothing follows it."
    )


@pytest.mark.parametrize("path", [PHASE, PROJECT], ids=["phase", "project"])
def test_dispose_before_declare_present(path: Path) -> None:
    text = path.read_text()
    required = [
        "is complete. You can now move on to",
        "LAST line of the response",
        'Done" means done',
    ]
    missing = [phrase for phrase in required if phrase not in text]
    assert not missing, f"{path.name} is missing dispose-before-declare phrases: {missing}"


def test_phase_template_lifecycle_copies_agree() -> None:
    """Stage 6 exists in three places in the phase template (STYLE RULES,
    the Overview prose lifecycle, the per-step XML <lifecycle>). All three
    must carry the no-trailer rule, or an agent reading only one copy
    reverts to the old behaviour."""
    text = PHASE.read_text()
    # The XML copy is wrapped at ~30 columns, so match across whitespace.
    flat = re.sub(r"\s+", " ", text)
    assert flat.count("LAST line of the response") >= 2
    assert "DISPOSE OF EVERY FINDING" in flat
    assert "Phase {{N}} is complete. You can now move on to Phase {{N+1}}." in flat


# ---------------------------------------------------------------------------
# Status rule (0.2.37): the roadmap on main is the ledger. Each step / phase
# carries a `**Status:**` line that the step's OWN PR flips at Stage 3, so a
# step reads Complete on main exactly when its PR merged. These guards keep
# the three lifecycle copies (and the paste-prompts' currency check) agreeing
# on that — a template that drops the Stage-3 mark silently reverts every
# project to "ask the AI to mark things complete" reconciliation passes.
# ---------------------------------------------------------------------------

PROMPT_PHASE = TEMPLATES / "prompt-phase-roadmap.md"
PROMPT_PROJECT = TEMPLATES / "prompt-project-roadmap.md"
STEP_COMMAND = ROOT / "docs" / "claude-commands" / "roadmap-step.md"


def test_phase_template_status_rule_in_all_lifecycle_copies() -> None:
    text = PHASE.read_text()
    flat = re.sub(r"\s+", " ", text)
    # STYLE RULES + Overview rule paragraph.
    assert "Status rule" in text
    assert "**Status rule.**" in text
    # Overview prose lifecycle, Stage 3.
    assert "**Open the PR, then mark the step.**" in text
    # Per-step XML <lifecycle>, Stage 3 (wrapped at ~30 columns).
    assert "OPEN THE PR, THEN MARK THE STEP" in flat
    # Stage 6 presupposes the mark, in both the prose and the XML copy.
    assert flat.count("carries this step's `Complete` Status line") >= 2
    # Every step skeleton (Step 1 and the final QA step) starts Not started.
    assert text.count("**Status:** Not started") >= 2
    # The final QA step marks the phase in the parent roadmap.
    assert "Mark the phase complete in the parent project roadmap" in flat


def test_project_template_status_ledger() -> None:
    text = PROJECT.read_text()
    flat = re.sub(r"\s+", " ", text)
    assert "**Open the PR, then mark the step.**" in text
    assert "carries the step's `Complete` Status line" in flat
    # Phase 1, Phase 2, and Phase N skeletons.
    assert text.count("**Status:** Not started") >= 3
    # §8 summary table carries the Status column.
    assert "| Complexity   | Status      |" in text


@pytest.mark.parametrize(
    ("path", "phrase"),
    [
        (PROMPT_PHASE, "OPEN THE PR, THEN MARK THE STEP"),
        (PROMPT_PROJECT, "Open the PR, then mark the step"),
        (PROMPT_PHASE, 'its STYLE RULES have no "Project setup rule"'),
        (
            PROMPT_PROJECT,
            "Phase 1 does not open with `#### 1.1 Project setup` (the Project setup rule)",
        ),
    ],
    ids=["phase-prompt", "project-prompt", "phase-prompt-setup", "project-prompt-setup"],
)
def test_prompt_currency_check_covers_stage_3(path: Path, phrase: str) -> None:
    """Step 0 of each paste-prompt stops on a stale kit. It must check the
    Stage-3 wording too, or a pre-0.2.37 kit (no Status lines) passes the
    Stage-6 check and bakes the old lifecycle into every step. A kit without
    the Project setup rule writes a roadmap whose steps assume a repository
    nothing creates (#1789)."""
    step_0 = path.read_text().split("Step 0 — ", 1)[1].split("Step 0b — ", 1)[0]
    assert phrase in re.sub(r"\s+", " ", step_0)


def test_roadmap_step_command_gates_on_status() -> None:
    text = STEP_COMMAND.read_text()
    flat = re.sub(r"\s+", " ", text)
    assert "## 2. Status gate" in text
    # Legacy backfill never guesses a step behind shipped work.
    assert "confirmed by the operator" in flat
    # Idempotency + sequencing.
    assert "already reads `Complete`" in text
    assert "does not read `Complete`" in text
    # Legacy backfill is deterministic: merged PR by head branch.
    assert "gh pr list --state merged" in text
    assert "--head" in text
    # Never invent completion from git history.
    assert "Never mark a step complete on your own judgement" in flat
    # The Stage-3 mark itself.
    assert "docs: mark Phase {{PHASE}} Step {{STEP}} complete" in text


def test_roadmap_step_reads_a_settings_table_as_intent() -> None:
    """A Settings table freezes the model and effort on the day the roadmap
    was written. On 2026-09-22 a jackson-opt step stalled because its table
    said `Claude Opus 5 · Max` while the session ran Opus 5.5 — the model its
    provider had just made the default, and a Max written under the old
    uncapped posture. The gate must not block on either, and must not lose
    the record of what actually ran."""
    text = STEP_COMMAND.read_text()
    flat = re.sub(r"\s+", " ", text)
    # A newer version in the same line satisfies the gate …
    assert "newer version in the same line" in flat
    assert "Opus 5 → Opus 5.5" in flat
    # … but a different line still stops: never start on an unintended model.
    assert "a different line" in flat
    assert "Do not start the step on a model it did not intend" in flat
    # Codex's instructions say only "based on GPT-6"; the exact model and
    # effort are in the session rollout. A family name alone must not stop the
    # step (2026-10-09: pyeconomics Step 2 stopped on a correctly picked
    # GPT-6 Sol because the session could not see "Sol").
    assert "Read your own model" in flat
    assert "rollout-*.jsonl" in flat
    assert '`"model"` (e.g. `gpt-6.1-sol`) and `"effort"`' in flat
    # The lookup must work from PowerShell on Windows: the rollout records
    # `e:\Code\…` where the shell prints `E:\Code\…` or `E:/Code/…`, and the
    # live session holds its rollout open, so .NET's ReadAllText fails on it
    # (both seen on the PC's pyeconomics sessions, 2026-10-09). A rollout from
    # another directory is another repo's session, never a fallback.
    assert "`%USERPROFILE%\\.codex` on Windows" in flat
    assert "Compare the paths case- and slash-insensitively" in flat
    assert "PowerShell's `Get-Content`), not .NET's `ReadAllText`" in flat
    assert "Never take a rollout from another directory" in flat
    assert "${CODEX_HOME:-" not in text
    assert "A family name alone is never a reason to stop" in flat
    assert "GPT-6 Sol → GPT-6.1 Sol" in flat
    # The operator sets the level they chose: no posture rule overrides it
    # (2026-10-29; it used to cap a top rung under `capped`).
    assert "Keep a top rung only when" not in flat
    # What ran is recorded in the step's own PR; history is never rewritten.
    assert "Settings updated <YYYY-MM-DD>: was" in flat
    assert "Never rewrite the table of a step that reads `Complete`" in flat
    assert "the §3 Settings update" in flat


REFRESH_COMMAND = ROOT / "docs" / "claude-commands" / "roadmap-refresh.md"


# ---------------------------------------------------------------------------
# Completion is shown where a reader looks (0.2.40): the Status line sits
# directly under each step heading, a Complete step's heading ends in ✅ (so
# the preview, the outline and the table of contents show progress), the
# phase roadmap carries its own Status line under the title, and its Summary
# Table a Status column. Before this, the line hid below Goal/Branch/Deploys.
# ---------------------------------------------------------------------------


def test_phase_template_puts_status_at_the_step_heading() -> None:
    text = PHASE.read_text()
    flat = re.sub(r"\s+", " ", text)
    headings = re.findall(r"^## Step [^\n]*$", text, re.M)
    assert len(headings) >= 3  # Step 1, Step 2, the QA step
    for heading in headings:
        after = text[text.index(heading) :]
        assert re.match(
            re.escape(heading) + r"\n\n\*\*Status:\*\* Not started\n\n> \*\*Goal:\*\*", after
        ), f"Status is not directly under: {heading}"
    # No step keeps its Status line in the old place, after Deploys.
    assert not re.search(
        r"^\*\*Deploys:\*\*[^\n]*(?:\n(?!\n)[^\n]*)*\n\n\*\*Status:\*\*", text, re.M
    )
    # The phase's own Status line, under the title.
    assert re.search(
        r"^# Phase \{\{N\}\} Roadmap — [^\n]*\n\n\*\*Status:\*\* Not started\n", text, re.M
    )
    # ✅ on completion: the Status rule, both Stage-3 copies, the QA step.
    assert "`## Step 3 — {{Step Title}} ✅`" in text
    assert "append ` ✅` to the step's `## Step` heading" in flat
    assert flat.count("✅") >= 6
    # The Summary Table's Status column, set by the same Stage-3 commit.
    assert "| Model          | Status             |" in text
    assert "Summary Table Status cell" in flat


def test_roadmap_step_marks_completion_at_the_heading() -> None:
    flat = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "(directly under its heading)" in flat
    assert "append ` ✅` to its `## Step {{STEP}}` heading" in flat
    assert "Summary Table Status cell" in flat
    assert "phase-level `**Status:**`" in flat
    # An old-layout roadmap is migrated in the step's PR, never left mixed.
    assert "Status lines sit after `**Deploys:**`" in flat
    assert "Change no Status value while moving it" in flat


def test_roadmap_refresh_migrates_status_to_the_heading() -> None:
    flat = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "directly under the step's `## Step N — …` heading" in flat
    assert "Move an existing `**Status:**` line there" in flat
    assert "`## Step 3 — 4B Estimators ✅`" in flat
    assert "a step that does not, has none" in flat
    assert "a `**Status:**` line directly under its `# ` title" in flat
    assert "a Status column in its Summary Table" in flat


# ---------------------------------------------------------------------------
# A phase is marked the way a step is (0.2.44): its Status line sits directly
# under its `### Phase` heading and a Complete phase's heading ends in ✅, as
# does its phase roadmap's title. Before this the project roadmap only had a
# Status line below the Goal and the metadata badge, so jackson-opt's five
# shipped phases looked no different from the two ahead of them.
# ---------------------------------------------------------------------------


def test_project_template_puts_phase_status_at_the_heading() -> None:
    text = PROJECT.read_text()
    flat = re.sub(r"\s+", " ", text)
    headings = re.findall(r"^### Phase [^\n]*$", text, re.M)
    assert len(headings) >= 3  # Phase 1, Phase 2, Phase N
    for heading in headings:
        after = text[text.index(heading) :]
        assert re.match(
            re.escape(heading) + r"\n\n\*\*Status:\*\* Not started\n\n\*\*Goal:\*\*", after
        ), f"Status is not directly under: {heading}"
    # No phase keeps its Status line in the old place, after the Goal.
    assert not re.search(r"^\*\*Goal:\*\*[^\n]*\n\n\*\*Status:\*\*", text, re.M)
    # ✅ on completion: the style rule, the §4 checklist, §5 Stage 3.
    assert "and appends ` ✅` to the heading" in flat
    assert "### Phase N — <Title> (ends in ` ✅` once Complete)" in text
    assert "with ` ✅` appended to its `### Phase` heading" in flat


def test_phase_template_marks_the_phase_title_and_parent_heading() -> None:
    flat = re.sub(r"\s+", " ", PHASE.read_text())
    # Status rule, both Stage-3 copies, the QA step, the closing criteria.
    assert "appends ` ✅` to this file's `# ` title and to the parent's `### Phase {{N}}`" in flat
    assert flat.count("appended to this roadmap's `# ` title") == 2
    assert "directly under its heading, and the heading ends in ✅" in flat
    assert "the title and every step heading end in ✅" in flat
    assert "Phase {{N}} entry (under a ✅ heading)" in flat


def test_roadmap_step_marks_the_phase_heading_on_the_final_step() -> None:
    flat = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert (
        "appends ` ✅` to this roadmap's `# ` title and to the parent's "
        "`### Phase {{PHASE}}` heading" in flat
    )
    # An old-layout project roadmap is migrated in the step's PR.
    assert "sits after its Goal, or a Complete phase has no ✅" in flat
    assert "update every Markdown link to a heading whose anchor that changed" in flat


def test_roadmap_refresh_marks_phases_at_the_heading() -> None:
    flat = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "every `### Phase` gets a `**Status:**` line directly under its heading" in flat
    assert "`### Phase 5 — Downside-risk efficient frontier ✅`" in flat
    assert "`# Phase 5 Roadmap — Downside-risk efficient frontier ✅`" in flat
    assert "a phase that does not, has none" in flat
    assert "change no Status value while moving it" in flat
    # A heading's anchor changes with its ✅; links to it are kept working.
    assert "Update every link in the repo's Markdown that points at the old anchor" in flat


def test_project_prompt_refuses_a_kit_with_the_old_phase_status_layout() -> None:
    flat = re.sub(r"\s+", " ", PROMPT_PROJECT.read_text())
    assert "`**Status:**` line sits after its **Goal:**" in flat
    assert "directly under its `### Phase` heading" in flat


def test_roadmap_refresh_gives_every_phase_roadmap_a_project_section() -> None:
    """On 2026-09-23 both refreshed projects had phase roadmaps the project
    roadmap never listed (reversi's 31.5, roadmodel's 4.5-4.10), so the
    ledger showed nothing underway while 31.5 was mid-beta."""
    flat = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "A phase roadmap with no `### Phase` section of its own" in flat
    assert "a one-paragraph Goal drawn from the phase roadmap's own overview" in flat
    assert "the project ledger hides the phase that is underway" in flat


def test_roadmap_commands_carry_the_kit_refresh_in_their_own_pr() -> None:
    """The daily updater re-exports roadmodel's kit into planning/. Four
    projects track it, so every release left their working trees dirty and
    each needed a hand-made chore(planning) PR (jackson-opt #40, paperlock
    #75). The step or refresh PR now carries it as its own commit."""
    for command in (STEP_COMMAND, REFRESH_COMMAND):
        flat = re.sub(r"\s+", " ", command.read_text())
        assert "the only uncommitted edits to tracked files are under `planning/`" in flat
        assert "`chore(planning): refresh the roadmodel kit to <version>`" in flat
        assert "Kit files the repo does not track stay untracked" in flat
        assert "An uncommitted edit to any other tracked file: stop and report it" in flat


def test_phase_prompt_refuses_a_kit_with_the_old_status_layout() -> None:
    flat = re.sub(r"\s+", " ", PROMPT_PHASE.read_text())
    assert "a step's Status line sits after its `**Deploys:**` line" in flat
    assert "directly under every `## Step` heading" in flat


def test_roadmap_refresh_is_bookkeeping_that_runs_no_step() -> None:
    """On 2026-09-22 the operator ran /roadmap-step expecting bookkeeping and
    got a whole step implemented. /roadmap-refresh is the command they meant:
    it marks what shipped and re-selects upcoming Settings, and must never
    execute a task block or touch a completed step."""
    text = REFRESH_COMMAND.read_text()
    flat = re.sub(r"\s+", " ", text)
    # Runs nothing, edits only roadmaps.
    assert "without executing any step" in flat
    assert "Do NOT run any step's `<task>` block" in flat
    assert "Do not start any step" in flat
    # The ledger comes from merged PRs on each step's own Branch, never judgement.
    assert "gh pr list --state merged --head" in text
    assert "Never mark a step complete on your own judgement" in flat
    # A step with no PR on record BEHIND shipped work is the operator's call,
    # never "Not started" by default: on 2026-09-23 a literal reading would
    # have marked ~220 shipped reversi steps (roadmaps older than Branch
    # lines) Not started, then re-planned every one of them.
    assert "unverified" in flat
    assert "Do not decide either way, and do not write `Not started`" in flat
    assert "Complete — confirmed by the operator <YYYY-MM-DD> (no PR on record)" in flat
    assert "only then continue" in flat
    # … and when the operator hands it back, evidence decides, cited — the
    # operator could not answer for reversi's 221 pre-Branch steps either.
    assert "If the operator hands the call back" in flat
    assert "Complete — verified <YYYY-MM-DD>: <evidence>" in flat
    assert "never a guess" in flat
    # Settings are re-selected the same way the roadmap was written …
    assert "planning/model-selector.txt" in text and "planning/user-context.md" in text
    assert "do not call any external API" in flat
    # … for the current step onward only; completed steps are history.
    assert "The current step is the first step" in flat
    assert "Never touch a step that reads `Complete`" in flat
    assert "Settings updated <YYYY-MM-DD> (refresh): was" in flat
    # OpenCode refuses '@' and Gemini refuses '!{' / '@{' — keep it portable.
    assert "@" not in text and "!{" not in text


def test_every_command_ships_to_every_agent() -> None:
    """A command file in docs/claude-commands/ that the updater does not
    list never reaches Codex, Antigravity or VS Code."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "update_projects", ROOT / "scripts" / "update_projects.py"
    )
    assert spec and spec.loader
    up = importlib.util.module_from_spec(spec)
    import sys as _sys

    # A dataclass resolves its module through sys.modules by the SPEC's name.
    _sys.modules.setdefault(spec.name, up)
    spec.loader.exec_module(up)
    on_disk = {p.stem for p in (ROOT / "docs" / "claude-commands").glob("*.md")}
    assert on_disk == set(up.COMMANDS)


RECOMMEND_COMMAND = ROOT / "docs" / "claude-commands" / "roadmodel-recommend.md"


def test_recommend_command_asks_for_the_ladder_a_roadmap_shows() -> None:
    """/roadmodel-recommend classifies a prompt itself, then takes its table
    from `roadmodel ladder` (MCP: `roadmap_settings`), the call every roadmap
    step's Settings come from. Its PRIMARY list must be exactly the categories
    the ladder accepts, or a classification fails the call. Like a roadmap it
    recommends on merit and leaves the pick to the operator, and it only
    recommends: the prompt runs when the operator says `go`."""
    from roadmodel.scoring import CATEGORIES

    text = RECOMMEND_COMMAND.read_text()
    flat = re.sub(r"\s+", " ", text)
    primary = text.split("**PRIMARY category**", 1)[1].split("When the prompt spans", 1)[0]
    assert re.findall(r"^  - `([a-z-]+)`:", primary, re.M) == list(CATEGORIES)
    assert "MCP tool `roadmap_settings`" in flat
    assert "`roadmodel ladder --category <c> --complexity <x>` (add `--novel`" in flat
    assert "Never write a ladder by hand" in flat
    assert text.count("$ARGUMENTS") == 1
    assert "never on a usage pool's state" in flat
    assert "do not carry out the prompt" in flat and "next message is `go`" in flat
    # The answer opens with the one overall recommendation (2026-12-23).
    answer = text.split("## 3. Answer", 1)[1]
    assert re.search(r"^1\. `\*\*Suggested:\*\* <model> · <level> on <platform>", answer, re.M)
    assert "Best fit:" not in text


# A ladder table's row labels (roadmodel 0.2.95 on): each rank a bold group
# row over its indented Model / Platform / Level / AA / Price rows.
LADDER_SHAPE = [
    (f"**{rank}**" if field == "Model" else "", field)
    for rank in ("Pick", "Runner\u2011up", "Backup")
    for field in ("Model", "Platform", "Level", "AA", "Price")
]


def _ladders(text: str) -> list[list[str]]:
    """Each ladder table's lines, its `|  |  | Cost | Balanced | Quality |`
    header through its last row."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if re.match(r"^\|\s*\|\s*\|\s*Cost\b", line):
            j = i
            while j < len(lines) and lines[j].startswith("|"):
                j += 1
            out.append(lines[i:j])
    return out


def _ladder_shape(ladder: list[str]) -> list[tuple[str, str]]:
    """Each body row's rank cell and field name: the rank on its first row,
    blank under it (2026-10-25: no `&nbsp;` indent, which some viewers drew
    as a blob)."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in ladder[2:]]
    return [(r[0], r[1]) for r in rows]


def test_every_settings_table_carries_a_backup_row() -> None:
    """The backup lived only in the rationale's last sentence and the
    selection blocks at the foot of the file, so an operator looking at a
    step's Settings table could not see what to switch to. Every table in
    the template carries one: the three single-column platform variants
    directly under Model, and the ladders (the default and the step
    skeletons) as their third rank, under Pick and Runner-up."""
    lines = PHASE.read_text().splitlines()
    model_rows = [i for i, line in enumerate(lines) if line.startswith("| Model ")]
    assert len(model_rows) >= 3
    for i in model_rows:
        assert lines[i + 1].startswith("| Backup "), lines[i]
    ladders = _ladders(PHASE.read_text())
    assert len(ladders) >= 3
    for ladder in ladders:
        assert _ladder_shape(ladder) == LADDER_SHAPE, ladder
    flat = re.sub(r"\s+", " ", PHASE.read_text())
    assert "Every table carries Model / Backup / Platform / Conversation" in flat
    assert (
        "Each rank — **Pick**, **Runner‑up**, **Backup** — names the first of its rows from a "
        "column of its own (blank below it, no `&nbsp;`)"
    ) in flat
    assert "There is no Thinking row: Thinking is always On" in flat


def test_ladders_and_the_summary_table_fit_80_columns() -> None:
    """The 0.2.93 ladder first stacked each option's fields in one cell with
    `<br>`, and the eight-column Summary Table passed 130 columns, in
    roadmaps whose prose wraps at 80. Its next layout, one field a row,
    read badly in a Markdown preview 400–520px wide (2026-10-24), so a
    ladder became a list per column (0.2.94), and the operator then chose a
    table again: Cost / Balanced / Quality columns, each rank a bold group
    row over indented field rows (0.2.95). The Summary Table has four
    columns."""
    for path in (PHASE, PROJECT):
        text = path.read_text()
        lines = text.splitlines()
        assert not any("<br>" in ln for ln in lines if ln.startswith("| ")), path.name
        assert not any(ln.startswith("| Rank ") for ln in lines), path.name
        assert _ladders(text), path.name
        for ladder in _ladders(text):
            assert _ladder_shape(ladder) == LADDER_SHAPE, path.name
    text = PHASE.read_text()
    summary = text[text.index("## Summary Table") : text.index("## Model selection blocks")]
    head = next(ln for ln in summary.splitlines() if ln.startswith("| Step "))
    assert [c.strip() for c in head.strip("|").split("|")] == ["Step", "Scope", "Model", "Status"]
    assert all(len(ln) <= 80 for ln in summary.splitlines())
    flat = re.sub(r"\s+", " ", summary)
    assert "Scope is at most 30 characters" in flat
    assert "A verification row's Model reads `CI`" in flat
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert (
        "takes the table layout (roadmodel 0.2.95 on), as `roadmodel ladder` prints it" in refresh
    )
    assert "A Complete step's ladder keeps its values and its layout" in refresh
    assert "The Summary Table (roadmodel 0.2.93 on) has four columns" in refresh
    assert "Only the Summary Table's column fix reaches it" in refresh
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "From roadmodel 0.2.95 a ladder is one table: Cost, Balanced and Quality" in step
    assert "A 0.2.94 ladder is three lists instead" in step
    # 2026-10-24: the ladder has no Thinking row; the rule is stated once.
    assert "**Thinking is always On** wherever the platform has a Thinking toggle" in step


def test_roadmap_commands_handle_the_backup_row() -> None:
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "Every single-column table carries a `Backup` row directly under `Model`" in refresh
    assert "a layout fix, not a new pick" in refresh
    # A ladder whose picks still match takes the 0.2.93 ranked layout too:
    # the first fleet refresh after 0.2.91 left every unchanged table
    # without that release's AA Index row.
    assert "takes the table layout (roadmodel 0.2.95 on)" in refresh
    # 2026-10-24: `roadmodel relayout` converts older ladders, keeping every
    # value, only where a step has not started or a phase is not written.
    assert "run `roadmodel relayout <every roadmap file>`" in refresh
    assert (
        "reaches only steps that read `Not started` and phases whose roadmap does not exist"
        in refresh
    )
    assert "even where every pick still matches" in refresh
    assert "except that a ladder written before roadmodel 0.2.93 becomes the ranked" in refresh
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "If you are that backup model on that platform, continue" in step
    prompt = re.sub(r"\s+", " ", PROMPT_PHASE.read_text())
    assert "its Settings tables have no `Backup` row" in prompt


def test_roadmap_writing_commands_set_their_own_effort() -> None:
    """Writing a roadmap is the planning work the operator wants done at the
    deepest rung, without typing /effort first: both roadmaps at max. A
    command's `effort:` cannot vary per phase, and it overrides /effort for
    the turn, so a phase command at xhigh could never run a phase at Max.
    Claude Code reads `effort:` from a command's frontmatter; the ports for
    other agents carry only the description."""
    import importlib.util
    import sys as _sys

    spec = importlib.util.spec_from_file_location(
        "update_projects", ROOT / "scripts" / "update_projects.py"
    )
    assert spec and spec.loader
    up = importlib.util.module_from_spec(spec)
    _sys.modules.setdefault(spec.name, up)
    spec.loader.exec_module(up)
    commands = ROOT / "docs" / "claude-commands"
    for name, effort in (("roadmap-phase", "max"), ("roadmap-project", "max")):
        body = (commands / f"{name}.md").read_text()
        head = body.split("\n---\n", 1)[0]
        assert f"\neffort: {effort}" in head, name
        description, text = up._split_frontmatter(body)
        assert description and "effort:" not in text
        assert "effort:" not in up.port_gemini(name, body)


def test_roadmap_commands_commit_the_agents_md_the_updater_created() -> None:
    """roadmodel-update writes AGENTS.md once in every project and never
    commits it, so each project's next step stopped on a dirty tree and
    asked the operator what to do (assetmark-dashboard, 2026-09-24). The
    step or refresh PR now commits it — recognised by the updater's own
    marker, which must match what the updater writes."""
    marker = "<!-- Created once by roadmodel-update. Edit freely: it is never overwritten. -->"
    assert marker in (ROOT / "scripts" / "update_projects.py").read_text()
    for command in (STEP_COMMAND, REFRESH_COMMAND):
        flat = re.sub(r"\s+", " ", command.read_text())
        assert f"`{marker}`" in flat
        assert "`chore: commit the AGENTS.md roadmodel-update created`" in flat
        assert "Do not stop on it and do not ask" in flat
        assert "WITHOUT that marker is the operator's own file" in flat


# ---------------------------------------------------------------------------
# Every roadmap lives in docs/roadmap/ (0.2.46): ROADMAP.md and each
# phaseNN-roadmap.md together, none at the repo root. Before this the kit
# wrote ROADMAP.md at the root and phase roadmaps in docs/ beside QA findings,
# and nothing stopped a project drifting: jackson-opt kept all six at the root,
# bot-farm used roadmaps/. /roadmap-refresh moves a project's roadmaps and
# every reference to them; the writing prompts refuse to add to a stray set.
# ---------------------------------------------------------------------------

PHASE_COMMAND = ROOT / "docs" / "claude-commands" / "roadmap-phase.md"


def test_writing_prompts_default_to_docs_roadmap() -> None:
    phase = PROMPT_PHASE.read_text()
    assert "`@docs/roadmap/ROADMAP.md`" in phase
    assert "`docs/roadmap/phase{{NN}}-roadmap.md`" in phase
    assert "`@docs/roadmap/phase{{NN-1}}-roadmap.md`" in phase
    assert "`docs/roadmap/ROADMAP.md`" in PROMPT_PROJECT.read_text()
    assert "`docs/roadmap/phaseNN-roadmap.md`" in PHASE_COMMAND.read_text()
    for prompt in (PROMPT_PHASE, PROMPT_PROJECT):
        flat = re.sub(r"\s+", " ", prompt.read_text())
        assert "Step 0b — roadmaps live in `docs/roadmap/`" in flat
        assert "STOP and tell me to run `/roadmap-refresh` first" in flat
        assert "Do not write a new roadmap beside them" in flat


def test_templates_state_the_location_and_link_from_it() -> None:
    phase = re.sub(r"\s+", " ", PHASE.read_text())
    assert "Location: `docs/roadmap/`, beside the project's `ROADMAP.md`" in phase
    assert "](../phase{{N}}-qa-findings.md)" in phase
    assert "docs/roadmap/ROADMAP.md, beside this file" in phase
    project = re.sub(r"\s+", " ", PROJECT.read_text())
    assert "This file lives at `docs/roadmap/ROADMAP.md`" in project
    assert "none at the repo root" in project


def test_roadmap_refresh_moves_roadmaps_and_their_references() -> None:
    flat = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "## 1. Locate, and move into `docs/roadmap/`" in flat
    assert "`git mv` each one into `docs/roadmap/`, keeping its filename" in flat
    assert "Git-excluded roadmaps (e.g. `private/`) stay where they are" in flat
    # Links inside the moved files, and every reference elsewhere.
    assert "`[optimize](../optimize.md)`" in flat
    assert "Every Markdown link must resolve after the move" in flat
    assert "Every path a script, test or CI workflow reads must name the new location" in flat
    assert "Run the project's own checks that read roadmaps" in flat
    assert "`docs: move the roadmaps into docs/roadmap/`" in flat


def test_roadmap_step_looks_in_docs_roadmap_first() -> None:
    flat = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "otherwise the first of `docs/roadmap/phase{{PP}}-roadmap.md`" in flat
    assert "The parent project roadmap is the `ROADMAP.md` beside it" in flat


def test_other_roadmap_named_files_do_not_block_writing() -> None:
    """judge-metrics keeps a brief's status page at docs/ROADMAP.md (the brief
    fixes that path) and bot-farm's project roadmap is agentic-bot-farm-v1.md.
    After the 2026-09-28 move neither may make /roadmap-phase stop forever."""
    for prompt in (PROMPT_PHASE, PROMPT_PROJECT):
        flat = re.sub(r"\s+", " ", prompt.read_text())
        assert "a `phaseNN-roadmap.md` that git does not ignore" in flat
        assert "`docs/roadmap/` holds no project roadmap while this project's roadmap" in flat
        assert "any other file named `ROADMAP.md` is a different document" in flat
        assert "the file in `docs/roadmap/` the phase roadmaps name as their parent" in flat
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "is a different document: it stays where it is" in refresh
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "the file the phase roadmap names as its parent" in step
    # A step underway with no PR (reversi 31.5 Step 4, a beta soak) stays
    # In progress on cited evidence instead of dropping to Not started.
    assert "cited evidence shows the work underway" in refresh


# ---------------------------------------------------------------------------
# Each phase names the session that writes its roadmap (0.2.54). /roadmap-phase
# ran every phase at one fixed rung (xhigh, from its frontmatter), and nothing
# recorded which model should write which phase. The project roadmap now
# carries a Phase roadmap settings table per phase, picked quality first; the
# phase prompt checks the session against it; /roadmap-refresh re-picks it for
# phases not yet written and never for one that is.
# ---------------------------------------------------------------------------

# The quality-first rule, stated where a table is picked: the template (read
# by /roadmap-project), the project prompt, and /roadmap-refresh.
_QUALITY_FIRST = (
    "the strongest `planning` model the operator's access methods reach",
    "deepest reasoning rung",
)


def test_project_template_names_the_settings_that_write_each_phase_roadmap() -> None:
    text = PROJECT.read_text()
    flat = re.sub(r"\s+", " ", text)
    phases = re.split(r"^### Phase ", text, flags=re.M)[1:]
    assert len(phases) >= 3  # Phase 1, Phase 2, Phase N
    for section in phases:
        name = section.splitlines()[0]
        badge = section.index("**Complexity:**")
        settings = section.index("**Phase roadmap settings**")
        first_sub = section.index("\n#### ")
        assert badge < settings < first_sub, f"settings not after the badge: Phase {name}"
        block = section[settings:first_sub]
        ladders = _ladders(block)
        assert len(ladders) == 1 and _ladder_shape(ladders[0]) == LADDER_SHAPE, name
        assert re.search(r"\| Quality +\|", block), name
        assert "✓" not in block, name
        assert "**Conversation:** New" in block, name
        assert "**Runs:**" not in block, name
        number = name.split()[0]
        _check_suggestion(block, f"/roadmap-phase {number}")
    # The rule: quality first, the deepest rung, never Ultracode, history kept.
    for phrase in _QUALITY_FIRST:
        assert phrase in flat
    assert "Pick it with the model selector, quality first" in flat
    assert "Never `Ultracode`: it reasons at `Extra high`" in flat
    assert "A rule for roadmap-writing sessions in the user-context overrides" in flat
    assert "Once the phase roadmap exists, the table is history" in flat
    # The §4 checklist lists it between the badge and the sub-sections.
    assert "5. **Phase roadmap settings** — the model and dials" in flat


def _check_suggestion(block: str, command: str) -> None:
    """One copyable command outside the ladder, after the timing note."""
    assert block.count("**When to run:**") == block.count("**Suggested command**") == 1
    assert (
        block.index("**Conversation:**")
        < block.index("**When to run:**")
        < block.index("**Suggested command**")
    )
    assert f"**Suggested command**\n\n`{command}`\n" in block


# The line above every table: one overall recommendation, by column and rank.
SUGGESTED_FORMAT = "`**Suggested:** <model> · <level> on <platform> (<column> <rank>)`"


def test_every_ladder_stands_under_one_suggested_line() -> None:
    """2026-12-23: the operator wants the AI's one overall recommendation with
    every table, and the table for when they disagree. The line stands
    directly above it and names the option by its column and rank."""
    for path in (PHASE, PROJECT):
        lines = path.read_text().splitlines()
        heads = [i for i, ln in enumerate(lines) if re.match(r"^\|\s*\|\s*\|\s*Cost\b", ln)]
        assert len(heads) == 3, path.name
        for i in heads:
            assert lines[i - 1] == "" and lines[i - 2].startswith("**Suggested:** "), path.name
            assert " · " in lines[i - 2] and " on " in lines[i - 2], path.name


def test_every_writer_of_settings_is_told_to_suggest_one_option() -> None:
    for path in (PHASE, PROJECT, PROMPT_PHASE, PROMPT_PROJECT, REFRESH_COMMAND, RECOMMEND_COMMAND):
        flat = re.sub(r"\s+", " ", path.read_text())
        assert SUGGESTED_FORMAT in flat, path.name
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "The line and the rationale always name the same option" in refresh
    assert "A Complete or In progress step, and a written phase, get none" in refresh
    # It is advice: a session on another option of the ladder is never stopped.
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "overall recommendation, not a requirement" in step


def test_each_step_suggests_its_own_command_before_the_rationale() -> None:
    steps = re.split(r"^## Step ", PHASE.read_text(), flags=re.M)[1:]
    expected = {
        "1": "/roadmap-step {{N}} 1",
        "2": "/roadmap-step {{N}} 2 --worktree",
        "{{N}}": "/roadmap-step {{N}} {{final step number}}",
    }
    assert len(steps) == len(expected)
    for section in steps:
        block = section[: section.index("**Model rationale:**")]
        _check_suggestion(block, expected[section.split()[0]])
    # Step 2 shares a prerequisite with Step 3. Step 4 needs both.
    assert "After Step 1 is complete. You can run Step 3" in steps[1]
    assert "Step 4 waits for both and uses `/roadmap-step 2 4`" in " ".join(
        PHASE.read_text().split()
    )


def test_suggestions_follow_the_dependency_graph_even_when_picks_are_unchanged() -> None:
    for path in (PROMPT_PHASE, PROMPT_PROJECT, REFRESH_COMMAND):
        flat = " ".join(path.read_text().split())
        assert "**When to run:**" in flat and "**Suggested command**" in flat
        assert "Sequencing & dependencies" in flat
        if path != PROMPT_PROJECT:
            assert "Execution Order" in flat and "every branch at a join" in flat
            assert "`/roadmap-step 2 4`" in flat and "`/roadmap-step 2 4 --worktree`" in flat
    refresh = " ".join(REFRESH_COMMAND.read_text().split())
    assert "every `Not started` step and every unwritten phase" in refresh
    assert "even when the model picks are unchanged" in refresh
    assert "Leave written phases and In progress or Complete steps alone" in refresh


def test_project_prompt_picks_each_phase_roadmap_settings_quality_first() -> None:
    flat = re.sub(r"\s+", " ", PROMPT_PROJECT.read_text())
    # A kit whose template predates the table is stale.
    assert "or a `### Phase` section has no **Phase roadmap settings** table, STOP" in flat
    assert "For **each phase's** Phase roadmap settings table" in flat
    for phrase in _QUALITY_FIRST:
        assert phrase in flat
    assert "never `Ultracode`" in flat
    assert "unless the user-context states a rule for roadmap-writing sessions" in flat
    assert "into its table's Backup row" in flat
    assert "naming the model and effort that will write each phase's roadmap" in flat


def test_phase_prompt_checks_the_session_against_the_phase_settings() -> None:
    text = PROMPT_PHASE.read_text()
    flat = re.sub(r"\s+", " ", text)
    # The check runs after the kit refresh and the location check, before
    # anything is written.
    assert text.index("Step 0b —") < text.index("Step 0c —") < text.index("Step 1 —")
    assert "its **Phase roadmap settings** table" in flat
    assert "Phase {{N}} roadmap settings: Model <M> · Platform <P>" in flat
    # Same tolerance as /roadmap-step: a newer version in the same line, or
    # the table's own backup, continues; anything else stops.
    assert "a newer version in the same line" in flat
    assert "GPT-6 Sol → GPT-6.1 Sol" in flat
    assert "Name your exact model, never only its family" in flat
    assert "rollout-*.jsonl" in flat
    assert "`%USERPROFILE%\\.codex` on Windows" in flat
    assert "compared case- and slash-insensitively" in flat
    assert "PowerShell's `Get-Content`" in flat
    assert "never take a rollout from another directory" in flat
    assert "${CODEX_HOME:-" not in text
    assert "You are its Backup on the backup's platform: continue" in flat
    assert "STOP and tell me how to switch" in flat
    assert "Do not write the roadmap on a model it did not intend" in flat
    # The effort comes from the command; the agent cannot read its own dial.
    assert "You cannot see your own reasoning dial" in flat
    assert "`/roadmap-phase` sets Claude Code's effort to `Max` by itself" in flat
    # A project roadmap from before the table: pick now, edit nothing.
    assert "No such table (a project roadmap written before roadmodel 0.2.54)" in flat
    assert "Leave the project roadmap as it is — `/roadmap-refresh` adds the table" in flat


def test_roadmap_refresh_repicks_only_phases_not_yet_written() -> None:
    flat = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "a **Phase roadmap settings** table (roadmodel 0.2.54 on)" in flat
    assert "For every phase whose roadmap does not exist yet" in flat
    for phrase in _QUALITY_FIRST:
        assert phrase in flat
    assert "never `Ultracode`" in flat
    assert "which wins" in flat  # a user-context rule for these sessions
    # A first pick is not an update; a changed pick is, and says so.
    assert "It is the phase's first pick, so it takes no `Settings updated` line" in flat
    assert "rewrite it and its why, and add `> Settings updated <YYYY-MM-DD> (refresh)" in flat
    # A written phase's table is history, as a Complete step's is.
    assert "Never add, re-pick or rewrite the table of a phase whose roadmap exists" in flat
    assert "Print the phase · was · now · changed table" in flat


def test_roadmap_writing_picks_take_their_models_from_the_scoring_core() -> None:
    """The first Phase roadmap settings tables (2026-10-01) named GPT-5.6 Sol
    as every backup: the selector's prose ranks on catalog letters, and the
    GPT-6 family still carried its unreviewed B placeholder in planning. The
    scoring core ranks on measured benchmarks. Since 0.2.86 the whole table
    comes from it: the ladder `roadmodel ladder` prints, its Quality column at
    the deepest rung; a model the user-context names still wins. Since 0.2.106
    it carries no Runs line: the operator picks the option."""
    ladder = "`roadmodel ladder --category planning --complexity high --phase`"
    for path in (PROJECT, PROMPT_PROJECT, REFRESH_COMMAND):
        flat = re.sub(r"\s+", " ", path.read_text())
        assert ladder in flat, path.name
        assert "pasted as printed:" in flat, path.name
        assert "with its **Runs:** line" not in flat, path.name
        assert "a stale catalog letter cannot steer it" in flat, path.name
        assert "a model the user-context names for these sessions still wins" in flat, path.name


def test_step_settings_are_the_full_ladder() -> None:
    """2026-10-14: the operator wanted /recommend's Cost / Balanced / Quality,
    each with an effort and a cross-maker backup, in every roadmap. Since
    2026-10-29 they pick the option themselves (below)."""
    step_ladder = "`roadmodel ladder --category <c> --complexity <x> [--novel]`"
    template = re.sub(r"\s+", " ", PHASE.read_text())
    assert "THE LADDER — the default wherever roadmodel is installed" in template
    assert step_ladder in template
    assert _ladders(PHASE.read_text())
    assert "never an older one (GPT-6 Sol where GPT-6.1 Sol runs" in template
    prompt = re.sub(r"\s+", " ", PROMPT_PHASE.read_text())
    assert step_ladder in prompt
    assert "A ladder (Cost / Balanced / Quality columns)" in prompt
    assert "never name an older version of a series" in prompt
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert step_ladder in refresh
    assert "A single-column table becomes the ladder: that is a difference" in refresh
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "**Ladders** (Cost / Balanced / Quality columns" in step
    assert "`> Ran <YYYY-MM-DD>: <column and rank> — <model · level>.`" in step
    assert "or its ladder tables have no `Price` row, STOP" in prompt


# Every file that writes, refreshes or runs a roadmap's Settings.
SETTINGS_RULES = (PHASE, PROJECT, PROMPT_PHASE, PROMPT_PROJECT, STEP_COMMAND, REFRESH_COMMAND)


def test_the_operator_picks_the_option_and_pools_never_steer_it() -> None:
    """2026-10-29: the operator picks from the ladder by their own reading of
    their headroom, so a ladder names no column to run (no Runs line), no rule
    moves a step off a tight or exhausted pool, and the Model rationale gives
    the best fit on the step's merits alone."""
    for path in SETTINGS_RULES:
        flat = re.sub(r"\s+", " ", path.read_text())
        assert "**Runs:** {{" not in flat and "**Runs:** Quality —" not in flat, path.name
        assert "whose pool has headroom" not in flat, path.name
        assert "moves the run" not in flat and "picks the column" not in flat, path.name
        assert "the step's runner" not in flat, path.name
    step = re.sub(r"\s+", " ", STEP_COMMAND.read_text())
    assert "**The operator picks the option.**" in step
    assert "never read the Usage-pool status table or the Budget priority" in step
    assert "it is no longer read, so ignore it" in step
    assert "Every option in every column, on its own platform, continues" in step
    assert "Consumption headroom: capped" not in step
    prompt = re.sub(r"\s+", " ", PROMPT_PHASE.read_text())
    assert "I pick the option: the session I opened is my choice" in prompt
    for path in (PHASE, PROMPT_PHASE, REFRESH_COMMAND):
        flat = re.sub(r"\s+", " ", path.read_text())
        assert "the option that fits it best" in flat, path.name
        assert "a pool's state" in flat or "usage pool's state" in flat, path.name
    refresh = re.sub(r"\s+", " ", REFRESH_COMMAND.read_text())
    assert "delete the **Runs:** paragraph beneath a ladder" in refresh
    assert "reading every Usage-pool status row as `headroom`" in refresh


def test_roadmap_project_asks_for_the_brief_when_none_is_given() -> None:
    """`/roadmap-project` with no argument used the prompt's default brief,
    README.md, without saying so: an operator asked "how does it know what
    roadmap to write?" (2026-10-29). It now settles the brief first: files
    and/or a description when given, else it asks, and never assumes the
    README."""
    flat = re.sub(
        r"\s+", " ", (ROOT / "docs" / "claude-commands" / "roadmap-project.md").read_text()
    )
    assert "[brief files and/or a description]" in flat
    assert "Settle the brief before anything else" in flat
    assert "**Not given:** ASK, in one message, before writing anything" in flat
    assert "Never assume it is the brief" in flat
    assert "Then wait for the answer" in flat
    for kind in ("`.md`", "`.txt`", "`.pdf`", "`.docx`"):
        assert kind in flat
    assert "`{{BRIEF}}` = the brief settled above" in flat
    assert "`{{CONSTRAINTS}}` = the hard constraints the brief states" in flat
    # The old rule fell back to the prompt's default brief (README.md) silently.
    assert '`{{BRIEF}}` = "$ARGUMENTS" if given, else the prompt\'s default' not in flat


def test_roadmap_step_supports_worktree_mode_for_parallel_steps() -> None:
    """Parallel Execution Order steps run concurrently in separate chats, each
    in its own git worktree via `--worktree`, without mutating the primary
    checkout or colliding on Stage 3/4/5."""
    text = STEP_COMMAND.read_text()
    flat = re.sub(r"\s+", " ", text)
    # Usage and argument parsing.
    assert "(usage: /roadmap-step 1 3 [--worktree] [roadmap-path])" in text
    assert "PHASE STEP [--worktree[=PATH]] [ROADMAP_PATH]" in flat
    # Status gate checks Execution Order prerequisites from origin/main and never bypasses them.
    assert "git fetch origin" in text and "origin/main:<roadmap-path>" in text
    assert "every upstream prerequisite drawn feeding into `Step {{STEP}}`" in flat
    assert "every parallel branch feeding into it" in flat
    assert "Passing `--worktree` never bypasses this status gate" in flat
    # Isolated worktree creation, bootstrap, and port isolation.
    assert "One conversation, one worktree." in flat
    assert "git worktree add -b <branch> <worktree-path> origin/main" in flat
    assert "primary tree's editable install" in flat
    assert "free local ports" in flat
    # Stage 3/4/5 parallel-safe rebase, merge, and cleanup.
    assert "preserving every other step's `Complete` mark" in flat
    assert (
        "once every step in the phase — including any parallel sibling — already reads `Complete` on `origin/main`"
        in flat
    )
    assert "gh pr merge <PR_NUMBER> --squash` — omit `--delete-branch`" in flat
    assert "git worktree remove <worktree-path>" in flat
    assert "Never remove or prune another step's active worktree." in flat
    # Stage 5 refreshes the primary tree on `main` or detached behind
    # origin/main, never with uncommitted edits; Stage 6 reports a skip.
    assert "status --porcelain --untracked-files=no` prints nothing" in flat
    assert "git -C <PRIMARY_ROOT> pull --ff-only origin main" in flat
    assert "merge-base --is-ancestor HEAD origin/main` exits 0" in flat
    assert "checkout --quiet --detach origin/main" in flat
    assert "leave `PRIMARY_ROOT` untouched; Stage 6 reports it." in flat
    assert "confirm the roadmap in `PRIMARY_ROOT` shows it too" in flat
    assert "cleanly on `main`" not in flat
    # Portability across OpenCode and Gemini CLI.
    for token in ("@", "!`", "!{", "@{", "'''"):
        assert token not in text, token


def test_templates_align_worktree_merge_and_cleanup_for_parallel_steps() -> None:
    """Templates must not tell a linked worktree session to switch into the
    primary tree or pass `--delete-branch`, nor wipe active sibling worktrees,
    and must bring a clean primary tree (on `main` or detached behind
    `origin/main`) up to date, or say in the final response that it did not."""
    for path in (PHASE, PROJECT):
        flat = re.sub(r"\s+", " ", path.read_text())
        assert "Merge from the primary tree" not in flat, path.name
        assert "omit `--delete-branch`" in flat, path.name
        assert "preserving every other step's `Complete` mark" in flat, path.name
        assert (
            "active sibling parallel worktree untouched" in flat
            or "active sibling worktrees untouched" in flat
        ), path.name
        assert "cleanly on `main`" not in flat, path.name
        assert "detached at a commit `origin/main` contains" in flat, path.name
        assert "checkout --quiet --detach origin/main" in flat, path.name
        assert "say so in the final response" in flat, path.name


# ---------------------------------------------------------------------------
# Project setup (#1789): every step assumes a repository, an environment, a
# pre-commit gate, CI and activation, and on 2026-12-11 a roadmap written into
# a folder with no repository had no step that created them. Phase 1 opens
# with the sub-section that does, and its Step 1 builds it.
# ---------------------------------------------------------------------------

SETUP_HEADING = "#### 1.1 Project setup"
SETUP_ITEMS = [
    "Environment",
    "Repository",
    "Terminal activation",
    "Agent instructions",
    "Security gate",
    "CI",
    "Repo hygiene",
    "Repo settings",
    "Registration",
]


def _flat(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def _setup_section() -> str:
    text = PROJECT.read_text(encoding="utf-8")
    return text.split(SETUP_HEADING + "\n", 1)[1].split("\n#### 1.2", 1)[0]


def test_phase_1_opens_with_project_setup() -> None:
    text = PROJECT.read_text(encoding="utf-8")
    flat = _flat(PROJECT)
    assert "Project setup rule. Phase 1's first sub-section is always" in flat
    assert "An existing project audits every row and fixes what is missing" in flat
    # The first sub-section of Phase 1, and of no other phase.
    phase_1 = text.split("\n### Phase 1 ", 1)[1].split("\n### Phase 2 ", 1)[0]
    assert re.findall(r"^#### .*$", phase_1, re.M)[0] == SETUP_HEADING
    assert text.count("\n" + SETUP_HEADING + "\n") == 1
    # Nine rows, each with what proves it.
    rows = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in _setup_section().splitlines()
        if line.startswith("|")
    ]
    assert rows[0] == ["Item", "What Step 1 sets up", "Proved by"]
    assert [row[0] for row in rows[2:]] == SETUP_ITEMS
    assert all(len(row) == 3 and row[2] for row in rows)
    criteria = re.sub(r"\s+", " ", phase_1.split("**Acceptance criteria**", 1)[1])
    assert "a fresh clone bootstraps with one command" in criteria
    assert "a new editor terminal and a new agent session at the root" in criteria
    assert "the gate blocks a planted test secret" in criteria


def test_project_setup_activates_agents_shells_too() -> None:
    """2026-12-12: editor terminals had the environment active while Claude
    Code's own shell resolved bare `pip` to another environment's."""
    flat = re.sub(r"\s+", " ", _setup_section())
    assert "a SessionStart hook in a tracked `.claude/settings.json`" in flat
    assert "`$CLAUDE_ENV_FILE`" in flat
    # Where the hook does not reach.
    assert "never a hook that itself runs in PowerShell" in flat
    assert "only when every line is a plain assignment" in flat
    for path in (PROJECT, PHASE):
        flat = _flat(path)
        assert re.search(r"[Uu]ntil the environment exists, install nothing", flat), path.name
        assert "`<env>/bin/python -m pip`; `.venv\\Scripts\\python -m pip` on Windows" in flat
        assert "never bare `pip`" in flat


def test_stage_0_creates_a_repository_only_where_there_is_none() -> None:
    text = PROJECT.read_text(encoding="utf-8")
    lifecycle = text.split("#### Step lifecycle", 1)[1].split("#### Worktree strategy", 1)[0]
    # A preface: it stands before Stage 1, and the numbered stages stay six.
    assert lifecycle.index("**Stage 0 — ") < lifecycle.index("1. **Create the branch.**")
    assert len(re.findall(r"^\d\. \*\*[^*]+\.\*\*(?: |$)", lifecycle, re.M)) >= 6
    assert "six-stage lifecycle" in lifecycle
    for flat in (re.sub(r"\s+", " ", lifecycle), _flat(PHASE), _flat(STEP_COMMAND)):
        assert re.search(
            r"only when no repository exists"
            r"|`git rev-parse --show-toplevel` finds no repository",
            flat,
        )
        assert "`git init -b main`" in flat
        assert re.search(r"secret scan [^.:]{0,40}by hand", flat)
        assert re.search(r"[Vv]isibility", flat)
        assert re.search(r"[Ss](?:top|TOP) and ask|ask when neither", flat)
    # Never sweep the operator's private kit file into the first commit.
    assert "never `git add -A`" in lifecycle
    assert "`planning/user-context.md`" in lifecycle


def test_phase_1_step_1_is_the_setup_step() -> None:
    template = _flat(PHASE)
    assert "Project setup rule (Phase 1 only)" in template
    assert "<stage_0>" in template and "</stage_0>" in template
    assert "The `<lifecycle>` copies stay six stages in every phase" in template
    # Every "Proved by" cell has its acceptance criterion.
    for proof in (
        "A fresh clone bootstraps with",
        "The remote reports the visibility",
        "A new editor terminal and a new agent session at the root both resolve",
        "The pre-commit gate blocks a planted test secret",
        "as required checks",
    ):
        assert proof in template, proof
    # The block is guidance for one step, never part of the Step 1 skeleton
    # other phases copy.
    skeletons = re.sub(r"<!--.*?-->", "", PHASE.read_text(encoding="utf-8"), flags=re.S)
    assert "stage_0" not in skeletons
    prompt = _flat(PROMPT_PHASE)
    assert "Step 1 is the setup step, by the template's Project setup rule" in prompt
    assert "none is drawn in parallel with it" in prompt


def test_setup_defaults_come_from_the_user_context() -> None:
    """The templates name no one's defaults, and nobody guesses visibility:
    a public remote publishes the roadmap on the first push."""
    heading = "## Project setup defaults"
    example = (ROOT / "docs" / "user-context.example.md").read_text(encoding="utf-8")
    assert f"\n{heading}\n" in example
    for path in (PROJECT, PROMPT_PROJECT, STEP_COMMAND):
        assert f"`{heading}`" in _flat(path), path.name
    assert "Never choose the visibility yourself" in _flat(PROJECT)


def test_roadmap_step_waits_for_project_setup() -> None:
    text = STEP_COMMAND.read_text(encoding="utf-8")
    gate = text.split("### Project setup gate", 1)[1].split("## 3. Settings gate", 1)[0]
    flat = re.sub(r"\s+", " ", gate)
    assert "Phase 1 Step 1 must read `Complete` on `main`" in flat
    assert "stop and name `/roadmap-step 1 1`" in flat
    # A roadmap written before the rule runs as it did.
    assert "it was written before this rule. Nothing here blocks it" in flat
    assert "`roadmodel setup-check`" in flat
    assert "A FAIL, on a roadmap that carries Project setup: stop" in flat
    assert (
        "A FAIL, on a roadmap that does not: print one line naming the FAILs and continue" in flat
    )
    # The setup step itself is never stopped by what it is there to fix.
    assert "the FAILs are its work list, not a stop" in flat


def test_roadmap_refresh_reports_missing_setup_without_blocking() -> None:
    flat = _flat(REFRESH_COMMAND)
    assert "has no `#### 1.1 Project setup` sub-section" in flat
    assert "Report that once, as a finding" in flat
    assert "It never blocks the refresh" in flat
