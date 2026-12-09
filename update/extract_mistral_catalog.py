"""Deterministically extract Mistral's catalog (pricing) facts from Mistral's
models page.

``docs.mistral.ai/models`` is rendered from one structured record per model,
which the page ships as React Server Components data: the strings passed to
``self.__next_f.push([1, "..."])``. Each record carries the model's display
name, its API ids, its status (``ga``, ``publicPreview``, ``deprecated``,
``retired``), its catalog group, its input and output kinds, a ``third-party``
tag on models other makers built (GLM, DeepSeek), and a ``pricing`` list of
USD prices per direction and unit. This reads those records, not the rendered
text, so a restyled card changes nothing.

Until 2026-12 this script only checked that the snapshot's model names still
appeared on mistral.ai/pricing, a JavaScript page, and the prices were kept by
hand: Mistral Small 4 rose from $0.10/$0.30 to $0.15/$0.60 and the catalog
never knew. Now it writes ``update/catalog-mistral.json`` like every other
price reader:

- ``models``: every catalog model on the selector's ``mistral-api`` method,
  retired ones included, that the page prices per million tokens. A record
  maps by its display name, then by any of its API ids (update/discovery.py
  ``_variants``), so a model the discovery lane added is priced on every later
  run. The federation overlay (update/merge_catalog.py) then forces these
  prices into the selector.
- ``unexpected_slugs`` and ``discovered``: each of Mistral's own models that is
  generally available, not deprecated, writes text, sits in a text group
  (generalist, code, other specialist), is priced per million tokens and maps
  to no catalog model, named and priced for the discovery lane. A name the
  lifecycle rules would refuse ("Ministral 3 (8B)") reads as the same words
  without the brackets.
- ``missing_mapped_models``: models on the method the page no longer prices.

Never guesses: two copies of one record that disagree, a page with no model
data, or a page that prices none of the catalog's Mistral models stops the
read (exit 4), and the workflow keeps the committed snapshot and reports the
failure.

Exit codes: 0 ok, 3 fetch/read failure, 4 extraction failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

UPDATE_DIR = Path(__file__).resolve().parent
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

from discovery import _variants, carried_id, carried_ids  # noqa: E402
from lifecycle_rules import valid_id, valid_name  # noqa: E402
from selector_re import ATTR_RE, METHOD_RE, MODEL_RE  # noqa: E402

DEFAULT_OUTPUT = UPDATE_DIR / "catalog-mistral.json"
CACHE_SNAPSHOT_PATH = UPDATE_DIR / ".cache" / "catalog-mistral.json"
SELECTOR_PATH = UPDATE_DIR.parent / "docs" / "model-selector.txt"

DOCS_URL = "https://docs.mistral.ai/models"
PROVIDER = "mistral"
JURISDICTION = "eu"
METHOD_ID = "mistral-api"

USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"
FETCH_TIMEOUT = 30

# The catalog groups that hold general text models. OCR, audio, embedding,
# moderation and time-series models are not what the catalog rates.
TEXT_GROUPS = frozenset({"generalist", "code", "other-specialist"})
PRICE_UNIT = "/m tokens"
# Labs models are experimental and time-limited (docs.mistral.ai/inference/labs).
LABS_PREFIX = "labs-"

_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_RECORD_RE = re.compile(r'\{"id":\d+,"slug":"')
_UNNAMED_RE = re.compile(r"[^A-Za-z0-9 .\-]+")


class ExtractError(RuntimeError):
    """The models page no longer matches the structure this parser expects."""


@dataclass(frozen=True)
class PageModel:
    """One model record on the page, reduced to the fields this reader uses."""

    name: str
    ids: tuple[str, ...]
    status: str
    group: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    third_party: bool
    deprecated: bool
    input_price: float | None
    output_price: float | None
    cache_read: float | None

    @property
    def priced(self) -> bool:
        return self.input_price is not None and self.output_price is not None

    @property
    def label(self) -> str:
        """The name the snapshot uses: the display name in the lifecycle rules'
        characters, else the model's first dated API id."""
        name = " ".join(_UNNAMED_RE.sub(" ", self.name).split())
        if valid_name(name):
            return name
        for mid in self.ids:
            if valid_id(mid) and not mid.endswith("-latest"):
                return mid
        return name


def fetch_text(url: str) -> str:
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=FETCH_TIMEOUT,
        allow_redirects=True,
    )
    response.raise_for_status()
    return response.text


