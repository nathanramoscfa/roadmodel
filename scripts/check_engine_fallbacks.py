# scripts/check_engine_fallbacks.py
"""Daily alarm: the recommender keeps answering from its backup engines.

Every operator-lane /recommend call runs the engine the caller chose (or the
default) and, if that engine fails, the next engine in the fallback chain
(service/app/engines.json). The caller still gets an answer, so a broken
engine shows nowhere but here: `web/app/api/recommend/route.ts` stamps both
hints into `audit_log.cache_stats` on every answered call, `requested_engine`
(the one asked for) and `engine` (the one that answered).

This check reads the operator rows answered in the last week (the daily soak
included, so a quiet week still has a sample) and fails when

  * at least MIN_FALLBACKS answers came from a backup and they are at least
    FALLBACK_SHARE of all answers, or
  * one requested engine was asked at least MIN_CALLS times and at least
    ENGINE_SHARE of its answers came from a backup (a broken menu engine
    the default's traffic would hide).

The output is engine hints and counts only: never a row id, a user id or any
other `cache_stats` content. Exit 0 = healthy, 1 = falling back (cron-health.yml
turns that into a tracking issue), 2 = could not read the ledger.

Usage (SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY in the environment):
    python scripts/check_engine_fallbacks.py [--hours 168]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

MIN_FALLBACKS = 3
FALLBACK_SHARE = 0.25
MIN_CALLS = 3
ENGINE_SHARE = 0.5
PAGE = 1000
# Only the column the rule reads: the engine hints live in cache_stats.
SELECT = "cache_stats"

Row = dict[str, Any]
PageReader = Callable[[str, int, int], list[Row]]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Credentials may only reach the explicitly requested origin."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def engines_of(row: Row) -> tuple[str, str] | None:
    """(requested, answered) for an answered engine call, else None."""
    stats = row.get("cache_stats")
    if not isinstance(stats, dict) or stats.get("provider") != "recommend-engine":
        return None
    requested, answered = stats.get("requested_engine"), stats.get("engine")
    if isinstance(requested, str) and isinstance(answered, str) and requested and answered:
        return requested, answered
    return None


@dataclass
class Tally:
    calls: Counter[str] = field(default_factory=Counter)
    fell_back: Counter[str] = field(default_factory=Counter)
    answered_by: dict[str, Counter[str]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.calls.values())

    @property
    def fallbacks(self) -> int:
        return sum(self.fell_back.values())


def tally(rows: Iterable[Row]) -> Tally:
    out = Tally()
    for row in rows:
        pair = engines_of(row)
        if pair is None:
            continue
        requested, answered = pair
        out.calls[requested] += 1
        if answered != requested:
            out.fell_back[requested] += 1
            out.answered_by.setdefault(requested, Counter())[answered] += 1
    return out


def alarms(t: Tally) -> list[str]:
    """Why the week's answers count as falling back, one line each; empty when healthy."""
    found: list[str] = []
    if t.total and t.fallbacks >= MIN_FALLBACKS and t.fallbacks / t.total >= FALLBACK_SHARE:
        found.append(
            f"{t.fallbacks} of {t.total} answers ({t.fallbacks / t.total:.0%}) came from a "
            f"backup engine (alarm at {MIN_FALLBACKS}+ and {FALLBACK_SHARE:.0%}+)"
        )
    for hint, calls in sorted(t.calls.items()):
        backed = t.fell_back[hint]
        if calls >= MIN_CALLS and backed / calls >= ENGINE_SHARE:
            found.append(
                f"{hint}: {backed} of {calls} answers ({backed / calls:.0%}) came from a "
                f"backup engine (alarm at {MIN_CALLS}+ calls and {ENGINE_SHARE:.0%}+)"
            )
    return found


def read_rows(since_iso: str, page: PageReader) -> list[Row]:
    """Every answered operator row since `since_iso`, page by page."""
    rows: list[Row] = []
    start = 0
    while True:
        chunk = page(since_iso, start, start + PAGE - 1)
        rows.extend(chunk)
        if len(chunk) < PAGE:
            return rows
        start += PAGE


def postgrest_page(base_url: str, key: str) -> PageReader:
    def read(since_iso: str, start: int, end: int) -> list[Row]:
        query = urllib.parse.urlencode(
            {
                "select": SELECT,
                "funded_by": "eq.operator",
                "outcome": "eq.ok",
                "ts": f"gte.{since_iso}",
                "order": "id",
            }
        )
        req = urllib.request.Request(  # noqa: S310  (https only, checked in main)
            f"{base_url.rstrip('/')}/rest/v1/audit_log?{query}",
            headers={
                "apikey": key,
                "Authorization": f"Bearer {key}",
                "Range-Unit": "items",
                "Range": f"{start}-{end}",
            },
        )
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as resp:  # noqa: S310  # nosec B310
            body = json.loads(resp.read())
        if not isinstance(body, list):
            raise ValueError("audit_log read did not return a list")
        return body

    return read


def report(t: Tally, hours: float) -> list[str]:
    lines = [
        f"engine-fallbacks: {t.total} answered engine calls in the last {hours:g}h, "
        f"{t.fallbacks} from a backup engine"
    ]
    for hint, calls in sorted(t.calls.items()):
        backed = t.fell_back[hint]
        by = ", ".join(f"{h} x{n}" for h, n in sorted(t.answered_by.get(hint, Counter()).items()))
        lines.append(
            f"  {hint}: {calls} asked, {backed} answered by a backup{f' ({by})' if by else ''}"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hours", type=float, default=168.0)
    args = parser.parse_args(argv)

    base_url = os.environ.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url.startswith("https://") or not key:
        print("engine-fallbacks: SUPABASE_URL (https) and SUPABASE_SERVICE_ROLE_KEY are required")
        return 2

    since = (datetime.now(UTC) - timedelta(hours=args.hours)).isoformat()
    try:
        rows = read_rows(since, postgrest_page(base_url, key))
    except (urllib.error.URLError, ValueError, OSError) as err:
        # The error class only: a URLError string can carry the request URL.
        print(f"engine-fallbacks: could not read audit_log ({type(err).__name__})")
        return 2

    t = tally(rows)
    for line in report(t, args.hours):
        print(line)
    found = alarms(t)
    for why in found:
        print(f"  FALLING BACK: {why}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
