---
description: Upgrade roadmodel and shared agent context across registered projects and configured machines (usage: /roadmodel-upgrade [project dirs to register…] [--sync-only | --check] [--local-only] [--skip-roadmap-refresh] [--refresh-roadmaps] [--install-schedule HH:MM] [--install-sync-schedule [MINUTES]])
---
Upgrade roadmodel in every registered project's own environment, refresh its
`planning/` kit and agent commands, and maintain live shared rules, full
project memory, and handoff records. Include explicitly configured SSH peers
unless `--local-only` is given. The operator should not have to open a
terminal — you run everything.

Invocation authorizes updates to registered projects and configured peers;
do not ask again to apply routine repairs. Preserve independent instruction
text, existing settings outside the managed changes, and all memory bodies.
This command does not pull Git history or execute roadmap steps. Roadmap
bookkeeping runs only under the existing refresh behavior described below.

## 1. Select the mode before fetching anything

Parse "$ARGUMENTS" first. In Codex this command is normally the skill
`$roadmodel-upgrade`; `/prompts:roadmodel-upgrade` is the legacy prompt form.

| Mode | Action |
| --- | --- |
| Default | Upgrade packages, kits, commands/runtime, and shared context, then configured peers |
| `--sync-only` | Repair rules, full memory, and handoff setup using installed code; no package upgrades, command installation, or AI calls |
| `--check` | Verify shared context and configured peers without writes, logging, registration, or self-update |
| `--local-only` | Skip fleet peers in any mode |
| `--skip-roadmap-refresh` | Skip roadmap agents for this full upgrade without changing the saved automatic-refresh preference |
| `--dry-run` | Describe the plan without changes or peer connections |

For `--sync-only`, `--check`, or `--dry-run`, invoke the **installed launcher**
at `~/.config/roadmodel/update_projects.py` directly. Do not download or replace
the launcher first: repair/check must work offline, and a check must not write.
Its companion modules must already be installed. If the launcher or companions
are missing, report that a full upgrade is required; do not silently turn a
check into an installation. These modes do not fetch packages or invoke a
model. Configured peers still use SSH unless `--local-only` is supplied.

For a full upgrade, run the existing installed launcher directly (Windows:
`%USERPROFILE%\.config\roadmodel\update_projects.py`). It upgrades roadmodel in
its dedicated `~/.config/roadmodel/venv`, installs the complete launcher,
companions and command resources from that published wheel, and hands over
to the release. Do not fetch executable code or command instructions from
GitHub's moving `main` branch.

If no launcher is installed, use Python 3.11+ to create that dedicated venv:
`python3 -I -X utf8 -m venv ~/.config/roadmodel/venv` (Windows: `py -3 -I -X utf8 -m venv
"$env:USERPROFILE\.config\roadmodel\venv"`). Use its `bin/python` (Windows:
`Scripts/python.exe`) to run `-I -X utf8 -m pip install --upgrade --only-binary=:all:
"roadmodel>=0.2.81,<0.3"`, then `-I -X utf8 -m roadmodel.update_projects` with the requested
full-upgrade arguments. The first full invocation installs its launcher.
Never bootstrap for check, sync-only or dry-run modes.

This follows the published PyPI release and its signed-tag/provenance process.
Installation trusts PyPI, TLS and the publisher; the launcher does not
independently verify artifact signatures. An existing legacy launcher can
hand over to the released updater without a mutable-main download.

## 2. Resolve the registry and fleet

The local registry is `~/.config/roadmodel/projects.txt`: one project dir per
line, `#` comments, optional env override `<dir> | conda:<name>` or
`<dir> | venv:<subdir>`.

- Pass options and their values through to the script, including
  `--install-schedule 09:00`, `--jobs 8`, and `--dry-run`.
- In a mutating run, project-directory arguments become `--add <dir> …`.
  In `--check`, pass directories positionally so checking never changes the
  registry. With no directories, use the existing registry.
- If the registry is missing or empty and no directories were given, locate
  previously specified projects in their known code roots. Ask only for
  information that is still missing; do not ask to reconfirm known paths.
- Read `~/.config/roadmodel/fleet.json` when present. It is private local
  configuration; never commit machine addresses or private project lists.

