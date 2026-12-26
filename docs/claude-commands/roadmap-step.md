---
description: Execute step M of phase P from its roadmap's <task> block (usage: /roadmap-step 1 3 [--worktree] [roadmap-path])
---
Execute Step $ARGUMENTS of this project's phase roadmap. Parse
"$ARGUMENTS" as: PHASE STEP [--worktree[=PATH]] [ROADMAP_PATH]
(flags may appear in any order).

## 1. Locate the roadmap and the step

- ROADMAP_PATH if given; otherwise the first of
  `docs/roadmap/phase{{PP}}-roadmap.md`,
  `private/phase{{PP}}-roadmap.md`, or any `**/phase{{PP}}-roadmap.md`
  (PP = PHASE zero-padded to two digits; a project whose roadmaps have
  not moved to `docs/roadmap/` yet keeps them in `docs/` or the root).
  The parent project roadmap is the `ROADMAP.md` beside it (or, where
  it carries another name, the file the phase roadmap names as its
  parent), or the repo root's in a project not moved yet. If none exists, stop and say
  so — do not improvise a step.
- The step is the section headed `## Step {{STEP}} — …` (a Complete
  step's heading ends in ✅) up to the next `## ` heading. From it,
  read: the `**Branch:**` line, the `**Status:**` line (directly under
  the heading; a roadmap written before roadmodel 0.2.40 has it after
  `**Deploys:**`), the Settings (a ladder's Pick / Runner-up / Backup
  lines or rows, or a table's Model / Backup / Platform / Effort / Thinking), the single ```` ```xml ```` fenced `<task>…</task>` block,
  and the `### Step {{STEP}} acceptance criteria` list. If the Branch
  line, Settings table, task block, or criteria are missing, stop and
  report which. A missing Status line is handled in §2.

## 2. Status gate — the roadmap on `main` is the ledger

Each step's `**Status:**` line is `Not started` until the step's own
PR flips it to `Complete — PR #n (YYYY-MM-DD)` (Stage 3 of the
lifecycle), so the roadmap on `main` says a step is done exactly when
its PR merged. In `--worktree` mode, run `git fetch origin` first and
read a tracked roadmap's status ledger from `origin/main` (e.g.
`git show origin/main:<roadmap-path>`) rather than trusting whatever
branch the primary checkout is on; git-excluded roadmaps (e.g.
`private/`) are read on disk. Check it before touching anything:

- **Step {{STEP}} already reads `Complete`** → stop. It has shipped;
  re-running would redo merged work. Say so and name the PR. Suggest
  only a `Not started` step whose prerequisites are complete. Use its
  **Suggested command** if it matches Execution Order and the actual
  paths. Never assume the next number is ready. Proceed only if the
  operator replies that they want the step redone.
- **Step {{STEP-1}} (or an upstream prerequisite) does not read `Complete`** →
  check every upstream prerequisite drawn feeding into
  `Step {{STEP}}` in the phase roadmap's **Execution Order** (by default
  `Step {{STEP-1}}` when sequential; for steps drawn in parallel, their
  shared upstream prerequisite(s); for a join step after parallel steps,
  every parallel branch feeding into it). If `Step {{STEP-1}}` (when
  STEP > 1 and the Execution Order does not draw the two steps in
  parallel) or any upstream Execution Order prerequisite does not read
  `Complete` → stop. Either the prerequisite step's PR has not merged, or
  its session skipped the mark. Check each incomplete prerequisite with
  `gh pr list --state merged --head <prereq Branch line> --json
  number,mergedAt`, and report it. (Passing `--worktree` never bypasses
  this status gate for steps not drawn in parallel.) No merged PR → the
  operator finishes that prerequisite first. Point to its **When to run:**
  and **Suggested command** if present. Merged PR but no mark → the
  mark was skipped. When the operator says to proceed, backfill that
  one line in THIS step's PR (Stage 3) and continue. Never mark a step
  complete on your own judgement of the git history.
