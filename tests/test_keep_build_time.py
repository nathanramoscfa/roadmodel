"""A rebuilt catalog that differs from the base only in its build time keeps
the base's bytes (update/keep_build_time.py), so two refresh PRs open at once
no longer conflict on that one line (#1746)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import keep_build_time  # noqa: E402

BASE = {"schema_version": "5", "generated_at_utc": "2026-12-08T16:00:00Z", "models": [{"id": "a"}]}


def _render(doc: dict[str, object]) -> str:
    return json.dumps(doc, indent=2) + "\n"


def _repo(tmp_path: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(  # noqa: S603
            ["git", "-C", str(tmp_path), "-c", "commit.gpgsign=false", *args],  # noqa: S607
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "test")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "catalog.json").write_text(_render(BASE))
    git("add", "docs/catalog.json")
    git("commit", "-q", "-m", "base")
    return tmp_path


def test_a_rebuild_that_moved_only_the_time_keeps_the_base_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path)
    path = repo / "docs" / "catalog.json"
    path.write_text(_render({**BASE, "generated_at_utc": "2026-12-08T18:33:00Z"}))
    assert keep_build_time.main(["--repo", str(repo)]) == 0
    assert path.read_text() == _render(BASE)
    assert "only the build time changed" in capsys.readouterr().out


def test_a_content_change_keeps_its_new_time(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    path = repo / "docs" / "catalog.json"
    changed = _render({**BASE, "generated_at_utc": "2026-12-08T18:33:00Z", "models": []})
    path.write_text(changed)
    assert keep_build_time.main(["--repo", str(repo)]) == 0
    assert path.read_text() == changed


def test_no_base_catalog_leaves_the_build(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    path = repo / "docs" / "catalog.json"
    path.write_text(_render({**BASE, "generated_at_utc": "2026-12-09T00:00:00Z"}))
    assert keep_build_time.main(["--repo", str(repo), "--base", "no-such-ref"]) == 0
    assert "2026-12-09" in path.read_text()


@pytest.mark.parametrize(
    ("base", "built", "expected"),
    [
        (_render(BASE), _render({**BASE, "generated_at_utc": "x"}), True),
        (_render(BASE), _render({**BASE, "models": []}), False),
        (_render(BASE), "not json", False),
        ("[]", "[]", False),
        (_render({"models": []}), _render({"models": []}), False),  # no timestamp to keep
    ],
)
def test_only_the_time_changed(base: str, built: str, expected: bool) -> None:
    assert keep_build_time.only_the_time_changed(base, built) is expected
