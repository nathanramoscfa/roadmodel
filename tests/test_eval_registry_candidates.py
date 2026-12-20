"""scripts/eval_recommend_engines.py --registry-candidates and --max-usd: the
registry's unevaluated engines run at their registry settings, and a run stops
starting probes once its measured cost reaches the cap. No network: every
engine call is a stand-in."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import socket
import sys
import types
from typing import Any

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture
def ev(monkeypatch: pytest.MonkeyPatch) -> Any:
    spec = importlib.util.spec_from_file_location(
        "eval_registry_candidates", ROOT / "scripts/eval_recommend_engines.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    def blocked(*a: Any, **k: Any) -> None:
        raise AssertionError("Unexpected network/model operation")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(
        module.urllib.request, "build_opener", lambda *h: types.SimpleNamespace(open=blocked)
    )
    monkeypatch.setattr(module, "recommend_structured_ladder", blocked)

    # The daily job runs from a bare checkout, where the package's bundled data
    # is never built: scoring a paid battery must not need it.
    def unbuilt(*a: Any, **k: Any) -> None:
        raise ModuleNotFoundError("No module named 'roadmodel.data'")

    monkeypatch.setattr(module.cost, "_load_catalog", unbuilt)
    return module


def _entry(hint: str, provider: str, **extra: Any) -> dict[str, Any]:
    return {
        "hint": hint,
        "catalog_id": hint.split("-", 1)[1],
        "provider": provider,
        "model": hint.split("-", 1)[1],
        "thinking_budget": 0,
        "max_output_tokens": 2048,
        "ladder_max_output_tokens": 6144,
        "temperature": None,
        "menu": None,
        **extra,
    }


def test_registry_candidates_are_the_unevaluated_operator_engines(
    ev: Any, tmp_path: pathlib.Path
) -> None:
    registry = tmp_path / "engines.json"
    registry.write_text(
        json.dumps(
            {
                "engines": [
                    _entry("openai-gpt-6-luna", "openai", menu="invited"),
                    _entry("google-gemini-4-carbon", "google", temperature=0.0),
                    _entry(
                        "anthropic-claude-haiku-5-5", "anthropic", ladder_max_output_tokens=8192
                    ),
                    # A visitor-only aggregator: no operator key to run it on.
                    _entry("openrouter-gpt-6-luna", "openrouter"),
                ]
            }
        )
    )
    evals = tmp_path / "engine-eval.json"
    evals.write_text(json.dumps({"engines": {"openai-gpt-6-luna": {"probes": 12, "passed": 12}}}))
    got = {e.key: e for e in ev.registry_candidates(registry, evals)}
    assert set(got) == {"google-gemini-4-carbon", "anthropic-claude-haiku-5-5"}
    carbon = got["google-gemini-4-carbon"]
    assert (carbon.provider, carbon.api_model, carbon.thinking_budget) == (
        "google",
        "gemini-4-carbon",
        0,
    )
    # The ladder cap, since the eval runs the three-pick ladder.
    assert carbon.max_output_tokens == 6144 and carbon.temperature == 0.0
    assert got["anthropic-claude-haiku-5-5"].max_output_tokens == 8192
    assert ev._service_hint(carbon) == "google-gemini-4-carbon"
    assert carbon.catalog_id == "gemini-4-carbon"


def _scored(cost_tokens: int) -> dict[str, Any]:
    pick = {"model": "Synthetic Model", "platform": "synthetic", "settings": {}}
    return {
        "latency_s": 0.1,
        "healthy": True,
        "usage": {
            "input_tokens": cost_tokens,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
            "output_tokens": 0,
        },
        "picks": {tier: pick for tier in ("cost", "balanced", "quality")},
        "checks": {
            "all_fields": True,
            "sections_parse": True,
            "no_task_leak": True,
            "no_cost_demotion": True,
        },
    }


def test_max_usd_stops_starting_probes_at_the_cap(
    ev: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    tmp_path.chmod(0o700)
    engines = [
        ev.Engine("openai-gpt-6-luna", "openai", "gpt-6-luna", catalog_id="gpt-6-luna"),
        ev.Engine("openai-gpt-6-luna-2", "openai", "gpt-6-luna", catalog_id="gpt-6-luna"),
    ]
    monkeypatch.setattr(ev, "registry_candidates", lambda **_: engines)
    calls: list[str] = []

    def one(eng: Any, prompt: str) -> dict[str, Any]:
        calls.append(eng.key)
        # 10M input tokens at GPT-6 Luna's $0.10 per 1M: $1.00 a call.
        return _scored(10_000_000)

    monkeypatch.setattr(ev, "_run_one", one)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "eval",
            "--registry-candidates",
            "--max-usd",
            "2.5",
            "--out",
            str(tmp_path / "r"),
            "--summary-json",
            str(tmp_path / "engine-eval.json"),
        ],
    )
    assert ev.main() == 0
    # $1, $2, then $3 reaches the cap: no fourth probe, and the second engine
    # never starts.
    assert calls == ["openai-gpt-6-luna"] * 3
    # Three passing probes of twelve earn no record: a cut-short run never
    # makes an engine choosable, and with nothing recorded the summary file
    # is not written at all.
    assert not (tmp_path / "engine-eval.json").exists()


def test_registry_selects_every_operator_engine_records_or_not(
    ev: Any, tmp_path: pathlib.Path
) -> None:
    registry = tmp_path / "engines.json"
    registry.write_text(
        json.dumps(
            {
                "engines": [
                    _entry("openai-gpt-6-luna", "openai", menu="invited"),
                    _entry("google-gemini-4-carbon", "google"),
                    _entry("openrouter-gpt-6-luna", "openrouter"),
                ]
            }
        )
    )
    evals = tmp_path / "engine-eval.json"
    evals.write_text(json.dumps({"engines": {"openai-gpt-6-luna": {"probes": 12, "passed": 12}}}))
    every = ev.registry_candidates(registry, evals, include_evaluated=True)
    assert [e.key for e in every] == ["openai-gpt-6-luna", "google-gemini-4-carbon"]


def _auto_run(
    ev: Any,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    engines: list[Any],
    one: Any,
    *flags: str,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(ev, "registry_candidates", lambda **_: engines)
    monkeypatch.setattr(ev, "_run_one", one)
    out = tmp_path / "engine-eval.json"
    out.write_text(json.dumps(summary or {"engines": {}}))
    report = tmp_path / f"r{len(list(tmp_path.glob('r*.md')))}"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "eval",
            "--registry-candidates",
            "--auto",
            *flags,
            "--out",
            str(report),
            "--summary-json",
            str(out),
        ],  # fmt: skip
    )
    assert ev.main() == 0
    return dict(json.loads(out.read_text())["engines"])


def test_auto_runs_the_cheapest_first_and_skips_what_the_cap_cannot_cover(
    ev: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    # GPT-6 Luna ($0.10/$0.50 per 1M, input at 30% for the cache):
    # 12 x (100k x 0.03 + 3k x 0.50) / 1M = $0.054 a battery by package.
    # Opus 5.5 ($4/$20): 12 x (100k x 1.20 + 3k x 20) / 1M = $2.16, over $1.
    engines = [
        ev.Engine(
            "anthropic-claude-opus-5-5",
            "anthropic",
            "claude-opus-5-5",
            catalog_id="claude-opus-5-5",
        ),  # fmt: skip
        ev.Engine("openai-gpt-6-luna", "openai", "gpt-6-luna", catalog_id="gpt-6-luna"),
    ]
    calls: list[str] = []

    def one(eng: Any, prompt: str) -> dict[str, Any]:
        calls.append(eng.key)
        return _scored(1_000)

    got = _auto_run(ev, monkeypatch, tmp_path, engines, one, "--max-usd", "1")
    assert calls == ["openai-gpt-6-luna"] * 12
    assert set(got) == {"openai-gpt-6-luna"} and got["openai-gpt-6-luna"]["passed"] == 12


def test_auto_records_nothing_for_an_engine_whose_first_probe_fails(
    ev: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Through the service a not-yet-deployed engine is answered by the
    fallback chain (unexpected_engine): a record would fail it for good."""
    engines = [ev.Engine("openai-gpt-6-luna", "openai", "gpt-6-luna", catalog_id="gpt-6-luna")]
    calls: list[str] = []

    def one(eng: Any, prompt: str) -> dict[str, Any]:
        calls.append(eng.key)
        return {"error": "unexpected_engine", "latency_s": 1.0}

    assert _auto_run(ev, monkeypatch, tmp_path, engines, one) == {}
    assert calls == ["openai-gpt-6-luna"]


