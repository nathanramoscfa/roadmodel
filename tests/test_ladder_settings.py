"""A roadmap's Settings carry the full ladder, and engines see only the
latest version of each series.

The operator asked (2026-10-14) for roadmap Settings like /recommend's: Cost,
Balanced and Quality, each with its effort and a backup from another maker. On
2026-10-23 they asked for each column ranked three deep (pick, runner-up,
backup), each option with its AA Index. On 2026-10-24 they found the table of
one field a row unreadable in a Markdown preview 400–520px wide. On 2026-10-29
they asked that the ladder name no column to run: they pick the option
themselves, and a pool's state is informational. scoring.settings_ladder reads
the ladder with every pool at headroom and prints the table with no Runs line;
`roadmodel ladder` and the MCP tool `roadmap_settings` serve it, and
`roadmodel relayout` converts the tables older releases wrote and drops their
Runs lines.

The fixture: Lite, Luna and Astra are one maker's (Codex), Sonnet and Opus
another's (Claude Code), as in tests/test_ladder_frontier.py.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from live_models import models_on

from roadmodel import ladder_layout, recommend, scoring
from roadmodel.cli import cli


def _model(
    mid: str, name: str, inp: float, out: float, letter: str, provider: str
) -> dict[str, Any]:
    cats = ("coding", "planning", "agentic", "long-context", "knowledge")
    return {
        "id": mid,
        "name": name,
        "provider": provider,
        "input_price_per_1m": inp,
        "output_price_per_1m": out,
        "tier_cost": "low",
        "tiers": {c: letter for c in cats} | {"multimodal": "B", "speed": "B"},
        "jurisdiction": "us",
    }


CATALOG: dict[str, Any] = {
    "models": [
        _model("lite", "Lite", 0.1, 0.5, "C", "openai"),
        _model("luna", "Luna", 0.25, 1.25, "A", "openai"),
        _model("sonnet", "Sonnet", 2.0, 10.0, "S", "anthropic"),
        _model("opus", "Opus", 4.0, 20.0, "S", "anthropic"),
        _model("astra", "Astra", 10.0, 50.0, "S", "openai"),
    ],
    "access_methods": [
        {
            "id": "claude-code",
            "name": "Claude Code",
            "provider": "anthropic",
            "provider_jurisdiction": "us",
            "billing": "subscription-or-key",
            "supports_models": ["sonnet", "opus"],
            "effort_levels": ["low", "medium", "high", "xhigh", "max"],
        },
        {
            "id": "codex-cli",
            "name": "Codex",
            "provider": "openai",
            "provider_jurisdiction": "us",
            "billing": "subscription-or-key",
            "supports_models": ["lite", "luna", "astra"],
            "effort_levels": ["low", "medium", "high", "xhigh", "max", "ultra"],
        },
    ],
    "subscription_tiers": [
        {
            "provider": "Anthropic",
            "tier": "claude.ai Max ($200)",
            "monthly_usd": 200.0,
            "surface_funded": ["claude-code"],
        },
        {
            "provider": "OpenAI",
            "tier": "ChatGPT Pro ($100)",
            "monthly_usd": 100.0,
            "surface_funded": ["codex-cli"],
        },
    ],
}

BENCH: dict[str, Any] = {
    mid: {"evaluations": {"eci": aa}}
    for mid, aa in {"lite": 20, "luna": 40, "sonnet": 55, "opus": 58, "astra": 52}.items()
}


def _context(pool_state: str | None = None) -> str:
    text = """# User Context

## Active subscriptions

| Subscription | Monthly | Provider | What it pays for |
| --- | --- | --- | --- |
| claude.ai Max ($200) | $200 | Anthropic | Claude Code |
| ChatGPT Pro ($100) | $100 | OpenAI | Codex |

## Budget priority and speed posture

**Consumption headroom:** `capped`
"""
    if pool_state:
        text += f"""
## Usage-pool status

| Pool | Window | State | Resets | Notes |
| --- | --- | --- | --- | --- |
| claude.ai Max — weekly (all models) | 7 days | `{pool_state}` | Sun 2099-01-01 00:00 EDT | |
"""
    return text


PLANNING_MEDIUM = scoring.Task("planning", "medium")


def _settings(
    task: scoring.Task = PLANNING_MEDIUM, text: str | None = None, **kw: Any
) -> dict[str, Any]:
    got = scoring.settings_ladder(
        task, _context() if text is None else text, catalog=CATALOG, benchmarks=BENCH, **kw
    )
    assert got is not None
    return got


RANKS = ("Pick", "Runner‑up", "Backup")
FIELDS = ("Model", "Platform", "Level", "ECI", "Price")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _tabled(markdown: str) -> tuple[list[str], dict[str, dict[str, dict[str, str]]]]:
    """The ladder table's header and its cells by tier, rank and field: the
    rank in its own column on its first row, the field names beside it."""
    lines = [ln for ln in markdown.splitlines() if ln.startswith("|")]
    head = _cells(lines[0])
    out: dict[str, dict[str, dict[str, str]]] = {t: {} for t in scoring.LADDER_TIERS}
    rank = ""
    for line in lines[2:]:
        rank_cell, field, *cells = _cells(line)
        if rank_cell:
            rank = rank_cell.strip("*")
            assert rank_cell == f"**{rank}**" and field == "Model", line
            for t in scoring.LADDER_TIERS:
                out[t][rank] = {}
        for t, cell in zip(scoring.LADDER_TIERS, cells, strict=True):
            out[t][rank][field] = cell
    return head, out


def _option_cells(option: dict[str, Any] | None) -> dict[str, str]:
    """A column's option as its table cells should read it."""
    if option is None:
        return dict(zip(FIELDS, ["none", "—", "—", "—", "—"], strict=True))
    price = option["price_usd_per_1m"]
    return {
        "Model": f"**{option['model']}**",
        "Platform": option["platform"],
        "Level": option["level_cell"] + (" ↓" if option["stepped_down"] else ""),
        "ECI": scoring._aa_cell(option["aa_index"], option["aa_estimated"]),
        "Price": "—"
        if price is None
        else ("" if option["price_measured"] else "≈") + f"${price:.2f}/1M",
    }


def _options(col: dict[str, Any]) -> tuple[Any, Any, Any]:
    return col, col["runner_up"], col["backup"]


def test_each_column_ranks_its_pick_runner_up_and_backup() -> None:
    lad = scoring.ladder(PLANNING_MEDIUM, _context(), catalog=CATALOG, benchmarks=BENCH)
    assert lad is not None
    got = _settings()
    for tier, rung in lad.rungs.items():
        col = got["columns"][tier]
        assert (col["model"], col["platform"]) == (
            rung.candidate.model_name,
            rung.candidate.platform_name,
        )
        # The runner-up is the column's pick with the pick's whole maker off
        # the table: a tight pool is a maker's.
        makers = {m["id"]: m["provider"] for m in CATALOG["models"]}
        own = [m for m, p in makers.items() if p == makers[col["model_id"]]]
        rest = scoring.ladder(
            PLANNING_MEDIUM,
            _context(),
            unavailable_models=own,
            catalog=CATALOG,
            benchmarks=BENCH,
            neutral_pools=True,
        )
        assert rest is not None
        assert col["runner_up"]["model_id"] == rest.rungs[tier].candidate.model_id
        assert makers[col["runner_up"]["model_id"]] != makers[col["model_id"]]
        # Two makers funded: the backup is the pick one level lower (↓).
        backup = col["backup"]
        if backup is not None:
            assert backup["stepped_down"] and backup["model_id"] == col["model_id"]
    head, cells = _tabled(got["markdown"])
    assert head == ["", "", "Cost", "Balanced", "Quality"]
    paragraphs = got["markdown"].split("\n\n")
    assert paragraphs[-1] == "**Conversation:** New"
    for tier in scoring.LADDER_TIERS:
        col = got["columns"][tier]
        assert list(cells[tier]) == list(RANKS)
        for rank, option in zip(RANKS, _options(col), strict=True):
            assert cells[tier][rank] == _option_cells(option), (tier, rank)


def test_the_table_groups_each_rank_over_indented_field_rows() -> None:
    """2026-10-24: the operator chose this table after reading candidates in
    a Markdown preview 400–520px wide. Cost / Balanced / Quality are the
    columns; each rank is a bold group row over indented Model / Platform /
    Level / AA / Price rows. Level is the bare level and no row carries
    Thinking (a ladder only recommends it On); no `<br>` cell; the prose
    under the table wraps at 80."""
    md = _settings()["markdown"]
    rows = [_cells(ln) for ln in md.splitlines() if ln.startswith("|")][2:]
    assert [(r[0], r[1]) for r in rows] == [
        (f"**{rank}**" if field == "Model" else "", field) for rank in RANKS for field in FIELDS
    ]
    # 2026-10-25: an `&nbsp;` indent drew a blob in some viewers; the rank's
    # own column indents the fields with ordinary cells.
    assert "&nbsp;" not in md and "\u00a0" not in md
    assert "Thinking" not in md and "<br>" not in md and "✓" not in md
    assert not any(c.startswith(("Effort ", "Intelligence ")) for r in rows for c in r[1:])
    prose = [ln for ln in md.splitlines() if not ln.startswith("|")]
    assert all(len(ln) <= 80 for ln in prose)
    flat = " ".join(" ".join(prose).split())
    assert "runs by default." not in flat
    assert "Price: list $ per 1M tokens (3 in : 1 out)" in flat


