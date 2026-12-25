"""Each vendor's default reasoning effort, read from the vendor's own source.

The other effort trackers cover one dial each: Claude Code, Gemini and DeepSeek
state their defaults in the snapshots those trackers already write. This covers
the rest, so ``docs/catalog.json`` can carry every published default without a
value written by hand anywhere:

- ``anthropic-api``: the API's effort docs. Not Claude Code's defaults: Sonnet
  5.5 starts lower in Claude Code than on the API.
- ``openai-api``: the reasoning guide and the latest-model guide.
- ``codex``: ``default_reasoning_level`` in the catalog Codex ships. Codex with
  an API key runs on this copy (``/v1/models`` carries no reasoning fields);
  signed in with ChatGPT it fetches a live copy that needs that login, which
  can lead this one by a model until the next release catches up.
- ``xai-api``, ``groq-api``, ``zai-api``, ``mistral-api``: their reasoning
  docs.

A vendor that publishes no default has none here. Nothing is inferred, and a
model the source does not name stays out.

Never guesses: a value outside the known levels, or two statements in a source
that disagree, is an error. A vendor whose source fails keeps its committed
entry and queues a review issue, so one reworded page neither blanks a vendor
nor ships a misread. A blip (a timeout, a dropped connection, GitHub's rate
limit) keeps the entry and queues nothing. A model a vendor stops naming queues
a review only while it is a current catalog model: one the catalog has retired
or superseded is expected to leave a vendor's docs. Writes
``update/default-efforts.json``; no LLM is involved.

The run also settles its own review issues (``--open-issues`` / ``--settled``):
"could not read <vendor>" once that vendor reads cleanly, "<vendor> no longer
states a default for <model>" once it states one again or the model is no
longer a current catalog model. The workflow closes what it lists.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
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

DEFAULT_OUTPUT = UPDATE_DIR / "default-efforts.json"
CATALOG_PATH = UPDATE_DIR.parent / "docs" / "catalog.json"

USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

ANTHROPIC_URL = "https://platform.claude.com/docs/en/build-with-claude/effort.md"
OPENAI_REASONING_URL = "https://developers.openai.com/api/docs/guides/reasoning.md"
OPENAI_LATEST_URL = "https://developers.openai.com/api/docs/guides/latest-model.md"
CODEX_RELEASE_URL = "https://api.github.com/repos/openai/codex/releases/latest"
CODEX_CATALOG_URL = (
    "https://raw.githubusercontent.com/openai/codex/{tag}/codex-rs/models-manager/models.json"
)
XAI_URL = "https://docs.x.ai/developers/model-capabilities/text/reasoning.md"
GROQ_URL = "https://console.groq.com/docs/reasoning.md"
ZAI_URL = "https://docs.z.ai/guides/capabilities/thinking.md"
MISTRAL_URL = "https://docs.mistral.ai/llms/inference/conversations/reasoning/llms.txt"

_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_SLUG_ITEM_RE = re.compile(r"^\s+- (claude-[a-z0-9-]+)\s*$", re.M)
# `"medium"` on Claude Opus 5.5 and Claude Haiku 5.5, `"high"` on other models
_ANTHROPIC_SENTENCE_RE = re.compile(r'`"(\w+)"` on ([^,`]+), `"(\w+)"` on other models')
# | `high` | ... The default on every model that supports effort except A and B. |
_ANTHROPIC_ROW_RE = re.compile(
    r"^\|\s*`(\w+)`\s*\|[^|\n]*?The default on every model that supports effort"
    r" except (.+?)(?:\.\s|\s*\|)",
    re.M,
)
_GPT_NAME = r"GPT-\d[\d.]*(?: [A-Z][a-z]+)?"
# GPT-6.1 Sol, GPT-6 Sol, and GPT-6 Luna also default to `medium`
_GPT_SENTENCE_RE = re.compile(
    rf"({_GPT_NAME}(?:,? (?:and )?{_GPT_NAME})*) (?:also )?defaults? to `(\w+)`"
)
_LATEST_SECTION_RE = re.compile(rf"^### ({_GPT_NAME})$(.*?)(?=^#|\Z)", re.M | re.S)
_MARKED_DEFAULT_RE = re.compile(r"`(\w+)` \(default\)")
# | `grok-4.7` | `reasoning.effort`: `"low"` / `"high"` (default) / ... | ... |
_XAI_ROW_RE = re.compile(r'^\|\s*`(grok-[\w.-]+)`\s*\|[^|\n]*`"(\w+)"` \(default\)', re.M)
_XAI_BLANKET_RE = re.compile(r'`reasoning_effort` defaults to `"(\w+)"`')
# If not specified, `reasoning_effort` uses the model's default: `"high"` on
# `grok-4.7`, `grok-4.6`, and `grok-4.5`, and `"low"` on `grok-4.3`.
_XAI_PER_MODEL_RE = re.compile(r"`reasoning_effort` uses the model's default: ([^\n]+?)\.(?=\s|$)")
_XAI_CLAUSE_RE = re.compile(r'`"(\w+)"` on ')
_XAI_SLUG_RE = re.compile(r"`(grok-[\w.-]+)`")
_COULD_NOT_READ_RE = re.compile(r"^chore\(default-efforts\): could not read (\S+)$")
_STOPPED_NAMING_RE = re.compile(
    r'^chore\(default-efforts\): (\S+) no longer states a default for "(.+)"$'
)
_GROQ_SECTION_RE = re.compile(r"^### \[Options for Reasoning Effort \((.+?)\)\]", re.M)
_GROQ_ROW_RE = re.compile(r"^\|\s*(\w+)\s*\|[^|\n]*This is the default\.", re.M)
_ZAI_AVAILABLE_RE = re.compile(r"Available values: `(\w+)` \(default")
# One family or a list of them: "For GLM-5.4, GLM-5.3 and GLM-5.3-Flash, only `max`".
_ZAI_NAMES = r"For (GLM-[^`\n]+?)"
_ZAI_ONLY_RE = re.compile(_ZAI_NAMES + r", only `")
_ZAI_LISTED_RE = re.compile(_ZAI_NAMES + r", the supported options are `(\w+)` \(default")
# "If you omit `reasoning_effort`, Mistral Large 4 uses `high`." Its table's
# "Recommended default" is advice, not what the API does, so it is not read.
_MISTRAL_OMIT_RE = re.compile(r"If you omit `reasoning_effort`, ([^`\n]+?) uses? `(\w+)`")

Fetch = Callable[[str], str]


class ExtractError(RuntimeError):
    """A vendor's source no longer reads the way this parser expects."""