- **No step in the roadmap carries a `**Status:**` line at all** →
  the roadmap predates roadmodel 0.2.37. Backfill once, as part of
  this step's PR: for every step, run the same `gh pr list --state
  merged --head <its Branch line>` lookup — a merged PR ⇒
  `Complete — PR #n (<mergedAt date>)`; none ⇒ `Not started` only when
  no verified `Complete` step comes after it. A step with no merged PR
  BEHIND verified work, or in a phase roadmap with no `**Branch:**`
  lines, is unverified: list those, ask the operator which are done,
  and record `Complete — confirmed by the operator <YYYY-MM-DD> (no PR on
  record)` for each they confirm; if they hand the call back, settle
  each from cited evidence instead — the same rule as `/roadmap-refresh`
  §2. Insert
  `**Status:** …` directly under each step's `## Step` heading, append
  ` ✅` to the heading of every Complete step, and give the roadmap its
  phase-level `**Status:**` line under the title and a Status column in
  its Summary Table (the layout in the next bullet). Print the resulting
  step/status table, then re-apply the two bullets above. Backfill the parent
  ROADMAP.md in the same pass: every `### Phase` gets a `**Status:**`
  line directly under its heading and a Status column in the summary
  table — a phase whose roadmap's steps are all Complete ⇒ `Complete —
  <last merge date>`, with ` ✅` on its heading; some ⇒ `In progress —
  <phase roadmap file>`; none, or no phase roadmap yet ⇒ `Not started`.
- **Status lines sit after `**Deploys:**`** → the roadmap predates
  roadmodel 0.2.40, which moved completion to where it is seen. Migrate
  the layout in this step's Stage-3 commit, the same edit
  `/roadmap-refresh` makes: move every step's `**Status:**` line
  directly under its `## Step` heading, before the Goal; append ` ✅` to
  the heading of every step that reads `Complete` (and to no other);
  add a `**Status:**` line directly under the roadmap's `# ` title
  (all steps Complete ⇒ `Complete — <last merge date>`, some ⇒
  `In progress`, none ⇒ `Not started`); add a Status column to the
  Summary Table (each step's row mirrors its Status line, verification
  rows read `--`). Change no Status value while moving it.
- **A `### Phase` Status line in the parent ROADMAP.md sits after its
  Goal, or a Complete phase has no ✅** → the project roadmap predates
  roadmodel 0.2.44, which marks phases the way it marks steps. Migrate
  it in this step's Stage-3 commit, the same edit `/roadmap-refresh`
  makes: move every phase's `**Status:**` line directly under its
  `### Phase` heading, before the Goal; append ` ✅` to the heading of
  every phase that reads `Complete` (and to no other), and to the `# `
  title of every phase roadmap that reads `Complete`; update every
  Markdown link to a heading whose anchor that changed. Change no Status
  value while moving it.

### Project setup gate

The parent ROADMAP.md's Phase 1 may carry `#### 1.1 Project setup`: the
repository, environment, pre-commit gate, CI and activation every other
step assumes. Phase 1 Step 1 builds them.

- **The roadmap carries it, and this is any step but Phase 1 Step 1** →
  Phase 1 Step 1 must read `Complete` on `main`, whatever the Execution
  Order draws. If it does not, stop and name `/roadmap-step 1 1` (or
  `/roadmap-phase 1` first, when Phase 1 has no phase roadmap yet).
- **The roadmap does not carry it** → it was written before this rule.
  Nothing here blocks it.
- **This is Phase 1 Step 1 of a roadmap that carries it** → never blocked
  by this gate. Where the folder has no repository, read the roadmaps on
  disk: there is no `main` to read yet.

Then run `roadmodel setup-check` from an up-to-date `main` (with
`--worktree`, in the new worktree right after Stage 1 creates it). It is
offline and read-only, and prints PASS, FAIL or SKIP per fact.