def test_price_is_the_list_price_at_the_levels_token_use() -> None:
    """Price is the frontier's price axis: the blended list price (3 in : 1
    out) with its output part scaled by the tokens the model draws at the
    level, measured where docs/effort-tokens.json has it; an unmeasured level
    is marked. The input part stays: an effort changes what the model writes,
    not what it reads (2026-10-30: Opus 5.5 at max read $67.58, input scaled
    8.4x with the output)."""
    sol = {"models": [{"id": "s", "input_price_per_1m": 2.0, "output_price_per_1m": 10.0}]}
    price, measured = scoring.ladder_price("s", "xhigh", sol)  # type: ignore[misc]
    # $6 of input stays, $10 of output x1.6: $22 over 4.
    assert price == round((3 * 2.0 + 10.0 * scoring.EFFORT_TOKEN_MULTIPLIER["xhigh"]) / 4, 4)
    assert price == 5.5
    assert measured is False
    assert scoring.ladder_price("missing", "high", sol) is None
    # Codex's `ultra` and Gemini's `minimal` price at the scorer level they stand for.
    assert scoring.ladder_price("s", "ultra", sol) == scoring.ladder_price("s", "max", sol)
    assert scoring.ladder_price("s", "minimal", sol) == scoring.ladder_price("s", "low", sol)
    cell = ladder_layout.price_cell
    assert cell(ladder_layout.Option("m", "p", price=2.1834)) == "$2.18/1M"
    assert cell(ladder_layout.Option("m", "p", price=4.0, price_measured=False)) == "≈$4.00/1M"
    assert cell(ladder_layout.Option("m", "p")) == "—"
    by_name = scoring.ladder_price_by_name({"models": [{"name": "Sol", **sol["models"][0]}]})
    assert by_name("Sol", "XHigh") == scoring.ladder_price("s", "xhigh", sol)
    assert by_name("Sol", "—") == scoring.ladder_price("s", "high", sol)
    assert by_name("Gone 1", "High") is None and by_name("Sol", "Turbo") is None
    # A roadmap's older name for a renamed model, as its id spells it.
    renamed = {"models": [{**sol["models"][0], "id": "gemini-4-carbon", "name": "Gemini Carbon"}]}
    by_name = scoring.ladder_price_by_name(renamed)
    assert by_name("Gemini 4 Carbon", "High") == by_name("Gemini Carbon", "High") is not None


def test_the_runner_up_is_never_an_older_version_of_the_pick() -> None:
    """Off the table, GPT-6.1 Sol would hand its place to GPT-6 Sol, which the
    operator's rule never recommends where GPT-6.1 Sol runs: the runner-up
    leaves out the pick's whole series."""
    catalog = {
        **CATALOG,
        "models": [
            *(
                {**m, "id": "gpt-6.1-luna", "name": "GPT-6.1 Luna"} if m["id"] == "luna" else m
                for m in CATALOG["models"]
            ),
            _model("gpt-6-luna", "GPT-6 Luna", 0.25, 1.25, "A", "openai"),
        ],
        "access_methods": [
            {**a, "supports_models": ["lite", "gpt-6.1-luna", "gpt-6-luna", "astra"]}
            if a["id"] == "codex-cli"
            else a
            for a in CATALOG["access_methods"]
        ],
    }
    bench = {
        **{k: v for k, v in BENCH.items() if k != "luna"},
        "gpt-6.1-luna": BENCH["luna"],
        "gpt-6-luna": _aa(39),
    }
    got = scoring.settings_ladder(PLANNING_MEDIUM, _context(), catalog=catalog, benchmarks=bench)
    assert got is not None
    cols = got["columns"].values()
    assert any(c["model_id"] == "gpt-6.1-luna" for c in cols), "the fixture picks GPT-6.1 Luna"
    for col in cols:
        others = [col["runner_up"], col["backup"]]
        assert all(o is None or o["model_id"] != "gpt-6-luna" for o in others)


GOOGLE: dict[str, Any] = {
    **CATALOG,
    # Dearer than Opus: without the third-maker rule, Cost's backup would be
    # Opus, the runner-up Sonnet's maker.
    "models": [*CATALOG["models"], _model("argon", "Argon", 5.0, 25.0, "S", "google")],
    "access_methods": [
        *CATALOG["access_methods"],
        {
            "id": "antigravity",
            "name": "Antigravity",
            "provider": "google",
            "provider_jurisdiction": "us",
            "billing": "subscription-or-key",
            "supports_models": ["argon"],
            "effort_levels": ["low", "medium", "high"],
        },
    ],
    "subscription_tiers": [
        *CATALOG["subscription_tiers"],
        {
            "provider": "Google",
            "tier": "Google AI Pro ($20)",
            "monthly_usd": 20.0,
            "surface_funded": ["antigravity"],
        },
    ],
}


def test_three_funded_makers_give_each_rank_its_own_maker() -> None:
    """2026-10-25: Quality ranked Opus 5.5 then Fable 5.1, two Anthropic
    models drawing one Claude Max pool, so the runner-up was no fallback for
    a tight pool. With three makers funded, every column's Pick, Runner-up and
    Backup come from three makers, none stepped down."""
    text = _context().replace(
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |",
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |\n"
        "| Google AI Pro ($20) | $20 | Google | Antigravity |",
    )
    bench = {**BENCH, "argon": _aa(54)}
    got = scoring.settings_ladder(PLANNING_MEDIUM, text, catalog=GOOGLE, benchmarks=bench)
    assert got is not None
    makers = {m["id"]: m["provider"] for m in GOOGLE["models"]}
    for col in got["columns"].values():
        options = _options(col)
        assert all(o is not None and not o["stepped_down"] for o in options)
        assert len({makers[o["model_id"]] for o in options}) == 3, col
    _, cells = _tabled(got["markdown"])
    assert not any(
        cells[t][rank]["Level"].endswith("↓") for t in scoring.LADDER_TIERS for rank in RANKS
    )


