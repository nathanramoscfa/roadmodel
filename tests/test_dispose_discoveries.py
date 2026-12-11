"""update/dispose_discoveries.py — every flagged model is added or declined.

A priced same-series successor joins the catalog with its predecessor's
letters, and a priced new series with the B placeholder (both the rating
guard's own placeholder); everything else is declined with a reason, an
unpriced model re-checked each run; the curation pass's own declines stand; and
a second run changes nothing.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))


def _load(name: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(name, UPDATE_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve annotations through it
    spec.loader.exec_module(mod)
    return mod


dd = _load("dispose_discoveries")
rg = _load("rating_guard")

TODAY = dt.date(2026, 10, 1)
SOL = (
    '      <model id="gpt-6-sol" name="GPT-6 Sol"\n'
    '             input-price-per-1m="$2.00" output-price-per-1m="$10.00"\n'
    '             jurisdiction="us"\n'
    '             tier-coding="S" tier-planning="B" tier-agentic="S"\n'
    '             tier-multimodal="B" tier-long-context="S" tier-knowledge="A"\n'
    '             tier-speed="B"\n'
    '             headline-benchmarks="x" pricing-notes="y" best-for="z" />'
)
FLASH = (
    '      <model id="gemini-3.8-flash" name="Gemini 3.8 Flash"\n'
    '             input-price-per-1m="$0.75" output-price-per-1m="$3.50"\n'
    '             jurisdiction="us"\n'
    '             tier-coding="A" tier-planning="A" tier-agentic="A"\n'
    '             tier-multimodal="B" tier-long-context="A" tier-knowledge="A"\n'
    '             tier-speed="S"\n'
    '             headline-benchmarks="x" pricing-notes="y" best-for="z" />'
)
SELECTOR = f"""<selector>
<model-options>
    <tier cost="medium">
{SOL}
    </tier>
    <tier cost="low">
{FLASH}
    </tier>
</model-options>
<access-methods>
    <method id="openai-api" name="OpenAI API" provider="openai" billing="per-token"
            supports-models="gpt-6-sol" best-for="b" />
    <method id="google-api" name="Google API" provider="google" billing="per-token"
            supports-models="gemini-3.8-flash" best-for="b" />
</access-methods>
</selector>
"""
COST_SCALE = """# Cost scale

## Declined Models (discovery lane)

Models the catalog does not carry.

