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
    monkeypatch.setattr(ev, "registry_candidates", lambda: engines)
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
    # makes an engine choosable.
    assert json.loads((tmp_path / "engine-eval.json").read_text())["engines"] == {}
