"""The updater keeps each project checkout on its default branch current.

On 2026-10-25 the operator opened a roadmap whose new layout was merged on
GitHub and still saw the old one: the checkout had not pulled. The updater now
fast-forwards every registered checkout that sits on its default branch, every
15 minutes and at the end of each run (update_projects.sync_checkout), and never
anything that could lose work: a feature branch, local commits, an operation
in progress, or uncommitted changes to a file the update changes (regenerated
planning/ kit files excepted).

Each test drives real git: a bare origin, a clone that pushes, and the
operator's checkout.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses need the module registered
    spec.loader.exec_module(mod)
    return mod


up_module = _load("update_projects")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", name)


@pytest.fixture
def repos(tmp_path: Path) -> tuple[Path, Path]:
    """(the operator's checkout, a clone that pushes to the same origin)."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(origin), str(seed)], check=True, capture_output=True)
    _commit(seed, "docs.md", "v1\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "clone", "-q", str(origin), str(checkout)], check=True)
    return checkout, seed


def _advance(seed: Path, name: str = "docs.md", text: str = "v2\n") -> None:
    _commit(seed, name, text)
    _git(seed, "push", "-q", "origin", "HEAD:main")


def test_a_checkout_behind_on_main_is_fast_forwarded(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _advance(seed)
    got = up_module.sync_checkout(checkout)
    assert got.state == "updated" and "fast-forwarded 1 commit(s)" in got.detail
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "v2\n"
    assert up_module.sync_checkout(checkout).state == "current"


def test_untracked_files_and_unrelated_edits_survive(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _commit(seed, "other.md", "x\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    _git(checkout, "pull", "-q")
    _advance(seed)
    (checkout / "scratch.txt").write_text("mine\n", encoding="utf-8")
    (checkout / "other.md").write_text("edited\n", encoding="utf-8")
    assert up_module.sync_checkout(checkout).state == "updated"
    assert (checkout / "scratch.txt").read_text(encoding="utf-8") == "mine\n"
    assert (checkout / "other.md").read_text(encoding="utf-8") == "edited\n"
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "v2\n"


def test_an_uncommitted_edit_to_a_changed_file_blocks_and_is_kept(
    repos: tuple[Path, Path],
) -> None:
    checkout, seed = repos
    _advance(seed)
    (checkout / "docs.md").write_text("my edit\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "local changes block a fast-forward" in got.detail
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "my edit\n"


def test_regenerated_kit_edits_give_way_and_other_edits_do_not(
    repos: tuple[Path, Path],
) -> None:
    """A merged roadmap refresh commits its kit export, and the checkout holds
    the daily run's newer one: only regenerated text differs (2026-10-29)."""
    checkout, seed = repos
    (seed / "planning").mkdir()
    _commit(seed, "planning/model-selector.txt", "speed 141.5\n")
    _commit(seed, "planning/user-context.md", "mine\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    _git(checkout, "pull", "-q")
    _commit(seed, "planning/model-selector.txt", "speed 130.0\n")
    _advance(seed, "phase01-roadmap.md", "Status: Complete\n")
    (checkout / "planning" / "model-selector.txt").write_text("speed 121.8\n", encoding="utf-8")
    (checkout / "scratch.txt").write_text("untracked\n", encoding="utf-8")

    dry = up_module.sync_checkout(checkout, dry_run=True)
    assert "1 regenerated planning/ kit file(s)" in dry.detail
    assert (checkout / "planning" / "model-selector.txt").read_text() == "speed 121.8\n"

    got = up_module.sync_checkout(checkout)
    assert got.state == "updated" and "fast-forwarded 2 commit(s)" in got.detail
    assert "1 regenerated planning/ kit file(s) took the merged copy" in got.detail
    assert (checkout / "planning" / "model-selector.txt").read_text() == "speed 130.0\n"
    assert (checkout / "phase01-roadmap.md").exists()
    assert (checkout / "scratch.txt").read_text() == "untracked\n"

    # A kit clash beside any other clash: nothing gives way.
    _commit(seed, "planning/model-selector.txt", "speed 99.0\n")
    _advance(seed)
    (checkout / "planning" / "model-selector.txt").write_text("speed 98.0\n", encoding="utf-8")
    (checkout / "docs.md").write_text("my edit\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "local changes block" in got.detail
    assert (checkout / "planning" / "model-selector.txt").read_text() == "speed 98.0\n"
    _git(checkout, "checkout", "--", "docs.md", "planning/model-selector.txt")
    _git(checkout, "pull", "-q")

    # The personal user-context copy never gives way.
    _advance(seed, "planning/user-context.md", "theirs\n")
    (checkout / "planning" / "user-context.md").write_text("my edit\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped"
    assert (checkout / "planning" / "user-context.md").read_text() == "my edit\n"


def test_a_feature_branch_is_left_alone(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _git(checkout, "checkout", "-q", "-b", "feature/phase7-step2")
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "on feature/phase7-step2" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_local_commits_on_main_are_not_touched(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _commit(checkout, "local.md", "unpushed\n")
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "1 local commit(s)" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_an_operation_in_progress_is_left_alone(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _advance(seed)
    (checkout / ".git" / "MERGE_HEAD").write_text("0" * 40 + "\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "in progress" in got.detail


def test_dry_run_changes_nothing(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout, dry_run=True)
    assert got.state == "updated" and got.detail.startswith("would fast-forward")
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_a_folder_that_is_not_a_checkout_or_cannot_fetch(tmp_path: Path) -> None:
    assert up_module.sync_checkout(tmp_path).state == "skipped"
    lone = tmp_path / "lone"
    subprocess.run(["git", "init", "-q", "-b", "main", str(lone)], check=True)
    _commit(lone, "a.md", "a\n")
    _git(lone, "remote", "add", "origin", str(tmp_path / "missing.git"))
    _git(lone, "update-ref", "refs/remotes/origin/main", "HEAD")
    got = up_module.sync_checkout(lone)
    assert got.state == "failed" and got.detail.startswith("fetch failed")
    lines = up_module.sync_checkouts([tmp_path, lone])
    assert [line.split(" — ")[0].split(": ")[1] for line in lines] == ["skipped", "failed"]


@pytest.fixture(scope="module")
def up() -> ModuleType:
    return up_module


def test_the_updater_schedules_the_sync_every_15_minutes(up: ModuleType) -> None:
    python, script = Path("/usr/bin/python3"), Path("/home/u/.config/roadmodel/update_projects.py")
    plist = up.sync_launchd_plist(python, script, up.SYNC_MINUTES)
    assert "<key>StartInterval</key><integer>900</integer>" in plist
    assert "<string>--sync-checkouts</string>" in plist and up.SYNC_LABEL in plist
    argv = up.sync_schtasks_argv(python, script, 15)
    assert argv[argv.index("/SC") + 1] == "MINUTE" and argv[argv.index("/MO") + 1] == "15"
    assert "--sync-checkouts" in argv[argv.index("/TR") + 1]
    assert up.sync_cron_line(python, script, 15).startswith("*/15 * * * * ")


def test_the_updater_syncs_the_checkouts_it_is_given(
    up: ModuleType, repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    checkout, seed = repos
    _advance(seed)
    monkeypatch.setattr(up, "should_self_update", lambda self_path=None: False)
    assert up._main(["--sync-checkouts", str(checkout)]) == 0
    out = capsys.readouterr().out
    assert "Checkouts:" in out and "checkout: updated" in out
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "v2\n"


def _windows(up: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the PC: a Python install with both interpreters, whose
    schedule calls are recorded instead of run."""
    install = tmp_path / "Python311"
    install.mkdir()
    for name in ("python.exe", "pythonw.exe"):
        (install / name).write_bytes(b"")
    monkeypatch.setattr(up, "WINDOWS", True)
    monkeypatch.setattr(up.sys, "platform", "win32")
    monkeypatch.setattr(up, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(up, "_launcher_python", lambda: install / "python.exe")
    monkeypatch.setattr(up, "_install_launcher", lambda dry_run: tmp_path / "update_projects.py")
    return install


def test_a_windows_task_starts_pythonw_so_no_window_opens(
    up: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Console python.exe in a Task Scheduler task opened a window every 15
    minutes that took focus from full-screen games; pythonw.exe opens none."""
    install = _windows(up, tmp_path, monkeypatch)
    pythonw = install / "pythonw.exe"
    assert up._windowless(install / "python.exe") == pythonw
    assert up._windowless(pythonw) == pythonw
    assert up._windowless(Path("/usr/bin/python3")) == Path("/usr/bin/python3")

    calls: list[list[str]] = []
    definitions: list[str] = []

    def fake_sys(argv: list[str], stdin: object = None) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        if "/XML" in argv:
            definitions.append(Path(argv[argv.index("/XML") + 1]).read_text(encoding="utf-16"))
        return subprocess.CompletedProcess(argv, 0, "SUCCESS", "")

    monkeypatch.setattr(up, "_sys", fake_sys)
    desc = up.install_sync_schedule(15)
    command = calls[0][calls[0].index("/TR") + 1]
    assert command.startswith(f"{pythonw} -I -X utf8 ") and command.endswith(
        "--sync-checkouts --log"
    )
    assert "python.exe" not in command and str(pythonw) in desc

    calls.clear()
    desc = up.install_schedule("09:30", keep_pins=True, skip_refresh=True)
    assert "/XML" in calls[0] and str(pythonw) in desc
    assert f"<Command>{pythonw}</Command>" in definitions[0]
    assert "python.exe" not in definitions[0]

    # Without a pythonw.exe beside it, the task still runs, on python.exe.
    pythonw.unlink()
    assert up._windowless(install / "python.exe") == install / "python.exe"


def test_pythonw_reruns_the_updater_in_a_console_with_no_window(
    up: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Under pythonw.exe, every console child (git, gh, claude, pip) would
    open a window of its own. The run re-starts under python.exe with
    CREATE_NO_WINDOW, so its children share one windowless console, and the
    task records the run's exit code rather than the launcher's."""
    install = _windows(up, tmp_path, monkeypatch)
    started: list[tuple[list[str], dict[str, object]]] = []

    def fake_call(argv: list[str], **kw: object) -> int:
        started.append((argv, kw))
        return 3

    monkeypatch.setattr(up.subprocess, "call", fake_call)

    def no_lock(name: str) -> ModuleType:
        raise AssertionError("the windowless child takes the lock, not its launcher")

    monkeypatch.setattr(up, "_support", no_lock)
    monkeypatch.setattr(up.sys, "executable", str(install / "pythonw.exe"))
    assert up.main(["--sync-checkouts", "--log"]) == 3
    [(argv, kw)] = started
    assert argv[:4] == [str(install / "python.exe"), "-I", "-X", "utf8"]
    assert argv[4] == str(Path(up.__file__).resolve())
    assert argv[5:] == ["--sync-checkouts", "--log"]
    assert kw == {"creationflags": 0x08000000}  # CREATE_NO_WINDOW

    # The windowless python.exe child itself runs the job, as does any
    # non-Windows run.
    monkeypatch.setattr(up.sys, "executable", str(install / "python.exe"))
    assert up._windowless_relaunch(["--sync-checkouts"]) is None
    monkeypatch.setattr(up.sys, "executable", str(install / "pythonw.exe"))
    monkeypatch.setattr(up, "WINDOWS", False)
    assert up._windowless_relaunch(["--sync-checkouts"]) is None
    assert len(started) == 1


def test_the_log_tee_skips_a_missing_console_stream(up: ModuleType, tmp_path: Path) -> None:
    import io

    log = io.StringIO()
    tee = up._Tee(None, log)  # pythonw.exe: sys.__stdout__ is None
    tee.write("Checkouts:\n")
    tee.flush()
    assert log.getvalue() == "Checkouts:\n"


# --------------------------------------------------------------------------
# Detached trees, merged step branches and followed checkouts (2026-11-29).
# An operator read "Not started" for a step whose PR had merged: the tree he
# reads roadmaps in is kept detached at origin/main (another tree holds main),
# and five projects sat on step branches whose PRs had merged. The sync skipped
# both outright.
# --------------------------------------------------------------------------


def _detach(checkout: Path) -> None:
    _git(checkout, "checkout", "-q", "--detach", "origin/main")


def test_a_detached_tree_follows_origin(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _detach(checkout)
    assert up_module.sync_checkout(checkout).state == "current"
    _advance(seed, "phase19-roadmap.md", "Step 2: Complete\n")
    got = up_module.sync_checkout(checkout)
    assert got.state == "updated" and "moved the detached HEAD 1 commit(s)" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == _git(seed, "rev-parse", "HEAD")
    assert (checkout / "phase19-roadmap.md").read_text(encoding="utf-8") == "Step 2: Complete\n"
    # Still detached: the sync never takes a branch another tree may hold.
    assert subprocess.run(
        ["git", "-C", str(checkout), "symbolic-ref", "-q", "HEAD"], capture_output=True
    ).returncode
    assert up_module.sync_checkout(checkout).state == "current"


def test_a_detached_linked_worktree_follows_while_another_tree_holds_main(
    repos: tuple[Path, Path], tmp_path: Path
) -> None:
    """A production tree holds main; the dev tree beside it is detached."""
    checkout, seed = repos
    dev = tmp_path / "checkout-dev"
    _git(checkout, "worktree", "add", "-q", "--detach", str(dev), "origin/main")
    _advance(seed)
    got = up_module.sync_checkout(dev)
    assert got.state == "updated", got.detail
    assert (dev / "docs.md").read_text(encoding="utf-8") == "v2\n"
    # The tree on main fast-forwards as before.
    assert up_module.sync_checkout(checkout).state == "updated"


def test_a_detached_commit_origin_lacks_is_not_touched(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _detach(checkout)
    _commit(checkout, "local.md", "only here\n")
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "a commit origin/main lacks" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_a_detached_tree_with_edits_is_not_moved(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _detach(checkout)
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    (checkout / "docs.md").write_text("my edit\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "uncommitted edits to 1 tracked file(s)" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "my edit\n"
    # An untracked file does not count as work at risk.
    _git(checkout, "checkout", "--", "docs.md")
    (checkout / "scratch.txt").write_text("mine\n", encoding="utf-8")
    assert up_module.sync_checkout(checkout).state == "updated"
    assert (checkout / "scratch.txt").read_text(encoding="utf-8") == "mine\n"


def test_a_detached_tree_gives_way_on_regenerated_kit_files(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    (seed / "planning").mkdir()
    _commit(seed, "planning/model-selector.txt", "speed 141.5\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    _git(checkout, "fetch", "-q", "origin")
    _detach(checkout)
    _advance(seed, "planning/model-selector.txt", "speed 130.0\n")
    (checkout / "planning" / "model-selector.txt").write_text("speed 121.8\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "updated" and "1 regenerated planning/ kit file(s)" in got.detail
    assert (checkout / "planning" / "model-selector.txt").read_text() == "speed 130.0\n"


def test_a_pinned_tree_is_never_moved(repos: tuple[Path, Path]) -> None:
    """A run tree some other script advances on purpose opts out."""
    checkout, seed = repos
    _detach(checkout)
    _advance(seed)
    (checkout / ".git" / up_module.SYNC_PIN).write_text("", encoding="utf-8")
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "pinned" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_a_detached_dry_run_changes_nothing(repos: tuple[Path, Path]) -> None:
    checkout, seed = repos
    _detach(checkout)
    _advance(seed)
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout, dry_run=True)
    assert got.state == "updated" and got.detail.startswith("would have moved")
    assert _git(checkout, "rev-parse", "HEAD") == head


def _merged_step(checkout: Path, seed: Path, *, prune: bool = True) -> str:
    """An agent's step: a pushed branch, squash-merged on origin and deleted
    there. Returns the branch tip."""
    _git(checkout, "checkout", "-q", "-b", "feature/phase19-step2")
    _commit(checkout, "builder.py", "v2 builder\n")
    _git(checkout, "push", "-q", "-u", "origin", "feature/phase19-step2")
    tip = _git(checkout, "rev-parse", "HEAD")
    _git(seed, "pull", "-q", "origin", "main")
    _commit(seed, "builder.py", "v2 builder\n")  # the squash commit
    _commit(seed, "phase19-roadmap.md", "Step 2: Complete\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    _git(seed, "push", "-q", "origin", "--delete", "feature/phase19-step2")
    if prune:
        _git(checkout, "fetch", "-q", "--prune", "origin")
    return tip


def _gh(monkeypatch: pytest.MonkeyPatch, heads: object) -> list[str]:
    asked: list[str] = []

    def fake(repo: Path, branch: str) -> object:
        asked.append(branch)
        return heads(branch) if callable(heads) else heads

    monkeypatch.setattr(up_module, "_merged_pr_heads", fake)
    return asked


@pytest.mark.parametrize("prune", [True, False])
def test_a_merged_step_branch_returns_to_main(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, prune: bool
) -> None:
    checkout, seed = repos
    tip = _merged_step(checkout, seed, prune=prune)
    asked = _gh(monkeypatch, [(1143, tip)])
    got = up_module.sync_checkout(checkout)
    assert got.state == "updated", got.detail
    assert "left feature/phase19-step2 (merged, PR #1143) for main" in got.detail
    assert asked == ["feature/phase19-step2"]
    assert _git(checkout, "symbolic-ref", "--short", "HEAD") == "main"
    assert _git(checkout, "rev-parse", "HEAD") == _git(seed, "rev-parse", "HEAD")
    assert (checkout / "phase19-roadmap.md").read_text(encoding="utf-8") == "Step 2: Complete\n"
    # The branch is kept: the sync deletes nothing.
    assert _git(checkout, "rev-parse", "feature/phase19-step2") == tip


def test_a_step_branch_still_on_origin_is_left_alone(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, seed = repos
    _git(checkout, "checkout", "-q", "-b", "feature/phase19-step3")
    _commit(checkout, "stocks.py", "wip\n")
    _git(checkout, "push", "-q", "-u", "origin", "feature/phase19-step3")
    _advance(seed)
    asked = _gh(monkeypatch, [])
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "it gets main when it rebases" in got.detail
    assert asked == []  # an open PR needs no question
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_commits_after_the_merge_keep_the_branch(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, seed = repos
    tip = _merged_step(checkout, seed)
    _commit(checkout, "followup.md", "after the merge\n")
    _gh(monkeypatch, [(1143, tip)])
    head = _git(checkout, "rev-parse", "HEAD")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "no merged PR ends at its tip" in got.detail
    assert _git(checkout, "rev-parse", "HEAD") == head


def test_without_gh_a_gone_branch_is_left_alone(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, seed = repos
    _merged_step(checkout, seed)
    _gh(monkeypatch, None)
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "gh cannot say whether it merged" in got.detail
    assert _git(checkout, "symbolic-ref", "--short", "HEAD") == "feature/phase19-step2"


def test_a_merged_branch_with_edits_stays(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, seed = repos
    tip = _merged_step(checkout, seed)
    _gh(monkeypatch, [(1143, tip)])
    (checkout / "builder.py").write_text("unsaved idea\n", encoding="utf-8")
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "uncommitted edits" in got.detail
    assert _git(checkout, "symbolic-ref", "--short", "HEAD") == "feature/phase19-step2"
    assert (checkout / "builder.py").read_text(encoding="utf-8") == "unsaved idea\n"


def test_a_merged_branch_detaches_when_another_tree_holds_main(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    checkout, seed = repos
    dev = tmp_path / "checkout-dev"
    _git(checkout, "worktree", "add", "-q", "--detach", str(dev), "origin/main")
    tip = _merged_step(dev, seed)
    _gh(monkeypatch, [(1143, tip)])
    got = up_module.sync_checkout(dev)
    assert got.state == "updated" and "detached: another tree holds main" in got.detail
    assert _git(dev, "rev-parse", "HEAD") == _git(seed, "rev-parse", "HEAD")
    assert _git(checkout, "symbolic-ref", "--short", "HEAD") == "main"


def test_a_merged_branch_leaves_unpushed_main_commits_alone(
    repos: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, seed = repos
    _commit(checkout, "local.md", "unpushed on main\n")
    tip = _merged_step(checkout, seed)
    _gh(monkeypatch, [(1143, tip)])
    got = up_module.sync_checkout(checkout)
    assert got.state == "skipped" and "local main has commits origin lacks" in got.detail
    assert _git(checkout, "symbolic-ref", "--short", "HEAD") == "feature/phase19-step2"


def test_followed_checkouts_are_synced_beside_the_registry(
    up: ModuleType,
    repos: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    checkout, seed = repos
    dev = tmp_path / "checkout-dev"
    _git(checkout, "worktree", "add", "-q", "--detach", str(dev), "origin/main")
    monkeypatch.setattr(up, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(up, "should_self_update", lambda self_path=None: False)

    assert up._main(["--follow-checkout", str(dev), str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"{dev.resolve()}: followed" in out and "not a git checkout" in out
    assert up._main(["--follow-checkout", str(dev)]) == 0
    assert "already followed" in capsys.readouterr().out
    assert up.followed_checkouts() == [dev.resolve()]
    text = (tmp_path / "cfg" / up.FOLLOW_FILE).read_text(encoding="utf-8")
    assert text.startswith("# Checkouts the roadmodel sync keeps current")

    registry = tmp_path / "projects.txt"
    registry.write_text(f"{checkout}\n", encoding="utf-8")
    assert up.sync_targets([checkout, dev]) == [checkout, dev]
    _advance(seed)
    assert up._main(["--sync-checkouts", "--projects-file", str(registry)]) == 0
    out = capsys.readouterr().out
    assert "checkout: updated" in out and "checkout-dev: updated" in out
    assert (dev / "docs.md").read_text(encoding="utf-8") == "v2\n"


def test_merged_pr_heads_reads_gh(
    up: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[str]] = []

    def fake_run(argv: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, '[{"number": 7, "headRefOid": "abc"}]', "")

    monkeypatch.setattr(up.shutil, "which", lambda name: "/usr/bin/gh")
    monkeypatch.setattr(up.subprocess, "run", fake_run)
    assert up._merged_pr_heads(tmp_path, "feature/x") == [(7, "abc")]
    assert seen[0][1:7] == ["pr", "list", "--head", "feature/x", "--state", "merged"]

    monkeypatch.setattr(
        up.subprocess,
        "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "not logged in"),
    )
    assert up._merged_pr_heads(tmp_path, "feature/x") is None
    monkeypatch.setattr(up.shutil, "which", lambda name: None)
    assert up._merged_pr_heads(tmp_path, "feature/x") is None


# --- an editable roadmodel install's bundled data ------------------------------

HOOK = (
    "from typing import Any\n"
    "BUNDLED_DOCS: dict[str, str] = {\n"
    '    "catalog.json": "catalog.json",\n'
    '    "templates/kit.md": "kit.md",\n'
    "}\n"
    'BUNDLED_FILES: dict[str, str] = {"service/list.json": "list.json"}\n'
    'raise SystemExit("the sync must never run this file")\n'
)
DATA = Path("src/roadmodel/data")


@pytest.fixture
def editable(repos: tuple[Path, Path]) -> tuple[Path, Path]:
    """A roadmodel checkout whose build wrote its data, and the seed clone."""
    checkout, seed = repos
    (seed / "docs" / "templates").mkdir(parents=True)
    _commit(seed, ".gitignore", "/src/roadmodel/data/\n")
    _commit(seed, "hatch_build.py", HOOK)
    _commit(seed, "docs/catalog.json", "v1\n")
    _commit(seed, "docs/templates/kit.md", "kit\n")
    (seed / "service").mkdir()
    _commit(seed, "service/list.json", "list v1\n")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    _git(checkout, "pull", "-q")
    (checkout / DATA).mkdir(parents=True)
    (checkout / DATA / "catalog.json").write_text("v1\n", encoding="utf-8")
    (checkout / DATA / "kit.md").write_text("kit\n", encoding="utf-8")
    (checkout / DATA / "list.json").write_text("list v1\n", encoding="utf-8")
    (checkout / DATA / "leftover.md").write_text("mine\n", encoding="utf-8")
    return checkout, seed


def _bundled(checkout: Path, name: str = "catalog.json") -> str:
    return (checkout / DATA / name).read_text(encoding="utf-8")


def test_an_editable_installs_data_follows_its_checkout(editable: tuple[Path, Path]) -> None:
    """The MCP server on this kind of install ran 0.2.129 and still listed a
    model the catalog had retired: only a build rewrote its data (2026-12-15)."""
    checkout, seed = editable
    _advance(seed, "docs/catalog.json", "v2\n")
    (line,) = up_module.sync_checkouts([checkout])
    assert "updated" in line and line.endswith("; refreshed 1 bundled data file(s)")
    assert _bundled(checkout) == "v2\n" and _bundled(checkout, "leftover.md") == "mine\n"
    assert sorted(p.name for p in (checkout / DATA).iterdir()) == [
        "catalog.json",
        "kit.md",
        "leftover.md",
        "list.json",
    ]
    (line,) = up_module.sync_checkouts([checkout])
    assert line.endswith("main is up to date")


def test_a_bundled_file_outside_docs_follows_its_checkout_too(
    editable: tuple[Path, Path],
) -> None:
    """The engine registry lives in service/app/, and an editable install
    would keep running engines the daily job had replaced."""
    checkout, seed = editable
    _advance(seed, "service/list.json", "list v2\n")
    (line,) = up_module.sync_checkouts([checkout])
    assert "updated" in line and line.endswith("; refreshed 1 bundled data file(s)")
    assert _bundled(checkout, "list.json") == "list v2\n"


def test_data_is_refreshed_when_something_else_pulled(editable: tuple[Path, Path]) -> None:
    checkout, seed = editable
    _advance(seed, "docs/catalog.json", "v2\n")
    _git(checkout, "pull", "-q")
    (checkout / DATA / "kit.md").unlink()
    (dry,) = up_module.sync_checkouts([checkout], dry_run=True)
    assert dry.endswith("main is up to date; would refresh 2 bundled data file(s)")
    assert _bundled(checkout) == "v1\n" and not (checkout / DATA / "kit.md").exists()
    (line,) = up_module.sync_checkouts([checkout])
    assert "current" in line and line.endswith("; refreshed 2 bundled data file(s)")
    assert (_bundled(checkout), _bundled(checkout, "kit.md")) == ("v2\n", "kit\n")


def test_data_stays_while_the_checkout_is_left_alone(editable: tuple[Path, Path]) -> None:
    checkout, _ = editable
    _git(checkout, "checkout", "-q", "-b", "feat/x")
    (checkout / "docs" / "catalog.json").write_text("branch\n", encoding="utf-8")
    (line,) = up_module.sync_checkouts([checkout])
    assert "skipped" in line and "bundled" not in line
    assert _bundled(checkout) == "v1\n"


def test_only_a_built_untracked_data_folder_is_written(editable: tuple[Path, Path]) -> None:
    checkout, seed = editable
    # Never built here: nothing is created.
    for path in (checkout / DATA).iterdir():
        path.unlink()
    (checkout / DATA).rmdir()
    assert up_module.refresh_bundle(checkout) == ""
    assert not (checkout / DATA).exists()
    # A folder git tracks is the project's own source.
    (seed / DATA).mkdir(parents=True)
    (seed / DATA / "catalog.json").write_text("tracked\n", encoding="utf-8")
    _git(seed, "add", "-f", str(DATA / "catalog.json"))
    _git(seed, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "track")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    (line,) = up_module.sync_checkouts([checkout])
    assert "updated" in line and "bundled" not in line
    assert _bundled(checkout) == "tracked\n"


@pytest.mark.parametrize(
    "hook",
    [
        'BUNDLED_DOCS: dict[str, str] = {"../secret": "catalog.json"}\n',
        'BUNDLED_DOCS: dict[str, str] = {"catalog.json": "../../../docs.md"}\n',
        'BUNDLED_DOCS: dict[str, str] = {"missing.json": "catalog.json"}\n',
        'BUNDLED_FILES: dict[str, str] = {"../secret": "catalog.json"}\n',
        "BUNDLED_DOCS: dict[str, str] = load()\n",
        "BUNDLED_DOCS: dict[str, str] = [1]\n",
        "not python (\n",
    ],
    ids=[
        "source-outside",
        "target-outside",
        "missing",
        "file-outside",
        "not-literal",
        "not-mapping",
        "syntax",
    ],
)
def test_a_hook_the_sync_cannot_use_changes_nothing(editable: tuple[Path, Path], hook: str) -> None:
    checkout, _ = editable
    (checkout.parent / "secret").write_text("secret\n", encoding="utf-8")
    (checkout / "hatch_build.py").write_text(hook, encoding="utf-8")
    (line,) = up_module.sync_checkouts([checkout])
    assert "current" in line and "bundled data not refreshed: " in line
    assert _bundled(checkout) == "v1\n"
    assert (checkout / "docs.md").read_text(encoding="utf-8") == "v1\n"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need a privilege on Windows")
def test_data_is_never_written_through_a_link(editable: tuple[Path, Path], tmp_path: Path) -> None:
    checkout, _ = editable
    outside = tmp_path / "outside.json"
    outside.write_text("outside\n", encoding="utf-8")
    (checkout / DATA / "catalog.json").unlink()
    (checkout / DATA / "catalog.json").symlink_to(outside)
    assert "not refreshed" in up_module.refresh_bundle(checkout)
    assert outside.read_text(encoding="utf-8") == "outside\n"


def test_the_sync_reads_the_real_build_hooks_list() -> None:
    docs = up_module._bundled_docs(ROOT / "hatch_build.py")
    assert docs["docs/catalog.json"] == "catalog.json" and "docs/model-selector.txt" in docs
    assert docs["service/app/engines.json"] == "engines.json"
    assert all((ROOT / source).is_file() for source in docs)
    ignored = subprocess.run(
        ["git", "-C", str(ROOT), "check-ignore", "-q", (DATA / "catalog.json").as_posix()]
    )
    assert ignored.returncode == 0