def page_data(html: str) -> str:
    """The page's server-rendered data: every pushed string, decoded and joined
    (one record may span two pushes)."""
    chunks = [json.loads(m.group(1)) for m in _PUSH_RE.finditer(html)]
    if not chunks:
        raise ExtractError("no server-rendered model data on the page (restructure?)")
    return "".join(chunks)


def _price(row: dict[str, Any]) -> float | None:
    value = row.get("priceUsd")
    unit = str(row.get("unit") or "").strip().lower()
    if unit != PRICE_UNIT or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 else None


def _strings(value: Any) -> tuple[str, ...]:
    return tuple(str(v) for v in value) if isinstance(value, list) else ()


def _page_model(record: dict[str, Any]) -> PageModel:
    prices: dict[str, float] = {}
    for row in record.get("pricing") or []:
        if isinstance(row, dict) and (price := _price(row)) is not None:
            prices.setdefault(str(row.get("direction")), price)
    status = str(record.get("status") or "")
    return PageModel(
        name=str(record["name"]).strip(),
        ids=_strings(record.get("modelIds")),
        status=status,
        group=str(record.get("catalogGroup") or ""),
        inputs=_strings(record.get("inputs")),
        outputs=_strings(record.get("outputs")),
        third_party="third-party" in _strings(record.get("tags")),
        deprecated=bool(record.get("deprecatedAt") or record.get("retiredAt"))
        or status in {"deprecated", "retired"},
        input_price=prices.get("input"),
        output_price=prices.get("output"),
        cache_read=prices.get("inputCached"),
    )


def page_models(html: str) -> list[PageModel]:
    """Every priced-or-not model record the page carries, once each. The page
    repeats a record wherever it shows the model; two copies that disagree
    stop the read."""
    data = page_data(html)
    decoder = json.JSONDecoder()
    found: dict[str, PageModel] = {}
    for match in _RECORD_RE.finditer(data):
        try:
            record, _ = decoder.raw_decode(data, match.start())
        except ValueError:
            continue
        # A nested copy (a "replacedBy" link) carries no pricing list.
        if not isinstance(record, dict) or not isinstance(record.get("name"), str):
            continue
        if "pricing" not in record:
            continue
        model = _page_model(record)
        key = str(record.get("slug"))
        if found.setdefault(key, model) != model:
            raise ExtractError(f"the page describes {model.name!r} two ways")
    if not found:
        raise ExtractError("no model records in the page data (restructure?)")
    return list(found.values())


def method_models(selector_text: str) -> dict[str, str]:
    """Each model on the selector's ``mistral-api`` method, retired ones too:
    every spelling of its id and name -> its id."""
    supports: list[str] = []
    for m in METHOD_RE.finditer(selector_text):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        if attrs.get("id") == METHOD_ID:
            supports = [x.strip() for x in attrs.get("supports-models", "").split(",") if x.strip()]
            break
    names: dict[str, str] = {}
    for m in MODEL_RE.finditer(selector_text):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        if attrs.get("id") in supports:
            names[attrs["id"]] = attrs.get("name", "")
    keys: dict[str, str] = {}
    for mid in supports:
        for key in sorted(_variants(mid) | _variants(names.get(mid, "") or mid)):
            keys.setdefault(key, mid)
    return keys


def _match(model: PageModel, keys: dict[str, str]) -> tuple[str, bool] | None:
    """The catalog model a record names, and whether its display name did."""
    for key in sorted(_variants(model.name)):
        if key in keys:
            return keys[key], True
    for api_id in model.ids:
        for key in sorted(_variants(api_id)):
            if key in keys:
                return keys[key], False
    return None


def _flagged(model: PageModel) -> bool:
    """A model of Mistral's own that the catalog could carry."""
    return (
        model.priced
        and model.status == "ga"
        and not model.deprecated
        and "text" in model.outputs
        and model.group in TEXT_GROUPS
        and bool(model.ids)
        and not all(mid.startswith(LABS_PREFIX) for mid in model.ids)
    )


def canonical_facts(models: list[dict[str, object]]) -> str:
    return json.dumps(
        {"provider": PROVIDER, "jurisdiction": JURISDICTION, "models": models},
        sort_keys=True,
        ensure_ascii=False,
    )


