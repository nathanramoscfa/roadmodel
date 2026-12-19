"""Deterministically extract Google's catalog (pricing) facts from the official
Gemini API pricing docs.

Phase 4.6 T3 — the Google analog of the other provider-direct catalog sources.
The page is laid out as **per-model sections**: a model heading (e.g. ``Gemini
3.5 Flash``) above per-tier sub-sections (``Standard`` / ``Batch`` / ``Flex`` /
``Priority``), each a small table with ``Input price`` / ``Output price`` rows in
a ``Free Tier`` / ``Paid Tier`` column pair. This parser walks those sections and
reads the **Standard / Paid-Tier** input & output price for each selector model.

Since 2026-11 the HTML page renders without ``<table>`` elements, so the
parser reads Google's Markdown copy (``pricing.md.txt``, Markdoc tabs and
tables) and turns it into the same headings and tables first; plain HTML
still parses as before (the Gemini thinking tracker made the same move, #1423).
Since 2026-12 that copy is plain Markdown: ``## Name {#anchor}`` headings, the
tier as a line of its own, and HTML tables.

Makes **Google's own page authoritative** for Gemini prices (enforced by the G4
price-provenance check). Pricing facts only (``overlay_mode: price-only``); tier
ratings + benchmarks stay Cursor-maintained.

Disambiguation matters: model headings carry suffixes (``Gemini 3.1 Pro
Preview``) and near-misses exist (``Gemini 3 Pro Image``, ``Gemini 2.5
Flash-Lite``). We strip a trailing `` Preview`` and then EXACT-match the display
name, and stop at any other h2 so a table never binds to the wrong model. A
heading that drops the version its model id carries (``Gemini Carbon`` for
``gemini-4-carbon``, since 2026-12-18) is read by the id, so a rename is never
taken for a new model. Pro pricing is context-tiered (≤200K vs >200K); the FIRST
Standard table per model is the ≤200K (headline) tier the selector carries.

``gemini-3-pro`` is deliberately NOT mapped: Google delisted the standalone text
SKU when ``gemini-3.1-pro`` replaced it (only ``Gemini 3 Pro Image`` — an image
model — remains on the page), so its price is owned by the Cursor pool, not this
source. It is therefore absent from ``NAME_TO_ID`` rather than surfaced as
``missing_mapped_models`` — that field is a rename/drift detector for models
Google IS expected to price, and a permanent delisting would only desensitize it.

Exit codes: 0 ok, 3 fetch/read failure, 4 extraction failure (restructure).
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import re
import sys
from collections.abc import Collection, Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from bs4.element import Tag

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery import carried_id, carried_ids  # noqa: E402
from extract_gemini_thinking import _display_name  # noqa: E402

UPDATE_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT = UPDATE_DIR / "catalog-google.json"
CACHE_SNAPSHOT_PATH = UPDATE_DIR / ".cache" / "catalog-google.json"

DOCS_URL = "https://ai.google.dev/gemini-api/docs/pricing.md.txt"
PROVIDER = "google"
JURISDICTION = "us"

USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

# Gemini pricing-section model heading (trailing " Preview" stripped) -> selector
# id. EXACT match only, so near-misses (Gemini 3 Pro Image, 2.5 Flash-Lite, 2.5
# Flash Image, …) do NOT bind. gemini-3-pro is intentionally absent — Google
# delisted the standalone text SKU for gemini-3.1-pro, so its price stays
# Cursor-sourced (see the module docstring). gemini-3.5-flash left the same way
# on 2026-10-19, when the page dropped its standalone section.
NAME_TO_ID = {
    "Gemini 3.1 Pro": "gemini-3.1-pro",
    # Added 2026-10-19 with its catalog entry: Google's flagship reasoning
    # model, $2/$10 until 2026-11-30 and $4/$20 from 2026-12-01.
    "Gemini 4 Argon": "gemini-4-argon",
    "Gemini 3 Flash": "gemini-3-flash",
    "Gemini 2.5 Flash": "gemini-2.5-flash",
}

REQUIRED_ANCHORS = (
    "Gemini 3.1 Pro",
    "Gemini 2.5 Flash",
    "Input price",
    "Paid Tier",
)

_DOLLAR_RE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]+)?)")
# A price the page says changes on a date: "$2.00 through November 30, 2026.
# $4.00 starting December 1, 2026." (Gemini 4 Argon's introductory price).
_STARTING_RE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+starting\s+([A-Z][a-z]+ \d{1,2}, \d{4})")
_PREVIEW_RE = re.compile(r"\s+Preview$")


class ExtractError(RuntimeError):
    """The pricing docs no longer match the structure this parser expects."""


def fetch_html(url: str) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html, */*"},
        timeout=FETCH_TIMEOUT,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def verify_anchors(html: str) -> None:
    missing = [a for a in REQUIRED_ANCHORS if a not in html]
    if missing:
        raise ExtractError(f"expected pricing anchors missing (restructure?): {missing}")


# Google's Markdown copy. Until 2026-12 it was Markdoc: `## Gemini 4 Carbon
# {% id="…" %}` model headings, `{% tab title="Standard" %}` tier tabs, and
# `{% table %}` blocks whose rows are `* cell` items split by `---` (a cell's
# later lines continue it). Since then: `## Gemini Helium {#gemini-helium}`
# headings, a bare `Standard` line for each tier, and HTML `<table>`s. Both
# give the model's id on a line of its own under the heading.
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_MD_TAB_RE = re.compile(r'\{%\s*tab\s+title="([^"]+)"\s*%\}')
_MD_SUP_RE = re.compile(r"\{%\s*sup\s*%\}.*?\{%\s*/sup\s*%\}")
_MD_TAG_RE = re.compile(r"\{%.*?%\}")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_EMPHASIS_RE = re.compile(r"\*+([^*]+)\*+")
_MD_ANCHOR_RE = re.compile(r"\s*\{#[^}]*\}\s*$")
_MD_TIER_RE = re.compile(r"^(Standard|Batch|Flex|Priority)$")
_MD_MODEL_ID_RE = re.compile(r"^\s*\*\[`([a-z0-9][a-z0-9.\-]*)`\]\(")


def _md_text(text: str) -> str:
    text = _MD_SUP_RE.sub("", text)
    text = _MD_TAG_RE.sub("", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    return " ".join(_MD_EMPHASIS_RE.sub(r"\1", text).split())


def is_markdown(text: str) -> bool:
    return "{% table" in text or re.search(r"^## ", text, re.MULTILINE) is not None


def _name_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if w != "preview"]


def _section_name(heading: str, following: list[str]) -> str:
    """The model a section's heading names. The same words as the id under it
    but another version ("Gemini Carbon" over ``gemini-4-carbon``) is the id's
    model, named as the thinking tracker names it; any other heading stands."""
    for line in following:
        if _MD_HEADING_RE.match(line):
            break
        m = _MD_MODEL_ID_RE.match(line)
        if m is None:
            continue
        same_version = re.findall(r"\d+", heading) == re.findall(r"\d+", m.group(1))
        if same_version or _name_words(heading) != _name_words(m.group(1)):
            break
        return _display_name(m.group(1))
    return heading


def markdown_to_html(text: str) -> str:
    """The Markdown copy as the headings and tables the HTML page used to
    carry: a model heading at its own level, each tier as an ``h4``, and each
    table as a ``<table>``, so the section walk is unchanged."""
    out: list[str] = []
    rows: list[list[str]] | None = None
    cells: list[str] = []
    table: list[str] | None = None  # the lines of an open HTML table

    def end_row() -> None:
        if rows is not None and cells:
            rows.append([_md_text(c) for c in cells])
        cells.clear()

    lines = text.splitlines()
    for at, raw in enumerate(lines):
        line = raw.strip()
        if table is None and rows is None and line.startswith("<table"):
            table = []
        if table is not None:
            table.append(line)
            if "</table>" in line:
                out.append(_MD_LINK_RE.sub(r"\1", " ".join(" ".join(table).split())))
                table = None
            continue
        if rows is None:
            heading = _MD_HEADING_RE.match(raw)
            tab = _MD_TAB_RE.search(line)
            if heading:
                level = len(heading.group(1))
                name = _md_text(_MD_ANCHOR_RE.sub("", heading.group(2)))
                if level == 2:
                    name = _section_name(name, lines[at + 1 :])
                out.append(f"<h{level}>{html_lib.escape(name)}</h{level}>")
            elif tab:
                out.append(f"<h4>{html_lib.escape(tab.group(1))}</h4>")
            elif _MD_TIER_RE.match(line):
                out.append(f"<h4>{line}</h4>")
            elif line.startswith("{% table"):
                rows = []
            continue
        if line.startswith("{% /table"):
            end_row()
            body = "".join(
                "<tr>" + "".join(f"<td>{html_lib.escape(c)}</td>" for c in row) + "</tr>"
                for row in rows
            )
            out.append(f"<table>{body}</table>")
            rows = None
        elif line == "---":
            end_row()
        elif line.startswith("* "):
            cells.append(line[2:])
        elif line and cells:
            cells[-1] += " " + line
    return "\n".join(out)


def _row_cells(row: Tag) -> list[str]:
    return [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]


def _dollars(cell: str) -> float | None:
    m = _DOLLAR_RE.search(cell)
    return float(m.group(1)) if m else None


def _dated(cell: str, today: date) -> tuple[float | None, list[tuple[str, float]]]:
    """The price a cell quotes for ``today``, and each later price it
    announces with the ISO date it starts: the first price until a
    `starting <date>` price takes over."""
    price = _dollars(cell)
    later: list[tuple[str, float]] = []
    for amount, when in _STARTING_RE.findall(cell):
        start = datetime.strptime(when, "%B %d, %Y").replace(tzinfo=UTC).date()
        if start <= today:
            price = float(amount)
        else:
            later.append((start.isoformat(), float(amount)))
    return price, sorted(later)


def _tier_of(table: Tag) -> str:
    h = table.find_previous(["h1", "h2", "h3", "h4"])
    return h.get_text(" ", strip=True) if isinstance(h, Tag) else ""


def _section_of(table: Tag, names: Collection[str]) -> str | None:
    """The display name, among ``names``, of the model whose section this table
    is in, or None.

    Walks preceding headings nearest-first: a `` Preview``-stripped exact match to
    a wanted display name wins; hitting any other h2 first means the table
    belongs to another model (stop — do not bind it to a name above), a Gemini
    one or not: ``Genie 4`` sits between two Gemini sections.
    """
    for h in table.find_all_previous(["h1", "h2", "h3", "h4"]):
        if not isinstance(h, Tag):
            continue
        txt = _PREVIEW_RE.sub("", h.get_text(" ", strip=True)).strip()
        if txt in names:
            return txt
        if h.name == "h2":
            return None
    return None


def _standard_tables(soup: BeautifulSoup) -> Iterator[tuple[Tag, list[list[str]]]]:
    """Each Standard-tier price table (one with Input and Output price rows),
    with its rows' cell texts, in page order."""
    for table in soup.find_all("table"):
        if not isinstance(table, Tag):
            continue
        rows = [_row_cells(r) for r in table.find_all("tr") if isinstance(r, Tag)]
        has_in = any(c and "input price" in c[0].lower() for c in rows)
        has_out = any(c and c[0].lower().startswith("output price") for c in rows)
        if not (has_in and has_out):
            continue
        if _tier_of(table).lower() != "standard":
            continue
        yield table, rows


