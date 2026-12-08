"""Read each maker's own deprecation notices into its price snapshot.

Each maker the catalog carries a model of publishes, somewhere, the models it
will shut down, the day and the model to move to. Until 2026-12 nothing here
read those notices, so a model left the catalog only when update/supersede.py
found a successor that beat it on benchmarks: Google deprecated Gemini 4 Argon
(shut down 2026-12-15, calls routed to Gemini 4 Carbon) while Carbon,
unmeasured by Artificial Analysis, could not clear Argon's measured AA Index,
and the catalog kept recommending a model eight days from shutdown.

For each maker this writes a ``deprecations`` list into
``update/catalog-<provider>.json``: one entry per catalog model the maker
deprecates, with the shutdown day (null when the maker gives none) and the
maker's replacement mapped to a catalog id where the catalog carries it::

    {"id": "gemini-4-argon", "shutdown": "2026-12-15",
     "replacement": "gemini-4-carbon", "replacement_api": "gemini-4-carbon"}

update/supersede.py reads it: the replacement, when the catalog carries it,
supersedes the model at once (the recommender leaves it out) and the model
retires on its shutdown day or 14 days later; without one in the catalog the
model retires the day the notice is read. update/check_sources.py signs the
snapshots, so a new announcement starts the hourly refresh. The snapshots stay
plain data, which update/automation_integrity.py admits as it does a price.

Where each maker says it:

* Google, OpenAI and Anthropic: a deprecations page of tables. Google's is
  Markdoc (``{% table %}`` rows of ``* cell`` lines); OpenAI's and
  Anthropic's are pipe tables. A table counts when its header names a model
  column and a shutdown (or retirement) date column; a replacement column and
  a status column are read when present. A row whose status is Active, or
  whose date is "not sooner than", "to be announced" or "no shutdown date",
  names no shutdown and is skipped.
* Mistral: the "Deprecated & retired models" HTML table on its models page
  (Model, Version, API, Deprecation, Retirement, Alternative). Every row is a
  deprecated model; the API column holds its ids, the Model column and the
  Alternative its display names, which match catalog names.
* xAI: a migration guide per retirement, linked from its docs index (a "Model
  being retired | Redirect target" table under a title naming the day), and a
  "Deprecated" mark beside a model on its models page, which gives no day.
* DeepSeek: its change log, in prose. A clause that says a backticked model
  name will be (or has been) discontinued, retired or deprecated names it; the
  day is the date the clause gives, else the entry's date when the clause is
  in the past tense.

Z.ai, Moonshot, Meta and Cursor (Composer) publish no deprecation notices;
Groq's page covers models it hosts for other makers, and the catalog's
gpt-oss models run locally and on OpenRouter whatever Groq does. A model
missing from its maker's price page (``missing_mapped_models``) retires by
update/supersede.py's delisting rule instead.

Fail-open per maker, never quiet: a page that cannot be fetched or holds no
notice this reader understands keeps the committed list (from git, since the
price reader that ran before may have rewritten the snapshot without it), and
the maker is printed on stdout as ``FAILED <provider>`` and counted in the exit
status, so the workflow files a reader-failure issue.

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
from html.parser import HTMLParser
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
    # An HTML page (Next.js, rendered on the server): its markdown copy drops
    # the table.
    "mistral": "https://docs.mistral.ai/models",
    # The models page; the migration guides come from XAI_INDEX.
    "xai": "https://docs.x.ai/developers/models.md",
    "deepseek": "https://api-docs.deepseek.com/updates.md",
}
XAI_INDEX = "https://docs.x.ai/llms.txt"
_XAI_GUIDE_RE = re.compile(
    r"\((https://docs\.(?:x\.ai|grok\.com)/developers/migration/[a-z0-9][a-z0-9\-]*\.md)\)"
)
# Every row of Mistral's table is a deprecated model, dated or not.
MARKED_PAGES = frozenset({"mistral"})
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
# A cell that names nothing: Mistral writes "-" for no API id or alternative.
_EMPTY_CELLS = frozenset({"", "-", "\u2013", "\u2014", "n/a", "none"})
# A model id written in prose or a cell, unticked (xAI's "grok-voice-2.0 — Deprecated").
_MENTION_RE = re.compile(r"\b[a-z][a-z0-9]*(?:[-.][a-z0-9]+)+\b")
# Words that say a model leaves (DeepSeek's change log prose).
_LEAVE_RE = re.compile(
    r"\b(?:deprecat\w*|retir(?:e|ed|es|ing|ement)|discontinu\w*|shut(?:s|ting)?\s+down|sunset\w*)\b",
    re.I,
)
_PAST_RE = re.compile(r"\b(?:has|have|had)\s+been\b|\bwas\b|\bwere\b", re.I)
# A ticked id right after these words is where a call goes, not what leaves.
_TARGET_BEFORE_RE = re.compile(r"\b(?:to|use|using|via|into|with|by|of|for)\s*$", re.I)
_SECTION_RE = re.compile(r"^##\s+Date:\s*(\d{4}-\d{2}-\d{2})\s*$", re.M)
# Text the refresh gate admits as plain data (automation_integrity._PLAIN_TEXT).
_UNPLAIN_RE = re.compile(r"[\x00-\x1f<>\"`\\]")


class ExtractError(Exception):
    """The page holds no deprecation table this reader understands."""


@dataclass(frozen=True)
class Entry:
    shutdown: str | None
    replacement: str | None  # an API id, or a display name (Mistral's Alternative)
    name: str | None = None  # the model's display name, where the page gives one
    # The maker marks the model deprecated even with no shutdown day (Mistral's
    # table, xAI's "Deprecated" mark, DeepSeek's prose). An undated row on the
    # Google, OpenAI and Anthropic pages (an Active model, "not sooner than")
    # is no notice.
    marked: bool = False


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


class _TableParser(HTMLParser):
    """Collects each ``<table>``'s rows of cell text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._depth = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.tables.append([])
        elif self._depth == 1 and tag == "tr":
            self._row = []
        elif self._depth == 1 and tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif self._cell is not None and tag in ("br", "p", "div", "li", "span"):
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            self._depth = max(0, self._depth - 1)
        elif self._depth == 1 and tag in ("td", "th") and self._cell is not None:
            if self._row is not None:
                self._row.append(_cell(" ".join("".join(self._cell).split())))
            self._cell = None
        elif self._depth == 1 and tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _html_tables(page: str) -> list[list[list[str]]]:
    """Each HTML ``<table>`` as rows of cells, its header first."""
    if "<table" not in page:
        return []
    parser = _TableParser()
    parser.feed(page)
    parser.close()
    return [table for table in parser.tables if table]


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