def build_snapshot(
    html: str,
    *,
    source_url: str,
    selector_text: str,
    carried: dict[str, str] | None = None,
) -> dict[str, object]:
    keys = method_models(selector_text)
    own = [m for m in page_models(html) if not m.third_party]

    matched: dict[str, list[tuple[bool, PageModel]]] = {}
    unmatched: list[PageModel] = []
    for model in own:
        hit = _match(model, keys) if model.priced else None
        if hit is None:
            unmatched.append(model)
        else:
            matched.setdefault(hit[0], []).append((hit[1], model))

    models: list[dict[str, object]] = []
    for mid in sorted(matched):
        rows = matched[mid]
        best = [m for by_name, m in rows if by_name] or [m for _, m in rows]
        prices = {(m.input_price, m.output_price, m.cache_read) for m in best}
        if len(prices) != 1:
            raise ExtractError(f"{mid}: the page prices it more than one way: {sorted(prices)}")
        model = best[0]
        models.append(
            {
                "id": mid,
                "slug": model.label,
                "name": model.label,
                "input_price_per_1m": model.input_price,
                "output_price_per_1m": model.output_price,
                "cache_read_per_1m": model.cache_read,
                "multimodal": "image" in model.inputs,
            }
        )
    if not models:
        raise ExtractError("the page prices none of the catalog's Mistral models (restructure?)")

    flagged = {
        m.label: m
        for m in unmatched
        if _flagged(m)
        and carried_id(m.name, carried or {}) is None
        and carried_id(m.label, carried or {}) is None
    }
    unexpected = sorted(flagged)
    if unexpected:
        print(
            "extract_mistral_catalog: DISCOVERY — the models page prices model(s) the "
            f"catalog does not carry: {unexpected}. They are reported in unexpected_slugs "
            "for the discovery lane to add or decline.",
            file=sys.stderr,
        )
    method_ids = set(keys.values())
    missing = sorted(method_ids - set(matched))
    if missing:
        print(
            f"extract_mistral_catalog: NOTE model(s) on the {METHOD_ID} method the page no "
            f"longer prices (delisted or renamed?): {missing}",
            file=sys.stderr,
        )

    facts = canonical_facts(models)
    return {
        "_comment": (
            "Mistral catalog (pricing) facts from docs.mistral.ai/models, read from each "
            "model's structured record by update/extract_mistral_catalog.py. Do not "
            "hand-edit. Consumed offline by update/merge_catalog.py and "
            "update/validate_catalog_conformance.py."
        ),
        "source_url": source_url,
        "provider": PROVIDER,
        "jurisdiction": JURISDICTION,
        # whole-element: Mistral is not on Cursor's pricing page, so the cron's
        # Opus rewrite drops it; the federation overlay re-adds the full
        # <model> element from the committed selector.
        "overlay_mode": "whole-element",
        "models": models,
        "slug_to_id": {str(m["slug"]): str(m["id"]) for m in models},
        "unexpected_slugs": unexpected,
        "discovered": [
            {
                "slug": label,
                "input_price_per_1m": flagged[label].input_price,
                "output_price_per_1m": flagged[label].output_price,
            }
            for label in unexpected
        ],
        "missing_mapped_models": missing,
        "section_sha256": hashlib.sha256(facts.encode("utf-8")).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract Mistral model + pricing facts from Mistral's models page."
    )
    parser.add_argument("--url", default=DOCS_URL, help="models page to fetch")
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
    parser.add_argument("--selector", type=Path, default=SELECTOR_PATH)
    args = parser.parse_args()

    try:
        html = args.input.read_text() if args.input else fetch_text(args.url)
    except Exception as exc:
        print(f"extract_mistral_catalog: fetch/read failed: {exc!r}", file=sys.stderr)
        return 3

    try:
        snapshot = build_snapshot(
            html,
            source_url=args.url,
            selector_text=args.selector.read_text(),
            carried=carried_ids(),
        )
    except ExtractError as exc:
        print(f"extract_mistral_catalog: extraction failed: {exc}", file=sys.stderr)
        return 4

    payload = json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(payload)
    if args.output.resolve() != CACHE_SNAPSHOT_PATH.resolve():
        CACHE_SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_SNAPSHOT_PATH.write_text(payload)

    models = snapshot["models"]
    summary = ", ".join(str(m["id"]) for m in models) if isinstance(models, list) else str(models)
    print(f"extract_mistral_catalog: wrote {args.output} ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
