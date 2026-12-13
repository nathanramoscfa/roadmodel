"""GitHub Copilot's access list is synced from GitHub's own pricing page.

Copilot bills its paid plans by the token (AI credits) since 2026-06-01 and
prices every model it runs on "Models and pricing for GitHub Copilot".
update/extract_copilot_models.py maps those tables onto catalog ids, the
catalog cron adds them to the copilot method (merge_catalog.py --sync-method),
and update/check_sources.py signs the list so a model GitHub adds starts a
refresh.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import extract_copilot_models as cp  # noqa: E402
import merge_catalog  # noqa: E402

PAGE = """# Models and pricing for GitHub Copilot

## How model pricing works

| Model | Note |
| ----- | ---- |
| Claude Opus 4.8 | Not a pricing table |

## Pricing tables

### OpenAI

| Model         | Release status | Category | Tier         | Input | Output |
| ------------- | -------------- | -------- | ------------ | ----: | -----: |
|               |                |          |              |       |        |
| GPT-6.2 Sol   | GA             | Powerful | Default      | $2.00 | $10.00 |
|               |                |          |              |       |        |
| GPT-6.2 Sol   | GA             | Powerful | Long context | $4.00 | $15.00 |

### Anthropic

| Model             | Release status | Category | Input | Output |
| ----------------- | -------------- | -------- | ----: | -----: |
| Claude Opus 5.5   | GA             | Powerful | $4.00 | $20.00 |
| Claude Sonnet 4.6 | GA             | Versatile | $3.00 | $15.00 |

### Google

| Model                                 | Release status | Input | Output |
| ------------------------------------- | -------------- | ----: | -----: |
| Gemini 3.8 Flash[^gemini-flash-promo] | GA             | $0.75 | $3.75  |

### Fine-tuned (GitHub)

| Model | Release status | Input | Output |
| ----- | -------------- | ----: | -----: |
|       |                |       |        |

### Microsoft

| Model      | Release status | Input | Output |
| ---------- | -------------- | ----: | -----: |
| MAI Code 2 | GA             | $0.50 | $2.50  |

### Image generation models

| Model               | Release status | Text input |
| ------------------- | -------------- | ---------: |
| GPT Image 2.5 Flare | Public preview | $5.00      |

## Model multipliers for annual Copilot Pro and Copilot Pro+ subscribers

| Model         | Multiplier |
| ------------- | ---------- |
| Grok 4.7      | 1          |
"""


def _model(mid: str, name: str, extra: str = "") -> str:
    return f'<model id="{mid}" name="{name}" input-price-per-1m="$1.00"{extra}/>'


SELECTOR = (
    "<model-options>\n"
    + "\n".join(
        [
            _model("gpt-6.2-sol", "GPT-6.2 Sol"),
            _model("claude-opus-5-5", "Opus 5.5"),
            _model("sonnet-4.6", "Sonnet 4.6", ' retired-on="2026-11-06"'),
            _model("gemini-3.8-flash", "Gemini 3.8 Flash"),
            _model("grok-4.7", "Grok 4.7"),
        ]
    )
    + "\n</model-options>\n<access-methods>\n"
    '<method id="copilot" name="GitHub Copilot" supports-models="claude-opus-5-5"/>\n'
    "</access-methods>\n"
)


def test_only_the_pricing_tables_are_read() -> None:
    names = cp.listed_names(PAGE)
    assert names == [
        "GPT-6.2 Sol",  # priced on two rows, listed once
        "Claude Opus 5.5",
        "Claude Sonnet 4.6",
        "Gemini 3.8 Flash",  # the footnote marker dropped
        "MAI Code 2",
    ]
    assert "GPT Image 2.5 Flare" not in names  # the image-generation table
    assert "Grok 4.7" not in names  # the legacy multiplier table
    assert "Claude Opus 4.8" not in names  # a table before the pricing section


def test_copilot_rows_map_to_live_catalog_ids_in_page_order() -> None:
    # "Claude Opus 5.5" is the catalog's "Opus 5.5"; a retired model (Sonnet
    # 4.6) and an uncatalogued one (MAI Code 2) are skipped.
    assert cp.copilot_ids(PAGE, SELECTOR) == ["gpt-6.2-sol", "claude-opus-5-5", "gemini-3.8-flash"]


def test_a_page_without_the_pricing_section_lists_nothing() -> None:
    assert cp.listed_names(PAGE.replace("## Pricing tables", "## Prices")) == []


def test_the_sync_adds_only_what_copilot_newly_lists() -> None:
    text, added = merge_catalog.ensure_supported(
        SELECTOR, "copilot", cp.copilot_ids(PAGE, SELECTOR)
    )
    assert added == ["gpt-6.2-sol", "gemini-3.8-flash"]
    assert 'supports-models="gpt-6.2-sol,gemini-3.8-flash,claude-opus-5-5"' in text


def test_the_extractor_fails_open_and_reads_a_local_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page, selector = tmp_path / "page.md", tmp_path / "selector.txt"
    page.write_text(PAGE)
    selector.write_text(SELECTOR)
    assert cp.main(["--input", str(page), "--selector", str(selector)]) == 0
    assert capsys.readouterr().out.split() == cp.copilot_ids(PAGE, SELECTOR)
    assert cp.main(["--input", str(tmp_path / "missing.md"), "--selector", str(selector)]) == 0
    assert capsys.readouterr().out == ""


def test_the_source_is_githubs_article_markdown() -> None:
    assert cp.PRICING_URL.startswith("https://docs.github.com/api/article/body?pathname=")
    assert cp.PRICING_URL.endswith("/copilot/reference/copilot-billing/models-and-pricing")


def test_the_catalog_cron_reads_signs_and_syncs_copilot() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    assert 'python update/extract_copilot_models.py > "$RUNNER_TEMP/copilot-ids.txt"' in wf
    assert '--copilot-ids "$RUNNER_TEMP/copilot-ids.txt"' in wf
    assert 'copilot_ids="$(python update/extract_copilot_models.py | paste -sd, - || true)"' in wf
    assert 'python update/merge_catalog.py --sync-method copilot --ids "${copilot_ids}"' in wf
    # Read before the source gate; synced after this run's admissions and
    # before the lifecycle rule.
    assert wf.index("copilot-ids.txt") < wf.index("python update/check_sources.py")
    assert wf.index("python update/dispose_discoveries.py --write") < wf.index(
        "--sync-method copilot"
    )
    assert wf.index("--sync-method copilot") < wf.index("python update/supersede.py --write")


def test_the_live_catalog_carries_the_copilot_surface() -> None:
    catalog = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text())
    methods = {m["id"]: m for m in catalog["access_methods"]}
    copilot = methods["copilot"]
    assert copilot["provider"] == "github"
    assert copilot["billing"] == "subscription-pool"
    assert copilot["exposes_thinking"] == "yes"
    assert copilot["exposes_max_mode"] == "no"
    assert copilot["supports_models"], "the copilot method lists no model"
    live = {m["id"] for m in catalog["models"]}
    assert set(copilot["supports_models"]) <= live
    tiers = [t for t in catalog["subscription_tiers"] if "copilot" in t["surface_funded"]]
    assert tiers, "no subscription tier funds copilot"
    assert all(t["provider"] == "GitHub" for t in tiers)