def test_a_left_out_maker_stays_out_with_its_older_versions() -> None:
    """With a maker's latest model off the table the pool takes its older
    version back (GPT-6 Sol under GPT-6.1 Sol), so leaving out a maker by
    the pool's models let it return: Balanced ranked Opus 5.5, GPT-6.1 Sol,
    then Opus 5.5 one level lower, with Google funded. A maker is left out
    with every catalog model it makes."""
    catalog = {
        **GOOGLE,
        "models": [
            *(
                {**m, "id": "luna-2", "name": "Luna 2"} if m["id"] == "luna" else m
                for m in GOOGLE["models"]
            ),
            _model("luna-1", "Luna 1", 0.25, 1.25, "A", "openai"),
        ],
        "access_methods": [
            {**a, "supports_models": ["lite", "luna-2", "luna-1", "astra"]}
            if a["id"] == "codex-cli"
            else a
            for a in GOOGLE["access_methods"]
        ],
    }
    text = _context().replace(
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |",
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |\n"
        "| Google AI Pro ($20) | $20 | Google | Antigravity |",
    )
    bench = {
        **{k: v for k, v in BENCH.items() if k != "luna"},
        "luna-2": BENCH["luna"],
        "luna-1": _aa(39),
        "argon": _aa(54),
    }
    got = scoring.settings_ladder(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert got is not None
    makers = {m["id"]: m["provider"] for m in catalog["models"]}
    for col in got["columns"].values():
        options = _options(col)
        assert all(o is not None and not o["stepped_down"] for o in options), col
        assert len({makers[o["model_id"]] for o in options}) == 3, col


def test_too_few_makers_step_the_pick_down_a_level() -> None:
    """With two makers the backup, and with one the runner-up and backup, are
    the Pick's own model one and two levels lower (↓): on a tight pool a
    lower level uses less of it. Below the dial's lowest level a rank reads
    none."""
    got = _settings()
    for col in got["columns"].values():
        backup = col["backup"]
        assert backup is not None and backup["stepped_down"]
        assert backup["model_id"] == col["model_id"]
        assert scoring.EFFORT_LADDER.index(backup["effort"]) == (
            scoring.EFFORT_LADDER.index(col["effort"]) - 1
        )
    _, cells = _tabled(got["markdown"])
    assert all(cells[t]["Backup"]["Level"].endswith(" ↓") for t in scoring.LADDER_TIERS)
    assert "↓ the Pick one level lower: no other maker is funded" in " ".join(
        got["markdown"].split()
    )
    one = {
        **CATALOG,
        "models": [m for m in CATALOG["models"] if m["provider"] == "anthropic"],
        "access_methods": [a for a in CATALOG["access_methods"] if a["id"] == "claude-code"],
        "subscription_tiers": CATALOG["subscription_tiers"][:1],
    }
    alone = scoring.settings_ladder(PLANNING_MEDIUM, _context(), catalog=one, benchmarks=BENCH)
    assert alone is not None
    for col in alone["columns"].values():
        steps = scoring.EFFORT_LADDER.index(col["effort"])
        for rank, option in ((1, col["runner_up"]), (2, col["backup"])):
            if steps < rank:
                assert option is None
                continue
            assert option is not None and option["stepped_down"]
            assert option["model_id"] == col["model_id"]
            assert scoring.EFFORT_LADDER.index(option["effort"]) == steps - rank


def test_the_note_names_the_classification_the_ladder_was_ranked_for() -> None:
    """A ladder carries its classification, so a later re-ranking needs no
    one to re-read the step's prose."""
    md = _settings(scoring.Task("coding", "high", True))["markdown"]
    assert "Ranked for coding, high complexity, novel." in " ".join(md.split())
    assert "Ranked for planning, medium complexity." in " ".join(_settings()["markdown"].split())


def _aa(value: float) -> dict[str, Any]:
    return {"evaluations": {"eci": value}}


def test_every_option_reads_its_models_index_at_its_own_effort() -> None:
    """Each ranked option's AA Index is its model at its own effort, not the
    model's headline: GPT-6 Luna reads 21.5 at low and 38.1 at max."""
    levels = ("low", "medium", "high", "xhigh")
    bench = {
        mid: {
            **_aa(aa),
            "effort": "max",
            "effort_variants": {lv: _aa(aa - 4 * (len(levels) - i)) for i, lv in enumerate(levels)},
        }
        for mid, aa in {"lite": 20, "luna": 40, "sonnet": 55, "opus": 58, "astra": 52}.items()
    }
    got = scoring.settings_ladder(PLANNING_MEDIUM, _context(), catalog=CATALOG, benchmarks=bench)
    assert got is not None
    checked = 0
    for col in got["columns"].values():
        # A pick at its dial's lowest level has no level below it to step to.
        for option in (o for o in _options(col) if o is not None):
            measured = scoring.measured_levels(bench, option["model_id"])[option["effort"]]
            want = measured["evaluations"]["eci"]
            assert option["aa_index"] == want
            checked += 1
    assert checked >= 7
    _, cells = _tabled(got["markdown"])
    for tier in scoring.LADDER_TIERS:
        for rank, option in zip(RANKS, _options(got["columns"][tier]), strict=True):
            if option is not None:
                assert cells[tier][rank]["ECI"] == f"{option['aa_index']:g}"


def test_ladder_aa_index_reads_the_effort_or_estimates_it() -> None:
    per_level = {"m": {**_aa(50), "effort": "max", "effort_variants": {"low": _aa(30)}}}
    assert scoring.ladder_aa(per_level, "m", "max") == (50, False)
    assert scoring.ladder_aa(per_level, "m", "low") == (30, False)
    # Measured at other efforts only: estimated between them (2026-10-30, the
    # operator: no "not measured" where AA's rows say enough).
    assert scoring.ladder_aa(per_level, "m", "high") == (40.0, True)
    assert scoring.ladder_aa(per_level, "m", "high", dial=True) == (40.0, True)
    assert scoring.ladder_aa_index(per_level, "m", "high") == 40.0
    # AA names no level: on a surface with no dial the row stands for the
    # model as it runs there …
    assert scoring.ladder_aa_index({"m": _aa(44)}, "m", "high") == 44
    # … but where the operator sets a level, the row's effort is unknown, so
    # it is no figure for the level set (Gemini 3 Flash on the Google API).
    assert scoring.ladder_aa_index({"m": _aa(44)}, "m", "low", dial=True) is None
    assert scoring.ladder_aa_index({}, "m", "high") is None
    assert scoring._aa_cell(None) == "not measured"
    assert scoring._aa_cell(51.4, estimated=True) == "≈51.4"


def test_an_unlabeled_aa_row_is_not_shown_at_a_level_the_operator_sets() -> None:
    """The fixture's AA rows name no effort and both surfaces have a dial, so
    no option claims a figure for the level it runs at."""
    got = _settings()
    for col in got["columns"].values():
        for option in _options(col):
            if option is not None:
                assert option["aa_index"] is None
    _, cells = _tabled(got["markdown"])
    assert {cells[t]["Pick"]["ECI"] for t in scoring.LADDER_TIERS} == {"not measured"}


def test_each_column_names_its_own_surfaces_dial() -> None:
    cols = _settings()["columns"]
    for col in cols.values():
        if col["platform_id"] == "codex-cli":
            assert col["effort_cell"].startswith("Intelligence ")
            assert col["thinking_cell"] == "—"
        else:
            assert col["effort_cell"].startswith("Effort ")
            assert col["thinking_cell"] == "On"


def test_a_model_that_always_thinks_has_no_thinking_toggle() -> None:
    """Claude Code shows no Thinking switch on a model that always thinks
    (2.1.281 / 2.1.300), so its cell carries no Thinking line, like a surface
    without the toggle."""
    always = {
        **CATALOG,
        "models": [
            {**m, "always_thinks": True} if m["id"] in {"sonnet", "opus"} else m
            for m in CATALOG["models"]
        ],
    }
    got = scoring.settings_ladder(PLANNING_MEDIUM, _context(), catalog=always, benchmarks=BENCH)
    assert got is not None
    claude = [c for c in got["columns"].values() if c["platform_id"] == "claude-code"]
    assert claude, "the fixture ladder puts a Claude Code model in some column"
    assert all(c["thinking_cell"] == "—" for c in claude)
    assert all(c["effort_cell"].startswith("Effort ") for c in claude)
    assert "Thinking" not in got["markdown"]


@pytest.mark.parametrize("budget", ["cheap", "balanced", "best"])
def test_the_ladder_names_no_column_to_run(budget: str) -> None:
    """The operator picks the option (2026-10-29): no Runs line, no ✓, and
    the Budget priority changes nothing in the ladder."""
    got = _settings(scoring.Task("planning", "medium", budget=budget))
    assert "runs" not in got and "rule" not in got
    head, _ = _tabled(got["markdown"])
    assert head[2:] == [t.capitalize() for t in scoring.LADDER_TIERS]
    assert "✓" not in got["markdown"] and "**Runs:**" not in got["markdown"]
    assert got["markdown"].split("\n\n")[-1] == "**Conversation:** New"
    balanced = _settings(scoring.Task("planning", "medium"))
    assert got["columns"] == balanced["columns"] and got["markdown"] == balanced["markdown"]
    assert not hasattr(scoring, "RUN_RULE") and not hasattr(scoring, "RUN_COLUMN")


def test_a_phase_sessions_quality_column_is_at_its_deepest_pinnable_rung() -> None:
    got = _settings(scoring.Task("planning", "high"), phase=True)
    quality = got["columns"]["quality"]
    # Codex's dial goes to `ultra`, Claude Code's to `max`: a roadmap pins
    # neither ultra nor Ultracode.
    assert quality["effort"] == "max"
    assert "**Runs:**" not in got["markdown"]


@pytest.mark.parametrize("state", ["tight", "exhausted"])
def test_the_table_outlives_a_pools_state(state: str) -> None:
    # The pool's state reaches the scorer …
    task = scoring.Task("planning", "medium")
    ranked = scoring.rank(task, _context(state), catalog=CATALOG, benchmarks=BENCH)
    assert {c.pool_state for c in ranked.candidates if c.provider == "anthropic"} == {state}
    neutral = scoring.rank(
        task, _context(state), catalog=CATALOG, benchmarks=BENCH, neutral_pools=True
    )
    assert {c.pool_state for c in neutral.candidates} == {"headroom"}
    # … but the roadmap's table is read as if every pool had headroom.
    assert _settings(task, _context(state)) == _settings(task, _context())


def _cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *args: str) -> str:
    monkeypatch.setattr(scoring._cost, "_load_catalog", lambda: CATALOG)
    monkeypatch.setattr(scoring, "_load_benchmarks", lambda: BENCH)
    ctx = tmp_path / "user-context.md"
    ctx.write_text(_context(), encoding="utf-8")
    result = CliRunner().invoke(cli, ["ladder", *args, "--user-context", str(ctx)])
    assert result.exit_code == 0, result.output
    return result.output