The fleet schema is an object with `"version": 1` and a `"peers"` object keyed
by machine name. Each peer has `host` (SSH alias/hostname), `platform`
(`windows` or `posix`), an absolute `python` executable, and a nonempty
`projects` list of absolute paths. Optional `launcher` defaults to
`~/.config/roadmodel/update_projects.py`, expanded on the remote machine.
Optional top-level `global_rules_source` is the absolute local path of the
coordinator's authoritative global rules file for replication to peers'
`~/.claude/CLAUDE.md`; changed
remote copies are protected by a hash conflict check. See
`docs/agent-parity.md` for an example. Peers require an installed updater
with its companions, known SSH host keys, and noninteractive authentication.
This command does not discover or bootstrap unconfigured machines.

## 3. Run and verify shared context

```text
python ~/.config/roadmodel/update_projects.py [--add <dir> …] [--jobs N]
```

Context repair runs independently of whether a project's package environment
is healthy. It leaves tracked `AGENTS.md` and `CLAUDE.md` unchanged and installs
private, Git-excluded adapters: `AGENTS.override.md` for Codex,
`CLAUDE.local.md` imports for Claude, and an always-on rule for Antigravity.
Their shared protocol lives in `.agents/shared-context.md`. Existing
independent adapter text is preserved; agents read original project rules in
full and preserve scoped rules. Global Claude rules remain the live source;
Codex, Antigravity/Gemini, and OpenCode get adapters to it. Exact duplicate
global copies are backed up before conversion.

All detailed Claude memory files are retained. The default legacy store is
backed up and redirected to `.roadmodel/memory/`; a custom memory location stays
authoritative. Claude's local setting and the other agents reference the same
store. Worktrees share memory with the main checkout. Private context files
are Git-excluded; tracked personal context, conflicting files, changed
redirects, and unreadable sources are reported as failures.

The updater installs `.roadmodel/context.py`, `.roadmodel/context.json`,
`.roadmodel/HANDOFF.md`, and `.roadmodel/WORKTREE.md`. Existing handoff text is
preserved; the checkout snapshot is refreshed. Project instructions tell each
agent to run `python .roadmodel/context.py --session` from the repository root,
then read the live memory index, relevant entries, and handoff. Agents write
new durable decisions to the shared store and maintain the handoff before
ending or switching. The helper makes no model calls or package upgrades.
Writable state lives in `.roadmodel/`, within ordinary workspace permissions,
while static client adapters remain in their protected configuration paths.

When `~/.claude/rules/projects.md` holds the `roadmodel:project-map` start and
end markers, the run fills the table between them with this machine's whole
inventory (name, path, default branch, roadmap folders), even when the run
names only some projects. Text outside the markers is never written. Report
`project map:` lines as they are: damaged markers and a stale table under
`--check` are failures to fix; a project with no hand-written entry, or an
entry naming no project here, is information for the operator, not a failure.
Never edit the map's hand-written text yourself.

This shares saved rules, memories, and written work state; it does not import
full conversation transcripts or guarantee identical model behavior. Check
which sources the agent actually read. Fresh sessions are needed after
instruction changes; existing conversations may retain earlier instructions.

## 4. Full upgrade behavior

A full run detects each project's env (`.venv`/`venv`/`env` dir →
`environment.yml` name → conda env named like the folder → conda env inside
the project), upgrades `roadmodel` in up to `--jobs` envs at once (default 6;
projects that share an env go one after another), then upgrades `roadmodel[mcp]`
in the env behind Claude Code's roadmodel MCP registration. The
`MCP server env:` line reports it; restart sessions to load a new server.

