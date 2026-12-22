"""OpenRouter adapter: any OpenRouter model behind the `StructuredLLM` protocol.

OpenRouter exposes an OpenAI-compatible Chat Completions API (src/agent/openai_compatible.py).
`provider.require_parameters` makes it route only to upstream hosts that honour `response_format`, so a model can
never silently ignore the schema. The key comes from OPENROUTER_API_KEY; nothing is hard-coded.
"""

import os
from typing import Any, ClassVar, Final

import openai

from src.agent.llm import MAX_TOKENS
from src.agent.openai_compatible import OpenAICompatibleLLM

OPENROUTER_BASE_URL: Final[str] = "https://openrouter.ai/api/v1"
OPENROUTER_KEY_ENV: Final[str] = "OPENROUTER_API_KEY"
APP_TITLE: Final[str] = "ISR-Forge"  # shown on the OpenRouter activity page
ROUTING: Final[dict[str, Any]] = {"provider": {"require_parameters": True}}


class OpenRouterLLM(OpenAICompatibleLLM):
    """`model` is an OpenRouter slug such as `anthropic/claude-opus-5.5`. `effort` is not sent: OpenRouter's
    `reasoning` parameter would exclude non-reasoning models under `require_parameters`."""

    provider: ClassVar[str] = "openrouter"
    key_env: ClassVar[str] = OPENROUTER_KEY_ENV
    request_options: ClassVar[dict[str, Any]] = {"max_tokens": MAX_TOKENS, "extra_body": ROUTING}

    def __init__(self, model: str, client: openai.OpenAI | None = None) -> None:
        super().__init__(model, client or openai.OpenAI(
            base_url=OPENROUTER_BASE_URL, api_key=os.environ.get(OPENROUTER_KEY_ENV, "").strip(),
            default_headers={"X-Title": APP_TITLE}))

    @property
    def label(self) -> str:
        return "OpenRouter"

    def _not_found_message(self) -> str:
        return (f"OpenRouter has no endpoint for model {self.model!r}: either the id is wrong or no host of that model "
                "supports structured outputs (see https://openrouter.ai/models)")