def test_ladder_prints_the_table_and_no_runs_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = _cli(tmp_path, monkeypatch, "--category", "planning", "--complexity", "medium")
    assert _cells(out.splitlines()[0]) == ["", "", "Cost", "Balanced", "Quality"]
    assert "**Runs:**" not in out and out.rstrip().endswith("**Conversation:** New")
    payload = json.loads(
        _cli(
            tmp_path,
            monkeypatch,
            "--category",
            "planning",
            "--complexity",
            "high",
            "--phase",
            "--output",
            "json",
        )
    )
    assert "runs" not in payload and set(payload["columns"]) == {
        "cost",
        "balanced",
        "quality",
    }


# reversi's Phase 31.6 Step 3 as roadmodel 0.2.93 wrote it (its Quality
# backup made None here).
RANKED_TABLE = """\
**Deploys:** CI → live on merge.

| Rank          | Cost              | Balanced           | Quality        |
| ------------- | ----------------- | ------------------ | -------------- |
| 1 · Pick      | GPT-6.1 Sol       | Gemini 4 Argon     | Opus 5.5       |
| Platform      | Codex             | Antigravity        | Claude Code    |
| Effort        | Intelligence High | Effort High        | Effort XHigh   |
| Thinking      | —                 | On                 | —              |
| AA Index      | 50.2              | 52.6               | 56             |
| 2 · Runner-up | Sonnet 5.5        | Opus 5.5           | Fable 5.1      |
| Platform      | Claude Code       | Claude Code        | Claude Code    |
| Effort        | Effort XHigh      | Effort High        | Effort XHigh   |
| Thinking      | —                 | —                  | —              |
| AA Index      | 51.9              | 53.6               | 53.2           |
| 3 · Backup    | Gemini 4 Argon    | GPT-6.1 Sol        | None           |
| Platform      | Antigravity       | Codex              | —              |
| Effort        | Effort High       | Intelligence XHigh | —              |
| Thinking      | On                | —                  | —              |
| AA Index      | 52.6              | 51                 | —              |
| Conversation  | **New**           | **New**            | **New**        |

**Runs:** Balanced — the user-context's Budget priority is `balanced`. If that
column's usage pool reads `tight` or `exhausted`, run the first of its Runner-up
and Backup whose pool has headroom; with neither, a `tight` column runs the Cost
column and an `exhausted` one its Backup.

**Model rationale:** unchanged.
"""

# The same ladder as 0.2.94 printed it.
RANKED_LISTS = """\
**Deploys:** CI → live on merge.

**Cost**

- Pick: **GPT-6.1 Sol** · Codex · Intelligence High · AA 50.2
- Runner-up: **Sonnet 5.5** · Claude Code · Effort XHigh · AA 51.9
- Backup: **Gemini 4 Argon** · Antigravity · Effort High · Thinking On · AA 52.6

**Balanced** — runs by default

- Pick: **Gemini 4 Argon** · Antigravity · Effort High · Thinking On · AA 52.6
- Runner-up: **Opus 5.5** · Claude Code · Effort High · AA 53.6
- Backup: **GPT-6.1 Sol** · Codex · Intelligence XHigh · AA 51

**Quality**

- Pick: **Opus 5.5** · Claude Code · Effort XHigh · AA 56
- Runner-up: **Fable 5.1** · Claude Code
  · Effort XHigh · AA 53.2
- Backup: none

**Conversation:** New

**Runs:** Balanced — the user-context's Budget priority is `balanced`. If that
column's usage pool reads `tight` or `exhausted`, run the first of its Runner-up
and Backup whose pool has headroom; with neither, a `tight` column runs the Cost
column and an `exhausted` one its Backup.

**Model rationale:** unchanged.
"""


def _fake_price(name: str, word: str) -> tuple[float, bool] | None:
    """A price per name and level that tests can predict: unknown for a
    model named `Gone`, unmeasured at any level but High."""
    return None if name.startswith("Gone") else (len(name) + 0.5, word == "High")


def _priced(name: str, word: str) -> str:
    found = _fake_price(name, word)
    assert found is not None
    return ("" if found[1] else "≈") + f"${found[0]:.2f}/1M"


def test_relayout_turns_a_ranked_table_into_the_ladder_table() -> None:
    new, count, kept = ladder_layout.relayout(RANKED_TABLE, price=_fake_price)
    assert (count, kept) == (1, 0)
    head, cells = _tabled(new)
    assert head == ["", "", "Cost", "Balanced", "Quality"]
    assert cells["cost"]["Pick"] == {
        "Model": "**GPT-6.1 Sol**",
        "Platform": "Codex",
        "Level": "High",
        "ECI": "50.2",
        "Price": _priced("GPT-6.1 Sol", "High"),
    }
    assert cells["balanced"]["Backup"]["Level"] == "XHigh"
    assert cells["quality"]["Runner‑up"]["Price"] == _priced("Fable 5.1", "XHigh")
    assert cells["quality"]["Backup"]["Model"] == "none"
    # Everything around the ladder is kept but its Runs paragraph (a ladder
    # names no column to run), and Thinking has no row.
    assert new.startswith("**Deploys:** CI → live on merge.\n\n|")
    assert new.endswith("\n\n**Conversation:** New\n\n**Model rationale:** unchanged.\n")
    assert "**Runs:**" not in new and "Thinking" not in new
    assert "≈ estimated from the model's measured levels or its previous version's." in " ".join(
        new.split()
    )
    # A second pass finds nothing left to convert.
    assert ladder_layout.relayout(new, price=_fake_price) == (new, 0, 0)


def test_relayout_reads_the_lists_0_2_94_printed() -> None:
    """The lists carry the same values, wrapped lines included, and mark the
    column that runs on its heading."""
    from_lists = ladder_layout.relayout(RANKED_LISTS, price=_fake_price)
    assert from_lists == ladder_layout.relayout(RANKED_TABLE, price=_fake_price)


def test_relayout_reads_the_single_pick_ladders_older_releases_wrote() -> None:
    """0.2.86–0.2.92 ladders: a pick, and a backup in one cell or split into
    rows (0.2.93). The backup never carried an AA Index, so that group has no
    AA row; a model the catalog no longer carries has no price."""
    split = """\
| Setting       | Cost             | Balanced       | Quality        |
| ------------- | ---------------- | -------------- | -------------- |
| Model         | GPT-6.1 Sol      | Gemini 4 Argon | Gone 1         |
| Backup        | Sonnet 5.5       | Opus 5.5       | Gemini 4 Argon |
| Backup on     | Claude Code      | Claude Code    | Antigravity    |
| Backup effort | Effort Medium    | Effort High    | Effort High    |
| Platform      | Codex            | Antigravity    | Claude Code    |
| Effort        | Intelligence Low | Effort High    | Effort High    |
| AA Index      | 42.1             | 52.6           | 53.6           |
| Thinking      | —                | On             | —              |
| Conversation  | **New**          | **New**        | **New**        |

**Runs:** Quality — a phase-roadmap session runs Quality (quality first)."""
    new, count, _ = ladder_layout.relayout(split, price=_fake_price)
    assert count == 1
    head, cells = _tabled(new)
    assert head == ["", "", "Cost", "Balanced", "Quality"]
    assert list(cells["cost"]) == ["Pick", "Backup"]
    assert cells["cost"]["Backup"] == {
        "Model": "**Sonnet 5.5**",
        "Platform": "Claude Code",
        "Level": "Medium",
        "Price": _priced("Sonnet 5.5", "Medium"),
    }
    assert cells["quality"]["Pick"]["Price"] == "—"
    one_cell = """\
| Setting      | Cost                                   | Balanced             | Quality     |
| ------------ | -------------------------------------- | -------------------- | ----------- |
| Model        | GPT-6.1 Sol                            | Composer 2           | Opus 5.5    |
| Backup       | Sonnet 5.5 — Claude Code · Effort High | GPT-6.1 Sol — Cursor | None        |
| Platform     | Codex                                  | Cursor               | Claude Code |
| Effort       | Intelligence Medium                    | —                    | Effort Max  |
| Thinking     | —                                      | —                    | —           |
| Conversation | **New**                                | **New**              | **New**     |
"""
    _, cells = _tabled(ladder_layout.relayout(one_cell, price=_fake_price)[0])
    assert cells["cost"]["Backup"]["Level"] == "High"
    assert cells["balanced"]["Pick"]["Level"] == "—"
    assert cells["balanced"]["Backup"]["Platform"] == "Cursor"
    assert cells["quality"]["Backup"]["Model"] == "none"
    assert cells["quality"]["Pick"]["Level"] == "Max"


