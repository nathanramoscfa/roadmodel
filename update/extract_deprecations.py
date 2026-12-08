"""Read each maker's own deprecations page into its price snapshot.

Google, OpenAI and Anthropic each publish the models they will shut down, the
date and the model to move to. Until 2026-12 nothing here read those pages, so
a model left the catalog only when update/supersede.py found a successor that
beat it on benchmarks: Google deprecated Gemini 4 Argon (shut down 2026-12-15,
calls routed to Gemini 4 Carbon) while Carbon, unmeasured by Artificial
Analysis, could not clear Argon's measured AA Index, and the catalog kept
recommending a model eight days from shutdown.

For each maker this writes a ``deprecations`` list into
``update/catalog-<provider>.json``: one entry per catalog model the page gives
a shutdown date, with the page's replacement mapped to a catalog id where the
catalog carries it::

    {"id": "gemini-4-argon", "shutdown": "2026-12-15",
     "replacement": "gemini-4-carbon", "replacement_api": "gemini-4-carbon"}

update/supersede.py reads it: the replacement supersedes the model at once
(the recommender leaves it out), and the model retires on its shutdown date.
update/check_sources.py signs the snapshots, so a new announcement starts the
hourly refresh. The snapshots stay plain data, which update/automation_integrity.py
admits as it does a price.

The pages are tables. Google's is Markdoc (``{% table %}`` rows of ``* cell``
lines); OpenAI's and Anthropic's are pipe tables. A table counts when its
header names a model column and a shutdown (or retirement) date column; a
replacement column and a status column are read when present. A row whose
status is Active, or whose date is "not sooner than", "to be announced" or
"no shutdown date", names no shutdown and is skipped.

Fail-open per maker, never quiet: a page that cannot be fetched or holds no
such table keeps the committed list (from git, since the price reader that
ran before rewrote the snapshot without it), and the maker is printed on
stdout as ``FAILED <provider>`` and counted in the exit status, so the
workflow files a reader-failure issue.

Usage::

    python update/extract_deprecations.py            # every maker, write
    python update/extract_deprecations.py --input google=page.md --dry-run
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

UPDATE_DIR = Path(__file__).resolve().parent
REPO_ROOT = UPDATE_DIR.parent
SELECTOR_PATH = REPO_ROOT / "docs" / "model-selector.txt"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

from build_catalog import _parse_attrs  # noqa: E402
from selector_re import MODEL_RE  # noqa: E402
from stale_claims import maker_of  # noqa: E402

SOURCES: dict[str, str] = {
    "google": "https://ai.google.dev/gemini-api/docs/deprecations.md.txt",
    "openai": "https://developers.openai.com/api/docs/deprecations.md",
    "anthropic": "https://platform.claude.com/docs/en/about-claude/model-deprecations.md",
}
USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

_OPTIONS_RE = re.compile(r"<model-options>(.*?)</model-options>", re.DOTALL)
_ID_RE = re.compile(r"[a-z0-9][a-z0-9.\-]{1,63}")
_TICKED_RE = re.compile(r"`([a-z0-9][a-z0-9.\-]{1,63})`")
_MONTHS = {
    m: i
    for i, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for m in names
}
_DATE_RE = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s+(\d{4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
# Words that make a date cell name no shutdown.
_NO_DATE = ("not sooner", "to be announced", "no shutdown", "tbd", "n/a")
# An API id's dated suffix: claude-haiku-4-5-20251001, gpt-5-2025-08-07.
_DATED_RE = re.compile(r"-(?:\d{8}|\d{4}-\d{2}-\d{2})$")
_VENDOR_WORDS = frozenset({"claude"})


class ExtractError(Exception):
    """The page holds no deprecation table this reader understands."""


@dataclass(frozen=True)
class Entry:
    shutdown: str | None
    replacement: str | None


def _cell(text: str) -> str:
    return text.replace("**", "").replace("__", "").strip()


def _pipe_tables(md: str) -> list[list[list[str]]]:
    """Each pipe table as rows of cells, its header first (the ``---`` rule
    row dropped)."""
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in md.splitlines() + [""]:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1:
            cells = [_cell(c) for c in stripped[1:-1].split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            current.append(cells)
        elif current:
            tables.append(current)
            current = []
    return tables


def _markdoc_tables(md: str) -> list[list[list[str]]]:
    """Each Markdoc ``{% table %}`` as rows of cells, its header first: a
    row's cells are its ``* `` lines, and ``---`` separates rows."""
    tables: list[list[list[str]]] = []
    for body in re.findall(r"\{%\s*table\s*%\}(.*?)\{%\s*/table\s*%\}", md, re.S):
        rows: list[list[str]] = []
        for chunk in re.split(r"^\s*---\s*$", body, flags=re.M):
            cells = [_cell(m.group(1)) for m in re.finditer(r"^\s*\*[ \t]?(.*)$", chunk, re.M)]
            if cells:
                rows.append(cells)
        if rows:
            tables.append(rows)
    return tables


