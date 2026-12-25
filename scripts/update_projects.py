#!/usr/bin/env python3
# scripts/update_projects.py
"""Upgrade roadmodel in every registered project at once.

One machine, many projects, each with its own conda env or venv. This
script reads the project list, works out each project's environment,
upgrades ``roadmodel`` in all of them concurrently, upgrades
``roadmodel[mcp]`` in the env that serves the user-scope MCP server,
refreshes each project's ``planning/`` kit where one exists, and
installs the released user-scope Claude Code commands — one run, one table.

    python update_projects.py                       # every registered project
    python update_projects.py --add C:\\dev\\app1 ... # register, then run
    python update_projects.py --dry-run             # show the plan only

Registry: ``~/.config/roadmodel/projects.txt`` — one project per line,
``#`` comments, optional environment override after a pipe::

    E:\\Code\\Python\\bot-farm
    E:\\Code\\Python\\nexiform-ai | conda:nexiform
    E:\\Code\\Python\\paperlock   | venv:.venv

Without an override the environment is detected: a ``.venv`` / ``venv`` /
``env`` directory in the project; the ``name:`` in ``environment.yml``; a
conda env named like the project folder; or a conda env whose prefix is
inside the project. Nothing is guessed into ``base`` — an undetectable env
is reported, never updated.

Stdlib only (Python 3.9+), so it runs from any interpreter on the machine.
The copy at ``~/.config/roadmodel/update_projects.py`` keeps itself current:
each run upgrades roadmodel in a venv of its own and hands over to the
updater that ships inside that release (see "Self-update" below).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Optional
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

COMMANDS = (
    "roadmap-project",
    "roadmap-phase",
    "roadmap-step",
    "roadmap-refresh",
    "roadmodel-upgrade",
    "roadmodel-recommend",
)
# Commands this updater once installed under a name it no longer uses: every run
# removes its own copies for every agent and leaves a user's same-name command alone.
RETIRED_COMMANDS = ("roadmodel-update",)  # renamed roadmodel-upgrade in 0.2.45
CONFIG_DIR = Path.home() / ".config" / "roadmodel"
DEFAULT_PROJECTS_FILE = CONFIG_DIR / "projects.txt"
CLAUDE_DIR = Path.home() / ".claude"
GEMINI_DIR = Path.home() / ".gemini"  # Gemini CLI: commands/<name>.toml -> /<name>
# Antigravity (the Gemini CLI's successor) shares ~/.gemini but uses its OWN
# layout underneath: a customization root at ~/.gemini/config holding
# skills/<name>/SKILL.md (each one also a first-class /<name> slash command)
# and mcp_config.json. The legacy commands/*.toml are invisible to it.
ANTIGRAVITY_STATE_DIR = GEMINI_DIR / "antigravity-cli"  # presence marks an `agy` install
ANTIGRAVITY_CONFIG_DIR = GEMINI_DIR / "config"
ANTIGRAVITY_SKILLS_DIR = ANTIGRAVITY_CONFIG_DIR / "skills"
ANTIGRAVITY_MCP = ANTIGRAVITY_CONFIG_DIR / "mcp_config.json"
# Antigravity keeps its own per-workspace trust list, separate from the legacy
# CLI's trustedFolders.json, in the CLI state dir.
ANTIGRAVITY_SETTINGS = ANTIGRAVITY_STATE_DIR / "settings.json"
CODEX_DIR = Path.home() / ".codex"  # presence marks a Codex install
AGENTS_SKILLS_DIR = (
    Path.home() / ".agents" / "skills"
)  # skills: <name>/SKILL.md (Codex $name, Cursor /name)
CODEX_LEGACY_SKILLS_DIR = CODEX_DIR / "skills"  # pre-.agents location; current builds read BOTH
CURSOR_DIR = Path.home() / ".cursor"  # Cursor reads ~/.agents/skills too; nothing else to install
OPENCODE_DIR = Path.home() / ".config" / "opencode"  # OpenCode: commands/<name>.md -> /<name>
CODEX_PROMPTS_DIR = CODEX_DIR / "prompts"  # Codex: prompts/<name>.md -> /prompts:<name>


def _vscode_user_dirs() -> list[Path]:
    """VS Code (and Insiders) user-data directories for this OS: they mark VS
    Code, and ``<user dir>/prompts/`` holds the prompt files roadmodel wrote
    before 0.2.105 (Copilot skills replace them; see port_copilot)."""
    if WINDOWS:
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        roots = [base / "Code", base / "Code - Insiders"]
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
        roots = [base / "Code", base / "Code - Insiders"]
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        roots = [base / "Code", base / "Code - Insiders"]
    return [r / "User" for r in roots if (r / "User").is_dir()]


AGENTS = ("claude", "gemini", "antigravity", "codex", "cursor", "opencode", "vscode")
SKILLS_CONSUMERS = ("codex", "cursor")  # both read ~/.agents/skills/<name>/SKILL.md
VENV_DIRS = (".venv", "venv", "env")
WINDOWS = os.name == "nt"
PIP_TIMEOUT = 900
KIT_TIMEOUT = 180
SUPPORT_MODULES = (
    "agent_context",
    "agent_rules",
    "upgrade_fleet",
    "worktree_memory",
    "updater_lock",
    "private_files",
)


def _development_root(here: Path) -> Optional[Path]:
    root = here.parent.parent
    return root if here.parent.name == "scripts" and (root / "pyproject.toml").is_file() else None


def _support_path(here: Path, name: str) -> Path:
    root = _development_root(here)
    if name == "private_files" and root is not None:
        return root / "src" / "roadmodel" / "private_files.py"
    return here.with_name(name + ".py")


def _data_source(here: Path, name: str) -> Path:
    root = _development_root(here)
    if root is not None:
        directory = "claude-commands" if name.removesuffix(".md") in COMMANDS else "templates"
        return root / "docs" / directory / name
    return here.parent / "data" / name


def _command_body(name: str) -> str:
    if name not in COMMANDS:
        raise ValueError("Unknown released command")
    body = _data_source(Path(__file__).resolve(), name + ".md").read_text(encoding="utf-8")
    if not body.strip():
        raise ValueError("Required released command is empty")
    return body


def _private_dir(path: Path) -> None:
    # Only caller-designated owned directories, never the entire user home.
    _support("private_files").private_directory(path)


def _support(name: str):
    """Load stdlib companions from the same release, never from the network."""
    if name not in SUPPORT_MODULES:
        raise ValueError("Unknown updater companion")
    path = _support_path(Path(__file__).resolve(), name)
    if not path.is_file():
        raise RuntimeError(f"Missing updater companion {path}; run a full roadmodel-upgrade first")
    spec = importlib.util.spec_from_file_location("roadmodel_updater_" + name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    # Read-only checks must not create __pycache__ in the installed launcher.
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)  # noqa: S102
    return module


def sync_shared_context(entries, agents=None, *, dry_run=False, check=False):
    """Live memory and instruction adapters; independent of project env health."""
    healthy = True
    try:
        context = _support("agent_context")
        rules = _support("agent_rules")
        lines, ok = rules.sync_global_rules(
            Path.home(), agents or detect_agents(), dry_run=dry_run, check=check
        )
        for line in lines:
            print(f"  {line}")
        healthy = healthy and ok
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"  Shared context FAILED: {exc}")
        healthy = False
    for entry in entries:
        try:
            context = _support("agent_context")
            lines, ok = context.sync_project(entry.path, dry_run=dry_run, check=check)
            for line in lines:
                print(f"  [{entry.name}] {line}")
            healthy = healthy and ok
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"  [{entry.name}] context: FAILED: {exc}")
            healthy = False
    return healthy


# --------------------------------------------------------------------------
# Project map (#1801). An operator can keep a map of their projects as a
# global Claude rule, which every agent reads (the others through the
# shared-context adapter). Its list and paths copy what this machine's
# inventory already knows, so they drift. roadmodel fills only the block
# between two markers the operator placed, with this machine's own projects:
# name, path, default branch and roadmap folders. What each project owns and
# who reads it stays hand-written; the drift check compares the two and
# edits nothing. No file, or no markers: nothing is written or reported.
# --------------------------------------------------------------------------

PROJECT_MAP = CLAUDE_DIR / "rules" / "projects.md"
MAP_START = "<!-- roadmodel:project-map:start -->"
MAP_END = "<!-- roadmodel:project-map:end -->"
MAP_OWNED_SECTION = "## What each project owns and who reads it"
_MAP_ROADMAP_DIRS = ("docs/roadmap/", "private/")  # the markers discovery uses
_MAP_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def project_map_rows(entries: list[Entry]) -> list[tuple[str, str, str, str]]:
    """(project, path, default branch, roadmaps) per inventory entry, sorted by
    name. The path is resolved, as `--project-inventory` prints it."""
    rows = []
    for entry in entries:
        path = entry.path.resolve()
        branch = None
        if path.is_dir():
            try:
                branch = default_branch(path)
            except (OSError, subprocess.SubprocessError):
                branch = None
        roadmaps = ", ".join(d for d in _MAP_ROADMAP_DIRS if (path / d / "ROADMAP.md").is_file())
        rows.append((path.name, str(path), branch or "—", roadmaps or "—"))
    return sorted(rows, key=lambda row: (row[0].casefold(), row[1]))


def render_project_map(rows: list[tuple[str, str, str, str]], newline: str = "\n") -> str:
    """The generated block, markers included, with no newline after the end marker."""

    def cell(text: str) -> str:
        return text.replace("|", "\\|")

    return newline.join(
        [
            MAP_START,
            "## Projects on this machine",
            "",
            "Generated by roadmodel-upgrade from this machine's project inventory."
            " Edits inside this block are replaced on the next run.",
            "",
            "| Project | Path | Default branch | Roadmaps |",
            "|---|---|---|---|",
            *("| " + " | ".join(cell(c) for c in row) + " |" for row in rows),
            MAP_END,
        ]
    )


def project_map_entries(text: str) -> Optional[list[str]]:
    """The project names of the hand-written entries: the first word of each
    `### ` heading under "What each project owns and who reads it", outside
    the generated block and fenced code. None when there is no such section.
    Entries under "Other machines" (or any other section) are not read."""
    names: list[str] = []
    found = False
    section = ""
    fence = ""
    in_block = False
    owned = MAP_OWNED_SECTION.casefold()
    for line in text.splitlines():
        if MAP_START in line:
            in_block = MAP_END not in line[line.index(MAP_START) :]
            section = ""
            continue
        if in_block:
            in_block = MAP_END not in line
            continue
        match = _MAP_FENCE_RE.match(line)
        if match:
            mark = match.group(1)
            if not fence:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = ""
            continue
        if fence:
            continue
        if line.startswith("# ") or line.startswith("## "):
            section = line.rstrip().casefold()
            found = found or section == owned
        elif line.startswith("### ") and section == owned:
            words = line[4:].split()
            name = words[0].strip("`*:") if words else ""
            if name:
                names.append(name)
    return names if found else None


def project_map_drift(
    rows: list[tuple[str, str, str, str]], hand: Optional[list[str]]
) -> list[str]:
    """Report lines comparing the inventory with the hand-written entries."""
    if hand is None:
        return [f'project map: no "{MAP_OWNED_SECTION}" section; drift check skipped']
    inventory: dict[str, list[str]] = {}
    for row in rows:
        inventory.setdefault(row[0].casefold(), []).append(row[0])
    written = {name.casefold(): name for name in reversed(hand)}
    lines = []
    for key, names in sorted(inventory.items()):
        if len(names) > 1:
            lines.append(
                f"project map: {names[0]} names {len(names)} projects on this machine (ambiguous)"
            )
        if key not in written:
            lines.append(f"project map: {names[0]} has no hand-written entry")
    for key, name in sorted(written.items()):
        if key not in inventory:
            lines.append(
                f"project map: {name} is not in this machine's inventory (moved or unregistered?)"
            )
    return lines


def sync_project_map(
    projects_file: Path, *, dry_run: bool = False, check: bool = False
) -> tuple[list[str], bool]:
    """Fill the generated block of the project map, then report drift.

    Opt-in by markers: only a file that already holds exactly one start/end
    pair is written, and only between them. `check` and `dry_run` never
    write; check counts a stale block as drift. Hand-written entries are
    compared and reported, never edited, and never fail the run."""
    path = PROJECT_MAP
    try:
        if not path.is_file():
            return [], True
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"project map: FAILED to read {path}: {exc}"], False
    starts, ends = text.count(MAP_START), text.count(MAP_END)
    if not starts and not ends:
        return [], True
    if starts != 1 or ends != 1 or text.index(MAP_START) > text.index(MAP_END):
        return [
            f"project map: SKIPPED (damaged or duplicate markers; {path} left untouched)"
        ], False
    try:
        rows = project_map_rows(project_entries(projects_file))
    except SystemExit as exc:  # read_registry and the roots scan report this way
        return [f"project map: SKIPPED (cannot read this machine's inventory: {exc})"], False
    newline = "\r\n" if "\r\n" in text else "\n"
    begin, end = text.index(MAP_START), text.index(MAP_END) + len(MAP_END)
    updated = text[:begin] + render_project_map(rows, newline) + text[end:]
    count = f"{len(rows)} project{'' if len(rows) == 1 else 's'}"
    healthy = True
    if updated == text:
        report = [f"project map: current ({count}; {path})"]
    elif check:
        report = [f"project map: DRIFT (generated block out of date; {path})"]
        healthy = False
    elif dry_run:
        report = [f"project map: would update the generated block ({count}; {path})"]
    else:
        try:
            private = _support("private_files")

            def unchanged_since_read() -> None:
                if private.read_private_output(path) != raw:
                    raise ValueError("it changed while being updated")

            private.atomic_private_write(
                path, updated.encode("utf-8"), before_replace=unchanged_since_read
            )
            report = [f"project map: updated the generated block ({count}; {path})"]
        except (OSError, RuntimeError, ValueError) as exc:
            report = [f"project map: FAILED ({path} left untouched): {exc}"]
            healthy = False
    return report + project_map_drift(rows, project_map_entries(updated)), healthy


def _print_project_map(projects_file: Path, *, dry_run: bool, check: bool = False) -> bool:
    lines, ok = sync_project_map(projects_file, dry_run=dry_run, check=check)
    for line in lines:
        print(f"  {line}")
    return ok


def upgrade_peers(args):
    if args.local_only:
        return True
    try:
        lines, ok = _support("upgrade_fleet").run_fleet(
            CONFIG_DIR / "fleet.json",
            dry_run=args.dry_run,
            sync_only=args.sync_only,
            check=args.check,
            keep_pins=getattr(args, "keep_pins", False),
        )
        for line in lines:
            print(f"  {line}")
        return ok
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"  Fleet FAILED: {exc}")
        return False


def refresh_peer_roadmaps(
    *, on_demand: bool, unattended: bool, jobs: int, dry_run: bool
) -> tuple[list[str], bool]:
    """Refresh the roadmaps of every fleet peer's projects from clones on this
    machine, under the same rules as this machine's own projects.

    A peer's checkout decides what is in flight there, so each peer reports
    its own plan (`--refresh-plan`, over SSH) the first time one of its
    projects is due. Open PRs are checked here, where gh is signed in, and
    the clone comes from the project's remote. A peer whose roadmaps are
    git-excluded is skipped: they can only be edited on that machine."""
    try:
        fleet = _support("upgrade_fleet")
        peers = fleet.load_peers(CONFIG_DIR / "fleet.json")
    except (OSError, RuntimeError, ValueError) as exc:
        return [f"FAILED: {exc}"], True
    lines: list[str] = []
    attention = False
    for peer in peers:
        reports: dict[str, dict] = {}
        failure: list[str] = []
        paths = peer.projects
        if peer.use_registry:
            if dry_run:
                lines.append(f"{peer.name}: project inventory comes from the peer's updater")
                continue
            try:
                paths = fleet.project_inventory(peer)
            except ValueError as exc:
                lines.append(f"{peer.name}: FAILED (could not read its project inventory: {exc})")
                attention = True
                continue
            if not paths:
                lines.append(f"{peer.name}: no active projects found")
                continue
            peer = replace(peer, projects=paths, use_registry=False)

        def planner(entry: Entry, peer=peer, reports=reports, failure=failure) -> RefreshPlan:
            if not reports and not failure:
                try:
                    for report in fleet.refresh_plan(peer):
                        reports[Entry(Path(report["path"]), peer=peer.name).key] = report
                except ValueError as exc:
                    failure.append(str(exc))
            if failure:
                return RefreshPlan(entry, "skip", f"no refresh plan from {peer.name}: {failure[0]}")
            report = reports.get(entry.key)
            if report is None:
                return RefreshPlan(entry, "skip", f"{peer.name} did not report it")
            return peer_refresh_plan(entry, report)

        if dry_run:
            # A dry run opens no SSH, so it cannot see the peer's checkouts.
            lines.append(
                f"{peer.name}: {len(peer.projects)} project(s), planned by the peer on a real run"
            )
            continue
        peer_lines, peer_attention = refresh_roadmaps(
            [Entry(Path(p), peer=peer.name) for p in paths],
            on_demand=on_demand,
            unattended=unattended,
            jobs=jobs,
            dry_run=False,
            planner=planner,
        )
        lines.append(f"{peer.name}:")
        lines += [f"  {line}" for line in peer_lines]
        attention = attention or peer_attention
    return lines, attention


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------


@dataclass
class Entry:
    path: Path
    override: Optional[str] = None  # "conda:<name>" | "venv:<dir>"
    # A fleet peer's project: its path is on that machine, not this one.
    peer: Optional[str] = None

    @property
    def name(self) -> str:
        # PureWindowsPath splits on / and \, so a Windows peer's path names too.
        return PureWindowsPath(str(self.path)).name if self.peer else self.path.name

    @property
    def key(self) -> str:
        """Its key in the refresh state: unique across this machine and peers."""
        return f"{self.peer}:{self.path}" if self.peer else str(self.path)

    @property
    def slug(self) -> str:
        """Its name in refresh clones and logs."""
        return f"{self.peer}-{self.name}" if self.peer else self.name


def parse_registry_line(line: str) -> Optional[Entry]:
    """``path`` or ``path | conda:name`` / ``path | venv:dir``; ``#`` comments."""
    text = line.split("#", 1)[0].strip()
    if not text:
        return None
    path_part, _, override_part = text.partition("|")
    path = Path(path_part.strip()).expanduser()
    override = override_part.strip() or None
    if override and not re.fullmatch(r"(conda|venv):\S.*", override):
        raise ValueError(f"bad environment override {override!r} (use conda:<name> or venv:<dir>)")
    return Entry(path=path, override=override)


def read_registry(file: Path) -> list[Entry]:
    if not file.exists():
        return []
    entries: list[Entry] = []
    for n, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        try:
            entry = parse_registry_line(line)
        except ValueError as exc:
            raise SystemExit(f"{file}:{n}: {exc}") from None
        if entry:
            entries.append(entry)
    return entries