- google/Gemini 2.5 Computer Use — computer-use variant, not a general text model (declined 2026-09-25)
"""


def _flag(provider: str, slug: str, price: tuple[float, float] | None = None) -> object:
    return dd.Flag(
        provider, slug, price[0] if price else None, price[1] if price else None, "provider page"
    )


def test_a_priced_successor_is_added_beside_its_predecessor() -> None:
    selector, cost_scale, actions = dd.dispose(
        SELECTOR, COST_SCALE, [_flag("openai", "gpt-6.1-sol", (8.0, 20.0))], TODAY
    )
    assert [a.kind for a in actions] == ["added"]
    models = rg.models(selector)
    assert models["gpt-6.1-sol"].name == "GPT-6.1 Sol"
    assert models["gpt-6.1-sol"].tiers == models["gpt-6-sol"].tiers
    # Right after its predecessor, in the medium tier its price sets: a new
    # model has no headline effort, so its plain blend, (3 x $8 + $20) / 4 = $11.
    assert selector.index('id="gpt-6.1-sol"') > selector.index('id="gpt-6-sol"')
    assert selector.index('id="gpt-6.1-sol"') < selector.index('<tier cost="low">')
    assert 'supports-models="gpt-6-sol,gpt-6.1-sol"' in selector
    assert 'best-for=""' in selector and 'headline-benchmarks=""' in selector
    assert cost_scale == COST_SCALE
    # The rating guard accepts the letters as the new model's placeholder.
    assert rg.guard(SELECTOR, selector, "", {})[1] == []
    # A second run changes nothing.
    again = dd.dispose(selector, cost_scale, [_flag("openai", "gpt-6.1-sol", (8.0, 20.0))], TODAY)
    assert again == (selector, cost_scale, [])


def test_an_unpriced_model_is_declined_then_added_once_priced() -> None:
    _, cost_scale, actions = dd.dispose(
        SELECTOR, COST_SCALE, [_flag("google", "Gemini 3.9 Flash")], TODAY
    )
    assert [a.kind for a in actions] == ["declined"]
    line = f"- google/Gemini 3.9 Flash — {dd.NO_PRICE} (declined 2026-10-01)"
    assert line in cost_scale
    # The AI pass's decline survives untouched.
    assert "- google/Gemini 2.5 Computer Use — computer-use variant" in cost_scale
    # Priced later: the decline is lifted and the successor added.
    selector, cost_scale2, actions = dd.dispose(
        SELECTOR, cost_scale, [_flag("google", "Gemini 3.9 Flash", (0.75, 3.5))], TODAY
    )
    assert [a.kind for a in actions] == ["lifted", "added"]
    assert line not in cost_scale2
    assert rg.models(selector)["gemini-3.9-flash"].name == "Gemini 3.9 Flash"


ARGON = dd.Flag("google", "Gemini 4 Argon", 8.0, 20.0, "provider page", "us")


def test_a_priced_new_series_is_added_with_the_placeholder_letters() -> None:
    # Gemini 4 Argon sat flagged for a week (#1120): the curation pass may not
    # add rows, and this script declined every new series back to it.
    selector, cost_scale, actions = dd.dispose(SELECTOR, COST_SCALE, [ARGON], TODAY)
    assert [(a.kind, a.flag.slug) for a in actions] == [("added", "Gemini 4 Argon")]
    argon = rg.models(selector)["gemini-4-argon"]
    assert argon.name == "Gemini 4 Argon"
    assert set(argon.tiers.values()) == {"B"}  # no Mini/Flash/Haiku/Nano/Lite word
    assert rg.check_new(argon, rg.models(SELECTOR), {}, {}) == []
    # The medium tier its $11 blend sets, the snapshot's jurisdiction, the provider's API.
    at = selector.index('id="gemini-4-argon"')
    assert at < selector.index('<tier cost="low">')
    assert 'jurisdiction="us"' in selector[at : selector.index("/>", at)]
    assert 'supports-models="gemini-3.8-flash,gemini-4-argon"' in selector
    assert cost_scale == COST_SCALE
    assert dd.dispose(selector, cost_scale, [ARGON], TODAY)[2] == []


def test_a_standing_new_series_decline_is_re_decided() -> None:
    noted = COST_SCALE + f"- google/Gemini 4 Argon — {dd.NEW_SERIES} (declined 2026-10-19)\n"
    selector, cost_scale, actions = dd.dispose(SELECTOR, noted, [ARGON], TODAY)
    assert [a.kind for a in actions] == ["lifted", "added"]
    assert cost_scale == COST_SCALE
    assert "gemini-4-argon" in rg.models(selector)


def test_the_curation_pass_decides_first() -> None:
    # Declined by the pass (any reason of its own): never added, however priced.
    declined = COST_SCALE + "- openai/gpt-6.1-sol — limited preview (declined 2026-09-30)\n"
    result = dd.dispose(SELECTOR, declined, [_flag("openai", "gpt-6.1-sol", (2.0, 10.0))], TODAY)
    assert result == (SELECTOR, declined, [])
    # Carried already: left alone.
    assert (
        dd.dispose(SELECTOR, COST_SCALE, [_flag("openai", "GPT-6 Sol", (2.0, 10.0))], TODAY)[2]
        == []
    )


def test_a_specialized_model_is_declined_as_such() -> None:
    noted = COST_SCALE + f"- google/Gemini Robotics Er 2 — {dd.NO_PRICE} (declined 2026-09-30)\n"
    flags = [_flag("google", "Gemini Robotics Er 2"), _flag("openai", "gpt-image-2", (5.0, 40.0))]
    selector, cost_scale, actions = dd.dispose(SELECTOR, noted, flags, TODAY)
    assert selector == SELECTOR
    assert [(a.kind, a.flag.slug, a.detail) for a in actions] == [
        ("declined", "Gemini Robotics Er 2", dd.SPECIALIZED),
        ("declined", "gpt-image-2", dd.SPECIALIZED),
    ]
    assert f"- google/Gemini Robotics Er 2 — {dd.SPECIALIZED} (declined 2026-10-01)" in cost_scale
    assert dd.NO_PRICE not in cost_scale
    assert dd.dispose(selector, cost_scale, flags, TODAY)[2] == []


def test_a_newly_priced_new_series_is_added_and_its_provisional_decline_lifted() -> None:
    noted = COST_SCALE + f"- google/Gemini 3.9 Flash-Lite — {dd.NO_PRICE} (declined 2026-09-30)\n"
    flag = _flag("google", "Gemini 3.9 Flash-Lite", (0.1, 0.4))
    selector, cost_scale, actions = dd.dispose(SELECTOR, noted, [flag], TODAY)
    assert [a.kind for a in actions] == ["lifted", "added"]
    assert dd.NO_PRICE not in cost_scale
    assert rg.models(selector)["gemini-3.9-flash-lite"].tiers["speed"] == "S"


def test_the_curation_pass_outranks_a_provisional_decline() -> None:
    both = (
        COST_SCALE
        + f"- google/Gemini 3.9 Flash-Lite — {dd.NO_PRICE} (declined 2026-09-30)\n"
        + "- google/Gemini 3.9 Flash-Lite — superseded by a newer Flash-Lite (declined 2026-10-01)\n"
    )
    flag = _flag("google", "Gemini 3.9 Flash-Lite", (0.1, 0.4))
    _, cost_scale, actions = dd.dispose(SELECTOR, both, [flag], TODAY)
    assert dd.NO_PRICE not in cost_scale
    assert "superseded by a newer Flash-Lite (declined 2026-10-01)" in cost_scale
    assert [a.line() for a in actions] == [
        "- lifted: `google/Gemini 3.9 Flash-Lite` — the curation pass declined it: "
        "superseded by a newer Flash-Lite"
    ]


def test_a_provisional_decline_goes_once_the_catalog_carries_the_model() -> None:
    # The extractors stop flagging a carried model, so no flag names it.
    noted = COST_SCALE + f"- openai/GPT-6 Sol — {dd.NO_PRICE} (declined 2026-09-30)\n"
    _, cost_scale, actions = dd.dispose(SELECTOR, noted, [], TODAY)
    assert cost_scale == COST_SCALE
    assert [a.line() for a in actions] == [
        "- lifted: `openai/GPT-6 Sol` — the catalog carries it now"
    ]


def test_ids_and_names_follow_the_catalog() -> None:
    assert dd.new_id(_flag("openai", "gpt-6.1-sol"), "gpt-6-sol") == "gpt-6.1-sol"
    assert dd.new_id(_flag("anthropic", "Claude Opus 5.6"), "claude-opus-5-5") == "claude-opus-5-6"
    assert (
        dd.new_id(_flag("anthropic", "Claude Sonnet 5.5"), "claude-sonnet-5") == "claude-sonnet-5-5"
    )
    assert dd.new_id(_flag("google", "Gemini 3.9 Flash"), "gemini-3.8-flash") == "gemini-3.9-flash"
    assert dd.new_name(_flag("openai", "gpt-6.1-sol"), "GPT-6 Sol") == "GPT-6.1 Sol"
    assert dd.new_name(_flag("anthropic", "Claude Opus 5.6"), "Opus 5.5") == "Opus 5.6"
    assert dd.series_id(_flag("google", "Gemini 4 Argon")) == "gemini-4-argon"
    assert dd.series_id(_flag("google", "Gemini 3.9 Flash-Lite")) == "gemini-3.9-flash-lite"
    assert dd.series_id(_flag("anthropic", "Claude Lyric 1.5")) == "claude-lyric-1-5"
    assert dd.series_id(_flag("openai", "gpt-7-nova")) == "gpt-7-nova"


def test_flags_come_from_snapshots_and_tracker_docs(tmp_path: Path) -> None:
    snap = tmp_path / "catalog-openai.json"
    snap.write_text(
        json.dumps(
            {
                "provider": "openai",
                "jurisdiction": "us",
                "unexpected_slugs": ["gpt-6.1-sol", "gpt-6.2-sol"],
                "discovered": [
                    {"slug": "gpt-6.1-sol", "input_price_per_1m": 2.0, "output_price_per_1m": 10.0}
                ],
            }
        )
    )
    tracker = tmp_path / "gemini-thinking.json"
    tracker.write_text(json.dumps({"unexpected_models": ["Gemini Robotics Er 2"]}))
    flags = dd.load_flags([snap], {"google": tracker})
    assert [(f.provider, f.slug, f.priced) for f in flags] == [
        ("google", "Gemini Robotics Er 2", False),
        ("openai", "gpt-6.1-sol", True),
        ("openai", "gpt-6.2-sol", False),
    ]
    assert [f.jurisdiction for f in flags] == ["unknown", "us", "us"]


def test_the_report_names_each_disposition() -> None:
    _, _, actions = dd.dispose(
        SELECTOR,
        COST_SCALE,
        [
            _flag("openai", "gpt-6.1-sol", (2.0, 10.0)),
            _flag("google", "Gemini 3.9 Flash"),
            _flag("google", "Gemini Robotics Er 2"),
        ],
        TODAY,
    )
    report = dd.render_report(actions)
    assert "- added: `openai/gpt-6.1-sol` — as `gpt-6.1-sol`, the `gpt-6-sol` successor" in report
    assert f"- declined: `google/Gemini 3.9 Flash` — {dd.NO_PRICE}" in report
    assert f"- declined: `google/Gemini Robotics Er 2` — {dd.SPECIALIZED}" in report


def test_the_catalog_workflow_disposes_before_the_codex_sync_and_the_rating_guard() -> None:
    wf = (REPO_ROOT / ".github" / "workflows" / "update-models.yml").read_text()
    # The curation pass sees today's flags and prices: the snapshots refresh first.
    assert wf.index("- name: Refresh provider-direct catalog snapshots") < wf.index(
        "- name: Refresh roadmodel catalog (Opus)"
    )
    at = wf.index("python update/dispose_discoveries.py --write")
    assert wf.index("prose_guard.py --apply") < wf.index("merge_catalog.py --write --base") < at
    assert at < wf.index("--sync-method codex-cli") < wf.index("rating_guard.py --apply")
    # The issue step runs after the overlay, so it flags only what is left.
    assert wf.index("Re-apply provider-direct models (federation overlay)") < wf.index(
        "Flag unfederated provider-direct models"
    )
    assert "update/.last-dispositions.md" in wf


def test_a_snapshot_stops_flagging_a_model_the_catalog_now_carries(tmp_path: Path) -> None:
    # Seen on the 2026-10-02 refresh: the snapshot was taken before this run
    # added Gemini 3.8 Flash's successor, so the committed snapshot still
    # flagged a model the committed catalog carried, and the Google extractor's
    # own test failed the PR.
    snap = tmp_path / "catalog-google.json"
    snap.write_text(
        json.dumps(
            {
                "provider": "google",
                "unexpected_slugs": ["Gemini 3.8 Flash", "Gemini 4 Ultra — Preview"],
                "discovered": [
                    {"slug": "Gemini 3.8 Flash", "input_price_per_1m": 0.75},
                    {"slug": "Gemini 4 Ultra — Preview", "input_price_per_1m": 9.0},
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    assert dd.prune_carried([snap], SELECTOR) == ["google/Gemini 3.8 Flash"]
    data = json.loads(snap.read_text())
    assert data["unexpected_slugs"] == ["Gemini 4 Ultra — Preview"]
    # Its price row goes with it: every discovered row names a flagged slug (G1).
    assert [r["slug"] for r in data["discovered"]] == ["Gemini 4 Ultra — Preview"]
    # ensure_ascii=False, as the extractors write it.
    assert "—" in snap.read_text()
    assert dd.prune_carried([snap], SELECTOR) == []


FABLE = (
    '      <model id="claude-fable-8.1" name="Fable 8.1"\n'
    '             input-price-per-1m="$10.00" output-price-per-1m="$50.00"\n'
    '             jurisdiction="us"\n'
    '             tier-coding="S" tier-planning="S" tier-agentic="S"\n'
    '             tier-multimodal="A" tier-long-context="A" tier-knowledge="A"\n'
    '             tier-speed="D"\n'
    '             headline-benchmarks="x" pricing-notes="y" best-for="z" />'
)
WITH_FABLE = SELECTOR.replace(
    '    <tier cost="low">',
    f'    <tier cost="very-high">\n{FABLE}\n    </tier>\n    <tier cost="low">',
).replace(
    "</access-methods>",
    '    <method id="anthropic-api" name="Anthropic API" provider="anthropic" billing="per-token"\n'
    '            supports-models="claude-fable-8.1" best-for="b" />\n</access-methods>',
)


def test_a_model_one_source_names_waits_for_a_second() -> None:
    """A pricing page alone does not add a model (2026-11): one misread page
    must not reach the catalog. A provisional line holds it until another
    tracked source names it."""
    flag = _flag("openai", "gpt-6.1-sol", (2.0, 10.0))
    selector, cost_scale, actions = dd.dispose(SELECTOR, COST_SCALE, [flag], TODAY, set())
    assert [(a.kind, a.detail) for a in actions] == [("declined", dd.ONE_SOURCE)]
    assert selector == SELECTOR
    assert f"- openai/gpt-6.1-sol — {dd.ONE_SOURCE} (declined 2026-10-01)" in cost_scale
    selector, cost_scale, actions = dd.dispose(
        selector, cost_scale, [flag], TODAY, dd._variants("GPT-6.1 Sol")
    )
    assert "added" in [a.kind for a in actions] and 'id="gpt-6.1-sol"' in selector
    assert dd.ONE_SOURCE not in cost_scale


def test_the_second_sources_name_models_from_any_tracker(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text(json.dumps({"anthropic-api": {"Fable 5.2": "high"}}))
    (tmp_path / "b.json").write_text(json.dumps({"unexpected_models": ["Gemini 4 Carbon"]}))
    names = dd.second_source_names((tmp_path / "a.json", tmp_path / "b.json", tmp_path / "c.json"))
    assert dd._variants("Claude Fable 5.2") & names
    assert dd._variants("Gemini 4 Carbon") & names
    assert not dd._variants("Gemini 9 Nova") & names


def test_a_provider_pages_other_name_is_declined_as_an_alias() -> None:
    """Anthropic's table lists "Claude Mythos N" for Fable N; the catalog carries
    Fable, and the Mythos row is declined, whatever order the flags come in."""
    flags = [
        _flag("anthropic", "Claude Mythos 8.2", (16.0, 80.0)),
        _flag("anthropic", "Claude Fable 8.2", (16.0, 80.0)),
    ]
    selector, cost_scale, actions = dd.dispose(WITH_FABLE, COST_SCALE, flags, TODAY)
    assert [a.kind for a in actions] == ["added", "declined"]
    # The id follows its predecessor's separator ("8.1" -> "8.2").
    assert 'id="claude-fable-8.2" name="Fable 8.2"' in selector
    assert "mythos" not in selector.lower()
    reason = dd.alias_reason("claude-fable-8.2")
    assert f"- anthropic/Claude Mythos 8.2 — {reason} (declined 2026-10-01)" in cost_scale
    # Alone, before its model is carried, the alias waits.
    alone = dd.dispose(WITH_FABLE, COST_SCALE, flags[:1], TODAY)
    assert alone == (WITH_FABLE, COST_SCALE, [])


def test_a_new_model_is_the_template_the_gate_rebuilds() -> None:
    selector, _, _ = dd.dispose(
        SELECTOR, COST_SCALE, [_flag("google", "Gemini 9 Nova", (2.0, 10.0))], TODAY
    )
    element = next(
        m.group(0) for m in dd.MODEL_RE.finditer(selector) if 'id="gemini-9-nova"' in m.group(0)
    )
    lr = _load("lifecycle_rules")
    expected = lr.model_element(
        "gemini-9-nova",
        "Gemini 9 Nova",
        "$2.00",
        "$10.00",
        "unknown",  # the test flag's; a real flag takes its snapshot's
        {c: "B" for c in lr.CATEGORIES} | {"speed": element.split('tier-speed="')[1][0]},
        lr.pricing_note("google"),
    )
    assert element == expected.strip()


def test_an_added_models_price_row_joins_its_snapshot(tmp_path: Path) -> None:
    """The committed snapshot prices the model the run added, so it and the
    catalog agree within the refresh PR."""
    selector, _, _ = dd.dispose(
        SELECTOR, COST_SCALE, [_flag("openai", "gpt-6.1-sol", (2.0, 10.0))], TODAY
    )
    snap = tmp_path / "catalog-openai.json"
    snap.write_text(
        json.dumps(
            {
                "provider": "openai",
                "models": [],
                "slug_to_id": {},
                "unexpected_slugs": ["gpt-6.1-sol", "gpt-9"],
                "discovered": [
                    {"slug": "gpt-6.1-sol", "input_price_per_1m": 2.0, "output_price_per_1m": 10.0},
                    {"slug": "gpt-9", "input_price_per_1m": 1.0, "output_price_per_1m": 2.0},
                ],
            }
        )
    )
    assert dd.prune_carried([snap], selector) == ["openai/gpt-6.1-sol"]
    out = json.loads(snap.read_text())
    assert out["unexpected_slugs"] == ["gpt-9"] and [r["slug"] for r in out["discovered"]] == [
        "gpt-9"
    ]
    assert out["models"] == [
        {
            "id": "gpt-6.1-sol",
            "slug": "gpt-6.1-sol",
            "name": "gpt-6.1-sol",
            "input_price_per_1m": 2.0,
            "output_price_per_1m": 10.0,
            "cache_read_per_1m": None,
        }
    ]
    assert out["slug_to_id"] == {"gpt-6.1-sol": "gpt-6.1-sol"}


def test_this_runs_docs_reads_are_second_sources() -> None:
    """A docs tracker held back by its own gate still names its models: the
    refresh's live read of each docs page is a second source too."""
    cache = UPDATE_DIR / ".cache"
    assert cache / "gemini-thinking.json" in dd.SECOND_SOURCES
    assert cache / "claude-code-effort.json" in dd.SECOND_SOURCES
    for path in dd.SECOND_SOURCES:
        if path.parent == cache:
            assert UPDATE_DIR / path.name in dd.SECOND_SOURCES