def fetch_text(url: str) -> str:
    # A bare */*: xAI answers a `.md` URL with 404 if Accept names text/markdown.
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    # GitHub's API allows 60 anonymous requests an hour per address, shared by
    # every job on a hosted runner's address: Codex's release lookup hit it
    # (#1609). The workflow's own token lifts that; it is sent to api.github.com
    # alone.
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    response = requests.get(
        url,
        headers=headers,
        timeout=FETCH_TIMEOUT,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def _level(word: str) -> str:
    level = word.strip().lower()
    if level not in LEVEL_ORDER:
        raise ExtractError(f"{word!r} is not a known effort level")
    return level


def _names(text: str) -> list[str]:
    """ "A, B, and C" -> ["A", "B", "C"]."""
    return [name.strip() for name in re.split(r",|\band\b", text) if name.strip()]


def _agree(*statements: Mapping[str, str]) -> dict[str, str]:
    """Merge a vendor's statements; two about one model must say the same."""
    merged: dict[str, str] = {}
    for statement in statements:
        for model, level in statement.items():
            if merged.setdefault(model, level) != level:
                raise ExtractError(f"{model}: the source says both {merged[model]} and {level}")
    return merged


def _expand(name: str, catalog_names: Iterable[str]) -> list[str]:
    """A family a source names as one ("GPT-5.6") as the models it covers."""
    prefix = name.lower()
    members = [n for n in catalog_names if n.lower().startswith((f"{prefix} ", f"{prefix}-"))]
    return members or [name]


def _claude_name(slug: str) -> str:
    """claude-opus-5-5 -> Opus 5.5; claude-opus-4-5-20251101 -> Opus 4.5."""
    family, *version = re.sub(r"-\d{8}$", "", slug).split("-")[1:]
    return f"{family.capitalize()} {'.'.join(version)}"


def _gpt_name(slug: str) -> str:
    """gpt-6.1-sol -> GPT-6.1 Sol; gpt-5.1-codex-max -> GPT-5.1 Codex Max."""
    _, version, *words = slug.split("-")
    return " ".join([f"GPT-{version}", *(word.capitalize() for word in words)])


# 2026-12-23: "#### Default effort level", then "The following models default
# to `medium`:", a bullet per model, and "Every other model ... defaults to `high`".
_ANTHROPIC_LIST_RE = re.compile(
    r"The following models default to `(\w+)`:\s*\n((?:\s*\*\s+Claude [^\n]+\n)+)"
    r"\s*Every other \[?model that supports effort\]?(?:\([^)]*\))? defaults to `(\w+)`"
)
# A model's own paragraph under "## Recommended effort levels" opens with its
# bold, linked name: **[Claude Opus 5.6](...)** or **[Claude Fable 5.2](...) & [Claude Mythos 5.2](...)**.
_ANTHROPIC_BLOCK_RE = re.compile(r"^\*\*\[Claude ", re.M)
_ANTHROPIC_BLOCK_NAME_RE = re.compile(r"\[Claude ([^\]]+)\]")
# The paragraph's default, in every form the page uses for it.
_ANTHROPIC_BLOCK_DEFAULT_RES = (
    re.compile(r"Start with `(\w+)`,? the default"),
    re.compile(r"`(\w+)` is the default"),
    re.compile(r"The API default is `(\w+)`"),
    re.compile(r"defaults to `(\w+)`"),
)


def _anthropic_block_defaults(page: str) -> dict[str, str]:
    """Each model's default as its own recommended-levels paragraph states it."""
    section = re.search(r"^## Recommended effort levels$(.*?)(?=^## |\Z)", page, re.M | re.S)
    if section is None:
        return {}
    body = section.group(1)
    starts = [m.start() for m in _ANTHROPIC_BLOCK_RE.finditer(body)] + [len(body)]
    found: dict[str, str] = {}
    for begin, end in itertools.pairwise(starts):
        block = body[begin:end]
        names = _ANTHROPIC_BLOCK_NAME_RE.findall(block.splitlines()[0])
        hits = [
            (m.start(), m.group(1))
            for rx in _ANTHROPIC_BLOCK_DEFAULT_RES
            if (m := rx.search(block))
        ]
        if hits:
            level = _level(min(hits)[1])
            for name in names:
                found[name] = level
    return found


def _parse_anthropic_list(page: str, slugs: list[str]) -> dict[str, str] | None:
    """The 2026-12 bullet-list form, held against the per-model paragraphs."""
    listed = _ANTHROPIC_LIST_RE.search(page)
    if listed is None:
        return None
    lower, bullets, blanket = listed.groups()
    named = {
        line.strip().lstrip("*").strip().removeprefix("Claude ")
        for line in bullets.splitlines()
        if line.strip()
    }
    models = {_claude_name(slug) for slug in slugs}
    if not named <= models:
        raise ExtractError(f"{sorted(named - models)} are not on the supported-model list")
    result = {name: _level(lower if name in named else blanket) for name in sorted(models)}
    blocks = _anthropic_block_defaults(page)
    missing = sorted(name for name in named if name not in blocks)
    if missing:
        raise ExtractError(
            f"the default list names {missing}, but no model paragraph states their default"
        )
    clash = {
        name: (result[name], level)
        for name, level in blocks.items()
        if name in result and result[name] != level
    }
    if clash:
        raise ExtractError(f"the default list and the model paragraphs disagree: {clash}")
    return result


def parse_anthropic(page: str) -> dict[str, str]:
    """Every effort model at the page's blanket default, bar its exceptions.

    Two parts of the page state the exceptions separately (to 2026-12 the tip
    and the level table; since, the default list and each model's paragraph),
    so a page that moves one without the other stops here.
    """
    frontmatter = _FRONTMATTER_RE.search(page)
    slugs = _SLUG_ITEM_RE.findall(frontmatter.group(1)) if frontmatter else []
    sentence = _ANTHROPIC_SENTENCE_RE.search(page)
    row = _ANTHROPIC_ROW_RE.search(page)
    if slugs and (sentence is None or row is None):
        listed = _parse_anthropic_list(page, slugs)
        if listed is not None:
            return listed
    if not slugs or sentence is None or row is None:
        raise ExtractError("the supported-model list or a default statement is missing")
    lower, named, blanket = sentence.groups()
    excepted = set(_names(named))
    if excepted != set(_names(row.group(2))) or _level(row.group(1)) != _level(blanket):
        raise ExtractError(f"tip reads {sentence.group(0)!r}, table row {row.group(0)!r}")
    bare = {name.removeprefix("Claude ") for name in excepted}
    models = {_claude_name(slug) for slug in slugs}
    if not bare <= models:
        raise ExtractError(f"{sorted(bare - models)} are not on the supported-model list")
    return {name: _level(lower if name in bare else blanket) for name in sorted(models)}


def parse_openai(reasoning: str, latest: str, catalog_names: Iterable[str]) -> dict[str, str]:
    """What the two guides state, model by model; a family covers its models."""
    names = list(catalog_names)
    guide: dict[str, str] = {}
    for named, level in _GPT_SENTENCE_RE.findall(reasoning):
        for name in re.findall(_GPT_NAME, named):
            for model in _expand(name, names):
                guide[model] = _level(level)
    sections: dict[str, str] = {}
    for name, body in _LATEST_SECTION_RE.findall(latest):
        marked = _MARKED_DEFAULT_RE.search(body)
        if marked is not None:
            sections[name] = _level(marked.group(1))
    return _agree(guide, sections)


def parse_codex(catalog: Mapping[str, Any]) -> dict[str, str]:
    """The listed models in Codex's own catalog; hidden ones are not choosable."""
    return {
        _gpt_name(str(row["slug"])): _level(str(row["default_reasoning_level"]))
        for row in catalog["models"]
        if row.get("visibility") == "list" and row.get("default_reasoning_level")
    }


def _xai_sentence(text: str) -> dict[str, str]:
    """`"high"` on `grok-4.7` and `grok-4.6`, and `"low"` on `grok-4.3` -> per slug."""
    clauses = list(_XAI_CLAUSE_RE.finditer(text))
    stated: dict[str, str] = {}
    for i, clause in enumerate(clauses):
        end = clauses[i + 1].start() if i + 1 < len(clauses) else len(text)
        for slug in _XAI_SLUG_RE.findall(text[clause.end() : end]):
            stated.update(_agree(stated, {slug: _level(clause.group(1))}))
    return stated


def parse_xai(page: str) -> dict[str, str]:
    """The model table, held to the sentence stating the default: one level for
    every model (until 2026-11), or one per model."""
    rows = {slug: _level(level) for slug, level in _XAI_ROW_RE.findall(page)}
    blanket = _XAI_BLANKET_RE.search(page)
    per_model = _XAI_PER_MODEL_RE.search(page)
    if blanket is not None:
        sentence = {slug: _level(blanket.group(1)) for slug in rows}
    elif per_model is not None:
        sentence = _xai_sentence(per_model.group(1))
    else:
        raise ExtractError("no sentence states the default")
    if not rows or sentence != rows:
        raise ExtractError(f"the sentence and the table disagree: {sentence} vs {rows}")
    return {slug.capitalize().replace("-", " "): level for slug, level in rows.items()}


def parse_groq(page: str, catalog_names: Iterable[str]) -> dict[str, str]:
    """The row a model's options table marks as its default, if it marks one."""
    names = list(catalog_names)
    _, *sections = _GROQ_SECTION_RE.split(page)
    if not sections:
        raise ExtractError("no reasoning-effort option tables found")
    stated: dict[str, str] = {}
    for heading, body in zip(sections[::2], sections[1::2], strict=True):
        row = _GROQ_ROW_RE.search(body.split("\n## ", 1)[0])
        if row is not None:
            for model in _expand(heading, names):
                stated[model] = _level(row.group(1))
    return stated


def parse_zai(page: str) -> dict[str, str]:
    """The `reasoning_effort` default, given once overall and once per family."""
    overall = _ZAI_AVAILABLE_RE.search(page)
    if overall is None:
        raise ExtractError("no default on the reasoning_effort values")
    level = _level(overall.group(1))
    stated = {name: level for named in _ZAI_ONLY_RE.findall(page) for name in _names(named)}
    listed = {
        name: _level(word) for named, word in _ZAI_LISTED_RE.findall(page) for name in _names(named)
    }
    return _agree(stated, listed)


def parse_mistral(page: str) -> dict[str, str]:
    """What each model the page names uses when `reasoning_effort` is omitted."""
    sentences = _MISTRAL_OMIT_RE.findall(page)
    if not sentences:
        raise ExtractError("no statement of what an omitted reasoning_effort uses")
    return _agree(*({name: _level(word) for name in _names(named)} for named, word in sentences))


def read_anthropic(fetch: Fetch, _catalog: list[str]) -> dict[str, str]:
    return parse_anthropic(fetch(ANTHROPIC_URL))


def read_openai(fetch: Fetch, names: list[str]) -> dict[str, str]:
    return parse_openai(fetch(OPENAI_REASONING_URL), fetch(OPENAI_LATEST_URL), names)


def read_codex(fetch: Fetch, _catalog: list[str]) -> dict[str, str]:
    tag = str(json.loads(fetch(CODEX_RELEASE_URL))["tag_name"])
    return parse_codex(json.loads(fetch(CODEX_CATALOG_URL.format(tag=tag))))


def read_xai(fetch: Fetch, _catalog: list[str]) -> dict[str, str]:
    return parse_xai(fetch(XAI_URL))


def read_groq(fetch: Fetch, names: list[str]) -> dict[str, str]:
    return parse_groq(fetch(GROQ_URL), names)


def read_zai(fetch: Fetch, _catalog: list[str]) -> dict[str, str]:
    return parse_zai(fetch(ZAI_URL))


def read_mistral(fetch: Fetch, _catalog: list[str]) -> dict[str, str]:
    return parse_mistral(fetch(MISTRAL_URL))


SOURCES: dict[str, tuple[Callable[[Fetch, list[str]], dict[str, str]], str]] = {
    "anthropic-api": (read_anthropic, ANTHROPIC_URL),
    "openai-api": (read_openai, f"{OPENAI_REASONING_URL} and {OPENAI_LATEST_URL}"),
    "codex": (read_codex, CODEX_CATALOG_URL),
    "xai-api": (read_xai, XAI_URL),
    "groq-api": (read_groq, GROQ_URL),
    "zai-api": (read_zai, ZAI_URL),
    "mistral-api": (read_mistral, MISTRAL_URL),
}

# Groq names only a default for models outside the catalog today, which is a
# real answer: an empty read there is not a failure.
MAY_BE_EMPTY = frozenset({"groq-api"})


def _rate_limited(exc: requests.RequestException) -> bool:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return status in (403, 429) and "rate limit" in str(exc).lower()


def refresh(
    previous: Mapping[str, Any],
    fetch: Fetch,
    catalog_names: list[str],
    current: Iterable[str] | None = None,
    read_ok: set[str] | None = None,
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """A fresh snapshot, plus a review item for each thing it could not settle.
    ``current`` (the catalog's current model names) limits "no longer states a
    default" reviews to models still current; ``read_ok`` collects the vendors
    read cleanly."""
    live = None if current is None else {name.lower() for name in current}
    snapshot: dict[str, Any] = {
        "_comment": (
            "Each vendor's default reasoning effort, from its own docs or catalog. "
            "Generated by update/extract_default_efforts.py — do not hand-edit. "
            "update/build_catalog.py publishes it per access method."
        ),
        "source_urls": {vendor: source[1] for vendor, source in SOURCES.items()},
    }
    review: list[tuple[str, str]] = []
    for vendor, (read, url) in SOURCES.items():
        committed = previous.get(vendor)
        committed = dict(committed) if isinstance(committed, Mapping) else {}
        try:
            stated = read(fetch, catalog_names)
            if not stated and vendor not in MAY_BE_EMPTY:
                raise ExtractError("no default found")
        except (requests.ConnectionError, requests.Timeout) as exc:
            print(f"extract_default_efforts: {vendor}: {exc!r}; keeping it", file=sys.stderr)
            snapshot[vendor] = committed
            continue
        except requests.HTTPError as exc:
            # A rate limit is a blip like a timeout; any other HTTP error (a
            # 404: the page moved) needs a look.
            print(f"extract_default_efforts: {vendor}: {exc!r}; keeping it", file=sys.stderr)
            snapshot[vendor] = committed
            if not _rate_limited(exc):
                review.append(_unreadable(vendor, url, exc))
            continue
        except (requests.RequestException, ExtractError, KeyError, TypeError, ValueError) as exc:
            print(f"extract_default_efforts: {vendor}: {exc!r}; keeping it", file=sys.stderr)
            snapshot[vendor] = committed
            review.append(_unreadable(vendor, url, exc))
            continue
        snapshot[vendor] = dict(sorted(stated.items()))
        if read_ok is not None:
            read_ok.add(vendor)
        for model in sorted(set(committed) - set(stated)):
            if live is not None and model.lower() not in live:
                print(
                    f"extract_default_efforts: {vendor}: no longer names {model}, "
                    "which the catalog has retired or superseded; nothing to review",
                    file=sys.stderr,
                )
                continue
            review.append(
                (
                    f'chore(default-efforts): {vendor} no longer states a default for "{model}"',
                    f"{url} stopped naming `{model}`, so the catalog no longer gives it a "
                    "default on this surface. Either the vendor withdrew the model or the "
                    "statement, or the parser stopped matching a reworded sentence.",
                )
            )
    return snapshot, review


def _unreadable(vendor: str, url: str, exc: Exception) -> tuple[str, str]:
    return (
        f"chore(default-efforts): could not read {vendor}",
        f"{url} did not parse: `{exc!r}`.\n\nThe refresh kept the committed "
        f"`{vendor}` entry in `update/default-efforts.json`. Either the vendor "
        "changed what it says, or `update/extract_default_efforts.py` needs "
        "to learn the new wording. This issue closes itself once a run reads it.",
    )


def settled(
    title: str, snapshot: Mapping[str, Any], read_ok: set[str], current: Iterable[str]
) -> str | None:
    """How this run settles the review issue titled ``title``, or None."""
    if m := _COULD_NOT_READ_RE.match(title):
        return f"this run read `{m[1]}` cleanly." if m[1] in read_ok else None
    if m := _STOPPED_NAMING_RE.match(title):
        vendor, model = m[1], m[2].lower()
        if vendor in read_ok and model in {
            str(name).lower() for name in (snapshot.get(vendor) or {})
        }:
            return f"`{vendor}` states a default for `{m[2]}` again."
        if model not in {name.lower() for name in current}:
            return f"`{m[2]}` is no longer a current catalog model."
    return None


def _catalog_names(path: Path = CATALOG_PATH) -> list[str]:
    return [str(model["name"]) for model in json.loads(path.read_text())["models"]]


def _current_names(path: Path = CATALOG_PATH) -> list[str]:
    """The catalog models with no successor and no leave date."""
    return [
        str(model["name"])
        for model in json.loads(path.read_text())["models"]
        if not model.get("superseded_by") and not model.get("retires_on")
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh update/default-efforts.json.")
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
        help="write `<number>\\t<how>` for each open review issue this run settles",
    )
    args = parser.parse_args()

    previous = json.loads(args.output.read_text()) if args.output.exists() else {}
    read_ok: set[str] = set()
    current = _current_names()
    snapshot, review = refresh(previous, fetch_text, _catalog_names(), current, read_ok)
    args.output.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
    print(f"extract_default_efforts: wrote {args.output} ({len(review)} for review)")
    if args.open_issues is not None and args.settled is not None:
        lines = []
        for issue in json.loads(args.open_issues.read_text()):
            how = settled(str(issue["title"]), snapshot, read_ok, current)
            if how is not None:
                lines.append(f"{int(issue['number'])}\t{how}")
        args.settled.write_text("".join(f"{line}\n" for line in lines))
        print(f"extract_default_efforts: {len(lines)} review issue(s) settled")
    if review and args.review_queue is not None:
        import review_queue

        review_queue.add(review, args.review_queue)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
