"""Print the catalog ids of the models GitHub Copilot offers, one per line.

GitHub's "Models and pricing for GitHub Copilot" page prices every model the
paid Copilot plans run. The docs site serves each article's Markdown source
through its article API (``PRICING_URL``), so the reader parses Markdown tables,
not rendered HTML. ``update-models.yml`` feeds these ids to ``merge_catalog.py
--sync-method copilot``, as it feeds Cursor's list to the cursor method:
deterministic and additive, so a model reaches the copilot method on the first
refresh after GitHub prices it. ``update/check_sources.py`` signs the same list
(``--copilot-ids``), so a model GitHub adds starts a refresh by itself.

Copilot bills by the token in AI credits (1 credit = $0.01) since 2026-06-01,
at prices equal to the makers' list prices the catalog already carries, so this
reader takes the model list only, never a price.

Only the "Pricing tables" section is read: the legacy multiplier table further
down names models too. The image-generation table is skipped. A footnote
marker ("Gemini 3.8 Flash[^gemini-flash-promo]") is dropped, and a model priced
on two rows (default and long-context) counts once. A name matches a live
catalog model the way Cursor's does (``extract_cursor_models.catalog_keys``):
on its words in any order, without the "Claude" brand word. A name the selector
does not carry (Microsoft's MAI Code models), carries only as retired, or shares
with another model is skipped. Fail-open: a fetch or parse failure prints
nothing and returns 0, so the refresh never stops here.

``--plans FILE`` reads the other half: which plan runs which model. GitHub's
"Supported AI models in GitHub Copilot" page (``PLANS_URL``) has a table with a
column per plan and an "Included" or "Not included" mark per model. A plan
that leaves out one of the copilot method's models gets an entry in FILE
(``update/plan-models.json``): the method's models less those the plan marks
"Not included". A plan that runs all of them gets none. The file is keyed by
the plan's name in the subscription tiers table, and ``build_catalog.py``
publishes each entry as that tier's ``models_included``. A model the table
does not name yet is treated as included: only an explicit "Not included"
narrows a plan. A retired model is in no entry: the copilot method still names
it, but ``catalog_keys`` does not, so its "Not included" mark would be missed
(#1824). Entries for plans that fund no copilot tier are kept as they are.
Fail-safe: when the page cannot be read, or its table names none of the
copilot tiers, FILE is left unchanged, so a stale file can only leave a new
model out of a narrowed plan for a while, never wrongly put one in.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

UPDATE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(UPDATE_DIR))

from build_catalog import _parse_access_methods, _parse_subscription_tiers  # noqa: E402
from extract_cursor_models import catalog_keys, name_key  # noqa: E402
from selector_re import ATTR_RE, MODEL_RE  # noqa: E402

SELECTOR_PATH = UPDATE_DIR.parent / "docs" / "model-selector.txt"
COST_SCALE_PATH = UPDATE_DIR.parent / "docs" / "model-tier-cost-scale.md"
PLAN_MODELS_PATH = UPDATE_DIR / "plan-models.json"
PRICING_URL = (
    "https://docs.github.com/api/article/body"
    "?pathname=/en/copilot/reference/copilot-billing/models-and-pricing"
)
PLANS_URL = (
    "https://docs.github.com/api/article/body"
    "?pathname=/en/copilot/reference/ai-models/supported-models"
)
METHOD_ID = "copilot"
USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

_SECTION = "## Pricing tables"
# Headings of tables in that section that price no chat model.
_SKIPPED_HEADINGS = ("image generation",)
_FOOTNOTE_RE = re.compile(r"\[\^[^\]]*\]")


def pricing_section(markdown: str) -> str:
    """The "Pricing tables" section, up to the next second-level heading."""
    start = markdown.find(_SECTION)
    if start == -1:
        return ""
    rest = markdown[start + len(_SECTION) :]
    end = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def listed_names(markdown: str) -> list[str]:
    """Every model name the pricing tables list, in page order, once each."""
    names: list[str] = []
    skipping = False
    in_table = False
    for line in pricing_section(markdown).splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            skipping = any(h in stripped.lower() for h in _SKIPPED_HEADINGS)
            in_table = False
            continue
        if not stripped.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells[0] == "Model":
            in_table = True
            continue
        if not in_table or skipping or not cells[0] or set(cells[0]) <= set("-: "):
            continue
        name = _FOOTNOTE_RE.sub("", cells[0]).strip()
        if name:
            names.append(name)
    return list(dict.fromkeys(names))


def copilot_ids(markdown: str, selector_text: str) -> list[str]:
    """The live catalog ids Copilot's pricing tables name, in page order."""
    keys = catalog_keys(selector_text)
    ids = (keys.get(name_key(n)) for n in listed_names(markdown))
    return list(dict.fromkeys(i for i in ids if i))