def _api_ids(text: str) -> list[str]:
    """The ids an API column lists, separated by spaces or commas (Mistral's
    "codestral-2508 codestral-latest")."""
    ticked = _TICKED_RE.findall(text)
    if ticked:
        return ticked
    return [t for t in re.split(r"[\s,]+", text.strip()) if _ID_RE.fullmatch(t)]


def _display_name(text: str) -> str | None:
    """A cell's display name, or None when the cell names nothing."""
    name = " ".join(text.split())
    if name.lower() in _EMPTY_CELLS or not re.search(r"[A-Za-z]", name):
        return None
    return name


def name_key(name: str) -> str:
    """A display name compared without case or spacing: "Mistral Medium 3.5"."""
    return " ".join(name.lower().replace("\u2011", "-").split())


def _column(header: list[str], *words: str, exclude: str = "") -> int | None:
    for i, name in enumerate(header):
        low = name.lower()
        if any(w in low for w in words) and not (exclude and exclude in low):
            return i
    return None


def parse_page(md: str, marked: bool = False) -> dict[str, Entry]:
    """Every model the page gives a shutdown date or a replacement (with
    ``marked``, every model it lists), keyed by the page's own id, or by its
    display name when the row has no id. Raises ExtractError when no table on
    the page has a model column and a date column."""
    found: dict[str, Entry] = {}
    readable = 0
    for table in _pipe_tables(md) + _markdoc_tables(md) + _html_tables(md):
        header, rows = table[0], table[1:]
        model_col = _column(header, "model", exclude="replacement")
        date_col = _column(header, "shutdown", "retirement")
        if model_col is None or date_col is None:
            continue
        readable += 1
        repl_col = _column(header, "replacement", "alternative")
        state_col = _column(header, "state", "status")
        # Mistral's table: ids in an API column, display names under Model.
        api_col = next((i for i, h in enumerate(header) if h.strip().lower() == "api"), None)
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
                if named:
                    replacement = named[0]
                elif api_col is not None:
                    replacement = _display_name(row[repl_col])
            if shutdown is None and replacement is None and not marked:
                continue
            if api_col is not None:
                name = _display_name(row[model_col])
                ids = _api_ids(row[api_col]) if api_col < len(row) else []
            else:
                name, ids = None, ids_in(row[model_col])
            for key in ids or ([name] if name else []):
                old = found.get(key, Entry(None, None))
                found[key] = Entry(
                    old.shutdown or shutdown,
                    old.replacement or replacement,
                    old.name or name,
                    old.marked or marked,
                )
    if not readable:
        raise ExtractError("no table with a model column and a shutdown date column")
    return found