- A FAIL, on a roadmap that carries Project setup: stop, and name each
  FAIL and what it needs. Something Step 1 built is missing here (a hook
  is installed per clone, so the project's bootstrap may be all it needs).
- A FAIL, on a roadmap that does not: print one line naming the FAILs and
  continue.
- Phase 1 Step 1 itself: the FAILs are its work list, not a stop. Run it
  again before Stage 4, when it must report none.
- `roadmodel` is not installed, or has no `setup-check` command
  (an older release): say so in one line and continue.

## 3. Settings gate — before any work

A step's Settings table is a recommendation frozen on the day the roadmap
was written. Providers supersede models within weeks, so read the table
as **intent**, not as a string to match exactly — and record what
actually ran.

**The operator picks the option.** A ladder is the step's ranked options,
chosen on the step's merits and the operator's access alone; the session
the operator opened is the option they chose. Never choose a column for
them, never move them off the option they opened, and never read the
Usage-pool status table or the Budget priority to decide anything here:
the operator tracks their own headroom, and pool states are
informational. The **Suggested:** line above a ladder is the roadmap's
overall recommendation, not a requirement: a session on any other option
of the ladder continues without a word about it.

Print one line: `Step {{STEP}} requires: Model <M> · Platform <P> ·
<the dials the table carries, e.g. Effort <E>[ · Thinking <T>], or
Intelligence <I>>. This session: <your own model> on <this surface>.`
With a ladder, `<M>`, `<P>` and the dials are the option this session
is, named with its column and rank (`… · Balanced Runner-up`).

**Thinking is always On** wherever the platform has a Thinking toggle
(Antigravity, the Gemini app, the APIs that expose one). A ladder carries
no Thinking row because it never recommends Off: every AA Index and Price
in it assumes thinking on. On such a platform, print `Thinking On` among
the dials and make sure it is set.

- **Ladders** (Cost / Balanced / Quality columns, roadmodel 0.2.86
  on) carry every option the step may run, so find yours before the
  checks below. From roadmodel 0.2.95 a ladder is one table: Cost, Balanced and
  Quality are its columns, and each rank (**Pick**, **Runner‑up**,
  **Backup**) sits in a column of its own beside its Model, Platform, Level, AA and
  Price rows. Level is the bare level of that platform's own dial (`High`
  is Intelligence High on Codex, Effort High on Claude Code and
  Antigravity). From roadmodel 0.2.97 the three ranks of a column come from
  three makers; where too few are funded, a
  missing rank is the Pick one level lower, its Level marked ↓, and the
  note line says which classification the ladder was ranked for. A 0.2.94
  ladder is three lists instead (`- Pick:`,
  `- Runner-up:`, `- Backup:` under each column's bold heading), and a
  0.2.93 one a table with rows `1 · Pick`, `2 · Runner-up` and
  `3 · Backup`, each followed by Platform, Effort, Thinking and AA Index
  rows. An older ladder has Model /
  Backup / Platform / Effort rows instead: its Model, Platform and Effort
  cells are the Pick, its Backup the Backup (split into `Backup`, `Backup
  on` and `Backup effort` rows on a Complete step since 0.2.93), and it
  has no Runner-up. A ladder written before roadmodel 0.2.106 has a
  **Runs:** line beneath it, naming a column and a rule for tight or
  exhausted pools: it is no longer read, so ignore it.

  Find the option this session is: a cell whose Model is your own model
  (or one it supersedes, under **Model** below) and whose Platform is
  this surface. Every option in every column, on its own platform,
  continues. Where your model stands at more than one level (the Cost
  Pick at Low and the Balanced Pick at High), the level you run at
  decides; where you cannot read your level, print each match
  (`Cost Pick at Low or Balanced Pick at High`) as the dial to set and
  continue.
- **Backup.** The table's `Backup` row (roadmaps from roadmodel 0.2.41
  on) names the model to run when the primary is unavailable, with its
  own platform and dial. If you are that backup model on that platform,
  continue: the operator has switched to it. Say so on the printed line
  (`… · running the backup`) and record it as a model change below.
