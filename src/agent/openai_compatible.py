"""The `StructuredLLM` adapter for any OpenAI-compatible Chat Completions API, through the `openai` SDK.

`chat.completions.parse(response_format=Schema)` sends the Pydantic schema as a strict JSON schema and validates the
reply. The subclasses (src/agent/openrouter.py, src/agent/custom_endpoint.py) say where requests go, which setting
holds the key and what to call the service in error messages.
"""

import logging
import re
from typing import Any, ClassVar, Final, Self

import openai
from pydantic import ValidationError

from src.agent.llm import MAX_TOKENS, Effort, LLMError, SchemaT

logger = logging.getLogger(__name__)

MAX_UPSTREAM_TEXT: Final[int] = 200  # upstream error text is shown to the user: keep it short
KEY_SHAPED: Final[re.Pattern[str]] = re.compile(  # known key formats, then "name: value" pairs that hold one
    r"\b(?:sk-|xai-|gsk_|AIza)[\w*.-]+|\bBearer\s+\S+"
    r"|\b(?:api[-_ ]?key|authorization|token|secret)[\"']?\s*[=:]\s*(?:(?:Basic|Bearer)\s+)?\S+", re.IGNORECASE)
MIN_KEY_CHARS: Final[int] = 8  # a dummy key such as "none" would hide ordinary words
KEY_HIDDEN: Final[str] = "[key hidden]"
CREDENTIAL_CODES: Final[frozenset[str]] = frozenset({"401", "403", "invalid_api_key", "authentication_error",
                                                "permission_denied"})


def _clip(text: object) -> str:
    flat: str = " ".join(str(text).split())
    return flat if len(flat) <= MAX_UPSTREAM_TEXT else f"{flat[:MAX_UPSTREAM_TEXT]}…"


def _validation_summary(exc: ValidationError) -> str:
    """Field locations only: the offending values are model output and stay out of the message."""
    fields: str = ", ".join(".".join(str(p) for p in err["loc"]) or "<root>" for err in exc.errors())
    return f"{exc.error_count()} schema error(s) at {_clip(fields)}"


class OpenAICompatibleLLM:
    """Schema-constrained calls to `model`. `effort` is accepted for protocol compatibility but not sent: many models
    behind a router reject a reasoning setting."""

    provider: ClassVar[str]  # for the log
    key_env: ClassVar[str]  # the setting that holds the API key
    request_options: ClassVar[dict[str, Any]]  # the token limit's name and any extra body differ per service

    def __init__(self, model: str, client: openai.OpenAI) -> None:
        self.model: str = model
        self._client: openai.OpenAI = client

    def with_limits(self, timeout_s: float, max_retries: int) -> Self:
        """A copy whose requests time out after `timeout_s` and retry at most `max_retries` times (the SDK's own
        `with_options`); this adapter is unchanged. A timeout surfaces as LLMError ("cannot reach ...")."""
        return type(self)(self.model, self._client.with_options(timeout=timeout_s, max_retries=max_retries))

    @property
    def label(self) -> str:
        """The service's name in error messages."""
        raise NotImplementedError

    def _not_found_message(self) -> str:
        raise NotImplementedError

    def parse(self, system: str, prompt: str, schema: type[SchemaT], effort: Effort = "medium") -> SchemaT:
        completion = self._request(system, prompt, schema)
        if not completion.choices:
            raise LLMError(f"{self.label} returned no choices for {self.model}")
        choice = completion.choices[0]
        logger.info("[Tool] llm.parse provider=%s model=%s schema=%s id=%s finish=%s", self.provider, self.model,
                    schema.__name__, completion.id, choice.finish_reason)
        if choice.message is None:
            raise LLMError(f"{self.label} returned an empty choice for {self.model}")
        if choice.message.refusal:
            raise LLMError("the model declined the request")
        if choice.message.parsed is None:
            raise LLMError(f"no {schema.__name__} in the response (finish_reason={choice.finish_reason})")
        return choice.message.parsed

    def _raise_body_error(self, body: Any) -> None:
        """A router can answer HTTP 200 with {"error": {...}} and no choices (an upstream failure mid-route)."""
        if not isinstance(body, dict):
            raise LLMError(f"{self.label} answered with something other than a chat completion")
        error = body.get("error")
        if not error:
            return
        if not isinstance(error, dict):
            raise LLMError(f"{self.label} upstream error {self._safe(error)}")
        code, message = str(error.get("code", "?")), error.get("message", "")
        if code.lower() in CREDENTIAL_CODES:
            raise self._credentials_error(code, message)
        raise LLMError(f"{self.label} upstream error {self._safe(f'{code}: {message}')}")

    def _safe(self, text: object) -> str:
        """Upstream text fit to show: any key it echoes is hidden (before clipping, which could split one)."""
        own: str = self._client.api_key
        shown: str = str(text).replace(own, KEY_HIDDEN) if len(own) >= MIN_KEY_CHARS else str(text)
        return _clip(KEY_SHAPED.sub(KEY_HIDDEN, shown))

    def _credentials_error(self, code: int | str, detail: object) -> LLMError:
        """A fixed message: the reply can echo key details, so they go to the server log only, keys hidden."""
        logger.error("%s rejected the credentials (%s): %s", self.label, code, self._safe(detail))
        return LLMError(f"{self.label} rejected the credentials ({code}); check {self.key_env}")

    def _request(self, system: str, prompt: str, schema: type[SchemaT]) -> Any:
        try:
            raw = self._client.chat.completions.with_raw_response.parse(
                model=self.model, response_format=schema, **self.request_options,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
            self._raise_body_error(raw.http_response.json())  # before parse(), which would fail on choices=None
            return raw.parse()
        except openai.APIConnectionError as exc:
            raise LLMError(f"cannot reach {self.label}: {self._safe(exc)}") from exc
        except (openai.AuthenticationError, openai.PermissionDeniedError) as exc:
            raise self._credentials_error(exc.status_code, exc.message) from exc
        except openai.NotFoundError as exc:
            raise LLMError(self._not_found_message()) from exc
        except openai.APIStatusError as exc:  # 402 no credits, 429 after SDK retries, 5xx
            if str(exc.code).lower() in CREDENTIAL_CODES:
                raise self._credentials_error(exc.status_code, exc.message) from exc
            raise LLMError(f"{self.label} error {exc.status_code}: {self._safe(exc.message)}") from exc
        except openai.LengthFinishReasonError as exc:
            raise LLMError(f"no {schema.__name__} in the response (finish_reason=length)") from exc
        except openai.ContentFilterFinishReasonError as exc:
            raise LLMError("the model declined the request (content filter)") from exc
        except ValidationError as exc:
            raise LLMError(f"{self.label} call failed: the reply did not match {schema.__name__} "
                           f"({_validation_summary(exc)})") from exc
        except (openai.OpenAIError, AttributeError, TypeError, ValueError) as exc:  # malformed replies
            raise LLMError(f"{self.label} call failed ({type(exc).__name__}): {self._safe(exc)}") from exc
