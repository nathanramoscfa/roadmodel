# tests/test_setup_check.py
"""`roadmodel setup-check`: PASS, FAIL or SKIP for what a roadmap's steps
assume of a project (#1789)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from roadmodel import setup_check
from roadmodel.cli import cli

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = (ROOT / "docs" / "user-context.example.md").read_text(encoding="utf-8")
DEFAULTS = """# User Context

## Project setup defaults

| Setting       | Default                | What to write |
| ------------- | ---------------------- | ------------- |
| Editor        | {editor}               | x             |
| Coding agents | {agents}               | x             |

---
"""
HOOK = """{"hooks": {"SessionStart": [{"hooks": [{"type": "command", %s}]}]}}"""


@pytest.fixture(autouse=True)
def _own_git_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The developer's core.hooksPath or excludes must not decide these tests,
    # and neither may the GIT_DIR a pre-push hook exports.
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.delenv("ROADMODEL_USER_CONTEXT", raising=False)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-f", *files)


@pytest.fixture
def bare_init(tmp_path: Path) -> Path:
    repo = tmp_path / "project"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    return repo


@pytest.fixture
def set_up(bare_init: Path) -> Path:
    _git(bare_init, "remote", "add", "origin", "https://user:s3cret@example.com/x.git")
    _write(
        bare_init,
        {
            ".githooks/pre-commit": "#!/bin/sh\n",
            ".github/workflows/ci.yml": "on: push\n",
            "AGENTS.md": "# Agents\n",
        },
    )
    (bare_init / ".githooks" / "pre-commit").chmod(0o755)
    _git(bare_init, "config", "core.hooksPath", ".githooks")
    return bare_init


def _statuses(path: Path, context: str = "") -> dict[str, str]:
    return {check.id: check.status for check in setup_check.run(path, context).checks}


def _detail(path: Path, check_id: str, context: str = "") -> str:
    return next(c.detail for c in setup_check.run(path, context).checks if c.id == check_id)


def _invoke(path: Path, *args: str) -> Result:
    return CliRunner().invoke(cli, ["setup-check", str(path), *args])


def test_a_folder_with_no_repository_fails_on_that_alone(tmp_path: Path) -> None:
    statuses = _statuses(tmp_path)
    assert statuses.pop("repository") == "FAIL"
    assert set(statuses.values()) == {"SKIP"}
    assert _invoke(tmp_path).exit_code == 1


def test_a_bare_git_init_names_each_missing_part(bare_init: Path) -> None:
    assert _statuses(bare_init) == {
        "repository": "PASS",
        "origin": "FAIL",
        "pre_commit_hook": "FAIL",
        "ci_workflow": "FAIL",
        "agent_instructions": "FAIL",
        "editor_settings": "SKIP",
        "agent_shell": "SKIP",
    }
    result = _invoke(bare_init)
    assert result.exit_code == 1
    for label in ("Origin remote", "Pre-commit hook", "CI workflow", "Agent instructions"):
        assert f"FAIL  {label}" in result.output


def test_a_set_up_repository_passes_from_any_folder_in_it(set_up: Path) -> None:
    for path in (set_up, set_up / ".github"):
        statuses = _statuses(path)
        assert "FAIL" not in statuses.values(), statuses
    result = _invoke(set_up, "--output", "json")
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["status"] == "PASS"
    assert set(payload["checks"][0]) == {"id", "label", "status", "detail"}


def test_the_remote_url_is_never_printed(set_up: Path) -> None:
    for args in ((), ("--output", "json")):
        output = _invoke(set_up, *args).output
        assert "s3cret" not in output and "example.com" not in output


def test_it_changes_nothing(set_up: Path) -> None:
    def snapshot() -> dict[str, bytes]:
        files = (p for p in set_up.rglob("*") if p.is_file())
        return {str(p): p.read_bytes() for p in files}

    before = snapshot()
    setup_check.run(set_up, EXAMPLE)
    assert snapshot() == before


def test_untracked_files_do_not_count(bare_init: Path) -> None:
    (bare_init / "AGENTS.md").write_text("x", encoding="utf-8")
    assert _statuses(bare_init)["agent_instructions"] == "FAIL"


def test_the_default_hooks_folder_counts(bare_init: Path) -> None:
    hook = bare_init / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\n", encoding="utf-8")
    hook.chmod(0o755)
    assert _statuses(bare_init)["pre_commit_hook"] == "PASS"


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_a_hook_git_would_skip_fails(set_up: Path) -> None:
    (set_up / ".githooks" / "pre-commit").chmod(0o644)
    assert _statuses(set_up)["pre_commit_hook"] == "FAIL"
    assert "not executable" in _detail(set_up, "pre_commit_hook")


def test_a_repository_git_refuses_is_not_called_missing(tmp_path: Path) -> None:
    """Calling it missing would invite a second `git init` on top of it."""
    repo = tmp_path / "store.git"
    repo.mkdir()
    _git(repo, "init", "--bare")
    assert _statuses(repo)["repository"] == "FAIL"
    assert "work tree" in _detail(repo, "repository")


def test_a_hooks_own_git_dir_does_not_redirect_it(
    set_up: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    assert _statuses(set_up)["repository"] == "PASS"


def test_the_shipped_example_declares_no_defaults() -> None:
    assert f"## {setup_check.DEFAULTS_HEADING}\n" in EXAMPLE
    assert setup_check.setup_defaults(EXAMPLE) == {}


@pytest.mark.parametrize(
    ("editor", "file"),
    [
        ("VS Code", ".vscode/settings.json"),
        ("Cursor", "project.code-workspace"),
        ("PyCharm", ".idea/misc.xml"),
        ("Zed", ".zed/settings.json"),
    ],
)
def test_the_named_editors_settings_must_be_tracked(set_up: Path, editor: str, file: str) -> None:
    context = DEFAULTS.format(editor=editor, agents="—")
    assert _statuses(set_up, context)["editor_settings"] == "FAIL"
    _write(set_up, {file: "{}"})
    assert _statuses(set_up, context)["editor_settings"] == "PASS"


def test_an_editor_with_no_known_settings_file_is_skipped(set_up: Path) -> None:
    context = DEFAULTS.format(editor="Neovim", agents="—")
    assert _statuses(set_up, context)["editor_settings"] == "SKIP"


@pytest.mark.parametrize(
    ("files", "status"),
    [
        ({}, "FAIL"),
        ({".claude/settings.json": "{}"}, "FAIL"),
        ({".claude/settings.json": "not json"}, "FAIL"),
        ({".claude/settings.json": '{"hooks": {"SessionStart": "x"}}'}, "FAIL"),
        ({".claude/settings.json": HOOK % '"command": "echo hello"'}, "FAIL"),
        (
            {".claude/settings.json": HOOK % '"command": "echo A=1 >> \\"$CLAUDE_ENV_FILE\\""'},
            "PASS",
        ),
        (
            {
                ".claude/settings.json": HOOK
                % '"command": "\\"$CLAUDE_PROJECT_DIR\\"/.claude/hooks/env.sh"',
                ".claude/hooks/env.sh": 'echo A=1 >> "$CLAUDE_ENV_FILE"\n',
            },
            "PASS",
        ),
        # Claude Code never gives the file to a hook that runs in PowerShell.
        (
            {
                ".claude/settings.json": HOOK
                % '"shell": "powershell", "command": "ac $env:CLAUDE_ENV_FILE A=1"'
            },
            "FAIL",
        ),
    ],
    ids=["none", "no-hooks", "broken", "wrong-shape", "unrelated", "inline", "script", "pwsh"],
)
def test_claude_codes_shell_needs_an_activation_hook(
    set_up: Path, files: dict[str, str], status: str
) -> None:
    if files:
        _write(set_up, files)
    context = DEFAULTS.format(editor="—", agents="Claude Code, Codex")
    assert _statuses(set_up, context)["agent_shell"] == status
    # Not named, not checked.
    assert _statuses(set_up)["agent_shell"] == "SKIP"


def test_the_cli_reads_the_user_context_it_is_given(set_up: Path, tmp_path: Path) -> None:
    context = tmp_path / "user-context.md"
    context.write_text(DEFAULTS.format(editor="VS Code", agents="—"), encoding="utf-8")
    result = _invoke(set_up, "--user-context", str(context))
    assert result.exit_code == 1
    assert ".vscode/settings.json is not tracked" in result.output


def test_a_machine_without_git_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(setup_check.subprocess, "run", missing)
    result = _invoke(tmp_path)
    assert result.exit_code == 1
    assert "git is not on PATH" in result.output


def test_this_repository_is_set_up() -> None:
    """A CI checkout installs no hook, so that one fact is left to the clone."""
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    statuses = _statuses(ROOT, EXAMPLE)
    statuses.pop("pre_commit_hook")
    assert "FAIL" not in statuses.values(), statuses
