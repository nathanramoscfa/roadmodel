"""roadmodel.engines: the model roadmodel runs for its own work.

The registry and its test results are data the daily job changes with no
review (update/engine_rules.py), so nothing here names a model: each test of
the shipped data derives what it expects from that data, and each test of a
rule builds its own."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from roadmodel import engines
from roadmodel import recommend as recommend_module
from roadmodel.config import Config, load_config
from roadmodel.errors import MissingProviderKeyError, ProviderCallError
from roadmodel.providers._safety import safe_error

REPO = Path(__file__).resolve().parent.parent
REGISTRY = json.loads((REPO / "service" / "app" / "engines.json").read_text("utf-8"))
EVALS = json.loads((REPO / "docs" / "engine-eval.json").read_text("utf-8"))["engines"]
CATALOG = json.loads((REPO / "docs" / "catalog.json").read_text("utf-8"))
MODELS = {m["id"]: m for m in CATALOG["models"]}
ENGINES = {e["hint"]: e for e in REGISTRY["engines"]}
NATIVE = ("openai", "google", "anthropic")


def _rules() -> Any:
    spec = importlib.util.spec_from_file_location(
        "engine_rules_for_engines", REPO / "update" / "engine_rules.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _is_current(hint: str) -> bool:
    model = MODELS.get(ENGINES[hint]["catalog_id"])
    return bool(model) and not model.get("superseded_by") and not model.get("retires_on")


# ------------------------------------------------------- the shipped registry


def test_the_rules_this_module_repeats_match_the_service() -> None:
    rules = _rules()
    assert engines.PASS_SHARE == rules.PASS_SHARE
    assert engines.VOTE_CALLS == rules.VOTE_CALLS
    assert engines.VOTES_SINCE == rules.VOTES_SINCE
    for hint, rec in EVALS.items():
        assert engines.call_cost(rec) == rules.call_cost(rec), hint
        assert engines.pass_share(rec) == rules._share(rec), hint
    for provider, method in rules.OPERATOR_PROVIDERS.items():
        assert engines.API_METHODS[provider] == method


@pytest.mark.parametrize("provider", [*NATIVE, "openrouter"])
def test_a_providers_default_is_the_registrys_for_a_visitors_key(provider: str) -> None:
    """Both run someone's own key, so both must run the same engine, at the
    settings it was tested at. The defaults rotted while the package kept its
    own: a retired Gemini answered 404 to new keys (2026-10-21)."""
    hint = REGISTRY["visitor_defaults"][provider]
    if not _is_current(hint):
        pytest.skip("the registry is waiting for its daily run")
    entry = ENGINES[hint]
    first = engines.ranked([provider])[0]
    assert (first.model, first.thinking_budget, first.temperature) == (
        entry["model"],
        entry["thinking_budget"],
        entry["temperature"],
    )
    assert first.tested


def test_every_key_set_gives_the_services_fallback_chain_first() -> None:
    chain = REGISTRY["fallback_chain"]
    if not all(_is_current(h) for h in chain):
        pytest.skip("the registry is waiting for its daily run")
    want = [(ENGINES[h]["provider"], ENGINES[h]["model"]) for h in chain]
    got = engines.ranked(["anthropic", "google", "openai"])[: len(chain)]
    assert [(e.provider, e.model) for e in got] == want


def test_an_engine_that_failed_its_test_is_never_offered() -> None:
    offered = {(e.provider, e.model) for e in engines.ranked(engines.API_METHODS) if e.tested}
    for hint, entry in ENGINES.items():
        passed = hint in EVALS and engines.pass_share(EVALS[hint]) >= engines.PASS_SHARE
        assert ((entry["provider"], entry["model"]) in offered) == passed, hint


def test_an_untested_provider_offers_only_current_catalog_models() -> None:
    served = {m["id"]: m["supports_models"] for m in CATALOG["access_methods"]}
    current = {
        i for i, m in MODELS.items() if not m.get("superseded_by") and not m.get("retires_on")
    }
    for provider, prefix in engines._CATALOG_ID_PREFIX.items():
        want = {prefix + i for i in served.get(engines.API_METHODS[provider], []) if i in current}
        found = engines.ranked([provider])
        if not any(e.tested for e in found):
            assert {e.model for e in found} == want, provider


def test_no_model_id_is_written_into_the_adapters() -> None:
    for path in sorted((REPO / "src" / "roadmodel" / "providers").glob("*.py")):
        assert "DEFAULT_MODEL" not in path.read_text("utf-8"), path.name
        assert "default_model" not in path.read_text("utf-8"), path.name


# ------------------------------------------------------------------ the rules


def _engine(provider: str, model: str, **over: Any) -> dict[str, Any]:
    return {
        "hint": f"{provider}-{model}",
        "catalog_id": model,
        "provider": provider,
        "model": model,
        "thinking_budget": 0,
        "temperature": None,
        **over,
    }


def _model(model_id: str, planning: str = "A", knowledge: str = "A", **over: Any) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": model_id.upper(),
        "tiers": {"planning": planning, "knowledge": knowledge},
        "input_price_per_1m": 1.0,
        **over,
    }


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A small registry, its test results and a catalog the test may edit."""
    state: dict[str, Any] = {
        "engines": [_engine("openai", "o-small"), _engine("openai", "o-big")],
        "defaults": {"openai": "openai-o-small", "google": "google-g-small"},
        "records": {
            "openai-o-small": {"probes": 12, "passed": 12, "mean_cost_usd": 0.01},
            "openai-o-big": {"probes": 12, "passed": 12, "mean_cost_usd": 0.05},
            "google-g-small": {"probes": 12, "passed": 12, "mean_cost_usd": 0.02},
        },
        "models": [
            _model("o-small"),
            _model("o-big", planning="S"),
            _model("g-small"),
            _model("m-strong", input_price_per_1m=3.0),
            _model("m-strong-cheap", input_price_per_1m=2.0),
            _model("m-weak", planning="C", input_price_per_1m=0.1),
            _model("x-strong", planning="S"),
        ],
        "methods": [
            {"id": "openai-api", "provider_jurisdiction": "us"},
            {"id": "google-api", "provider_jurisdiction": "us"},
            {
                "id": "mistral-api",
                "provider_jurisdiction": "eu",
                "supports_models": ["m-strong", "m-strong-cheap", "m-weak", "not-in-catalog"],
            },
            {"id": "xai-api", "provider_jurisdiction": "us", "supports_models": ["x-strong"]},
        ],
    }
    state["engines"].append(_engine("google", "g-small", temperature=0.0))
    monkeypatch.setattr(
        engines,
        "_registry",
        lambda: {"engines": state["engines"], "visitor_defaults": state["defaults"]},
    )
    monkeypatch.setattr(engines, "_records", lambda: state["records"])
    monkeypatch.setattr(
        engines._cost,
        "_load_catalog",
        lambda: {"models": state["models"], "access_methods": state["methods"]},
    )
    return state