- If Platform (a ladder option's platform line) is not the surface you
  are running on (Claude Code, Codex, Antigravity, Cursor, GitHub
  Copilot, …), and you are no option of the table on its own platform,
  stop: this step is meant to run on another surface; tell the operator
  which.
- **Read your own model.** Name the exact model, never only its family.
  On Codex your instructions say just "based on GPT-6", but the model
  the operator picked and its reasoning effort are recorded in the
  session's rollout. Read them with a shell command: the most recently
  modified `rollout-*.jsonl` under `sessions/` in `CODEX_HOME` (default
  `~/.codex`; `%USERPROFILE%\.codex` on Windows) whose first line
  (`session_meta`) has this repo as its `cwd`; the last `turn_context`
  line in it holds `"model"` (e.g. `gpt-6.1-sol`) and `"effort"`.
  Compare the paths case- and slash-insensitively: on Windows the
  rollout records `e:\Code\…` where the shell prints `E:\Code\…` or
  `E:/Code/…`. Your own rollout is still open for writing, so read it
  with a reader that shares the file (Python's `open`, PowerShell's
  `Get-Content`), not .NET's `ReadAllText`. Never take a rollout from
  another directory: sessions in other repos write there too. Use those
  for `<your own model>` and the effort on the
  printed line. Where no source names the model, print `unverified` and
  ask the operator which model they picked; take their answer and
  carry on. A family name alone is never a reason to stop.
- **Model.** Continue if you are the table's model (with a ladder, any
  option's). Also continue if you
  are a **newer version in the same line** — Claude Opus 5 → Opus 5.5,
  Fable 5 → Fable 5.1, Sonnet 5 → Sonnet 5.1, GPT-6 Sol → GPT-6.1 Sol:
  a provider supersedes within a line, and the newer version is what the
  operator's client now opens on. Say so on the printed line
  (`… · superseded by <yours>`).
  Anything else — a different line (Opus → Sonnet, Fable → Opus, Sol →
  Luna), an older version, or a model you have read and cannot place —
  stop and tell the operator
  how to switch on this surface (Claude Code: `/model <M>` then
  `/effort <E>`; Codex and Antigravity: their model picker and reasoning
  setting; GitHub Copilot: the model picker, where the arrow beside a
  model's name sets its effort in VS Code, or `/model` in the Copilot
  CLI; with a ladder, list every option for the operator to choose
  from, never one chosen for them), then re-run this command with the
  same arguments. Do not start the step on a model it did not intend.
- You cannot verify most reasoning dials yourself; the printed line is
  the operator's cue to set them. Codex's effort is the exception: the
  rollout's `"effort"` is the dial the session runs on, so print it. If
  it differs from the table's (with a ladder, from every level the ladder
  gives your model), name the value to set. Continue.

**Record what ran.** With a ladder, running one of its options
changes nothing in it: the step's own PR adds one line beneath it,
`> Ran <YYYY-MM-DD>: <column and rank> — <model · level>.`
(`> Ran 2026-10-30: Balanced Runner-up — Sonnet 5.5 · High.`), every
match named where the level could not be read. It records the
operator's choice and gives no reason for it. When what ran is in none of
its cells, or the table has a single column, and the model or effort you
proceed with differs from the table, the step's own PR rewrites its
Settings table to match (§5), and the **Suggested:** line above it if it
has one, with one line beneath it:
`> Settings updated <YYYY-MM-DD>: was <old model> · <old effort>. <why>.`
The roadmap on `main` is the ledger, so it must say what actually ran.
Never rewrite the table of a step that reads `Complete`: that is history.

## 4. Lifecycle currency

The roadmap's `<lifecycle>` may predate the current contract. Execute
the step under the CURRENT lifecycle regardless, and mention the stale
block once, in the PR body, not in chat:

- If Stage 6 still says findings go in a "Follow-ups (non-blocking)"
  note after the completion line (pre-0.2.34): dispose of every finding
  before the completion line, and make "Step {{STEP}} is complete. You
  can now move on to Step {{STEP+1}}." the last line of your final
  response.
- If Stage 3 is just "OPEN THE PR" with no mark (pre-0.2.37): apply
  §5 anyway — the step's own PR flips its `**Status:**` line.

## 5. Execute

