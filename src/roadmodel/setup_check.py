# src/roadmodel/setup_check.py
"""`roadmodel setup-check`: is this project set up the way its roadmap assumes?

A roadmap's steps assume a repository with an `origin`, a pre-commit gate, CI
and an agent-instructions file. Phase 1's "Project setup" sub-section builds
them; this reports whether they are there. It is offline and read-only, makes
no model call, reads no command out of a roadmap, and fixes nothing.

It reports facts, not behaviour: a tracked editor settings file PASSes here
whether or not a new terminal really opens with the environment active. That
proof stays in Phase 1 Step 1's acceptance criteria.
"""

from __future__ import annotations

import json
import os
import re
import subprocess  # nosec B404 - only runs local, read-only git with fixed argv
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Literal

from roadmodel import cost
from roadmodel.errors import RoadmodelError

Status = Literal["PASS", "FAIL", "SKIP"]

# The optional user-context section the kit takes a project's defaults from.
DEFAULTS_HEADING = "Project setup defaults"

_AGENT_FILES = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md", "GEMINI.md")
_CI_FILES = (
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
    ".gitlab-ci.yml",
    ".circleci/config.yml",
    ".buildkite/pipeline.yml",
    "azure-pipelines.yml",
    "bitbucket-pipelines.yml",
    "Jenkinsfile",
)
# Editors by the workspace files they read. Cursor, Windsurf and Antigravity
# are built on VS Code and read its folder.
_EDITOR_FILES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (
        re.compile(r"vs ?code|visual studio code|vscodium|cursor|windsurf|antigravity", re.I),
        (".vscode/settings.json", "*.code-workspace"),
    ),
    (
        re.compile(r"jetbrains|intellij|pycharm|webstorm|goland|rider|rubymine|clion", re.I),
        (".idea/*",),
    ),
    (re.compile(r"\bzed\b", re.I), (".zed/settings.json",)),
)
_CLAUDE_SETTINGS = ".claude/settings.json"
_ENV_FILE = "CLAUDE_ENV_FILE"


class GitUnavailableError(RoadmodelError):
    """git is not on PATH, so nothing can be checked."""


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    status: Status
    detail: str


@dataclass(frozen=True)
class Report:
    path: Path
    checks: tuple[Check, ...]

    @property
    def status(self) -> Status:
        return "FAIL" if any(c.status == "FAIL" for c in self.checks) else "PASS"

    def as_json(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "status": self.status,
            "checks": [asdict(check) for check in self.checks],
        }


