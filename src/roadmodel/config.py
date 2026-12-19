# src/roadmodel/config.py
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, cast

from roadmodel import engines, user_context
from roadmodel.errors import MissingProviderKeyError
from roadmodel.providers.registry import (
    COMPATIBLE_PROVIDERS,
    CUSTOM_BASE_URL_ENV,
    MODEL_ENV,
    OLLAMA_PLACEHOLDER_KEY,
)

# The three native adapters, then the OpenAI-compatible table
# (providers/registry.py) and the `custom` escape hatch.
ProviderName = Literal[
    "anthropic",
    "openai",
    "google",
    "deepseek",
    "xai",
    "groq",
    "mistral",
    "zai",
    "openrouter",
    "together",
    "ollama",
    "custom",
]

PROVIDER_KEY_ENV: dict[ProviderName, str] = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "google": "GOOGLE_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "xai": "XAI_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "zai": "ZAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "together": "TOGETHER_API_KEY",
    "ollama": "OLLAMA_API_KEY",
    "custom": "ROADMODEL_API_KEY",
}
# Other names a provider documents for the same key, read after the canonical
# one: Google's Gemini API docs and its google-genai SDK name GEMINI_API_KEY.
PROVIDER_KEY_ENV_ALIASES: dict[ProviderName, tuple[str, ...]] = {
    "google": ("GEMINI_API_KEY",),
}
# The providers auto-detected from their key when ROADMODEL_PROVIDER /
# --provider is absent. roadmodel.engines ranks the ones found; this order
# decides only for a caller who names a model and no provider. `ollama` (no
# key) and `custom` (needs ROADMODEL_BASE_URL too) are explicit-only and
# deliberately absent.
PROVIDER_ORDER: tuple[ProviderName, ...] = (
    "anthropic",
    "openai",
    "google",
    "deepseek",
    "xai",
    "groq",
    "mistral",
    "zai",
    "openrouter",
    "together",
)
PROVIDER_CHOICES: tuple[str, ...] = (*PROVIDER_ORDER, "ollama", "custom")

# How much of the user-context is read for its provider filters: the MCP
# server's own limit on the file.
_CONTEXT_BYTES = 262_144

_MISSING_KEY_REMEDIATION = (
    "No provider key found. Set one of ANTHROPIC_API_KEY, OPENAI_API_KEY, GOOGLE_API_KEY "
    "(or GEMINI_API_KEY, another supported provider's key, or ROADMODEL_PROVIDER=ollama|custom — see "
    "`roadmodel recommend --help`). Try: export ANTHROPIC_API_KEY=..."
)


@dataclass(frozen=True, repr=False)
class Config:
    provider: ProviderName
    model: str | None
    api_key: str
    user_context_path: Path
    # The engine roadmodel picked; None when the caller named the model.
    engine: engines.Engine | None = None
    # What recommend.call_engine tries, in order, when the provider no longer
    # serves this model or turns the key away. Empty for a named model.
    alternates: tuple[Config, ...] = ()

    def __repr__(self) -> str:
        masked = "<redacted>" if self.api_key else "<empty>"
        return (
            f"Config(provider={self.provider!r}, model={self.model!r}, "
            f"api_key={masked!r}, user_context_path={self.user_context_path!r})"
        )


def _config_home() -> Path:
    xdg_home = os.environ.get("XDG_CONFIG_HOME")
    if xdg_home:
        return Path(xdg_home).expanduser() / "roadmodel"
    return Path.home() / ".config" / "roadmodel"


def _config_path() -> Path:
    return _config_home() / "config.toml"


def _normalize_provider(value: str | None) -> ProviderName | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in PROVIDER_KEY_ENV:
        return normalized
    raise MissingProviderKeyError(f"Invalid provider. Use one of: {', '.join(PROVIDER_CHOICES)}.")


def _key_env_names(provider: ProviderName) -> tuple[str, ...]:
    return (PROVIDER_KEY_ENV[provider], *PROVIDER_KEY_ENV_ALIASES.get(provider, ()))


def _env_api_key(provider: ProviderName) -> str:
    for env_name in _key_env_names(provider):
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    return ""


def _first_present_env_provider() -> ProviderName | None:
    for provider in PROVIDER_ORDER:
        if _env_api_key(provider):
            return provider
    return None


def _read_config_toml() -> dict[str, Any]:
    config_path = _config_path()
    if not config_path.exists():
        return {}
    with config_path.open("rb") as handle:
        data = tomllib.load(handle)
    if isinstance(data, dict):
        return data
    return {}


def _config_api_key(config_data: dict[str, Any], provider: ProviderName) -> str | None:
    providers = config_data.get("providers")
    if not isinstance(providers, dict):
        return None
    provider_config = providers.get(provider)
    if not isinstance(provider_config, dict):
        return None
    api_key = provider_config.get("api_key")
    if isinstance(api_key, str) and api_key.strip():
        return api_key.strip()
    return None


def _config_user_context_override(config_data: dict[str, Any]) -> Path | None:
    paths = config_data.get("paths")
    if not isinstance(paths, dict):
        return None
    raw_path = paths.get("user_context")
    if isinstance(raw_path, str) and raw_path.strip():
        return Path(raw_path).expanduser()
    return None