def parse_date(text: str) -> str | None:
    """The ISO day a cell names, or None when it names no shutdown."""
    low = text.lower()
    if any(word in low for word in _NO_DATE):
        return None
    iso = _ISO_DATE_RE.search(text)
    if iso:
        try:
            return dt.date(int(iso[1]), int(iso[2]), int(iso[3])).isoformat()
        except ValueError:
            return None
    m = _DATE_RE.search(text)
    if not m or m[1].lower() not in _MONTHS:
        return None
    try:
        return dt.date(int(m[3]), _MONTHS[m[1].lower()], int(m[2])).isoformat()
    except ValueError:
        return None


def ids_in(text: str) -> list[str]:
    """The model ids a cell names: its backticked ids, else the whole cell
    when it is one id (Anthropic's status table writes them bare)."""
    ticked = _TICKED_RE.findall(text)
    if ticked:
        return ticked
    bare = text.strip()
    return [bare] if _ID_RE.fullmatch(bare) and re.search(r"\d", bare) else []


def _column(header: list[str], *words: str, exclude: str = "") -> int | None:
    for i, name in enumerate(header):
        low = name.lower()
        if any(w in low for w in words) and not (exclude and exclude in low):
            return i
    return None


def parse_page(md: str) -> dict[str, Entry]:
    """Every model id the page gives a shutdown date or a replacement, keyed
    by the page's own id. Raises ExtractError when no table on the page has a
    model column and a date column."""
    found: dict[str, Entry] = {}
    readable = 0
    for table in _pipe_tables(md) + _markdoc_tables(md):
        header, rows = table[0], table[1:]
        model_col = _column(header, "model", exclude="replacement")
        date_col = _column(header, "shutdown", "retirement")
        if model_col is None or date_col is None:
            continue
        readable += 1
        repl_col = _column(header, "replacement")
        state_col = _column(header, "state", "status")
        for row in rows:
            if len(row) <= max(model_col, date_col):
                continue
            if state_col is not None and state_col < len(row):
                if row[state_col].strip().lower().startswith("active"):
                    continue
            shutdown = parse_date(row[date_col])
            replacement = None
            if repl_col is not None and repl_col < len(row):
                named = ids_in(row[repl_col])
                replacement = named[0] if named else None
            if shutdown is None and replacement is None:
                continue
            for api_id in ids_in(row[model_col]):
                old = found.get(api_id, Entry(None, None))
                found[api_id] = Entry(old.shutdown or shutdown, old.replacement or replacement)
    if not readable:
        raise ExtractError("no table with a model column and a shutdown date column")
    return found