It re-exports `planning/` where one exists (`--init-kit` creates one everywhere)
and refreshes roadmodel's commands for detected agents: Claude commands and skill
copies, legacy Gemini TOML commands, Antigravity skills under
`~/.gemini/config/skills/` (IDE/2.0) and
`~/.gemini/antigravity-cli/skills/` (CLI), shared Codex/Cursor skills under `~/.agents/skills/`,
Codex prompt compatibility files, OpenCode commands, and Copilot skills under
`~/.copilot/skills/` for VS Code's chat and the Copilot CLI (`$COPILOT_HOME` when
set). Those replace the VS Code prompt files releases before 0.2.105 wrote: Copilot
sessions do not load prompt files, so the updater removes its own copies, recognised
by their header, and leaves any other prompt file alone. Do not accept VS Code's
offer to convert them; that would freeze a copy no release updates.
`--agents claude,gemini,antigravity,codex,cursor,opencode,vscode` overrides
detection. Runtime synchronization retains the existing roadmodel MCP and
provider-default behavior; use `--keep-pins` to retain pinned model/effort
defaults. Context-only repair does not change these runtime settings.

`--commands-only` refreshes commands and existing runtime/user-context
integration; it does not synchronize project memory or run the fleet.
It is insufficient for an agent handoff. `--no-parity` skips local shared
context during a full upgrade; use only when explicitly requested.

At the end, configured peers run their installed updater. Every remote run
has `--local-only` to prevent recursive fleet updates. Full coordinated
upgrades use `--skip-roadmap-refresh` on peers, because this machine refreshes
their roadmaps itself (§6); repair/check propagate their own mode. Mutating peer runs register listed paths and append to the remote
update log. Checks neither register paths nor request logging. Named peer
failures affect the exit status; inspect that peer's local log or local check
for details. Fleet operations can replicate the configured global rules file;
they do not merge project memory between machines.

## 5. Unattended runs (once per machine)

`--install-schedule [HH:MM]` registers a daily run for this user, default
09:00: launchd on macOS, Task Scheduler on Windows, and cron on Linux.
It runs the installed launcher with `--log`, appending to
`~/.config/roadmodel/update.log`. Each full run follows published releases
and refreshes the launcher and companion modules, so repeated manual fetching
is unnecessary. On Windows a start missed while the PC was off runs once it
is back, and the task starts `pythonw.exe`, so neither it nor the git, gh,
claude and pip processes it runs ever opens a window or takes focus (0.2.109;
reinstall a task from an earlier release to get this). `--uninstall-schedule`
removes it.

Install a schedule on each machine; a coordinator can additionally update its
configured peers. On a peer, install it with `--keep-pins --skip-roadmap-refresh`
(both are recorded in the task): its coordinator refreshes the peer's roadmaps
from clones (§6), and a peer's own unattended refresh may not be allowed to
push. A peer's own run also upgrades environments that an SSH session cannot
start (on Windows, a uv venv whose base Python is a junction). Keep the machines' run times from overlapping. Schedules
and registries are local; installing one schedule does not install another
on a peer. When the operator has requested automatic upkeep, install and
verify it within that authorization.

**Checkout sync (roadmodel 0.2.96 on).** A roadmap change merged on GitHub
reaches a project's checkout only when it pulls, so the editor kept showing
the old version. `--install-sync-schedule [MINUTES]` (default 15) registers
`--sync-checkouts` on its own schedule: launchd, Task Scheduler while the user
is logged on, or cron. Every full run also syncs, after its roadmap refresh.
For each registered checkout, and each followed one, it fetches origin and
brings the checkout to `origin/<default>` wherever nothing local can be lost:
- **on the default branch:** it fast-forwards (`git merge --ff-only`);
- **detached** (roadmodel 0.2.120 on), as a tree kept "detached at
  origin/main" because another tree holds main is: it moves the tree to
  `origin/<default>`, only when its HEAD is already in origin's history;
- **on a step branch whose PR has merged** (0.2.120 on): it returns the
  checkout to the default branch (detached at `origin/<default>` when another
  tree holds that branch), only when the branch is gone from origin and a
  merged PR's head, read with `gh`, is exactly the local tip. The branch is
  kept.

It never merges, rebases, stashes, resets, cleans or deletes a branch. It
leaves alone, and reports in the log, any checkout that:
- is on a step branch still on origin, never pushed, or with commits after
  its PR merged (an agent's work in progress), or when `gh` cannot say;
- has local commits (on the default branch, or a detached commit origin lacks);
- has a merge or rebase in progress;
- is pinned: a `roadmodel-pinned` file in the checkout's own git dir (a run
  tree some other script advances on purpose);
