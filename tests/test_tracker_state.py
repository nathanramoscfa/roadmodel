"""The stored page hashes of the refresh jobs (update/tracker_state.py).

Each test runs a tracker's real gate on a made-up page, against a made-up
GitHub that keeps artifacts in memory: an unchanged page, a changed page, a
missing hash, an unreadable one, and two jobs at once.
"""

from __future__ import annotations

import importlib
import io
import json
import sys
import threading
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
FIXTURES = REPO_ROOT / "tests" / "fixtures"
NAMES = ("claude-code", "codex", "gemini", "deepseek")
WORKFLOWS = {**{name: f"update-{name}.yml" for name in NAMES}, "catalog": "update-models.yml"}

# tracker: (gate module, fetch function, docs page, an edit inside its scope)
PAGES: dict[str, tuple[str, str, str, tuple[str, str]]] = {
    "claude-code": (
        "check_claude_code_source",
        "fetch_text",
        "model-config-sample.md",
        ("`low`, `medium`, `high`, `xhigh`, `max`", "`low`, `medium`, `high`, `ultra`"),
    ),
    "codex": (
        "check_codex_source",
        "fetch_text",
        "codex-config-reference-sample.md",
        ("minimal | low | medium | high | xhigh", "minimal | low | medium | high | ultra"),
    ),
    "gemini": (
        "check_gemini_source",
        "fetch_html",
        "gemini-thinking-sample.html",
        ("low, high</td>", "low, medium, high</td>"),
    ),
    "deepseek": ("check_deepseek_source", "fetch_html", "deepseek-thinking-sample.html", ("", "")),
}


def _load(name: str) -> Any:
    sys.path.insert(0, str(UPDATE_DIR))
    try:
        return importlib.reload(importlib.import_module(name))
    finally:
        sys.path.pop(0)


class FakeGitHub:
    """Artifacts and issues in memory. ``down`` makes every read fail."""

    repo = "owner/repo"

    def __init__(self) -> None:
        self.stored: list[dict[str, Any]] = []
        self.issues: dict[int, tuple[str, str]] = {}
        self.down: Exception | None = None
        self.lock = threading.Lock()

    def upload(self, name: str, folder: Path, **run: Any) -> None:
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for path in sorted(folder.iterdir()):
                archive.write(path, path.name)
        self.add(name, data.getvalue(), **run)

    def add(self, name: str, data: bytes, expired: bool = False, **run: Any) -> None:
        with self.lock:
            number = len(self.stored) + 1
            self.stored.append(
                {
                    "id": number,
                    "name": name,
                    "expired": expired,
                    "created_at": f"2027-01-{number:02d}T00:00:00Z",
                    "data": data,
                    "workflow_run": {
                        "head_branch": "main",
                        "repository_id": 1,
                        "head_repository_id": 1,
                        **run,
                    },
                }
            )

    def artifacts(self, name: str) -> list[dict[str, Any]]:
        if self.down:
            raise self.down
        return [a for a in self.stored if a["name"] == name]

    def download(self, artifact: dict[str, Any]) -> bytes:
        return bytes(artifact["data"])

    def open_issues(self, title: str) -> list[tuple[int, str]]:
        return [(n, body) for n, (t, body) in self.issues.items() if t == title]

    def create_issue(self, title: str, body: str) -> None:
        self.issues[len(self.issues) + 1] = (title, body)

    def close_issue(self, number: int) -> None:
        del self.issues[number]


