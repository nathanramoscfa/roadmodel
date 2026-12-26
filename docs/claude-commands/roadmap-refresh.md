---
description: Bring every roadmap's Status ledger and upcoming Settings up to date — bookkeeping only, no step runs (usage: /roadmap-refresh [roadmap-dir])
---
Bring this project's roadmaps current **without executing any step**:
mark what has already shipped, then re-run the model selector for every
step that has not, and for the session that writes each phase roadmap
not written yet. This is bookkeeping only — no step's `<task>` block
runs, and no code is changed. Only roadmap files change, plus the
references that point at them when §1 moves them into `docs/roadmap/`.

Roadmap directory: the first token of "$ARGUMENTS" if given; otherwise
`docs/roadmap/`, or, in a project whose roadmaps have not moved there
yet, wherever it keeps them (the repo root, `docs/`, a `roadmaps/`
folder, or a git-excluded `private/`).

## 0. Guard

- Do NOT run any step's `<task>` block, and do not edit anything but
  the project roadmap (`ROADMAP.md`) and the phase roadmaps
  (`phaseNN-roadmap.md`), except the path references §1 updates when it
  moves them.
- If the roadmaps are tracked by git: your first tool call is
  `git checkout -b chore/roadmap-refresh-<YYYY-MM-DD>` from a clean,
  up-to-date `main`. If they are git-excluded (e.g. `private/`), edit
  them in place — there is no branch or PR.
- If the only uncommitted edits to tracked files are under `planning/`,
  they are roadmodel's kit, re-exported by the daily updater. Carry them
  onto the branch and commit them first, on their own, as
  `chore(planning): refresh the roadmodel kit to <version>`
  (`roadmodel --version`), so no separate kit PR is needed. Kit files
  the repo does not track stay untracked. An uncommitted edit to any
  other tracked file: stop and report it.
- An untracked `AGENTS.md` at the repo root that carries the marker
  `<!-- Created once by roadmodel-update. Edit freely: it is never overwritten. -->`
  is roadmodel's too: the updater writes it once so Codex, Antigravity,
  Cursor and the other agents follow the same instructions. It belongs in
  the repo. Do not stop on it and do not ask: commit it first, on its own,
  as `chore: commit the AGENTS.md roadmodel-update created`, before the kit
  commit if there is one. An untracked `AGENTS.md` WITHOUT that marker is
  the operator's own file: leave it untracked and out of the PR.
- If `planning/model-selector.txt` does not exist, first run
  `roadmodel export-kit . --force` so §3 uses the current selector.

## 1. Locate, and move into `docs/roadmap/`

Find the project roadmap and every phase roadmap. List them with their
paths.

Roadmaps live in `docs/roadmap/`: `ROADMAP.md` and every
`phaseNN-roadmap.md` (sub-phases too, such as `phase04.5-…-roadmap.md`),
together in one folder. Git-excluded roadmaps (e.g. `private/`) stay
where they are, and in such a project nothing moves: a tracked
`ROADMAP.md` beside them is a published copy. In any other project, every
roadmap outside `docs/roadmap/` moves there now, in a commit of its own
before the ledger work:

1. `git mv` each one into `docs/roadmap/`, keeping its filename. A
   roadmap written but not yet committed moves with a plain `mv`. A file
   named `ROADMAP.md` that is not this project's roadmap (a brief's
   status page whose path the brief fixes, a published copy) is a
   different document: it stays where it is.
2. Fix the relative links inside the moved files so each resolves from
   `docs/roadmap/`: from the root, `[optimize](docs/optimize.md)` becomes
   `[optimize](../optimize.md)` and `[cli](src/cli.py)` becomes
   `[cli](../../src/cli.py)`. Links between roadmaps stay as they are,
   since they now share a folder.
3. Update every reference to a moved file in the rest of the repo. Run
   `git grep -n` for each old path, and for each bare filename (a script
   run from the root names `phase03-roadmap.md` alone), skipping
   `planning/`. Every Markdown link must resolve after the move
   (README, CLAUDE.md, AGENTS.md, other docs). Every path a script, test
   or CI workflow reads must name the new location
   (`files_exist phase03-roadmap.md`, `awk … ROADMAP.md`). Change only
   the path. Historical records, such as CHANGELOG entries, stay as
   written.
