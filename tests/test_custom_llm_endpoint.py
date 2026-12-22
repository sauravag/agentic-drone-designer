"""The `custom` provider: any OpenAI-compatible router (Bifrost, LiteLLM, vLLM) at the operator's own URL and key,
driven through the real `openai` SDK against a mock HTTP transport (no network, no cost)."""

import json
import logging
import subprocess
import sys
from typing import Any, Callable

import httpx
import openai
import pytest

from src.agent import providers
from src.agent.agent_schemas import CriticDecision
from src.agent.custom_endpoint import CustomEndpointLLM
from src.agent.llm import LLMError
from src.agent.providers import LLMConfigError

BASE_URL: str = "https://bifrost.example.com/v1"
KEY: str = "sk-bf-test-key"
MODEL: str = "openai/gpt-5.6-sol"
DECISION: CriticDecision = CriticDecision(summary="nothing to change")
Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def custom_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("ISR_FORGE_LLM_PROVIDER", "custom")
    monkeypatch.setenv("ISR_FORGE_LLM_BASE_URL", BASE_URL)
    monkeypatch.setenv("ISR_FORGE_LLM_API_KEY", KEY)
    monkeypatch.setenv("ISR_FORGE_MODEL", MODEL)
    return monkeypatch


def _completion(content: str) -> dict[str, Any]:
    return {"id": "gen-1", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}]}


def _llm(handler: Handler) -> CustomEndpointLLM:
    client = openai.OpenAI(base_url=BASE_URL, api_key=KEY, max_retries=0,
                           http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return CustomEndpointLLM(MODEL, client)


def _reply(payload: dict[str, Any], status: int = 200) -> Handler:
    return lambda request: httpx.Response(status, json=payload)


# ----------------------------------------------------------- configuration ---
def test_the_factory_builds_a_client_for_the_configured_url_key_and_model(custom_env: pytest.MonkeyPatch) -> None:
    custom_env.setenv("ISR_FORGE_LLM_API_KEY", f"  {KEY}\n")
    llm = providers.make_llm()
    assert isinstance(llm, CustomEndpointLLM) and llm.model == MODEL
    assert str(llm._client.base_url) == f"{BASE_URL}/" and llm._client.api_key == KEY
    assert providers.config_problem() is None and providers.describe() == f"custom · {MODEL}"


@pytest.mark.parametrize("name", ["ISR_FORGE_LLM_BASE_URL", "ISR_FORGE_LLM_API_KEY", "ISR_FORGE_MODEL"])
def test_each_missing_setting_is_named(custom_env: pytest.MonkeyPatch, name: str) -> None:
    custom_env.delenv(name)
    assert name in (providers.config_problem() or "")
    with pytest.raises(LLMConfigError, match=name):
        providers.make_llm()


def test_an_explicit_model_needs_no_model_setting(custom_env: pytest.MonkeyPatch) -> None:
    custom_env.delenv("ISR_FORGE_MODEL")
    assert providers.make_llm(model="team/model").model == "team/model"


def test_choosing_a_provider_does_not_load_the_openai_sdk() -> None:
    code = "import sys; from src.agent import providers; providers.config_problem(); sys.exit('openai' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_a_base_url_alone_selects_the_custom_endpoint_over_another_providers_key(
        custom_env: pytest.MonkeyPatch) -> None:
    # Text meant for the operator's own router must never go to OpenRouter because an old key is still in .env.
    custom_env.delenv("ISR_FORGE_LLM_PROVIDER")
    custom_env.setenv("OPENROUTER_API_KEY", "sk-or-old")
    assert providers.resolve_provider().name == "custom"
    custom_env.setenv("ISR_FORGE_LLM_PROVIDER", "openrouter")  # an explicit choice still wins
    assert providers.resolve_provider().name == "openrouter"


@pytest.mark.parametrize("url", ["bifrost.example.com/v1", "ftp://bifrost.example.com", "https://",
                                 "https://user:SECRET@bifrost.example.com/v1",
                                 "https://bifrost.example.com/v1?key=SECRET",
                                 "https://bifrost.example.com:SECRET/v1", "https://bifrost.example.com/a SECRET"])
