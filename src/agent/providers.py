"""Which LLM the agent uses: the provider and model are configuration, not code.

    ISR_FORGE_LLM_PROVIDER   openrouter | anthropic | custom   (unset: custom if ISR_FORGE_LLM_BASE_URL is set,
                             else whichever API key is set, OpenRouter first)
    ISR_FORGE_MODEL          the model id in that provider's naming, e.g. openai/gpt-5.6-sol on OpenRouter
    OPENROUTER_API_KEY / ANTHROPIC_API_KEY
    ISR_FORGE_LLM_BASE_URL / ISR_FORGE_LLM_API_KEY   the custom provider: your own OpenAI-compatible router

These are set only in .env (Docker Compose) or the shell environment; the CLI and the web form cannot
override them, so whoever uses the form cannot pick a model billed to the operator's key. Every adapter implements
`StructuredLLM`, so the agent nodes never know which vendor answered.
"""

import os
import re
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Callable, Final, Optional
from urllib.parse import urlsplit

from src.agent.llm import DEFAULT_MODEL as CLAUDE_DEFAULT_MODEL
from src.agent.llm import MODEL_ENV, StructuredLLM

PROVIDER_ENV: Final[str] = "ISR_FORGE_LLM_PROVIDER"
CUSTOM: Final[str] = "custom"
BASE_URL_ENV: Final[str] = "ISR_FORGE_LLM_BASE_URL"
CUSTOM_KEY_ENV: Final[str] = "ISR_FORGE_LLM_API_KEY"
MODEL_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,199}")


class LLMConfigError(ValueError):
    """The provider or model setting is invalid, or the provider's API key is missing."""


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def base_url() -> str:
    return _env(BASE_URL_ENV)


def base_url_problem() -> Optional[str]:
    """Why the configured address cannot be used, or None. The address is never echoed: it may hold a pasted key."""
    url: str = base_url()
    if not url:
        return f"set {BASE_URL_ENV} for the custom provider, e.g. https://your-router.example.com/v1"
    problem: str = (f"{BASE_URL_ENV} must be a plain http(s) address such as https://your-router.example.com/v1, "
                    f"without a user name, a password or a query (the key goes in {CUSTOM_KEY_ENV})")
    try:
        parts = urlsplit(url)
        parts.port  # raises ValueError on a port that is not a number
        if "[" in parts.netloc:
            ip_address(parts.hostname or "")  # raises ValueError on a bracketed host that is not IPv6
    except ValueError:
        return problem
    is_plain: bool = (parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc
                      and not set(url) & set("?# ") and url.isascii() and url.isprintable())
    return None if is_plain else problem


def _claude(model: str) -> StructuredLLM:
    from src.agent.llm import ClaudeLLM

    return ClaudeLLM(model)


def _openrouter(model: str) -> StructuredLLM:
    from src.agent.openrouter import OpenRouterLLM  # imported lazily: only this and `custom` need the openai SDK

    return OpenRouterLLM(model)


def _custom(model: str) -> StructuredLLM:
    from src.agent.custom_endpoint import CustomEndpointLLM

    return CustomEndpointLLM(model)


@dataclass(frozen=True)
class Provider:
    name: str
    key_env: str
    default_model: str  # empty: the operator must name one
    build: Callable[[str], StructuredLLM]
    settings_problem: Callable[[], Optional[str]] = lambda: None  # what is wrong beyond the key and the model


PROVIDERS: Final[dict[str, Provider]] = {
    "openrouter": Provider("openrouter", "OPENROUTER_API_KEY", "anthropic/claude-opus-5.5", _openrouter),
    "anthropic": Provider("anthropic", "ANTHROPIC_API_KEY", CLAUDE_DEFAULT_MODEL, _claude),
    CUSTOM: Provider(CUSTOM, CUSTOM_KEY_ENV, "", _custom, base_url_problem),
}


def _has_key(provider: Provider) -> bool:
    return bool(_env(provider.key_env))


def resolve_provider(name: Optional[str] = None) -> Provider:
    """`name`, else ISR_FORGE_LLM_PROVIDER, else custom when its address is set (so text meant for the operator's own
    router never goes to a public one whose key is also in .env), else the first provider with an API key."""
    chosen: str = (name or _env(PROVIDER_ENV)).lower()
    if chosen:
        if chosen not in PROVIDERS:
            raise LLMConfigError(f"unknown LLM provider {chosen!r}; choose one of {', '.join(PROVIDERS)}")
        return PROVIDERS[chosen]
    if base_url():
        return PROVIDERS[CUSTOM]
    return next((p for p in PROVIDERS.values() if _has_key(p)), next(iter(PROVIDERS.values())))


def resolve_model(provider: Provider, model: Optional[str] = None) -> str:
    """`model`, else ISR_FORGE_MODEL, else the provider's default; validated as a plain model id."""
    chosen: str = (model or "").strip() or _env(MODEL_ENV) or provider.default_model
    if not chosen:
        raise LLMConfigError(_no_model(provider))
    if not MODEL_ID_PATTERN.fullmatch(chosen):
        raise LLMConfigError(f"invalid model id {chosen[:60]!r}: use letters, digits and . _ : / @ - only")
    return chosen


def _no_model(provider: Provider) -> str:
    return f"set {MODEL_ENV} for the {provider.name} provider: it has no default model"


def config_problem(name: Optional[str] = None, model: Optional[str] = None) -> Optional[str]:
    """Why no LLM can be built (a bad provider name, or a missing setting), or None when one can."""
    try:
        provider = resolve_provider(name)
    except LLMConfigError as exc:
        return str(exc)
    if _has_key(provider):
        has_model: bool = bool((model or "").strip() or _env(MODEL_ENV) or provider.default_model)
        return provider.settings_problem() or (None if has_model else _no_model(provider))
    if name or _env(PROVIDER_ENV) or provider.name == CUSTOM:
        return f"set {provider.key_env} for the {provider.name} provider"
    return " or ".join(f"set {p.key_env}" for p in PROVIDERS.values())


def describe(name: Optional[str] = None, model: Optional[str] = None) -> str:
    """`provider · model` for display; raises LLMConfigError on a bad setting."""
    provider = resolve_provider(name)
    return f"{provider.name} · {resolve_model(provider, model)}"


def make_llm(name: Optional[str] = None, model: Optional[str] = None) -> StructuredLLM:
    """Build the configured LLM; raises LLMConfigError instead of failing later at the first request."""
    problem: Optional[str] = config_problem(name, model)
    if problem:
        raise LLMConfigError(problem)
    provider = resolve_provider(name)
    return provider.build(resolve_model(provider, model))


def with_call_limits(llm: StructuredLLM, timeout_s: float, max_retries: int) -> StructuredLLM:
    """`llm` with a shorter request timeout and fewer retries, for one use (the design chat); an LLM without
    `with_limits` (a test double) is returned as it is. The provider and model still come only from the environment."""
    limit = getattr(llm, "with_limits", None)
    return llm if limit is None else limit(timeout_s=timeout_s, max_retries=max_retries)