def test_relayout_keeps_the_ladder_of_a_step_that_ran_or_runs() -> None:
    """A Complete step's ladder is the record of what ran, an In progress
    one's is what an agent is running, and a written phase's records what
    wrote its roadmap: all stay as written."""
    table = RANKED_TABLE[RANKED_TABLE.index("| Rank") : RANKED_TABLE.index("**Runs:**")]
    doc = "\n\n".join(
        [
            "## Step 1 — Done ✅",
            "**Status:** Complete — PR #1",
            table,
            "## Step 2 — Running",
            "**Status:** In progress — PR #2",
            table,
            "## Step 3 — Next",
            "**Status:** Not started",
            table,
        ]
    )
    new, count, kept = ladder_layout.relayout(doc, price=_fake_price)
    assert (count, kept) == (1, 2)
    assert new.count("| Rank ") == 2 and new.split("## Step 3")[1].count("| Rank ") == 0
    phases = "\n\n".join(
        ["### Phase 4: Written", "**Status:** Not started", table]
        + ["### Phase 5: Later", "**Status:** Not started", table]
    )
    new, count, kept = ladder_layout.relayout(
        phases, price=_fake_price, phase_written=lambda p: p == "4"
    )
    assert (count, kept) == (1, 1)
    assert new.split("### Phase 5")[0].count("| Rank ") == 1


def test_relayout_drops_the_runs_line_of_a_step_not_yet_run() -> None:
    """The operator picks the option (2026-10-29): a ladder names no column
    to run. The Runs paragraph goes under a step not yet run, its table
    current or not, and stays under a step that ran, as the record."""
    table = _settings()["markdown"]
    runs = RANKED_TABLE[
        RANKED_TABLE.index("**Runs:**") : RANKED_TABLE.index("\n\n**Model rationale:**")
    ]
    doc = "\n\n".join(
        [
            "## Step 1 — Done ✅",
            "**Status:** Complete — PR #1",
            table,
            runs,
            "**Model rationale:** ran.",
            "## Step 2 — Next",
            "**Status:** Not started",
            table,
            runs,
            "**Model rationale:** next.",
        ]
    )
    new, count, kept = ladder_layout.relayout(doc, price=_fake_price)
    assert (count, kept) == (1, 0)
    done, upcoming = new.split("## Step 2")
    assert done.count("**Runs:**") == 1
    assert "**Runs:**" not in upcoming
    assert upcoming.endswith("**Conversation:** New\n\n**Model rationale:** next.")
    assert ladder_layout.relayout(new, price=_fake_price) == (new, 0, 0)


def test_relayout_leaves_a_table_it_does_not_know() -> None:
    odd = RANKED_TABLE.replace(
        "| Thinking      | —                 | On ", "| Speed         | —                 | On ", 1
    )
    runs = odd[odd.index("**Runs:**") : odd.index("**Model rationale:**")]
    # The table stays as written; only the Runs paragraph under it goes.
    assert ladder_layout.relayout(odd) == (odd.replace(runs, ""), 1, 0)
    assert ladder_layout.relayout(odd.replace(runs, "")) == (odd.replace(runs, ""), 0, 0)
    other = "| Item | Cost |\n| --- | --- |\n| EIN | $0 |\n"
    assert ladder_layout.relayout(other) == (other, 0, 0)


def test_relayout_command_prices_from_the_catalog_and_checks(tmp_path: Path) -> None:
    # The recorded table's models have left the catalog or will: price one in it.
    priced = models_on("claude-code")[0]["name"]
    table = RANKED_TABLE[RANKED_TABLE.index("| Rank") :].replace("Opus 5.5", priced)
    roadmap = tmp_path / "ROADMAP.md"
    roadmap.write_text(
        f"### Phase 4: Written\n\n{table}\n### Phase 5: Later\n\n{table}", encoding="utf-8"
    )
    (tmp_path / "phase04-roadmap.md").write_text("# Phase 4\n", encoding="utf-8")
    before = roadmap.read_text(encoding="utf-8")
    check = CliRunner().invoke(cli, ["relayout", "--check", str(roadmap)])
    assert check.exit_code == 1 and "1 converted, 1 kept" in check.output
    assert roadmap.read_text(encoding="utf-8") == before
    done = CliRunner().invoke(cli, ["relayout", str(roadmap)])
    assert done.exit_code == 0, done.output
    after = roadmap.read_text(encoding="utf-8")
    later = after.split("### Phase 5")[1]
    assert "| Rank " in after.split("### Phase 5")[0] and "| Rank " not in later
    assert "/1M" in later
    again = CliRunner().invoke(cli, ["relayout", "--check", str(roadmap)])
    assert again.exit_code == 0 and "0 converted, 1 kept" in again.output


def _rerank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str, *args: str
) -> tuple[Any, str]:
    monkeypatch.setattr(scoring._cost, "_load_catalog", lambda: CATALOG)
    monkeypatch.setattr(scoring, "_load_benchmarks", lambda: BENCH)
    ctx = tmp_path / "user-context.md"
    ctx.write_text(_context(), encoding="utf-8")
    roadmap = tmp_path / "phase09-roadmap.md"
    roadmap.write_text(text, encoding="utf-8")
    result = CliRunner().invoke(cli, ["rerank", *args, "--user-context", str(ctx), str(roadmap)])
    return result, roadmap.read_text(encoding="utf-8")


def _stale(markdown: str) -> str:
    """``markdown`` as an older release ranked it: its Runner-up and Backup
    groups' Model rows swapped."""
    lines = markdown.split("\n")
    rows = [i for i, ln in enumerate(lines) if ln.startswith("|") and _cells(ln)[1:2] == ["Model"]]
    lines[rows[1]], lines[rows[2]] = lines[rows[2]], lines[rows[1]]
    return "\n".join(lines)


def _step(n: int, status: str, ladder: str) -> str:
    return f"## Step {n} — Work\n\n**Status:** {status}\n\n{ladder}\n\n**Model rationale:** kept.\n"


def test_rerank_gives_a_not_started_steps_ladder_this_releases_ranks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-10-25: Runner-up and Backup changed meaning (three makers). The
    note names the classification, so the ladder is re-ranked without anyone
    re-reading the step; a Complete step keeps the ladder that ran."""
    fresh = _settings()["markdown"]
    suggestion = (
        "**When to run:** After Step 1 is complete. Can run alongside Step 3.\n\n"
        "**Suggested command**\n\n`/roadmap-step 2 2 --worktree`"
    )
    doc = (
        _step(1, "Complete — PR #1", _stale(fresh))
        + "\n"
        + _step(2, "Not started", _stale(fresh) + "\n\n" + suggestion)
    )
    result, after = _rerank(tmp_path, monkeypatch, doc)
    assert result.exit_code == 0, result.output
    assert "1 re-ranked, 0 unchanged, 1 kept, 0 unresolved" in result.output
    done, todo = after.split("## Step 2")
    assert _stale(fresh) in done
    assert fresh in todo
    # The line names each changed rank, never a reason (0.2.108).
    note = " ".join(todo.split())
    assert "(rerank, roadmodel " in note
    assert "Runner-up was" in note or "Backup was" in note
    assert "makers other than" not in note
    assert todo.endswith(suggestion + "\n\n**Model rationale:** kept.\n")
    again, same = _rerank(tmp_path, monkeypatch, after, "--check")
    assert again.exit_code == 0 and "0 re-ranked, 1 unchanged" in again.output
    assert same == after


def test_rerank_names_each_column_whose_pick_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ladder names no column to run (2026-10-29), so the `Settings
    updated` line names every column whose Pick changed, and only those."""
    fresh = _settings()["markdown"]
    _, cells = _tabled(fresh)
    lines = fresh.split("\n")
    row = next(i for i, ln in enumerate(lines) if _cells(ln)[:2] == ["**Pick**", "Model"])
    head, field, cost, balanced, quality = _cells(lines[row])
    assert cost != quality, "the fixture's Cost and Quality Picks differ"
    lines[row] = "| " + " | ".join([head, field, quality, balanced, cost]) + " |"
    result, after = _rerank(tmp_path, monkeypatch, _step(2, "Not started", "\n".join(lines)))
    assert result.exit_code == 0 and "1 re-ranked" in result.output, result.output
    assert fresh in after
    level = {t: cells[t]["Pick"]["Level"] for t in ("cost", "quality")}
    assert (
        f"Cost Pick was {quality.strip('*')} · {level['cost']}; "
        f"Quality Pick was {cost.strip('*')} · {level['quality']}"
    ) in " ".join(after.split())
    assert "three makers" not in after
    assert "Balanced Pick was" not in after


def _suggested(tier: str, rank: str) -> str:
    return scoring.suggested_line(_settings(), tier, rank)


def test_the_suggested_line_names_an_option_by_its_column_and_rank() -> None:
    column = _settings()["columns"]["quality"]
    assert _suggested("quality", "pick") == (
        f"**Suggested:** {column['model']} · {column['level_cell']} on {column['platform']}"
        " (Quality Pick)"
    )
    runner_up = column["runner_up"]
    assert _suggested("quality", "runner_up").startswith(f"**Suggested:** {runner_up['model']} ·")
    assert _suggested("quality", "runner_up").endswith("(Quality Runner-up)")
    # A surface with no dial has no level to name, and an empty rank gives way
    # to its column's Pick.
    bare = ladder_layout.Option(model="Composer", platform="Cursor")
    assert ladder_layout.suggested_line(bare, "cost", "backup") == (
        "**Suggested:** Composer on Cursor (Cost Backup)"
    )
    settings = _settings()
    settings["columns"]["cost"] = {**settings["columns"]["cost"], "backup": None}
    assert scoring.suggested_line(settings, "cost", "backup") == _suggested("cost", "pick")