def _ids(found: list[engines.Engine]) -> list[str]:
    return [e.model for e in found]


def test_the_cheapest_tested_default_leads_and_untested_models_come_last(
    world: dict[str, Any],
) -> None:
    found = engines.ranked(["mistral", "google", "openai"])
    assert _ids(found) == [
        "o-small",
        "g-small",
        "o-big",
        "m-strong-cheap",
        "m-strong",
        "m-weak",
    ]
    assert [e.tested for e in found] == [True, True, True, False, False, False]


def test_a_superseded_or_leaving_engine_gives_way_but_stays_as_a_fallback(
    world: dict[str, Any],
) -> None:
    world["models"][0]["superseded_by"] = "o-big"
    assert _ids(engines.ranked(["openai"])) == ["o-big", "o-small"]
    world["models"][0] = _model("o-small", retires_on="2027-01-01")
    assert _ids(engines.ranked(["openai"])) == ["o-big", "o-small"]
    world["models"] = [m for m in world["models"] if m["id"] != "o-small"]
    assert _ids(engines.ranked(["openai"])) == ["o-big", "o-small"]


def test_a_larger_pass_share_beats_a_lower_cost(world: dict[str, Any]) -> None:
    world["records"]["openai-o-small"]["passed"] = 11
    assert _ids(engines.ranked(["openai", "google"]))[0] == "g-small"
    # Below the bar it is not offered at all, and an unrun one never was.
    world["records"]["openai-o-small"]["passed"] = 10
    del world["records"]["openai-o-big"]
    assert _ids(engines.ranked(["openai", "google"])) == ["g-small"]


def test_a_roadmap_takes_the_cheapest_engine_rated_best_at_planning(world: dict[str, Any]) -> None:
    assert _ids(engines.ranked(["openai", "google"], job="roadmap")) == [
        "o-big",
        "o-small",
        "g-small",
    ]


def test_a_model_outside_the_allowed_jurisdictions_comes_last(world: dict[str, Any]) -> None:
    assert _ids(engines.ranked(["openai", "mistral"], jurisdictions={"eu"}))[0] == "m-strong-cheap"
    assert _ids(engines.ranked(["xai", "mistral"], jurisdictions={"us"})) == [
        "x-strong",
        "m-strong-cheap",
        "m-strong",
        "m-weak",
    ]