class Job:
    """One tracker's daily run, on its own checkout like a runner's: restore,
    the real gate, the snapshot refresh, promote, save and upload."""

    def __init__(
        self, name: str, github: FakeGitHub, tmp: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.name, self.github, self.tmp = name, github, tmp
        self.state = _load("tracker_state")
        self.tracker = self.state.TRACKERS[name]
        module, self.fetch, page, self.edit = PAGES[name]
        self.gate = _load(module)
        self.page = (FIXTURES / page).read_text()
        self.changelog = b"## 2.1.1\n\n- Made-up release.\n"
        self.monkeypatch = monkeypatch
        # The fixtures are slices of the live pages, below the real size floor.
        monkeypatch.setattr(self.gate, "validate_docs", lambda text, cfg: None)
        self.committed = tmp / "committed"
        self.committed.mkdir(parents=True)
        self.commit_snapshot()

    def signature(self) -> str:
        self.monkeypatch.setattr(self.gate, self.fetch, lambda url: self.page)
        make = getattr(self.gate, "docs_signature", None) or self.gate.facts_signature
        return str(make())

    def commit_snapshot(self) -> None:
        """What main holds once a refresh pull request with this page merged."""
        sha, rest = self.signature().split("  ")
        snapshot = {"section_sha256": sha, "source_url": rest.split("#")[0]}
        (self.committed / self.tracker.snapshot).write_text(json.dumps(snapshot))

    def run(self, day: str) -> tuple[str, bool]:
        """(restore's answer, whether the run would call the model)."""
        cache = self.tmp / day
        mp = self.monkeypatch
        mp.setattr(self.state, "CACHE_DIR", cache)
        mp.setattr(self.state, "UPDATE_DIR", self.committed)
        mp.setattr(self.gate, "CACHE_DIR", cache)
        mp.setattr(self.gate, self.fetch, lambda url: self.page)
        restored = self.state.restore(self.name, self.github)
        for attr in ("DOCS_HASH_PATH", "DOCS_HASH_STAGING_PATH"):
            mp.setattr(self.gate, attr, cache / getattr(self.gate, attr).name)
        make = getattr(self.gate, "docs_signature", None) or self.gate.facts_signature
        called = self.gate.check_source(
            make, self.gate.DOCS_HASH_PATH, self.gate.DOCS_HASH_STAGING_PATH, "docs"
        )
        if self.name == "claude-code":
            mp.setattr(self.gate, "fetch_bytes", lambda url: self.changelog)
            for attr in ("HASH_PATH", "HASH_STAGING_PATH"):
                mp.setattr(self.gate, attr, cache / getattr(self.gate, attr).name)
            called |= self.gate.check_source(
                self.gate.changelog_signature,
                self.gate.HASH_PATH,
                self.gate.HASH_STAGING_PATH,
                "CHANGELOG",
            )
            (cache / "claude-code-last-version.new").write_text("2.1.1\n")
        for staged in list(cache.glob("*.new")):
            staged.rename(staged.with_suffix(""))
        folder = self.tmp / f"{day}-upload"
        self.state.save(self.name, folder)
        self.github.upload(self.state.artifact_name(self.name), folder)
        return restored, called


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.mark.parametrize("name", NAMES)
def test_an_unchanged_page_calls_no_model(
    name: str, github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job(name, github, tmp_path, monkeypatch)
    job.run("day1")
    assert [job.run(f"day{d}") for d in (2, 3, 4)] == [("restored", False)] * 3


@pytest.mark.parametrize("name", NAMES)
def test_a_changed_page_calls_the_model_once(
    name: str, github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job(name, github, tmp_path, monkeypatch)
    job.run("day1")
    if name == "deepseek":
        # Its facts live in one table; a changed fact is a changed digest.
        monkeypatch.setattr(
            job.gate, "build_snapshot", lambda *a, **k: {"section_sha256": "b" * 64}
        )
    else:
        before, after = job.edit
        assert before in job.page
        job.page = job.page.replace(before, after, 1)
    # The refresh pull request stays open: main's snapshot still holds the old page.
    assert job.run("day2") == ("restored", True)
    assert job.run("day3") == ("restored", False)


@pytest.mark.parametrize("name", NAMES)
def test_a_missing_hash_is_named_and_costs_nothing_on_an_unchanged_page(
    name: str, github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job(name, github, tmp_path, monkeypatch)
    # Claude Code's CHANGELOG has no committed copy, so that one call is made.
    assert job.run("day1") == ("missing", name == "claude-code")
    assert job.run("day2") == ("restored", False)


def test_a_missing_hash_still_sees_a_page_that_changed(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job("codex", github, tmp_path, monkeypatch)
    job.page = job.page.replace(*job.edit, 1)
    assert job.run("day1") == ("missing", True)


def test_a_new_changelog_alone_calls_the_model(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = Job("claude-code", github, tmp_path, monkeypatch)
    job.run("day1")
    job.changelog = b"## 2.1.2\n\n- Another made-up release.\n" + job.changelog
    assert job.run("day2") == ("restored", True)
    assert job.run("day3") == ("restored", False)


class Catalog:
    """The catalog refresh's hourly and daily runs on made-up pages: restore,
    the real gate (update/check_sources.py), promote, save and upload."""

    def __init__(self, github: FakeGitHub, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.github, self.tmp, self.monkeypatch = github, tmp, monkeypatch
        self.state, self.gate = _load("tracker_state"), _load("check_sources")
        self.cursor, self.google, self.runs = b"cursor page 1", '{"price": 1}', 0
        self.update = tmp / "repo" / "update"
        self.update.mkdir(parents=True)

    def run(self, daily: bool = False) -> tuple[str, bool, bool]:
        """(restore's answer, refresh started, model called)."""
        self.runs += 1
        cache, out = self.tmp / f"run{self.runs}", self.tmp / f"out{self.runs}"
        (self.update / "catalog-google.json").write_text(self.google)
        mp = self.monkeypatch
        mp.setattr(self.state, "CACHE_DIR", cache)
        for attr, path in {
            "UPDATE_DIR": self.update,
            "CACHE_DIR": cache,
            "HASH_PATH": cache / "sources-hash",
            "HASH_STAGING_PATH": cache / "sources-hash.new",
            "SUMMARY_PATH": self.tmp / "summary",
        }.items():
            mp.setattr(self.gate, attr, path)
        mp.setattr(self.gate, "fetch_bytes", lambda url: self.cursor)
        mp.setenv("GITHUB_OUTPUT", str(out))
        mp.setattr(sys, "argv", ["check_sources.py", "--cursor-due", str(daily).lower()])
        restored = self.state.restore("catalog", self.github)
        assert self.gate.main() == 0
        (cache / "sources-hash.new").rename(cache / "sources-hash")
        folder = self.tmp / f"upload{self.runs}"
        self.state.save("catalog", folder)
        self.github.upload(self.state.artifact_name("catalog"), folder)
        answers = dict(line.split("=", 1) for line in out.read_text().splitlines())
        return restored, answers["changed"] == "true", answers["cursor_changed"] == "true"


@pytest.fixture
def catalog(github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Catalog:
    job = Catalog(github, tmp_path, monkeypatch)
    job.run(daily=True)
    return job


def test_the_catalog_refresh_calls_no_model_for_an_unchanged_page(catalog: Catalog) -> None:
    for daily in (False, False, True, False, True):
        assert catalog.run(daily) == ("restored", False, False)


def test_a_changed_cursor_page_calls_the_model_once_on_the_daily_run(catalog: Catalog) -> None:
    catalog.cursor = b"cursor page 2"
    assert catalog.run() == ("restored", False, False)
    assert catalog.run(daily=True) == ("restored", True, True)
    assert catalog.run(daily=True) == ("restored", False, False)


def test_a_changed_provider_page_needs_no_model(catalog: Catalog) -> None:
    catalog.google = '{"price": 2}'
    assert catalog.run() == ("restored", True, False)
    assert catalog.run(daily=True) == ("restored", False, False)


def test_lost_source_hashes_are_named_and_cost_one_call(catalog: Catalog) -> None:
    """What the evicted cache did in silence: the hourly run that lost the
    hashes made the next daily run call the model."""
    catalog.github.stored.clear()
    assert catalog.run() == ("missing", True, False)
    assert catalog.run(daily=True) == ("restored", True, True)
    assert catalog.run(daily=True) == ("restored", False, False)


@pytest.mark.parametrize(
    "text", ["", "cursor abc\n", "0" * 64 + "  https://cursor.com/docs\n", f"cursor {'a' * 64}"]
)
def test_damaged_source_hashes_are_refused(text: str) -> None:
    state = _load("tracker_state")
    with pytest.raises(state.StateUnreadable):
        state.check_text("sources-hash", text)
    state.check_text("sources-hash", f"cursor {'a' * 64}\ntracker:gemini-thinking {'b' * 64}\n")


def test_an_unreadable_hash_stops_the_run_and_writes_nothing(
    github: FakeGitHub,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state = _load("tracker_state")
    monkeypatch.setattr(state, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(state, "GitHub", lambda repo, token: github)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    name = state.artifact_name("codex")

    def zipped(**files: str) -> bytes:
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for filename, text in files.items():
                archive.writestr(filename.replace("_", "-"), text)
        return data.getvalue()

    for damaged in (
        b"not a zip",
        zipped(other="x"),
        zipped(codex_docs_hash=""),
        zipped(codex_docs_hash="0" * 64),
        zipped(codex_docs_hash="x" * 20_000),
    ):
        github.add(name, damaged)
        assert state.main(["restore", "codex"]) == 1
    github.down = state.StateUnreadable("GitHub API GET failed: HTTP 503")
    assert state.main(["restore", "codex"]) == 1
    assert capsys.readouterr().out.count("::error::tracker_state: restore codex") == 6
    assert not (tmp_path / "cache").exists() and not (tmp_path / "out").exists()


def test_two_jobs_at_once_keep_their_own_hashes(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """All five jobs store at the same moment; each finds its own next time."""
    state = _load("tracker_state")
    start = threading.Barrier(len(WORKFLOWS))
    texts = {name: f"{i}" * 64 + f"  https://x.test/{name}\n" for i, name in enumerate(NAMES)}
    texts["catalog"] = f"cursor {'a' * 64}\nprovider:google {'b' * 64}\n"

    def store(name: str) -> None:
        folder = tmp_path / name
        folder.mkdir()
        (folder / state.TRACKERS[name].docs_hash).write_text(texts[name])
        start.wait()
        github.upload(state.artifact_name(name), folder)

    jobs = [threading.Thread(target=store, args=(name,)) for name in WORKFLOWS]
    for job in jobs:
        job.start()
    for job in jobs:
        job.join()
    monkeypatch.setattr(state, "CACHE_DIR", tmp_path / "cache")
    for name, text in texts.items():
        assert state.restore(name, github) == "restored"
        assert (tmp_path / "cache" / state.TRACKERS[name].docs_hash).read_text() == text


def test_two_runs_of_one_tracker_leave_the_newer_hash(github: FakeGitHub) -> None:
    state = _load("tracker_state")
    name = state.artifact_name("codex")
    github.add(name, b"older")
    github.add(name, b"newer")
    found = state.newest(list(reversed(github.artifacts(name))), "codex")
    assert found is not None and found["data"] == b"newer"


def test_only_this_repositorys_main_branch_is_trusted(github: FakeGitHub) -> None:
    state = _load("tracker_state")
    name = state.artifact_name("codex")
    github.add(name, b"ours")
    github.add(name, b"a branch", head_branch="feature")
    github.add(name, b"a fork's main", head_repository_id=2)
    github.add(name, b"expired", expired=True)
    found = state.newest(github.artifacts(name), "codex")
    assert found is not None and found["data"] == b"ours"


def test_a_lost_hash_is_one_issue_that_closes_itself(github: FakeGitHub) -> None:
    state = _load("tracker_state")
    assert state.report("codex", "missing", github, "url") == "reported"
    assert state.report("gemini", "missing", github, "url") == "already reported"
    assert [title for title, _ in github.issues.values()] == [state.ISSUE_TITLE]
    # The hourly catalog run must not close another job's report within the hour.
    assert state.report("catalog", "restored", github, "url") == "nothing to report"
    assert state.report("codex", "restored", github, "url") == "closed 1"
    assert github.issues == {}


def test_github_retries_a_passing_error_and_names_a_lasting_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _load("tracker_state")
    monkeypatch.setattr(state.time, "sleep", lambda seconds: None)
    codes: list[int] = []

    class Response:
        def __init__(self, code: int) -> None:
            self.status_code, self.ok = code, code < 400

        def json(self) -> dict[str, Any]:
            return {"artifacts": []}

    def answers(*sequence: int) -> None:
        codes[:] = sequence
        monkeypatch.setattr(state.requests, "request", lambda *a, **k: Response(codes.pop(0)))

    client = state.GitHub("owner/repo", "token")
    answers(502, 200)
    assert client.artifacts("x") == []
    answers(503, 503, 503)
    with pytest.raises(state.StateUnreadable, match="HTTP 503"):
        client.artifacts("x")
    answers(403, 200)
    with pytest.raises(state.StateUnreadable, match="HTTP 403"):
        client.artifacts("x")
    assert codes == [200], "a refusal is not retried"


@pytest.mark.parametrize("name", NAMES)
def test_the_committed_snapshot_holds_a_usable_hash(name: str) -> None:
    state = _load("tracker_state")
    tracker = state.TRACKERS[name]
    state.check_text(tracker.docs_hash, state.committed_signature(tracker))
    sources = json.loads((UPDATE_DIR / f"sources-{name}.json").read_text())
    url = json.loads((UPDATE_DIR / tracker.snapshot).read_text())["source_url"]
    assert url in [v["url"] for v in sources.values() if isinstance(v, dict) and "url" in v]


@pytest.mark.parametrize("name", WORKFLOWS)
def test_the_workflow_restores_before_the_gate_and_stores_last(name: str) -> None:
    state = _load("tracker_state")
    path = REPO_ROOT / ".github" / "workflows" / WORKFLOWS[name]
    (job,) = yaml.safe_load(path.read_text())["jobs"].values()
    steps = job["steps"]
    runs = [str(s.get("run", "")) for s in steps]
    assert job["permissions"] == {"contents": "read", "actions": "read"}
    assert not any("actions/cache" in str(s.get("uses", "")) for s in steps)
    at = {
        key: next(i for i, run in enumerate(runs) if text in run)
        for key, text in {
            "restore": f"tracker_state.py restore {name}",
            "report": f"tracker_state.py report {name}",
            "gate": "update/check_sources.py --" if name == "catalog" else "_source.py",
            "save": f"tracker_state.py save {name}",
        }.items()
    }
    promote = next(i for i, s in enumerate(steps) if str(s.get("name")).startswith("Promote"))
    assert at["restore"] < at["report"] < at["gate"] < promote < at["save"]
    # Only the catalog's reader report, which may fail the run on purpose, comes after.
    assert len(steps) - at["save"] == (3 if name == "catalog" else 2)
    assert steps[at["report"]]["continue-on-error"] is True
    upload = steps[at["save"] + 1]
    assert upload["with"]["name"] == state.artifact_name(name)
    assert upload["with"]["if-no-files-found"] == "error"
    for step in (steps[at["save"]], upload):
        assert step["if"] == "success() && github.event.inputs.dry_run != 'true'"