def _key(model_id: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """An id with its maker word, dated suffix and separators dropped: the
    catalog's claude-4.5-haiku and the API's claude-haiku-4-5-20251001 both
    read (("haiku",), (4, 5))."""
    tokens = [t for t in re.split(r"[-.]", _DATED_RE.sub("", model_id.lower())) if t]
    words = tuple(sorted(t for t in tokens if not t.isdigit() and t not in _VENDOR_WORDS))
    numbers = tuple(int(t) for t in tokens if t.isdigit())
    return words, numbers


def live_models(selector_text: str) -> dict[str, str]:
    """Each live (unretired) catalog model id -> its maker."""
    options = _OPTIONS_RE.search(selector_text)
    if not options:
        raise ValueError("<model-options> block not found in selector text")
    out: dict[str, str] = {}
    for m in MODEL_RE.finditer(options.group(1)):
        attrs = _parse_attrs(m.group(1))
        mid = attrs.get("id", "")
        maker = maker_of(mid) if mid else None
        if mid and maker and "retired-on" not in attrs:
            out[mid] = maker
    return out


def to_catalog(api_id: str, provider: str, catalog: dict[str, str]) -> str | None:
    """The catalog model a provider's API id names, if the catalog carries it."""
    if catalog.get(api_id) == provider:
        return api_id
    key = _key(api_id)
    matches = [mid for mid, maker in catalog.items() if maker == provider and _key(mid) == key]
    return matches[0] if len(matches) == 1 else None


def deprecations(provider: str, md: str, catalog: dict[str, str]) -> list[dict[str, Any]]:
    """The snapshot's ``deprecations`` list: catalog models the page gives a
    shutdown date, sorted by id."""
    out: dict[str, dict[str, Any]] = {}
    for api_id, entry in parse_page(md).items():
        if entry.shutdown is None:
            continue
        mid = to_catalog(api_id, provider, catalog)
        if mid is None:
            continue
        replacement = (
            to_catalog(entry.replacement, provider, catalog) if entry.replacement else None
        )
        row = {
            "id": mid,
            "shutdown": entry.shutdown,
            "replacement": replacement if replacement != mid else None,
            "replacement_api": entry.replacement,
        }
        # Two page ids for one model (an alias and its dated snapshot): the
        # earlier shutdown stands.
        if mid not in out or row["shutdown"] < out[mid]["shutdown"]:
            out[mid] = row
    return [out[mid] for mid in sorted(out)]


def fetch(url: str) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/markdown, text/plain, */*"},
        timeout=FETCH_TIMEOUT,
    )
    response.raise_for_status()
    return response.text


def committed(path: Path) -> dict[str, Any] | None:
    """The snapshot as git's HEAD has it, or None."""
    try:
        rel = path.resolve().relative_to(REPO_ROOT)
        text = subprocess.run(  # noqa: S603 — fixed git, argument vector only
            ["git", "-C", str(REPO_ROOT), "show", f"HEAD:{rel.as_posix()}"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        ).stdout
        value = json.loads(text)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
    return value if isinstance(value, dict) else None


def write(path: Path, snapshot: dict[str, Any]) -> None:
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--provider", action="append", choices=sorted(SOURCES), help="only these makers"
    )
    parser.add_argument(
        "--input",
        action="append",
        default=[],
        metavar="PROVIDER=FILE",
        help="read a maker's page from a local file instead of fetching (tests)",
    )
    parser.add_argument("--selector", type=Path, default=SELECTOR_PATH)
    parser.add_argument("--update-dir", type=Path, default=UPDATE_DIR)
    parser.add_argument("--dry-run", action="store_true", help="print, write nothing")
    args = parser.parse_args(argv)

    inputs = dict(item.split("=", 1) for item in args.input)
    catalog = live_models(args.selector.read_text())
    failed: list[str] = []
    for provider in args.provider or sorted(SOURCES):
        path = args.update_dir / f"catalog-{provider}.json"
        snapshot = json.loads(path.read_text())
        try:
            md = (
                Path(inputs[provider]).read_text()
                if provider in inputs
                else fetch(SOURCES[provider])
            )
            rows = deprecations(provider, md, catalog)
        except (requests.RequestException, OSError, ExtractError) as exc:
            print(f"extract_deprecations: {provider}: {exc!r}", file=sys.stderr)
            print(f"FAILED {provider}")
            failed.append(provider)
            if "deprecations" not in snapshot:
                kept = committed(path) or {}
                for key in ("deprecations", "deprecations_source_url"):
                    if key in kept:
                        snapshot[key] = kept[key]
                if not args.dry_run and "deprecations" in snapshot:
                    write(path, snapshot)
            continue
        for row in rows:
            to = row["replacement"] or f"(not in the catalog: {row['replacement_api']})"
            print(f"DEPRECATED {row['id']}: shuts down {row['shutdown']}, replacement {to}")
        snapshot["deprecations"] = rows
        snapshot["deprecations_source_url"] = SOURCES[provider]
        if not args.dry_run:
            write(path, snapshot)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