def test_rerank_moves_the_suggested_line_with_the_cell_it_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line keeps its column and rank and takes the model that stands
    there now; a Complete step's line is the record of what it suggested."""
    fresh = _settings()["markdown"]
    old = "**Suggested:** Gone · Low on Nowhere (Quality Runner-up)"
    ladder = f"{old}\n\n{_stale(fresh)}"
    doc = _step(1, "Complete — PR #1", ladder) + "\n" + _step(2, "Not started", ladder)
    result, after = _rerank(tmp_path, monkeypatch, doc)
    assert result.exit_code == 0, result.output
    assert "1 re-ranked, 0 unchanged, 1 kept, 0 unresolved, 1 Suggested written" in result.output
    done, todo = after.split("## Step 2")
    assert ladder in done
    assert old not in todo and todo.count("**Suggested:**") == 1
    assert f"\n\n{_suggested('quality', 'runner_up')}\n\n{fresh}\n" in todo
    again, same = _rerank(tmp_path, monkeypatch, after, "--check")
    assert again.exit_code == 0 and same == after, again.output


def test_rerank_writes_the_suggested_line_its_rationale_already_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A roadmap written before the line says which option fits best only in
    its rationale. Its line is written from there even where no rank changed;
    a ladder whose rationale names none is listed, never guessed."""
    fresh = _settings()["markdown"]
    named = _step(2, "Not started", fresh).replace(
        "kept.", "Medium planning. On the step alone, the\nBalanced Pick fits best: it is enough."
    )
    doc = named + "\n" + _step(3, "Not started", fresh)
    checked, same = _rerank(tmp_path, monkeypatch, doc, "--check")
    assert checked.exit_code == 1 and same == doc
    result, after = _rerank(tmp_path, monkeypatch, doc)
    assert result.exit_code == 0, result.output
    assert "0 re-ranked, 2 unchanged, 0 kept, 0 unresolved, 1 Suggested written" in result.output
    assert "phase09-roadmap.md: Step 3; choose its best fit" in result.output
    assert "phase09-roadmap.md: Step 2; choose" not in result.output
    line = _suggested("balanced", "pick")
    assert after == doc.replace(fresh, f"{line}\n\n{fresh}", 1)
    again, unmoved = _rerank(tmp_path, monkeypatch, after)
    assert again.exit_code == 0 and unmoved == after
    assert "Suggested written" not in again.output


def test_rerank_infers_a_classification_from_the_picks_or_takes_a_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 0.2.95 table names no classification. Where only one ranking fits
    its Picks it is re-ranked; where several classifications rank it alike,
    the note names none of them; a --hint names one; Picks no classification
    reproduces are reported and left."""
    fresh = _settings()["markdown"]
    unnamed = _stale(fresh).replace("Ranked for planning, medium complexity. ", "")
    result, after = _rerank(tmp_path, monkeypatch, _step(3, "Not started", unnamed))
    assert result.exit_code == 0 and "1 re-ranked" in result.output, result.output
    # The fixture's letters are alike in every category: the ranks match,
    # but no single classification can be named.
    assert "Ranked for" not in after
    result, after = _rerank(
        tmp_path,
        monkeypatch,
        _step(3, "Not started", unnamed),
        "--hint",
        "phase09-roadmap.md:Step 3=planning/medium",
    )
    assert "Ranked for planning, medium complexity." in " ".join(after.split())
    gone = unnamed.replace("**Opus**", "**Gone**", 1).replace("**Astra**", "**Gone**", 1)
    result, after = _rerank(tmp_path, monkeypatch, _step(4, "Not started", gone), "--check")
    assert "0 re-ranked, 0 unchanged, 0 kept, 1 unresolved" in result.output
    assert "Step 4 — no classification reproduces its Picks" in result.output


def _selector(models: list[str], methods: dict[str, list[str]]) -> str:
    els = "\n".join(f'<model id="{m}" name="{m}" input-price-per-1m="$1.00"/>' for m in models)
    meths = "\n".join(
        f'<method id="{mid}" name="{mid}" supports-models="{",".join(ids)}"/>'
        for mid, ids in methods.items()
    )
    return (
        f"<model-options>\n{els}\n</model-options>\n<access-methods>\n{meths}\n</access-methods>\n"
    )


def test_engines_see_only_the_latest_version_on_each_method() -> None:
    text = _selector(
        ["gpt-5.6-sol", "gpt-6-sol", "gpt-6.1-sol", "gpt-6-luna"],
        {
            "codex-cli": ["gpt-6-sol", "gpt-6.1-sol", "gpt-6-luna"],
            "chatgpt-app": ["gpt-5.6-sol", "gpt-6-sol"],
        },
    )
    out = recommend.selector_for_engine(text)
    assert 'id="codex-cli" name="codex-cli" supports-models="gpt-6.1-sol,gpt-6-luna"' in out
    # GPT-6 Sol stays where GPT-6.1 Sol is not offered, and displaces 5.6 there.
    assert 'id="chatgpt-app" name="chatgpt-app" supports-models="gpt-6-sol"' in out
    assert '<model id="gpt-5.6-sol"' not in out  # offered nowhere now
    assert '<model id="gpt-6-sol"' in out


def test_a_benched_newer_version_keeps_the_older_one_for_engines() -> None:
    text = _selector(["gpt-6-sol", "gpt-6.1-sol"], {"codex-cli": ["gpt-6-sol", "gpt-6.1-sol"]})
    out = recommend.selector_for_engine(text, ["gpt-6.1-sol"])
    assert 'supports-models="gpt-6-sol,gpt-6.1-sol"' in out


# A ladder as 0.2.95–0.2.97 printed it: each rank on a row of its own over
# fields indented with `&nbsp;`, which some viewers draw as a blob.
INDENTED = """\
## Step 1 — Done ✅

**Status:** Complete — PR #1

|                                  | Cost         | Balanced ✓   | Quality      |
| -------------------------------- | ------------ | ------------ | ------------ |
| **Pick**                         |              |              |              |
| &nbsp;&nbsp;&nbsp;&nbsp;Model    | **Sonnet**   | **Opus**     | **Opus**     |
| &nbsp;&nbsp;&nbsp;&nbsp;Platform | Claude Code  | Claude Code  | Claude Code  |
| &nbsp;&nbsp;&nbsp;&nbsp;Level    | High         | High         | XHigh        |
| &nbsp;&nbsp;&nbsp;&nbsp;AA       | 55           | 58           | not measured |
| &nbsp;&nbsp;&nbsp;&nbsp;Price    | $4.00/1M     | $8.00/1M*    | $12.80/1M    |
| **Backup**                       |              |              |              |
| &nbsp;&nbsp;&nbsp;&nbsp;Model    | **Luna**     | none         | **Opus**     |
| &nbsp;&nbsp;&nbsp;&nbsp;Platform | Codex        | —            | Claude Code  |
| &nbsp;&nbsp;&nbsp;&nbsp;Level    | Medium       | —            | High ↓       |
| &nbsp;&nbsp;&nbsp;&nbsp;Price    | $0.30/1M     | —            | $8.00/1M     |

Ranked for planning, medium complexity. ✓ runs by default. ↓ the Pick one
level lower: no other maker is funded, and a lower level uses less of a tight
pool. Price: list $ per 1M tokens (3 in : 1 out) × the tokens the model uses at
that level; * token use not yet measured, a typical model's at that level
assumed.

**Conversation:** Continue

**Runs:** Balanced — the user-context's Budget priority is `balanced`.

> Ran 2026-10-20: Balanced Pick — Opus · High.
"""


