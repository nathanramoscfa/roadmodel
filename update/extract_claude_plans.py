"""Write which Claude plans include the Fable models into update/plan-models.json.

Claude Pro funds the same surfaces as Max and Ultra (Claude Code and the Claude
apps), but Fable is not in its usage limits: every Fable request there bills
usage credits at list price. Anthropic's "Claude Fable models on your plan"
article says so per plan, in one bullet each under "How Fable models work on
each plan", and serves its Markdown source at the article's ``.md`` address
(``PLANS_URL``), so the reader matches Markdown, not rendered HTML.

A plan whose bullet says Fable models "aren't included" gets an entry in FILE
(``--plans FILE``): the live models of the surfaces it funds, less the Fable
family. A plan whose bullet says they "are included" gets none, so a plan
Anthropic widens is widened here. ``build_catalog.py`` publishes each entry as
that tier's ``models_included``, and funding skips the plan for a model it
leaves out. The list is what is left after the exclusion, so a new Opus, Sonnet
or Haiku joins it in the refresh that admits the model.

Fail-safe: a page that cannot be read, or whose bullets say neither, leaves
FILE unchanged. Entries for other vendors' plans are kept as they are.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

UPDATE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(UPDATE_DIR))

from build_catalog import _parse_subscription_tiers  # noqa: E402
from extract_copilot_models import (  # noqa: E402
    COST_SCALE_PATH,
    SELECTOR_PATH,
    fetch_text,
    method_models,
    retired_models,
    update_plan_file,
)

PLANS_URL = "https://support.claude.com/en/articles/15424964-claude-fable-models-on-your-plan.md"
# Each Claude tier, as the subscription tiers table names it, and the word the
# article uses for it. The table keeps the names the plans had before
# 2026-10-30: Max is the $100 plan and Ultra the $200 one.
TIER_WORDS = {
    "Claude Pro": "Pro",
    "claude.ai Max ($100)": "Max",
    "claude.ai Max ($200)": "Ultra",
}
FAMILY_PREFIX = "claude-fable-"

_SECTION = "## How Fable models work on each plan"
# "- **Pro plans and standard seats on Team plans:** Fable models aren't ..."
_BULLET_RE = re.compile(r"^[-*]\s+\*\*(?P<plans>[^*]+?):?\s*\*\*:?\s*(?P<text>.+)$", re.MULTILINE)
_EXCLUDED_RE = re.compile(r"^Fable models (?:aren['\u2019]t|are not) included in your plan\b")
_INCLUDED_RE = re.compile(r"^Fable models are included\b")


def fable_marks(markdown: str) -> dict[str, bool]:
    """Each tier the article's per-plan bullets decide -> whether its usage
    limits include Fable. Team and Enterprise seats are not in the tiers table,
    so their part of a bullet is ignored. A tier two bullets disagree on is
    left out."""
    start = markdown.find(_SECTION)
    if start == -1:
        return {}
    rest = markdown[start + len(_SECTION) :]
    end = re.search(r"^## ", rest, re.MULTILINE)
    marks: dict[str, set[bool]] = {}
    for bullet in _BULLET_RE.finditer(rest[: end.start()] if end else rest):
        text = bullet.group("text")
        if _EXCLUDED_RE.match(text):
            included = False
        elif _INCLUDED_RE.match(text):
            included = True
        else:
            continue
        for tier, word in TIER_WORDS.items():
            if re.search(rf"\b{word}\b", bullet.group("plans")):
                marks.setdefault(tier, set()).add(included)
    return {tier: seen.pop() for tier, seen in marks.items() if len(seen) == 1}


def plan_models(
    markdown: str, selector_text: str, cost_scale_text: str
) -> dict[str, list[str] | None] | None:
    """For each Claude tier the article decides: the live models it runs on the
    surfaces it funds, or ``None`` when it runs them all. ``None`` when the
    article decides no tier: nothing to write."""
    marks = fable_marks(markdown)
    retired = retired_models(selector_text)
    found: dict[str, list[str] | None] = {}
    for tier in _parse_subscription_tiers(cost_scale_text):
        included = marks.get(str(tier["tier"]))
        if included is None:
            continue
        surface = {
            m
            for method_id in tier.get("surface_funded", [])
            for m in method_models(selector_text, method_id)
            if m not in retired
        }
        kept = sorted(m for m in surface if included or not m.startswith(FAMILY_PREFIX))
        if not kept:
            continue
        found[str(tier["tier"])] = kept if len(kept) < len(surface) else None
    return found or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write the Claude plans' model lists into update/plan-models.json."
    )
    parser.add_argument(
        "--input", type=Path, default=None, help="read the Markdown from a file (tests)"
    )
    parser.add_argument("--selector", type=Path, default=SELECTOR_PATH)
    parser.add_argument("--cost-scale", type=Path, default=COST_SCALE_PATH)
    parser.add_argument("--plans", type=Path, required=True, metavar="FILE")
    args = parser.parse_args(argv)
    try:
        markdown = args.input.read_text() if args.input else fetch_text(PLANS_URL)
        found = plan_models(markdown, args.selector.read_text(), args.cost_scale.read_text())
        changed = update_plan_file(args.plans, found)
    except Exception as exc:  # noqa: BLE001 - fail-safe: keep the last file
        print(f"extract_claude_plans: failed ({exc!r}); keeping {args.plans}", file=sys.stderr)
        return 0
    if found is None:
        print(f"extract_claude_plans: no plan read; keeping {args.plans}", file=sys.stderr)
    else:
        state = "updated" if changed else "unchanged"
        print(f"extract_claude_plans: {args.plans} {state}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