def test_resolve_keeps_a_named_model_and_the_callers_settings(world: dict[str, Any]) -> None:
    assert engines.resolve("google", "named", None, None) == ("named", None, None)
    assert engines.resolve("google", None, None, None) == ("g-small", 0, 0.0)
    assert engines.resolve("google", None, 512, 0.7) == ("g-small", 512, 0.7)
    with pytest.raises(ProviderCallError, match="no default model"):
        engines.resolve("together", None, None, None)


# ---------------------------------------------------------- choosing by key


@pytest.fixture
def keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    from roadmodel.config import PROVIDER_KEY_ENV

    for name in (*PROVIDER_KEY_ENV.values(), "ROADMODEL_PROVIDER", "ROADMODEL_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ROADMODEL_USER_CONTEXT", str(tmp_path / "uc.md"))
    return monkeypatch


def _load(**over: Any) -> Config:
    return load_config(
        **{"cli_provider": None, "cli_model": None, "cli_user_context": None, **over}
    )


def test_detection_ranks_every_key_and_keeps_the_rest_as_alternates(
    world: dict[str, Any], keys: pytest.MonkeyPatch
) -> None:
    keys.setenv("MISTRAL_API_KEY", "m")
    keys.setenv("GOOGLE_API_KEY", "g")
    keys.setenv("OPENAI_API_KEY", "o")
    cfg = _load()
    assert (cfg.provider, cfg.model, cfg.api_key) == ("openai", "o-small", "o")
    assert [(c.provider, c.model, c.api_key) for c in cfg.alternates][:2] == [
        ("google", "g-small", "g"),
        ("openai", "o-big", "o"),
    ]
    assert "'o'" not in repr(cfg)
    assert _load(job="roadmap").model == "o-big"


def test_a_named_provider_or_model_always_wins(
    world: dict[str, Any], keys: pytest.MonkeyPatch
) -> None:
    keys.setenv("GOOGLE_API_KEY", "g")
    keys.setenv("OPENAI_API_KEY", "o")
    cfg = _load(cli_provider="google")
    assert (cfg.model, cfg.alternates) == ("g-small", ())
    assert [c.model for c in _load(cli_provider="openai").alternates] == ["o-big"]
    # A model with no provider still goes to the first key in the fixed order.
    keys.setenv("ANTHROPIC_API_KEY", "a")
    cfg = _load(cli_model="named")
    assert (cfg.provider, cfg.model, cfg.engine, cfg.alternates) == (
        "anthropic",
        "named",
        None,
        (),
    )