def _merge(found: dict[str, Entry], key: str, entry: Entry) -> None:
    """Add a notice; a dated one beats an undated one, the earlier day wins."""
    old = found.get(key)
    if old is None:
        found[key] = entry
        return
    days = [d for d in (old.shutdown, entry.shutdown) if d]
    found[key] = Entry(
        min(days) if days else None,
        old.replacement or entry.replacement,
        old.name or entry.name,
        old.marked or entry.marked,
    )


def parse_xai(text: str) -> dict[str, Entry]:
    """xAI's models page and migration guides, as one text. A guide's title
    names the day ("Grok model retirement on May 15, 2026") over a table whose
    first column is the model being retired and whose redirect column is its
    replacement; a models-page row marked Deprecated names a model with no
    day. Raises ExtractError when no table names models."""
    found: dict[str, Entry] = {}
    readable = 0
    for part in re.split(r"^(?=#\s)", text, flags=re.M):
        title = part.split("\n", 1)[0]
        day = parse_date(title) if title.startswith("# ") else None
        for table in _pipe_tables(part):
            header, rows = table[0], table[1:]
            model_col = _column(header, "model")
            if model_col is None:
                # A table of voices or modes: only a Deprecated mark counts.
                model_col = 0
            else:
                readable += 1
            leaving = bool(re.search(r"retir|deprecat", header[model_col], re.I))
            repl_col = _column(header, "redirect", "replacement", "target")
            for row in rows:
                if model_col >= len(row):
                    continue
                cell = row[model_col]
                marked_here = "deprecated" in cell.lower()
                if not ((leaving and day) or marked_here):
                    continue
                replacement = None
                if repl_col is not None and repl_col < len(row) and repl_col != model_col:
                    named = ids_in(row[repl_col]) or _MENTION_RE.findall(row[repl_col])
                    replacement = named[0] if named else None
                ids = _TICKED_RE.findall(cell) or [
                    m for m in _MENTION_RE.findall(cell) if re.search(r"\d", m)
                ]
                for api_id in ids:
                    _merge(
                        found,
                        api_id,
                        Entry(day if leaving else parse_date(cell), replacement, None, True),
                    )
    if not readable:
        raise ExtractError("no table that names models")
    return found