_PLANS_SECTION = "## Supported AI models per Copilot plan"
_INCLUDED = 'aria-label="Included"'
_NOT_INCLUDED = 'aria-label="Not included"'
# Fewer model rows than this is a page redesign, not a plan table.
_MIN_PLAN_ROWS = 5


def plan_marks(markdown: str) -> dict[str, dict[str, bool]]:
    """Each plan column of the per-plan table: model name -> included or not.

    A cell is included when it carries the "Included" mark and excluded when it
    carries "Not included"; a cell with neither (blank, or a mark GitHub adds
    later) says nothing and is left out. Empty when the section or its table is
    missing, or the table has fewer than ``_MIN_PLAN_ROWS`` marked rows."""
    start = markdown.find(_PLANS_SECTION)
    if start == -1:
        return {}
    rest = markdown[start + len(_PLANS_SECTION) :]
    end = re.search(r"^## ", rest, re.MULTILINE)
    section = rest[: end.start()] if end else rest
    header: list[str] = []
    marks: dict[str, dict[str, bool]] = {}
    rows = 0
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if not header:
            if cells[0] == "Available models":
                header = cells
                marks = {plan: {} for plan in cells[1:] if plan}
            continue
        if len(cells) != len(header) or not cells[0] or set(cells[0]) <= set("-: "):
            continue
        name = _FOOTNOTE_RE.sub("", cells[0]).strip()
        marked = False
        for plan, cell in zip(header[1:], cells[1:], strict=True):
            if not plan:
                continue
            if _NOT_INCLUDED in cell:
                marks[plan][name] = False
                marked = True
            elif _INCLUDED in cell:
                marks[plan][name] = True
                marked = True
        rows += marked
    return marks if rows >= _MIN_PLAN_ROWS else {}


def method_models(selector_text: str, method_id: str = METHOD_ID) -> list[str]:
    """The ``supports-models`` list of the selector's ``method_id`` method."""
    for method in _parse_access_methods(selector_text):
        if method.get("id") == method_id:
            return [str(m) for m in method.get("supports_models", [])]
    return []


def retired_models(selector_text: str) -> set[str]:
    """The ids the selector carries as retired."""
    elements = (dict(ATTR_RE.findall(m.group(1))) for m in MODEL_RE.finditer(selector_text))
    return {attrs["id"] for attrs in elements if attrs.get("id") and "retired-on" in attrs}


def copilot_tiers(cost_scale_text: str) -> list[str]:
    """The subscription tiers table's names for the plans that fund copilot."""
    return [
        str(t["tier"])
        for t in _parse_subscription_tiers(cost_scale_text)
        if METHOD_ID in t.get("surface_funded", [])
    ]