def _paid_prices(
    rows: list[list[str]], today: date | None = None
) -> tuple[float | None, float | None, list[dict[str, object]]]:
    """The Paid Tier (last column) input and output price of one table in
    effect ``today`` (default: the current UTC date), and the price schedule
    the page announces after it: each later date with both prices then."""
    day = today or datetime.now(UTC).date()
    in_price = out_price = None
    in_later: list[tuple[str, float]] = []
    out_later: list[tuple[str, float]] = []
    for c in rows:
        if not c:
            continue
        if "input price" in c[0].lower():
            in_price, in_later = _dated(c[-1], day)
        elif c[0].lower().startswith("output price"):
            out_price, out_later = _dated(c[-1], day)
    schedule: list[dict[str, object]] = []
    for start in sorted({d for d, _ in in_later} | {d for d, _ in out_later}):
        inp = next((p for d, p in reversed(in_later) if d <= start), in_price)
        out = next((p for d, p in reversed(out_later) if d <= start), out_price)
        schedule.append({"from": start, "input_price_per_1m": inp, "output_price_per_1m": out})
    return in_price, out_price, schedule


DECLINED: dict[str, str] = {
    # Priced sections the catalog deliberately does not carry, with the reason,
    # so the discovery flag below stays signal. Image / video / audio / embedding
    # models are out of scope for a text-model catalog.
    "Gemini 2.5 Pro": "superseded by Gemini 3.x",
    "Gemini 2.0 Flash": "superseded by Gemini 3.x",
    "Gemini 2.0 Flash-Lite": "superseded by Gemini 3.x",
    "Gemini 2.5 Flash-Lite": "superseded by Gemini 3.x",
    "Gemini 1.5 Pro": "retired",
    "Gemini 1.5 Flash": "retired",
}
_NON_TEXT_RE = re.compile(
    r"\b(image|imagen|veo|video|audio|tts|speech|transcribe|embedding|embed|live|"
    r"nano banana|robotics)\b",
    re.IGNORECASE,
)
# A model heading names a version ("Gemini 3.1 Flash-Lite"); page furniture does
# not ("Gemini Developer API pricing"). A model without one ("Gemini Helium")
# is told by its prices instead (``_text_priced``).
_MODEL_HEADING_RE = re.compile(r"^Gemini \d")
_MEDIA_PRICE_RE = re.compile(r"\b(image|audio|video|music|song)s?\b", re.IGNORECASE)


