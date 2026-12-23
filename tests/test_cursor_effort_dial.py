"""Cursor's per-model effort dial in the catalog, the scorer and the display
(issue #1814).

Grok Build sets effort per model on Cursor: a model whose page lists levels
(Grok 4.7) runs at one of them, and one whose page lists none (Composer 2.5)
has no level to set. Cursor has no Thinking toggle. The X Subscription's Plus
plan fixes effort at one level (medium), which the catalog records as the
tier's ``fixed_effort``, so a Plus-funded pick runs there and nowhere else.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

from roadmodel import scoring
from roadmodel.recommend import _structured_settings

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))

import build_catalog  # noqa: E402

CATALOG = json.loads((REPO_ROOT / "docs" / "catalog.json").read_text(encoding="utf-8"))
METHODS = {m["id"]: m for m in CATALOG["access_methods"]}
TIERS = {t["tier"]: t for t in CATALOG["subscription_tiers"]}
SNAPSHOT = json.loads((UPDATE_DIR / "cursor-effort.json").read_text(encoding="utf-8"))
PLUS = "X Subscription Plus"
PLUS_LEVEL = SNAPSHOT["plan_effort"][PLUS]


def _only(tier: str, monthly: int) -> str:
    """A user context holding one Cursor plan and no API key."""
    return (
        "# User Context\n\n## Active subscriptions\n\n"
        "| Subscription | Monthly | Provider | What it pays for |\n| --- | --- | --- | --- |\n"
        f"| {tier} | ${monthly} | Cursor | pool |\n\n## Active API keys\n\n"
        "| Provider | Key present | Notes |\n| --- | --- | --- |\n"
        "| Anthropic | No | - |\n| OpenAI | No | - |\n"
    )


# --- the catalog ---------------------------------------------------------------


def test_cursor_carries_the_levels_and_defaults_grok_build_lists() -> None:
    cursor = METHODS["cursor"]
    # Cursor's page writes "Claude Opus 5.6" for the catalog's "Opus 5.6":
    # match names the way build_catalog does.
    key = build_catalog._name_key
    names = {m["id"]: key(m["name"]) for m in CATALOG["models"]}
    levels_by_name = {key(n): v for n, v in SNAPSHOT["per_model_effort"].items()}
    defaults_by_name = {key(n): v for n, v in SNAPSHOT["default_effort"].items()}
    assert cursor["effort_levels_by_model"]
    for model_id, levels in cursor["effort_levels_by_model"].items():
        assert levels == levels_by_name[names[model_id]], model_id
    for model_id, default in cursor["default_effort_by_model"].items():
        assert default == defaults_by_name[names[model_id]], model_id
    # A model whose page lists no levels gets no dial on Cursor.
    assert "composer-2.5" in cursor["supports_models"]
    assert "composer-2.5" not in cursor["effort_levels_by_model"]
    assert cursor["exposes_thinking"] == "yes"
    assert cursor["exposes_max_mode"] == "no"


def test_only_the_plan_that_fixes_effort_carries_fixed_effort() -> None:
    assert TIERS[PLUS]["fixed_effort"] == PLUS_LEVEL
    fixed = {name for name, tier in TIERS.items() if "fixed_effort" in tier}
    assert fixed == set(SNAPSHOT["plan_effort"])


def test_fixed_effort_fails_open_and_needs_a_single_surface(tmp_path: Path) -> None:
    def tiers() -> list[dict]:
        return [
            {"tier": PLUS, "surface_funded": ["cursor"]},
            {"tier": "X Subscription Premium", "surface_funded": ["cursor"]},
            {"tier": "Bundle", "surface_funded": ["cursor", "claude-code"]},
        ]

    # No snapshot, or one that does not parse: no plan is fixed.
    bare = tiers()
    build_catalog._attach_plan_efforts(bare, tmp_path)
    assert all("fixed_effort" not in t for t in bare)
    (tmp_path / "cursor-effort.json").write_text("not json")
    build_catalog._attach_plan_efforts(bare, tmp_path)
    assert all("fixed_effort" not in t for t in bare)

    # A word outside LEVEL_ORDER is never published, and a tier funding more
    # than the snapshot's surface is not fixed by it.
    (tmp_path / "cursor-effort.json").write_text(
        json.dumps(
            {
                "plan_effort": {
                    PLUS: "medium",
                    "X Subscription Premium": "turbo",
                    "Bundle": "medium",
                }
            }
        )
    )
    got = tiers()
    build_catalog._attach_plan_efforts(got, tmp_path)
    assert [t.get("fixed_effort") for t in got] == ["medium", None, None]


# --- the scorer ----------------------------------------------------------------


@pytest.mark.parametrize(
    "task", [scoring.Task("coding", "high"), scoring.Task("planning", "medium")]
)
def test_a_plus_funded_pick_runs_at_the_fixed_level(task: scoring.Task) -> None:
    lad = scoring.ladder(task, _only(PLUS, 8))
    assert lad is not None and lad.rungs, "Plus keeps a ladder though AA measured no fixed level"
    for rung in lad.rungs.values():
        c = rung.candidate
        assert c.platform_id == "cursor"
        if scoring.native_levels("cursor", c.model_id):
            assert c.fixed_effort == PLUS_LEVEL
            assert rung.native == PLUS_LEVEL
            assert scoring.candidate_levels(c, CATALOG) == [PLUS_LEVEL]
        else:
            assert c.fixed_effort is None and rung.native is None


def test_a_plan_that_does_not_fix_effort_leaves_the_dial_free() -> None:
    # A free dial is observable only on models that have one. Composer
    # legitimately wins every rung on some benchmark snapshots.
    tier = "X Subscription Premium"
    no_dial = [
        mid for mid in TIERS[tier]["models_included"] if not scoring.native_levels("cursor", mid)
    ]
    lad = scoring.ladder(
        scoring.Task("planning", "medium"), _only(tier, 30), unavailable_models=no_dial
    )
    assert lad is not None
    assert all(r.candidate.fixed_effort is None for r in lad.rungs.values())
    assert lad.rungs
    for r in lad.rungs.values():
        assert r.candidate.platform_id == "cursor"
        assert r.candidate.model_id in TIERS[tier]["models_included"]
        assert r.native is not None
        assert r.native in scoring.native_levels("cursor", r.candidate.model_id)


def _cursor_pick() -> scoring.Candidate:
    lad = scoring.ladder(scoring.Task("coding", "high"), _only("X Subscription Premium", 30))
    assert lad is not None
    return next(r.candidate for r in lad.rungs.values() if r.candidate.platform_id == "cursor")


def test_the_settings_cells_show_effort_only_where_the_model_has_a_dial() -> None:
    pick = _cursor_pick()
    with_dial = dataclasses.replace(pick, model_id="grok-4.7", model_name="Grok 4.7")
    without = dataclasses.replace(pick, model_id="composer-2.5", model_name="Composer 2.5")
    assert scoring._effort_cell(with_dial, "high", CATALOG) == "Effort High"
    assert scoring._effort_cell(without, "high", CATALOG) == "—"
    # Cursor has no Thinking toggle, for any model.
    assert scoring._thinking_cell(with_dial, CATALOG) == "—"
    assert scoring._thinking_cell(without, CATALOG) == "—"


def test_a_cursor_backup_names_its_dial_only_where_it_has_one() -> None:
    lad = scoring.ladder(scoring.Task("coding", "high"), _only(PLUS, 8))
    assert lad is not None
    backups = [r.backup for r in lad.rungs.values() if r.backup is not None]
    assert backups, "Plus offers a second pool model as the backup"
    for b in backups:
        cell = scoring.backup_cell(b)
        assert cell.startswith(f"{b.candidate.model_name} — Cursor")
        assert ("· Effort" in cell) == (b.native is not None)


# --- the display ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("Grok 4.7", {"effort": "High", "thinking": "On"}),
        ("Composer 2.5", {"thinking": "On"}),
    ],
)
def test_a_cursor_block_shows_effort_only_for_a_model_with_a_dial(
    model: str, expected: dict[str, str]
) -> None:
    block = {"platform": "Cursor", "model": model, "effort": "High", "thinking": "On"}
    assert _structured_settings(block) == expected


def test_a_cursor_block_never_shows_a_thinking_off() -> None:
    block = {"platform": "Cursor", "model": "Grok 4.7", "effort": "Low", "thinking": "Off"}
    assert _structured_settings(block) == {"effort": "Low", "thinking": "On"}
