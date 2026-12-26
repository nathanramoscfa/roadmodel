# Planning workflow — project and phase roadmaps

The reference for authoring planning documents with roadmodel in **any**
project. Three asks, three commands, no retyping — plus one command that
keeps roadmodel current in every project at once (§5).

## 1. One-time setup per machine

Slash commands are **per machine** (Claude Code reads them from your
home directory), so do this once on every machine you plan on — the
Mac and the PC each need their own copy.

Install the published wheel into the environment used for roadmodel, then
install its bundled commands (Python 3.11+; use `py -3` on Windows):

```sh
python3 -I -X utf8 -m pip install --upgrade 'roadmodel>=0.2.81,<0.3'
python3 -I -X utf8 -m roadmodel.update_projects --commands-only --local-only
```

This installs commands from the same published release, without fetching
instructions from a moving Git branch. For an isolated updater environment,
follow the bootstrap instructions in
[`roadmodel-upgrade`](claude-commands/roadmodel-upgrade.md).

Then **reload the editor window** (VS Code: `Developer: Reload Window`)
— the Claude Code extension scans commands when it starts, not when
you open a new chat. Type `/` in a chat; `roadmap-project`,
`roadmap-phase`, and `roadmap-step` should be listed.

The six files in [`docs/claude-commands/`](claude-commands/) become
the user-scope Claude Code slash commands `/roadmap-project`,
`/roadmap-phase`, `/roadmap-step`, `/roadmap-refresh`,
`/roadmodel-upgrade`, and `/roadmodel-recommend`, available
in every project on that machine. They are also the source for the
Gemini CLI and Codex versions — see "Other agents" below. The first two are thin: each executes
the paste-prompt the planning kit ships, so they never drift from the
kit. The third reads the step straight out of the phase roadmap and
EXECUTES it — code, tests, PR, merge. The fourth is bookkeeping only
(below). The fifth installs released copies of the others and itself, so
this setup step is a one-time bootstrap. The sixth recommends a model
for any prompt before you start it (below). Newer Claude Code
builds also accept them as skills — copy each file to
`~/.claude/skills/<name>/SKILL.md` with a `name: <name>` frontmatter
line if `commands/` is not picked up.

### Bookkeeping without running a step: `/roadmap-refresh`

`/roadmap-step` does the work of a step; `/roadmap-refresh` does none.
It marks every step that has already shipped (a merged PR on the step's
own Branch ⇒ `Complete — PR #n`), then re-runs the model selector for the
current step and every step after it, so their Settings reflect today's
catalog and your user-context. It does the same for the Phase roadmap
settings of every phase whose roadmap is not written yet (§3). Completed
steps and written phases are never touched — their Settings are the
record of what ran. It delivers one docs-only PR and starts nothing.

Use it after a model generation ships, after your subscriptions change,
or once to bring an older roadmap up to date. Refresh AFTER the planning
kit is current (`/roadmodel-upgrade`), since the selector it runs is the
kit's.

To refresh every project at once, run `/roadmodel-upgrade --refresh-roadmaps`
from any chat. It upgrades, then runs `/roadmap-refresh` unattended in a fresh
clone of each registered project, and skips any project with work in flight.
The daily run does this by itself whenever the roadmap rules change. See §5.

### A model for any prompt: `/roadmodel-recommend`

A roadmap step carries its own Settings. For work that is not a step, open
a new chat and put the command on the first line, with the prompt you want
to run on the lines below it:

```
/roadmodel-recommend
Find every place this project calls the payments API, then plan how we
would move each call to the provider's new version.
```

The agent classifies the prompt (PRIMARY category, complexity, novel or
not) the way a roadmap classifies a step, and asks roadmodel for the
ladder a step with that classification would carry: `roadmodel ladder`, or
the `roadmap_settings` MCP tool, computed in code with no model call. It
replies with:

- **Suggested:** the one option it recommends overall, on the prompt's
  merits, as `model · level on platform`;
- the Cost / Balanced / Quality table, each column ranked Pick,
  Runner-up and Backup;
- why: the classification, and what the other columns trade;
- the options that run in the agent you are in, and how to switch to them
  (in Claude Code, the `/model` picker), with what the switch saves as
  your default;
- your prompt again, in a block you can copy.

