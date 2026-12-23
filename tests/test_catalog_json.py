# tests/test_catalog_json.py
"""Schema + cross-reference invariants on docs/catalog.json.

Catches: drift between the prose docs (`model-selector.txt`,
`model-tier-cost-scale.md`) and the machine-readable catalog the wheel
ships at `roadmodel/data/catalog.json`. The cron rebuilds the JSON every
Monday after the Opus prose refresh; these tests fail loudly if a future
prose change is committed without a fresh JSON, or if the generator drops
a field.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
SELECTOR_PATH = DOCS_DIR / "model-selector.txt"
COST_SCALE_PATH = DOCS_DIR / "model-tier-cost-scale.md"
CATALOG_PATH = DOCS_DIR / "catalog.json"
BUILD_SCRIPT = REPO_ROOT / "update" / "build_catalog.py"

EXPECTED_TOP_LEVEL_KEYS = {
    "schema_version",
    "output_contract_version",
    "generated_at_utc",
    "source_doc_sha256",
    "models",
    "access_methods",
    "max_mode_rules",
    "subscription_tiers",
}

_OPTIONS_RE = re.compile(r"<model-options>(.*?)</model-options>", re.DOTALL)
# Same element-body pattern the generator uses. The old `[^>]+?` copy here
# could not span a `>` either, so this module would have mis-counted the
# selector's own elements in exactly the case it is meant to police.
_ELEMENT_BODY = r'(?:[^"]|"(?:[^"\\]|\\.)*")*?'
_MODEL_RE = re.compile(rf"<model\s+({_ELEMENT_BODY})\s*/>", re.DOTALL)
_METHOD_RE = re.compile(rf"<method\s+({_ELEMENT_BODY})\s*/>", re.DOTALL)
_ACCESS_METHODS_RE = re.compile(r"<access-methods>(.*?)</access-methods>", re.DOTALL)
# Attribute values may embed backslash-escaped quotes; see
# test_claude_code_best_for_is_not_truncated for what a naive `[^"]*` costs.
_ATTR_RE = re.compile(r'([\w-]+)="((?:[^"\\]|\\.)*)"', re.DOTALL)
_ESCAPE_RE = re.compile(r"\\(.)", re.DOTALL)
_LEADING_DOLLAR_RE = re.compile(r"\$\s*(\d+(?:\.\d+)?)")
_CONTRACT_VERSION_RE = re.compile(r"OUTPUT CONTRACT VERSION:\s*(\d+)")


def _load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text())


def _attrs(blob: str) -> dict[str, str]:
    return {name: _ESCAPE_RE.sub(r"\1", value) for name, value in _ATTR_RE.findall(blob)}


def _raw_attr_value(element_text: str, attr: str) -> str:
    """Scan out one attribute value WITHOUT the shared regex.

    Deliberately hand-rolled: the truncation test must not lean on the same
    pattern the generator uses, or a regression in that pattern would break
    both sides in lockstep and the test would still pass.
    """
    start = element_text.index(f'{attr}="') + len(attr) + 2
    out: list[str] = []
    i = start
    while element_text[i] != '"':
        if element_text[i] == "\\":
            i += 1  # take the escaped character literally
        out.append(element_text[i])
        i += 1
    return "".join(out)


def _parse_selector_models() -> list[dict[str, str]]:
    text = SELECTOR_PATH.read_text()
    options_match = _OPTIONS_RE.search(text)
    assert options_match, "<model-options> not found"
    return [_attrs(m.group(1)) for m in _MODEL_RE.finditer(options_match.group(1))]


def _parse_selector_methods() -> list[dict[str, str]]:
    text = SELECTOR_PATH.read_text()
    access_match = _ACCESS_METHODS_RE.search(text)
    assert access_match, "<access-methods> not found"
    return [_attrs(m.group(1)) for m in _METHOD_RE.finditer(access_match.group(1))]


def _parse_subscription_section_rows() -> list[dict[str, str]]:
    text = COST_SCALE_PATH.read_text()
    start = text.find("## Subscription Tiers")
    assert start != -1, "Subscription Tiers section not found"
    section = text[start:]
    next_h2 = section.find("\n## ", 1)
    if next_h2 != -1:
        section = section[:next_h2]

    rows: list[dict[str, str]] = []
    in_table = False
    header: list[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and cells[0] == "Subscription" and "Coverage" in cells:
            header = cells
            in_table = True
            continue
        if not in_table:
            continue
        if cells and cells[0].startswith("---"):
            continue
        if len(cells) != len(header):
            continue
        rows.append(dict(zip(header, cells, strict=True)))
    return rows


def _norm_price(value: str | None) -> float | None:
    if not value:
        return None
    match = _LEADING_DOLLAR_RE.search(value)
    return float(match.group(1)) if match else None


# --- Schema ---


def test_schema_top_level_keys() -> None:
    catalog = _load_catalog()
    missing = EXPECTED_TOP_LEVEL_KEYS - set(catalog.keys())
    extra = set(catalog.keys()) - EXPECTED_TOP_LEVEL_KEYS
    assert not missing, f"catalog.json missing top-level keys: {missing}"
    assert not extra, f"catalog.json has unexpected top-level keys: {extra}"
    # 3 since the method elements gained `exposes_orchestration` and the
    # document gained `output_contract_version` (output-contract v2); 4 since
    # a method gained `effort_levels` / `effort_levels_by_model`.
    assert catalog["schema_version"] == "5"
    assert isinstance(catalog["output_contract_version"], int)
    assert isinstance(catalog["models"], list) and catalog["models"]
    assert isinstance(catalog["access_methods"], list) and catalog["access_methods"]
    assert isinstance(catalog["subscription_tiers"], list)
    assert isinstance(catalog["max_mode_rules"], dict)
    sdoc = catalog["source_doc_sha256"]
    assert set(sdoc.keys()) == {"model-selector.txt", "model-tier-cost-scale.md"}


# --- Models: bidirectional cross-reference ---


def _retired_ids() -> set[str]:
    """Models update/supersede.py retired: they stay in the selector as a record
    and leave catalog.json on purpose."""
    return {m["id"] for m in _parse_selector_models() if m.get("retired-on")}


def test_every_model_in_selector_is_in_json() -> None:
    selector_ids = {m["id"] for m in _parse_selector_models()} - _retired_ids()
    json_ids = {m["id"] for m in _load_catalog()["models"]}
    missing = selector_ids - json_ids
    assert not missing, (
        f"Selector models missing from catalog.json: {sorted(missing)}. "
        "Regenerate with `python update/build_catalog.py`."
    )


def test_every_json_model_is_in_selector() -> None:
    selector_ids = {m["id"] for m in _parse_selector_models()}
    json_ids = {m["id"] for m in _load_catalog()["models"]}
    stale = json_ids - selector_ids
    assert not stale, (
        f"catalog.json contains models absent from <model-options>: "
        f"{sorted(stale)}. Regenerate with `python update/build_catalog.py`."
    )


def test_prices_round_trip() -> None:
    selector_by_id = {m["id"]: m for m in _parse_selector_models()}
    mismatches: list[str] = []
    for model in _load_catalog()["models"]:
        sel = selector_by_id[model["id"]]
        sel_in = _norm_price(sel.get("input-price-per-1m"))
        sel_out = _norm_price(sel.get("output-price-per-1m"))
        if sel_in != model["input_price_per_1m"]:
            mismatches.append(
                f"{model['id']} input: selector={sel_in} catalog={model['input_price_per_1m']}"
            )
        if sel_out != model["output_price_per_1m"]:
            mismatches.append(
                f"{model['id']} output: selector={sel_out} catalog={model['output_price_per_1m']}"
            )
    assert not mismatches, "Price mismatches:\n  " + "\n  ".join(mismatches)


# --- Access methods round-trip ---


def test_access_methods_round_trip() -> None:
    selector_methods = {m["id"]: m for m in _parse_selector_methods()}
    json_methods = {m["id"]: m for m in _load_catalog()["access_methods"]}
    assert set(selector_methods.keys()) == set(json_methods.keys()), (
        "Access-method id sets differ:\n  selector="
        f"{sorted(selector_methods)}\n  catalog={sorted(json_methods)}"
    )
    mismatches: list[str] = []
    retired = _retired_ids()
    for mid, sel in selector_methods.items():
        cat = json_methods[mid]
        sel_supports = sorted(
            s.strip()
            for s in sel.get("supports-models", "").split(",")
            if s.strip() and s.strip() not in retired
        )
        if sel_supports != cat["supports_models"]:
            mismatches.append(
                f"{mid} supports-models: selector={sel_supports} catalog={cat['supports_models']}"
            )
        for sel_attr, cat_key, default in (
            ("provider", "provider", ""),
            # provider-jurisdiction and exposes-orchestration drive real
            # behaviour (jurisdiction filtering; whether a block may emit an
            # ORCHESTRATION line at all), so they are round-tripped too — the
            # generator silently dropped exposes-orchestration until 2026-08.
            ("provider-jurisdiction", "provider_jurisdiction", "unknown"),
            ("billing", "billing", ""),
            ("requires", "requires", ""),
            ("exposes-max-mode", "exposes_max_mode", ""),
            ("exposes-thinking", "exposes_thinking", ""),
            ("exposes-orchestration", "exposes_orchestration", ""),
            ("best-for", "best_for", ""),
        ):
            if sel.get(sel_attr, default) != cat[cat_key]:
                mismatches.append(
                    f"{mid} {sel_attr}: selector="
                    f"{sel.get(sel_attr, default)!r} catalog={cat[cat_key]!r}"
                )
    assert not mismatches, "Access-method mismatches:\n  " + "\n  ".join(mismatches)


def test_every_method_declares_orchestration_exposure() -> None:
    """`exposes_orchestration` must be present and yes/no on every method.

    Output-contract v2 emits the ORCHESTRATION line iff this is "yes"; an
    empty value would read as "no" and silently strip the line from the one
    platform (Claude Code) that has the dial.
    """
    bad = [
        f"{m['id']}={m.get('exposes_orchestration')!r}"
        for m in _load_catalog()["access_methods"]
        if m.get("exposes_orchestration") not in {"yes", "no"}
    ]
    assert not bad, "access_methods with a bad exposes_orchestration: " + ", ".join(bad)


def test_claude_code_best_for_is_not_truncated() -> None:
    r"""The claude-code best-for embeds escaped quotes (`\"ultracode\": true`).

    A `"([^"]*)"` attribute regex stops at that first inner quote, so the
    shipped JSON carried ~1147 of 3120 characters ending on a dangling
    backslash — dropping the whole Ultracode / `/effort` dial description that
    downstream consumers read. Compare against a hand-scanned ground truth.
    """
    selector = SELECTOR_PATH.read_text()
    start = selector.index('<method id="claude-code"')
    element = selector[start : selector.index("/>", start)]
    expected = _raw_attr_value(element, "best-for")

    catalog_methods = {m["id"]: m for m in _load_catalog()["access_methods"]}
    actual = catalog_methods["claude-code"]["best_for"]

    assert actual == expected, (
        f"claude-code best_for is truncated: catalog={len(actual)} chars, "
        f"selector={len(expected)} chars. Regenerate with "
        "`python update/build_catalog.py`."
    )
    assert "ultracode" in actual, "Ultracode / /effort material missing from best_for"
    assert '"ultracode": true' in actual, "escaped quotes were not unescaped in the JSON value"
    assert not actual.endswith("\\"), "best_for ends on a dangling escape (truncated mid-token)"


def test_output_contract_version_matches_selector() -> None:
    """The catalog's `output_contract_version` mirrors the selector's own
    `OUTPUT CONTRACT VERSION: N` declaration in <output-format>. Parsers use
    it to decide whether a block may omit MAX MODE / carry a split
    EFFORT+THINKING pair, so a stale value silently mis-reads live output.
    """
    text = SELECTOR_PATH.read_text()
    declared = _CONTRACT_VERSION_RE.search(text)
    assert declared, "<output-format> does not declare 'OUTPUT CONTRACT VERSION: N'"
    assert _load_catalog()["output_contract_version"] == int(declared.group(1)), (
        "catalog.json output_contract_version is stale. Regenerate with "
        "`python update/build_catalog.py`."
    )


# --- Subscription tiers round-trip ---


def test_subscription_tiers_match_tier_cost_scale() -> None:
    rows = _parse_subscription_section_rows()
    catalog_tiers = _load_catalog()["subscription_tiers"]
    assert rows, "No subscription rows parsed from model-tier-cost-scale.md"
    assert len(rows) == len(catalog_tiers), (
        f"Subscription row count mismatch: cost-scale={len(rows)} catalog={len(catalog_tiers)}"
    )
    catalog_by_key = {(t["provider"], t["tier"]): t for t in catalog_tiers}
    mismatches: list[str] = []
    for row in rows:
        key = (row["Provider"], row["Subscription"])
        if key not in catalog_by_key:
            mismatches.append(f"Missing in catalog: {key}")
            continue
        cat = catalog_by_key[key]
        monthly_raw = row.get("Monthly", "").lstrip("$").replace(",", "").strip()
        try:
            expected_monthly: float | None = float(monthly_raw)
        except ValueError:
            expected_monthly = None
        if cat["monthly_usd"] != expected_monthly:
            mismatches.append(
                f"{key} monthly: cost-scale={expected_monthly} catalog={cat['monthly_usd']}"
            )
        # Annual is OPTIONAL + editorial: "—" / blank round-trips to a
        # null annual_usd; a "$N" cell to that float (Phase 4.7 T2).
        annual_raw = row.get("Annual", "").lstrip("$").replace(",", "").strip()
        try:
            expected_annual: float | None = float(annual_raw)
        except ValueError:
            expected_annual = None
        if cat.get("annual_usd") != expected_annual:
            mismatches.append(
                f"{key} annual: cost-scale={expected_annual} catalog={cat.get('annual_usd')}"
            )
        expected_surfaces = sorted(
            s.strip() for s in row.get("Access methods unlocked", "").split(",") if s.strip()
        )
        if cat["surface_funded"] != expected_surfaces:
            mismatches.append(
                f"{key} surfaces: cost-scale={expected_surfaces} catalog={cat['surface_funded']}"
            )
        if cat["notes"] != row.get("Coverage", ""):
            mismatches.append(f"{key} coverage text differs")
    assert not mismatches, "Subscription tier mismatches:\n  " + "\n  ".join(mismatches)


# --- Determinism ---


def test_build_catalog_is_deterministic(tmp_path: Path) -> None:
    """Two consecutive runs of build_catalog.py MUST emit byte-identical
    output. The cron's determinism guard depends on this; a regression
    here would also make the guard fail on every refresh.
    """
    work = tmp_path / "repo"
    work.mkdir()
    (work / "docs").mkdir()
    (work / "update").mkdir()
    shutil.copy2(SELECTOR_PATH, work / "docs" / "model-selector.txt")
    shutil.copy2(COST_SCALE_PATH, work / "docs" / "model-tier-cost-scale.md")
    shutil.copy2(BUILD_SCRIPT, work / "update" / "build_catalog.py")
    # build_catalog imports its element regexes from a sibling module, so the
    # isolated copy needs it too.
    shutil.copy2(BUILD_SCRIPT.parent / "selector_re.py", work / "update" / "selector_re.py")

    def run() -> bytes:
        subprocess.run(
            [sys.executable, "update/build_catalog.py"],
            cwd=str(work),
            check=True,
            capture_output=True,
        )
        return (work / "docs" / "catalog.json").read_bytes()

    first = run()
    second = run()
    assert first == second, "build_catalog.py is not deterministic"


# --- Element parsing: prose values must not be able to delete an entry ---


def _load_generator():  # type: ignore[no-untyped-def]
    sys.path.insert(0, str(REPO_ROOT / "update"))
    try:
        import importlib

        return importlib.reload(importlib.import_module("build_catalog"))
    finally:
        sys.path.pop(0)


def test_method_value_may_contain_angle_brackets() -> None:
    """A `>` in prose must not delete the element that carries it.

    The 2026-09-05 Claude Code refresh documented the command form
    `/advisor <model>` in the claude-code best-for. The element regex was
    `<method\\s+([^>]+?)\\s*/>`, which cannot span a `>`, so the whole
    <method> stopped matching and docs/catalog.json shipped WITHOUT the
    Claude Code platform — no error, just a missing entry the website and
    the recommender both read.
    """
    mod = _load_generator()
    selector = (
        "<access-methods>\n"
        '  <method id="a" name="A" provider="p" billing="b" requires="r" '
        'supports-models="m" exposes-max-mode="no" exposes-thinking="yes" '
        'exposes-orchestration="no" best-for="plain" />\n'
        '  <method id="claude-code" name="Claude Code" provider="anthropic" '
        'billing="subscription-or-key" requires="sub" supports-models="m" '
        'exposes-max-mode="no" exposes-thinking="yes" exposes-orchestration="yes" '
        'best-for="a text form of `/advisor` (`/advisor <model>`, `/advisor off`)" />\n'
        "</access-methods>\n"
    )
    methods = mod._parse_access_methods(selector)

    assert [m["id"] for m in methods] == ["a", "claude-code"]
    assert "<model>" in methods[1]["best_for"], "the prose itself must survive intact"


def test_parser_refuses_to_lose_an_element() -> None:
    """Losing an element is fatal, not quiet.

    Belt to the braces above: whatever future prose defeats the regex, the
    generator must refuse to emit a catalog missing an entry rather than
    silently shipping a shorter list.
    """
    mod = _load_generator()
    selector = (
        "<access-methods>\n"
        '  <method id="a" name="A" best-for="fine" />\n'
        '  <method id="broken" name="B" best-for="never closed\n'
        "</access-methods>\n"
    )
    with pytest.raises(ValueError, match="declares"):
        mod._parse_access_methods(selector)


def test_every_selector_consumer_survives_prose_angle_brackets() -> None:
    """One `>` in a pricing note must not quietly shrink anything.

    Cursor described GPT-5.6's "Fast mode ... for long context (>272k)" on
    2026-09-04. Five modules each carried their own `<model\\s+([^>]+?)\\s*/>`,
    so that single character dropped three models from docs/catalog.json, from
    the rendered model-selector.md, and from the availability sync — and made
    the federation overlay unable to locate them, silently ending price
    enforcement on them. This pins the shared matcher against that prose.
    """
    sys.path.insert(0, str(REPO_ROOT / "update"))
    try:
        import importlib

        selector_re = importlib.import_module("selector_re")
    finally:
        sys.path.pop(0)

    selector = (
        "<model-options>\n"
        '  <tier cost="high">\n'
        '      <model id="a" name="A" output-price-per-1m="$9.00"\n'
        '             pricing-notes="plain" />\n'
        '      <model id="gpt-5.6-sol" name="GPT-5.6 Sol" output-price-per-1m="$20.00"\n'
        '             pricing-notes="Fast mode is available for long context (>272k) at 2x" />\n'
        '      <model id="z" name="Z" output-price-per-1m="$1.00" pricing-notes="plain" />\n'
        "  </tier>\n"
        "</model-options>\n"
    )
    ids = [
        re.search(r'id="([^"]+)"', m.group(1)).group(1)  # type: ignore[union-attr]
        for m in selector_re.MODEL_RE.finditer(selector)
    ]
    assert ids == ["a", "gpt-5.6-sol", "z"], "a `>` in prose swallowed an element"

    # The overlay locates the affected element, and exactly that element.
    hit = selector_re.model_element_re("gpt-5.6-sol").search(selector)
    assert hit is not None, "the federation overlay cannot find the element"
    assert hit.group(0).count("<model") == 1, "matched across an element boundary"


# --- Effort dials: read only from the trackers' snapshots of each surface's docs ---


def _snapshot(name: str) -> dict:
    return json.loads((REPO_ROOT / "update" / name).read_text())


def _methods() -> dict[str, dict]:
    return {m["id"]: m for m in _load_catalog()["access_methods"]}


def test_effort_levels_come_from_the_tracker_snapshots() -> None:
    gen = _load_generator()
    methods = _methods()
    keys = {m["id"]: gen._model_keys(m) for m in _load_catalog()["models"]}
    for filename, method_ids, levels_key, per_model_key in gen.EFFORT_SOURCES:
        if not method_ids:
            continue
        snap = _snapshot(filename)
        levels = sorted(set(snap[levels_key]), key=gen.LEVEL_ORDER.index)
        for method_id in method_ids:
            method = methods[method_id]
            assert method["effort_levels"] == levels, method_id
            if per_model_key is None:
                assert "effort_levels_by_model" not in method
                continue
            by_model = method["effort_levels_by_model"]
            stated = {gen._name_key(name): lv for name, lv in snap[per_model_key].items()}
            for model_id, model_levels in by_model.items():
                assert model_id in method["supports_models"]
                # The docs' name for it, or the one its id spells.
                key = next(k for k in keys[model_id] if k in stated)
                assert model_levels == stated[key], model_id


def test_known_dials_read_as_their_docs_say() -> None:
    methods = _methods()
    assert methods["claude-code"]["effort_levels"] == ["low", "medium", "high", "xhigh", "max"]
    # DeepSeek's docs table reads high, max, low: the catalog stores lowest first.
    assert methods["deepseek-api"]["effort_levels"] == ["low", "high", "max"]
    assert methods["codex-cli"]["effort_levels"] == methods["codex-api"]["effort_levels"]
    assert methods["google-api"]["effort_levels_by_model"]["gemini-3.8-flash"] == [
        "low",
        "medium",
        "high",
    ]


def test_a_method_no_snapshot_documents_has_no_effort_levels() -> None:
    gen = _load_generator()
    documented = {mid for _f, ids, _l, _p in gen.EFFORT_SOURCES for mid in ids}
    for method_id, method in _methods().items():
        if method_id not in documented:
            assert "effort_levels" not in method, method_id
            assert "effort_levels_by_model" not in method, method_id
    assert "antigravity" not in documented


def test_effort_levels_fail_open(tmp_path: Path) -> None:
    gen = _load_generator()
    models = [{"id": "m1", "name": "Model One"}, {"id": "m2", "name": "Claude Model Two"}]

    def methods() -> list[dict]:
        return [
            {"id": mid, "supports_models": ["m1", "m2"]}
            for _f, ids, _l, _p in gen.EFFORT_SOURCES
            for mid in ids
        ]

    # No snapshots at all: every method keeps its shape.
    bare = methods()
    gen._attach_effort_levels(bare, models, tmp_path)
    assert all("effort_levels" not in m for m in bare)

    # A level word LEVEL_ORDER cannot place leaves that dial undocumented, a
    # model-dependent xhigh leaves Codex undocumented, and a per-model map
    # names models by display name, with or without a "Claude" prefix.
    (tmp_path / "deepseek-thinking.json").write_text(
        json.dumps({"reasoning_effort": ["high", "turbo"]})
    )
    (tmp_path / "codex-reasoning.json").write_text(
        json.dumps({"reasoning_effort": ["low", "high"], "xhigh_model_dependent": True})
    )
    (tmp_path / "claude-code-effort.json").write_text(
        json.dumps(
            {
                "effort_levels": ["max", "Low", "Extra high"],
                "per_model_effort": {"Model Two": ["low", "max"], "Unknown": ["low"]},
            }
        )
    )
    out = methods()
    gen._attach_effort_levels(out, models, tmp_path)
    by_id = {m["id"]: m for m in out}
    assert "effort_levels" not in by_id["deepseek-api"]
    assert "effort_levels" not in by_id["codex-cli"]
    assert by_id["claude-code"]["effort_levels"] == ["low", "xhigh", "max"]
    assert by_id["claude-code"]["effort_levels_by_model"] == {"m2": ["low", "max"]}


def test_always_thinks_marks_the_models_that_cannot_turn_thinking_off() -> None:
    """Claude Code shows no Thinking switch on Opus, Sonnet and Haiku from 5.5
    on and the Fable models. The selector marks them `always-thinks="yes"`; the
    catalog carries it as a boolean on every model so the display layer drops
    their Thinking row. That nothing else is marked is checked against the
    docs' own list in test_effort_conformance.py."""
    catalog = json.loads(CATALOG_PATH.read_text())
    assert all(isinstance(m.get("always_thinks"), bool) for m in catalog["models"])
    marked = {m["id"] for m in catalog["models"] if m["always_thinks"]}
    # Each leaves the catalog on its own retirement date, so the check is
    # against the ones still in it.
    always = {
        "claude-opus-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-5",
        "claude-sonnet-5-6",
        "claude-haiku-5-5",
        "claude-fable-5.2",
    }
    assert marked
    assert always & {m["id"] for m in catalog["models"]} <= marked