**Stage 0, Phase 1 Step 1 only.** When the roadmap carries `#### 1.1
Project setup` and `git rev-parse --show-toplevel` finds no repository,
create it before Stage 1, as the project roadmap's "Step lifecycle"
Stage 0 says: settle the visibility (ask when neither the brief nor the
user-context's `## Project setup defaults` names one; never choose it),
`git init -b main`, `.gitignore`, the secret scan by hand, one first
commit straight to `main` of `.gitignore` and the tracked roadmaps,
`origin` with that visibility, push, repo settings. A repository with no
commit on `main` or no `origin` finishes only the missing parts, under the
same visibility rule. With `--worktree`, Stage 0 runs in the primary
checkout, since no worktree can exist before the first commit. Every other
repository skips Stage 0: Step 1 audits each §1.1 row and fixes what is
missing.

Run the `<task>` block exactly as if the operator had pasted it. When
`--worktree` is NOT passed, Stage 1 starts with `git checkout -b <the
Branch line>` from a clean, up-to-date `main` as your first tool call.
If the current checkout is already on another step's branch or has
uncommitted edits while the Execution Order draws `Step {{STEP}}` in
parallel, stop and tell the operator to re-run with `--worktree` rather
than disturbing the active working tree. Treat every `<requirement>`, the
`<security>` block, and the acceptance criteria as binding. Do not read
ahead into other steps except where the task block tells you to.

If the only uncommitted edits to tracked files are under `planning/`,
they are roadmodel's kit, re-exported by the daily updater. Carry them
onto the branch and commit them first, on their own, as
`chore(planning): refresh the roadmodel kit to <version>`
(`roadmodel --version`), so no separate kit PR is needed. Kit files the
repo does not track stay untracked. An uncommitted edit to any other
tracked file: stop and report it.

An untracked `AGENTS.md` at the repo root that carries the marker
`<!-- Created once by roadmodel-update. Edit freely: it is never overwritten. -->`
is roadmodel's too: the updater writes it once so Codex, Antigravity,
Cursor and the other agents follow the same instructions. It belongs in
the repo. Do not stop on it and do not ask: commit it first, on its own,
as `chore: commit the AGENTS.md roadmodel-update created`, before the kit
commit if there is one. An untracked `AGENTS.md` WITHOUT that marker is
the operator's own file: leave it untracked and out of the PR.

At Stage 3, right after `gh pr create` returns the PR number: set this
step's `**Status:**` line (directly under its heading) to
`Complete — PR #<n> (<today, YYYY-MM-DD>)`, append ` ✅` to its
`## Step {{STEP}}` heading, and set its Summary Table Status cell to
`Complete — PR #<n>` (plus any §2 backfill or layout migration, and the
§3 Settings update when the step ran on different settings than its
table); commit on the step branch as
`docs: mark Phase {{PHASE}} Step {{STEP}} complete`, and push. If this
is Step 1, the same commit sets the roadmap's phase-level `**Status:**`
line (under its title) to `In progress`, and the parent ROADMAP.md's
`**Status:**` line under `### Phase {{PHASE}}` to `In progress — <this
roadmap>`. If this is the phase's final step, the same commit sets
both to `Complete — …`, the parent's with its row in the summary table
and the header `> **Status:**` line, and appends ` ✅` to this roadmap's
`# ` title and to the parent's `### Phase {{PHASE}}` heading (updating
any Markdown link to either heading's old anchor). A git-excluded roadmap (e.g.
`private/`) needs the edit only. Stage 6's
completion line presupposes this mark: do not emit it unless `main`
now carries the step's `Complete` line.


### Worktree mode (`--worktree`)

When `--worktree` (or `--worktree=PATH`) is passed, execute this step in
its own isolated git worktree and dedicated conversation:

- **One conversation, one worktree.** This session owns only its own
  linked worktree (`WORKTREE_PATH`). Never switch branches, pull, commit,
  or edit tracked files in the primary checkout where the chat opened
  (`PRIMARY_ROOT`), beyond Stage 5's refresh, and never touch any
  sibling step's worktree.
- **Resolve `<worktree-path>`:** Use `PATH` when `--worktree=PATH` was
  given; otherwise follow the Worktree location recorded in the phase
  roadmap's Worktree rule or parent ROADMAP's Worktree strategy
  (`../<repo>--<slug>` or git-ignored `.worktrees/<slug>/`, where `<slug>`
  is the branch name after its last `/`, e.g. `phase01-step02-api`);
  otherwise default to sibling `../<repo>--<slug>`. Never nest a worktree
  under a tracked path (confirm `.worktrees/` is git-ignored if used).
  Stop if `<worktree-path>` already exists on disk or `<branch>` is
  already checked out in `git worktree list` — never overwrite or reuse an
  unrelated or active directory.