def _git(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    # A hook runs with GIT_DIR and friends set, which would point git at that
    # hook's repository instead of `path`. fsmonitor is a command git runs.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["LC_ALL"] = "C"
    argv = ["git", "-c", "core.fsmonitor=false", "-C", str(path), *args]
    try:
        return subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, never shell=True
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            env=env,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitUnavailableError("git is not on PATH") from exc


def setup_defaults(user_context: str) -> dict[str, str]:
    """The user-context's Project setup defaults, keyed by lower-cased setting.

    A blank cell, a dash, `none` or an unfilled `<placeholder>` is not a
    default, so the shipped example declares nothing.
    """
    found: dict[str, str] = {}
    section = cost._extract_section(user_context, DEFAULTS_HEADING)
    for row in cost._parse_markdown_table(section):
        if len(row) < 2:
            continue
        value = row[1].strip("`* ")
        if value.lower() in {"", "-", "–", "—", "none"} or value.startswith("<"):
            continue
        found[row[0].strip("`* ").lower()] = value
    return found


def _first_match(tracked: list[str], patterns: tuple[str, ...]) -> str | None:
    return next((f for p in patterns for f in tracked if fnmatchcase(f, p)), None)


def _hook_check(root: Path) -> tuple[Status, str]:
    # --git-path follows core.hooksPath, so this is the file git would run.
    result = _git(root, "rev-parse", "--git-path", "hooks/pre-commit")
    shown = result.stdout.strip()
    hook = root / shown
    if result.returncode or not hook.is_file():
        return "FAIL", "none installed (core.hooksPath or .git/hooks/pre-commit)"
    if os.name != "nt" and not os.access(hook, os.X_OK):
        return "FAIL", f"{shown} is not executable, so git skips it"
    return "PASS", shown


def _editor_check(editor: str | None, tracked: list[str]) -> tuple[Status, str]:
    if editor is None:
        return "SKIP", "the user-context names no editor"
    wanted = [files for pattern, files in _EDITOR_FILES if pattern.search(editor)]
    if not wanted:
        return "SKIP", f"no known workspace settings file for {editor}"
    found: list[str] = []
    for files in wanted:
        match = _first_match(tracked, files)
        if match is None:
            return "FAIL", f"{files[0]} is not tracked"
        found.append(match)
    return "PASS", ", ".join(found)


def _session_start_commands(settings: Any) -> Iterator[str]:
    """Each SessionStart command that can receive CLAUDE_ENV_FILE."""
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    groups = hooks.get("SessionStart") if isinstance(hooks, dict) else None
    for group in groups if isinstance(groups, list) else []:
        entries = group.get("hooks") if isinstance(group, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            # Claude Code never hands the file to a hook that runs in PowerShell.
            if not isinstance(entry, dict) or entry.get("shell") == "powershell":
                continue
            args = entry.get("args")
            parts = [entry.get("command"), *(args if isinstance(args, list) else [])]
            yield " ".join(p for p in parts if isinstance(p, str)).replace("\\", "/")


def _agent_shell_check(root: Path, agents: str | None, tracked: list[str]) -> tuple[Status, str]:
    if agents is None or "claude code" not in agents.lower():
        return "SKIP", "the user-context's setup defaults do not name Claude Code"
    if _CLAUDE_SETTINGS not in tracked:
        return "FAIL", f"{_CLAUDE_SETTINGS} is not tracked"
    try:
        settings = json.loads((root / _CLAUDE_SETTINGS).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "FAIL", f"{_CLAUDE_SETTINGS} cannot be read as JSON"
    for command in _session_start_commands(settings):
        if _ENV_FILE in command:
            return "PASS", _CLAUDE_SETTINGS
        # The hook usually calls a script the project tracks.
        for script in (f for f in tracked if f in command):
            try:
                text = (root / script).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if _ENV_FILE in text:
                return "PASS", f"{_CLAUDE_SETTINGS} runs {script}"
    return "FAIL", f"no SessionStart hook in {_CLAUDE_SETTINGS} writes to {_ENV_FILE}"


_LABELS = {
    "repository": "Repository",
    "origin": "Origin remote",
    "pre_commit_hook": "Pre-commit hook",
    "ci_workflow": "CI workflow",
    "agent_instructions": "Agent instructions",
    "editor_settings": "Editor settings",
    "agent_shell": "Agent shell",
}


def run(path: Path, user_context: str) -> Report:
    top = _git(path, "rev-parse", "--show-toplevel")
    if top.returncode:
        # Anything but "no repository" (unsafe ownership, a bare repository)
        # is git's to explain: calling it "none" would invite a second init.
        error = top.stderr.strip().splitlines()
        none = not error or "not a git repository" in error[0]
        detail = "no git repository here" if none else error[0]
        results: dict[str, tuple[Status, str]] = {
            key: ("SKIP", "needs a repository") for key in _LABELS
        }
        results["repository"] = ("FAIL", detail)
        return _report(path, results)

    root = Path(top.stdout.rstrip("\n"))
    tracked = [f for f in _git(root, "ls-files", "-z").stdout.split("\0") if f]
    defaults = setup_defaults(user_context)
    ci = _first_match(tracked, _CI_FILES)
    agent_file = _first_match(tracked, _AGENT_FILES)
    # The remote's URL can carry a credential, so it is never printed.
    has_origin = _git(root, "remote", "get-url", "origin").returncode == 0
    results = {
        "repository": ("PASS", str(root)),
        "origin": ("PASS", "set") if has_origin else ("FAIL", "no remote named origin"),
        "pre_commit_hook": _hook_check(root),
        "ci_workflow": ("PASS", ci) if ci else ("FAIL", "no CI workflow is tracked"),
        "agent_instructions": (
            ("PASS", agent_file)
            if agent_file
            else ("FAIL", "neither AGENTS.md nor CLAUDE.md is tracked")
        ),
        "editor_settings": _editor_check(defaults.get("editor"), tracked),
        "agent_shell": _agent_shell_check(root, defaults.get("coding agents"), tracked),
    }
    return _report(root, results)


def _report(path: Path, results: dict[str, tuple[Status, str]]) -> Report:
    return Report(path, tuple(Check(key, _LABELS[key], *results[key]) for key in _LABELS))
