"""Keep the page hashes of the docs trackers and the catalog refresh between runs.

The Claude Code, Codex, Gemini and DeepSeek trackers call a model only when
their page changed, so each needs the page hash of its last run. So does the
catalog refresh (``catalog``, update-models.yml), for Cursor's page. Until 2027-01
the hash lived in the Actions cache, which GitHub trims to 10 GiB by dropping
the entries unused for longest. Test caches filled it, and a hash used once a day
was often gone by the next run: in December 2026, 54 of the trackers' 67 model
calls followed a missing hash, and 44 of the 67 had no page change behind them.
The catalog refresh runs hourly and lost its hash less often, but an hourly run
without one forgot Cursor's page, and the next daily run then called the model:
5 of its 10 scheduled calls that month followed such a loss.

Each run now stores its hash as a workflow artifact, kept for 90 days and
renewed daily. That needs no push and no pull request, starts no workflow, and
changes no file the security allowances are bound to. Every run writes its own
artifact, so two runs cannot overwrite each other.

    python update/tracker_state.py restore codex          # before the gate
    python update/tracker_state.py save codex --to DIR    # then upload DIR
    python update/tracker_state.py report codex --state missing|restored

``restore`` never passes a problem over in silence:

- **unreadable** (GitHub's API fails, or the artifact is damaged): exit 1. The
  run stops before any model call, and cron-health.yml reports the red run.
- **missing** (no artifact): the docs hash is taken from the committed snapshot's
  ``section_sha256``, which is the same digest, so an unchanged page still costs
  nothing. Claude Code's CHANGELOG and Cursor's page have no committed copy, so
  those two make one call. ``report`` opens an issue, and the next run of the
  same job that finds its hash closes it. The run stays green because the refresh merger refuses a pull
  request from a red run (scripts/cron_pr.py).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

UPDATE_DIR = Path(__file__).resolve().parent
CACHE_DIR = UPDATE_DIR / ".cache"
API_URL = "https://api.github.com"
ISSUE_TITLE = "chore(cron): a refresh job lost its stored page hash"
MAX_BYTES = 10_000
ATTEMPTS = 3

_SIGNATURE = re.compile(r"[0-9a-f]{64}  https://\S+\n")
_VERSION = re.compile(r"\d+(\.\d+)+\n")
# update/check_sources.py: one "<source> <digest>" line per source.
_SOURCES = re.compile(r"([a-z][a-z0-9:-]* [0-9a-f]{64}\n)+")


class StateUnreadable(RuntimeError):
    """The stored hash may exist, but this run could not read it."""


@dataclass(frozen=True)
class Tracker:
    """One job's files in ``update/.cache``. ``suffix`` ends the docs signature
    a docs tracker's gate writes (update/check_<name>_source.py); ``snapshot`` is
    the committed file that holds the same digest, None where there is none."""

    docs_hash: str
    snapshot: str | None = None
    suffix: str = ""
    others: tuple[str, ...] = ()


TRACKERS = {
    "claude-code": Tracker(
        "claude-code-docs-hash",
        "claude-code-effort.json",
        "#effort-thinking",
        ("claude-code-hash", "claude-code-last-version"),
    ),
    "codex": Tracker("codex-docs-hash", "codex-reasoning.json", "#reasoning"),
    "gemini": Tracker("gemini-docs-hash", "gemini-thinking.json", "#facts"),
    "deepseek": Tracker("deepseek-docs-hash", "deepseek-thinking.json", "#facts"),
    "catalog": Tracker("sources-hash"),
}


def artifact_name(name: str) -> str:
    return f"tracker-state-{name}"


class GitHub:
    """The few REST calls this script makes, each retried on a passing error."""

    def __init__(self, repo: str, token: str) -> None:
        self.repo = repo
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        problem = ""
        for attempt in range(ATTEMPTS):
            if attempt:
                time.sleep(2**attempt)
            try:
                response = requests.request(method, url, headers=self.headers, timeout=30, **kwargs)
            except requests.RequestException as exc:
                problem = type(exc).__name__
                continue
            if response.ok:
                return response
            problem = f"HTTP {response.status_code}"
            if response.status_code < 500 and response.status_code != 429:
                break
        raise StateUnreadable(f"GitHub API {method} failed: {problem}")

    def artifacts(self, name: str) -> list[dict[str, Any]]:
        url = f"{API_URL}/repos/{self.repo}/actions/artifacts"
        payload = self.request("GET", url, params={"name": name, "per_page": 100}).json()
        return list(payload["artifacts"])

    def download(self, artifact: dict[str, Any]) -> bytes:
        return self.request("GET", str(artifact["archive_download_url"])).content

    def open_issues(self, title: str) -> list[tuple[int, str]]:
        url = f"{API_URL}/repos/{self.repo}/issues"
        found = self.request("GET", url, params={"state": "open", "per_page": 100}).json()
        return [
            (i["number"], i["body"] or "")
            for i in found
            if i["title"] == title and "pull_request" not in i
        ]

    def create_issue(self, title: str, body: str) -> None:
        url = f"{API_URL}/repos/{self.repo}/issues"
        self.request("POST", url, json={"title": title, "body": body})

    def close_issue(self, number: int) -> None:
        url = f"{API_URL}/repos/{self.repo}/issues/{number}"
        self.request("PATCH", url, json={"state": "closed"})


def newest(artifacts: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    """The latest artifact a run of this repository's own main branch stored. A
    pull request can upload any name, from a fork's "main" too, and is refused."""
    ours = []
    for artifact in artifacts:
        run = artifact.get("workflow_run") or {}
        if (
            artifact["name"] == artifact_name(name)
            and not artifact["expired"]
            and run.get("head_branch") == "main"
            and run.get("repository_id") is not None
            and run.get("head_repository_id") == run.get("repository_id")
        ):
            ours.append(artifact)
    return max(ours, key=lambda a: (str(a["created_at"]), int(a["id"])), default=None)


