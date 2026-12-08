"""Keep docs/catalog.json as the base has it when only its build time changed.

update/build_catalog.py stamps ``generated_at_utc`` from the source docs'
modification times, and a CI checkout sets those to the checkout time, so
every workflow that rebuilt the catalog rewrote that one line even when
nothing else in it changed. Two refresh PRs open at the same time then
conflicted on it: on 2026-12-08 the catalog refresh went green twice and
conflicted twice, each time with a tracker refresh whose only catalog change
was the timestamp (#1746).

This restores the base's bytes when the rebuilt catalog differs from them
only in ``generated_at_utc``, the rule update/split_identity.py already
applies to the catalog refresh. Each refresh workflow runs it just before
update/automation_integrity.py. A catalog whose content changed keeps its new
timestamp, and the web's "updated" stamp then still says when the content last
changed.

Usage: ``python update/keep_build_time.py [--base REF]`` (default ``HEAD``).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG = "docs/catalog.json"


def base_text(ref: str, repo: Path = REPO_ROOT) -> str | None:
    """The catalog as ``ref`` has it, or None."""
    try:
        return subprocess.run(  # noqa: S603 — fixed git, argument vector only
            ["git", "-C", str(repo), "show", f"{ref}:{CATALOG}"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def only_the_time_changed(base: str, built: str) -> bool:
    """Whether ``built`` is ``base`` but for ``generated_at_utc``."""
    try:
        old: Any = json.loads(base)
        new: Any = json.loads(built)
    except ValueError:
        return False
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return False
    if "generated_at_utc" not in old:
        return False
    return bool({**new, "generated_at_utc": old["generated_at_utc"]} == old)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--base", default="HEAD", help="the revision to compare with")
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)

    path = args.repo / CATALOG
    built = path.read_text(encoding="utf-8")
    base = base_text(args.base, args.repo)
    if base is None:
        print(f"keep_build_time: no {CATALOG} at {args.base}; the build stands", file=sys.stderr)
        return 0
    if built != base and only_the_time_changed(base, built):
        path.write_text(base, encoding="utf-8")
        print(f"keep_build_time: only the build time changed; kept {args.base}'s {CATALOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
