# service/tests/test_recommend_endpoint.py
from __future__ import annotations

import importlib
import inspect
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient
from roadmodel import usage  # type: ignore[import-untyped]
from roadmodel.errors import MalformedResponseError  # type: ignore[import-untyped]

# The engines these tests name come from the registry (service/app/engines.json),
# which the engine rules change with no review (update/engine_rules.py), so no
# test here may name one: a rule's PR would fail on it and never merge.
_REGISTRY = importlib.import_module("app.engines").REGISTRY
_ENGINES_JSON = {
    e["hint"]: e
    for e in json.loads((Path(__file__).resolve().parents[1] / "app" / "engines.json").read_text())[
        "engines"
    ]
}
_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "google": "GOOGLE_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
# The fallback chain's Anthropic link: the engine that answers when only an
# Anthropic key is set.
_ANTHROPIC_LINK = next(h for h in _REGISTRY.fallback_chain if h.startswith("anthropic-"))
# The chain's first two links: the default, and the engine that answers when it fails.
_FIRST, _SECOND = _REGISTRY.fallback_chain[:2]
# OpenAI's visitor default: an evaluated OpenAI engine, for the OpenAI-key tests.
_OPENAI_ENGINE = _REGISTRY.visitor_defaults["openai"]


def _every_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for env in _KEY_ENV.values():
        monkeypatch.setenv(env, f"test-{env.lower()}")


_MODULES_TO_RESET = (
    "app.main",
    "app.recommend",
)

# A deliberately NON-catalog model name so these boundary tests stay catalog-
# independent: canonical_model_name() is a no-op on it and _session_cost() finds
# no price (session_cost None), keeping the assertions below stable. Tests that
# exercise normalization/cost use real catalog names explicitly.
_RECOMMEND_DICT: dict[str, Any] = {
    "model": "Test Frontier Model",
    "platform": "Claude Code",
    "settings": {"effort": "High", "thinking": "On"},
    "rationale": "Best for coding tasks.",
    "conversation": "New",
    "session_cost_estimate": None,
    "comparison_table": None,
}


_TEST_TOKEN = "test-internal-token"


def _load_main_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    # Hermetic provider keys: only Anthropic is configured by default, so the
    # fallback chain (OpenAI -> Google -> Anthropic, engines.json) skips the
    # engines without a key and lands on Anthropic. Tests that need another
    # provider set its key themselves.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.setenv("ROADMODEL_INTERNAL_TOKEN", _TEST_TOKEN)
    for module_name in _MODULES_TO_RESET:
        sys.modules.pop(module_name, None)
    return importlib.import_module("app.main")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    app_main = _load_main_module(monkeypatch)
    # /v1/recommend now requires the shared edge bearer (require_bearer).
    # Send it by default so the existing behavioural tests exercise the
    # authenticated happy path; the auth-specific tests below build their
    # own header-less / wrong-token clients to cover the reject paths.
    return TestClient(
        app_main.app,
        headers={"Authorization": f"Bearer {_TEST_TOKEN}"},
    )


def _request_payload(task_description: str = "pick a model") -> dict[str, Any]:
    return {"task_description": task_description}


def test_docs_and_openapi_disabled_on_vercel(monkeypatch: pytest.MonkeyPatch) -> None:
    # On a Vercel runtime (VERCEL=1) the interactive docs + OpenAPI schema
    # must be unreachable so the request schema isn't advertised to probers.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.setenv("VERCEL", "1")
    for module_name in _MODULES_TO_RESET:
        sys.modules.pop(module_name, None)
    app_main = importlib.import_module("app.main")
    raw = TestClient(app_main.app)
    assert raw.get("/openapi.json").status_code == 404
    assert raw.get("/docs").status_code == 404
    assert raw.get("/redoc").status_code == 404


def test_docs_enabled_off_vercel(monkeypatch: pytest.MonkeyPatch) -> None:
    # Local/dev (no VERCEL) keeps the docs on for convenience.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.delenv("VERCEL", raising=False)
    for module_name in _MODULES_TO_RESET:
        sys.modules.pop(module_name, None)
    app_main = importlib.import_module("app.main")
    raw = TestClient(app_main.app)
    assert raw.get("/openapi.json").status_code == 200


def test_recommend_rejects_missing_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    # No Authorization header at all → 401 before any upstream call.
    app_main = _load_main_module(monkeypatch)
    raw = TestClient(app_main.app)
    response = raw.post("/v1/recommend", json=_request_payload())
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_or_missing_bearer"


def test_recommend_rejects_wrong_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    # Wrong token → 401 (constant-time mismatch in require_bearer).
    app_main = _load_main_module(monkeypatch)
    raw = TestClient(app_main.app, headers={"Authorization": "Bearer not-the-token"})
    response = raw.post("/v1/recommend", json=_request_payload())
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_or_missing_bearer"