def test_relayout_moves_an_indented_ladder_to_the_rank_column_even_when_complete() -> None:
    """The `&nbsp;` indent drew a blob in some viewers (2026-10-25), and 0.2.98
    carried ✓ in the column header and note. Both fixes change no value, so
    they reach a Complete step too: every cell, the ↓ mark and an estimated
    price (`*`, written `≈` since 0.2.107), the note's classification and the
    Conversation value are kept, and the Runs and `> Ran` lines stay below it."""
    new, count, kept = ladder_layout.relayout(INDENTED)
    assert (count, kept) == (1, 0)
    assert "&nbsp;" not in new and "✓" not in new
    head, cells = _tabled(new)
    assert head == ["", "", "Cost", "Balanced", "Quality"]
    assert cells["quality"]["Pick"] == {
        "Model": "**Opus**",
        "Platform": "Claude Code",
        "Level": "XHigh",
        "ECI": "not measured",
        "Price": "$12.80/1M",
    }
    assert cells["balanced"]["Pick"]["Price"] == "≈$8.00/1M"
    assert cells["quality"]["Backup"]["Level"] == "High ↓"
    assert cells["balanced"]["Backup"]["Model"] == "none"
    assert "ECI" not in cells["cost"]["Backup"]
    flat = " ".join(new.split())
    assert "Ranked for planning, medium complexity. ↓ the Pick" in flat
    assert "\n**Conversation:** Continue\n\n**Runs:** Balanced" in new
    assert new.endswith("> Ran 2026-10-20: Balanced Pick — Opus · High.\n")
    assert ladder_layout.relayout(new) == (new, 0, 0)
    # A 0.2.98 table with the rank column but still carrying ✓ is stripped too.
    with_checkmark = new.replace("| Balanced     |", "| Balanced ✓   |").replace(
        "Ranked for planning, medium complexity.",
        "Ranked for planning, medium complexity. ✓ runs by default.",
    )
    assert ladder_layout.relayout(with_checkmark) == (new, 1, 0)


def test_a_maker_ranks_its_cheaper_model_when_a_dearer_one_is_within_noise() -> None:
    """2026-10-26: when settings_ladder excluded the upper makers to rank the
    third maker (OpenAI), ladder() picked GPT-6 Astra ($16.36/1M, AA 52.4) over
    GPT-6.1 Sol ($4.00/1M, AA 51.0) on Quality, even though the 1.4-point AA
    gap is within the noise band. A cheaper model the evidence cannot tell from
    the strongest wins; tests/test_ladder_frontier.py covers two makers."""
    catalog = {
        **GOOGLE,
        "models": [*GOOGLE["models"], _model("sol", "Sol", 1.25, 10.0, "S", "openai")],
        "access_methods": [
            {**a, "supports_models": [*a["supports_models"], "sol"]}
            if a["id"] == "codex-cli"
            else a
            for a in GOOGLE["access_methods"]
        ],
    }
    text = _context().replace(
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |",
        "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |\n"
        "| Google AI Pro ($20) | $20 | Google | Antigravity |",
    )
    bench = {**BENCH, "argon": _aa(54), "sol": _aa(51)}
    for task in (
        scoring.Task("planning", "medium"),
        scoring.Task("planning", "high", True),
    ):
        got = scoring.settings_ladder(task, text, catalog=catalog, benchmarks=bench)
        assert got is not None
        assert got["columns"]["quality"]["backup"]["model_id"] == "sol"


def _multi_surface_google_catalog() -> tuple[dict[str, Any], dict[str, Any]]:
    """Catalog with agent subscriptions (Claude Code, Codex, Antigravity) plus
    non-agent / per-token surfaces (Google AI Studio API, Gemini CLI, Gemini
    web, ChatGPT web) and a flagship Google model absent from Antigravity."""
    tiers = [
        t
        for t in GOOGLE["subscription_tiers"]
        if t["tier"] not in {"ChatGPT Pro ($100)", "Google AI Pro ($20)"}
    ]
    catalog = {
        **GOOGLE,
        "models": [
            *GOOGLE["models"],
            _model("carbon", "Carbon", 2.0, 10.0, "S", "google"),
        ],
        "access_methods": [
            *GOOGLE["access_methods"],
            {
                "id": "google-api",
                "name": "Google AI Studio API",
                "provider": "google",
                "provider_jurisdiction": "us",
                "billing": "per-token",
                "supports_models": ["argon", "carbon"],
                "effort_levels": ["low", "medium", "high", "xhigh"],
            },
            {
                "id": "gemini-cli",
                "name": "Gemini CLI",
                "provider": "google",
                "provider_jurisdiction": "us",
                "billing": "per-token",
                "supports_models": ["argon", "carbon"],
            },
            {
                "id": "gemini-app",
                "name": "Gemini (web / app)",
                "provider": "google",
                "provider_jurisdiction": "us",
                "billing": "subscription-included",
                "supports_models": ["argon", "carbon"],
            },
            {
                "id": "chatgpt-app",
                "name": "ChatGPT (web / desktop)",
                "provider": "openai",
                "provider_jurisdiction": "us",
                "billing": "subscription-included",
                "supports_models": ["lite", "luna", "astra"],
            },
        ],
        "subscription_tiers": [
            *tiers,
            {
                "provider": "OpenAI",
                "tier": "ChatGPT Pro ($100)",
                "monthly_usd": 100.0,
                "surface_funded": ["codex-cli", "chatgpt-app"],
            },
            {
                "provider": "Google",
                "tier": "Google AI Pro ($20)",
                "monthly_usd": 20.0,
                "surface_funded": ["antigravity", "gemini-app"],
            },
        ],
    }
    bench = {**BENCH, "argon": _aa(54), "carbon": _aa(57)}
    return catalog, bench


def _three_sub_with_google_key_context() -> str:
    return (
        _context().replace(
            "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |",
            "| ChatGPT Pro ($100) | $100 | OpenAI | Codex |\n"
            "| Google AI Pro ($20) | $20 | Google | Antigravity |",
        )
        + "\n## Active API keys\n\n| Provider | Key present | Notes |\n"
        "| --- | --- | --- |\n| Google | Yes | |\n"
    )


