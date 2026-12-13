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
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

UPDATE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(UPDATE_DIR))

from extract_cursor_models import catalog_keys, name_key  # noqa: E402

SELECTOR_PATH = UPDATE_DIR.parent / "docs" / "model-selector.txt"
PRICING_URL = (
    "https://docs.github.com/api/article/body"
    "?pathname=/en/copilot/reference/copilot-billing/models-and-pricing"
)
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
    args = parser.parse_args(argv)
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


if __name__ == "__main__":
    sys.exit(main())