It starts nothing. Switch to the option you want and reply `go` to run the
prompt in that chat, or open a new chat on those settings and paste the
prompt. In Codex type `$roadmodel-recommend` (or
`/prompts:roadmodel-recommend`); Antigravity, OpenCode and VS Code's chat
use `/roadmodel-recommend`, like Claude Code.

## 2. Write the project roadmap

Open a **new** Claude Code chat in the project root and give
`/roadmap-project` your **brief**: what you want this project to become.
roadmodel supplies the roadmap's structure, its step lifecycle and the
model picks. The goals come from you.

```
/roadmap-project docs/brief.md notes.txt
/roadmap-project "A CLI that reconciles bank exports into a ledger. Python, no paid services, v1 by March."
/roadmap-project docs/spec.pdf "Skip the web UI for now."
/roadmap-project
```

- **Files.** Name one or more: a brief, notes, a spec, an existing
  README. Markdown, plain text, PDF and Word (`.docx`) all work; the
  agent extracts a `.docx`'s text before reading it.
- **A description.** Type it in quotes. A few sentences is enough: what
  the project is for and who uses it, what done looks like, and any
  hard constraints (stack, hosting, budget, deadlines, things to
  avoid). Constraints you state become the roadmap's hard constraints.
- **Both.** Files plus a sentence that corrects or narrows them.
- **Nothing.** The command asks those questions first, and whether a
  document already describes the project, then waits for your answer.
  It never quietly takes `README.md` as the brief; it offers the README
  only when one exists and says what the project is for.

Either way it also reads the codebase, so "Current State Assessment"
describes what actually exists rather than what the brief hopes for.
Output is `docs/roadmap/ROADMAP.md`. Read it before `/roadmap-phase 1`:
the phases, their order and their acceptance criteria are yours to
change, and every later step builds on them.

Each phase in it carries a **Phase roadmap settings** table, right
after its Complexity/Risk badge: the model, backup, platform and dials
for the session that will write that phase's roadmap (§3). The
selector picks them quality first. A phase roadmap fixes every step's
scope, task prompt, acceptance criteria and Settings, and it is written
once, so it gets the strongest planning model your subscriptions reach
(and the strongest from another provider as its backup, both from
`roadmodel score`, which ranks on measured benchmarks rather than
catalog letters) at that model's deepest reasoning rung — `Max` in
Claude Code, never
`Ultracode` (which reasons at Extra high and adds parallel agents a
single document does not need). A rule for roadmap-writing sessions in
your user-context overrides that default.

Below each table, **When to run:** names the prerequisites and any
phases you can plan in parallel. Copy the **Suggested command** into
a new chat once those prerequisites are met. For example,
`/roadmap-phase 2` writes the Phase 2 roadmap. If that file already
exists, go to its step tables. On Codex, substitute `$` for the
leading slash, as in `$roadmap-phase 2`.