- **Stage 1 (Create & bootstrap):** Run `git fetch origin && git worktree
  add -b <branch> <worktree-path> origin/main` (substituting the repo's
  default remote branch if not `main`). Bootstrap `<worktree-path>` before
  any test or build: install worktree-local dependencies and copy or
  create required local env/config files. Never point a worktree at the
  primary tree's editable install or shared environment, or tests will
  silently import the primary tree's source. If project hooks or checks
  require git-excluded directories from `PRIMARY_ROOT` (such as
  `private/`), link or bootstrap them per project convention without
  bypassing hooks. Every subsequent read, edit, build, test, security
  gate, `git` command, and `gh pr create` MUST target `<worktree-path>`
  (never `PRIMARY_ROOT`). Pick non-default or free local ports for dev
  servers and browser test suites so concurrent worktrees do not collide.
  (The `planning/` and `AGENTS.md` commit rules above apply inside
  `<worktree-path>` only, leaving `PRIMARY_ROOT` untouched.)
- **Stage 3 (Parallel-safe PR mark):** Right after `gh pr create` returns
  the PR number, run `git fetch origin` inside `<worktree-path>`. If
  `origin/main` advanced (for example because a sibling parallel step
  merged while this step was in flight), rebase onto `origin/main` (`git
  rebase origin/main`) preserving every other step's `Complete` mark
  while applying only this step's own mark, re-run affected checks if
  needed, and push with `git push --force-with-lease`. Only set the
  phase-level `**Status:**` line (and parent `ROADMAP.md` `### Phase`
  line) to `In progress` if it still reads `Not started`, and only mark
  the phase itself `Complete` (with ` ✅` on the phase roadmap title and
  parent `### Phase` heading) once every step in the phase — including
  any parallel sibling — already reads `Complete` on `origin/main`
  (otherwise the last parallel step to merge closes the phase). For a
  git-excluded roadmap (e.g. `private/`), apply the mark in place carefully
  preserving every sibling step's status line.
- **Stage 4 (Merge without disturbing the primary tree):** Wait for green
  checks; if a sibling PR merges first and the PR falls behind `main`,
  rebase onto `origin/main` (preserving other steps' `Complete` marks;
  never merge `main` into the branch). From `<worktree-path>`, squash-merge
  with `gh pr merge <PR_NUMBER> --squash` — omit `--delete-branch`, because
  inside a linked worktree `--delete-branch` tries to check out `main`
  locally and fails while `main` is checked out elsewhere. If the repo
  does not auto-delete merged remote branches (`delete_branch_on_merge`),
  run `git push origin --delete <branch>` after merge.
- **Stage 5 (Retire only this worktree and branch, then refresh the
  primary tree):** Run cleanup from outside `<worktree-path>` (e.g. via
  `git -C <PRIMARY_ROOT>`): `git worktree remove <worktree-path>`, `git
  worktree prune`, `git fetch --prune origin`, and `git branch -D
  <branch>`. Never remove or prune another step's active worktree.
  Then bring `PRIMARY_ROOT` up to `origin/main`: the roadmap the
  operator reads is the one there, and until it moves it still shows
  this step as not started. Do it ONLY when `PRIMARY_ROOT` has no
  uncommitted edits to tracked files (`git -C <PRIMARY_ROOT> status
  --porcelain --untracked-files=no` prints nothing) and is in one of
  two states (`main` being the repo's default branch, as in Stage 1):
  - `HEAD` on `main`: `git -C <PRIMARY_ROOT> pull --ff-only origin main`.
  - `HEAD` detached at a commit `origin/main` already contains (`git -C
    <PRIMARY_ROOT> merge-base --is-ancestor HEAD origin/main` exits 0),
    as in a project that keeps its primary tree detached at
    `origin/main` on purpose: `git -C <PRIMARY_ROOT> checkout --quiet
    --detach origin/main`.

  Neither loses work: git refuses rather than overwrite an untracked
  file. In any other state (on another branch, with uncommitted edits,
  or detached at a commit `origin/main` lacks) leave `PRIMARY_ROOT`
  untouched; Stage 6 reports it.
- **Stage 6 (Declare completion):** Dispose of every finding before
  declaring completion, confirm `origin/main` (or the git-excluded
  roadmap) carries this step's `Complete` line, and confirm the roadmap
  in `PRIMARY_ROOT` shows it too. If Stage 5 left `PRIMARY_ROOT`
  untouched, say so in the final response, before the completion line:
  name what kept it (its branch, its uncommitted edits, or a commit
  `origin/main` lacks), so the operator knows their local roadmap does
  not show the mark yet. Then end with the final completion line.