def plan_models(
    markdown: str, selector_text: str, tiers: list[str]
) -> dict[str, list[str] | None] | None:
    """For each copilot tier the table has a column for: the copilot method's
    live models that plan runs, or ``None`` when it runs all of them. A tier the
    table has no column for is left out, so its entry stays as it was. ``None``
    when the table names none of ``tiers``: nothing to write."""
    marks = plan_marks(markdown)
    keys = catalog_keys(selector_text)
    retired = retired_models(selector_text)
    surface = [m for m in method_models(selector_text) if m not in retired]
    found: dict[str, list[str] | None] = {}
    for tier in tiers:
        column = marks.get(tier)
        if column is None:
            continue
        excluded = {
            keys[name_key(name)]
            for name, included in column.items()
            if not included and name_key(name) in keys
        }
        kept = [m for m in surface if m not in excluded]
        found[tier] = sorted(kept) if len(kept) < len(surface) else None
    return found or None


def merged_plan_models(
    current: dict[str, list[str]], found: dict[str, list[str] | None]
) -> dict[str, list[str]]:
    """``current`` with each found tier's entry replaced, or dropped when the
    tier runs every model; other tiers' entries are kept as they are."""
    out = {k: v for k, v in current.items() if k not in found}
    out.update({k: v for k, v in found.items() if v is not None})
    return dict(sorted(out.items()))


def render_plan_models(plans: dict[str, list[str]]) -> str:
    return json.dumps(plans, indent=2) + "\n"


def update_plan_file(path: Path, found: dict[str, list[str] | None] | None) -> bool:
    """Merge ``found`` into the plan lists in ``path``; whether its content
    changed. Leaves it untouched when there is nothing to write (``None``)."""
    if found is None:
        return False
    try:
        current = json.loads(path.read_text())
    except (OSError, ValueError):
        current = {}
    if not isinstance(current, dict):
        current = {}
    text = render_plan_models(merged_plan_models(current, found))
    if path.exists() and path.read_text() == text:
        return False
    path.write_text(text)
    return True


def write_plan_models(path: Path, markdown: str, selector_text: str, cost_scale_text: str) -> bool:
    """Rewrite ``path`` from the per-plan table; whether its content changed.
    Leaves it untouched when the table names no copilot tier."""
    return update_plan_file(
        path, plan_models(markdown, selector_text, copilot_tiers(cost_scale_text))
    )


def fetch_text(url: str = PRICING_URL) -> str:
    import requests

    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT},
        timeout=FETCH_TIMEOUT,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print the catalog ids GitHub Copilot offers.")
    parser.add_argument(
        "--input", type=Path, default=None, help="read the Markdown from a file (tests)"
    )
    parser.add_argument("--selector", type=Path, default=SELECTOR_PATH)
    parser.add_argument(
        "--plans",
        type=Path,
        default=None,
        metavar="FILE",
        help="instead, rewrite FILE (update/plan-models.json) from the per-plan table",
    )
    parser.add_argument("--cost-scale", type=Path, default=COST_SCALE_PATH)
    args = parser.parse_args(argv)
    if args.plans is not None:
        return _main_plans(args)
    try:
        markdown = args.input.read_text() if args.input else fetch_text()
        selector_text = args.selector.read_text()
    except Exception as exc:  # noqa: BLE001 - fail-open: never stop the refresh
        print(f"extract_copilot_models: fetch/read failed ({exc!r}); skipping", file=sys.stderr)
        return 0
    ids = copilot_ids(markdown, selector_text)
    for model_id in ids:
        print(model_id)
    print(f"extract_copilot_models: {len(ids)} catalogued model(s) on Copilot", file=sys.stderr)
    return 0


def _main_plans(args: argparse.Namespace) -> int:
    try:
        markdown = args.input.read_text() if args.input else fetch_text(PLANS_URL)
        selector_text = args.selector.read_text()
        cost_scale_text = args.cost_scale.read_text()
        changed = write_plan_models(args.plans, markdown, selector_text, cost_scale_text)
    except Exception as exc:  # noqa: BLE001 - fail-safe: keep the last file
        print(
            f"extract_copilot_models: plan table failed ({exc!r}); keeping {args.plans}",
            file=sys.stderr,
        )
        return 0
    state = "updated" if changed else "unchanged"
    print(f"extract_copilot_models: {args.plans} {state}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
