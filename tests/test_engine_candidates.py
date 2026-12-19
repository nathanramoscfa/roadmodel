"""scripts/engine_candidates.py and the rules it applies (update/engine_rules.py):
the engine registry kept in step with the catalog. Candidates are current
models an operator provider serves on its API, affordable or the successor of
an engine's model; an engine whose model leaves the catalog is removed, its
references moved to its provider's cheapest evaluated current engine first."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "engine_candidates", REPO / "scripts" / "engine_candidates.py"
)
assert _spec is not None and _spec.loader is not None
ec = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ec)


def _model(mid: str, tier: str = "low", **extra: Any) -> dict[str, Any]:
    return {"id": mid, "name": mid.upper(), "tier_cost": tier, "superseded_by": None,
            "retires_on": None, **extra}  # fmt: skip


def _catalog() -> dict[str, Any]:
    return {
        "models": [
            _model("gpt-a", superseded_by="gpt-b", retires_on="2026-12-03"),
            _model("gpt-b"),
            _model("gpt-big", "very-high"),
            _model("gpt-mid", "medium"),
            _model("claude-4.5-haiku", superseded_by="claude-haiku-5-5", retires_on="2026-12-01"),
            _model("claude-haiku-5-5"),
            _model("claude-opus-5-5", "high"),
            _model("claude-opus-5-6", "high"),
            _model("gemini-x"),
        ],
        "access_methods": [
            {"id": "openai-api", "supports_models": ["gpt-a", "gpt-b", "gpt-big", "gpt-mid"]},
            {
                "id": "anthropic-api",
                "supports_models": ["claude-4.5-haiku", "claude-haiku-5-5", "claude-opus-5-5"],
            },
            # A model only a subscription surface serves is no API engine.
            {"id": "gemini-app", "supports_models": ["gemini-x"]},
        ],
    }


def _engine(hint: str, catalog_id: str, provider: str, menu: str | None = None) -> dict[str, Any]:
    return {"hint": hint, "catalog_id": catalog_id, "provider": provider,
            "model": hint.split("-", 1)[1], "menu": menu}  # fmt: skip


def _registry() -> dict[str, Any]:
    return {
        "default": "openai-gpt-b",
        "fallback_chain": ["openai-gpt-b", "anthropic-claude-haiku-4-5"],
        "visitor_defaults": {"openai": "openai-gpt-b", "anthropic": "anthropic-claude-haiku-4-5"},
        "engines": [
            _engine("openai-gpt-a", "gpt-a", "openai"),
            _engine("openai-gpt-b", "gpt-b", "openai", "invited"),
            _engine("anthropic-claude-haiku-4-5", "claude-4.5-haiku", "anthropic"),
            _engine("anthropic-claude-opus-5-5", "claude-opus-5-5", "anthropic", "founder"),
        ],
    }


def _evals(**cost: float) -> dict[str, Any]:
    return {
        "engines": {h: {"probes": 12, "passed": 12, "mean_cost_usd": c} for h, c in cost.items()}
    }


def test_provider_ids() -> None:
    assert ec.api_model("openai", "gpt-6.1-terra") == "gpt-6.1-terra"
    assert ec.api_model("google", "gemini-4-carbon") == "gemini-4-carbon"
    assert ec.api_model("anthropic", "claude-4.5-haiku") == "claude-haiku-4-5"
    assert ec.api_model("anthropic", "claude-fable-5.2") == "claude-fable-5-2"
    assert ec.api_model("anthropic", "claude-haiku-5-5") == "claude-haiku-5-5"
    assert ec.api_model("anthropic", "claude-opus-5") == "claude-opus-5"


def test_candidates_are_current_affordable_or_successor_models_on_an_operator_api() -> None:
    adds = {a["hint"]: a for a in ec.candidates(_catalog(), _registry())}
    # gpt-b has an engine; gpt-a has a successor; gpt-big is premium with no
    # engine to succeed; gemini-x has no API surface here; claude-opus-5-6 is
    # current but the Anthropic API does not list it.
    assert set(adds) == {"openai-gpt-mid", "anthropic-claude-haiku-5-5"}
    assert adds["openai-gpt-mid"]["reason"] == "current medium-cost model"
    haiku = adds["anthropic-claude-haiku-5-5"]
    # The predecessor by catalog id: the dated note quotes it, and the boundary
    # admits only that alphabet there (engine_rules.NOTE).
    assert haiku["reason"] == "successor of claude-4.5-haiku"
    assert haiku["menu"] is None
    assert {k: haiku[k] for k in ec.TEMPLATES["anthropic"]} == ec.TEMPLATES["anthropic"]
    assert haiku["model"] == "claude-haiku-5-5"


def test_a_premium_successor_is_a_candidate() -> None:
    catalog = _catalog()
    for m in catalog["models"]:
        if m["id"] == "claude-opus-5-5":
            m.update(superseded_by="claude-opus-5-6")
    catalog["access_methods"][1]["supports_models"].append("claude-opus-5-6")
    adds = {a["hint"]: a["reason"] for a in ec.candidates(catalog, _registry())}
    assert adds["anthropic-claude-opus-5-6"] == "successor of claude-opus-5-5"


def test_a_leaving_engine_is_replaced_by_its_providers_cheapest_evaluated_engine() -> None:
    evals = _evals(**{"anthropic-claude-opus-5-5": 0.067, "openai-gpt-b": 0.002})
    old = {r["hint"]: r for r in ec.stale(_catalog(), _registry(), evals)}
    assert old["openai-gpt-a"] == {
        "hint": "openai-gpt-a",
        "provider": "openai",
        "why": "leaves the catalog on 2026-12-03",
        "refs": [],
        "leaves": True,
        "replacement": None,
    }
    haiku = old["anthropic-claude-haiku-4-5"]
    assert haiku["refs"] == ["fallback_chain", "visitor_defaults.anthropic"]
    assert haiku["replacement"] == "anthropic-claude-opus-5-5"

    out = ec.apply(_registry(), [], list(old.values()), "2026-11-29")
    assert out["fallback_chain"] == ["openai-gpt-b", "anthropic-claude-opus-5-5"]
    assert out["visitor_defaults"]["anthropic"] == "anthropic-claude-opus-5-5"
    assert [e["hint"] for e in out["engines"]] == ["openai-gpt-b", "anthropic-claude-opus-5-5"]


def test_a_superseded_engine_that_stays_is_listed_not_removed() -> None:
    catalog = _catalog()
    catalog["models"][1]["superseded_by"] = "gpt-mid"  # gpt-b: no leave date
    evals = _evals(**{"anthropic-claude-opus-5-5": 0.067})
    old = {r["hint"]: r for r in ec.stale(catalog, _registry(), evals)}
    assert old["openai-gpt-b"]["leaves"] is False
    assert old["openai-gpt-b"]["why"] == "superseded by gpt-mid"
    out = ec.apply(_registry(), [], list(old.values()), "2026-11-29")
    assert "openai-gpt-b" in {e["hint"] for e in out["engines"]}


def test_a_named_leaving_engine_nothing_replaces_stays_off_the_menu() -> None:
    """It keeps running until it leaves (a refresh must not stall on it), the
    run takes it off the menu, and the daily issue asks for an eval."""
    registry = _registry()
    registry["engines"][2]["menu"] = "invited"  # Haiku 4.5, leaving 2026-12-01
    old = ec.stale(_catalog(), registry, _evals())  # nothing evaluated
    out = ec.apply(registry, [], old, "2026-11-29")
    assert "anthropic-claude-haiku-4-5" in {e["hint"] for e in out["engines"]}
    assert out["visitor_defaults"]["anthropic"] == "anthropic-claude-haiku-4-5"
    run = ec.engine_rules.step(_catalog(), registry, _evals(), "2026-11-29")
    assert {e["hint"]: e["menu"] for e in run["registry"]["engines"]}[
        "anthropic-claude-haiku-4-5"
    ] is None
    assert any("`anthropic-claude-haiku-4-5` leaves" in b for b in run["blocked"])
    # The boundary admits it: a menu taken away is always a change the rules make.
    ec.engine_rules.check(registry, run["registry"], _catalog(), _evals())


def test_write_adds_candidates_off_the_menu_with_a_dated_note() -> None:
    adds = ec.candidates(_catalog(), _registry())
    out = ec.apply(_registry(), adds, [], "2026-11-29")
    added = out["engines"][-len(adds) :]
    assert all(e["menu"] is None and "reason" not in e for e in added)
    assert added[0]["notes"].startswith("Added 2026-11-29 by scripts/engine_candidates.py (")


def test_the_committed_registry_loads_with_every_added_engine_off_the_menu() -> None:
    """An engine this script added never reaches the menu unevaluated (the
    service's own tests load the registry)."""
    registry = json.loads((REPO / "service" / "app" / "engines.json").read_text())
    evaluated = ec._evaluated(json.loads((REPO / "docs" / "engine-eval.json").read_text()))
    for e in registry["engines"]:
        if "scripts/engine_candidates.py" in e.get("notes", "") and e["hint"] not in evaluated:
            assert e["menu"] is None, e["hint"]


# --- Promotion (stage 3) -------------------------------------------------------


def _rec(
    passed: int, cost: float, via: str = "package", on: str = "2026-11-29", p50: float = 5.0
) -> dict[str, Any]:
    return {"probes": 12, "passed": passed, "mean_cost_usd": cost, "via": via,
            "evaluated_on": on, "p50_latency_s": p50}  # fmt: skip


def _promo_catalog() -> dict[str, Any]:
    catalog = _catalog()
    catalog["models"] += [_model("gemini-y"), _model("gemini-z", "medium")]
    return catalog


def _promo_registry() -> dict[str, Any]:
    return {
        "default": "openai-gpt-b",
        "fallback_chain": ["openai-gpt-b", "anthropic-claude-opus-5-5"],
        "visitor_defaults": {
            "openai": "openai-gpt-b",
            "google": "google-gemini-y",
            "anthropic": "anthropic-claude-opus-5-5",
            "openrouter": "openrouter-gpt-b",
        },
        "engines": [
            _engine("openai-gpt-a", "gpt-a", "openai", "invited"),  # superseded
            _engine("openai-gpt-b", "gpt-b", "openai", "invited"),
            _engine("openai-gpt-mid", "gpt-mid", "openai"),
            _engine("google-gemini-y", "gemini-y", "google"),
            _engine("google-gemini-z", "gemini-z", "google"),
            _engine("anthropic-claude-haiku-5-5", "claude-haiku-5-5", "anthropic"),
            _engine("anthropic-claude-opus-5-5", "claude-opus-5-5", "anthropic", "founder"),
            _engine("openrouter-gpt-b", "gpt-b", "openrouter"),
        ],
    }


def _promo_evals() -> dict[str, Any]:
    return {
        "engines": {
            "openai-gpt-a": _rec(12, 0.001),
            "openai-gpt-b": _rec(12, 0.002, via="service", on="2026-10-02"),
            "openai-gpt-mid": _rec(12, 0.040),
            "google-gemini-y": _rec(12, 0.016),
            "google-gemini-z": _rec(10, 0.010),  # 10/12: below the bar
            # Service route since the votes: three calls, so $0.0015 a call.
            "anthropic-claude-haiku-5-5": _rec(11, 0.0045, via="service"),
            "anthropic-claude-opus-5-5": _rec(12, 0.067, via="service", on="2026-10-02"),
        }
    }


def test_call_cost_divides_a_service_record_since_the_votes_by_its_calls() -> None:
    assert ec.call_cost(_rec(12, 0.009, via="service")) == pytest.approx(0.003)
    assert ec.call_cost(_rec(12, 0.009, via="service", on="2026-10-02")) == 0.009
    assert ec.call_cost(_rec(12, 0.009)) == 0.009
    assert ec.call_cost({"mean_cost_usd": None}) == float("inf")


def test_the_vote_count_is_the_services() -> None:
    import re

    text = (REPO / "service" / "app" / "recommend.py").read_text()
    match = re.search(r"^CLASSIFICATION_VOTES = (\d+)$", text, re.M)
    assert match is not None and int(match.group(1)) == ec.VOTE_CALLS


def test_promotion_sets_menu_default_chain_and_visitor_defaults_by_rule() -> None:
    target = ec.promotions(_promo_catalog(), _promo_registry(), _promo_evals())
    assert target["menu"] == {
        "openai-gpt-a": None,  # superseded: off the menu
        "openai-gpt-b": "invited",
        "openai-gpt-mid": "founder",  # $0.040 a call: above the invite cap
        "google-gemini-y": "invited",
        "google-gemini-z": None,  # failed the eval
        "anthropic-claude-haiku-5-5": "invited",
        "anthropic-claude-opus-5-5": "founder",
    }
    assert "openrouter-gpt-b" not in target["menu"]  # visitors' keys only
    assert target["default"] == "openai-gpt-b"
    # Each provider's cheapest eligible engine; Haiku 5.5 is 45x cheaper a call.
    assert target["visitor_defaults"] == {
        "openai": "openai-gpt-b",
        "google": "google-gemini-y",
        "anthropic": "anthropic-claude-haiku-5-5",
        "openrouter": "openrouter-gpt-b",
    }
    # The default, then the full pass (Gemini) ahead of the cheaper 11/12.
    assert target["fallback_chain"] == [
        "openai-gpt-b",
        "google-gemini-y",
        "anthropic-claude-haiku-5-5",
    ]
    assert target["blocked"] == []
    out = ec.apply_promotions(_promo_registry(), target)
    assert {e["hint"]: e["menu"] for e in out["engines"]}["openrouter-gpt-b"] is None
    assert ec.promotions(_promo_catalog(), out, _promo_evals())["changes"] == []


def test_an_incumbent_keeps_its_place_within_the_hysteresis() -> None:
    evals = _promo_evals()
    # gpt-mid drops to $0.0018: cheaper than gpt-b's $0.002, but within 25%.
    evals["engines"]["openai-gpt-mid"] = _rec(12, 0.0018)
    assert ec.promotions(_promo_catalog(), _promo_registry(), evals)["default"] == "openai-gpt-b"
    # At $0.0015 it is more than 25% cheaper: it takes the default.
    evals["engines"]["openai-gpt-mid"] = _rec(12, 0.0015)
    evals["accuracy"] = _read(**{"openai-gpt-b": 89, "openai-gpt-mid": 89})
    target = ec.promotions(_promo_catalog(), _promo_registry(), evals)
    assert target["default"] == "openai-gpt-mid"
    assert target["fallback_chain"][0] == "openai-gpt-mid"


def _read(**right: int) -> dict[str, Any]:
    """Accuracy records: how many of the 100 questions each engine read right."""
    return {
        hint: {
            "evaluated_on": "2026-12-20",
            "mean_cost_usd": 0.003,
            "question_set": "0123456789ab",
            "questions": 100,
            "right": n,
        }
        for hint, n in right.items()
    }


def _cheaper(**right: int) -> dict[str, Any]:
    """What the rules give once gpt-mid is far cheaper than the default, gpt-b,
    with these accuracy scores."""
    evals = _promo_evals()
    evals["engines"]["openai-gpt-mid"] = _rec(12, 0.0005)
    evals["accuracy"] = _read(**{h.replace("_", "-"): n for h, n in right.items()})
    target: dict[str, Any] = ec.promotions(_promo_catalog(), _promo_registry(), evals)
    return target


def test_the_default_waits_for_an_accuracy_score_on_both_sides() -> None:
    b, mid = "openai-gpt-b", "openai-gpt-mid"
    for scores, wanted in (
        ({}, [b, mid]),
        ({"openai_gpt_b": 89}, [mid]),
        ({"openai_gpt_mid": 89}, [b]),
    ):
        target = _cheaper(**scores)
        assert (target["default"], target["accuracy_wanted"]) == (b, wanted)
        if mid in wanted:  # nor does it become the default of an OpenAI key's visitor
            assert target["visitor_defaults"]["openai"] == b
        assert target["fallback_chain"][0] == b
    text = ec.report([], [], _cheaper())
    assert "awaiting the accuracy check" in text and f"- `{mid}`" in text


def test_a_cheaper_engine_takes_the_default_only_when_it_reads_about_as_well() -> None:
    b, mid = "openai-gpt-b", "openai-gpt-mid"
    for was, now, default in (
        (89, 89, mid),
        (89, 95, mid),
        (89, 84, mid),  # five points behind is still close enough
        (89, 83, b),  # six is not
        (84, 80, mid),
        (82, 79, b),  # under the floor, however close
    ):
        target = _cheaper(openai_gpt_b=was, openai_gpt_mid=now)
        assert target["default"] == default, (was, now)
        assert target["accuracy_wanted"] == []
        assert target["visitor_defaults"]["openai"] == default, (was, now)
    moved = _cheaper(openai_gpt_b=89, openai_gpt_mid=84)["changes"]
    assert f"default: `{b}` → `{mid}` (read 84 of 100 tasks correctly, was 89)" in moved
    held = _cheaper(openai_gpt_b=89, openai_gpt_mid=71)
    assert held["held"] == [f"`{mid}` read 71 of 100 tasks correctly, the default `{b}` 89"]
    assert "kept from it" in ec.report([], [], held)


def test_a_default_that_misreads_tasks_gives_way_or_is_flagged() -> None:
    evals = _promo_evals()
    evals["accuracy"] = _read(**{"openai-gpt-b": 60})
    target = ec.promotions(_promo_catalog(), _promo_registry(), evals)
    # The next engine is measured first; the default holds until it is.
    assert target["default"] == "openai-gpt-b" and len(target["accuracy_wanted"]) == 1
    other = target["accuracy_wanted"][0]
    evals["accuracy"].update(_read(**{other: 88}))
    assert ec.promotions(_promo_catalog(), _promo_registry(), evals)["default"] == other
    evals["accuracy"] = _read(**{h: 60 for h in evals["engines"]})
    target = ec.promotions(_promo_catalog(), _promo_registry(), evals)
    assert target["default"] == "openai-gpt-b"
    assert (
        "default: every invited engine that passed every probe misreads tasks" in target["blocked"]
    )


def test_a_leaving_engine_is_replaced_by_one_not_known_to_misread() -> None:
    catalog = _promo_catalog()
    next(m for m in catalog["models"] if m["id"] == "gpt-b").update(retires_on="2026-12-30")
    evals = _promo_evals()
    evals["engines"]["openai-gpt-cheap"] = _rec(12, 0.0001)
    registry = _promo_registry()
    registry["engines"].append(_engine("openai-gpt-cheap", "gpt-cheap", "openai", "invited"))
    catalog["models"].append(_model("gpt-cheap"))

    def replacement(**right: int) -> Any:
        evals["accuracy"] = _read(**{h.replace("_", "-"): n for h, n in right.items()})
        rows = {r["hint"]: r for r in ec.stale(catalog, registry, evals)}
        return rows["openai-gpt-b"]["replacement"]

    assert replacement() == "openai-gpt-cheap"
    assert replacement(openai_gpt_cheap=70) == "openai-gpt-mid"
    assert replacement(openai_gpt_cheap=70, openai_gpt_mid=70) == "openai-gpt-cheap"


def test_the_default_needs_every_probe_passed() -> None:
    evals = _promo_evals()
    evals["engines"]["openai-gpt-b"] = _rec(11, 0.002)
    evals["engines"]["google-gemini-y"] = _rec(11, 0.016)
    target = ec.promotions(_promo_catalog(), _promo_registry(), evals)
    # gpt-b passed 11/12; the only full pass on the invite list is none.
    assert target["default"] == "openai-gpt-b"
    assert target["blocked"] == ["default: no invited engine passed every probe"]