def _sentences(text: str) -> list[list[str]]:
    """Prose as sentences, each split into its clauses at semicolons."""
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z`*(])|\n\s*\n", text)
    return [[c for c in re.split(r";\s+", s) if c.strip()] for s in sentences if s.strip()]


def parse_changelog(md: str) -> dict[str, Entry]:
    """DeepSeek's change log: each ``## Date: YYYY-MM-DD`` entry's clauses
    that say a backticked model name leaves. A ticked id before the leave word
    leaves, unless a word like "to" or "use" points at it; the first ticked id
    later in the sentence that "to" or "by" points at is the replacement.
    Raises ExtractError when the page has no dated entry."""
    sections = list(_SECTION_RE.finditer(md))
    if not sections:
        raise ExtractError("no dated change-log entry")
    found: dict[str, Entry] = {}
    for i, section in enumerate(sections):
        body = md[section.end() : sections[i + 1].start() if i + 1 < len(sections) else len(md)]
        for clauses in _sentences(body):
            for n, clause in enumerate(clauses):
                leave = _LEAVE_RE.search(clause)
                if leave is None:
                    continue
                before = clause[: leave.start()]
                after = "; ".join([clause[leave.end() :], *clauses[n + 1 :]])
                ids = [
                    m.group(1)
                    for m in _TICKED_RE.finditer(before)
                    if not _TARGET_BEFORE_RE.search(before[: m.start()])
                ]
                if not ids:
                    continue
                replacement = next(
                    (
                        m.group(1)
                        for m in _TICKED_RE.finditer(after)
                        if _TARGET_BEFORE_RE.search(after[: m.start()])
                    ),
                    None,
                )
                day = parse_date(clause)
                if day is None and _PAST_RE.search(clause):
                    day = section.group(1)
                for api_id in ids:
                    _merge(found, api_id, Entry(day, replacement, None, True))
    return found


def parse(provider: str, text: str) -> dict[str, Entry]:
    """The notices on ``provider``'s page."""
    if provider == "xai":
        return parse_xai(text)
    if provider == "deepseek":
        return parse_changelog(text)
    return parse_page(text, marked=provider in MARKED_PAGES)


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
    return {mid: maker for mid, (maker, _) in _live(selector_text).items()}


def live_names(selector_text: str) -> dict[str, str]:
    """Each live catalog model's display name (``name_key``) -> its id."""
    return {name_key(name): mid for mid, (_, name) in _live(selector_text).items() if name}


def _live(selector_text: str) -> dict[str, tuple[str, str]]:
    options = _OPTIONS_RE.search(selector_text)
    if not options:
        raise ValueError("<model-options> block not found in selector text")
    out: dict[str, tuple[str, str]] = {}
    for m in MODEL_RE.finditer(options.group(1)):
        attrs = _parse_attrs(m.group(1))
        mid = attrs.get("id", "")
        maker = maker_of(mid) if mid else None
        if mid and maker and "retired-on" not in attrs:
            out[mid] = (maker, attrs.get("name", ""))
    return out


def to_catalog(
    api_id: str, provider: str, catalog: dict[str, str], names: dict[str, str] | None = None
) -> str | None:
    """The catalog model a provider's API id (or display name) names, if the
    catalog carries it."""
    if catalog.get(api_id) == provider:
        return api_id
    key = _key(api_id)
    matches = [mid for mid, maker in catalog.items() if maker == provider and _key(mid) == key]
    if len(matches) == 1:
        return matches[0]
    named = (names or {}).get(name_key(api_id))
    return named if named and catalog.get(named) == provider else None


def carries(name: str, selector_text: str) -> bool:
    """Whether a live catalog model is the one ``name`` (an API id or a
    display name) names, whoever makes it."""
    catalog = live_models(selector_text)
    if name in catalog or name_key(name) in live_names(selector_text):
        return True
    return any(_key(mid) == _key(name) for mid in catalog)


def _plain_text(value: str | None) -> str | None:
    """``value`` as the refresh gate's plain data: no markup, at most 80 characters."""
    if value is None:
        return None
    return _UNPLAIN_RE.sub("", value)[:80].strip() or None


def deprecations(
    provider: str, md: str, catalog: dict[str, str], names: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """The snapshot's ``deprecations`` list: catalog models the maker
    deprecates (a shutdown day, or a mark with none), sorted by id."""
    out: dict[str, dict[str, Any]] = {}
    for key, entry in parse(provider, md).items():
        if entry.shutdown is None and not entry.marked:
            continue
        mid = to_catalog(key, provider, catalog, names)
        if mid is None and entry.name:
            mid = to_catalog(entry.name, provider, catalog, names)
        if mid is None:
            continue
        replacement = (
            to_catalog(entry.replacement, provider, catalog, names) if entry.replacement else None
        )
        row = {
            "id": mid,
            "shutdown": entry.shutdown,
            "replacement": replacement if replacement != mid else None,
            "replacement_api": _plain_text(entry.replacement),
        }
        # Two page ids for one model (an alias and its dated snapshot): a
        # dated notice beats an undated one, and the earlier shutdown stands.
        if mid in out:
            kept = out[mid]["shutdown"]
            if kept is not None and (row["shutdown"] is None or row["shutdown"] >= kept):
                continue
        out[mid] = row
    return [out[mid] for mid in sorted(out)]


def fetch(url: str, html: bool = False) -> str:
    accept = "text/html" if html else "text/markdown, text/plain, */*"
    response = requests.get(
        url, headers={"User-Agent": USER_AGENT, "Accept": accept}, timeout=FETCH_TIMEOUT
    )
    response.raise_for_status()
    return response.text


def fetch_xai() -> str:
    """xAI's models page and every migration guide its docs index links, as
    one text for ``parse_xai``."""
    pages = [fetch(SOURCES["xai"])]
    index = fetch(XAI_INDEX)
    pages += [fetch(url) for url in sorted(set(_XAI_GUIDE_RE.findall(index)))]
    return "\n\n".join(pages)


def page(provider: str) -> str:
    """The text ``parse`` reads for ``provider``, fetched live."""
    if provider == "xai":
        return fetch_xai()
    return fetch(SOURCES[provider], html=provider == "mistral")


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
    parser.add_argument(
        "--carries",
        metavar="NAME",
        help="exit 0 if the catalog carries the model NAME names, else 1; read nothing",
    )
    args = parser.parse_args(argv)
    if args.carries is not None:
        return 0 if carries(args.carries, args.selector.read_text()) else 1

    inputs = dict(item.split("=", 1) for item in args.input)
    selector_text = args.selector.read_text()
    catalog, names = live_models(selector_text), live_names(selector_text)
    failed: list[str] = []
    for provider in args.provider or sorted(SOURCES):
        path = args.update_dir / f"catalog-{provider}.json"
        snapshot = json.loads(path.read_text())
        try:
            md = Path(inputs[provider]).read_text() if provider in inputs else page(provider)
            rows = deprecations(provider, md, catalog, names)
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
            when = f"shuts down {row['shutdown']}" if row["shutdown"] else "no shutdown day"
            print(f"DEPRECATED {row['id']}: {when}, replacement {to}")
        snapshot["deprecations"] = rows
        snapshot["deprecations_source_url"] = SOURCES[provider]
        if not args.dry_run:
            write(path, snapshot)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