def check_text(filename: str, text: str) -> None:
    pattern = _VERSION if filename.endswith("-last-version") else _SIGNATURE
    if filename == TRACKERS["catalog"].docs_hash:
        pattern = _SOURCES
    if not pattern.fullmatch(text):
        raise StateUnreadable(f"{filename} does not hold what its tracker writes")


def unpack(data: bytes, tracker: Tracker) -> dict[str, str]:
    """The tracker's own files from the artifact's zip, each checked."""
    files: dict[str, str] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for filename in (tracker.docs_hash, *tracker.others):
                if filename not in archive.namelist():
                    continue
                if archive.getinfo(filename).file_size > MAX_BYTES:
                    raise StateUnreadable(f"{filename} is too large")
                files[filename] = archive.read(filename).decode("utf-8")
    except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
        raise StateUnreadable(f"damaged artifact: {type(exc).__name__}") from exc
    if tracker.docs_hash not in files:
        raise StateUnreadable(f"{tracker.docs_hash} is not in the artifact")
    for filename, text in files.items():
        check_text(filename, text)
    return files


def committed_signature(tracker: Tracker) -> str | None:
    """The docs signature of the snapshot main holds, as the gate writes it."""
    if tracker.snapshot is None:
        return None
    snapshot = json.loads((UPDATE_DIR / tracker.snapshot).read_text())
    return f"{snapshot['section_sha256']}  {snapshot['source_url']}{tracker.suffix}\n"


def restore(name: str, github: GitHub) -> str:
    """Write the stored files into ``update/.cache``. Returns ``restored`` or
    ``missing``; raises StateUnreadable, having written nothing."""
    tracker = TRACKERS[name]
    found = newest(github.artifacts(artifact_name(name)), name)
    if found is None:
        known = committed_signature(tracker)
        files, state = {tracker.docs_hash: known} if known else {}, "missing"
    else:
        files, state = unpack(github.download(found), tracker), "restored"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for filename, text in files.items():
        (CACHE_DIR / filename).write_text(text)
    return state


def save(name: str, folder: Path) -> list[str]:
    """Copy the promoted files to ``folder`` for the upload step. Only the docs
    hash must be there: a page whose first read failed has none yet."""
    tracker = TRACKERS[name]
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for filename in (tracker.docs_hash, *tracker.others):
        source = CACHE_DIR / filename
        if not source.exists() and filename != tracker.docs_hash:
            print(f"::warning::tracker_state: {filename} is absent, so the next run re-reads it")
            continue
        if not source.exists():
            raise StateUnreadable(f"{filename} was never written")
        text = source.read_text()
        check_text(filename, text)
        (folder / filename).write_text(text)
        saved.append(filename)
    return saved


def report(name: str, state: str, github: GitHub, run_url: str) -> str:
    """One open issue while a hash is missing, closed by the job it names."""
    issues = github.open_issues(ISSUE_TITLE)
    if state == "restored":
        own = [number for number, body in issues if body.startswith(f"`{name}`")]
        for number in own:
            github.close_issue(number)
        return f"closed {len(own)}" if own else "nothing to report"
    if issues:
        return "already reported"
    github.create_issue(
        ISSUE_TITLE,
        f"`{name}` found no stored page hash (update/tracker_state.py). A docs tracker then "
        "compares its page with the committed snapshot. Claude Code's CHANGELOG and Cursor's "
        "page (`catalog`) have no committed copy, so those two jobs make one model call.\n\n"
        f"Run: {run_url}\n\n"
        "This is expected once, on the first run after the hashes moved out of the Actions "
        "cache. The next run of this job that finds its hash closes the issue. If it keeps "
        "coming back, look at the run's upload step.",
    )
    return "reported"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("command", choices=("restore", "save", "report"))
    parser.add_argument("tracker", choices=sorted(TRACKERS))
    parser.add_argument("--to", type=Path, help="save: the folder the upload step reads")
    parser.add_argument(
        "--state", choices=("restored", "missing"), help="report: what restore said"
    )
    args = parser.parse_args(argv)
    if args.command == "save" and args.to is None:
        parser.error("save needs --to")
    if args.command == "report" and args.state is None:
        parser.error("report needs --state")

    env = os.environ
    github = GitHub(env.get("GITHUB_REPOSITORY", ""), env.get("GH_TOKEN", ""))
    try:
        if args.command == "save":
            print(f"tracker_state: saved {', '.join(save(args.tracker, args.to))}")
        elif args.command == "report":
            run_url = (
                f"https://github.com/{github.repo}/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
            )
            print(f"tracker_state: {report(args.tracker, args.state, github, run_url)}")
        else:
            state = restore(args.tracker, github)
            if state == "missing":
                print(
                    f"::warning::tracker_state: no stored hash for {args.tracker}; "
                    "its page is compared with the committed snapshot where there is one"
                )
            print(f"tracker_state: {args.tracker} {state}")
            if env.get("GITHUB_OUTPUT"):
                with open(env["GITHUB_OUTPUT"], "a") as fh:
                    fh.write(f"state={state}\n")
    except StateUnreadable as exc:
        print(f"::error::tracker_state: {args.command} {args.tracker}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
