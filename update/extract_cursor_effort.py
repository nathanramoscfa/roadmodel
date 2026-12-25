"""Cursor's effort dial, read from Grok Build's own model pages.

Cursor became Grok Build in 2026-12. Its docs give each model a page under
``/build/agents-window/models/``, and a model whose effort Grok Build lets you
choose says so there in one sentence: "Grok 4.7 supports four effort levels:
xhigh, high (default), medium, and low", "GPT-6.2 Sol supports five reasoning
effort levels: `low`, `medium` (default), …", "three reasoning levels (Low,
High, and Max), with High as the default". This reads that sentence from every
model page the site map lists and writes ``update/cursor-effort.json``:

- ``per_model_effort``: each model's levels, lowest first, keyed by the
  catalog's name for it (or the page's own, for a model the catalog lacks);
- ``default_effort``: the level a page marks as the default, where it marks one;
- ``effort_levels``: every level any page names, lowest first;
- ``plan_effort``: the level a plan fixes every model at. The models page says
  Plus runs Grok Build's own models "at fixed settings: … effort is medium",
  and each Grok page repeats it ("On Plus … fixed at medium effort"); the two
  must agree.

``update/build_catalog.py`` publishes these as the ``cursor`` method's
``effort_levels`` / ``effort_levels_by_model`` / ``default_effort_by_model``
and the plan tier's ``fixed_effort``. A page with no such sentence (Composer
2.5, the Claude pages, which name effort only in passing) gives its model no
documented dial on Cursor.

Never guesses: a statement whose count differs from its list, a word outside
the known levels, or two statements on one page that disagree is an error. A
page that fails keeps its committed entry and queues a review issue; a blip (a
timeout, a dropped connection) keeps it and queues nothing. A model whose page
stops stating levels queues a review only while it is a current catalog model.
No LLM is involved.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import requests

UPDATE_DIR = Path(__file__).resolve().parent
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

from build_catalog import LEVEL_ORDER  # noqa: E402
from extract_cursor_models import POOL_PLANS, pricing_url  # noqa: E402

DEFAULT_OUTPUT = UPDATE_DIR / "cursor-effort.json"
CATALOG_PATH = UPDATE_DIR.parent / "docs" / "catalog.json"

SITEMAP_URL = "https://docs.grok.com/sitemap.xml"
MODEL_PAGE_PREFIX = "https://docs.grok.com/build/agents-window/models/"
USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

_PAGE_RE = re.compile(re.escape(MODEL_PAGE_PREFIX) + r"([a-z0-9][a-z0-9-]*)(?=[<\s\"])")
_TITLE_RE = re.compile(r"^# (.+?)\s*$", re.M)
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
# "supports four effort levels: …", "Three effort levels: …", "five reasoning
# effort levels: …", "three reasoning levels (Low, High, and Max)".
_COUNTED_RE = re.compile(
    r"\b(?P<count>" + "|".join(_COUNTS) + r")\s+(?:reasoning\s+)?(?:effort\s+)?levels\b"
    r"(?:\s*\((?P<paren>[^)]*)\)(?P<tail>[^.\n]*)|:\s*(?P<colon>[^\n]*?)\.(?=\s|$))",
    re.I,
)
# "The effort setting controls depth: low, medium, high, extra high, and max."
_UNCOUNTED_RE = re.compile(
    r"\b(?:effort|reasoning)(?: effort)? (?:setting|levels?)\b[^.:\n]{0,40}:"
    r"\s*(?P<colon>[^\n]*?)\.(?=\s|$)",
    re.I,
)
_DEFAULT_MARK_RE = re.compile(r"\((?:the )?default\)", re.I)
_DEFAULT_TAIL_RE = re.compile(r"\bwith (\w[\w ]*?) as the default\b", re.I)
_LIST_SPLIT_RE = re.compile(r",\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+")
# * **Plus.** Agent with … at fixed settings: Fast is off, effort is medium, …
_PLAN_BULLET_RE = re.compile(r"^[*-]\s+\*\*([A-Za-z+]+)\.\*\*(.*)$", re.M)
_PLAN_EFFORT_RE = re.compile(r"\beffort is (\w[\w ]*?)\b(?=[,.;]|\s+and\b)", re.I)
# "On Plus and on the legacy Start plan (India only), Grok 4.7 is fixed at
# medium effort" / "On Plus …, Grok 4.7 runs at a fixed medium effort level".
# The sentence runs to its full stop; a version number's dot ("4.7") does not
# end it.
_PAGE_PLAN_RE = re.compile(
    r"\bOn (\w+)\b(?:[^.\n]|\.(?=\d))*?"
    r"\b(?:fixed at (\w[\w ]*?) effort|at a fixed (\w[\w ]*?) effort)",
)
_COULD_NOT_READ_RE = re.compile(r"^chore\(cursor-effort\): could not read (.+)$")
_STOPPED_RE = re.compile(r'^chore\(cursor-effort\): Grok Build no longer states levels for "(.+)"$')
_LEVEL_WORDS = {"extra high": "xhigh", "extra-high": "xhigh", "x-high": "xhigh"}

Fetch = Callable[[str], str]


class ExtractError(RuntimeError):
    """A page no longer reads the way this parser expects."""


def fetch_text(url: str) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        timeout=FETCH_TIMEOUT,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def _plain(markdown: str) -> str:
    """The page with each link reduced to its text."""
    return _LINK_RE.sub(r"\1", markdown)


def _level(word: str) -> str:
    level = word.strip().strip("`*").strip().lower()
    level = _LEVEL_WORDS.get(level, level)
    if level not in LEVEL_ORDER:
        raise ExtractError(f"unknown effort level {word!r}")
    return level


def _ordered(levels: Iterable[str]) -> list[str]:
    return sorted(set(levels), key=LEVEL_ORDER.index)


def _items(text: str) -> tuple[list[str], str | None]:
    """The levels a list names, lowest first, and the one marked default."""
    levels: list[str] = []
    default: str | None = None
    for raw in _LIST_SPLIT_RE.split(text.strip()):
        if not raw.strip():
            continue
        marked = bool(_DEFAULT_MARK_RE.search(raw))
        level = _level(_DEFAULT_MARK_RE.sub("", raw))
        if marked:
            if default not in (None, level):
                raise ExtractError("two defaults in one list")
            default = level
        levels.append(level)
    if len(levels) < 2 or len(set(levels)) != len(levels):
        raise ExtractError(f"not a level list: {text!r}")
    return levels, default


def parse_page(markdown: str) -> tuple[str, list[str] | None, str | None]:
    """(model name, its levels lowest first or None, its default or None).

    None for levels when the page states none: the model has no documented
    dial on Cursor."""
    title = _TITLE_RE.search(markdown)
    if title is None:
        raise ExtractError("no page title")
    text = _plain(markdown)
    statements: list[tuple[list[str], str | None]] = []
    for m in _COUNTED_RE.finditer(text):
        if m["paren"] is not None:
            levels, default = _items(m["paren"])
            tail = _DEFAULT_TAIL_RE.search(m["tail"] or "")
            if tail:
                stated = _level(tail[1])
                if default not in (None, stated):
                    raise ExtractError("two defaults in one statement")
                default = stated
        else:
            levels, default = _items(m["colon"])
        if len(levels) != _COUNTS[m["count"].lower()]:
            raise ExtractError(f"{m['count']} levels stated, {len(levels)} listed")
        statements.append((levels, default))
    for m in _UNCOUNTED_RE.finditer(text):
        statements.append(_items(m["colon"]))
    if not statements:
        return title[1], None, None
    level_sets = {tuple(_ordered(levels)) for levels, _ in statements}
    defaults = {default for _, default in statements if default is not None}
    if len(level_sets) != 1 or len(defaults) > 1:
        raise ExtractError("the page's effort statements disagree")
    levels = list(next(iter(level_sets)))
    default = next(iter(defaults)) if defaults else None
    if default is not None and default not in levels:
        raise ExtractError(f"default {default!r} is not one of the levels")
    return title[1], levels, default


def page_plan_efforts(markdown: str) -> dict[str, str]:
    """The level a model page says a plan fixes it at, by plan word."""
    out: dict[str, str] = {}
    for m in _PAGE_PLAN_RE.finditer(_plain(markdown)):
        level = _level(m[2] or m[3])
        if out.get(m[1], level) != level:
            raise ExtractError(f"{m[1]} is fixed at two levels")
        out[m[1]] = level
    return out


def parse_plan_efforts(markdown: str) -> dict[str, str]:
    """The level each pool plan fixes effort at, by tier name: the models
    page's plan bullets ("**Plus.** … effort is medium"), for the plans the
    subscription tiers name (``POOL_PLANS``)."""
    out: dict[str, str] = {}
    for m in _PLAN_BULLET_RE.finditer(_plain(markdown)):
        tier = f"X Subscription {m[1]}"
        stated = _PLAN_EFFORT_RE.search(m[2])
        if tier in POOL_PLANS and stated:
            out[tier] = _level(stated[1])
    return out


def model_slugs(sitemap: str) -> list[str]:
    """The model page slugs the site map lists, sorted."""
    slugs = sorted(set(_PAGE_RE.findall(sitemap)))
    if not slugs:
        raise ExtractError("the site map lists no model page")
    return slugs


def _key(name: str) -> str:
    """A model name, page title or page slug, compared spelling-free: "Claude
    Opus 5.5", "Opus 5.5" and ``claude-opus-5-5`` are one model, as are
    "Composer 2.5" and ``cursor-composer-2-5``."""
    key = re.sub(r"[\s.\-]+", "-", name.strip().lower())
    for prefix in ("claude-", "cursor-"):
        key = key.removeprefix(prefix)
    return key


def refresh(
    previous: Mapping[str, Any],
    fetch: Fetch,
    catalog_names: list[str],
    current: Iterable[str] | None = None,
    read_ok: set[str] | None = None,
    ids: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """A fresh snapshot, plus a review item for each thing it could not settle.
    ``ids`` (catalog id -> name) names a page titled by the id's words, such as
    "Gemini 4 Carbon" for Gemini Carbon (``gemini-4-carbon``).
    ``current`` (the catalog's current model names) limits "no longer states
    levels" reviews to models still current; ``read_ok`` collects what read
    cleanly: ``models``, ``plans`` and each page's model name."""
    names = {_key(mid): name for mid, name in (ids or {}).items()}
    names |= {_key(n): n for n in catalog_names}
    live = None if current is None else {_key(n) for n in current}
    ok = read_ok if read_ok is not None else set()
    prev_levels = dict(previous.get("per_model_effort") or {})
    prev_defaults = dict(previous.get("default_effort") or {})
    review: list[tuple[str, str]] = []
    levels: dict[str, list[str]] = {}
    defaults: dict[str, str] = {}
    page_plans: dict[str, set[str]] = {}

    def keep(name: str) -> None:
        if name in prev_levels:
            levels[name] = list(prev_levels[name])
        if name in prev_defaults:
            defaults[name] = prev_defaults[name]

    try:
        slugs = model_slugs(fetch(SITEMAP_URL))
    except (requests.ConnectionError, requests.Timeout) as exc:
        print(f"extract_cursor_effort: site map: {exc!r}; keeping it all", file=sys.stderr)
        return _keep_all(previous), review
    except (requests.RequestException, ExtractError, KeyError, TypeError, ValueError) as exc:
        print(f"extract_cursor_effort: site map: {exc!r}; keeping it all", file=sys.stderr)
        review.append(_unreadable("Grok Build's model list", SITEMAP_URL, exc))
        return _keep_all(previous), review
    ok.add("models")
    for slug in slugs:
        url = f"{MODEL_PAGE_PREFIX}{slug}.md"
        try:
            page = fetch(url)
            title, stated, default = parse_page(page)
            for plan, level in page_plan_efforts(page).items():
                page_plans.setdefault(plan, set()).add(level)
        except (requests.ConnectionError, requests.Timeout) as exc:
            print(f"extract_cursor_effort: {slug}: {exc!r}; keeping it", file=sys.stderr)
            keep(names.get(_key(slug), slug))
            continue
        except (requests.RequestException, ExtractError, KeyError, TypeError, ValueError) as exc:
            print(f"extract_cursor_effort: {slug}: {exc!r}; keeping it", file=sys.stderr)
            name = names.get(_key(slug), slug)
            keep(name)
            review.append(_unreadable(f"Grok Build's page for {name}", url, exc))
            continue
        name = names.get(_key(title), title)
        ok.add(name)
        if stated is not None:
            levels[name] = stated
            if default is not None:
                defaults[name] = default
    stated_keys = {_key(name) for name in levels}
    for name in sorted(set(prev_levels) - set(levels)):
        if _key(name) in stated_keys:
            continue  # the same model under the catalog's name, now that it has one
        if live is not None and _key(name) not in live:
            print(
                f"extract_cursor_effort: no levels for {name}, which the catalog "
                "has retired or superseded; nothing to review",
                file=sys.stderr,
            )
            continue
        review.append(
            (
                f'chore(cursor-effort): Grok Build no longer states levels for "{name}"',
                f"Grok Build's model pages ({MODEL_PAGE_PREFIX}) stopped stating effort "
                f"levels for `{name}`, so the catalog no longer gives it an effort dial on "
                "Cursor. Either Grok Build withdrew the model or its dial, or "
                "`update/extract_cursor_effort.py` stopped matching a reworded sentence.",
            )
        )

    plans = dict(previous.get("plan_effort") or {})
    try:
        plans = _plans(fetch(pricing_url()), page_plans)
        ok.add("plans")
    except (requests.ConnectionError, requests.Timeout) as exc:
        print(f"extract_cursor_effort: plans: {exc!r}; keeping them", file=sys.stderr)
    except (requests.RequestException, ExtractError, KeyError, TypeError, ValueError) as exc:
        print(f"extract_cursor_effort: plans: {exc!r}; keeping them", file=sys.stderr)
        review.append(_unreadable("Grok Build's plan settings", pricing_url(), exc))

    snapshot = _snapshot(levels, defaults, plans)
    return snapshot, review


def _plans(pricing: str, page_plans: Mapping[str, set[str]]) -> dict[str, str]:
    """The pricing page's plan efforts, checked against the model pages'."""
    plans = parse_plan_efforts(pricing)
    for word, stated in page_plans.items():
        tier = f"X Subscription {word}"
        if tier not in POOL_PLANS:
            continue  # the legacy Start plan: not a tier the catalog lists
        if len(stated) != 1 or plans.get(tier) not in stated:
            raise ExtractError(
                f"{tier}: the models page says {plans.get(tier)!r}, the model pages {sorted(stated)}"
            )
    return plans


def _snapshot(
    levels: Mapping[str, list[str]], defaults: Mapping[str, str], plans: Mapping[str, str]
) -> dict[str, Any]:
    return {
        "_comment": (
            "Cursor's (Grok Build's) effort levels and defaults by model, and the level a "
            "plan fixes effort at, from Grok Build's own pages. Generated by "
            "update/extract_cursor_effort.py — do not hand-edit. update/build_catalog.py "
            "publishes it on the cursor method and the plan tiers."
        ),
        "source_urls": {"models": SITEMAP_URL, "plans": pricing_url()},
        "effort_levels": _ordered(lv for model in levels.values() for lv in model),
        "per_model_effort": {name: list(levels[name]) for name in sorted(levels)},
        "default_effort": {name: defaults[name] for name in sorted(defaults)},
        "plan_effort": {tier: plans[tier] for tier in sorted(plans)},
    }


def _keep_all(previous: Mapping[str, Any]) -> dict[str, Any]:
    return _snapshot(
        dict(previous.get("per_model_effort") or {}),
        dict(previous.get("default_effort") or {}),
        dict(previous.get("plan_effort") or {}),
    )


def _unreadable(what: str, url: str, exc: Exception) -> tuple[str, str]:
    return (
        f"chore(cursor-effort): could not read {what}",
        f"{url} did not parse: `{exc!r}`.\n\nThe refresh kept the committed entry in "
        "`update/cursor-effort.json`. Either Grok Build changed what it says, or "
        "`update/extract_cursor_effort.py` needs to learn the new wording. This issue "
        "closes itself once a run reads it.",
    )


def settled(
    title: str, snapshot: Mapping[str, Any], read_ok: set[str], current: Iterable[str]
) -> str | None:
    """How this run settles the review issue titled ``title``, or None."""
    if m := _COULD_NOT_READ_RE.match(title):
        what = m[1]
        key = {
            "Grok Build's model list": "models",
            "Grok Build's plan settings": "plans",
        }.get(what, what.removeprefix("Grok Build's page for "))
        return f"this run read {what} cleanly." if key in read_ok else None
    if m := _STOPPED_RE.match(title):
        name = m[1]
        if name in (snapshot.get("per_model_effort") or {}):
            return f"Grok Build states levels for `{name}` again."
        if _key(name) not in {_key(n) for n in current}:
            return f"`{name}` is no longer a current catalog model."
    return None


def _catalog_names(path: Path = CATALOG_PATH) -> list[str]:
    return [str(m["name"]) for m in json.loads(path.read_text())["models"]]


def _catalog_ids(path: Path = CATALOG_PATH) -> dict[str, str]:
    return {str(m["id"]): str(m["name"]) for m in json.loads(path.read_text())["models"]}


def _current_names(path: Path = CATALOG_PATH) -> list[str]:
    return [
        str(m["name"])
        for m in json.loads(path.read_text())["models"]
        if not m.get("superseded_by") and not m.get("retires_on")
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh update/cursor-effort.json.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--review-queue",
        type=Path,
        default=None,
        help="queue each thing the run could not settle (update/review_queue.py)",
    )
    parser.add_argument(
        "--open-issues",
        type=Path,
        default=None,
        help="the open issues as `gh issue list --json number,title` writes them",
    )
    parser.add_argument(
        "--settled",
        type=Path,
        default=None,
        help="append `<number>\\t<how>` for each open review issue this run settles",
    )
    args = parser.parse_args()

    previous = json.loads(args.output.read_text()) if args.output.exists() else {}
    read_ok: set[str] = set()
    current = _current_names()
    snapshot, review = refresh(
        previous, fetch_text, _catalog_names(), current, read_ok, _catalog_ids()
    )
    args.output.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
    print(f"extract_cursor_effort: wrote {args.output} ({len(review)} for review)")
    if args.open_issues is not None and args.settled is not None:
        lines = []
        for issue in json.loads(args.open_issues.read_text()):
            how = settled(str(issue["title"]), snapshot, read_ok, current)
            if how is not None:
                lines.append(f"{int(issue['number'])}\t{how}")
        with args.settled.open("a") as out:
            out.write("".join(f"{line}\n" for line in lines))
        print(f"extract_cursor_effort: {len(lines)} review issue(s) settled")
    if review and args.review_queue is not None:
        import review_queue

        review_queue.add(review, args.review_queue)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