def test_the_month_budget_counts_this_months_records(
    ev: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    import datetime

    month = datetime.date.today().isoformat()[:7]
    spent = {
        "engines": {
            # 12 x $2 this month = $24 of a $25 budget; last month's never counts.
            "google-x": {"evaluated_on": f"{month}-01", "probes": 12, "mean_cost_usd": 2.0},
            "google-y": {"evaluated_on": "2020-01-01", "probes": 12, "mean_cost_usd": 9.0},
        }
    }
    path = tmp_path / "spent.json"
    path.write_text(json.dumps(spent))
    assert ev.month_spend(path, datetime.date.today()) == pytest.approx(24.0)
    engines = [ev.Engine("openai-gpt-6-luna", "openai", "gpt-6-luna", catalog_id="gpt-6-luna")]
    calls: list[str] = []

    def one(eng: Any, prompt: str) -> dict[str, Any]:
        calls.append(eng.key)
        return _scored(1_000)

    # $1 left; Luna's $0.054 battery fits.
    got = _auto_run(ev, monkeypatch, tmp_path, engines, one, "--month-max-usd", "25", summary=spent)
    assert "openai-gpt-6-luna" in got and len(calls) == 12
    # At $0.01 left it does not.
    spent["engines"]["google-x"]["mean_cost_usd"] = 2.0825
    calls.clear()
    got = _auto_run(ev, monkeypatch, tmp_path, engines, one, "--month-max-usd", "25", summary=spent)
    assert "openai-gpt-6-luna" not in got and calls == []