def test_a_model_leaves_on_the_sooner_of_its_supersession_clock_and_its_shutdown() -> None:
    """retires_on is RETIRE_AFTER_DAYS after superseded_on, or the maker's
    shutdown day (shutdown_on, update/extract_deprecations.py) if sooner; the
    catalog publishes the same day update/supersede.py retires it on."""
    sys.path.insert(0, str(REPO_ROOT / "update"))
    import supersede

    catalog = json.loads(CATALOG_PATH.read_text())
    for m in catalog["models"]:
        assert "shutdown_on" in m, m["id"]
        assert m["retires_on"] == supersede.retire_day(m["superseded_on"], m["shutdown_on"]), m[
            "id"
        ]


def test_a_renamed_model_keeps_its_effort_levels(tmp_path: Path) -> None:
    """A docs page that still gives a model the name its id spells ("Gemini 4
    Carbon" for Gemini Carbon) must not cost it its effort levels or default."""
    gen = _load_generator()
    models = [{"id": "gemini-4-carbon", "name": "Gemini Carbon"}, {"id": "x-1", "name": "X 1"}]
    filename, method_ids, levels_key, per_model_key = next(
        s for s in gen.EFFORT_SOURCES if s[0] == "gemini-thinking.json"
    )
    (tmp_path / filename).write_text(
        json.dumps(
            {
                levels_key: ["low", "high"],
                per_model_key: {"Gemini 4 Carbon": ["low", "high"]},
                "level_defaults": {"Gemini 4 Carbon": "high"},
            }
        )
    )
    methods = [{"id": method_ids[0], "supports_models": ["gemini-4-carbon", "x-1"]}]
    gen._attach_effort_levels(methods, models, tmp_path)
    gen._attach_default_efforts(methods, models, tmp_path)
    assert methods[0]["effort_levels_by_model"] == {"gemini-4-carbon": ["low", "high"]}
    assert methods[0]["default_effort_by_model"] == {"gemini-4-carbon": "high"}