Phase 1 always opens with **Project setup** (`#### 1.1`): the repository,
the one-command environment, activation in editor terminals and agents'
shells, the pre-commit gate, CI and the repo settings that every later
step assumes. Phase 1 Step 1 builds it (§4). It takes your preferences
from the brief, then from the optional `## Project setup defaults` in your
[user-context](user-context-setup.md#project-setup-defaults).

Every roadmap lives in `docs/roadmap/`: `ROADMAP.md` and each
`phaseNN-roadmap.md`, together, none at the repo root. A project that
keeps its roadmaps git-excluded (`private/`) keeps them there. The
roadmap-writing commands stop in a project whose roadmaps sit anywhere
else and ask for `/roadmap-refresh`, which moves them into
`docs/roadmap/` and updates every link, verify script, test and
workflow that names their old paths.

## 3. Write a phase roadmap

New chat in the project root:

```
/roadmap-phase 6
```

Optional second argument: the output path, e.g.
`/roadmap-phase 6 private/phase06-roadmap.md`. Defaults: parent roadmap
`@docs/roadmap/ROADMAP.md`, output `docs/roadmap/phaseNN-roadmap.md`,
continuity from the previous phase's roadmap.

In Claude Code the command runs at `Max` effort by itself (`effort: max`
in its frontmatter), so you never type `/effort` first. A command's
effort is fixed, so it cannot follow each phase's table; `Max` is the
deepest rung, so it is never below what a table asks. Before writing
anything it prints Phase 6's roadmap settings beside the session's own
model. A newer version in the same line (Opus 5 → Opus 5.5, GPT-6 Sol →
GPT-6.1 Sol), or the table's backup on its own platform, continues. Codex
names itself only as "based on GPT-6", so there the agent reads the exact
model and effort from the session's rollout file. Any other model or
surface stops and tells you how to switch: in Claude Code, `/model <M>`,
then `/roadmap-phase 6` again. On Codex, Antigravity and the other
agents the port carries no effort, so the printed line is your cue to
set the reasoning dial.

A project roadmap written before roadmodel 0.2.54 has no Phase roadmap
settings tables. The command then picks the settings on the spot by the
same rule, prints them and checks the session the same way, without
editing `ROADMAP.md`. `/roadmap-refresh` adds the tables for every
phase not written yet.

## 4. Execute a step

New chat in the project root — one step per conversation:

```
/roadmap-step 1 3
```

This executes Phase 1, Step 3. Use the **Suggested command** below
the step's Settings table. It includes the roadmap path when the
filename needs it, as in
`/roadmap-step 4.5 2 private/phase04.5-soak-roadmap.md`.
Check **When to run:** against the current Status lines first.
`/roadmap-refresh` adds these notes to older roadmaps for steps
that have yet to start and phases whose plans are still unwritten.

Here is how the step command works.

1. **Finds the step** — `## Step 3 — …` in `docs/roadmap/phase01-roadmap.md`
   (or `private/`), and reads its `**Branch:**` line, `**Status:**`
   line, Settings table, `<task>` block, and acceptance criteria.
2. **Gates on status.** The roadmap on `main` is the ledger: each
   step's `**Status:**` line is `Not started` until the step's own PR
   flips it to `Complete — PR #n (date)`. Step 3 already Complete →
   it stops (re-running would redo merged work). If Step 3 depends
   on Step 2 and Step 2 is incomplete, it stops and says whether
   Step 2's PR is unmerged or its mark
   was skipped (`gh pr list --state merged --head <branch>`); you
   finish Step 2, or say "proceed" and it backfills that one line in
   Step 3's PR. It never marks a step complete from git history on
   its own judgement.
3. **Gates on settings.** It prints `Step 3 requires: Model … ·
   Platform … · Effort … · Thinking …` next to the session's own
   model. With a ladder (Cost / Balanced / Quality), you pick the
   option: any of its options, on its own platform, continues, and the
   line names which one the session is. It never picks a column for
   you and never reads your usage pools. A model the table does not
   name, or another platform → it stops and lists what to run
   (`/model`, `/effort`). It cannot read your
   Effort/Thinking settings, so that line is your cue to check them
   before it proceeds — set them first if you know them:
   `/model <M>` then `/effort <E>`, then `/roadmap-step 1 3`.
4. **Applies the current lifecycle** even if the roadmap was generated
   by an older kit: pre-0.2.34 "Follow-ups" roadmaps still dispose of
   findings before the completion line; pre-0.2.37 roadmaps (bare
   "OPEN THE PR", no Status lines) still get the Stage 3 mark.
5. **Runs the `<task>` block** exactly as if pasted, starting with
   `git checkout -b <Branch>` from clean `main`.
6. **Marks the step in its own PR.** At Stage 3, right after
   `gh pr create` returns the number, it sets the step's
   `**Status:**` line — directly under its `## Step 3` heading — to
   `Complete — PR #n (date)`, appends ✅ to that heading, sets the
   step's Summary Table Status cell, commits
   `docs: mark Phase 1 Step 3 complete` on the step branch, and
   pushes. So `docs/roadmap/phase01-roadmap.md` on `main` says Step 3 is done
   exactly when PR #n merges — never before, and never by a later
   chat reconstructing history. The same commit marks the phase:
   Step 1 flips the phase roadmap's own `**Status:**` line (under its
   title) and `ROADMAP.md`'s (under the `### Phase` heading) to
   `In progress`, the final step both to `Complete` (with its
   summary-table row and the header status line) and appends ✅ to
   the phase roadmap's title and to the phase's heading in
   `ROADMAP.md`.

The step ends with "Step 3 is complete. You can now move on to
Step 4." and nothing after it — every finding has been dispatched
(roadmap edited, issue opened, PR body) before that line is emitted.
If the AI reports the step is NOT complete, it names what is
outstanding; nothing is silently carried. Then close the chat and
`/roadmap-step 1 4` in a new one.