def _context_text(path: Path) -> str:
    """The user-context at ``path`` for its provider filters alone; empty when
    there is none to read (the caller reports that)."""
    try:
        with path.open("rb") as handle:
            return handle.read(_CONTEXT_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _detected(job: engines.Job, path: Path) -> Config | None:
    """The best engine among every provider whose key is in the environment,
    with the rest as its alternates; None when no key is set.

    The user-context steers it: a provider whose API `platforms.excluded`
    names is left out, and one outside the allowed jurisdictions comes last."""
    from roadmodel import scoring  # here: it loads the whole scorer

    keys = {p: key for p in PROVIDER_ORDER if (key := _env_api_key(p))}
    if not keys:
        return None
    text = _context_text(path)
    excluded = scoring.platform_filters(text)[1]
    allowed = [p for p in keys if engines.API_METHODS.get(p) not in excluded]
    if not allowed:
        raise MissingProviderKeyError(
            f"Your user-context excludes every provider with a key set ({', '.join(keys)}). "
            "Remove its platforms.excluded entry, or name the provider with --provider or "
            "ROADMODEL_PROVIDER."
        )
    found = engines.ranked(allowed, job=job, jurisdictions=scoring.allowed_jurisdictions(text))
    if not found:
        raise _no_default(allowed[0], f" (detected from {PROVIDER_KEY_ENV[allowed[0]]})")
    return _with_alternates(
        [(engine, keys[cast(ProviderName, engine.provider)]) for engine in found], path
    )


def _no_default(provider: ProviderName, source: str = "") -> MissingProviderKeyError:
    """An aggregator or a local server: the caller names one of its models."""
    return MissingProviderKeyError(
        f"Provider {provider!r}{source} has no default model: pass --model, "
        f"set {MODEL_ENV}, or set a key for a provider that has one."
    )


def _with_alternates(found: list[tuple[engines.Engine, str]], path: Path) -> Config | None:
    configs = [
        Config(
            provider=cast(ProviderName, engine.provider),
            model=engine.model,
            api_key=key,
            user_context_path=path,
            engine=engine,
        )
        for engine, key in found
    ]
    return replace(configs[0], alternates=tuple(configs[1:])) if configs else None


def load_config(
    *,
    cli_provider: str | None,
    cli_model: str | None,
    cli_user_context: Path | None,
    job: engines.Job = "recommend",
) -> Config:
    """The provider, model and key for one call.

    A provider or model the caller names always wins. With neither, the best
    engine among every provider whose key is set (:mod:`roadmodel.engines`);
    with only a provider, that provider's best. ``job`` says what the call is
    for: ``roadmap`` ranks for writing a phase roadmap."""
    explicit_provider = _normalize_provider(cli_provider) or _normalize_provider(
        os.environ.get("ROADMODEL_PROVIDER")
    )
    # --model wins; ROADMODEL_MODEL is its env form (any provider).
    model = cli_model.strip() if isinstance(cli_model, str) and cli_model.strip() else None
    if model is None:
        model = os.environ.get(MODEL_ENV, "").strip() or None
    if explicit_provider is None and model is None:
        detected = _detected(job, user_context.resolve(cli_path=cli_user_context))
        if detected is not None:
            return detected
    provider = explicit_provider or _first_present_env_provider()
    if provider is None:
        raise MissingProviderKeyError(_MISSING_KEY_REMEDIATION)

    key_env_name = PROVIDER_KEY_ENV[provider]
    env_api_key = _env_api_key(provider)
    config_data: dict[str, Any] = {}
    if env_api_key:
        api_key = env_api_key
    else:
        config_data = _read_config_toml()
        api_key = _config_api_key(config_data, provider) or ""
    compatible = COMPATIBLE_PROVIDERS.get(provider)
    if not api_key and compatible is not None and not compatible.key_required:
        # Local Ollama ignores the key but the SDK requires a non-empty one.
        api_key = OLLAMA_PLACEHOLDER_KEY
    if not api_key:
        if explicit_provider is not None:
            raise MissingProviderKeyError(
                f"Provider {provider!r} selected but "
                f"{' or '.join(_key_env_names(provider))} is not set. "
                f"Try: export {key_env_name}=..."
            )
        raise MissingProviderKeyError(_MISSING_KEY_REMEDIATION)

    found = engines.ranked([provider], job=job) if model is None else []
    if model is None and not found:
        raise _no_default(provider)
    if provider == "custom" and not os.environ.get(CUSTOM_BASE_URL_ENV, "").strip():
        raise MissingProviderKeyError(
            f"Provider 'custom' selected but {CUSTOM_BASE_URL_ENV} is not set. "
            f"Try: export {CUSTOM_BASE_URL_ENV}=http://localhost:8000/v1"
        )

    resolved_cli_path = cli_user_context
    if resolved_cli_path is None and not os.environ.get("ROADMODEL_USER_CONTEXT") and config_data:
        resolved_cli_path = _config_user_context_override(config_data)

    resolved_path = user_context.resolve(cli_path=resolved_cli_path)
    picked = _with_alternates([(engine, api_key) for engine in found], resolved_path)
    if picked is not None:
        return picked
    return Config(
        provider=provider,
        model=model,
        api_key=api_key,
        user_context_path=resolved_path,
    )