4. Run the project's own checks that read roadmaps (its
   `scripts/verify-phase*.sh --fast`, and any test that names a roadmap)
   and fix whatever path they still miss.
5. Commit as `docs: move the roadmaps into docs/roadmap/`.

Print the old path → new path table.

## 2. Status ledger — mark what has already shipped

For every step in every phase roadmap, look up its `**Branch:**` line:
`gh pr list --state merged --head <branch> --json number,mergedAt --limit 1`.

- A merged PR ⇒ `**Status:** Complete — PR #<n> (<mergedAt date>)`.
- No merged PR, and no verified `Complete` step comes after it in phase
  order ⇒ `**Status:** Not started` — it is simply ahead — unless it
  already reads `In progress` and either its branch has an OPEN PR or
  cited evidence shows the work underway (an `→ operate` step mid-run,
  such as a beta soak whose builds and rounds are shipping); then leave
  it `In progress`, with that evidence beside it.
- No merged PR, but verified work comes AFTER it, or its phase roadmap
  has no `**Branch:**` lines at all (written before that convention) ⇒
  unverified. Such a step may have shipped under another branch name, or
  been operator work that never had a PR (a `→ operate` step). Do not
  decide either way, and do not write `Not started`: collect every
  unverified step, then ask the operator which are done, listing them
  by phase with any hint you found (a merged PR whose branch names the
  step, the step's `→ operate` verb, an open PR). One question for the
  whole list; a range answer ("everything before Phase 12 is done") is
  fine. Record each answer as
  `**Status:** Complete — confirmed by the operator <YYYY-MM-DD> (no PR on record)`,
  `In progress`, or `Not started`, and only then continue.
- If the operator hands the call back ("I don't know — you figure it
  out"), settle each unverified step from evidence instead, and cite it:
  a merged PR that shipped the step under another branch (its title or
  diff names the step or its deliverables); for a roadmap older than
  per-step PRs, the phase's release tag or its closing QA deliverables
  (`verify-phaseN.sh`, `phaseN-qa-findings.md`) on `main`, with later
  phases built on top of it; the files the step's Goal names, present on
  `main`; a live check for a deploy or gate step. Record
  `**Status:** Complete — verified <YYYY-MM-DD>: <evidence>`. Evidence
  that it did NOT happen — a gate still up, a deliverable absent — means
  `Not started` or `In progress`, with that evidence beside it. A step
  with no evidence either way is `Not started`, never a guess.
- Put the line directly under the step's `## Step N — …` heading, before
  its Goal. Move an existing `**Status:**` line there (roadmaps written
  before roadmodel 0.2.40 carry it after `**Deploys:**`), so each step
  ends up with exactly one.
- A step that reads `Complete` gets ` ✅` at the end of its heading
  (`## Step 3 — 4B Estimators ✅`); a step that does not, has none. The
  mark is what shows completion in the preview, the outline, and the
  table of contents.
- Never mark a step complete on your own judgement of the git history.
  Only a merged PR on the step's own Branch, or the operator's word,
  counts.

Then each phase roadmap itself: a `**Status:**` line directly under its
`# ` title (all its steps Complete ⇒ `Complete — <last merge date>`;
some ⇒ `In progress`; none ⇒ `Not started`), and a Status column in its
Summary Table (add it if missing): each step's row mirrors that step's
line (`Complete — PR #<n>` or `Not started`), verification rows read
`--`. A phase roadmap that reads `Complete` gets ` ✅` at the end of its
title (`# Phase 5 Roadmap — Downside-risk efficient frontier ✅`); one
that does not, has none.

Then the project roadmap: every `### Phase` gets a `**Status:**` line
directly under its heading, before its Goal — the place a step carries
its own. Move an existing one there (roadmaps written before roadmodel
0.2.44 carry it after the Goal or the metadata badge), so each phase
ends up with exactly one; change no Status value while moving it. All of
a phase's steps Complete ⇒ `Complete — <last merge date>`; some ⇒
`In progress — <phase roadmap file>`; none, or no phase roadmap yet ⇒
`Not started`. A phase that reads `Complete` gets ` ✅` at the end of
its heading (`### Phase 5 — Downside-risk efficient frontier ✅`); a
phase that does not, has none. The mark is how a reader of the project
roadmap sees which phases are done, in the preview, the outline and the
table of contents, as they see steps in a phase roadmap. Its summary
table gets a Status column. A phase roadmap with no `### Phase` section
of its own (a sub-phase such as 4.5 or 31.5, written after the project
roadmap) gets one, in phase order: its title, the Status line, a
one-paragraph Goal drawn from the phase roadmap's own overview, and a
pointer to the file. Without it, the project ledger hides the phase that
is underway.

A heading that gains or loses ` ✅` gets a new anchor (GitHub renders
`### Phase 6 — Report ✅` as `#phase-6--report-`, with a trailing
hyphen). Update every link in the repo's Markdown that points at the old
anchor.

**Project setup.** Where the project roadmap's Phase 1 has no
`#### 1.1 Project setup` sub-section, no step on record created the
repository, environment, pre-commit gate, CI and activation that the steps
assume. Report that once, as a finding in one line of the final reply, not
once per phase or step. Where `roadmodel setup-check` runs, name its FAILs
in that line. It never blocks the refresh, and you do not add the
sub-section, a step or a Status for it: whether to add one is the
operator's call.

Print the phase · step · status table.

## 3. Settings — re-select every step that has not shipped, and every phase roadmap not yet written

The current step is the first step, in phase order, that does not read
`Complete`. For the current step and every step after it, in every phase
roadmap that exists, re-select its Settings the way a phase roadmap is
written now. Classify the step (its PRIMARY and SECONDARY category, its
complexity, novel or not; its Model rationale names them), then:

- Where `roadmodel` is installed, the Settings are the ladder
  `roadmodel ladder --category <c> --complexity <x> [--novel]` prints
  for that classification (MCP tool: `roadmap_settings`), pasted as
  printed: Cost, Balanced and Quality, each ranked three deep (Pick,
  Runner-up, and a Backup from another maker), each option with its own
  level, AA Index and price, read with every usage pool at headroom. It
  names no column to run: the operator picks the option. A single-column
  table becomes the ladder: that is a difference. Its models are always
  the latest version of their series.
- Where `roadmodel` cannot be reached, re-run the model selector as the
  roadmap was written: `planning/model-selector.txt`, with prices from
  `planning/model-tier-cost-scale.md` and display rules from
  `planning/settings-display.md`, against `planning/user-context.md`,
  reading every Usage-pool status row as `headroom`.
  You are the engine — do not call any external API. Honor every
  availability exclusion in the selector, include a backup model, and
  never name an older version of a series (GPT-6 Sol where GPT-6.1 Sol
  runs, Opus 5 where Opus 5.5 does).
- If the result differs from the step's Settings table, rewrite the
  table and its Model rationale, and add one line beneath the table:
  `> Settings updated <YYYY-MM-DD> (refresh): was <old model> · <old effort>. <why>.`
  For a ladder, name each column whose Pick changed
  (`was Balanced Pick GPT-6.1 Sol · High`), or the single column it
  replaced. A changed runner-up or backup alone counts as a difference;
  name it in that line.
- **The recommendation is on merit; the operator picks** (roadmodel
  0.2.106 on). A ladder names no column to run, and a usage pool's state
  never steers a table, a rationale or a best fit: the operator tracks
  their own headroom and picks the option. The Model rationale gives the
  classification and why, then, on the step's merits alone, the option
  that fits it best (`On the step alone, the Balanced Pick fits best:
  …`) and what the other columns trade against it. It never says which
  column runs and never cites the Budget priority, a pool's state, or
  which subscription has slack, nor follows a user-context rule keyed to
  them. On a step that has not shipped, and a phase not yet written,
  delete the **Runs:** paragraph beneath a ladder (`roadmodel relayout`
  does it) and rewrite a rationale that does any of those things. A
  layout and rationale fix, not a new pick: no `Settings updated` line.
  A Complete or In progress step keeps its Runs paragraph and rationale
  as the record of what ran or is running.
- **The Suggested line.** Directly above every table of a step that has
  not started, and of a phase not yet written, stands the one option its
  rationale names as the best fit: `**Suggested:** <model> · <level> on
  <platform> (<column> <rank>)`, copied from that option's cells
  (`**Suggested:** Opus 5.5 · XHigh on Claude Code (Quality Pick)`).
  Above a single-column table it names that table's model, level and
  platform, with no column. `roadmodel rerank` below writes the line
  wherever the rationale says which option fits best, and keeps it equal
  to its cell when the ranks change. Where it prints `no suggestion`,
  choose the best fit from the step yourself, write the line, and say why
  in the rationale. The line and the rationale always name the same
  option. Adding the line is no new pick: no `Settings updated` line. A
  Complete or In progress step, and a written phase, get none.
- Every single-column table carries a `Backup` row directly under `Model`, each cell
  a backup with its own platform and dial
  (`GPT-6.1 Sol — Codex · Intelligence Medium`), or `None`. A table
  written before roadmodel 0.2.41 has no such row: add it from the
  backup the step already names (its Model rationale's closing
  sentence, or its entry in the Model selection blocks) — a layout
  fix, not a new pick, so it takes no `Settings updated` line.
- Every ladder, a step's Settings and a phase's Phase roadmap settings
  alike, takes the table layout (roadmodel 0.2.95 on), as `roadmodel
  ladder` prints it: Cost, Balanced and Quality columns, each rank (**Pick**, **Runner‑up**,
  **Backup**) in a column of its own beside its Model / Platform / Level / AA /
  Price rows — Level the bare level of the platform's own dial, AA its AA
  Intelligence Index there (`not measured` where AA has no row), Price its
  blended list price per 1M tokens times the tokens it uses at that level —
  then a note line and a `**Conversation:**` line. It
  has no Thinking row: Thinking is always On where the platform has the
  toggle. Before re-selecting anything, run `roadmodel relayout <every
  roadmap file>`: it rewrites each ladder roadmodel 0.2.86–0.2.94 wrote (a
  `| Rank |` or `| Setting |` table with Cost / Balanced / Quality columns,
  or 0.2.94's `- Pick:` lists) as that table, every model, platform, level
  and AA Index kept as written and Price filled in from the catalog, and
  drops the Runs paragraph beneath any ladder. It
  reaches only steps that read `Not started` and phases whose roadmap does
  not exist: a Complete step's ladder is the record of what ran, an `In
  progress` step's is what an agent is running, and a written phase's
  records what wrote its roadmap, so those keep their layout. One
  exception reaches every section: a 0.2.95–0.2.97 table, whose fields are
  indented with `&nbsp;` (some viewers draw each as a highlighted blob), or
  a 0.2.98 table still carrying ✓, takes the rank column without ✓ wherever
  it stands, Complete steps included, every cell kept. That is a layout fix,
  not a new pick, and takes no `Settings updated` line. Then
  run `roadmodel rerank <every roadmap file>` (roadmodel 0.2.97 on): it
  gives each of those ladder tables the ranks this release computes, so a
  change to how roadmodel ranks reaches every step not yet run. It reads
  the classification from the ladder's note (`Ranked for …`), else from the
  only classification whose ladder has the same Picks. It adds a `Settings
  updated` line where a rank changed. It reports any ladder it cannot
  place: classify that step from its Model rationale and re-run with
  `--hint FILE:SECTION=category/complexity[/novel]`. A
  ladder written before roadmodel 0.2.93 has Model / Backup / Platform /
  Effort (/ AA Index) / Thinking rows and no Runner-up: on a step that has
  not shipped, or a phase not yet written, replace it with the ladder
  printed for that classification, even where every pick still matches —
  a layout fix, not a new pick, so it takes no `Settings updated` line
  unless a Pick changed. Without roadmodel, leave every ladder's table as
  it is, and delete only its Runs paragraph.
- A Complete step's ladder keeps its values and its layout (see below),
  with its `> Ran` and `> Settings updated` lines beneath it, except the
  `&nbsp;`-indent display fix above.
- Keep the step's selection block in the Model selection blocks equal
  to the option its **Suggested:** line names (its `BACKUP:`
  line to that column's Backup), and its Summary Table row's Model to
  that option's model.
- The Summary Table (roadmodel 0.2.93 on) has four columns: Step /
  Scope / Model / Status, a Scope of at most 30 characters, and `CI`
  as a verification row's Model, so it fits in 80 columns. One with
  Platform, Reasoning dial, Thinking or Conv columns predates it:
  drop those columns, shorten each Scope over 30 characters without
  changing what it names, write `CI` in each verification row's Model,
  and change no Status — a layout fix in every row, a Complete step's
  included, with no `Settings updated` line.
- If it matches, leave the step as it is apart from the Runs paragraph,
  Suggested line, rationale and suggested command fixes in this section.
- **Never touch a step that reads `Complete`.** Its settings are the
  record of what ran. Only the Summary Table's column fix reaches it,
  because it changes no value.
- Keep each step's Conversation row as written — it is session hygiene,
  not a model choice.

Print the step · was · now · changed table.

Then the project roadmap. Each `### Phase` carries, directly after its
metadata badge (after its **Goal:** where it has none), a **Phase
roadmap settings** table (roadmodel 0.2.54 on): the model and dials for
the session that writes that phase's roadmap with `/roadmap-phase N`.
For every phase whose roadmap does not exist yet — no
`phaseNN-roadmap.md` or `phaseNN-<slug>-roadmap.md` for it — re-run the
selector for that session, quality first: its Quality column is the
strongest `planning` model the operator's access methods reach, at
the deepest reasoning rung it exposes on its platform (`Max` in Claude
Code), thinking on where the model has a Thinking toggle, never
`Ultracode`, with a backup on its own platform
and dial — unless `planning/user-context.md` states a rule for
roadmap-writing sessions that does not turn on a pool's state, which
wins. Where `roadmodel` is installed,
the table is the ladder `roadmodel ladder --category planning
--complexity high --phase` prints, pasted as printed: it ranks on
measured benchmarks, so a stale catalog letter cannot
steer it, and a model the user-context names for these sessions still
wins. A single-column table becomes the ladder: that is a difference.
Without roadmodel, the table takes its platform's single-column shape,
as a step's does. Conversation is **New**, followed by one or two
sentences on why, naming the best fit on the merits; the operator picks
the option, as for a step.

- No table yet ⇒ add one. It is the phase's first pick, so it takes no
  `Settings updated` line.
- A table that differs from the new pick ⇒ rewrite it and its why, and
  add `> Settings updated <YYYY-MM-DD> (refresh): was <old model> · <old effort>. <why>.`
  beneath it.
- A table that matches ⇒ keep the picks, except that a ladder
  written before roadmodel 0.2.93 becomes the ranked ladder.
  Apply the same layout, Runs paragraph, Suggested line, rationale and
  suggested command fixes as for steps.
- **Never add, re-pick or rewrite the table of a phase whose roadmap
  exists.** Its table, or the lack of one, is the record of what wrote
  that roadmap, layout included.

### Suggested commands

After the moves and Settings updates, check every `Not started` step
and every unwritten phase, even when the model picks are unchanged.
Follow the templates for both ladder and single-column layouts. After
Conversation and before the rationale, add or correct **When to run:**
and one **Suggested command** on its own line. Move an old inline phase
command here instead of duplicating it. A command-only change needs no
`Settings updated` line. Leave written phases and In progress or Complete
steps alone.

- Use Sequencing & dependencies for phases and Execution Order for
  steps. Name all prerequisites, including every branch at a join,
  any other gates and any explicitly parallel peers. Say when there
  are no prerequisites. Default to serial order. Only suggest worktrees
  for steps explicitly drawn in parallel. Never run a suggestion.
- Use the actual IDs and current paths. `/roadmap-phase 2` writes the
  plan and accepts only an optional output path. `/roadmap-step 2 4`
  executes a serial step. Use `/roadmap-step 2 4 --worktree` for each
  explicitly parallel step in a separate chat. Use `--worktree=PATH`
  only for a specified override. Append a repo-relative file path only
  when the default would miss or misidentify the roadmap.

Print the phase · was · now · changed table.

## 4. Deliver

Commit once, as `docs: refresh roadmap status and upcoming settings`
(after the kit commit from §0 and the move commit from §1, if there
were any).
Then open the PR and take it through this project's own lifecycle — the
same CI gates a step's PR passes — to merge. For git-excluded roadmaps,
the edits are the delivery.

Reply with the tables and the PR link. **Do not start any step**.