### The first step sets the project up

`/roadmap-step 1 1` builds Phase 1's Project setup. In a folder with no
repository it runs **Stage 0** first: `git init`, `.gitignore`, one first
commit of the roadmaps to `main`, the remote and its settings. It asks
whether the remote is private or public unless your brief or user-context
says. In an existing repository it audits each row and fixes what is
missing.

Until that step reads `Complete`, every other step stops and names
`/roadmap-step 1 1`. After that, each step starts with:

```sh
roadmodel setup-check [PATH] [--output json]
```

It prints PASS, FAIL or SKIP for a git repository, an `origin` remote, an
installed pre-commit hook, a CI workflow and an agent-instructions file,
plus the editor and agent-shell settings your user-context names, and exits
1 on any FAIL. It works offline and changes nothing. A FAIL stops the step.

A roadmap written before this rule has no Project setup. Its steps run as
before, a FAIL is a one-line warning, and `/roadmap-refresh`
mentions the missing setup once.

### Parallel steps in separate worktrees (`--worktree`)

When a phase roadmap's **Execution Order** draws two or more steps in
parallel (branches with shared prerequisites), you can execute each
one concurrently in its own dedicated chat tab without leaving your
project window:

```
# Chat tab 1 (Step 2's model and platform):
/roadmap-step 1 2 --worktree

# Chat tab 2 (Step 3's model and platform):
/roadmap-step 1 3 --worktree
```

If both depend on Step 1, wait for Step 1 to read `Complete` before
starting either chat. If Step 4 needs both results, wait for **both**
Status lines to read `Complete`, then use `/roadmap-step 1 4`.
The flag isolates the work. It never skips a prerequisite.

Pass `--worktree=<path>` to override the directory name, or plain
`--worktree` to use the location recorded in the roadmap (defaulting to
sibling `../<repo>--<slug>`). Each step keeps its own isolated
conversation, git worktree, branch, and PR, while the checkout your
window opened in (`main` or an unrelated branch) stays untouched. The
Status gate still inspects every upstream Execution Order prerequisite
on `origin/main` and blocks undeclared parallelism. At Stage 3 and
Stage 4, whichever parallel PR merges second rebases onto `origin/main`
preserving every other step's `Complete` mark, merges with `gh pr merge
<PR> --squash` (omitting `--delete-branch`, since `main` is checked out
in the primary tree), and removes only its own worktree and branch at
Stage 5 without touching active sibling worktrees.

### Progress at a glance

No "update the roadmaps" chore exists — the marks land with the
work. A completed step's heading ends in ✅, and so does a completed
phase's heading in `ROADMAP.md` and its phase roadmap's title, so the
rendered preview, the outline, and the table of contents show progress
without opening anything. Each phase's Status line sits directly under
its heading; the phase roadmap's Summary Table and `ROADMAP.md`'s
summary table each have a Status column. To read it as text:

```sh
grep -n '^\*\*Status:\*\*' docs/roadmap/phase01-roadmap.md   # one line per step
grep -n '^\*\*Status:\*\*' docs/roadmap/ROADMAP.md           # one line per phase
```

### Project roadmaps written before roadmodel 0.2.44

Before 0.2.44 a `### Phase` in `ROADMAP.md` carried its Status line
after its Goal and metadata badge, and no ✅ however it stood. Run
`/roadmap-refresh` once: it moves each phase's Status line directly
under its heading, adds ✅ to every Complete phase heading and phase
roadmap title, and updates links to headings whose anchors changed.
`/roadmap-step` makes the same migration in its own PR if it meets
the old layout first.

### Roadmaps written before roadmodel 0.2.40

Roadmodel 0.2.37 to 0.2.39 put each step's `**Status:**` line after
its `**Deploys:**` line, with no ✅ and no phase-level line. Run
`/roadmap-refresh` once: it moves every Status line under its step
heading, adds ✅ to the steps that shipped, and adds the phase Status
line and the Summary Table's Status column. It changes no status and
runs no step. `/roadmap-step` makes the same migration in its own PR
if it meets the old layout first.

### Roadmaps written before roadmodel 0.2.37