def test_settings_ladder_defaults_to_funded_coding_agent_surfaces() -> None:
    """When platforms.roadmap is omitted and the user funds coding-agent
    subscriptions, settings_ladder sticks to those subscription-funded agent
    surfaces (never spilling onto gemini-app, chatgpt-app, google-api, or
    gemini-cli) while rank() still keeps API paths reachable."""
    catalog, bench = _multi_surface_google_catalog()
    text = _three_sub_with_google_key_context()
    got = scoring.settings_ladder(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert got is not None
    allowed_names = {"Claude Code", "Codex", "Antigravity"}
    for col in got["columns"].values():
        for opt in _options(col):
            assert opt is not None
            assert opt["platform"] in allowed_names
            assert opt["model_id"] != "carbon"
    # Direct rank() for automated tasks still reaches the API-only flagship.
    ranked = scoring.rank(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    carbon = next(c for c in ranked.candidates if c.model_id == "carbon")
    assert carbon.platform_id in {"gemini-app", "gemini-cli", "google-api"}


def test_settings_ladder_honors_explicit_platforms_roadmap_and_interacts_with_allowed_excluded() -> (
    None
):
    catalog, bench = _multi_surface_google_catalog()
    base = _three_sub_with_google_key_context()

    # 1. Explicit platforms.roadmap can admit an API method (e.g. google-api).
    with_api = base + "\nplatforms.roadmap: claude-code, codex-cli, google-api\n"
    got_api = scoring.settings_ladder(PLANNING_MEDIUM, with_api, catalog=catalog, benchmarks=bench)
    assert got_api is not None
    platforms_seen = {
        opt["platform_id"]
        for col in got_api["columns"].values()
        for opt in _options(col)
        if opt is not None
    }
    assert platforms_seen <= {"claude-code", "codex-cli", "google-api"}
    assert "google-api" in platforms_seen

    # 2. Explicit platforms.roadmap can narrow to a subset (no antigravity).
    subset = base + "\nplatforms.roadmap: claude-code, codex-cli\n"
    got_sub = scoring.settings_ladder(PLANNING_MEDIUM, subset, catalog=catalog, benchmarks=bench)
    assert got_sub is not None
    assert all(
        opt["platform_id"] in {"claude-code", "codex-cli"}
        for col in got_sub["columns"].values()
        for opt in _options(col)
        if opt is not None
    )

    # 3. Respects platforms.excluded.
    excl = (
        base
        + "\nplatforms.roadmap: claude-code, codex-cli, antigravity\nplatforms.excluded: codex-cli\n"
    )
    got_excl = scoring.settings_ladder(PLANNING_MEDIUM, excl, catalog=catalog, benchmarks=bench)
    assert got_excl is not None
    assert all(
        opt["platform_id"] != "codex-cli"
        for col in got_excl["columns"].values()
        for opt in _options(col)
        if opt is not None
    )

    # 4. Disjoint platforms.allowed & platforms.roadmap yields None (never allows all).
    disjoint = base + "\nplatforms.allowed: google-api\nplatforms.roadmap: claude-code\n"
    assert (
        scoring.settings_ladder(PLANNING_MEDIUM, disjoint, catalog=catalog, benchmarks=bench)
        is None
    )

    # 5. Unknown-only platforms.roadmap ids fall back safely to funded agent default.
    unknown = base + "\nplatforms.roadmap: no-such-platform\n"
    got_unk = scoring.settings_ladder(PLANNING_MEDIUM, unknown, catalog=catalog, benchmarks=bench)
    assert got_unk is not None
    assert all(
        opt["platform_id"] in {"claude-code", "codex-cli", "antigravity"}
        for col in got_unk["columns"].values()
        for opt in _options(col)
        if opt is not None
    )


def test_settings_ladder_falls_back_when_no_agent_subscription_is_funded() -> None:
    catalog, bench = _multi_surface_google_catalog()
    api_only = (
        "# User Context\n\n## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n"
        "| --- | --- | --- | --- |\n\n"
        "## Active API keys\n\n| Provider | Key present | Notes |\n| --- | --- | --- |\n"
        "| Google | Yes | |\n"
    )
    got_api_only = scoring.settings_ladder(
        PLANNING_MEDIUM, api_only, catalog=catalog, benchmarks=bench
    )
    assert got_api_only is not None
    got_empty = scoring.settings_ladder(PLANNING_MEDIUM, "", catalog=catalog, benchmarks=bench)
    assert got_empty is not None


def test_a_roadmaps_settings_are_the_ranked_columns_at_headroom_on_its_surfaces() -> None:
    """settings_ladder is ranked_columns read with every pool at headroom on
    the roadmap's coding-agent surfaces, so the two can never drift."""
    catalog, bench = _multi_surface_google_catalog()
    text = _three_sub_with_google_key_context()
    got = scoring.settings_ladder(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    ranked = scoring.ranked_columns(
        PLANNING_MEDIUM,
        text,
        neutral_pools=True,
        allowed_platforms=scoring._roadmap_allowed_platforms(text, catalog),
        catalog=catalog,
        benchmarks=bench,
    )
    assert got is not None and ranked is not None
    assert got["columns"] == ranked.columns


def test_ranked_columns_rank_every_platform_the_operator_reaches() -> None:
    """/recommend's ladder (2026-11-23): the same three ranks from three
    makers, read on every platform the operator can reach, API keys and chat
    apps included, where a roadmap's Settings stay on the coding agents."""
    catalog, bench = _multi_surface_google_catalog()
    text = _three_sub_with_google_key_context()
    ranked = scoring.ranked_columns(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert ranked is not None
    lad, columns = ranked.ladder, ranked.columns
    plain = scoring.ladder(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert plain is not None
    makers = {m["id"]: m["provider"] for m in catalog["models"]}
    for tier in scoring.LADDER_TIERS:
        col = columns[tier]
        # The Pick is the ladder's own rung, at the level it sets.
        rung = plain.rungs[tier]
        assert lad.rungs[tier] == rung
        assert (col["model_id"], col["platform_id"], col["effort"]) == (
            rung.candidate.model_id,
            rung.candidate.platform_id,
            scoring.normalize_level(rung.level),
        )
        ranks = [o for o in _options(col) if o is not None and not o["stepped_down"]]
        assert len({makers[o["model_id"]] for o in ranks}) == len(ranks)
    # Carbon runs only outside the coding agents: a roadmap's ladder leaves it
    # out, and /recommend's can rank it.
    reached = {o["model_id"] for col in columns.values() for o in _options(col) if o is not None}
    assert "carbon" in reached
    roadmap = scoring.settings_ladder(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert roadmap is not None
    assert "carbon" not in {
        o["model_id"] for col in roadmap["columns"].values() for o in _options(col) if o is not None
    }


def test_ranked_columns_read_the_pools_as_they_stand() -> None:
    """A roadmap's Settings ignore a pool's state; /recommend's ranks follow
    the ladder its picks are read from, which does not."""
    task = scoring.Task("planning", "medium")
    for state in ("tight", "exhausted"):
        live = scoring.ladder(task, _context(state), catalog=CATALOG, benchmarks=BENCH)
        ranked = scoring.ranked_columns(task, _context(state), catalog=CATALOG, benchmarks=BENCH)
        assert live is not None and ranked is not None
        for tier in scoring.LADDER_TIERS:
            rung = live.rungs[tier]
            assert (ranked.columns[tier]["model_id"], ranked.columns[tier]["effort"]) == (
                rung.candidate.model_id,
                scoring.normalize_level(rung.level),
            )


def test_ranked_columns_need_a_frontier() -> None:
    assert (
        scoring.ranked_columns(PLANNING_MEDIUM, _context(), catalog=CATALOG, benchmarks={}) is None
    )


def test_ranked_columns_carry_every_setting_the_ladder_weighed() -> None:
    """The points a page plots (2026-11-23): each pool model at each effort the
    task may run, so the frontier drawn over them is the one the picks were
    read from, and a pick sits where the ladder found it."""
    catalog, bench = _multi_surface_google_catalog()
    text = _three_sub_with_google_key_context()
    ranked = scoring.ranked_columns(PLANNING_MEDIUM, text, catalog=catalog, benchmarks=bench)
    assert ranked is not None
    lad, points = ranked.ladder, ranked.points
    assert points == scoring.ladder_points(lad, bench)
    assert len(points) == len(
        [c for c in lad.settings if scoring._candidate_aa(c, bench) is not None]
    )
    by_key = {(p["model_id"], p["effort"]): p for p in points}
    assert mine_frontier(points) == [
        (f.candidate.model_id, f.candidate.evidence_level) for f in lad.points
    ]
    # Every pick is one of them, at the price the frontier places it at and
    # meeting the task's bar.
    for rung in lad.rungs.values():
        c = rung.candidate
        point = by_key[(c.model_id, c.evidence_level)]
        assert point["price_usd_per_1m"] == scoring.frontier_price(c)
        assert point["adequate"] is True
        assert point["platform_id"] == c.platform_id
    assert {p["adequate"] for p in points} <= {True, False}


def mine_frontier(points: list[dict[str, Any]]) -> list[tuple[str, str | None]]:
    """The frontier a page draws over ``points``: each where the scorer ranks
    it (its index less its margin), cheapest first, keeping every point that
    scores higher than all before it."""
    best, out = float("-inf"), []
    for p in sorted(
        points,
        key=lambda p: (p["price_usd_per_1m"], -(p["aa_index"] - p["margin"]), p["model_id"]),
    ):
        if p["aa_index"] - p["margin"] > best:
            out.append((p["model_id"], p["effort"]))
            best = p["aa_index"] - p["margin"]
    return out


def test_a_point_prints_an_estimate_itself_and_says_how_far_below_it_ranks() -> None:
    """The scorer ranks an estimated index a margin below it; a ladder, and so
    a chart, prints the estimate, and the point carries the margin so the
    frontier a page draws is still the one the picks were read from."""
    bench = {
        **BENCH,
        # Sonnet stands on roadmodel's estimate of 55, ranked 2 points below it.
        "sonnet": {
            "evaluations": {"eci": 53.0},
            "estimated": {"penalty": 2.0},
        },
    }
    lad = scoring.ladder(PLANNING_MEDIUM, _context(), catalog=CATALOG, benchmarks=bench)
    assert lad is not None
    listed = scoring.ladder_points(lad, bench)
    points = {p["model_id"]: p for p in listed}
    assert (points["sonnet"]["aa_index"], points["sonnet"]["margin"]) == (55.0, 2.0)
    assert points["sonnet"]["estimated"] is True
    assert (points["opus"]["aa_index"], points["opus"]["margin"]) == (58, 0.0)
    assert points["opus"]["estimated"] is False
    # Drawn where each is ranked, the frontier is the ladder's own.
    assert mine_frontier(listed) == [
        (f.candidate.model_id, f.candidate.evidence_level) for f in lad.points
    ]


def test_a_rank_is_a_model_the_operator_can_run() -> None:
    """One plan, in a catalog that lists other makers' models too
    (2026-11-23: a Claude Max holder was ranked GPT-6.2 Sol on Codex). With
    the Pick's maker off the table the ladder reads the whole catalog, as it
    does for a caller who funds nothing; for an operator who funds something
    that is no rank of theirs, so the ranks are the Pick stepped down."""
    claude_only = _context().replace("| ChatGPT Pro ($100) | $100 | OpenAI | Codex |\n", "")
    assert "ChatGPT" not in claude_only
    ranked = scoring.ranked_columns(PLANNING_MEDIUM, claude_only, catalog=CATALOG, benchmarks=BENCH)
    assert ranked is not None
    makers = {m["id"]: m["provider"] for m in CATALOG["models"]}
    assert {makers[p["model_id"]] for p in ranked.points} == {"anthropic"}
    for col in ranked.columns.values():
        assert makers[col["model_id"]] == "anthropic"
        for option in (col["runner_up"], col["backup"]):
            if option is not None:
                assert option["stepped_down"] and option["model_id"] == col["model_id"]
    # A caller who funds nothing is ranked the whole catalog, every maker.
    anonymous = scoring.ranked_columns(PLANNING_MEDIUM, "", catalog=CATALOG, benchmarks=BENCH)
    assert anonymous is not None
    seen = {
        makers[o["model_id"]]
        for col in anonymous.columns.values()
        for o in _options(col)
        if o is not None and not o["stepped_down"]
    }
    assert seen == {"anthropic", "openai"}