- has uncommitted changes: on the default branch, to a file the update changes;
  detached or on a merged step branch, to any tracked file. Regenerated
  `planning/` kit files are the exception: when they are the only clash, they
  take the merged copy and the next daily run re-exports the kit. The personal
  `planning/user-context.md` copy never gives way.

**Followed checkouts** are linked worktrees an operator reads roadmaps in that
are not projects of their own (a dev tree beside a production one):
`--follow-checkout DIR...` lists them in `~/.config/roadmodel/checkouts.txt`,
and the sync keeps them current without the daily run exporting a kit into
them. Detached trees and merged step branches were skipped outright until
2026-11-29, when an operator again read "Not started" for a step whose PR had
merged.

**Editable installs** (roadmodel 0.2.130 on). An MCP server installed with
`pip install -e` from a roadmodel checkout runs that checkout's code, but reads
the catalog and templates from `src/roadmodel/data/`, which only a build writes.
Once such a checkout is current, the sync rewrites each of those copies that
differs from its `docs/` file. It does so only where a build has already made
the folder and git ignores it. A server that is already running may keep the
old data until it restarts.

No other untracked file is touched. `--uninstall-sync-schedule` removes it.
The operator asked for this on 2026-10-25: install it on every machine, peers
included (over SSH: `<python> <launcher> --install-sync-schedule`).

## 6. Refresh every project's roadmaps

`--refresh-roadmaps` runs `/roadmap-refresh` in every registered project on
this machine after the upgrade, then in every configured peer's projects,
concurrently (`--refresh-jobs N`, default 3). Each runs as
Claude Code headless (`claude -p`) in a fresh clone of the project, so the
operator's checkout is never touched. A peer's projects are refreshed here, on
the coordinator, from clones of their remotes: the peer's own unattended
session may not be allowed to push, and gh is signed in here. Once the peers
have upgraded, each peer reports over SSH what is in flight in its checkouts
(`--refresh-plan`, read-only), and this machine checks their open PRs. A
merged refresh reaches the peer's checkout through its checkout sync. A peer
project whose roadmaps are git-excluded is skipped and named: those can only be
edited on that machine. The unattended session asks nothing, settles unverified
steps from cited evidence, runs static checks only, leaves other PRs alone,
and uses Claude Code's `auto` permission mode. It takes its PR through CI to
a merge. Projects with git-excluded roadmaps (`private/`) are refreshed in place.

A project where work may be in flight is skipped and named: another checked-out
branch, uncommitted edits outside `planning/`, a roadmap not yet committed,
or an open PR from a branch its roadmaps name.

The daily full run does the same automatically, peers' projects included, when
the roadmap rules change:
the `/roadmap-refresh` or `/roadmap-step` command, or roadmap templates and
prompts. Catalog-only releases do not trigger it; step execution rechecks
Settings. Skipped projects are retried on a later run. `--auto-refresh off`
disables this automatic behavior on the machine; `--auto-refresh on` restores
it. Logs live in `~/.config/roadmodel/refresh-logs/`.

For a tool/context upgrade while Claude is unavailable, use
`--skip-roadmap-refresh`; it preserves the saved preference. It conflicts
with `--refresh-roadmaps`. `--sync-only` and `--check` never run roadmap agents
and cannot be combined with refresh, command-only, or schedule operations.

## 7. Report

Show the result table and shared-context/fleet status. If the first line reads
`*** self-update FAILED`, include the reason: the run used its local copy,
which may be stale. Explain every failed project or peer; do not report the
whole fleet as ready when any member failed. For `no env found`, inspect its
environment and add a supported override when identifiable. For pip failures,
show the relevant last lines and diagnosis. Memory or rule failures need
their exact source path; never claim successful loading from file existence.

If a `Roadmap refresh:` section appears, include merged PR links, skipped
reasons, or the log path for work needing attention. If commands changed,
reload the editor (`Developer: Reload Window`). If rules changed, start fresh
agent sessions and verify loaded sources. Report installed schedules and log
paths. Registries, fleet configuration, updater state, schedules, and private
context stay local; the updater makes no Git commits.