def _catalog_ids() -> set[str]:
    """Model ids the catalog already carries (best-effort, offline) — a section
    whose model is carried under another name is not news."""
    catalog = Path(__file__).resolve().parent.parent / "docs" / "catalog.json"
    try:
        data = json.loads(catalog.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {str(m.get("id", "")) for m in data.get("models", []) if isinstance(m, dict)}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", name.strip().lower()).strip("-")


def name_map(soup: BeautifulSoup, carried: dict[str, str] | None = None) -> dict[str, str]:
    """Model heading -> catalog id: the hand map, and with ``carried``
    (update/discovery.py ``carried_ids``) every text model the catalog
    carries, so a model the discovery lane added is priced from this page."""
    names = dict(NAME_TO_ID)
    for heading in soup.find_all("h2") if carried else []:
        if not isinstance(heading, Tag):
            continue
        name = _PREVIEW_RE.sub("", heading.get_text(" ", strip=True)).strip()
        if name in names or name in DECLINED or not name.startswith("Gemini "):
            continue
        mid = None if _NON_TEXT_RE.search(name) else carried_id(name, carried or {})
        if mid is not None and mid not in names.values():
            names[name] = mid
    return names


def _text_priced(soup: BeautifulSoup) -> set[str]:
    """The ``Gemini …`` sections whose Standard table sells text output alone:
    a dollar price with no image, audio or video rate beside it. Gemini Omni
    (video) and Gemini Decision (no output tokens) are not among them."""
    headings = (h.get_text(" ", strip=True) for h in soup.find_all("h2") if isinstance(h, Tag))
    names = {_PREVIEW_RE.sub("", h).strip() for h in headings if h.startswith("Gemini ")}
    priced: dict[str, bool] = {}
    for table, rows in _standard_tables(soup):
        name = _section_of(table, names)
        if name is None or name in priced:
            continue
        output = next(c[-1] for c in rows if c and c[0].lower().startswith("output price"))
        priced[name] = _dollars(output) is not None and not _MEDIA_PRICE_RE.search(output)
    return {name for name, text in priced.items() if text}


def discover_unmapped(soup: BeautifulSoup) -> list[str]:
    """Gemini TEXT models the pricing page prices that the catalog neither maps
    (``NAME_TO_ID``) nor declines. This is the discovery lane Cursor cannot
    provide — a model Google ships that never reaches Cursor's page would
    otherwise be invisible (see gpt-6-astra, update/prompt.md)."""
    known = _catalog_ids()
    text_priced = _text_priced(soup)
    found: set[str] = set()
    for heading in soup.find_all(["h1", "h2", "h3"]):
        if not isinstance(heading, Tag):
            continue
        name = _PREVIEW_RE.sub("", heading.get_text(" ", strip=True)).strip()
        if not (_MODEL_HEADING_RE.match(name) or name in text_priced):
            continue
        if name in NAME_TO_ID or name in DECLINED or _NON_TEXT_RE.search(name):
            continue
        if _slug(name) in known:
            continue
        found.add(name)
    return sorted(found)


def discovered_prices(soup: BeautifulSoup, names: list[str]) -> list[dict[str, object]]:
    """Each flagged model with the price its own section quotes (the first
    Standard table's Paid Tier, as ``parse_pricing`` reads it), so the catalog
    cron can add it at Google's own price. A section whose table does not parse
    is listed without a price."""
    wanted = set(names)
    out: list[dict[str, object]] = []
    seen: set[str] = set()
    for table, rows in _standard_tables(soup):
        name = _section_of(table, wanted)
        if name is None or name in seen:
            continue
        seen.add(name)
        entry: dict[str, object] = {"slug": name}
        in_price, out_price, _ = _paid_prices(rows)
        if in_price is not None and out_price is not None:
            entry["input_price_per_1m"] = in_price
            entry["output_price_per_1m"] = out_price
        out.append(entry)
    return out


def parse_pricing(
    soup: BeautifulSoup, today: date | None = None, carried: dict[str, str] | None = None
) -> list[dict[str, object]]:
    """Each mapped model's Standard Paid Tier price in effect ``today``, with
    a ``price_schedule`` when the page announces a later price."""
    names = name_map(soup, carried)
    by_id = {mid: name for name, mid in names.items()}
    models: list[dict[str, object]] = []
    seen: set[str] = set()
    for table, rows in _standard_tables(soup):
        section = _section_of(table, names)
        mid = names[section] if section is not None else None
        if mid is None or mid in seen:
            continue
        in_price, out_price, schedule = _paid_prices(rows, today)
        if in_price is None or out_price is None:
            raise ExtractError(f"could not parse Standard input/output price for {mid!r}")
        seen.add(mid)
        name = by_id[mid]
        models.append(
            {
                "id": mid,
                "slug": name,
                "name": name,
                "input_price_per_1m": in_price,
                "output_price_per_1m": out_price,
                "cache_read_per_1m": None,
                **({"price_schedule": schedule} if schedule else {}),
            }
        )
    if not models:
        raise ExtractError("no mapped Gemini models found in the Standard pricing sections")
    return models


def canonical_facts(models: list[dict[str, object]]) -> str:
    return json.dumps(
        {"provider": PROVIDER, "jurisdiction": JURISDICTION, "models": models},
        sort_keys=True,
        ensure_ascii=False,
    )


def build_snapshot(
    html: str, *, source_url: str, carried: dict[str, str] | None = None
) -> dict[str, object]:
    verify_anchors(html)
    soup = BeautifulSoup(markdown_to_html(html) if is_markdown(html) else html, "html.parser")
    models = parse_pricing(soup, carried=carried)
    unexpected = discover_unmapped(soup)
    if unexpected:
        print(
            "extract_google_catalog: DISCOVERY — the pricing page prices Gemini "
            f"text model(s) the catalog does not carry: {unexpected}. They are "
            "reported in unexpected_slugs for the catalog cron to add or decline.",
            file=sys.stderr,
        )

    found = {str(m["id"]) for m in models}
    missing = sorted(set(NAME_TO_ID.values()) - found)
    if missing:
        print(
            f"extract_google_catalog: WARNING expected Google-priced model(s) missing a "
            f"standalone Standard pricing section: {missing}. A rename/restructure (or a "
            f"delisting, as happened to gemini-3-pro) — investigate; their price falls "
            f"back to Cursor until the mapping is reconciled.",
            file=sys.stderr,
        )

    facts = canonical_facts(models)
    return {
        "_comment": (
            "Canonical Google (Gemini) catalog (pricing) facts extracted from the official "
            "Gemini API pricing docs (per-model Standard / Paid-Tier). Generated by "
            "update/extract_google_catalog.py — do not hand-edit; refresh by running that "
            "script. Pricing facts only; tier ratings + benchmarks are the catalog cron's "
            "lane. Consumed OFFLINE by update/validate_catalog_conformance.py "
            "(price-provenance check)."
        ),
        "source_url": source_url,
        "provider": PROVIDER,
        "jurisdiction": JURISDICTION,
        # price-only: Gemini models are on Cursor's page; their <model> elements +
        # benchmark ratings stay Cursor-maintained. Authoritative for PRICE only
        # (G4). The federation overlay must NOT force these elements.
        "overlay_mode": "price-only",
        "models": models,
        "slug_to_id": {str(m["slug"]): str(m["id"]) for m in models},
        "unexpected_slugs": unexpected,
        # The flagged models' own prices, for the catalog cron's discovery lane
        # (update/discovery.py hands them to the curation model).
        "discovered": discovered_prices(soup, unexpected),
        "missing_mapped_models": missing,
        "section_sha256": hashlib.sha256(facts.encode("utf-8")).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract Gemini model + pricing facts from the Gemini API pricing docs."
    )
    parser.add_argument(
        "--url", default=DOCS_URL, help="pricing page to fetch (Markdown copy or HTML)"
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="read the page from a local file instead of fetching (for tests)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="where to write the JSON snapshot (default: committed canonical copy)",
    )
    args = parser.parse_args()

    try:
        html = args.input.read_text() if args.input else fetch_html(args.url)
    except Exception as exc:
        print(f"extract_google_catalog: fetch/read failed: {exc!r}", file=sys.stderr)
        return 3

    try:
        snapshot = build_snapshot(html, source_url=args.url, carried=carried_ids())
    except ExtractError as exc:
        print(f"extract_google_catalog: extraction failed: {exc}", file=sys.stderr)
        return 4

    payload = json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload)
    if args.output.resolve() != CACHE_SNAPSHOT_PATH.resolve():
        CACHE_SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_SNAPSHOT_PATH.write_text(payload)

    models = snapshot["models"]
    summary = ", ".join(str(m["id"]) for m in models) if isinstance(models, list) else str(models)
    print(f"extract_google_catalog: wrote {args.output} ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