def test_recommend_503_when_token_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Bearer supplied but the server has NO ROADMODEL_INTERNAL_TOKEN set →
    # 503 (fail-closed): a misconfigured service refuses rather than serving
    # a free upstream call.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.delenv("ROADMODEL_INTERNAL_TOKEN", raising=False)
    for module_name in _MODULES_TO_RESET:
        sys.modules.pop(module_name, None)
    app_main = importlib.import_module("app.main")
    raw = TestClient(app_main.app, headers={"Authorization": "Bearer anything"})
    response = raw.post("/v1/recommend", json=_request_payload())
    assert response.status_code == 503
    assert response.json()["detail"] == "internal_token_unconfigured"


def test_healthz_returns_200(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("importlib.metadata.version", lambda _: "0.2.0")

    response = client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"status", "roadmodel_version", "capabilities"}
    assert "visitor-key" in body["capabilities"]
    assert body["status"] == "ok"
    assert body["roadmodel_version"] == "0.2.0"


def test_recommend_returns_200(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recommend_module = importlib.import_module("app.recommend")
    call_args: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        call_args["prompt"] = prompt
        call_args["config_provider"] = config.provider
        call_args["input_tokens"] = input_tokens
        call_args["output_tokens"] = output_tokens
        call_args["max_mode"] = max_mode
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post("/v1/recommend", json=_request_payload())

    assert response.status_code == 200
    body = response.json()
    assert call_args == {
        "prompt": "pick a model",
        "config_provider": "anthropic",
        "input_tokens": None,
        "output_tokens": None,
        "max_mode": False,
    }
    assert body == {
        "model": "Test Frontier Model",
        "platform": "Claude Code",
        # Claude Code is NOT a no-thinking surface, so settings pass through
        # unchanged (#188 only normalizes Cursor / xAI API).
        "settings": {"effort": "High", "thinking": "On"},
        # #173: the model's rationale now survives the service boundary.
        "rationale": "Best for coding tasks.",
        # Structured rationale sections (task/pick/effort) default to None when the
        # selector payload omits them (this fake carries only the raw string).
        "rationale_sections": None,
        # #190: the conversation-handling decision now survives too.
        "conversation": "New",
        # The fallback model (Step 7) survives the boundary too; None here
        # because this fake payload emits no backup.
        "backup": None,
        # A single pick is never a category specialist (the ladder's Quality
        # pick alone can be one).
        "specialist": False,
        "specialist_category": None,
        # Ranks (Pick / Runner-up / Backup) belong to a ladder pick the
        # frontier table placed; a single pick has none.
        "ranks": None,
        "session_cost_estimate": None,
        "comparison_table": [],
        # The engine that answered: the chain's Anthropic link, the only
        # provider with a key here. No usage: the fake makes no provider call.
        "engine": _ANTHROPIC_LINK,
        "usage": None,
    }


def test_recommend_carries_backup(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A backup model emitted by recommend_structured survives the service
    boundary. RecommendResponse whitelists fields (extra="forbid"), so an
    undeclared field would be dropped — the same class as rationale (#173)
    and conversation (#190)."""
    recommend_module = importlib.import_module("app.recommend")
    payload = dict(_RECOMMEND_DICT)
    payload["backup"] = "GPT-5.5"

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        del prompt, config, input_tokens, output_tokens, max_mode
        return payload

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post("/v1/recommend", json=_request_payload())

    assert response.status_code == 200
    backup = response.json()["backup"]
    # Backup is now a structured BackupPick {model, platform, settings}; anon
    # request declares no funding, so platform/settings are unresolved (the
    # client then shows just the model name).
    assert backup["model"] == "GPT-5.5"
    assert backup["platform"] is None
    assert backup["settings"] == {}


def test_recommend_drops_thinking_on_no_thinking_surface(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Output contract v2: the xAI API's catalog entry is exposes_thinking="no"
    and exposes_max_mode="no", so the EFFORT / THINKING / MAX MODE fields must
    be ABSENT — not `N/A` (the v1 behavior this replaces), because "this
    surface has no such control" is a different claim from "this control
    exists and is off". The conversation passthrough (#190) stays intact. A v1
    engine still emits an effort word in `thinking` on such a surface (Gemini
    2.5 Flash filled one on 6/7 probes of Cursor when it had no dial, in the
    Task-1 sweep), so the dual-accept path has to drop that too."""
    recommend_module = importlib.import_module("app.recommend")
    cursor_dict = dict(_RECOMMEND_DICT)
    cursor_dict["platform"] = "xAI API"
    cursor_dict["settings"] = {"max_mode": "OFF", "thinking": "Medium"}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        del prompt, config, input_tokens, output_tokens, max_mode
        del max_output_tokens, thinking_budget, temperature
        return dict(cursor_dict)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["platform"] == "xAI API"
    # Whole-dict equality: the dials the surface lacks are GONE, never
    # re-spelled as "N/A"/"Off".
    assert body["settings"] == {}
    assert body["conversation"] == "New"


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        # The package's v2 shape for a model Grok Build gives levels.
        ({"effort": "High", "thinking": "On"}, {"effort": "High", "thinking": "On"}),
        # A v1 engine's level in `thinking` splits into the two fields, and
        # the Max Mode an older engine writes goes (legacy plans only).
        ({"max_mode": "OFF", "thinking": "Medium"}, {"effort": "Medium", "thinking": "On"}),
    ],
)
def test_recommend_keeps_cursor_effort(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    settings: dict[str, str],
    expected: dict[str, str],
) -> None:
    """Since 2026-12 Cursor's catalog entry is exposes_thinking="yes": Grok
    Build lists effort levels per model (update/extract_cursor_effort.py), so
    the service keeps the EFFORT the package sets for a Cursor pick."""
    recommend_module = importlib.import_module("app.recommend")
    cursor_dict = dict(_RECOMMEND_DICT)
    cursor_dict["platform"] = "Cursor"
    cursor_dict["settings"] = settings

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return dict(cursor_dict)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["settings"] == expected


def test_recommend_keeps_the_package_owned_cursor_thinking_toggle(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression guard for #387 (silently re-introduced by #389): the PACKAGE
    deliberately emits Cursor's thinking as a bare "On" — Cursor's models
    reason, and it has no Thinking toggle. The service must NOT touch that
    package-owned On/Off reading, or it force-reverts the package's display
    decision all over again. A max_mode an older engine still
    writes is dropped: Cursor's catalog entry has exposes_max_mode="no" since
    2026-12."""
    recommend_module = importlib.import_module("app.recommend")
    cursor_dict = dict(_RECOMMEND_DICT)
    cursor_dict["platform"] = "Cursor"
    cursor_dict["settings"] = {"max_mode": "ON", "thinking": "On"}

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return dict(cursor_dict)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["settings"] == {"thinking": "On"}


def test_recommend_splits_v1_effort_in_thinking_into_v2_fields(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Output contract v2 D2 + BACKWARD COMPATIBILITY: a v1 block carries the
    reasoning LEVEL in THINKING ("THINKING: Max" was the bug) and a `max_mode`
    line on every surface. Cached engine responses and older roadmodel releases
    in prod still emit exactly that, so the service must dual-accept it and
    still return the v2 shape: the level moves to EFFORT, THINKING becomes the
    two-position toggle, and MAX MODE disappears on a surface whose catalog
    entry says exposes_max_mode="no"."""
    recommend_module = importlib.import_module("app.recommend")
    v1_dict = dict(_RECOMMEND_DICT)
    v1_dict["platform"] = "Anthropic API"  # exposes_thinking=yes, exposes_max_mode=no
    v1_dict["settings"] = {"max_mode": "OFF", "thinking": "Max"}

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return dict(v1_dict)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["settings"] == {"effort": "Max", "thinking": "On"}


def test_recommend_leaves_v2_settings_untouched(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The other half of dual-accept: a settings dict already in the v2 shape
    (EFFORT holds the level, THINKING is the On/Off toggle) passes through
    byte-identical — the normalization must be idempotent, or a package release
    that starts emitting v2 would get its values rewritten."""
    recommend_module = importlib.import_module("app.recommend")
    v2_dict = dict(_RECOMMEND_DICT)
    v2_dict["platform"] = "Claude Code"
    v2_dict["settings"] = {"effort": "Ultracode", "thinking": "On"}

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return dict(v2_dict)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["settings"] == {"effort": "Ultracode", "thinking": "On"}


def test_recommend_leaves_unknown_platform_settings_untouched(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fail-open: a platform the catalog does not describe has UNKNOWN dials, so
    the service must not guess a shape for it — the settings pass through as
    emitted rather than being stripped."""
    recommend_module = importlib.import_module("app.recommend")
    unknown = dict(_RECOMMEND_DICT)
    unknown["platform"] = "Some Future Surface"
    unknown["settings"] = {"max_mode": "ON", "thinking": "High"}

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return dict(unknown)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    body = client.post("/v1/recommend", json=_request_payload()).json()
    assert body["settings"] == {"max_mode": "ON", "thinking": "High"}


def test_recommend_input_length_cap(client: TestClient) -> None:
    # Cap raised to 50k chars (issue #142). Over-cap input is rejected 422;
    # the web edge mirrors this bound and rejects oversized input as a 400
    # before the request ever reaches the service.
    response = client.post(
        "/v1/recommend",
        json=_request_payload(task_description="a" * 50001),
    )

    assert response.status_code == 422


def test_recommend_rejects_blank_task_description(client: TestClient) -> None:
    """Issue #175: Pydantic min_length=1 counts characters, not stripped
    content, so whitespace-only input (spaces, tabs, newlines) slipped through
    to a paid LLM call. A field_validator now strips and re-checks -> 422. The
    web edge returns 400 for the same case before the upstream fetch."""
    for blank in ("   ", "\t\n  "):
        response = client.post(
            "/v1/recommend",
            json=_request_payload(task_description=blank),
        )
        assert response.status_code == 422, blank


def test_recommend_accepts_large_under_cap(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #142: a 20k-char prompt — rejected under the old 20k cap — is now
    accepted (within the raised 50k bound). Guards against the cap silently
    regressing."""
    recommend_module = importlib.import_module("app.recommend")

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post(
        "/v1/recommend",
        json=_request_payload(task_description="a" * 20000),
    )

    assert response.status_code == 200


def test_response_schema_matches_phase2_contract(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recommend_module = importlib.import_module("app.recommend")

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        del prompt, config, input_tokens, output_tokens, max_mode
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post("/v1/recommend", json=_request_payload())

    assert response.status_code == 200
    assert set(response.json().keys()) == {
        "model",
        "platform",
        "settings",
        "rationale",  # #173 — carried through the service boundary
        "rationale_sections",  # structured task/pick/effort — carried through, None when absent
        "conversation",  # #190 — same boundary, now carried through
        "backup",  # fallback model (Step 7) — same boundary, carried through
        "specialist",  # a ladder Quality pick off the frontier, top for its category
        "specialist_category",
        "ranks",  # a ladder pick ranked three deep (app/ranks.py); None on a single pick
        "session_cost_estimate",
        "comparison_table",
        "engine",  # the engines.json hint that answered (after any fallback)
        "usage",  # provider-reported token counts for the call (roadmodel.usage)
    }


def test_recommend_falls_back_to_next_provider_on_malformed_response(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #133: a parser failure (MalformedResponseError) on the primary
    provider must fall through to the next provider in the chain instead of
    leaking a 500. Mirrors the 2026-05-31 incident shape where the primary's
    response failed the regex while a fallback could still succeed."""
    _every_key(monkeypatch)
    recommend_module = importlib.import_module("app.recommend")
    attempted: list[str] = []
    first = _REGISTRY.engines[_FIRST].provider

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        attempted.append(config.provider)
        if config.provider == first:
            raise MalformedResponseError("ORCHESTRATION: Ultracode\n<unparseable for old regex>")
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post("/v1/recommend", json=_request_payload())

    assert response.status_code == 200
    # The default raised MalformedResponseError; the loop fell through to the
    # chain's next link, which succeeded, and the response says it answered.
    assert attempted == [first, _REGISTRY.engines[_SECOND].provider]
    assert response.json()["model"] == _RECOMMEND_DICT["model"]
    assert response.json()["engine"] == _SECOND


def test_recommend_attempts_all_providers_then_raises_when_all_malformed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #133: when EVERY provider returns an unparseable response (the
    actual 2026-05-31 incident shape — both Gemini and Haiku followed the new
    schema the old regex rejected), the fallback loop must attempt every
    provider and then re-raise MalformedResponseError rather than swallow it.
    The service has no HTTP error mapping, so this surfaces as the same
    unhandled 500 as the pre-existing all-providers-failed path — the drift
    guard (issue #134) is what stops whole-chain schema drift from shipping.
    Tested at the function level since the loop, not the HTTP layer, owns this
    behavior."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    recommend_module = importlib.import_module("app.recommend")
    attempted: list[str] = []

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        attempted.append(config.provider)
        raise MalformedResponseError("<unparseable>")

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    request = recommend_module.RecommendRequest(task_description="pick a model")
    with pytest.raises(MalformedResponseError):
        recommend_module.recommend(request)

    # Every provider in the chain was attempted before the loop re-raised.
    assert attempted == ["openai", "google", "anthropic"]


def test_engine_params_come_from_the_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every call's (thinking_budget, max_output_tokens, temperature) is the
    forced engine's engines.json entry, single-pick caps on /v1/recommend.
    The documented values are pinned too: Gemini 2.5 Flash runs thinking off
    (#132) under a 512-token cap (#146) at temperature 0 (#176); the default
    GPT engine runs at its reasoning floor with a generous cap (reasoning
    counts against it); the legacy Haiku hint keeps provider defaults."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    # OpenRouter's engine runs on visitors' keys in production; a key here
    # lets this loop check its params like every other engine's.
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    recommend_module = importlib.import_module("app.recommend")
    engines = importlib.import_module("app.engines").REGISTRY.engines
    captured: dict[str, tuple[int | None, int | None, float | None]] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured[config.model] = (thinking_budget, max_output_tokens, temperature)
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    def run(hint: str | None) -> None:
        context = {"force_provider": hint} if hint else None
        recommend_module.recommend(
            recommend_module.RecommendRequest(task_description="pick a model", context=context)
        )

    for hint, spec in engines.items():
        captured.clear()
        run(hint)
        assert captured[spec.model] == spec.params(ladder=False), hint

    # Each engine's params are its own registry entry's dial, cap and temperature.
    for hint, spec in engines.items():
        raw = _ENGINES_JSON[hint]
        assert spec.params(ladder=False) == (
            raw["thinking_budget"],
            raw["max_output_tokens"],
            raw["temperature"],
        ), hint

    # No force_provider: the default engine answers with its own params.
    captured.clear()
    run(None)
    default = engines[importlib.import_module("app.engines").REGISTRY.default]
    assert captured == {default.model: default.params(ladder=False)}


def test_ladder_uses_the_ladder_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ladder mode emits three blocks, so each engine's ladder cap applies."""
    _every_key(monkeypatch)
    recommend_module = importlib.import_module("app.recommend")
    engines = importlib.import_module("app.engines").REGISTRY.engines
    captured: dict[str, Any] = {}

    def _fake_ladder(prompt: str, config: Any, **kwargs: Any) -> dict[str, Any]:
        captured["params"] = (
            kwargs.get("thinking_budget"),
            kwargs.get("max_output_tokens"),
            kwargs.get("temperature"),
        )
        pick = dict(_RECOMMEND_DICT)
        return {"picks": {"quality": pick, "balanced": pick, "cost": pick}, "guard": {}}

    monkeypatch.setattr(recommend_module, "recommend_structured_ladder", _fake_ladder)
    recommend_module.recommend_ladder(
        recommend_module.RecommendRequest(
            task_description="pick a model",
            context={"force_provider": _OPENAI_ENGINE},
        )
    )
    raw = _ENGINES_JSON[_OPENAI_ENGINE]
    assert captured["params"] == engines[_OPENAI_ENGINE].params(ladder=True)
    assert captured["params"][1] == raw["ladder_max_output_tokens"] != raw["max_output_tokens"]


def test_engine_without_a_key_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A forced engine whose provider key is missing must not 500 the request:
    load_config raises MissingProviderKeyError, and the chain moves on."""
    recommend_module = importlib.import_module("app.recommend")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.setattr(
        recommend_module, "recommend_structured", lambda *_a, **_k: dict(_RECOMMEND_DICT)
    )
    result = recommend_module.recommend(
        recommend_module.RecommendRequest(
            task_description="pick a model",
            context={"force_provider": _OPENAI_ENGINE},
        )
    )
    assert result.engine == _ANTHROPIC_LINK


def test_response_carries_the_engine_and_its_usage(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ladder response names the engine that answered and passes the
    provider-reported usage through, for the web's exact cost ledger."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    recommend_module = importlib.import_module("app.recommend")

    def _fake_ladder(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        usage.record(
            "openai",
            config.model,
            input_tokens=60929,
            output_tokens=716,
            cached_input_tokens=60926,
            reasoning_tokens=330,
        )
        pick = dict(_RECOMMEND_DICT)
        return {"picks": {"quality": pick, "balanced": pick, "cost": pick}, "guard": {}}

    monkeypatch.setattr(recommend_module, "recommend_structured_ladder", _fake_ladder)
    body = client.post(
        "/v1/recommend/ladder",
        json={"task_description": "pick", "context": {"force_provider": _OPENAI_ENGINE}},
    ).json()
    assert body["engine"] == _OPENAI_ENGINE
    assert body["usage"] == {
        "provider": "openai",
        "model": _REGISTRY.engines[_OPENAI_ENGINE].model,
        "input_tokens": 60929,
        "cached_input_tokens": 60926,
        "cache_write_tokens": 0,
        "output_tokens": 716,
        "reasoning_tokens": 330,
    }


def test_a_failed_engine_does_not_report_its_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    """Usage is reset before each engine call, so a failed engine's numbers can
    never be billed to the engine that answered after it."""
    _every_key(monkeypatch)
    recommend_module = importlib.import_module("app.recommend")
    first = _REGISTRY.engines[_FIRST].provider

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        if config.provider == first:
            usage.record(first, config.model, input_tokens=99, output_tokens=99)
            raise MalformedResponseError("<unparseable>")
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)
    result = recommend_module.recommend(recommend_module.RecommendRequest(task_description="x"))
    assert result.engine == _SECOND
    assert result.usage is None


def _fake_returning(model: str, platform: str) -> Any:
    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "model": model,
            "platform": platform,
            "settings": {"effort": "High", "thinking": "On"},
            "rationale": "test",
            "conversation": "New",
            "session_cost_estimate": None,
            "comparison_table": None,
        }

    return _fake


def test_recommend_populates_session_cost_for_resolvable_pick(
    monkeypatch: pytest.MonkeyPatch, claude_model: tuple[str, str]
) -> None:
    """Issue #164: the service now computes session_cost_estimate +
    comparison_table for the recommended pick (the cost panel was always
    empty before because the service never supplied token counts)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    recommend_module = importlib.import_module("app.recommend")
    monkeypatch.setattr(
        recommend_module,
        "recommend_structured",
        _fake_returning(claude_model[1], "Claude Code"),
    )
    resp = recommend_module.recommend(
        recommend_module.RecommendRequest(task_description="refactor a python service")
    )
    assert resp.session_cost_estimate is not None
    assert "total_usd" in resp.session_cost_estimate
    assert len(resp.comparison_table) >= 1


def test_recommend_cost_degrades_gracefully_when_platform_unresolvable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cost is best-effort (#164): a pick whose platform isn't in the cost
    catalog must yield an empty cost panel, NOT a 500."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    recommend_module = importlib.import_module("app.recommend")
    monkeypatch.setattr(
        recommend_module,
        "recommend_structured",
        # Non-catalog model + platform: canonical_model_name() is a no-op and the
        # cost catalog has no entry, so the panel degrades to empty (the point).
        _fake_returning("Unlisted Model X", "unlisted-platform"),
    )
    resp = recommend_module.recommend(
        recommend_module.RecommendRequest(task_description="pick a model")
    )
    assert resp.model == "Unlisted Model X"
    assert resp.session_cost_estimate is None
    assert resp.comparison_table == []


def test_recommend_passes_through_rationale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #173: recommend_structured emits the model's reasoning as a
    top-level ``rationale``; the service must carry it into RecommendResponse.
    It previously dropped it (so the web "Why this model?" panel was empty for
    every user) — the same service-boundary drop class as #164."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    recommend_module = importlib.import_module("app.recommend")
    monkeypatch.setattr(
        recommend_module,
        "recommend_structured",
        _fake_returning("Opus 5.5", "Claude Code"),  # returns rationale="test"
    )
    resp = recommend_module.recommend(
        recommend_module.RecommendRequest(task_description="pick a model")
    )
    assert resp.rationale == "test"


def test_recommend_passes_through_rationale_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The /recommend redesign: recommend_structured emits best-effort structured
    rationale (task/pick/effort) alongside the raw string; the service must carry it
    into RecommendResponse so the web panel can render sub-headings. Same
    service-boundary carry-through as rationale (#173)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    recommend_module = importlib.import_module("app.recommend")
    sections = {
        "task": "Ship an equity research report.",
        "pick": "Fable 5 is S-tier; leads HLE.",
        "effort": "Max thinking fits an audit that needs deep long-context reasoning.",
    }

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        payload = dict(_RECOMMEND_DICT)
        payload["rationale_sections"] = sections
        return payload

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)
    resp = recommend_module.recommend(
        recommend_module.RecommendRequest(task_description="pick a model")
    )
    assert resp.rationale_sections == sections
    # The raw string is still carried for the fallback path.
    assert resp.rationale == _RECOMMEND_DICT["rationale"]


def test_recommend_rationale_sections_absent_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When recommend_structured omits rationale_sections — an older roadmodel,
    or a model that ignored the labelled RATIONALE format — the field is None,
    and the web edge falls back to splitting the raw `rationale` string."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    recommend_module = importlib.import_module("app.recommend")
    monkeypatch.setattr(
        recommend_module,
        "recommend_structured",
        _fake_returning("Opus 5.5", "Claude Code"),  # _RECOMMEND_DICT has no sections
    )
    resp = recommend_module.recommend(
        recommend_module.RecommendRequest(task_description="pick a model")
    )
    assert resp.rationale_sections is None


def test_fake_recommend_structured_matches_real_signature() -> None:
    """Contract guard per feedback_monkeypatched_contract_validation. The fakes
    in this file assume recommend_structured(prompt, config, *, user_context_text,
    unavailable_models, input_tokens, output_tokens, max_mode, max_output_tokens,
    thinking_budget, temperature). If
    the real signature drifts, every fake silently diverges and the first live call
    500s — exactly the Phase 3 Step 3 failure mode. Pin the real contract the fakes
    are written against. (thinking_budget was added for the issue #132 Gemini
    latency work; user_context_text for the Phase 4.8 T2b per-user funding context.
    Both are optional keyword-only — the service now passes user_context_text
    (T2b-2 funding wiring) and every fake here accepts it — and the guard must
    track the real signature so a future drift still fails loudly here.)"""
    from roadmodel.recommend import recommend_structured as real  # type: ignore[import-untyped]

    params = inspect.signature(real).parameters
    assert list(params) == [
        "prompt",
        "config",
        "user_context_text",
        "unavailable_models",
        "availability_authoritative",
        "allowed_jurisdictions",
        "input_tokens",
        "output_tokens",
        "max_mode",
        "max_output_tokens",
        "thinking_budget",
        "temperature",
    ]
    # Everything after `config` is keyword-only (declared after the bare *).
    assert params["input_tokens"].kind is inspect.Parameter.KEYWORD_ONLY


def test_funding_context_is_threaded_to_recommend_structured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Phase 4.8 T2b: whatever the per-user funding builder returns is passed to
    recommend_structured as user_context_text, so model SELECTION sees the user's
    funding. (Builder CONTENT is covered hermetically in test_funding.py; this
    pins the service PLUMBING — that req.context reaches the builder and its
    output reaches the recommender.)"""
    recommend_module = importlib.import_module("app.recommend")
    seen: dict[str, Any] = {}

    def _fake_from_request(context: Any) -> str:
        seen["context"] = context
        return "SENTINEL-FUNDING-CONTEXT"

    captured: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured["user_context_text"] = user_context_text
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "user_context_from_request", _fake_from_request)
    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    ctx = {"subscriptions": ["claude-max"], "api_providers": ["deepseek"]}
    response = client.post(
        "/v1/recommend", json={"task_description": "pick a model", "context": ctx}
    )

    assert response.status_code == 200
    assert seen["context"] == ctx
    assert captured["user_context_text"] == "SENTINEL-FUNDING-CONTEXT"


def test_platform_filter_is_enforced_end_to_end(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    claude_model: tuple[str, str],
) -> None:
    """Step A00 through the real request path: the operator excludes `cursor`,
    the engine picks an accessible model but routes it through Cursor anyway
    (prompt bias is not adherence — the #444 lesson), and the response must come
    back on a permitted surface with the swap disclosed. Exercises the REAL
    funding builder + AccessGuard against the repo catalog, not a monkeypatch."""
    recommend_module = importlib.import_module("app.recommend")

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        payload = dict(_RECOMMEND_DICT)
        payload["model"] = claude_model[1]  # reachable via BOTH cursor and claude-code
        payload["platform"] = "Cursor"
        return payload

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    ctx = {
        "subscriptions": ["claude-max"],
        "allowed_jurisdictions": ["us"],
        "platforms_excluded": ["cursor"],
    }
    body = client.post(
        "/v1/recommend", json={"task_description": "pick a model", "context": ctx}
    ).json()

    assert body["model"] == claude_model[1]  # the MODEL itself was accessible
    assert body["platform"] != "Cursor"
    assert body["platform"] == "Claude Code"
    assert "not in the operator's declared platform list" in body["rationale"]


def test_absent_platform_filter_leaves_the_pick_alone(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    claude_model: tuple[str, str],
) -> None:
    """The same request WITHOUT a declared platform list is a no-op: an absent
    allowlist means "no opt-out declared", never "allow nothing"."""
    recommend_module = importlib.import_module("app.recommend")

    def _fake(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        payload = dict(_RECOMMEND_DICT)
        payload["model"] = claude_model[1]
        payload["platform"] = "Cursor"
        return payload

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake)

    ctx = {"subscriptions": ["claude-max"], "allowed_jurisdictions": ["us"]}
    body = client.post(
        "/v1/recommend", json={"task_description": "pick a model", "context": ctx}
    ).json()

    assert body["model"] == claude_model[1]
    assert body["platform"] == "Cursor"
    assert "not in the operator's declared platform list" not in (body["rationale"] or "")


def test_unavailable_models_threaded_to_recommend_structured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Phase 4.9 B2: the runtime unavailable-ids the web edge forwards in context
    reach recommend_structured as the Step-0a override, with order preserved."""
    recommend_module = importlib.import_module("app.recommend")
    captured: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured["unavailable_models"] = unavailable_models
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    ctx = {"unavailable_models": ["claude-fable-5", "gpt-x"]}
    response = client.post(
        "/v1/recommend", json={"task_description": "pick a model", "context": ctx}
    )

    assert response.status_code == 200
    assert captured["unavailable_models"] == ["claude-fable-5", "gpt-x"]


def test_availability_authoritative_threaded_to_recommend_structured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Phase 4.9 B5: the web edge's authoritative flag (the table read succeeded)
    reaches recommend_structured. True -> the forwarded list supersedes the bundled
    fallback so a restored model is recommendable; absent -> False (fail-closed)."""
    recommend_module = importlib.import_module("app.recommend")
    captured: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured["authoritative"] = availability_authoritative
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    # Explicit True -> forwarded True.
    client.post(
        "/v1/recommend",
        json={"task_description": "pick a model", "context": {"availability_authoritative": True}},
    )
    assert captured["authoritative"] is True

    # Absent (or non-True) -> fail-closed default False.
    client.post("/v1/recommend", json={"task_description": "pick a model", "context": {}})
    assert captured["authoritative"] is False


def test_no_unavailable_models_passes_none(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No unavailable_models in context (legacy / direct caller) -> None, so only
    the bundled <availability-context> defaults apply."""
    recommend_module = importlib.import_module("app.recommend")
    captured: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured["unavailable_models"] = unavailable_models
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)
    client.post("/v1/recommend", json={"task_description": "x"})
    assert captured["unavailable_models"] is None


def test_no_funding_passes_none_user_context(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Anon / no-funding requests pass user_context_text=None so the bundled
    template is used and the free path is unchanged (T2b guardrail). Exercises
    the REAL builder's None short-circuit end-to-end (no monkeypatch on it)."""
    recommend_module = importlib.import_module("app.recommend")
    captured: dict[str, Any] = {}

    def _fake_recommend_structured(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        max_mode: bool = False,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        captured["user_context_text"] = user_context_text
        return dict(_RECOMMEND_DICT)

    monkeypatch.setattr(recommend_module, "recommend_structured", _fake_recommend_structured)

    response = client.post("/v1/recommend", json=_request_payload())

    assert response.status_code == 200
    assert captured["user_context_text"] is None


# --- /v1/recommend/ladder (tasks #1/#3) --------------------------------------


def _ladder_pick(model: str, platform: str, effort: str) -> dict[str, Any]:
    return {
        "model": model,
        "platform": platform,
        "settings": {"effort": effort, "thinking": "On"},
        "rationale": f"TASK: Coding. PICK: {model}. RUN: {platform}.",
        "conversation": "New",
        "session_cost_estimate": None,
        "comparison_table": None,
    }


def test_ladder_endpoint_returns_three_anchored_picks(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recommend_module = importlib.import_module("app.recommend")
    captured: dict[str, Any] = {}

    def _fake_ladder(
        prompt: str,
        config: Any,
        *,
        user_context_text: str | None = None,
        unavailable_models: list[str] | None = None,
        availability_authoritative: bool = False,
        allowed_jurisdictions: list[str] | None = None,
        max_output_tokens: int | None = None,
        thinking_budget: int | None = None,
        temperature: float | None = None,
        scoring_context_text: str | None = None,
        classification: str | None = None,
        classification_votes: int = 0,
    ) -> dict[str, Any]:
        captured["prompt"] = prompt
        captured["classification_votes"] = classification_votes
        captured["max_output_tokens"] = max_output_tokens
        captured["scoring_context_text"] = scoring_context_text
        return {
            "picks": {
                "quality": _ladder_pick("Opus 5.5", "Claude Code", "Max"),
                "balanced": _ladder_pick("Sonnet 4.6", "Claude Code", "High"),
                "cost": _ladder_pick("Composer 2.5", "Cursor", "Low"),
            },
            "guard": {
                "duplicate_models": False,
                "misordered": False,
                "distinct_tiers": True,
                "healthy": True,
            },
        }

    monkeypatch.setattr(recommend_module, "recommend_structured_ladder", _fake_ladder)

    response = client.post("/v1/recommend/ladder", json=_request_payload())

    assert response.status_code == 200
    body = response.json()
    assert set(body["picks"]) == {"quality", "balanced", "cost"}
    assert body["picks"]["quality"]["model"] == "Opus 5.5"
    assert body["picks"]["balanced"]["model"] == "Sonnet 4.6"
    assert body["picks"]["cost"]["model"] == "Composer 2.5"
    # Each pick is shaped like a single RecommendResponse (rationale carried).
    assert body["picks"]["quality"]["rationale"].startswith("TASK:")
    # The deterministic guard rides along for the edge's fallback decision.
    assert body["guard"]["healthy"] is True
    # Ladder mode lifts the Gemini output cap (~3x) for the three-block body —
    # but the anthropic default hint passes None (no Gemini cap). Assert the call
    # was made; cap behavior is covered by the package-level tests.
    assert captured["prompt"] == "pick a model"
    # An anonymous request declares no access: the bundled template serves the
    # engine and the scorer alike.
    assert captured["scoring_context_text"] is None


def test_ladder_endpoint_requires_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    app_main = _load_main_module(monkeypatch)
    raw = TestClient(app_main.app)
    response = raw.post("/v1/recommend/ladder", json=_request_payload())
    assert response.status_code == 401


def test_ladder_endpoint_carries_backup_and_guard(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recommend_module = importlib.import_module("app.recommend")

    def _fake_ladder(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        quality = _ladder_pick("Opus 5.5", "Claude Code", "Max")
        quality["backup"] = "GPT-5.5"
        return {
            "picks": {
                "quality": quality,
                "balanced": _ladder_pick("Sonnet 4.6", "Claude Code", "High"),
                "cost": _ladder_pick("Composer 2.5", "Cursor", "Low"),
            },
            "guard": {"healthy": True, "distinct_tiers": True},
        }

    monkeypatch.setattr(recommend_module, "recommend_structured_ladder", _fake_ladder)

    body = client.post("/v1/recommend/ladder", json=_request_payload()).json()
    assert body["picks"]["quality"]["backup"]["model"] == "GPT-5.5"
    assert body["guard"]["distinct_tiers"] is True


def test_ladder_endpoint_carries_the_category_specialist_flag(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A QUALITY pick the package marks as a category specialist keeps its
    flag and category across the service boundary; other picks carry none."""
    recommend_module = importlib.import_module("app.recommend")

    def _fake_ladder(prompt: str, config: Any, **_kwargs: Any) -> dict[str, Any]:
        quality = _ladder_pick("Fable 5.1", "Claude Code", "XHigh")
        quality["specialist"] = True
        quality["specialist_category"] = "multimodal"
        return {
            "picks": {
                "quality": quality,
                "balanced": _ladder_pick("Sonnet 5.5", "Claude Code", "High"),
                "cost": _ladder_pick("GPT-6 Luna", "Codex", "Low"),
            },
            "guard": {
                "healthy": True,
                "specialist": {"tier": "quality", "category": "multimodal"},
            },
        }

    monkeypatch.setattr(recommend_module, "recommend_structured_ladder", _fake_ladder)

    body = client.post("/v1/recommend/ladder", json=_request_payload()).json()
    assert body["picks"]["quality"]["specialist"] is True
    assert body["picks"]["quality"]["specialist_category"] == "multimodal"
    assert body["picks"]["cost"]["specialist"] is False
    assert body["picks"]["cost"]["specialist_category"] is None
    assert body["guard"]["specialist"] == {"tier": "quality", "category": "multimodal"}