def test_a_bad_base_url_is_refused_without_echoing_it(custom_env: pytest.MonkeyPatch, url: str) -> None:
    custom_env.setenv("ISR_FORGE_LLM_BASE_URL", url)
    problem = providers.config_problem() or ""
    assert "ISR_FORGE_LLM_BASE_URL" in problem and "SECRET" not in problem


@pytest.mark.parametrize(("url", "warns"), [("http://bifrost.corp:8080/v1", True), ("http://localhost:8080/v1", False),
                                            ("http://host.docker.internal:8080/v1", False), (BASE_URL, False)])
def test_plain_http_to_another_machine_is_allowed_with_a_warning(
        custom_env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, url: str, warns: bool) -> None:
    custom_env.setenv("ISR_FORGE_LLM_BASE_URL", url)
    with caplog.at_level(logging.WARNING):
        providers.make_llm()
    assert ("unencrypted" in caplog.text) is warns and KEY not in caplog.text


# ----------------------------------------------------------------- requests ---
def test_the_request_is_plain_openai_format_with_a_strict_schema() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_completion(DECISION.model_dump_json()))

    assert _llm(handler).parse("system text", "prompt text", CriticDecision) == DECISION
    (request,) = seen
    body = json.loads(request.content)
    assert str(request.url) == f"{BASE_URL}/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}" and "x-title" not in request.headers
    assert body["model"] == MODEL and body["response_format"]["json_schema"]["strict"] is True
    assert "provider" not in body and "max_tokens" not in body  # OpenRouter's routing; OpenAI's deprecated name
    assert body["max_completion_tokens"] == 16_000


@pytest.mark.parametrize(("handler", "match"), [
    (_reply({"error": {"message": "nope"}}, 404), "bifrost.example.com.*404.*ISR_FORGE_LLM_BASE_URL.*ISR_FORGE_MODEL"),
    (_reply({"error": {"message": "budget exceeded"}}, 402), "bifrost.example.com error 402: .*budget exceeded"),
    (_reply({"error": {"code": 502, "message": "overloaded"}}), "bifrost.example.com upstream error 502: overloaded"),
    (_reply(_completion('{"adjustments": 3, "summary": "s"}')), "did not match CriticDecision"),
])
def test_failures_name_the_configured_host_not_openrouter(handler: Handler, match: str) -> None:
    with pytest.raises(LLMError, match=match) as info:
        _llm(handler).parse("s", "p", CriticDecision)
    assert "OpenRouter" not in str(info.value)


def test_rejected_credentials_name_the_setting_and_never_the_body() -> None:
    with pytest.raises(LLMError, match="rejected the credentials.*ISR_FORGE_LLM_API_KEY") as info:
        _llm(_reply({"error": {"message": f"bad key {KEY}"}}, 401)).parse("s", "p", CriticDecision)
    assert KEY not in str(info.value)


def test_an_unreachable_endpoint_is_an_llm_error() -> None:
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host", request=request)

    with pytest.raises(LLMError, match="cannot reach .*bifrost.example.com"):
        _llm(offline).parse("s", "p", CriticDecision)


@pytest.mark.parametrize("code", [401, "401", 403])
def test_rejected_credentials_inside_a_200_reply_get_the_same_fixed_message(code: int | str) -> None:
    with pytest.raises(LLMError, match="rejected the credentials.*ISR_FORGE_LLM_API_KEY") as info:
        _llm(_reply({"error": {"code": code, "message": "SECRET detail"}})).parse("s", "p", CriticDecision)
    assert "SECRET" not in str(info.value)


@pytest.mark.parametrize("handler", [
    _reply({"error": {"message": f"key {KEY} is over budget; upstream said sk-proj-OTHER_1 Bearer abc.OTHER"}}, 400),
    _reply({"error": {"code": 502, "message": f"route for {KEY} failed; sk-proj-OTHER_1 Bearer abc.OTHER"}}),
    _reply({"error": f"route for {KEY} failed; sk-proj-OTHER_1 Bearer abc.OTHER"}),
])
def test_keys_echoed_in_upstream_text_are_hidden(handler: Handler) -> None:
    with pytest.raises(LLMError, match=r"\[key hidden\]") as info:
        _llm(handler).parse("s", "p", CriticDecision)
    assert KEY not in str(info.value) and "OTHER" not in str(info.value)