def test_the_user_context_can_rule_a_provider_out(
    world: dict[str, Any], keys: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    keys.setenv("GOOGLE_API_KEY", "g")
    keys.setenv("OPENAI_API_KEY", "o")
    (tmp_path / "uc.md").write_text("platforms.excluded: openai-api\n", encoding="utf-8")
    cfg = _load()
    assert (cfg.provider, cfg.alternates) == ("google", ())
    assert _load(cli_provider="openai").provider == "openai"
    (tmp_path / "uc.md").write_text(
        "platforms.excluded: openai-api, google-api\n", encoding="utf-8"
    )
    with pytest.raises(MissingProviderKeyError, match="excludes every provider"):
        _load()
    # One left, with no default of its own: it is named, never the excluded one.
    keys.setenv("TOGETHER_API_KEY", "t")
    with pytest.raises(MissingProviderKeyError, match="detected from TOGETHER_API_KEY"):
        _load()


def test_the_user_contexts_jurisdictions_steer_the_choice(
    world: dict[str, Any], keys: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    keys.setenv("MISTRAL_API_KEY", "m")
    keys.setenv("OPENAI_API_KEY", "o")
    (tmp_path / "uc.md").write_text("**Allowed jurisdictions:** eu\n", encoding="utf-8")
    assert _load().provider == "mistral"


# ----------------------------------------------------------------- the call


class _Adapter:
    """Answers, or fails each model the way ``fails`` says."""

    def __init__(self, fails: dict[str, ProviderCallError], calls: list[dict[str, Any]]) -> None:
        self.fails, self.calls = fails, calls

    def recommend(self, prompt: str, system: str, **kw: Any) -> str:
        self.calls.append(kw)
        if kw["model"] in self.fails:
            raise self.fails[kw["model"]]
        return f"answer from {kw['model']}"


def _gone() -> ProviderCallError:
    return ProviderCallError("gone", status_code=404, model_unavailable=True)


def _refused(category: str) -> ProviderCallError:
    return ProviderCallError(f"refused ({category})", category=category)


def _run(
    monkeypatch: pytest.MonkeyPatch, config: Config, fails: dict[str, ProviderCallError], **kw: Any
) -> tuple[str, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    for provider in ("openai", "google", "anthropic", "mistral"):
        monkeypatch.setitem(recommend_module.PROVIDER_ADAPTERS, provider, _Adapter(fails, calls))
    return recommend_module.call_engine(config, "prompt", "system", **kw), calls


@pytest.fixture
def three(world: dict[str, Any], keys: pytest.MonkeyPatch) -> Config:
    keys.setenv("GOOGLE_API_KEY", "g")
    keys.setenv("OPENAI_API_KEY", "o")
    return _load()


def test_the_pick_answers_at_its_tested_settings(
    three: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, calls = _run(monkeypatch, three, {}, max_output_tokens=9)
    assert text == "answer from o-small"
    assert calls == [
        {
            "model": "o-small",
            "api_key": "o",
            "max_output_tokens": 9,
            "thinking_budget": 0,
            "temperature": None,
        }
    ]
    used = engines.last()
    assert used is not None and used.sentence() == "Picked by O-SMALL (OpenAI)."
    _, calls = _run(monkeypatch, three, {}, thinking_budget=512, temperature=0.3)
    assert (calls[0]["thinking_budget"], calls[0]["temperature"]) == (512, 0.3)


def test_a_model_that_is_gone_passes_to_the_next_one(
    three: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, calls = _run(monkeypatch, three, {"o-small": _gone(), "g-small": _gone()})
    assert text == "answer from o-big"
    assert [c["api_key"] for c in calls] == ["o", "g", "o"]
    used = engines.last()
    assert used is not None and used.as_dict() == {
        "provider": "openai",
        "model": "o-big",
        "name": "O-BIG",
        "tested": True,
        "skipped": [
            "O-SMALL (OpenAI) was skipped: the model is not available to this key.",
            "G-SMALL (Google) was skipped: the model is not available to this key.",
        ],
    }


@pytest.mark.parametrize("category", ["authentication", "quota"])
def test_a_dead_key_passes_to_the_next_provider_not_the_next_model(
    category: str, three: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The order changed with the registry, so a key nobody used before can
    now come first. It must not break a setup that worked."""
    text, calls = _run(monkeypatch, three, {"o-small": _refused(category)})
    assert (text, len(calls)) == ("answer from g-small", 2)
    used = engines.last()
    assert used is not None and "O-SMALL (OpenAI) was skipped: its key" in used.sentence()


def test_any_other_failure_is_raised_at_once(
    three: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    failure = ProviderCallError("slow", category="timeout")
    with pytest.raises(ProviderCallError) as caught:
        _run(monkeypatch, three, {"o-small": failure})
    assert caught.value is failure
    assert engines.last() is None


def test_when_nothing_answers_every_reason_is_reported(
    three: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    fails = {"o-small": _refused("quota"), "g-small": _refused("authentication")}
    with pytest.raises(ProviderCallError) as caught:
        _run(monkeypatch, three, fails)
    assert str(caught.value) == "refused (quota) refused (authentication)"
    assert caught.value.category == "quota"


def test_a_model_the_caller_named_is_never_replaced(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = Config(
        provider="openai", model="named", api_key="o", user_context_path=tmp_path / "uc.md"
    )
    failure = _gone()
    with pytest.raises(ProviderCallError) as caught:
        _run(monkeypatch, config, {"named": failure})
    assert caught.value is failure
    _run(monkeypatch, config, {})
    used = engines.last()
    assert used is not None and (used.name, used.tested) == ("named", None)


def test_an_untested_pick_says_so() -> None:
    used = engines.Used(provider="mistral", model="m", name="M", tested=False)
    assert used.sentence() == (
        "Picked by M (Mistral). roadmodel has not tested this model for recommendations."
    )


class _Http(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status_code = status


@pytest.mark.parametrize(
    ("status", "text", "gone"),
    [
        (404, "The model `x` does not exist or you do not have access to it.", True),
        (400, "Model Not Exist", True),
        (400, "Invalid model: mistral-x", True),
        (400, "{'code': '1211', 'message': 'Unknown Model, please check the model code.'}", True),
        (400, "The model `x-5.2` has been decommissioned", True),
        (400, "{'code': 'model_decommissioned'}", True),
        (400, "max_tokens is too large for this model", False),
        (500, "Model Not Exist", False),
        (401, "invalid api key", False),
    ],
)
def test_which_provider_errors_mean_the_model_is_gone(status: int, text: str, gone: bool) -> None:
    error = safe_error("Groq", _Http(status, text))
    assert error.model_unavailable is gone
    assert text not in str(error)
