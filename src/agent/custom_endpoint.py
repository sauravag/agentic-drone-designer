"""The operator's own LLM router behind the `StructuredLLM` protocol: any OpenAI-compatible endpoint (Bifrost, LiteLLM,
vLLM). Its address and key come from ISR_FORGE_LLM_BASE_URL and ISR_FORGE_LLM_API_KEY; nothing is hard-coded.
"""

import logging
import os
from typing import Any, ClassVar, Final
from urllib.parse import urlsplit

import openai

from src.agent.llm import MAX_TOKENS, MODEL_ENV
from src.agent.openai_compatible import OpenAICompatibleLLM
from src.agent.providers import BASE_URL_ENV, CUSTOM_KEY_ENV, LLMConfigError, base_url

logger = logging.getLogger(__name__)

THIS_MACHINE: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})


def _client() -> openai.OpenAI:
    parts = urlsplit(base_url())
    if parts.scheme == "http" and parts.hostname not in THIS_MACHINE:
        logger.warning("the LLM key and every prompt go to %s unencrypted (http); use https if the router has it",
                       parts.hostname)
    key: str = os.environ.get(CUSTOM_KEY_ENV, "").strip()
    # The SDK also reads OPENAI_ORG_ID, OPENAI_PROJECT_ID and OPENAI_CUSTOM_HEADERS: an OpenAI account's details must
    # not go to the router, nor another key replace the router's.
    headers = {"Authorization": f"Bearer {key}", "OpenAI-Organization": openai.Omit(),
               "OpenAI-Project": openai.Omit()}
    try:
        return openai.OpenAI(base_url=base_url(), api_key=key, default_headers=headers)
    except Exception:  # an address the SDK's own parser refuses; its message can hold the address, so drop it
        raise LLMConfigError(f"the LLM client refused the address in {BASE_URL_ENV}; check it") from None


class CustomEndpointLLM(OpenAICompatibleLLM):
    provider: ClassVar[str] = "custom"
    key_env: ClassVar[str] = CUSTOM_KEY_ENV
    request_options: ClassVar[dict[str, Any]] = {"max_completion_tokens": MAX_TOKENS}  # `max_tokens` is deprecated

    def __init__(self, model: str, client: openai.OpenAI | None = None) -> None:
        super().__init__(model, client or _client())

    @property
    def label(self) -> str:
        return f"the LLM endpoint at {self._client.base_url.host}"

    def _not_found_message(self) -> str:
        return (f"{self.label} answered 404 for model {self.model!r}: check {BASE_URL_ENV} (it usually ends in /v1) "
                f"and {MODEL_ENV}")