def project_entries(file: Path) -> list[Entry]:
    """Find primary roadmodel checkouts under the opted-in roots.

    The registry still supplies environment overrides and explicit projects
    outside those roots. Each scan is read-only and reports unavailable roots.
    """
    import stat

    entries = read_registry(file)
    roots_file = file.with_suffix(".roots")
    if not roots_file.is_file():
        return entries
    roots = set()
    for number, line in enumerate(roots_file.read_text(encoding="utf-8").splitlines(), 1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        root = Path(value).expanduser()
        if not root.is_absolute() or not root.is_dir():
            raise SystemExit(
                f"{roots_file}:{number}: project root must be an existing absolute directory"
            )
        roots.add(root.resolve())
    listed = {entry.path.resolve(): entry for entry in entries}
    selected = {path: entry for path, entry in listed.items() if path.parent not in roots}
    for root in sorted(roots):
        for child in sorted(root.iterdir()):
            if child.name.startswith("."):
                continue
            try:
                info = child.lstat()
            except FileNotFoundError:
                continue
            if child.is_symlink() or (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                continue
            if (child / ".git" / "HEAD").is_file() and any(
                (child / marker).is_file()
                for marker in ("docs/roadmap/ROADMAP.md", "private/ROADMAP.md")
            ):
                selected[child] = listed.get(child, Entry(child))
    return list(selected.values())


def add_to_registry(file: Path, paths: list[str]) -> list[Path]:
    """Append absolute paths not already registered. Returns what was added."""
    known = {e.path.resolve() for e in read_registry(file)}
    added: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if not path.is_dir():
            raise SystemExit("--add: not a directory")
        if path not in known:
            known.add(path)
            added.append(path)
    existing = file.read_bytes() if file.exists() else b""
    suffix = ("\n".join(map(str, added)) + "\n").encode() if added else b""
    if suffix and existing and not existing.endswith(b"\n"):
        existing += b"\n"
    if file.parent == CONFIG_DIR:
        _private_dir(CONFIG_DIR)
    _replace_bytes(file, existing + suffix)
    return added


# --------------------------------------------------------------------------
# Environment detection
# --------------------------------------------------------------------------


def _python_path(prefix: Path) -> Optional[Path]:
    """The interpreter inside an env prefix, or None.

    Windows: venvs put it at ``Scripts\\python.exe``; conda envs at the prefix
    root (``python.exe``). POSIX: ``bin/python`` (``bin/python3`` on a few
    conda builds).
    """
    rels = ("Scripts/python.exe", "python.exe") if WINDOWS else ("bin/python", "bin/python3")
    for rel in rels:
        candidate = prefix / rel
        if candidate.exists():
            return candidate
    return None


@dataclass
class Env:
    kind: str  # "venv" | "conda"
    label: str  # dir name or conda env name
    prefix: Path

    @property
    def python(self) -> Path:
        found = _python_path(self.prefix)
        return found if found else self.prefix / ("python.exe" if WINDOWS else "bin/python")


def _python_in(prefix: Path) -> bool:
    return _python_path(prefix) is not None


def _conda_exe() -> Optional[str]:
    exe = os.environ.get("CONDA_EXE") or shutil.which("conda")
    if exe:
        return exe
    home = Path.home()
    candidates = [
        home / "miniconda3" / ("Scripts/conda.exe" if WINDOWS else "bin/conda"),
        home / "anaconda3" / ("Scripts/conda.exe" if WINDOWS else "bin/conda"),
        home / "miniforge3" / ("Scripts/conda.exe" if WINDOWS else "bin/conda"),
    ]
    if sys.platform == "darwin":
        # Homebrew casks (Apple Silicon under /opt/homebrew, Intel under /usr/local)
        # and the pkg installers' /opt locations.
        for brew in ("/opt/homebrew/Caskroom", "/usr/local/Caskroom"):
            for cask in ("miniconda", "miniforge", "anaconda", "mambaforge"):
                candidates.append(Path(brew) / cask / "base" / "bin" / "conda")
        candidates += [
            Path("/opt/miniconda3/bin/conda"),
            Path("/opt/anaconda3/bin/conda"),
            Path("/opt/homebrew/anaconda3/bin/conda"),
        ]
    if WINDOWS:
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        candidates += [
            local / "miniconda3" / "Scripts/conda.exe",
            local / "anaconda3" / "Scripts/conda.exe",
            Path("C:/ProgramData/miniconda3/Scripts/conda.exe"),
            Path("C:/ProgramData/anaconda3/Scripts/conda.exe"),
        ]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


_CONDA_ENVS: Optional[dict[str, Path]] = None


def conda_envs() -> dict[str, Path]:
    """name -> prefix for every conda env on the machine ({} without conda)."""
    global _CONDA_ENVS
    if _CONDA_ENVS is not None:
        return _CONDA_ENVS
    envs: dict[str, Path] = {}
    exe = _conda_exe()
    if exe:
        try:
            out = subprocess.run(  # noqa: S603 — fixed argv, no shell
                [exe, "env", "list", "--json"],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout
            for prefix in json.loads(out).get("envs", []):
                p = Path(prefix)
                envs[p.name] = p
            # The root prefix is listed by its install-dir name; expose "base" too.
            root = json.loads(out).get("envs", [None])[0]
            if root:
                envs.setdefault("base", Path(root))
        except (subprocess.SubprocessError, OSError, ValueError):
            envs = {}
    _CONDA_ENVS = envs
    return envs


def _environment_yml_name(project: Path) -> Optional[str]:
    for fname in ("environment.yml", "environment.yaml"):
        f = project / fname
        if f.exists():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                m = re.match(r"^\s*name\s*:\s*['\"]?([^'\"#\s]+)", line)
                if m:
                    return m.group(1)
    return None


def resolve_env(entry: Entry) -> tuple[Optional[Env], str]:
    """Return (env, note). env is None when nothing trustworthy was found."""
    project = entry.path
    if not project.is_dir():
        return None, "project directory does not exist"

    if entry.override:
        kind, _, value = entry.override.partition(":")
        if kind == "venv":
            venv_prefix = (project / value) if not Path(value).is_absolute() else Path(value)
            if _python_in(venv_prefix):
                return Env("venv", value, venv_prefix), "override"
            return None, f"override venv:{value} has no python"
        conda_prefix = conda_envs().get(value)
        if conda_prefix and _python_in(conda_prefix):
            return Env("conda", value, conda_prefix), "override"
        return None, f"override conda:{value} not found (conda env list)"

    for d in VENV_DIRS:
        prefix = project / d
        if _python_in(prefix):
            return Env("venv", d, prefix), "found venv dir"

    yml = _environment_yml_name(project)
    if yml:
        yml_prefix = conda_envs().get(yml)
        if yml_prefix and _python_in(yml_prefix):
            return Env("conda", yml, yml_prefix), "environment.yml name"
        return None, f"environment.yml names conda env {yml!r} but it is not created"

    envs = conda_envs()
    named = envs.get(project.name)
    if named and _python_in(named):
        return Env("conda", project.name, named), "conda env named like the folder"

    for name, prefix in envs.items():
        try:
            prefix.resolve().relative_to(project.resolve())
        except ValueError:
            continue
        if _python_in(prefix):
            return Env("conda", name, prefix), "conda env inside the project"

    return None, "no env found (add `| conda:<name>` or `| venv:<dir>` to projects.txt)"


# --------------------------------------------------------------------------
# Work
# --------------------------------------------------------------------------


@dataclass
class Result:
    entry: Entry
    env: Optional[Env]
    note: str
    before: str = "-"
    after: str = "-"
    kit: str = "-"
    ok: bool = False
    error: str = ""
    log: list[str] = field(default_factory=list)


def _run(
    argv: list[str], timeout: int, cwd: Optional[Path] = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 — argv built from detected interpreter paths, no shell
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        env={**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONIOENCODING": "utf-8"},
    )


def installed_version(python: Path) -> str:
    try:
        cp = _run(
            [
                str(python),
                "-I",
                "-X",
                "utf8",
                "-c",
                "import roadmodel, sys; sys.stdout.write(roadmodel.__version__)",
            ],
            timeout=60,
        )
    except (subprocess.SubprocessError, OSError):
        return "-"
    return cp.stdout.strip() if cp.returncode == 0 and cp.stdout.strip() else "-"


def _tail(text: str, n: int = 6) -> str:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return "\n".join(lines[-n:])


def _pip_upgrade(python: Path, spec: str = "roadmodel") -> list[str]:
    # --no-cache-dir: pip's HTTP cache can serve an index page fetched before
    # a release existed, so a run minutes after publishing reported
    # "0.2.37 -> 0.2.37 ok" (2026-09-23) and the new version waited a day.
    return [
        str(python),
        "-I",
        "-X",
        "utf8",
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--no-cache-dir",
        "--quiet",
        spec,
    ]


def update_project(entry: Entry, *, kit: bool, init_kit: bool, dry_run: bool) -> Result:
    env, note = resolve_env(entry)
    res = Result(entry=entry, env=env, note=note)
    if env is None:
        res.error = note
        return res
    if dry_run:
        res.ok = True
        return res

    res.before = installed_version(env.python)
    try:
        cp = _run(_pip_upgrade(env.python), timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        res.error = f"pip install timed out after {PIP_TIMEOUT}s"
        return res
    except OSError as exc:
        res.error = f"could not run {env.python}: {exc}"
        return res
    if cp.returncode != 0:
        res.error = "pip install failed:\n" + _tail(cp.stderr or cp.stdout)
        return res
    res.after = installed_version(env.python)
    if res.after == "-":
        res.error = "pip reported success but `import roadmodel` fails in that env"
        return res

    planning = entry.path / "planning"
    if kit and (planning.is_dir() or init_kit):
        try:
            cp = _run(
                [
                    str(env.python),
                    "-I",
                    "-X",
                    "utf8",
                    "-m",
                    "roadmodel",
                    "export-kit",
                    str(entry.path),
                    "--force",
                ],
                timeout=KIT_TIMEOUT,
                cwd=entry.path,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            res.kit = "FAILED"
            res.error = f"export-kit: {exc}"
            return res
        if cp.returncode != 0:
            res.kit = "FAILED"
            res.error = "export-kit failed:\n" + _tail(cp.stderr or cp.stdout)
            return res
        res.kit = "refreshed"
    elif kit:
        res.kit = "none"  # project has no planning/ — nothing to refresh
    else:
        res.kit = "skipped"

    res.ok = True
    return res


def projects_by_env(entries: list[Entry]) -> list[list[Entry]]:
    """Projects grouped by the environment they share, in registry order.

    Two pips must not write one environment at once: projects registered to one
    venv were upgraded side by side, and whichever pip came second failed and
    left its project on the old kit (2026-12-15 and 12-16).
    """
    groups: dict[str, list[Entry]] = {}
    for entry in entries:
        env, _ = resolve_env(entry)
        if env is None:
            key = f"no env: {entry.path}"
        else:
            try:
                key = os.path.normcase(os.path.realpath(env.prefix))
            except OSError:  # Windows refuses some junctions (WinError 448)
                key = os.path.normcase(os.path.abspath(env.prefix))
        groups.setdefault(key, []).append(entry)
    return list(groups.values())


# --------------------------------------------------------------------------
# The MCP server's own environment
#
# `roadmodel setup-mcp` registers the server from whichever env it ran in, and
# one user-scope server serves every project, so that env is usually none of
# the registered projects'. Nothing upgraded it: the Mac's sat on 0.2.36 for
# 28 releases (found 2026-10-02) and served a stale catalog to every session.
# Each run now finds the interpreter behind Claude Code's registration and
# upgrades roadmodel[mcp] there too.
# --------------------------------------------------------------------------

MCP_SPEC = "roadmodel[mcp]"
_MCP_SCRIPT_NAMES = {"roadmodel-mcp", "roadmodel-mcp.exe"}
_PYTHON_NAME = re.compile(r"python(\d+(\.\d+)?)?(\.exe)?", re.IGNORECASE)
# A console-script path inside a launcher (`exec "$HOME/.venvs/x/bin/roadmodel-mcp"`).
_LAUNCHER_TARGET = re.compile(r"""[^\s"'`;|&()]*roadmodel-mcp(?:\.exe)?(?![\w.-])""")


def _expand_home(token: str) -> Path:
    home = str(Path.home())
    for prefix in ("${HOME}", "$HOME", "%USERPROFILE%", "~"):
        if token.startswith(prefix):
            return Path(home + token[len(prefix) :])
    return Path(token)


_PIP_SH_EXEC = re.compile(r"""^'''exec' "?([^"\n]+?)"? "\$0" "\$@"$""", re.M)


def _shebang_python(script: Path) -> Optional[Path]:
    """The interpreter a POSIX console script names on its ``#!`` line.

    A shared ``bin`` (Homebrew's, /usr/local's) holds scripts for several
    Pythons, so the script's folder does not say which one runs it: the Mac's
    ``/opt/homebrew/bin/roadmodel-mcp`` runs python@3.11, while
    ``/opt/homebrew/bin/python3`` is 3.15, and every daily run from
    2026-12-02 tried to upgrade the wrong one. pip writes a ``/bin/sh``
    trampoline when the path has spaces or is long, and a Windows ``.exe``
    launcher has no leading ``#!``: those fall back to the folder.
    """
    try:
        with script.open("rb") as fh:
            head = fh.read(1024).decode("utf-8", errors="replace")
    except OSError:
        return None
    if not head.startswith("#!"):
        return None
    first = head[2:].splitlines()[0].strip()
    trampoline = _PIP_SH_EXEC.search(head) if first == "/bin/sh" else None
    named = trampoline.group(1) if trampoline else (first.split() or [""])[0]
    candidate = Path(named)
    if candidate.is_absolute() and _PYTHON_NAME.fullmatch(candidate.name) and candidate.is_file():
        return candidate
    return None


def mcp_server_python(argv: Optional[list[str]]) -> Optional[Path]:
    """The interpreter whose roadmodel serves the MCP registration ``argv``.

    Three shapes are recognised: the ``roadmodel-mcp`` console script itself
    (what ``setup-mcp`` registers), an interpreter running the module, and a
    launcher script that execs the console script (to inject provider keys
    first). A console script's ``#!`` line names its interpreter; without
    one, the env around the script's folder does. None when the interpreter
    cannot be placed — nothing is guessed.
    """
    if not argv:
        return None
    found = shutil.which(argv[0]) if not Path(argv[0]).expanduser().is_absolute() else None
    command = Path(found) if found else Path(argv[0]).expanduser()
    if not command.is_file():
        return None
    if _PYTHON_NAME.fullmatch(command.name):
        return command
    if command.name.lower() in _MCP_SCRIPT_NAMES:
        script: Optional[Path] = command
    else:
        try:
            text = command.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        targets = (_expand_home(m.group(0)) for m in _LAUNCHER_TARGET.finditer(text))
        script = next((p for p in targets if p.is_absolute() and p.is_file()), None)
    if script is None:
        return None
    return _shebang_python(script) or _python_path(script.parent.parent)


_EDITABLE_SOURCE = (
    "import json, sys\n"
    "from importlib.metadata import distribution\n"
    "from urllib.parse import urlparse\n"
    "from urllib.request import url2pathname\n"
    "u = json.loads(distribution('roadmodel').read_text('direct_url.json') or '{}')\n"
    "if u.get('dir_info', {}).get('editable'):\n"
    "    sys.stdout.write(url2pathname(urlparse(u.get('url', '')).path))\n"
)


def editable_source(python: Path) -> Optional[str]:
    """The checkout an editable roadmodel install in ``python``'s env serves
    from, or None when the install is an ordinary one (or none)."""
    try:
        cp = _run([str(python), "-I", "-X", "utf8", "-c", _EDITABLE_SOURCE], timeout=60)
    except (subprocess.SubprocessError, OSError):
        return None
    return (cp.stdout.strip() or None) if cp.returncode == 0 else None


def update_mcp_env(argv: Optional[list[str]], *, dry_run: bool) -> tuple[str, bool]:
    """Upgrade roadmodel[mcp] in the env behind the MCP registration ``argv``.

    Returns the line to print and whether the env is current (False means the
    run needs attention).
    """
    if argv is None:
        return "no roadmodel MCP registration in Claude Code; nothing to upgrade", True
    python = mcp_server_python(argv)
    if python is None:
        return (
            f"could not find the interpreter behind {argv[0]}; upgrade {MCP_SPEC} "
            "in the env that serves it by hand",
            False,
        )
    # An editable install serves its checkout's code, which the checkout
    # sync keeps at main; pip would replace it with the published wheel.
    source = editable_source(python)
    if source:
        return (
            f"{installed_version(python)}, an editable install of {source} "
            f"({python}); it follows that checkout, so pip leaves it alone",
            True,
        )
    if dry_run:
        return f"plan: upgrade {MCP_SPEC} with {python}", True
    before = installed_version(python)
    try:
        cp = _run(_pip_upgrade(python, MCP_SPEC), timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"pip install timed out after {PIP_TIMEOUT}s ({python})", False
    except OSError as exc:
        return f"could not run {python}: {exc}", False
    if cp.returncode != 0:
        return f"pip install failed ({python}):\n" + _tail(cp.stderr or cp.stdout), False
    after = installed_version(python)
    if after == "-":
        return f"pip reported success but `import roadmodel` fails ({python})", False
    note = " (restart agent sessions to load it)" if after != before else ""
    return f"{before} -> {after} with {python}{note}", True


_PIPX_ROW = re.compile(r"^roadmodel\s+v?(\S+)", re.M)


def _tool_version(argv: list[str]) -> str | None:
    """roadmodel's version in a tool manager's listing, or None when that
    manager does not hold it."""
    try:
        cp = _run(argv, timeout=PIP_TIMEOUT)
    except (subprocess.SubprocessError, OSError):
        return None
    m = _PIPX_ROW.search(cp.stdout or "") if cp.returncode == 0 else None
    return m.group(1) if m else None


def update_path_tool(*, dry_run: bool) -> tuple[str, bool]:
    """Upgrade the `roadmodel` on PATH when pipx or uv installed it as a
    tool. Agent sessions call that one (`roadmodel ladder`, `roadmodel
    backup`), and neither a project env nor the MCP env reaches it: a pipx
    install sat at 0.2.83 while the fleet ran 0.2.85, so roadmap writers on
    that machine fell back to the selector's letters (2026-10-14).

    Returns the line to print and whether it is current."""
    lines: list[str] = []
    ok = True
    managers = (
        ("pipx", ["pipx", "list", "--short"], ["pipx", "upgrade", "roadmodel"]),
        ("uv", ["uv", "tool", "list"], ["uv", "tool", "upgrade", "roadmodel"]),
    )
    for name, listing, upgrade in managers:
        exe = shutil.which(name)
        if exe is None:
            continue
        before = _tool_version([exe, *listing[1:]])
        if before is None:
            continue
        if dry_run:
            lines.append(f"plan: {' '.join(upgrade)} (now {before})")
            continue
        try:
            cp = _run([exe, *upgrade[1:]], timeout=PIP_TIMEOUT)
        except (subprocess.SubprocessError, OSError) as exc:
            lines.append(f"{name}: could not upgrade roadmodel: {exc}")
            ok = False
            continue
        if cp.returncode != 0:
            lines.append(f"{name} upgrade failed:\n" + _tail(cp.stderr or cp.stdout))
            ok = False
            continue
        after = _tool_version([exe, *listing[1:]]) or "-"
        lines.append(f"{name} {before} -> {after}")
    if not lines:
        return "not a pipx or uv tool install; nothing to upgrade", True
    return "; ".join(lines), ok


# --------------------------------------------------------------------------
# Claude Code commands (user scope, per machine)
# --------------------------------------------------------------------------


def _split_frontmatter(body: str) -> tuple[str, str]:
    """(description, markdown body) of a docs/claude-commands/*.md file."""
    description = ""
    text = body
    if body.startswith("---\n"):
        head, _, text = body[4:].partition("\n---\n")
        for line in head.splitlines():
            if line.startswith("description:"):
                description = line.partition(":")[2].strip()
    return description, text.lstrip("\n")


TOML_LITERAL_FENCE = "'" * 3


def port_gemini(name: str, body: str) -> str:
    """Gemini CLI custom command (TOML). ``$ARGUMENTS`` becomes ``{{args}}``;
    the prompt is a literal multi-line string so backslashes survive."""
    description, text = _split_frontmatter(body)
    text = text.replace("$ARGUMENTS", "{{args}}")
    for token in ("!{", "@{", TOML_LITERAL_FENCE):
        if token in text:  # shell/file injection syntax, or would end the literal string
            raise ValueError(f"{name}: prompt contains {token!r}, which Gemini CLI would interpret")
    desc = description.replace("\\", "\\\\").replace('"', '\\"')
    return (
        f'description = "{desc}"\n'
        f"prompt = {TOML_LITERAL_FENCE}\n{text.rstrip()}\n{TOML_LITERAL_FENCE}\n"
    )


def port_antigravity(name: str, body: str) -> str:
    """Antigravity skill (``~/.gemini/config/skills/<name>/SKILL.md``). Skills
    there are both model-invocable AND first-class slash commands, so the
    operator types the same ``/roadmap-phase 1`` as in Claude Code — but there
    is nothing that expands a placeholder: the arguments arrive as message
    text.

    ``$ARGUMENTS`` therefore becomes a visible ``<arguments>`` slot rather than
    a prose substitution, which a mid-sentence placeholder needs: "Write the
    Phase <arguments> roadmap" reads as a template, where "Write the Phase the
    text after the command roadmap" reads as a typo. The appended note says
    what fills the slot."""
    description, text = _split_frontmatter(body)
    has_args = "$ARGUMENTS" in text
    text = text.replace('"$ARGUMENTS"', "<arguments>").replace("$ARGUMENTS", "<arguments>")
    if has_args:
        text = text.rstrip() + (
            f"\n\n`<arguments>` above is the text typed after `/{name}`, every line of "
            f"it. If this request already carries it, use that verbatim and do not ask "
            f"for it again."
        )
    desc = description.replace('"', "'")
    return f'---\nname: {name}\ndescription: "{desc}"\n---\n{text.rstrip()}\n'


def port_codex(name: str, body: str) -> str:
    """Codex skill (SKILL.md). Skills take no placeholders: the text after
    ``$name`` reaches the model as context, so say so where the Claude Code
    version reads ``$ARGUMENTS``."""
    description, text = _split_frontmatter(body)
    text = text.replace('"$ARGUMENTS"', "the text after the skill mention").replace(
        "$ARGUMENTS", "the text after the skill mention"
    )
    desc = description.replace('"', "'").replace("usage: /", "usage: $")  # skills are $-invoked
    return f'---\nname: {name}\ndescription: "{desc}"\n---\n{text.rstrip()}\n'


def _is_our_skill(text: str, name: str) -> bool:
    """True for a SKILL.md this updater generated (any version) for ``name``."""
    head = text[:400]
    return head.startswith(f"---\nname: {name}\n") and "(usage: $" in head


def _install(target: Path, content: str, dry_run: bool) -> str:
    if target.exists() and target.read_text(encoding="utf-8") == content:
        return "unchanged"
    state = "updated" if target.exists() else "installed"
    if not dry_run:
        _replace_bytes(target, content.encode("utf-8"))
    return state


def port_opencode(name: str, body: str) -> str:
    """OpenCode custom command (Markdown + frontmatter, ``$ARGUMENTS`` as-is).
    Refuses OpenCode's shell-injection (!`cmd`) and file-inclusion (@path)
    syntaxes, which the Claude Code sources never use."""
    description, text = _split_frontmatter(body)
    for token in ("!`", "@"):
        if token in text:
            raise ValueError(f"{name}: prompt contains {token!r}, which OpenCode would interpret")
    desc = description.replace('"', "'")
    return f'---\ndescription: "{desc}"\n---\n{text.rstrip()}\n'


def port_codex_prompt(name: str, body: str) -> str:
    """Codex custom prompt (``~/.codex/prompts/<name>.md``), invoked
    ``/prompts:<name> <args>``. Keeps ``$ARGUMENTS`` — Codex expands it, and
    ``$1``..``$9`` besides — so the same typed arguments reach the same place
    as in Claude Code."""
    description, text = _split_frontmatter(body)
    desc = description.replace('"', "'")
    hint = 'argument-hint: "[arguments]"\n' if "$ARGUMENTS" in text else ""
    return f'---\ndescription: "{desc}"\n{hint}---\n{text.rstrip()}\n'


# GitHub Copilot: VS Code's Copilot sessions and the Copilot CLI read personal
# skills from skills/<name>/SKILL.md under $COPILOT_HOME (default ~/.copilot).
# Copilot sessions do not load prompt files (.prompt.md), which is why VS Code
# offers to convert the ones roadmodel used to write (2026-10-29).
COPILOT_DIR = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
COPILOT_SKILLS_DIR = COPILOT_DIR / "skills"
_USAGE_RE = re.compile(r"\(usage: /(?P<name>[a-z0-9-]+)\s*(?P<args>.*)\)\s*$")


def port_copilot(name: str, body: str) -> str:
    """GitHub Copilot skill (``COPILOT_SKILLS_DIR/<name>/SKILL.md``), invoked
    ``/<name> <args>`` in VS Code's chat (Copilot and Local sessions) and the
    Copilot CLI.

    Skills take no placeholders: the text typed after ``/<name>`` reaches the
    model as context. So ``$ARGUMENTS`` becomes ARGUMENTS, defined in one line
    at the top, and ``argument-hint`` shows the usage in the input box.
    ``disable-model-invocation: true`` keeps them manual: they branch, open
    PRs and merge, so they run only when the operator types them."""
    description, text = _split_frontmatter(body)
    has_args = "$ARGUMENTS" in text
    text = text.replace('"$ARGUMENTS"', "ARGUMENTS").replace("$ARGUMENTS", "ARGUMENTS")
    desc = description.replace('"', "'")
    head = [f"name: {name}", f'description: "{desc}"']
    usage = _USAGE_RE.search(description)
    if has_args and usage and usage.group("args").strip():
        hint = usage.group("args").strip().replace('"', "'")
        head.append(f'argument-hint: "{hint}"')
    head.append("disable-model-invocation: true")
    preamble = (
        f"ARGUMENTS below means the text typed after `/{name}` in the request "
        "that invoked this skill; it is empty when nothing was typed.\n\n"
        if has_args
        else ""
    )
    return "---\n" + "\n".join(head) + "\n---\n" + preamble + text.lstrip("\n").rstrip() + "\n"


def _is_our_prompt(text: str, name: str) -> bool:
    """True for a VS Code prompt file roadmodel wrote for ``name`` (0.2.4x to
    0.2.104): every version opened with the same header."""
    return text.startswith(f"---\nname: {name}\ndescription: ") and (
        "\nagent: agent\n---\n" in text[:1500]
    )


def detect_agents() -> list[str]:
    """Agents present on this machine. Claude Code is assumed (this script
    ships with its commands); the others only if their config dir exists."""
    found = ["claude"]
    # ~/.gemini alone no longer implies the legacy CLI — Antigravity creates it
    # too. Key off the binary (a CLI not on PATH cannot be run anyway), or off
    # a commands dir a previous run already installed into.
    if shutil.which("gemini") or (GEMINI_DIR / "commands").is_dir():
        found.append("gemini")
    if shutil.which("agy") or ANTIGRAVITY_STATE_DIR.is_dir():
        found.append("antigravity")
    if CODEX_DIR.is_dir() or AGENTS_SKILLS_DIR.is_dir():
        found.append("codex")
    if CURSOR_DIR.is_dir():
        found.append("cursor")
    if OPENCODE_DIR.is_dir():
        found.append("opencode")
    if _vscode_user_dirs():
        found.append("vscode")
    return found


# --------------------------------------------------------------------------
# Runtime parity: the same MCP tools on every agent, and every agent at its
# PROVIDER'S OWN default model and reasoning effort. See docs/agent-parity.md.
#
# Anchoring works by NOT pinning. Each client resolves its own default when
# its config names none, and that resolution is the provider's live decision:
#
#   Claude Code  per-model default effort from Anthropic's docs
#                (`default_effort_by_model` in docs/catalog.json tracks it),
#                default model from the client (Opus 5.5 on Max today).
#   Codex        `default_reasoning_level` per model in the catalog Codex
#                fetches from OpenAI (~/.codex/models_cache.json) — Codex
#                documents NO default as a value; only the client knows it.
#   Antigravity  the client's own default model id, which carries the rung.
#
# So a pin is the only thing that can make an agent disagree with its
# provider, and the only way to follow a provider's change the day it ships
# is to carry no pin at all. The earlier design wrote roadmodel's OWN
# opinion (`high` / `medium`) back in instead, which drifts the moment a
# provider moves: Anthropic shipped Opus 5.5 with a `medium` default that a
# pinned `high` would have overridden.
#
# Ceilings are NOT defaults and are left exactly as found — `maxEffortLevel`
# bounds escalation, it does not choose a starting point.
# --------------------------------------------------------------------------

MCP_SERVER_NAME = "roadmodel"
# The keys that pin a DEFAULT (and so override the provider) on each agent.
CODEX_PIN_KEYS = ("model", "model_reasoning_effort")
CLAUDE_PIN_KEYS = ("model", "effortLevel")
ANTIGRAVITY_PIN_KEYS = ("defaultAgentModelId",)


def _roadmodel_mcp_command() -> Optional[list[str]]:
    """The argv Claude Code already uses for the roadmodel MCP server, so every
    other agent launches it exactly the same way (including any launcher script
    that injects provider keys). None when Claude has no registration to mirror."""
    config = Path.home() / ".claude.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = (data.get("mcpServers") or {}).get(MCP_SERVER_NAME)
    if not isinstance(entry, dict):
        return None
    command = entry.get("command")
    if not isinstance(command, str) or not command:
        return None
    args = entry.get("args") if isinstance(entry.get("args"), list) else []
    return [command, *[str(a) for a in args]]


def _toml_top_level_end(text: str) -> int:
    """Offset of the first ``[table]`` header. A key is top-level only above it
    — `model` inside ``[profiles.x]`` or ``[models.new_thread]`` is a
    different setting and must never be touched."""
    m = re.search(r"(?m)^[ \t]*\[", text)
    return m.start() if m else len(text)


def _unpin_toml(text: str, keys: tuple[str, ...]) -> tuple[str, dict[str, str]]:
    r"""Remove top-level ``key = "value"`` lines; return the new text and what
    was removed. `^model\s*=` cannot match `model_reasoning_effort`."""
    end = _toml_top_level_end(text)
    head, tail = text[:end], text[end:]
    removed: dict[str, str] = {}
    for key in keys:
        m = re.search(rf'(?m)^{re.escape(key)}[ \t]*=[ \t]*"([^"]*)"[^\n]*\n?', head)
        if m:
            removed[key] = m.group(1)
            head = head[: m.start()] + head[m.end() :]
    return head + tail, removed


def _sync_codex(argv: Optional[list[str]], anchor: bool, dry_run: bool) -> list[str]:
    """[mcp_servers.roadmodel] in ~/.codex/config.toml, and no pinned default
    model or effort — edited line-wise so nothing else in the file moves."""
    out: list[str] = []
    path = CODEX_DIR / "config.toml"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    original = text

    if "project_doc_fallback_filenames" not in text:
        # One line, machine-wide: Codex then reads CLAUDE.md in any project that
        # has no AGENTS.md, so instructions never have to be duplicated.
        text = 'project_doc_fallback_filenames = ["CLAUDE.md"]\n' + text
        out.append("codex instructions: reads CLAUDE.md as a fallback")

    if argv and f"[mcp_servers.{MCP_SERVER_NAME}]" not in text:
        block = (
            f"\n[mcp_servers.{MCP_SERVER_NAME}]\n"
            f"command = {json.dumps(argv[0])}\n"
            f"args = {json.dumps(argv[1:])}\n"
        )
        text = text.rstrip("\n") + "\n" + block
        out.append("codex mcp: added roadmodel")
    elif argv:
        out.append("codex mcp: present")
    else:
        out.append("codex mcp: SKIPPED (no roadmodel entry in ~/.claude.json to mirror)")

    # A ChatGPT-account sign-in (auth.json, no API key) cannot run the `*-codex`
    # variants — it answers 400 "not supported when using Codex with a ChatGPT
    # account". That pin is dead, not a preference, so it goes even under
    # --keep-pins; an API-key setup, where the variants still work, keeps it.
    chatgpt_auth = (CODEX_DIR / "auth.json").exists() and not os.environ.get("OPENAI_API_KEY")
    if not anchor and chatgpt_auth:
        end = _toml_top_level_end(text)
        dead = re.search(r'(?m)^model[ \t]*=[ \t]*"([^"]*-codex)"', text[:end])
        if dead:
            text, _ = _unpin_toml(text, ("model",))
            out.append(
                f"codex model: {dead.group(1)} (unrunnable on ChatGPT sign-in) -> provider default"
            )

    if anchor:
        text, removed = _unpin_toml(text, CODEX_PIN_KEYS)
        for key in CODEX_PIN_KEYS:
            label = "model" if key == "model" else "effort"
            if key in removed:
                out.append(f"codex {label}: {removed[key]} (pinned) -> provider default")
            else:
                out.append(f"codex {label}: provider default")

    if text != original and not dry_run:
        _replace_bytes(path, text.encode("utf-8"))
    return out


# Gemini CLI reads GEMINI.md by default. Pointing it at the same files the
# other agents read means a project needs ONE instructions file, not three.
GEMINI_CONTEXT_FILES = ["AGENTS.md", "CLAUDE.md", "GEMINI.md"]
# Gemini CLI suppresses BOTH project context and MCP servers in a folder it does
# not trust — `gemini mcp list` reports the server "Disabled" with no other
# explanation. Trust is recorded per absolute path in ~/.gemini/trustedFolders.json.
GEMINI_TRUSTED_FOLDERS = GEMINI_DIR / "trustedFolders.json"


def _sync_gemini_trust(projects: list[Path], dry_run: bool) -> list[str]:
    """Trust every registered project, so Gemini loads its instructions and
    connects the roadmodel MCP server there. Existing entries are preserved."""
    if not projects:
        return []
    try:
        data = (
            json.loads(GEMINI_TRUSTED_FOLDERS.read_text(encoding="utf-8"))
            if GEMINI_TRUSTED_FOLDERS.exists()
            else {}
        )
    except ValueError:
        return ["gemini trust: SKIPPED (unparseable trustedFolders.json)"]
    if not isinstance(data, dict):
        return ["gemini trust: SKIPPED (unexpected shape)"]
    added = [str(p.resolve()) for p in projects if str(p.resolve()) not in data]
    if not added:
        return [f"gemini trust: all {len(projects)} project(s) trusted"]
    for path in added:
        data[path] = "TRUST_FOLDER"
    if not dry_run:
        GEMINI_TRUSTED_FOLDERS.parent.mkdir(parents=True, exist_ok=True)
        _replace_bytes(GEMINI_TRUSTED_FOLDERS, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return [f"gemini trust: trusted {len(added)} project(s)"]


def _sync_gemini_settings(path: Path, dry_run: bool) -> list[str]:
    """Teach the Gemini CLI to read AGENTS.md / CLAUDE.md, not only GEMINI.md.
    An operator-set list is left alone; only an absent key is filled in."""
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        return ["gemini instructions: SKIPPED (unparseable settings.json)"]
    if not isinstance(data, dict):
        return ["gemini instructions: SKIPPED (unexpected shape)"]
    if "contextFileName" in data:
        return ["gemini instructions: present"]
    data["contextFileName"] = list(GEMINI_CONTEXT_FILES)
    if not dry_run:
        _replace_bytes(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return [f"gemini instructions: reads {', '.join(GEMINI_CONTEXT_FILES)}"]


def _sync_antigravity_trust(projects: list[Path], dry_run: bool) -> list[str]:
    """Trust every registered project in Antigravity.

    Antigravity records trust as a list of absolute paths under
    ``trustedWorkspaces`` in its own settings file — NOT in the legacy CLI's
    ``trustedFolders.json``, which it never reads. A project missing from this
    list is one the operator has to approve by hand on first open, which is
    exactly the friction `roadmodel-upgrade` exists to remove when a machine
    carries seven or eight active projects."""
    if not projects:
        return []
    try:
        data = (
            json.loads(ANTIGRAVITY_SETTINGS.read_text(encoding="utf-8"))
            if ANTIGRAVITY_SETTINGS.exists()
            else {}
        )
    except ValueError:
        return ["antigravity trust: SKIPPED (unparseable settings.json)"]
    if not isinstance(data, dict):
        return ["antigravity trust: SKIPPED (unexpected shape)"]
    trusted = data.get("trustedWorkspaces", [])
    if not isinstance(trusted, list):
        return ["antigravity trust: SKIPPED (trustedWorkspaces is not a list)"]
    known = {str(p) for p in trusted}
    added = [str(p.resolve()) for p in projects if str(p.resolve()) not in known]
    if not added:
        return [f"antigravity trust: all {len(projects)} project(s) trusted"]
    data["trustedWorkspaces"] = list(trusted) + added
    if not dry_run:
        ANTIGRAVITY_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        _replace_bytes(ANTIGRAVITY_SETTINGS, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return [f"antigravity trust: trusted {len(added)} project(s)"]


def _sync_json_mcp(path: Path, argv: Optional[list[str]], label: str, dry_run: bool) -> list[str]:
    """Add the roadmodel stdio server to a JSON settings file that carries an
    ``mcpServers`` map (Gemini CLI, Antigravity), leaving everything else intact."""
    if not argv:
        return [f"{label} mcp: SKIPPED (nothing to mirror)"]
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        # Antigravity ships mcp_config.json as a ZERO-BYTE file; an empty file
        # means "no servers", not "corrupt".
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return [f"{label} mcp: SKIPPED (unparseable {path})"]
    if not isinstance(data, dict):
        return [f"{label} mcp: SKIPPED (unexpected shape in {path})"]
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        return [f"{label} mcp: SKIPPED (mcpServers is not an object)"]
    if MCP_SERVER_NAME in servers:
        return [f"{label} mcp: present"]
    servers[MCP_SERVER_NAME] = {"command": argv[0], "args": argv[1:]}
    if not dry_run:
        _replace_bytes(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return [f"{label} mcp: added roadmodel"]


def _sync_opencode_mcp(path: Path, argv: Optional[list[str]], dry_run: bool) -> list[str]:
    """Add the roadmodel stdio server to OpenCode's config, under its own
    ``mcp`` key: OpenCode ignores ``mcpServers``, so the entry this wrote there
    before (#951) never started a server, and it is removed.

    ``mcp.<name>`` is the shape 1.x reads, and 2.x reads it too (checked on
    1.18.35 and 2.0.20). ``mcp.servers.<name>`` is what 2.x writes itself and
    1.x cannot read, so it is used only where the file already has that map."""
    label = "opencode"
    if not argv:
        return [f"{label} mcp: SKIPPED (nothing to mirror)"]
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return [f"{label} mcp: SKIPPED (unparseable {path})"]
    if not isinstance(data, dict):
        return [f"{label} mcp: SKIPPED (unexpected shape in {path})"]
    mcp = data.setdefault("mcp", {})
    if not isinstance(mcp, dict):
        return [f"{label} mcp: SKIPPED (mcp is not an object)"]

    done: list[str] = []
    servers = mcp.get("servers")
    nested = isinstance(servers, dict) and "type" not in servers
    if MCP_SERVER_NAME not in mcp and not (nested and MCP_SERVER_NAME in servers):
        entry: dict[str, Any] = {"type": "local", "command": list(argv)}
        if nested:
            servers[MCP_SERVER_NAME] = entry
        else:
            mcp[MCP_SERVER_NAME] = {**entry, "enabled": True}
        done.append("added roadmodel")
    stale = data.get("mcpServers")
    if isinstance(stale, dict) and MCP_SERVER_NAME in stale:
        del stale[MCP_SERVER_NAME]
        if not stale:
            del data["mcpServers"]
        done.append("removed the mcpServers entry OpenCode ignores")
    if not done:
        return [f"{label} mcp: present"]
    if not dry_run:
        _replace_bytes(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return [f"{label} mcp: {'; '.join(done)}"]


def _sync_claude_defaults(anchor: bool, dry_run: bool) -> list[str]:
    """No pinned default model or effort in ~/.claude/settings.json, so Claude
    Code applies each model's documented default.

    Two places pin a default: the top-level `effortLevel` / `model`, and a
    per-model `modelSettings.<model>.effortLevel` — which `/effort` writes when
    you pick a level in a session, so it outlives the session that chose it.
    Both go. Every `maxEffortLevel` (top-level or per-model) STAYS: a ceiling
    bounds escalation, it does not choose a starting point."""
    if not anchor:
        return []
    path = CLAUDE_DIR / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return ["claude defaults: SKIPPED (unreadable settings.json)"]
    if not isinstance(data, dict):
        return ["claude defaults: SKIPPED (unexpected settings.json shape)"]

    removed: list[str] = []
    for key in CLAUDE_PIN_KEYS:
        if key in data:
            removed.append(f"{key}={data.pop(key)}")
    per_model = data.get("modelSettings")
    if isinstance(per_model, dict):
        for model in list(per_model):
            cfg = per_model[model]
            if isinstance(cfg, dict) and "effortLevel" in cfg:
                removed.append(f"{model}.effortLevel={cfg.pop('effortLevel')}")
                if not cfg:
                    del per_model[model]
        if not per_model:
            del data["modelSettings"]

    out = (
        [f"claude defaults: {', '.join(removed)} (pinned) -> provider default"]
        if removed
        else ["claude defaults: provider default"]
    )
    ceiling = data.get("maxEffortLevel")
    out.append(
        f"claude ceiling: maxEffortLevel={ceiling} (kept)" if ceiling else "claude ceiling: none"
    )
    if removed and not dry_run:
        _replace_bytes(path, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return out


def _sync_antigravity_defaults(anchor: bool, dry_run: bool) -> list[str]:
    """No `defaultAgentModelId` pin, so Antigravity opens on its own default.
    The rung is part of the model id, so this one key pins model AND effort."""
    if not anchor or not ANTIGRAVITY_SETTINGS.exists():
        return []
    try:
        data = json.loads(ANTIGRAVITY_SETTINGS.read_text(encoding="utf-8"))
    except ValueError:
        return ["antigravity defaults: SKIPPED (unparseable settings.json)"]
    if not isinstance(data, dict):
        return ["antigravity defaults: SKIPPED (unexpected shape)"]
    removed = {k: data.pop(k) for k in ANTIGRAVITY_PIN_KEYS if k in data}
    if not removed:
        return ["antigravity defaults: provider default"]
    if not dry_run:
        _replace_bytes(ANTIGRAVITY_SETTINGS, (json.dumps(data, indent=2) + "\n").encode("utf-8"))
    pinned = ", ".join(str(v) for v in removed.values())
    return [f"antigravity defaults: {pinned} (pinned) -> provider default"]


def sync_agent_runtime(
    dry_run: bool = False,
    agents: Optional[list[str]] = None,
    anchor: bool = True,
    projects: Optional[list[Path]] = None,
) -> list[str]:
    """Give every agent on this machine the same roadmodel MCP tools, and leave
    each one on its provider's own default model and effort. Returns report
    lines. `anchor=False` (--keep-pins) leaves every pin as found."""
    agents = agents or detect_agents()
    argv = _roadmodel_mcp_command()
    report: list[str] = []
    report += _sync_claude_defaults(anchor, dry_run)
    if "codex" in agents and (CODEX_DIR.is_dir() or not dry_run):
        report += _sync_codex(argv, anchor, dry_run)
    if "gemini" in agents:
        report += _sync_json_mcp(GEMINI_DIR / "settings.json", argv, "gemini", dry_run)
        report += _sync_gemini_settings(GEMINI_DIR / "settings.json", dry_run)
        report += _sync_gemini_trust(projects or [], dry_run)
    if "antigravity" in agents:
        report += _sync_json_mcp(ANTIGRAVITY_MCP, argv, "antigravity", dry_run)
        report += _sync_antigravity_trust(projects or [], dry_run)
        report += _sync_antigravity_defaults(anchor, dry_run)
    if "opencode" in agents:
        report += _sync_opencode_mcp(OPENCODE_DIR / "opencode.json", argv, dry_run)
    if not report:
        report.append("nothing to sync")
    return report


# --------------------------------------------------------------------------
# Project parity: give every agent the same INSTRUCTIONS and the same MEMORY
# in a project, without copying anything personal into a tracked file.
#
#   AGENTS.md          — read by Codex, Antigravity/Gemini, OpenCode, Cursor.
#                        Created once, never overwritten. Points at CLAUDE.md
#                        when the repo has one, and at the memory file below.
#   .agents/memory.md  — the durable facts Claude Code's auto-memory holds for
#                        THIS project, exported for agents that cannot read it.
#                        Personal, so it is excluded via .git/info/exclude (a
#                        LOCAL ignore: no .gitignore diff, and it can never be
#                        committed by accident, including in a public repo).
# --------------------------------------------------------------------------

AGENTS_MEMORY_REL = Path(".agents") / "memory.md"
# Keeps the updater's old name: an existing memory file is overwritten only
# when it starts with this exact line.
_MEMORY_HEADER = "<!-- generated by roadmodel-update from Claude Code auto-memory -->"
# A whole memory directory can be 400 KB (~100k tokens) — a context bomb for an
# agent that reads the file at session start, and most of it is the long tail.
# The INDEX always ships (one line per fact, the highest value per token); entry
# bodies ship newest-first until this budget, and the rest are listed by name.
MEMORY_EXPORT_BUDGET_BYTES = 96_000


def _claude_memory_dir(project: Path) -> Path:
    """Claude Code stores a project's auto-memory under a slug of its path."""
    slug = str(project.resolve()).replace("/", "-").replace("\\", "-").replace(":", "")
    return CLAUDE_DIR / "projects" / slug / "memory"


def export_claude_memory(project: Path) -> Optional[str]:
    """The project's auto-memory as one Markdown document, or None when there
    is no memory to export. Index first, then each entry in index order."""
    memory_dir = _claude_memory_dir(project)
    if not memory_dir.is_dir():
        return None
    index = memory_dir / "MEMORY.md"
    # Newest first: a fact written this week is likelier to matter than one from
    # six months ago, and it is the tail that gets cut.
    entries = sorted(
        (f for f in memory_dir.glob("*.md") if f.name != "MEMORY.md"),
        key=lambda f: (-f.stat().st_mtime, f.name),
    )
    if not index.exists() and not entries:
        return None

    index_text = index.read_text(encoding="utf-8").strip() if index.exists() else ""
    body: list[str] = []
    omitted: list[str] = []
    used = len(index_text)
    for entry in entries:
        text = entry.read_text(encoding="utf-8").strip()
        if used + len(text) > MEMORY_EXPORT_BUDGET_BYTES and body:
            omitted.append(entry.stem)
            continue
        used += len(text)
        body += [f"## {entry.stem}", "", text, ""]

    parts = [
        _MEMORY_HEADER,
        "# Project memory",
        "",
        "Durable facts about this project, carried over from Claude Code's",
        "auto-memory so every agent starts from the same knowledge. Local only:",
        "this file is git-excluded and is regenerated by `roadmodel-upgrade`.",
        "",
    ]
    if index_text:
        parts += [
            "## Index",
            "",
            "Every fact, one line each. The sections below carry the full text of",
            "the most recently written ones.",
            "",
            index_text,
            "",
        ]
    parts += body
    if omitted:
        parts += [
            "## Older entries (index only)",
            "",
            "Summarised in the index above; full text not exported to keep this file",
            "readable in one context window. Ask for one by name if you need it.",
            "",
            ", ".join(f"`{name}`" for name in sorted(omitted)),
            "",
        ]
    return "\n".join(parts).rstrip() + "\n"


def _git_exclude(project: Path, pattern: str, dry_run: bool) -> bool:
    """Add ``pattern`` to .git/info/exclude (the LOCAL ignore list). True when
    it was added. Non-git directories are left alone."""
    info = project / ".git" / "info"
    if not (project / ".git").is_dir():
        return False
    exclude = info / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if any(line.strip() == pattern for line in existing.splitlines()):
        return False
    if not dry_run:
        info.mkdir(parents=True, exist_ok=True)
        body = existing.rstrip("\n")
        block = "# roadmodel-upgrade: agent memory export (personal, never commit)"
        exclude.write_text(
            (body + "\n\n" if body else "") + block + "\n" + pattern + "\n", encoding="utf-8"
        )
    return True


def _agents_md(project: Path) -> str:
    """The pointer file. Deliberately small and free of anything personal — it
    is a tracked file, and in a public repo that matters."""
    lines = [
        "# AGENTS.md",
        "",
        "Instructions for coding agents in this repository — Codex, Antigravity",
        "(Gemini), OpenCode, Cursor, and the VS Code chat panel. Claude Code reads",
        "`CLAUDE.md`; everything else reads this file.",
        "",
    ]
    if (project / "CLAUDE.md").exists():
        lines += [
            "## Instructions",
            "",
            "The canonical instructions for this repository are in [`CLAUDE.md`](CLAUDE.md).",
            "Read that file first and follow it exactly; it is maintained for every agent,",
            "not just Claude Code. Add Codex- or Gemini-specific notes HERE rather than",
            "duplicating anything from it.",
            "",
        ]
    lines += [
        "## Project memory",
        "",
        f"If [`{AGENTS_MEMORY_REL.as_posix()}`]({AGENTS_MEMORY_REL.as_posix()}) exists, read it at the",
        "start of a session: it carries the durable facts about this project that",
        "Claude Code's auto-memory holds — decisions, conventions, gotchas. It is",
        "local-only (git-excluded) and regenerated by `roadmodel-upgrade`, so it may be",
        "absent on a fresh clone; that is expected.",
        "",
        "It is git-excluded, so a file-reading tool that honours ignore rules will",
        "refuse it (Gemini CLI does). Read it with a shell command instead:",
        "`cat .agents/memory.md`.",
        "",
        "## Commands",
        "",
        "`roadmap-project`, `roadmap-phase`, `roadmap-step`, `roadmap-refresh`,",
        "`roadmodel-upgrade` and `roadmodel-recommend` are installed for every agent",
        "on this machine (Codex: `/prompts:roadmap-phase 1`; elsewhere:",
        "`/roadmap-phase 1`). See docs/agent-parity.md in the roadmodel repo.",
        "",
        # The marker keeps the updater's old name: /roadmap-step and
        # /roadmap-refresh recognise the file by this exact line.
        "<!-- Created once by roadmodel-update. Edit freely: it is never overwritten. -->",
    ]
    return "\n".join(lines) + "\n"


def sync_project_parity(project: Path, dry_run: bool = False) -> list[str]:
    """Make this project legible to every agent, not just Claude Code."""
    out: list[str] = []
    if not project.is_dir():
        return [f"{project}: MISSING"]

    agents_md = project / "AGENTS.md"
    if agents_md.exists():
        out.append("AGENTS.md: present (left alone)")
    else:
        out.append(f"AGENTS.md: {_install(agents_md, _agents_md(project), dry_run)}")

    memory = export_claude_memory(project)
    if memory is None:
        out.append("memory: none to export")
        return out
    target = project / AGENTS_MEMORY_REL
    if target.exists() and not target.read_text(encoding="utf-8").startswith(_MEMORY_HEADER):
        out.append(f"memory: SKIPPED ({AGENTS_MEMORY_REL.as_posix()} is hand-written)")
        return out
    state = _install(target, memory, dry_run)
    excluded = _git_exclude(project, ".agents/", dry_run)
    out.append(f"memory: {state}" + (" (+git-excluded)" if excluded else ""))
    return out


def refresh_commands(dry_run: bool = False, agents: Optional[list[str]] = None) -> list[str]:
    """Install this release's command resources for every agent
    on this machine: Claude Code as-is (mirroring any ~/.claude/skills copy),
    Gemini CLI as TOML custom commands, Antigravity in both its IDE and CLI
    global skill directories, Codex + Cursor as ~/.agents skills, OpenCode
    as Markdown commands, VS Code (Copilot) as ~/.copilot skills.
    Returns report lines."""
    agents = agents or detect_agents()
    report: list[str] = [f"agents: {', '.join(agents)}"]
    try:
        bodies = {name: _command_body(name) for name in COMMANDS}
    except (OSError, ValueError):
        return [*report, "commands: SOURCE FAILED; reinstall the released updater"]
    for name, body in bodies.items():
        states: list[str] = []
        if "claude" in agents:
            state = _install(CLAUDE_DIR / "commands" / f"{name}.md", body, dry_run)
            skill = CLAUDE_DIR / "skills" / name / "SKILL.md"
            if skill.exists():  # same body, with the `name:` line skills require
                mirrored = body.replace("---\n", f"---\nname: {name}\n", 1)
                if _install(skill, mirrored, dry_run) != "unchanged":
                    state += " (+skill)"
            states.append(f"claude {state}")
        if "gemini" in agents:
            try:
                toml = port_gemini(name, body)
            except ValueError as exc:
                states.append(f"gemini SKIPPED ({exc})")
            else:
                target = GEMINI_DIR / "commands" / f"{name}.toml"
                states.append(f"gemini {_install(target, toml, dry_run)}")
        if "antigravity" in agents:
            skill = port_antigravity(name, body)
            for label, target in _antigravity_skill_targets(name):
                states.append(f"{label} {_install(target, skill, dry_run)}")
        if "codex" in agents:
            # Skills are model-invocable; a prompt is what makes the SAME slash
            # command the operator types in Claude Code work here too.
            target = CODEX_PROMPTS_DIR / f"{name}.md"
            states.append(
                f"codex-prompt {_install(target, port_codex_prompt(name, body), dry_run)}"
            )
        if "vscode" in agents:
            # One Copilot skill serves VS Code, Insiders and the Copilot CLI.
            # It replaces any copy there, VS Code's own conversion included.
            target = COPILOT_SKILLS_DIR / name / "SKILL.md"
            states.append(f"copilot {_install(target, port_copilot(name, body), dry_run)}")
            for user_dir in _vscode_user_dirs():
                legacy = user_dir / "prompts" / f"{name}.prompt.md"
                try:
                    text = legacy.read_text(encoding="utf-8") if legacy.is_file() else ""
                except (OSError, UnicodeDecodeError):
                    text = ""
                if not text:
                    continue
                label = "vscode-insiders" if "Insiders" in str(user_dir) else "vscode"
                if not _is_our_prompt(text, name):
                    states.append(f"{label} prompt kept (not roadmodel's)")
                    continue
                if not dry_run:
                    legacy.unlink()
                states.append(f"{label} prompt removed (now a Copilot skill)")
        consumers = [a for a in SKILLS_CONSUMERS if a in agents]
        if consumers:
            skill_md = port_codex(name, body)
            state = _install(AGENTS_SKILLS_DIR / name / "SKILL.md", skill_md, dry_run)
            # Current Codex reads ~/.codex/skills as well, so a copy there
            # lists every skill twice. Remove OUR copy only (content-checked);
            # a user-authored skill with the same name is left alone.
            legacy = CODEX_LEGACY_SKILLS_DIR / name / "SKILL.md"
            if legacy.exists() and _is_our_skill(legacy.read_text(encoding="utf-8"), name):
                state += " (legacy copy removed)"
                if not dry_run:
                    legacy.unlink()
                    with contextlib.suppress(OSError):
                        legacy.parent.rmdir()
            states.append(f"{'/'.join(consumers)} {state}")
        if "opencode" in agents:
            try:
                cmd_md = port_opencode(name, body)
            except ValueError as exc:
                states.append(f"opencode SKIPPED ({exc})")
            else:
                target = OPENCODE_DIR / "commands" / f"{name}.md"
                states.append(f"opencode {_install(target, cmd_md, dry_run)}")
        report.append(f"{name}: " + " · ".join(states))
    return report + retire_commands(dry_run)


def _antigravity_skill_targets(name: str) -> list[tuple[str, Path]]:
    """IDE/2.0 and CLI document separate global skill discovery locations."""
    return [
        ("antigravity", ANTIGRAVITY_SKILLS_DIR / name / "SKILL.md"),
        ("antigravity-cli", ANTIGRAVITY_STATE_DIR / "skills" / name / "SKILL.md"),
    ]


def _command_files(name: str) -> list[Path]:
    """Every file refresh_commands can install for ``name``, for every agent."""
    files = [
        CLAUDE_DIR / "commands" / f"{name}.md",
        CLAUDE_DIR / "skills" / name / "SKILL.md",
        GEMINI_DIR / "commands" / f"{name}.toml",
        *(path for _, path in _antigravity_skill_targets(name)),
        CODEX_DIR / "prompts" / f"{name}.md",
        AGENTS_SKILLS_DIR / name / "SKILL.md",
        CODEX_LEGACY_SKILLS_DIR / name / "SKILL.md",
        OPENCODE_DIR / "commands" / f"{name}.md",
        COPILOT_SKILLS_DIR / name / "SKILL.md",
    ]
    return files + [d / "prompts" / f"{name}.prompt.md" for d in _vscode_user_dirs()]


def retire_commands(dry_run: bool = False) -> list[str]:
    """Remove this updater's copies of RETIRED_COMMANDS. A copy is ours when it
    carries the updater's filename, which every port of a command body does."""
    report: list[str] = []
    for name in RETIRED_COMMANDS:
        removed = 0
        for path in _command_files(name):
            try:
                ours = path.is_file() and "update_projects.py" in path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                ours = False
            if not ours:
                continue
            removed += 1
            if not dry_run:
                path.unlink()
                if path.name == "SKILL.md":
                    with contextlib.suppress(OSError):
                        path.parent.rmdir()
        if removed:
            report.append(
                f"{name}: retired — removed {removed} old cop{'y' if removed == 1 else 'ies'}"
            )
    return report


# --------------------------------------------------------------------------
# Roadmap refresh across every project: /roadmap-refresh, unattended
#
# /roadmodel-upgrade keeps the tool current; /roadmap-refresh applies the
# kit's current rules to one project's roadmaps. Running the second by hand
# in every project window was the chore (2026-09-28: eight refreshes). This
# runs Claude Code headless (`claude -p`) in a fresh clone of each registered
# project — on demand with --refresh-roadmaps, and in the scheduled run
# whenever the roadmap RULES changed: the refresh and step commands, or the
# kit's roadmap templates and prompts. A catalog-only release triggers
# nothing, because /roadmap-step re-checks a step's Settings when it runs.
#
# Unattended means: no questions (unverified steps are settled from cited
# evidence), static checks only, other PRs left alone, and Claude Code's
# `auto` permission mode, which refuses actions it judges destructive. A
# project where work may be in flight is skipped and retried on the next
# run: checked out on another branch, uncommitted edits outside planning/, a
# roadmap written but not committed, or an open PR from a branch its
# roadmaps name. Git-excluded roadmaps (private/) are refreshed in place.
# --------------------------------------------------------------------------

REFRESH_STATE = CONFIG_DIR / "refresh-state.json"
REFRESH_CACHE = Path.home() / ".cache" / "roadmodel" / "refresh"
REFRESH_LOGS = CONFIG_DIR / "refresh-logs"
REFRESH_TIMEOUT = 2 * 60 * 60  # one project: the refresh plus its PR's CI
CLONE_TIMEOUT = 30 * 60
REFRESH_BRANCH_PREFIX = "chore/roadmap-refresh-"
RULE_COMMANDS = ("roadmap-refresh", "roadmap-step")
RULE_KIT_FILES = (
    "phase-roadmap-template.md",
    "project-roadmap-template.md",
    "prompt-phase-roadmap.md",
    "prompt-project-roadmap.md",
)
_ROADMAP_FILE_RE = re.compile(r"(?:^|/)(?:ROADMAP|phase\d[^/]*roadmap[^/]*)\.md$", re.IGNORECASE)
_BRANCH_LINE_RE = re.compile(r"^\*\*Branch:\*\*\s*`([^`]+)`", re.MULTILINE)
_REFRESH_RESULT_RE = re.compile(r"^REFRESH-RESULT:\s*(.+?)\s*$", re.MULTILINE)
_REFRESH_OK = ("merged", "no changes", "in place")


def _is_roadmap_path(path: str) -> bool:
    posix = path.replace("\\", "/").strip().strip('"')
    return bool(_ROADMAP_FILE_RE.search(posix)) or posix.startswith("docs/roadmap/")


def _git_lines(path: Path, *args: str) -> list[str]:
    try:
        cp = _git(*args, cwd=path)
    except (OSError, subprocess.SubprocessError):
        return []
    return cp.stdout.splitlines() if cp.returncode == 0 else []


def _default_branch(path: Path) -> str:
    head = _git_lines(path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head and "/" in head[0]:
        return head[0].split("/", 1)[1]
    for name in ("main", "master"):
        if _git_lines(path, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}"):
            return name
    return "main"


def _github_repo(remote: str) -> Optional[str]:
    """OWNER/REPO for a github.com remote URL, else None."""
    m = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?",
        remote.strip(),
    )
    return m.group(1) if m else None


def _open_pr_heads(path: Optional[Path], repo: Optional[str] = None) -> Optional[dict[str, int]]:
    """Open PRs as {head branch: number}, or None when gh cannot tell. The
    checkout's own repo, or `repo` (OWNER/REPO) for a checkout on a peer."""
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        cp = subprocess.run(  # noqa: S603 — gh resolved from PATH, literal argv
            [gh, "pr", "list", "--state", "open", "--limit", "200"]
            + ["--json", "number,headRefName"]
            + (["--repo", repo] if repo else []),
            cwd=path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if cp.returncode != 0:
            return None
        return {pr["headRefName"]: int(pr["number"]) for pr in json.loads(cp.stdout or "[]")}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


@dataclass
class RefreshPlan:
    entry: Entry
    mode: str  # "clone", "in-place" or "skip"
    reason: str = ""
    default: str = ""
    remote: str = ""


def plan_refresh(entry: Entry) -> RefreshPlan:
    """Decide how to refresh one project's roadmaps, or why not to now."""
    plan, named = plan_checkout(entry)
    if plan.mode != "clone":
        return plan
    return check_open_prs(plan, named, _open_pr_heads(entry.path))


def plan_checkout(entry: Entry, *, name_files: bool = True) -> tuple[RefreshPlan, list[str]]:
    """Everything plan_refresh decides from the checkout alone, and the step
    branches its roadmaps name. A fleet peer runs this on its own checkouts
    (`--refresh-plan`, with name_files off: its file names stay there); the
    coordinator then checks open PRs, since gh may only work there."""
    path = entry.path

    def files(found: list[str]) -> str:
        return ", ".join(found[:3]) if name_files else f"{len(found)} file(s)"

    if not (path / ".git").exists():
        return RefreshPlan(entry, "skip", "not a git checkout"), []
    private = path / "private"
    if private.is_dir():
        kept = sorted(f.name for f in private.iterdir() if f.is_file() and _is_roadmap_path(f.name))
        if kept and _git_lines(path, "check-ignore", f"private/{kept[0]}"):
            return RefreshPlan(entry, "in-place", "roadmaps are git-excluded (private/)"), []
    tracked = [f for f in _git_lines(path, "ls-files") if _is_roadmap_path(f)]
    if not tracked:
        return RefreshPlan(entry, "skip", "no tracked roadmaps"), []
    default = _default_branch(path)
    branch = (_git_lines(path, "branch", "--show-current") or [""])[0] or "(detached)"
    if branch != default:
        return RefreshPlan(entry, "skip", f"on branch {branch}, not {default}"), []
    status = _git_lines(path, "status", "--porcelain")
    edits = [
        line[3:]
        for line in status
        if not line.startswith("??") and not line[3:].replace("\\", "/").startswith("planning/")
    ]
    if edits:
        return RefreshPlan(entry, "skip", f"uncommitted edits ({files(edits)})"), []
    unwritten = [
        line[3:] for line in status if line.startswith("??") and _is_roadmap_path(line[3:])
    ]
    if unwritten:
        return RefreshPlan(entry, "skip", f"roadmap not yet committed ({files(unwritten)})"), []
    remote = (_git_lines(path, "remote", "get-url", "origin") or [""])[0]
    if not remote:
        return RefreshPlan(entry, "skip", "no origin remote"), []
    named: set[str] = set()
    for rel in tracked:
        with contextlib.suppress(OSError):
            named.update(_BRANCH_LINE_RE.findall((path / rel).read_text(encoding="utf-8")))
    return RefreshPlan(entry, "clone", default=default, remote=remote), sorted(named)


def check_open_prs(
    plan: RefreshPlan, named: list[str], heads: Optional[dict[str, int]]
) -> RefreshPlan:
    """Skip a clone plan while a PR shows work in flight: a step PR from a
    branch the roadmaps name, or an earlier refresh's PR."""
    entry = plan.entry
    if heads is None:
        return RefreshPlan(entry, "skip", "gh could not list PRs (it opens the refresh's PR)")
    for head, number in sorted(heads.items(), key=lambda kv: kv[1]):
        if head.startswith(REFRESH_BRANCH_PREFIX):
            return RefreshPlan(entry, "skip", f"an earlier refresh's PR #{number} is still open")
        if head in named:
            return RefreshPlan(entry, "skip", f"step PR #{number} ({head}) is open")
    return plan


REFRESH_PLAN_MARKER = "ROADMODEL-REFRESH-PLAN "


def refresh_plan_report(entries: list[Entry]) -> str:
    """`--refresh-plan`: one marked JSON line saying how each checkout here
    would be refreshed from another machine. Read-only; no gh, no network."""
    projects = []
    for entry in entries:
        plan, named = plan_checkout(entry, name_files=False)
        projects.append(
            {
                "path": str(entry.path),
                "mode": plan.mode,
                "reason": plan.reason,
                "default": plan.default,
                "remote": plan.remote,
                "named": named,
            }
        )
    return REFRESH_PLAN_MARKER + json.dumps({"version": 1, "projects": projects})


def peer_refresh_plan(entry: Entry, report: dict) -> RefreshPlan:
    """The plan for a peer's project, from that peer's `--refresh-plan`
    report: its clone comes from the remote here, so its PRs are checked here."""
    mode = report.get("mode")
    if mode == "in-place":
        return RefreshPlan(
            entry, "skip", f"roadmaps are git-excluded on {entry.peer}; refresh them there"
        )
    if mode != "clone":
        return RefreshPlan(entry, "skip", str(report.get("reason") or "not refreshable"))
    plan = RefreshPlan(entry, "clone", default=report["default"], remote=report["remote"])
    repo = _github_repo(plan.remote)
    heads = _open_pr_heads(None, repo) if repo else None
    return check_open_prs(plan, list(report.get("named") or []), heads)


_UNATTENDED = """\
UNATTENDED RUN. You are running /roadmap-refresh (below) for the project
"{project}" with no operator present; roadmodel's updater started you. These
rules override every point in the procedure that would ask the operator.

- Ask nothing; nobody will answer. Where the procedure would ask about
  unverified steps, the operator has handed the call back: settle each from
  cited evidence exactly as the procedure describes for that case.
{where}
- Never commit planning/user-context.md; it is personal.
- Run only static checks: verify scripts in their `--fast` mode and tests
  that only read files. Never run `--post`, `--all`, a deploy, a drill,
  anything over SSH, or anything that touches live data or a remote host.
- Leave every pull request you did not open alone.
- If a step you would take is refused, do not look for a way around it:
  stop, and give the reason in the result line.
- End your final response with exactly one line, the last one:
  `REFRESH-RESULT: merged <PR URL>` when your PR merged;
  `REFRESH-RESULT: no changes` when nothing needed changing;
  `REFRESH-RESULT: in place` when you edited git-excluded roadmaps;
  `REFRESH-RESULT: open <PR URL> — <why>` when your PR could not merge;
  `REFRESH-RESULT: stopped — <why>` when you stopped before a PR.
"""

_WHERE_CLONE = """\
- You are in a fresh clone of the project ({workdir}), made for this run
  and deleted after it, with an up-to-date `{default}` checked out. Work
  only inside it, scratch files included, and branch from here."""

_WHERE_IN_PLACE = """\
- You are in the operator's own checkout ({workdir}). This project keeps
  its roadmaps git-excluded, so the procedure edits them in place: change
  only those roadmap files. No branch, no commit, no PR, no other file.{kit}"""


def refresh_prompt(body: str, plan: RefreshPlan, workdir: Path, kit: Optional[Path] = None) -> str:
    """The unattended rules, then the /roadmap-refresh procedure itself."""
    _, text = _split_frontmatter(body)
    if plan.mode == "in-place":
        note = (
            f"\n  The planning kit is exported to {kit} for this run; read it\n"
            "  there rather than exporting one into this checkout."
            if kit
            else ""
        )
        where = _WHERE_IN_PLACE.format(workdir=workdir, kit=note)
    else:
        where = _WHERE_CLONE.format(workdir=workdir, default=plan.default)
    procedure = text.replace("$ARGUMENTS", "").strip()
    return _UNATTENDED.format(project=plan.entry.name, where=where) + "\n---\n\n" + procedure + "\n"


def claude_executable() -> Optional[str]:
    found = shutil.which("claude")
    if found:
        return found
    candidates = [
        Path("/opt/homebrew/bin/claude"),
        Path("/usr/local/bin/claude"),
        Path.home() / ".local" / "bin" / "claude",
        Path.home() / ".claude" / "local" / "claude",
    ]
    if WINDOWS:
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        candidates += [
            appdata / "npm" / "claude.cmd",
            Path.home() / ".local" / "bin" / "claude.exe",
        ]
    return next((str(c) for c in candidates if c.is_file()), None)


def claude_refresh_argv(claude: str) -> list[str]:
    # The prompt goes in on stdin: it is ~10 KB, past what a Windows .cmd
    # shim passes through intact on its command line.
    return [claude, "-p", "--permission-mode", "auto", "--output-format", "json"]


def parse_refresh_output(stdout: str) -> tuple[str, str, Optional[float]]:
    """(status, detail, cost) from `claude -p --output-format json`."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return "FAILED", "no JSON from claude: " + _tail(stdout, 2), None
    if not isinstance(data, dict):
        return "FAILED", "unexpected output from claude", None
    cost = data.get("total_cost_usd")
    cost = float(cost) if isinstance(cost, (int, float)) else None
    text = str(data.get("result") or "")
    if data.get("is_error"):
        reason = text.strip().splitlines()[-1] if text.strip() else str(data.get("subtype", ""))
        return "FAILED", reason or "claude reported an error", cost
    found = _REFRESH_RESULT_RE.findall(text)
    if not found:
        return "attention", "no REFRESH-RESULT line; read the log", cost
    verdict = found[-1]
    return ("ok" if verdict.startswith(_REFRESH_OK) else "attention"), verdict, cost


@dataclass
class RefreshResult:
    entry: Entry
    status: str  # "ok", "attention", "skipped", "FAILED" or "planned"
    detail: str
    cost: Optional[float] = None
    log: Optional[Path] = None


def _remove_tree(path: Path) -> None:
    def _writable(func, target, _exc) -> None:  # git marks pack files read-only on Windows
        with contextlib.suppress(OSError):
            os.chmod(target, 0o700)
            func(target)

    if path.exists():
        shutil.rmtree(path, onerror=_writable)  # onerror, not onexc: runs on 3.9+


def _refresh_command_body() -> Optional[str]:
    try:
        return _command_body("roadmap-refresh")
    except (OSError, ValueError):
        return None


def _export_kit(entry: Entry, target: Path) -> str:
    if entry.peer:
        # Its env is on the peer; export with the roadmodel this updater runs.
        python = Path(sys.executable)
    else:
        env, note = resolve_env(entry)
        if env is None:
            return f"kit not exported ({note})"
        python = env.python
    try:
        cp = _run(
            [
                str(python),
                "-I",
                "-X",
                "utf8",
                "-m",
                "roadmodel",
                "export-kit",
                str(target),
                "--force",
            ],
            timeout=KIT_TIMEOUT,
            cwd=target,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return f"kit not exported ({exc})"
    return "kit exported" if cp.returncode == 0 else "kit not exported: " + _tail(cp.stderr, 2)


def run_refresh(plan: RefreshPlan, claude: str, body: str, stamp: str) -> RefreshResult:
    """Refresh one project's roadmaps with a headless Claude Code session."""
    entry = plan.entry
    if plan.mode == "skip":
        return RefreshResult(entry, "skipped", plan.reason)
    _private_dir(REFRESH_LOGS)
    _private_dir(REFRESH_CACHE)
    log = REFRESH_LOGS / f"{stamp}-{entry.slug}.log"
    notes: list[str] = []
    kit: Optional[Path] = None
    if plan.mode == "clone":
        workdir = REFRESH_CACHE / f"{entry.slug}-{stamp}"
        _remove_tree(workdir)
        # A local checkout lends its objects; a peer's checkout is not here.
        reference = [] if entry.peer else ["--reference-if-able", str(entry.path)]
        try:
            cp = subprocess.run(  # noqa: S603 — git from PATH, argv built here
                ["git", "clone", "--quiet", *reference]  # noqa: S607
                + ["--branch", plan.default, plan.remote, str(workdir)],
                capture_output=True,
                text=True,
                timeout=CLONE_TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return RefreshResult(entry, "FAILED", f"clone: {exc}")
        if cp.returncode != 0:
            return RefreshResult(entry, "FAILED", "clone: " + _tail(cp.stderr, 2))
        _private_dir(workdir)
        notes.append(_export_kit(entry, workdir))
    else:
        workdir = entry.path
        kit_root = REFRESH_CACHE / f"{entry.name}-kit-{stamp}"
        _private_dir(kit_root)
        notes.append(_export_kit(entry, kit_root))
        kit = kit_root / "planning"
    prompt = refresh_prompt(body, plan, workdir, kit)
    try:
        cp = subprocess.run(  # noqa: S603 — the claude CLI, flags built here, prompt on stdin
            claude_refresh_argv(claude),
            input=prompt,
            cwd=workdir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=REFRESH_TIMEOUT,
        )
        stdout, stderr = cp.stdout, cp.stderr
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = f"timed out after {REFRESH_TIMEOUT // 60} minutes"
    except OSError as exc:
        stdout, stderr = "", f"could not run {claude}: {exc}"
    _replace_bytes(
        log,
        (
            f"project: {entry.path}\nmode: {plan.mode}\nworkdir: {workdir}\n"
            + "".join(f"{n}\n" for n in notes)
            + f"\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}\n"
        ).encode("utf-8"),
    )
    status, detail, cost = parse_refresh_output(stdout)
    if status == "FAILED" and stderr.strip() and not stdout.strip():
        detail = _tail(stderr, 2)
    if plan.mode == "clone" and status == "ok":
        _remove_tree(workdir)
    elif kit is not None:
        _remove_tree(kit.parent)
    return RefreshResult(entry, status, detail, cost, log)


def _rule_kit_dir() -> Optional[Path]:
    """Where this updater's own roadmap templates live: roadmodel/data when
    packaged, docs/templates in a repo checkout."""
    candidate = _data_source(Path(__file__).resolve(), RULE_KIT_FILES[0]).parent
    return candidate if all((candidate / name).is_file() for name in RULE_KIT_FILES) else None


def rules_fingerprint() -> str:
    """One hash of everything a refresh applies: the installed refresh and
    step commands, and the kit's roadmap templates and prompts."""
    import hashlib

    digest = hashlib.sha256()
    for name in RULE_COMMANDS:
        digest.update(name.encode() + b"\0")
        digest.update(_command_body(name).encode().replace(b"\r\n", b"\n"))
    kit = _rule_kit_dir()
    for name in RULE_KIT_FILES:
        digest.update(name.encode() + b"\0")
        data = (kit / name).read_bytes() if kit else b"-"
        digest.update(data.replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def load_refresh_state() -> dict:
    try:
        state = json.loads(REFRESH_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    state.setdefault("auto", True)
    if not isinstance(state.get("projects"), dict):
        state["projects"] = {}
    return state


def save_refresh_state(state: dict) -> None:
    REFRESH_STATE.parent.mkdir(parents=True, exist_ok=True)
    _replace_bytes(REFRESH_STATE, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode())


def due_for_refresh(entries: list[Entry], state: dict, fingerprint: str) -> tuple[list, list]:
    """(due, new): a project last refreshed under other rules is due; one this
    machine has never refreshed is new, and only recorded — its roadmaps are
    taken as current until the rules next change."""
    due, new = [], []
    for entry in entries:
        seen = state["projects"].get(entry.key)
        if seen is None:
            new.append(entry)
        elif seen.get("fingerprint") != fingerprint:
            due.append(entry)
    return due, new


def _refresh_table(results: list[RefreshResult]) -> str:
    rows = [("project", "result", "detail")]
    for r in results:
        detail = r.detail + (f" (${r.cost:.2f} API-equivalent)" if r.cost else "")
        rows.append((r.entry.name, r.status, detail))
    width = [max(len(row[i]) for row in rows) for i in range(2)]
    out = []
    for n, row in enumerate(rows):
        out.append(f"{row[0].ljust(width[0])}  {row[1].ljust(width[1])}  {row[2]}".rstrip())
        if n == 0:
            out.append(f"{'-' * width[0]}  {'-' * width[1]}  {'-' * 6}")
    return "\n".join(out)


def refresh_roadmaps(
    entries: list[Entry],
    *,
    on_demand: bool,
    unattended: bool,
    jobs: int,
    dry_run: bool,
    planner: Optional[Callable[[Entry], RefreshPlan]] = None,
) -> tuple[list[str], bool]:
    """Refresh every project due (or, on demand, every project). Returns the
    report lines and whether anything needs the operator's attention.
    `planner` plans one project (default plan_refresh, for checkouts here)."""
    state = load_refresh_state()
    fingerprint = rules_fingerprint()
    now = _dt.datetime.now().isoformat(timespec="minutes")
    if on_demand:
        targets = list(entries)
    else:
        targets, new = due_for_refresh(entries, state, fingerprint)
        if new and not dry_run:
            for entry in new:
                state["projects"][entry.key] = {"fingerprint": fingerprint, "at": now}
            save_refresh_state(state)
        if not targets:
            return [f"roadmap rules unchanged ({fingerprint}); nothing to refresh"], False
        if not unattended or not state["auto"]:
            names = ", ".join(e.name for e in targets)
            why = "automatic refresh is off" if not state["auto"] else "this is not the daily run"
            return [
                f"roadmap rules changed; due for a refresh: {names}",
                f"not run ({why}); run with --refresh-roadmaps",
            ], False
    plans = [(planner or plan_refresh)(e) for e in targets]
    if dry_run:
        return [
            f"{p.entry.name}: {p.mode}" + (f" — {p.reason}" if p.reason else "") for p in plans
        ], False
    claude = claude_executable()
    body = _refresh_command_body()
    if claude is None or body is None:
        missing = "the claude CLI" if claude is None else "the /roadmap-refresh command text"
        return [f"roadmap refresh SKIPPED: {missing} not found"], True
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M")
    results: list[RefreshResult] = []
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(run_refresh, p, claude, body, stamp) for p in plans]
        for fut in as_completed(futures):
            results.append(fut.result())
    results.sort(key=lambda r: r.entry.name.lower())
    for r in results:
        if r.status == "ok":
            state["projects"][r.entry.key] = {
                "fingerprint": fingerprint,
                "at": now,
                "result": r.detail,
            }
    save_refresh_state(state)
    lines = _refresh_table(results).splitlines()
    lines += [f"log: {r.log}" for r in results if r.log and r.status != "ok"]
    return lines, any(r.status in ("FAILED", "attention") for r in results)


# --------------------------------------------------------------------------
# Unattended runs: a per-machine schedule that runs this script daily
# --------------------------------------------------------------------------

SCHEDULE_LABEL = "com.roadmodel.update-projects"  # launchd label / cron marker
TASK_NAME = "roadmodel-update-projects"  # Windows Task Scheduler name
LOG_FILE = CONFIG_DIR / "update.log"
# The checkout sync's own schedule: fast-forward every registered checkout on
# its default branch every SYNC_MINUTES (sync_checkout, below).
SYNC_LABEL = "com.roadmodel.sync-checkouts"
SYNC_TASK = "roadmodel-sync-checkouts"
SYNC_MINUTES = 15
LOG_MAX_BYTES = 1_000_000
# A Windows task starts pythonw.exe, which opens no console, and the run then
# re-starts itself under console python.exe in a console with no window
# (_windowless_relaunch). subprocess defines this flag only on Windows.
CREATE_NO_WINDOW = 0x08000000


def _windowless(python: Path) -> Path:
    """The interpreter a Windows task starts: the pythonw.exe beside
    python.exe. Task Scheduler gives console python.exe a visible window
    that takes focus (every 15 minutes it knocked full-screen games to the
    desktop); pythonw.exe opens none. ``python`` itself when no pythonw.exe
    sits beside it."""
    gui = python.with_name("pythonw.exe")
    return gui if python.name.lower() == "python.exe" and gui.is_file() else python


def _windowless_relaunch(raw: list[str]) -> Optional[int]:
    """Under pythonw.exe (a Windows task), run this updater again under the
    python.exe beside it, in a console that has no window. Every git, gh,
    claude and pip it starts shares that console, so none opens a window
    either, and the task records the run's own exit code. pythonw.exe alone
    would leave stdout unset and give each console child a window of its own.
    None when this is not such a run."""
    exe = Path(sys.executable)
    console = exe.with_name("python.exe")
    if not WINDOWS or exe.name.lower() != "pythonw.exe" or not console.is_file():
        return None
    return subprocess.call(  # noqa: S603 — argv is this interpreter and this script
        [str(console), "-I", "-X", "utf8", str(Path(__file__).resolve()), *raw],
        creationflags=CREATE_NO_WINDOW,
    )


def _parse_time(value: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not m or not (0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 59):
        raise SystemExit(f"--install-schedule: time must be HH:MM (24h), got {value!r}")
    return int(m.group(1)), int(m.group(2))


def _run_args(keep_pins: bool = False, skip_refresh: bool = False) -> list[str]:
    """The scheduled run's own flags, recorded at install time: `--keep-pins`
    so the daily run never clears the operator's pinned model/effort, and
    `--skip-roadmap-refresh` on a fleet peer, whose coordinator refreshes its
    projects' roadmaps from clones of their remotes."""
    return [
        "--log",
        *(["--keep-pins"] if keep_pins else []),
        *(["--skip-roadmap-refresh"] if skip_refresh else []),
    ]


def launchd_plist(
    python: Path,
    script: Path,
    hour: int,
    minute: int,
    log: Path,
    keep_pins: bool = False,
    skip_refresh: bool = False,
) -> str:
    # stdout goes nowhere: `--log` already writes the run to the log, and
    # launchd capturing stdout into the same file recorded every run twice.
    # --log also captures stderr after its safe open. launchd must not pre-open
    # a path outside that validation; failures before log setup are discarded.
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{SCHEDULE_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{escape(str(python))}</string>
    <string>-I</string>
    <string>-X</string>
    <string>utf8</string>
    <string>{escape(str(script))}</string>
{"".join(f"    <string>{a}</string>{chr(10)}" for a in _run_args(keep_pins, skip_refresh))}  </array>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>{minute}</integer></dict>
  <key>RunAtLoad</key><false/>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>/dev/null</string>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
</dict>
</plist>
"""


def schtasks_xml(
    python: Path,
    script: Path,
    hour: int,
    minute: int,
    start: _dt.date,
    keep_pins: bool = False,
    skip_refresh: bool = False,
) -> str:
    """The daily task as a Task Scheduler definition. Unlike `schtasks /SC
    DAILY`, it can set StartWhenAvailable: a PC that is off or asleep at HH:MM
    runs the job once it is back, instead of skipping that day."""
    command = escape(str(python))
    arguments = escape(
        subprocess.list2cmdline(
            ["-I", "-X", "utf8", str(script), *_run_args(keep_pins, skip_refresh)]
        )
    )
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>roadmodel-update: upgrade roadmodel in every registered project</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start.isoformat()}T{hour:02d}:{minute:02d}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>{arguments}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def _next_start(hour: int, minute: int, now: Optional[_dt.datetime] = None) -> _dt.date:
    """Today if HH:MM is still ahead, else tomorrow — a start boundary already
    in the past must not read as a missed run to catch up on."""
    now = now or _dt.datetime.now()
    if (now.hour, now.minute) < (hour, minute):
        return now.date()
    return now.date() + _dt.timedelta(days=1)


def schtasks_create_argv(
    python: Path,
    script: Path,
    hour: int,
    minute: int,
    keep_pins: bool = False,
    skip_refresh: bool = False,
) -> list[str]:
    # /TR takes one command string; inner quotes protect paths with spaces.
    return [
        "schtasks", "/Create", "/F",
        "/TN", TASK_NAME,
        "/SC", "DAILY",
        "/ST", f"{hour:02d}:{minute:02d}",
        "/TR", subprocess.list2cmdline(
            [str(python), "-I", "-X", "utf8", str(script), *_run_args(keep_pins, skip_refresh)]
        ),
    ]  # fmt: skip


def cron_line(
    python: Path,
    script: Path,
    hour: int,
    minute: int,
    keep_pins: bool = False,
    skip_refresh: bool = False,
) -> str:
    command = shlex.join(
        [str(python), "-I", "-X", "utf8", str(script), *_run_args(keep_pins, skip_refresh)]
    ).replace("%", r"\%")
    return f"{minute} {hour} * * * {command}  # {SCHEDULE_LABEL}"


def _sys(argv: list[str], stdin: Optional[str] = None) -> subprocess.CompletedProcess[str]:
    """Run a fixed-argv system tool (launchctl / schtasks / crontab); never a shell."""
    return subprocess.run(  # noqa: S603 — argv is a literal list built here, not user input
        argv, input=stdin, capture_output=True, text=True
    )


def _launchd_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{SCHEDULE_LABEL}.plist"


def _crontab_without_ours() -> list[str]:
    current = _sys(["crontab", "-l"])
    text = current.stdout if current.returncode == 0 else ""
    return [ln for ln in text.splitlines() if SCHEDULE_LABEL not in ln]


def _install_windows_task(
    python: Path,
    script: Path,
    hour: int,
    minute: int,
    stamp: str,
    dry_run: bool,
    keep_pins: bool = False,
    skip_refresh: bool = False,
) -> str:
    caught_up = (
        f"Task Scheduler task {TASK_NAME} — {stamp}; a missed start runs when the PC is back"
    )
    if dry_run:
        return caught_up
    definition = CONFIG_DIR / "schedule-task.xml"
    # schtasks reads a task definition as UTF-16, which is what it declares.
    _replace_bytes(
        definition,
        schtasks_xml(
            python, script, hour, minute, _next_start(hour, minute), keep_pins, skip_refresh
        ).encode("utf-16"),
    )
    try:
        cp = _sys(["schtasks", "/Create", "/F", "/TN", TASK_NAME, "/XML", str(definition)])
    finally:
        definition.unlink(missing_ok=True)
    if cp.returncode == 0:
        return caught_up
    # A Task Scheduler that refuses the definition still takes the plain daily
    # task; it just skips a day the PC was off at HH:MM.
    refused = (cp.stderr or cp.stdout).strip()
    cp = _sys(schtasks_create_argv(python, script, hour, minute, keep_pins, skip_refresh))
    if cp.returncode != 0:
        raise SystemExit(f"schtasks failed: {cp.stderr.strip() or cp.stdout.strip()}")
    return (
        f"Task Scheduler task {TASK_NAME} — {stamp}; no catch-up after a missed start "
        f"(the full definition was refused: {refused})"
    )


def install_schedule(
    when: str, dry_run: bool = False, keep_pins: bool = False, skip_refresh: bool = False
) -> str:
    """Register a daily run of the launcher for the current user. Returns a
    one-line description of what was (or would be) installed."""
    hour, minute = _parse_time(when)
    python = _launcher_python()
    if WINDOWS:
        python = _windowless(python)
    script = _install_launcher(dry_run)
    if not dry_run:
        _private_dir(CONFIG_DIR)
    stamp = f"daily at {hour:02d}:{minute:02d} via {python} {script} (log: {LOG_FILE})"

    if sys.platform == "darwin":
        plist = _launchd_plist_path()
        if dry_run:
            return f"launchd agent {plist} — {stamp}"
        plist.parent.mkdir(parents=True, exist_ok=True)
        domain = f"gui/{os.getuid()}"
        _sys(["launchctl", "bootout", f"{domain}/{SCHEDULE_LABEL}"])  # ok if not loaded
        _replace_bytes(
            plist,
            launchd_plist(python, script, hour, minute, LOG_FILE, keep_pins, skip_refresh).encode(
                "utf-8"
            ),
        )
        cp = _sys(["launchctl", "bootstrap", domain, str(plist)])
        if cp.returncode != 0:
            raise SystemExit(
                f"launchctl bootstrap failed: {cp.stderr.strip() or cp.stdout.strip()}"
            )
        return f"launchd agent {plist} — {stamp}"

    if WINDOWS:
        return _install_windows_task(
            python, script, hour, minute, stamp, dry_run, keep_pins, skip_refresh
        )

    line = cron_line(python, script, hour, minute, keep_pins, skip_refresh)
    if dry_run:
        return f"crontab entry — {stamp}\n  {line}"
    cp = _sys(["crontab", "-"], stdin="\n".join(_crontab_without_ours() + [line]) + "\n")
    if cp.returncode != 0:
        raise SystemExit(f"crontab failed: {cp.stderr.strip()}")
    return f"crontab entry — {stamp}"


def uninstall_schedule(dry_run: bool = False) -> str:
    if sys.platform == "darwin":
        plist = _launchd_plist_path()
        if not dry_run:
            _sys(["launchctl", "bootout", f"gui/{os.getuid()}/{SCHEDULE_LABEL}"])
            plist.unlink(missing_ok=True)
        return f"removed launchd agent {plist}"
    if WINDOWS:
        if not dry_run:
            _sys(["schtasks", "/Delete", "/F", "/TN", TASK_NAME])
        return f"removed Task Scheduler task {TASK_NAME}"
    if not dry_run:
        _sys(["crontab", "-"], stdin="\n".join(_crontab_without_ours()) + "\n")
    return "removed crontab entry"


def _sync_argv(python: Path, script: Path) -> list[str]:
    return [str(python), "-I", "-X", "utf8", str(script), "--sync-checkouts", "--log"]


def sync_launchd_plist(python: Path, script: Path, minutes: int) -> str:
    """The checkout sync as a launchd agent that starts every ``minutes``."""
    args = "".join(f"    <string>{escape(a)}</string>\n" for a in _sync_argv(python, script))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{SYNC_LABEL}</string>
  <key>ProgramArguments</key>
  <array>
{args}  </array>
  <key>StartInterval</key><integer>{minutes * 60}</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>/dev/null</string>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
</dict>
</plist>
"""


def sync_schtasks_argv(python: Path, script: Path, minutes: int) -> list[str]:
    """The checkout sync as a Task Scheduler task that repeats every
    ``minutes`` while the user is logged on (git reads their credentials)."""
    return [
        "schtasks", "/Create", "/F",
        "/TN", SYNC_TASK,
        "/SC", "MINUTE",
        "/MO", str(minutes),
        "/TR", subprocess.list2cmdline(_sync_argv(python, script)),
    ]  # fmt: skip


def sync_cron_line(python: Path, script: Path, minutes: int) -> str:
    command = shlex.join(_sync_argv(python, script)).replace("%", r"\%")
    return f"*/{minutes} * * * * {command}  # {SYNC_LABEL}"


def install_sync_schedule(minutes: int, dry_run: bool = False) -> str:
    """Register the checkout sync to run every ``minutes`` for this user."""
    if not 1 <= minutes <= 1440:
        raise SystemExit("--install-sync-schedule: minutes must be 1–1440")
    python = _launcher_python()
    if WINDOWS:
        python = _windowless(python)
    script = _install_launcher(dry_run)
    stamp = f"every {minutes} min via {python} {script} --sync-checkouts (log: {LOG_FILE})"
    if sys.platform == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / f"{SYNC_LABEL}.plist"
        if dry_run:
            return f"launchd agent {plist} — {stamp}"
        plist.parent.mkdir(parents=True, exist_ok=True)
        domain = f"gui/{os.getuid()}"
        _sys(["launchctl", "bootout", f"{domain}/{SYNC_LABEL}"])  # ok if not loaded
        _replace_bytes(plist, sync_launchd_plist(python, script, minutes).encode("utf-8"))
        cp = _sys(["launchctl", "bootstrap", domain, str(plist)])
        if cp.returncode != 0:
            raise SystemExit(
                f"launchctl bootstrap failed: {cp.stderr.strip() or cp.stdout.strip()}"
            )
        return f"launchd agent {plist} — {stamp}"
    if WINDOWS:
        if dry_run:
            return f"Task Scheduler task {SYNC_TASK} — {stamp}"
        cp = _sys(sync_schtasks_argv(python, script, minutes))
        if cp.returncode != 0:
            raise SystemExit(f"schtasks failed: {cp.stderr.strip() or cp.stdout.strip()}")
        return f"Task Scheduler task {SYNC_TASK} — {stamp}"
    line = sync_cron_line(python, script, minutes)
    if dry_run:
        return f"crontab entry — {stamp}\n  {line}"
    current = _sys(["crontab", "-l"])
    kept = [
        ln
        for ln in (current.stdout if current.returncode == 0 else "").splitlines()
        if SYNC_LABEL not in ln
    ]
    cp = _sys(["crontab", "-"], stdin="\n".join(kept + [line]) + "\n")
    if cp.returncode != 0:
        raise SystemExit(f"crontab failed: {cp.stderr.strip()}")
    return f"crontab entry — {stamp}"


def uninstall_sync_schedule(dry_run: bool = False) -> str:
    if sys.platform == "darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / f"{SYNC_LABEL}.plist"
        if not dry_run:
            _sys(["launchctl", "bootout", f"gui/{os.getuid()}/{SYNC_LABEL}"])
            plist.unlink(missing_ok=True)
        return f"removed launchd agent {plist}"
    if WINDOWS:
        if not dry_run:
            _sys(["schtasks", "/Delete", "/F", "/TN", SYNC_TASK])
        return f"removed Task Scheduler task {SYNC_TASK}"
    if not dry_run:
        current = _sys(["crontab", "-l"])
        kept = [
            ln
            for ln in (current.stdout if current.returncode == 0 else "").splitlines()
            if SYNC_LABEL not in ln
        ]
        _sys(["crontab", "-"], stdin="\n".join(kept) + "\n")
    return "removed crontab entry"


# --------------------------------------------------------------------------
# Checkout sync
# --------------------------------------------------------------------------
# The operator reads roadmaps in each project's own checkout. A roadmap change
# merged on GitHub (a fleet `roadmodel relayout`, a refresh, a step run on the
# other machine) reached that checkout only after a manual `git pull`, so the
# editor kept showing the old version (2026-10-25). --sync-checkouts runs on
# its own schedule (every SYNC_MINUTES) and at the end of every full run, and
# only ever moves a checkout where nothing can be lost:
# - on its default branch: `git merge --ff-only`, never a merge commit, rebase,
#   stash, reset or clean, and untracked files are never touched;
# - detached (a tree kept "detached at origin/main" because another tree holds
#   main, as a dev tree beside a production one is): moved to origin/<default> only when its
#   HEAD is already in origin's history, so no commit is left behind;
# - on a step branch: returned to the default branch only once that branch is
#   gone from origin AND a merged PR's head is exactly the local tip, so every
#   commit on it has landed; the branch itself is kept. A branch still on
#   origin, never pushed, or with commits after its PR merged is an agent's
#   work in progress and is left alone;
# - local commits, a merge/rebase/cherry-pick in progress, uncommitted changes
#   to tracked files (outside a branch that only fast-forwards: to a file the
#   update changes), or a pin (a `roadmodel-pinned` file in the checkout's git
#   dir) leave the checkout as it is. Regenerated planning/ kit files give way.
# Detached trees and parked step branches were skipped outright until
# 2026-11-29, and an operator again read "Not started" for a step whose PR had
# merged: a detached dev tree, and five projects left on merged step branches.
#
# Besides the registry's projects, the sync keeps the checkouts listed in
# checkouts.txt current (FOLLOW_FILE; --follow-checkout adds one): linked
# worktrees an operator reads roadmaps in that are not projects of their own,
# so the daily run does not export a kit into them.
#
# An editable roadmodel install serves the checkout's code, but its data comes
# from src/roadmodel/data/, copies of docs/ that only a build writes. So a
# checkout at main could answer from an old catalog (2026-12-15: an MCP server
# on 0.2.129 still listed a retired model). Once a checkout is current, the
# sync rewrites any copy that differs from its docs/ file (refresh_bundle).

SYNC_GIT_TIMEOUT = 120
SYNC_PIN = "roadmodel-pinned"  # in a checkout's own git dir: the sync never moves it
FOLLOW_FILE = "checkouts.txt"  # under CONFIG_DIR: extra checkouts the sync keeps current
_SYNC_BUSY = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


@dataclass(frozen=True)
class SyncOutcome:
    """What one checkout's sync did: `updated`, `current`, `skipped` (left
    alone on purpose) or `failed` (git could not do what was asked)."""

    path: Path
    state: str
    detail: str

    def line(self) -> str:
        return f"{self.path.name}: {self.state} — {self.detail}"


def _checkout_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 — fixed git argv, paths from the registry
        ["git", "-C", str(repo), *args],  # noqa: S607 — git resolved on PATH, as elsewhere
        capture_output=True,
        text=True,
        timeout=SYNC_GIT_TIMEOUT,
    )


def _first_line(cp: subprocess.CompletedProcess[str]) -> str:
    text = (cp.stderr or cp.stdout or "").strip()
    return text.splitlines()[0] if text else f"exit {cp.returncode}"


def default_branch(repo: Path) -> Optional[str]:
    """The remote's default branch as this clone knows it (`origin/HEAD`),
    else whichever of main and master origin has; None when neither."""
    cp = _checkout_git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    name = cp.stdout.strip()
    if cp.returncode == 0 and name.startswith("origin/"):
        return name[len("origin/") :]
    for branch in ("main", "master"):
        ref = f"refs/remotes/origin/{branch}"
        if _checkout_git(repo, "rev-parse", "--verify", "--quiet", ref).returncode == 0:
            return branch
    return None


def _checkout_git_dir(repo: Path) -> Optional[Path]:
    """This checkout's own git dir (a linked worktree's, not the shared one)."""
    cp = _checkout_git(repo, "rev-parse", "--git-dir")
    if cp.returncode != 0:
        return None
    git_dir = Path(cp.stdout.strip())
    return git_dir if git_dir.is_absolute() else repo / git_dir


def _checkout_busy(repo: Path) -> bool:
    git_dir = _checkout_git_dir(repo)
    if git_dir is None:
        return False
    markers = (*_SYNC_BUSY, "index.lock")
    return any((git_dir / marker).exists() for marker in markers)


def _checkout_pinned(repo: Path) -> bool:
    """A `roadmodel-pinned` file in the checkout's own git dir: a tree some
    other tool moves on purpose (a run tree advanced only by its own
    script), which the sync must never move."""
    git_dir = _checkout_git_dir(repo)
    return git_dir is not None and (git_dir / SYNC_PIN).exists()


def _regenerated(path: str) -> bool:
    """A planning/ kit file the daily run re-exports (the personal
    user-context copy is not regenerated text)."""
    return path.startswith("planning/") and path != "planning/user-context.md"


def _tracked_edits(repo: Path) -> Optional[list[str]]:
    """Tracked files that differ from HEAD (staged or not); None when git
    cannot tell."""
    cp = _checkout_git(repo, "diff", "--name-only", "-z", "HEAD")
    if cp.returncode != 0:
        return None
    return sorted(filter(None, cp.stdout.split("\0")))


def _is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return _checkout_git(repo, "merge-base", "--is-ancestor", older, newer).returncode == 0


def _merged_pr_heads(repo: Path, branch: str) -> Optional[list[tuple[int, str]]]:
    """Merged PRs from ``branch`` as (number, head commit), or None when gh
    cannot tell (not installed, not signed in, offline)."""
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        cp = subprocess.run(  # noqa: S603 — gh resolved from PATH, literal argv
            [gh, "pr", "list", "--head", branch, "--state", "merged", "--limit", "20"]
            + ["--json", "number,headRefOid"],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SYNC_GIT_TIMEOUT,
        )
        if cp.returncode != 0:
            return None
        return [(int(pr["number"]), str(pr["headRefOid"])) for pr in json.loads(cp.stdout or "[]")]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def _branch_elsewhere(repo: Path, branch: str) -> bool:
    """True when another worktree of this repo has ``branch`` checked out."""
    cp = _checkout_git(repo, "worktree", "list", "--porcelain")
    if cp.returncode != 0:
        return False
    here = _checkout_git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    tree = ""
    for line in cp.stdout.splitlines():
        if line.startswith("worktree "):
            tree = line[len("worktree ") :]
        elif line == f"branch refs/heads/{branch}" and Path(tree) != Path(here):
            return True
    return False


def _kit_clash(repo: Path, default: str) -> list[str]:
    """The regenerated kit files that stand between ``repo`` and a
    fast-forward: uncommitted edits under planning/ to files the incoming
    commits also change. Empty when nothing clashes, or when any other edit
    clashes too, since then the fast-forward is blocked anyway.

    The daily run re-exports planning/, roadmodel's kit, into every checkout,
    and a merged roadmap refresh commits its own export of the same files, so
    the two differ only in regenerated text (2026-10-29: one catalog line).
    The personal user-context copy is not regenerated text: it never gives way."""
    incoming = _checkout_git(repo, "diff", "--name-only", "-z", f"HEAD...origin/{default}")
    local = _checkout_git(repo, "diff", "--name-only", "-z", "HEAD")
    if incoming.returncode != 0 or local.returncode != 0:
        return []
    clash = sorted(
        set(filter(None, incoming.stdout.split("\0"))) & set(filter(None, local.stdout.split("\0")))
    )
    regenerated = all(
        path.startswith("planning/") and path != "planning/user-context.md" for path in clash
    )
    return clash if regenerated else []


def sync_checkout(repo: Path, *, dry_run: bool = False) -> SyncOutcome:
    """Bring ``repo`` to ``origin/<default branch>`` when nothing of its own
    would be lost; otherwise leave it and say why. On the default branch it
    fast-forwards; detached, it follows origin (_follow_detached); on a step
    branch whose PR has merged, it returns to the default branch
    (_leave_merged_branch). Regenerated planning/ kit edits give way
    (_kit_clash)."""
    repo = Path(repo)
    if not (repo / ".git").exists():
        return SyncOutcome(repo, "skipped", "not a git checkout")
    if _checkout_pinned(repo):
        return SyncOutcome(repo, "skipped", f"pinned ({SYNC_PIN} in its git dir)")
    head = _checkout_git(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    branch = head.stdout.strip() if head.returncode == 0 else ""
    if _checkout_busy(repo):
        return SyncOutcome(repo, "skipped", "a merge, rebase or cherry-pick is in progress")
    default = default_branch(repo)
    if default is None:
        return SyncOutcome(repo, "skipped", "origin has no main or master")
    if not branch:
        return _follow_detached(repo, default, dry_run)
    if branch != default:
        return _leave_merged_branch(repo, branch, default, dry_run)
    fetched = _checkout_git(repo, "fetch", "--quiet", "origin", default)
    if fetched.returncode != 0:
        return SyncOutcome(repo, "failed", f"fetch failed: {_first_line(fetched)}")
    counts = _checkout_git(repo, "rev-list", "--left-right", "--count", f"HEAD...origin/{default}")
    if counts.returncode != 0:
        return SyncOutcome(repo, "failed", f"cannot compare with origin: {_first_line(counts)}")
    ahead, behind = (int(n) for n in counts.stdout.split())
    if behind == 0:
        return SyncOutcome(repo, "current", f"{default} is up to date")
    if ahead:
        return SyncOutcome(
            repo, "skipped", f"{ahead} local commit(s) on {default} not on origin; not touched"
        )
    kit = _kit_clash(repo, default)
    kit_note = (
        f"; {len(kit)} regenerated planning/ kit file(s) took the merged copy"
        " (the daily run re-exports the kit)"
        if kit
        else ""
    )
    if dry_run:
        return SyncOutcome(repo, "updated", f"would fast-forward {behind} commit(s){kit_note}")
    if kit:
        restored = _checkout_git(repo, "checkout", "HEAD", "--", *kit)
        if restored.returncode != 0:
            return SyncOutcome(
                repo, "failed", f"could not set aside kit edits: {_first_line(restored)}"
            )
    merged = _checkout_git(repo, "merge", "--ff-only", "--quiet", f"origin/{default}")
    if merged.returncode != 0:
        return SyncOutcome(
            repo,
            "skipped",
            f"{behind} commit(s) behind, but local changes block a fast-forward: "
            f"{_first_line(merged)}",
        )
    sha = _checkout_git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    return SyncOutcome(repo, "updated", f"fast-forwarded {behind} commit(s) to {sha}{kit_note}")


def _move(
    repo: Path,
    default: str,
    steps: list[list[str]],
    plan: str,
    dry_run: bool,
) -> SyncOutcome:
    """Run ``steps`` (git argv) to move a detached or merged checkout, once
    no tracked file but a regenerated kit file differs from HEAD; ``plan``
    says what moves, in the past tense."""
    edits = _tracked_edits(repo)
    if edits is None:
        return SyncOutcome(repo, "failed", "cannot read its local changes")
    own = [path for path in edits if not _regenerated(path)]
    if own:
        return SyncOutcome(
            repo, "skipped", f"uncommitted edits to {len(own)} tracked file(s); not touched"
        )
    kit = _kit_clash(repo, default)
    kit_note = (
        f"; {len(kit)} regenerated planning/ kit file(s) took the merged copy"
        " (the daily run re-exports the kit)"
        if kit
        else ""
    )
    if dry_run:
        return SyncOutcome(repo, "updated", f"would have {plan}{kit_note}")
    if kit:
        restored = _checkout_git(repo, "checkout", "HEAD", "--", *kit)
        if restored.returncode != 0:
            return SyncOutcome(
                repo, "failed", f"could not set aside kit edits: {_first_line(restored)}"
            )
    for argv in steps:
        done = _checkout_git(repo, *argv)
        if done.returncode != 0:
            return SyncOutcome(
                repo, "skipped", f"could not finish ({' '.join(argv[:2])}): {_first_line(done)}"
            )
    sha = _checkout_git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    return SyncOutcome(repo, "updated", f"{plan}, now at {sha}{kit_note}")


def _follow_detached(repo: Path, default: str, dry_run: bool) -> SyncOutcome:
    """A detached checkout follows ``origin/<default>`` when its HEAD is
    already in origin's history: nothing of its own is left behind."""
    fetched = _checkout_git(repo, "fetch", "--quiet", "origin", default)
    if fetched.returncode != 0:
        return SyncOutcome(repo, "failed", f"fetch failed: {_first_line(fetched)}")
    target = f"origin/{default}"
    if not _is_ancestor(repo, "HEAD", target):
        return SyncOutcome(repo, "skipped", f"detached at a commit {target} lacks; not touched")
    count = _checkout_git(repo, "rev-list", "--count", f"HEAD..{target}")
    if count.returncode != 0:
        return SyncOutcome(repo, "failed", f"cannot compare with origin: {_first_line(count)}")
    behind = int(count.stdout.strip() or 0)
    if behind == 0:
        return SyncOutcome(repo, "current", f"detached at {target}, up to date")
    return _move(
        repo,
        default,
        [["checkout", "--quiet", "--detach", target]],
        f"moved the detached HEAD {behind} commit(s) to {target}",
        dry_run,
    )


def _leave_merged_branch(repo: Path, branch: str, default: str, dry_run: bool) -> SyncOutcome:
    """A checkout parked on a step branch returns to ``default`` once the
    branch is gone from origin and a merged PR's head is its exact tip."""
    parked = SyncOutcome(repo, "skipped", f"on {branch}; it gets {default} when it rebases")
    # The branch's configured upstream, which outlives `git fetch --prune`
    # (an agent's cleanup removes the remote-tracking ref, not this).
    remote = _checkout_git(repo, "config", "--get", f"branch.{branch}.remote").stdout.strip()
    merge = _checkout_git(repo, "config", "--get", f"branch.{branch}.merge").stdout.strip()
    if remote != "origin" or not merge.startswith("refs/heads/"):
        return parked  # never pushed: work in progress
    name = merge[len("refs/heads/") :]
    listed = _checkout_git(repo, "ls-remote", "--heads", "origin", name)
    if listed.returncode != 0:
        return SyncOutcome(
            repo, "failed", f"cannot ask origin about {branch}: {_first_line(listed)}"
        )
    if listed.stdout.strip():
        return parked  # still on origin: its PR is open, or was closed unmerged
    tip = _checkout_git(repo, "rev-parse", "HEAD").stdout.strip()
    merged = _merged_pr_heads(repo, name)
    if merged is None:
        return SyncOutcome(
            repo,
            "skipped",
            f"on {branch}, gone from origin; gh cannot say whether it merged, so not touched",
        )
    number = next((n for n, head in merged if head == tip), None)
    if number is None:
        return SyncOutcome(
            repo,
            "skipped",
            f"on {branch}, gone from origin, but no merged PR ends at its tip; not touched",
        )
    fetched = _checkout_git(repo, "fetch", "--quiet", "origin", default)
    if fetched.returncode != 0:
        return SyncOutcome(repo, "failed", f"fetch failed: {_first_line(fetched)}")
    target = f"origin/{default}"
    local = f"refs/heads/{default}"
    if _branch_elsewhere(repo, default):
        steps = [["checkout", "--quiet", "--detach", target]]
        where = f"{target} (detached: another tree holds {default})"
    elif _checkout_git(repo, "rev-parse", "--verify", "--quiet", local).returncode != 0:
        steps = [["checkout", "--quiet", "-b", default, "--track", target]]
        where = default
    elif _is_ancestor(repo, local, target):
        steps = [["checkout", "--quiet", default], ["merge", "--ff-only", "--quiet", target]]
        where = default
    else:
        return SyncOutcome(
            repo,
            "skipped",
            f"{branch} merged (PR #{number}), but local {default} has commits origin lacks; "
            "not touched",
        )
    return _move(repo, default, steps, f"left {branch} (merged, PR #{number}) for {where}", dry_run)


def followed_checkouts(file: Optional[Path] = None) -> list[Path]:
    """The extra checkouts the sync keeps current: one path per line of
    checkouts.txt, `#` starting a comment."""
    path = file if file is not None else CONFIG_DIR / FOLLOW_FILE
    if not path.is_file():
        return []
    out: list[Path] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.split("#", 1)[0].strip()
        if text:
            out.append(Path(text).expanduser())
    return out


def follow_checkouts(paths: list[str], dry_run: bool = False) -> list[str]:
    """Add ``paths`` to checkouts.txt (each once), one line of output each."""
    file = CONFIG_DIR / FOLLOW_FILE
    known = {str(p.resolve()).lower() for p in followed_checkouts(file)}
    lines: list[str] = []
    added: list[str] = []
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if not (path / ".git").exists():
            lines.append(f"{path}: not a git checkout; not followed")
        elif str(path).lower() in known:
            lines.append(f"{path}: already followed")
        else:
            known.add(str(path).lower())
            added.append(str(path))
            lines.append(f"{path}: followed")
    if added and not dry_run:
        file.parent.mkdir(parents=True, exist_ok=True)
        existing = (
            file.read_text(encoding="utf-8")
            if file.is_file()
            else (
                "# Checkouts the roadmodel sync keeps current besides the registered projects:\n"
                "# one path per line (update_projects.py --follow-checkout PATH adds one).\n"
            )
        )
        if existing and not existing.endswith("\n"):
            existing += "\n"
        file.write_text(existing + "\n".join(added) + "\n", encoding="utf-8")
    return lines


def sync_targets(project_paths: list[Path]) -> list[Path]:
    """The registry's projects, then the followed checkouts, each once."""
    seen: set[str] = set()
    out: list[Path] = []
    for path in [*project_paths, *followed_checkouts()]:
        key = str(Path(path).resolve()).lower()
        if key not in seen:
            seen.add(key)
            out.append(Path(path))
    return out


BUILD_HOOK = "hatch_build.py"  # roadmodel's: lists the files its package bundles
BUNDLE_DIR = Path("src", "roadmodel", "data")


def _bundled_docs(hook: Path) -> dict[str, str]:
    """What the build hook bundles (path in the checkout -> bundled name), from
    its BUNDLED_DOCS (paths under docs/) and BUNDLED_FILES (any other), read as
    literals: the checkout's code is never run. Empty when it has neither."""
    import ast  # here: an import at the top would move a line the security scan pins

    roots = {"BUNDLED_DOCS": "docs/", "BUNDLED_FILES": ""}
    bundled: dict[str, str] = {}
    for node in ast.parse(hook.read_text(encoding="utf-8")).body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id in roots
            and node.value is not None
        ):
            docs = ast.literal_eval(node.value)
            if not isinstance(docs, dict):
                raise ValueError(f"{node.target.id} is not a mapping")
            root = roots[node.target.id]
            bundled.update({f"{root}{source}": str(name) for source, name in docs.items()})
    return bundled


def refresh_bundle(repo: Path, *, dry_run: bool = False) -> str:
    """Bring the data an editable roadmodel install of ``repo`` reads up to
    the checkout's own: rewrite each bundled copy that differs. Returns what
    to add to the checkout's line, empty when there is nothing to do.

    Only for a roadmodel checkout where a build has already written the copies
    and git tracks none of them; any other checkout is left alone. A problem
    is reported, never raised: the checkout itself is already current."""
    hook, bundle = repo / BUILD_HOOK, repo / BUNDLE_DIR
    if not hook.is_file() or not bundle.is_dir():
        return ""
    tracked = _checkout_git(repo, "ls-files", "--", BUNDLE_DIR.as_posix())
    if tracked.returncode != 0 or tracked.stdout.strip():
        return ""
    try:
        safe = _support("private_files").safe_destination  # inside repo, through no link
        stale = []
        for source, name in _bundled_docs(hook).items():
            src = safe(repo, Path(source))
            dest = safe(repo, BUNDLE_DIR / name)
            if not dest.is_file() or dest.read_bytes() != src.read_bytes():
                stale.append((src, dest, safe(repo, BUNDLE_DIR / f"{name}.sync")))
        if stale and not dry_run:
            for src, dest, partial in stale:
                shutil.copy2(src, partial)  # as the build does: the source's mtime and mode
                os.replace(partial, dest)  # a reader sees the old file or the new one
    except (OSError, ValueError, SyntaxError, RuntimeError) as exc:
        return f"bundled data not refreshed: {exc}"
    if not stale:
        return ""
    return f"{'would refresh' if dry_run else 'refreshed'} {len(stale)} bundled data file(s)"


def sync_checkouts(paths: list[Path], dry_run: bool = False) -> list[str]:
    """:func:`sync_checkout` for each checkout, one line each, then
    :func:`refresh_bundle` where the checkout is current; a git that hangs or
    is missing fails that checkout only."""
    lines = []
    for repo in paths:
        try:
            outcome = sync_checkout(repo, dry_run=dry_run)
            if outcome.state in ("current", "updated"):
                note = refresh_bundle(Path(repo), dry_run=dry_run)
                if note:
                    outcome = replace(outcome, detail=f"{outcome.detail}; {note}")
            lines.append(outcome.line())
        except (OSError, subprocess.SubprocessError) as exc:
            lines.append(SyncOutcome(Path(repo), "failed", f"git did not run: {exc}").line())
    return lines


class _Tee:
    """Write to the console and append to the log (scheduled runs)."""

    def __init__(self, *streams: object) -> None:
        # pythonw.exe has no console stream (sys.__stdout__ is None).
        self._streams = tuple(s for s in streams if s is not None)

    def write(self, data: str) -> int:
        for s in self._streams:
            s.write(data)  # type: ignore[attr-defined]
        return len(data)

    def flush(self) -> None:
        for s in self._streams:
            s.flush()  # type: ignore[attr-defined]


def _open_log() -> object:
    try:
        _private_dir(CONFIG_DIR)
        # A handed-over run continues the section its launcher opened.
        handed_over = bool(os.environ.get(DELEGATED_ENV))
        if not handed_over and LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
            tail = LOG_FILE.read_bytes()[-LOG_MAX_BYTES // 5 :]
            _replace_bytes(LOG_FILE, tail)
        fh = _support("private_files").open_private_append(LOG_FILE)
        if not handed_over:
            fh.write(f"\n===== {_dt.datetime.now().isoformat(timespec='seconds')} =====\n")
        return fh
    except (OSError, ValueError):
        raise RuntimeError(
            "Private log cannot be opened safely; repair its permissions before retrying."
        ) from None


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _table(results: list[Result]) -> str:
    rows = [("project", "env", "before", "after", "kit", "status")]
    for r in results:
        env = f"{r.env.kind}:{r.env.label}" if r.env else "?"
        status = "ok" if r.ok else "FAILED"
        rows.append((r.entry.name, env, r.before, r.after, r.kit, status))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for n, row in enumerate(rows):
        lines.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
        if n == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)


# --------------------------------------------------------------------------
# User-context sync: ONE source of truth, carried to every other machine.
#
# The user-context is the operator's own state — what they pay for, which pool
# is exhausted — and it changes whenever a cap binds. Two machines each holding
# a hand-copied file drift apart on the first edit (2026-09-22: three manual
# paste-transfers in one day). So one machine is the SOURCE — it publishes its
# file to a PRIVATE GitHub repo — and every other machine is a REPLICA that
# pulls it before refreshing its kits, so both plan against the same context.
#
# The repo is private because this file is personal (subscriptions, account
# names); it must never reach the public roadmodel repo. What travels is
# markdown DATA read by the selector — it is written, never executed.
# --------------------------------------------------------------------------

CONTEXT_SYNC_CONFIG = CONFIG_DIR / "context-sync.json"
CONTEXT_CLONE = CONFIG_DIR / "context-repo"
USER_CONTEXT = CONFIG_DIR / "user-context.md"
CONTEXT_FILE = "user-context.md"
_REPO_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")


def _context_repo(value: str) -> str:
    """One GitHub repository identity, with no local paths or URL credentials."""
    if not isinstance(value, str) or any(ord(c) < 33 or ord(c) == 127 for c in value):
        raise ValueError("Unsupported context repository.")
    candidate = value
    if value.startswith("git@github.com:"):
        candidate = value[len("git@github.com:") :]
    elif "://" in value:
        parsed = urlsplit(value)
        if (
            parsed.hostname != "github.com"
            or parsed.port is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Unsupported context repository.")
        if parsed.scheme == "https":
            if parsed.username is not None or parsed.password is not None:
                raise ValueError("Unsupported context repository.")
        elif parsed.scheme == "ssh":
            if parsed.username != "git" or parsed.password is not None:
                raise ValueError("Unsupported context repository.")
        else:
            raise ValueError("Unsupported context repository.")
        candidate = parsed.path.removeprefix("/")
    if candidate.endswith(".git"):
        candidate = candidate[:-4]
    if not _REPO_SLUG_RE.fullmatch(candidate):
        raise ValueError("Unsupported context repository.")
    return candidate.lower()


def _context_visibility(repo: str) -> bool:
    """Require authenticated, exact-identity PRIVATE metadata before carrying bytes."""
    try:
        gh = shutil.which("gh")
        if not gh:
            return False
        result = subprocess.run(  # noqa: S603 — fixed gh API, canonical repository
            [gh, "api", "--hostname", "github.com", f"repos/{repo}"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            return False
        data = json.loads(result.stdout)
        return (
            isinstance(data, dict)
            and data.get("private") is True
            and data.get("visibility") == "private"
            and isinstance(data.get("full_name"), str)
            and data["full_name"].lower() == repo
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def _context_destination(repo: str) -> Optional[str]:
    """Validate effective Git URL rewrites, configured transports and current branch."""
    for args in (
        ("remote", "get-url", "--all", "origin"),
        ("remote", "get-url", "--push", "--all", "origin"),
    ):
        result = _git(*args, cwd=CONTEXT_CLONE)
        values = result.stdout.splitlines()
        if result.returncode or len(values) != 1 or _context_repo(values[0]) != repo:
            return None
    result = _git("symbolic-ref", "--quiet", "--short", "HEAD", cwd=CONTEXT_CLONE)
    branch = result.stdout.strip()
    if result.returncode or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", branch):
        return None
    if _git("check-ref-format", "--branch", branch, cwd=CONTEXT_CLONE).returncode:
        return None
    for name in (f"branch.{branch}.remote", f"branch.{branch}.pushRemote", "remote.pushDefault"):
        result = _git("config", "--get-all", name, cwd=CONTEXT_CLONE)
        if result.returncode not in (0, 1) or any(
            v != "origin" for v in result.stdout.splitlines()
        ):
            return None
    return branch


def _git(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    argv = ["git", *args]  # noqa: S607 — git resolved from PATH, like every other git call
    return subprocess.run(  # noqa: S603 — literal argv built here, no shell
        argv, cwd=cwd, capture_output=True, text=True, timeout=120
    )


def _read_context_config() -> Optional[dict[str, str]]:
    try:
        data = json.loads(CONTEXT_SYNC_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("role") not in ("source", "replica"):
        return None
    return {k: str(v) for k, v in data.items()}


def configure_context_sync(repo: str, source: Optional[str], dry_run: bool = False) -> str:
    """Record this machine's role. `source` given → it publishes that file;
    omitted → it pulls. `repo` identifies a GitHub repository."""
    try:
        repo = _context_repo(repo)
    except ValueError:
        raise SystemExit("--context-sync: expected a canonical GitHub repository.") from None
    cfg: dict[str, str] = {"repo": repo, "role": "replica"}
    if source:
        src = Path(source).expanduser().resolve()
        if not src.is_file():
            raise SystemExit("--context-source: source file is unavailable.")
        cfg.update(role="source", source=str(src))
    if not dry_run:
        _private_dir(CONFIG_DIR)
        _replace_bytes(CONTEXT_SYNC_CONFIG, (json.dumps(cfg, indent=2) + "\n").encode())
    return f"this machine is the user-context {cfg['role'].upper()}; privacy verification required at each sync"


def _ensure_clone(repo: str) -> Optional[str]:
    """Clone only the independently verified GitHub repository through gh."""
    if (CONTEXT_CLONE / ".git").is_dir():
        _private_dir(CONTEXT_CLONE)
        return None
    _private_dir(CONTEXT_CLONE.parent)
    cmd = ["gh", "repo", "clone", repo, str(CONTEXT_CLONE)]
    done = subprocess.run(  # noqa: S603 — literal argv built above from a validated repo, no shell
        cmd, capture_output=True, text=True, timeout=180
    )
    if done.returncode == 0:
        _private_dir(CONTEXT_CLONE)
        return None
    return "clone failed"


def _digest(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()[:8]


def sync_user_context(dry_run: bool = False) -> list[str]:
    """Publish (source) or pull (replica) the user-context. Silent when this
    machine was never configured, so an operator with one machine sees
    nothing new."""
    try:
        return _sync_user_context(dry_run)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return ["user-context sync: SKIPPED (private destination could not be verified)"]


def _sync_user_context(dry_run: bool) -> list[str]:
    cfg = _read_context_config()
    if cfg is None:
        return []
    if dry_run:
        return ["user-context sync: dry run; privacy unverified, nothing sent"]
    repo = _context_repo(cfg["repo"])
    if not _context_visibility(repo):
        return ["user-context sync: SKIPPED (private destination could not be verified)"]
    if CONTEXT_CLONE.exists() and (
        not (CONTEXT_CLONE / ".git").is_dir() or not _context_destination(repo)
    ):
        return ["user-context sync: SKIPPED (clone destination could not be verified)"]
    failed = _ensure_clone(repo)
    if failed:
        return ["user-context sync: SKIPPED (clone failed)"]
    branch = _context_destination(repo)
    if branch is None:
        return ["user-context sync: SKIPPED (clone destination could not be verified)"]
    has_history = _git("rev-parse", "--verify", "HEAD", cwd=CONTEXT_CLONE).returncode == 0
    if has_history:
        pulled = _git("pull", "--ff-only", "--quiet", "origin", branch, cwd=CONTEXT_CLONE)
        if pulled.returncode != 0:
            return ["user-context sync: SKIPPED (pull failed)"]
    carried = CONTEXT_CLONE / CONTEXT_FILE

    if cfg["role"] == "source":
        src = Path(cfg["source"])
        if not src.is_file():
            return ["user-context sync: SKIPPED (source file is unavailable)"]
        out: list[str] = []
        # An edit to a separate copy at the default path would never publish.
        if USER_CONTEXT.exists() and not USER_CONTEXT.is_symlink():
            if USER_CONTEXT.read_bytes() != src.read_bytes():
                out.append(
                    "user-context sync: WARNING default context differs from the source; "
                    "edits to that separate copy are NOT published."
                )
        elif not USER_CONTEXT.exists():
            # Nothing there, or a broken link: publishing still works, but the
            # CLI, the MCP server and every kit export here read no user-context.
            out.append(
                f"user-context sync: WARNING nothing at {USER_CONTEXT}; this machine's CLI, "
                f"MCP server and planning kits read no user-context. Link it to {src}."
            )
        data = src.read_bytes()
        if carried.exists() and carried.read_bytes() == data:
            _replace_bytes(carried, data)
            return [*out, f"user-context sync: source unchanged ({_digest(data)})"]
        _replace_bytes(carried, data)
        steps = (
            ("add", CONTEXT_FILE),
            ("commit", "--quiet", "-m", f"sync user-context {_digest(data)}"),
            ("push", "--quiet", "-u", "origin", f"HEAD:refs/heads/{branch}"),
        )
        for step in steps:
            if step[0] == "push" and (
                not _context_visibility(repo) or _context_destination(repo) != branch
            ):
                return [
                    *out,
                    "user-context sync: SKIPPED (private destination changed before push)",
                ]
            done = _git(*step, cwd=CONTEXT_CLONE)
            if done.returncode != 0:
                return [
                    *out,
                    f"user-context sync: FAILED at git {step[0]}",
                ]
        return [*out, f"user-context sync: published ({_digest(data)})"]

    if not carried.is_file():
        return ["user-context sync: nothing published yet (run the source machine first)"]
    data = carried.read_bytes()
    _replace_bytes(carried, data)
    if USER_CONTEXT.exists() and USER_CONTEXT.read_bytes() == data:
        _replace_bytes(USER_CONTEXT, data)
        return [f"user-context sync: current ({_digest(data)})"]
    if USER_CONTEXT.exists():
        # Keep what is being replaced: a replica should not be edited, but if it
        # was, the edit is recoverable rather than silently gone.
        _replace_bytes(USER_CONTEXT.with_name("user-context.md.prev"), USER_CONTEXT.read_bytes())
    _private_dir(USER_CONTEXT.parent)
    _replace_bytes(USER_CONTEXT, data)
    return [f"user-context sync: pulled ({_digest(data)})"]


# --------------------------------------------------------------------------
# Self-update. The scheduled job runs a copy of this file on disk, and that
# copy used to never change by itself: every fix to the updater meant a manual
# re-fetch on every machine, and a machine nobody re-fetched ran old code
# while reporting success (the Mac, 2026-09-22: 32 KB against a 64 KB main;
# Antigravity, parity and trust had never run there).
#
# So this file also ships INSIDE the roadmodel package, and the copy at
# ~/.config/roadmodel/update_projects.py is a launcher. Each run it upgrades
# roadmodel in a venv of its own (~/.config/roadmodel/venv), replaces itself
# with the copy in that release, and hands the run over to it. What executes
# is always a published release — a signed tag, artifacts with provenance,
# the channel every registered project already upgrades through each
# morning — never whatever happens to be on main. Nothing is fetched from the
# repo and executed. If a step fails, the run carries on with the local copy
# and says why.
# --------------------------------------------------------------------------

UPDATER_VENV = CONFIG_DIR / "venv"
LAUNCHER = CONFIG_DIR / "update_projects.py"
PACKAGED_MODULE = "roadmodel.update_projects"
# Set on the run a launcher hands over to. Its value is the launcher's own
# interpreter, so a schedule installed from inside the venv never points there.
DELEGATED_ENV = "ROADMODEL_UPDATER_LAUNCHER_PYTHON"
MIN_PYTHON = (3, 11)  # roadmodel's requires-python


def _packaged() -> bool:
    return __package__ == "roadmodel"


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def should_self_update(self_path: Optional[Path] = None) -> bool:
    """Only the machine's installed copy hands over. A repo checkout runs its
    own code (development, tests), and neither the packaged copy nor a run
    handed over to it ever hands over again."""
    if _packaged() or os.environ.get(DELEGATED_ENV):
        return False
    return _same_file(self_path or Path(__file__), LAUNCHER)


def _launcher_python() -> Path:
    """The interpreter a schedule runs the launcher with. The launcher is
    stdlib-only, so it needs no venv — and must not use the updater's, or a
    rebuilt venv would take the schedule down with it."""
    handed = os.environ.get(DELEGATED_ENV)
    if handed:
        return Path(handed).resolve()
    return Path(getattr(sys, "_base_executable", "") or sys.executable).resolve()


def _replace_bytes(path: Path, data: bytes) -> None:
    _support("private_files").atomic_private_write(path, data)


def _install_release(here: Path) -> None:
    """Validate one complete release, install resources/companions, then its launcher."""
    files = [
        (_support_path(here, name), LAUNCHER.with_name(name + ".py")) for name in SUPPORT_MODULES
    ]
    files.extend(
        (_data_source(here, name), LAUNCHER.parent / "data" / name)
        for name in (*(name + ".md" for name in COMMANDS), *RULE_KIT_FILES)
    )
    files.append((here, LAUNCHER))
    payloads = []
    for source, target in files:
        if source.is_symlink() or not source.is_file():
            raise RuntimeError("Incomplete released updater; reinstall its wheel")
        data = source.read_bytes()
        if not data:
            raise RuntimeError("Empty released updater resource")
        payloads.append((target, data))
    _private_dir(LAUNCHER.parent)
    safe = _support("private_files")
    for target, _ in payloads:
        safe.safe_destination(LAUNCHER.parent, target.relative_to(LAUNCHER.parent))
    for target, data in payloads:
        safe.atomic_private_write(target, data)


def _install_launcher(dry_run: bool) -> Path:
    here = Path(__file__).resolve()
    if (os.environ.get(DELEGATED_ENV) and not _packaged()) or _same_file(here, LAUNCHER) or dry_run:
        return LAUNCHER
    if _packaged() and not _self_check([str(_launcher_python()), "-I", "-X", "utf8", str(here)]):
        raise RuntimeError("Released launcher does not support the schedule interpreter")
    _install_release(here)
    return LAUNCHER


def _python_ok(python: Path) -> bool:
    """`python` runs and is new enough to install roadmodel."""
    probe = f"import sys; sys.exit(sys.version_info[:2] < {MIN_PYTHON!r})"
    try:
        return _run([str(python), "-I", "-X", "utf8", "-c", probe], timeout=60).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def _venv_base(projects_file: Path) -> Optional[Path]:
    """An interpreter to build the venv from: this one when it is new enough,
    else a registered project's env (each one already runs roadmodel)."""
    if sys.version_info[:2] >= MIN_PYTHON:
        return Path(sys.executable)
    for entry in project_entries(projects_file):
        env, _ = resolve_env(entry)
        if env is not None and _python_ok(env.python):
            return env.python
    return None


def ensure_updater_venv(projects_file: Path) -> tuple[Optional[Path], str]:
    """(the venv's interpreter, "") — or (None, why there is none)."""
    python = _python_path(UPDATER_VENV)
    if python is not None and _python_ok(python):
        return python, ""
    if UPDATER_VENV.exists() and not (UPDATER_VENV / "pyvenv.cfg").is_file():
        return None, f"{UPDATER_VENV} exists but is not a venv; move it aside"
    base = _venv_base(projects_file)
    if base is None:
        return None, f"no Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ to build {UPDATER_VENV} from"
    # --clear also rebuilds a venv whose base interpreter was removed or upgraded.
    try:
        cp = _run(
            [str(base), "-I", "-X", "utf8", "-m", "venv", "--clear", str(UPDATER_VENV)],
            timeout=PIP_TIMEOUT,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return None, f"could not create {UPDATER_VENV}: {exc}"
    python = _python_path(UPDATER_VENV)
    if cp.returncode != 0 or python is None:
        return None, f"could not create {UPDATER_VENV}: {_tail(cp.stderr or cp.stdout, 2)}"
    return python, ""


def _packaged_updater(python: Path) -> Optional[Path]:
    """Where the release installed in that venv keeps this file — None before
    the first release that ships it."""
    probe = (
        "import importlib.util as u, sys; s = u.find_spec('roadmodel.update_projects'); "
        "sys.stdout.write(s.origin if s and s.origin else '')"
    )
    try:
        cp = _run([str(python), "-I", "-X", "utf8", "-c", probe], timeout=60)
    except (subprocess.SubprocessError, OSError):
        return None
    found = cp.stdout.strip()
    return Path(found) if cp.returncode == 0 and found and Path(found).is_file() else None


def _self_check(command: list[str]) -> bool:
    """The updater at `command` loads and builds its CLI on that interpreter."""
    try:
        return _run([*command, "--self-check"], timeout=120).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def _handover(argv: list[str], env: dict[str, str]) -> int:
    done = subprocess.run(argv, env=env)  # noqa: S603 — the updater venv's interpreter, a fixed module
    return done.returncode if done.returncode >= 0 else 1


def self_update(argv: list[str], projects_file: Path) -> Optional[int]:
    """Upgrade the updater venv, refresh this launcher from the release, then
    run that release's updater with `argv` and return its exit code. None
    means: carry on with this local copy (the reason has been printed)."""
    python, why = ensure_updater_venv(projects_file)
    if python is None:
        print(f"*** self-update FAILED: {why}. Running the local copy, which may be out of date.")
        return None
    before = installed_version(python)
    try:
        cp = _run(_pip_upgrade(python), timeout=PIP_TIMEOUT)
        pip_error = "" if cp.returncode == 0 else _tail(cp.stderr or cp.stdout, 2)
    except (subprocess.SubprocessError, OSError) as exc:
        pip_error = str(exc)
    after = installed_version(python)
    packaged = _packaged_updater(python)
    if packaged is None:
        if pip_error:
            print(f"*** self-update FAILED: pip: {pip_error}. Running the local copy.")
        else:
            print(
                f"self-update: roadmodel {after} has no packaged updater yet; running the local copy"
            )
        return None
    if not _self_check([str(python), "-I", "-X", "utf8", "-m", PACKAGED_MODULE]):
        print(
            f"*** self-update FAILED: the updater in roadmodel {after} does not start. "
            "Running the local copy."
        )
        return None

    done = [f"roadmodel {after}" + (f" (was {before})" if before not in ("-", after) else "")]
    if pip_error:
        done.append(f"upgrade failed, so this is the release already installed: {pip_error}")
    try:
        fresh, mine = packaged.read_bytes(), LAUNCHER.read_bytes()
    except OSError:
        fresh = mine = b""
    # The launcher runs on the schedule's interpreter, which may be older than
    # the venv's; replace it only with a copy proven to start there.
    if _self_check([sys.executable, "-I", "-X", "utf8", str(packaged)]):
        _install_release(packaged)
        if fresh != mine:
            done.append("launcher refreshed")
    print(f"self-update: {'; '.join(done)}. Running the updater from that release.")
    sys.stdout.flush()
    sys.stderr.flush()
    env = {**os.environ, DELEGATED_ENV: sys.executable}
    return _handover([str(python), "-I", "-X", "utf8", "-m", PACKAGED_MODULE, *argv], env)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], prog="update_projects.py")
    ap.add_argument(
        "projects", nargs="*", help="project dirs for this run only (default: the registry)"
    )
    ap.add_argument(
        "--projects-file",
        type=Path,
        default=DEFAULT_PROJECTS_FILE,
        help="registry (default: %(default)s)",
    )
    ap.add_argument("--add", nargs="+", metavar="DIR", help="register these project dirs, then run")
    ap.add_argument(
        "--jobs", type=int, default=6, help="environments upgraded at once (default: %(default)s)"
    )
    ap.add_argument("--no-kit", action="store_true", help="do not re-export planning/ kits")
    ap.add_argument(
        "--init-kit", action="store_true", help="export a planning/ kit even where none exists"
    )
    ap.add_argument(
        "--no-commands", action="store_true", help="do not refresh the agents' command files"
    )
    ap.add_argument(
        "--commands-only",
        action="store_true",
        help="refresh the agents' command files (Claude Code / Gemini CLI / Codex / Cursor / OpenCode) and exit",
    )
    ap.add_argument(
        "--agents",
        metavar="LIST",
        help="comma-separated subset of claude,gemini,codex,cursor,opencode to install for (default: detect)",
    )
    ap.add_argument("--dry-run", action="store_true", help="show the plan; change nothing")
    ap.add_argument(
        "--sync-only",
        action="store_true",
        help="repair shared rules/memory locally and on configured peers, without package upgrades or AI calls",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="verify shared context on this machine and configured peers without writing or self-updating",
    )
    ap.add_argument(
        "--local-only", action="store_true", help="operate on this machine only; skip fleet peers"
    )
    ap.add_argument(
        "--install-schedule",
        nargs="?",
        const="09:00",
        metavar="HH:MM",
        help="also register a daily unattended run at HH:MM (default 09:00) for this user",
    )
    ap.add_argument("--uninstall-schedule", action="store_true", help="remove the daily run")
    ap.add_argument(
        "--sync-checkouts",
        action="store_true",
        help=(
            "bring each registered and followed checkout up to origin's default branch "
            "(fast-forward on it; follow it when detached; leave a step branch whose PR "
            "merged), when nothing local would be lost; no package upgrades"
        ),
    )
    ap.add_argument(
        "--follow-checkout",
        nargs="+",
        metavar="DIR",
        help=f"keep these checkouts current too (adds them to {CONFIG_DIR / FOLLOW_FILE}), then exit",
    )
    ap.add_argument(
        "--install-sync-schedule",
        nargs="?",
        type=int,
        const=SYNC_MINUTES,
        metavar="MINUTES",
        help=f"also register --sync-checkouts every MINUTES (default {SYNC_MINUTES})",
    )
    ap.add_argument(
        "--uninstall-sync-schedule", action="store_true", help="remove the checkout sync"
    )
    ap.add_argument("--log", action="store_true", help=f"also append output to {LOG_FILE}")
    ap.add_argument(
        "--no-parity",
        action="store_true",
        help="skip the per-project agent parity (AGENTS.md pointer + exported memory)",
    )
    ap.add_argument(
        "--context-sync",
        metavar="OWNER/REPO",
        help=(
            "sync the user-context through this PRIVATE repo: this machine pulls it "
            "daily (a replica), or publishes it if --context-source is also given"
        ),
    )
    ap.add_argument(
        "--context-source",
        metavar="PATH",
        help="with --context-sync: this machine is the SOURCE and publishes PATH",
    )
    ap.add_argument(
        "--keep-pins",
        "--no-calibrate",  # the pre-anchoring name, kept so old invocations still work
        dest="keep_pins",
        action="store_true",
        help=(
            "leave each agent's pinned default model/effort as found, instead of "
            "removing it so the provider's own default applies (MCP and trust still sync)"
        ),
    )
    ap.add_argument(
        "--refresh-roadmaps",
        action="store_true",
        help=(
            "after upgrading, run /roadmap-refresh in every project (Claude Code, "
            "headless, in a fresh clone): moves, ✅ marks, status, upcoming settings"
        ),
    )
    ap.add_argument(
        "--skip-roadmap-refresh",
        action="store_true",
        help="skip roadmap agents for this run, preserving the scheduled-refresh preference",
    )
    ap.add_argument(
        "--refresh-plan",
        action="store_true",
        help=(
            "print, as one JSON line, how each project's roadmaps would be refreshed "
            "from another machine, and change nothing (a fleet coordinator asks its peers)"
        ),
    )
    ap.add_argument(
        "--project-inventory",
        action="store_true",
        help="print active project paths as one JSON line, without reading roadmaps or writing files",
    )
    ap.add_argument(
        "--auto-refresh",
        choices=("on", "off"),
        help=(
            "whether the daily run refreshes every project's roadmaps when the "
            "roadmap rules change (default on; remembered on this machine)"
        ),
    )
    ap.add_argument(
        "--refresh-jobs",
        type=int,
        default=3,
        help="projects refreshed at once (default: %(default)s)",
    )
    # A launcher's proof that a copy loads and builds its CLI; see self_update.
    ap.add_argument("--self-check", action="store_true", help=argparse.SUPPRESS)
    return ap


def tolerate_unencodable_output() -> None:
    """A scheduled run's console or pipe may be cp1252 (Windows), and a
    refresh's model-written detail can carry ✅ or →. Print those as "?"
    rather than end the run with a UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError, OSError):
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]


def _main(argv: Optional[list[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    tolerate_unencodable_output()
    ap = _parser()
    if "--self-check" in raw:
        for name in SUPPORT_MODULES:
            _support(name)
        for name in COMMANDS:
            _command_body(name)
        if _rule_kit_dir() is None:
            raise RuntimeError("Required released roadmap templates are missing")
        return 0

    # Read only what must act before the hand-over, and leave every other
    # flag to the updater that takes the run: a newer release may accept
    # flags this copy has never heard of.
    early = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    early.add_argument("--log", action="store_true")
    early.add_argument("--dry-run", action="store_true")
    early.add_argument("--projects-file", type=Path, default=DEFAULT_PROJECTS_FILE)
    pre, _ = early.parse_known_args(raw)
    if pre.log and not {"--check", "--project-inventory"} & set(raw) and not pre.dry_run:
        log_fh = _open_log()
        sys.stdout = _Tee(sys.__stdout__, log_fh)
        sys.stderr = _Tee(sys.__stderr__, log_fh)
    if should_self_update() and not {
        "-h",
        "--help",
        "--check",
        "--sync-only",
        "--sync-checkouts",
        "--refresh-plan",
        "--project-inventory",
    } & set(raw):
        if pre.dry_run:
            print("self-update: skipped (dry run); this is the local copy's plan")
        else:
            code = self_update(raw, pre.projects_file)
            if code is not None:
                return code

    args = ap.parse_args(raw)
    if (args.check or args.sync_only) and (
        args.commands_only
        or args.refresh_roadmaps
        or args.context_sync
        or args.install_schedule
        or args.uninstall_schedule
        or args.auto_refresh
    ):
        ap.error(
            "--check/--sync-only cannot be combined with package, roadmap, command, or schedule operations"
        )
    if args.skip_roadmap_refresh and args.refresh_roadmaps:
        ap.error("--skip-roadmap-refresh conflicts with --refresh-roadmaps")
    if args.check and (
        args.add
        or args.install_schedule
        or args.uninstall_schedule
        or args.context_sync
        or args.auto_refresh
    ):
        ap.error(
            "--check cannot be combined with configuration changes; pass project paths positionally"
        )

    if args.refresh_plan:
        # Only the marked line: the coordinator reads nothing else.
        print(
            refresh_plan_report(
                [Entry(Path(p).expanduser()) for p in args.projects]
                or project_entries(args.projects_file)
            )
        )
        return 0

    if args.project_inventory:
        paths = [str(entry.path.resolve()) for entry in project_entries(args.projects_file)]
        print(_support("upgrade_fleet").INVENTORY_MARKER + json.dumps(paths))
        return 0

    if args.context_source and not args.context_sync:
        raise SystemExit("--context-source needs --context-sync OWNER/REPO")
    if args.follow_checkout:
        print("Followed checkouts:")
        for line in follow_checkouts(args.follow_checkout, dry_run=args.dry_run):
            print(f"  {line}")
        return 0
    if args.sync_checkouts:
        # Its own frequent schedule: only git moves that lose nothing, no upgrades.
        paths = [Path(p) for p in args.projects] or sync_targets(
            [e.path for e in project_entries(args.projects_file)]
        )
        print("Checkouts:")
        for line in sync_checkouts(paths, dry_run=args.dry_run):
            print(f"  {line}")
        return 0
    if args.uninstall_sync_schedule:
        print("Checkout sync:", uninstall_sync_schedule(dry_run=args.dry_run))
        if not args.projects and not args.add and args.install_sync_schedule is None:
            return 0
    if args.install_sync_schedule is not None:
        print("Checkout sync:", install_sync_schedule(args.install_sync_schedule, args.dry_run))
        if not args.projects and not args.add:
            return 0
    # A pre-companion launcher (for example 0.2.65) refreshed only this module
    # before handing over. Repair the complete installed release on this first
    # full run, so the next offline --sync-only does not need another upgrade.
    # main() already holds or inherited the machine lock at this point.
    if _packaged() and not (args.dry_run or args.check or args.sync_only):
        _install_launcher(False)
    if args.context_sync:
        print(configure_context_sync(args.context_sync, args.context_source, args.dry_run))

    agents: Optional[list[str]] = None
    if args.agents:
        agents = [a.strip() for a in args.agents.split(",") if a.strip()]
        unknown = [a for a in agents if a not in AGENTS]
        if unknown:
            raise SystemExit(f"--agents: unknown {unknown}; choose from {', '.join(AGENTS)}")

    if args.commands_only:
        for line in sync_user_context(dry_run=args.dry_run):
            print(line)
        print("Agent command files:")
        for line in refresh_commands(dry_run=args.dry_run, agents=agents):
            print(f"  {line}")
        print("Agent runtime:")
        for line in sync_agent_runtime(
            dry_run=args.dry_run,
            agents=agents,
            anchor=not args.keep_pins,
            projects=[e.path for e in project_entries(args.projects_file)],
        ):
            print(f"  {line}")
        return 0

    if args.uninstall_schedule:
        print("Schedule:", uninstall_schedule(dry_run=args.dry_run))
        if not args.projects and not args.add:
            return 0

    if args.add:
        added = [] if args.dry_run else add_to_registry(args.projects_file, args.add)
        for p in added:
            print(f"registered {p}")

    entries = [
        Entry(Path(p).expanduser())
        for p in (args.projects or ((args.add or []) if args.dry_run else []))
    ] or project_entries(args.projects_file)
    if not entries:
        print(
            f"No projects registered. Add some:\n  python {Path(sys.argv[0]).name} --add <project dir> ...\n"
            f"or list them in {args.projects_file}",
            file=sys.stderr,
        )
        return 2

    if args.sync_only or args.check:
        print("Shared agent context:")
        context_ok = sync_shared_context(entries, agents, dry_run=args.dry_run, check=args.check)
        # The map lists this machine's whole inventory, not only the dirs named here.
        map_ok = _print_project_map(args.projects_file, dry_run=args.dry_run, check=args.check)
        peers_ok = upgrade_peers(args)
        return 0 if context_ok and map_ok and peers_ok else 1

    # Before the kits refresh: each project's planning/ kit copies the
    # user-context in, so it must already be this morning's.
    for line in sync_user_context(dry_run=args.dry_run):
        print(line)

    verb = "Plan" if args.dry_run else "Updating"
    print(f"{verb}: {len(entries)} project(s), {args.jobs} at a time\n")
    results: list[Result] = []

    def update_env(group: list[Entry]) -> list[Result]:
        return [
            update_project(e, kit=not args.no_kit, init_kit=args.init_kit, dry_run=args.dry_run)
            for e in group
        ]

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(update_env, group) for group in projects_by_env(entries)]
        for r in (r for fut in as_completed(futures) for r in fut.result()):
            results.append(r)
            if r.env is None:
                print(f"[{r.entry.name}] {r.note}")
            elif args.dry_run:
                print(f"[{r.entry.name}] {r.env.kind}:{r.env.label} ({r.note}) -> {r.env.python}")
            elif r.ok:
                print(f"[{r.entry.name}] {r.before} -> {r.after} | kit {r.kit}")
            else:
                print(f"[{r.entry.name}] FAILED: {r.error}")
    results.sort(key=lambda r: r.entry.name.lower())

    print("\n" + _table(results))

    # After the projects, never alongside them: the MCP env may be one of
    # theirs, and two pips must not write one env at once.
    mcp_line, mcp_ok = update_mcp_env(_roadmodel_mcp_command(), dry_run=args.dry_run)
    print(f"\nMCP server env: {mcp_line}")
    tool_line, tool_ok = update_path_tool(dry_run=args.dry_run)
    print(f"PATH roadmodel: {tool_line}")

    context_ok = True
    if not args.no_parity:
        print("\nShared agent context (live rules, full memory, and handoff):")
        context_ok = sync_shared_context(entries, agents, dry_run=args.dry_run)
        context_ok = _print_project_map(args.projects_file, dry_run=args.dry_run) and context_ok

    if not args.no_commands:
        print("\nAgent command files:")
        for line in refresh_commands(dry_run=args.dry_run, agents=agents):
            print(f"  {line}")
        print("\nAgent runtime:")
        for line in sync_agent_runtime(
            dry_run=args.dry_run,
            agents=agents,
            anchor=not args.keep_pins,
            projects=[e.path for e in entries],
        ):
            print(f"  {line}")

    if args.install_schedule:
        print(
            "\nSchedule:",
            install_schedule(
                args.install_schedule,
                dry_run=args.dry_run,
                keep_pins=args.keep_pins,
                skip_refresh=args.skip_roadmap_refresh,
            ),
        )

    if args.auto_refresh and not args.dry_run:
        state = load_refresh_state()
        state["auto"] = args.auto_refresh == "on"
        save_refresh_state(state)
        print(f"\nAutomatic roadmap refresh: {args.auto_refresh}")

    # Last, so it applies the command files and kit this run just installed.
    refresh_attention = False
    if args.skip_roadmap_refresh or (args.no_commands and not args.refresh_roadmaps):
        pass  # the rules on disk may be stale; the next full run decides
    else:
        print("\nRoadmap refresh:")
        lines, refresh_attention = refresh_roadmaps(
            [r.entry for r in results if r.ok] if not args.refresh_roadmaps else entries,
            on_demand=args.refresh_roadmaps,
            unattended=args.log,
            jobs=args.refresh_jobs,
            dry_run=args.dry_run,
        )
        for line in lines:
            print(f"  {line}")

    # After the refresh, which may have merged roadmap PRs: bring each checkout
    # (and each followed one) up to origin so the editor shows them.
    print("\nCheckouts:")
    for line in sync_checkouts(sync_targets([e.path for e in entries]), dry_run=args.dry_run):
        print(f"  {line}")

    peers_ok = upgrade_peers(args)

    # After the peers upgrade, so each answers with this release's planner.
    if not (
        args.local_only
        or args.skip_roadmap_refresh
        or (args.no_commands and not args.refresh_roadmaps)
    ):
        lines, peer_attention = refresh_peer_roadmaps(
            on_demand=args.refresh_roadmaps,
            unattended=args.log,
            jobs=args.refresh_jobs,
            dry_run=args.dry_run,
        )
        if lines:
            print("\nRoadmap refresh (fleet peers, from clones here):")
            for line in lines:
                print(f"  {line}")
        refresh_attention = refresh_attention or peer_attention

    failed = [r for r in results if not r.ok]
    if failed:
        print(f"\n{len(failed)} project(s) need attention:")
        for r in failed:
            print(f"  {r.entry.path}: {r.error}")
        return 1
    if not mcp_ok:
        print(f"\nThe MCP server env needs attention: {mcp_line}")
        return 1
    if not tool_ok:
        print(f"\nThe roadmodel on PATH needs attention: {tool_line}")
        return 1
    return 1 if refresh_attention or not context_ok or not peers_ok else 0


def main(argv: Optional[list[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Before the lock: the windowless child takes it.
    hidden = _windowless_relaunch(raw)
    if hidden is not None:
        return hidden
    if {
        "--check",
        "--dry-run",
        "--help",
        "-h",
        "--self-check",
        "--refresh-plan",
        "--project-inventory",
    } & set(raw):
        return _main(raw)
    try:
        locking = _support("updater_lock")
    except RuntimeError as exc:
        # A freshly downloaded bootstrap has no companions yet. Its released
        # handover child acquires the lock, and installs it for future runs.
        if (
            not Path(__file__).with_name("updater_lock.py").is_file()
            and should_self_update()
            and "--sync-only" not in raw
        ):
            return _main(raw)
        print(f"Updater: {exc}", file=sys.stderr)
        return 1
    try:
        with locking.machine_lock(CONFIG_DIR):
            return _main(raw)
    except RuntimeError as exc:
        print(f"Updater: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