Older roadmaps have no `**Status:**` lines. The first
`/roadmap-step` you run against one backfills them in that step's
PR: every step whose `**Branch:**` has a merged PR
(`gh pr list --state merged --head <branch>`) becomes
`Complete — PR #n (merge date)`, and a step still ahead of all
verified work becomes `Not started`. A step with no PR on record
that sits behind shipped work — or in a roadmap written before
`**Branch:**` lines existed — is never guessed: it asks you which of
those are done and records your answer as `Complete — confirmed by
the operator <date> (no PR on record)`. Then the
parent `ROADMAP.md` gains a `**Status:**` line per phase (`Complete`
/ `In progress` / `Not started` from its steps) plus a Status column
in its summary table. Review that diff in the PR like
any other. To backfill without executing a step, ask for exactly
that in a new chat: "add `**Status:**` lines to ROADMAP.md and
docs/roadmap/phase01-roadmap.md per the Status rule in
planning/templates/phase-roadmap-template.md" — same lookup, same
result.

## 5. Keep roadmodel current everywhere

Projects each carry roadmodel in their own conda env or venv (Step 0 of
the prompts installs it there), so a release like 0.2.37 would mean
upgrading one project at a time. Instead, from any Claude Code chat on
the machine:

```
/roadmodel-upgrade
```

The command runs the updater that ships inside the roadmodel package
([`scripts/update_projects.py`](../scripts/update_projects.py)), taken from
the latest PyPI release and never fetched from `main`. The script reads the registry
`~/.config/roadmodel/projects.txt` (one project dir per line), detects
each project's env — a `.venv`/`venv`/`env` dir, the `name:` in
`environment.yml`, a conda env named like the folder, or a conda env
inside the project; `<dir> | conda:<name>` / `<dir> | venv:<subdir>`
overrides — then, **concurrently** (projects that share an env go one
after another), upgrades `roadmodel` in every env, re-exports `planning/`
where a kit exists, and installs the released five command files. One table
at the end; a project whose env cannot be detected is reported, never guessed
into `base`.

First run: `/roadmodel-upgrade E:\Code\app-one E:\Code\app-two …`
registers the dirs and runs. Later runs: `/roadmodel-upgrade` alone. The
registry and updater live under `~/.config/roadmodel/`; nothing is
committed to any project. Without Claude Code:
`python ~/.config/roadmodel/update_projects.py [--dry-run]`.

**Hands-off:** `/roadmodel-upgrade --install-schedule 09:00` (once per
machine) registers a daily run — launchd on macOS, Task Scheduler on
Windows, cron on Linux — so every registered project follows each
release within a day, logged to `~/.config/roadmodel/update.log`.
`--uninstall-schedule` removes it. On Windows the task runs after a start
missed while the PC was off. Two machines (a Mac and a PC, say)? Each needs its
own schedule; whether one should also look after the other is covered in
[getting-started.md](getting-started.md#part-2--two-machines).

**Every project's roadmaps, too.** `/roadmodel-upgrade --refresh-roadmaps`
runs `/roadmap-refresh` in every registered project after the upgrade, three
at a time. Each project gets Claude Code headless (`claude -p`) in a fresh clone
under `~/.cache/roadmodel/refresh/`. The session is unattended, runs static
checks only, and uses Claude Code's `auto` permission mode. It takes its PR to
a merge. Git-excluded roadmaps are edited in place. A project with work in
flight is skipped and named: on another branch, uncommitted edits outside
`planning/`, a roadmap not yet committed, or an open PR from a branch its
roadmaps name. The daily run does the same by itself whenever the roadmap
*rules* change (the refresh or step command, or the kit's roadmap templates
and prompts), and retries a skipped project the next day. A catalog-only
release triggers nothing, because `/roadmap-step` re-checks a step's Settings
when it runs. `--auto-refresh off` turns the automatic run off on this machine.
Logs go to `~/.config/roadmodel/refresh-logs/`.

**The updater keeps itself current.** It also ships inside the roadmodel
package, and the copy the schedule runs is a launcher: each run upgrades
roadmodel in a venv of its own (`~/.config/roadmodel/venv`), replaces
itself with the updater in that release, and hands the run over to it. A
fix to the updater reaches every machine with the next release, and
nobody re-fetches anything. It only ever runs a published release (a
signed tag, artifacts with provenance), never whatever is on `main`. If a
step fails, the run carries on with the local copy and its first line
says `*** self-update FAILED` with the reason.

## What `/roadmap-project` and `/roadmap-phase` do

0. **Settles the brief** (`/roadmap-project` only) — the files and/or
   description you passed, or, when you passed nothing, your answers to
   the questions it asks first (§2). `/roadmap-phase N` needs no brief:
   it reads phase N from `docs/roadmap/ROADMAP.md`.
1. **Refreshes the kit** — `pip install -U roadmodel && roadmodel
   export-kit . --force` — so templates, catalog, and your curated
   `~/.config/roadmodel/user-context.md` are current. Creates
   `planning/` if the project has none.
2. **Checks the template is current** — the exported phase template's
   Stage 3 must read "OPEN THE PR, THEN MARK THE STEP" and its Stage 6
   "DISPOSE OF EVERY FINDING, DECLARE COMPLETION, THEN NEW
   CONVERSATION". A stale kit stops with a message instead of baking
   an old step lifecycle into every step.
3. **Executes `planning/prompts/{project,phase}-roadmap.md`** with your
   brief (or phase number) filled in, the constraints your brief states,
   and every other placeholder at its default. The
   AI runs `planning/model-selector.txt` against `planning/user-context.md`
   as the engine — no external API call. `/roadmap-project` picks each
   phase's roadmap settings this way; `/roadmap-phase` first checks the
   session against its phase's settings (§3).
4. **Writes the file and stops.** It replies with the path and a short
   summary. It does not start Step 1 — every step is its own
   conversation, per the step lifecycle in the template.

## Other agents: Gemini CLI, Codex, Cursor, OpenCode, VS Code

The same commands exist for Gemini CLI, Codex, Cursor,
OpenCode and VS Code's own chat (GitHub Copilot), generated from the Claude Code files so they never drift. `/roadmodel-upgrade` (or
`python ~/.config/roadmodel/update_projects.py --commands-only`)
installs them wherever it finds the tool:

| Agent      | Detected by     | Installed as                         | Invoke as              |
| ---------- | --------------- | ------------------------------------ | ---------------------- |
| Gemini CLI | `~/.gemini/`    | `~/.gemini/commands/<name>.toml`     | `/roadmap-step 1 3`    |
| Codex      | `~/.codex/`     | `~/.agents/skills/<name>/SKILL.md`   | `$roadmap-step 1 3`    |
| Cursor     | `~/.cursor/`    | same `~/.agents/skills/` file (Cursor reads it) | `/roadmap-step 1 3` |
| OpenCode   | `~/.config/opencode/` | `~/.config/opencode/commands/<name>.md` | `/roadmap-step 1 3` |
| VS Code (Copilot) | VS Code's user folder | `~/.copilot/skills/<name>/SKILL.md` | `/roadmap-step 1 3` |

`--agents gemini,codex,cursor,opencode,vscode` forces a set. In VS Code, the
text after the command is passed to the skill as context (skills have no
placeholders), and each one is manual only (`disable-model-invocation: true`):
it runs when you type it. The Copilot CLI reads the same folder. The commands behave the same:
`/roadmap-step` checks the step's Platform against the surface it is
running on and stops if they differ, so a step the roadmap assigns to
Codex is executed with `$roadmap-step` in Codex, not in Claude Code,
and a step assigned to GitHub Copilot runs in VS Code's Copilot Chat or
the Copilot CLI.
The `<task>` blocks, the paste-prompts, and the Status rule are
surface-independent — any agent that follows the instructions
branches, opens the PR, marks the step, and ends with the completion
line. Expect more re-prompting from smaller models on the ~1,900-line
phase template.

## Without slash commands (Cursor, other clients)

Open `planning/prompts/phase-roadmap.md` (or `project-roadmap.md`), fill
the `{{placeholders}}` in its table, paste everything below the rule into
a new chat, submit. Where a scheduled task keeps `planning/` current from
GitHub `main`, the prompt's Step 0 still refreshes it when roadmodel is
installed; on Windows, run Step 0 in the project's conda env
(`pip install -U roadmodel; roadmodel export-kit . --force`) — the
`scripts/export-planning-kit.sh` fallback needs bash.

## Requirements

- roadmodel **>= 0.2.37** — the first release whose templates carry the
  Status rule (per-step / per-phase `**Status:**` lines flipped by the
  step's own PR). 0.2.35 introduced `planning/prompts/`; older kits
  have the templates but not the prompts.
- Claude Code for the slash commands; any AI chat for the paste-prompts.
