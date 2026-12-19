"""POST /api/parse: a mission description in, the sheet fields it stated out (chips, origins, "assumed" notes)."""
import asyncio
from functools import partial
from typing import Any, Final, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.agent.parse_note_fields import note_fields
from src.agent.parse_preview import ParsePreview, preview
from src.api.errors import HTTP_CONFLICT, HTTP_TOO_MANY_REQUESTS, ApiError
from src.api.jobs import JobManager
from src.api.limits import RateLimiter
from src.api.schema_payload import PARSE_MAX_CHARS
from src.ui import agent_service
from src.ui.plain_labels import FIELD_LABELS
from src.ui.requirements_text import value_text

router = APIRouter()
ORIGIN_CHAT: Final[str] = "chat"
NO_LLM_MESSAGE: Final[str] = "No LLM is configured; see the settings for how to set one up."
RATE_LIMITED_MESSAGE: Final[str] = "Too many descriptions in a minute. Wait a moment and try again."


class ParseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=PARSE_MAX_CHARS)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("Describe the mission in a sentence or two.")
        return text.strip()


def _response(result: ParsePreview) -> dict[str, Any]:
    fields: dict[str, Any] = dict(result.fields)  # text verbatim: clients render it as text
    ordered: list[str] = [name for name in FIELD_LABELS if name in fields]
    return {"status": result.status, "fields": fields, "origins": {name: ORIGIN_CHAT for name in ordered},
            "chips": [{"field": name, "label": FIELD_LABELS[name], "text": value_text(name, fields[name])}
                      for name in ordered],
            "notes": list(result.notes), "note_fields": [list(note_fields(note)) for note in result.notes],
            "clarification": result.clarification}


@router.post("/api/parse")
async def post_parse(body: ParseRequest, request: Request) -> dict[str, Any]:
    # The blocking LLM call runs on the job manager's side pool, never on the event loop or the design worker.
    limiter: RateLimiter = request.app.state.parse_limiter
    if not limiter.allow():
        raise ApiError(HTTP_TOO_MANY_REQUESTS, "rate_limited", RATE_LIMITED_MESSAGE)
    problem: Optional[str] = agent_service.llm_problem()
    if problem is not None:
        raise ApiError(HTTP_CONFLICT, "not_started", problem)
    llm = agent_service.make_llm()  # LLMConfigError (a bad model setting) is a 409 through the handler
    if llm is None:  # only when the key vanished between the two calls
        raise ApiError(HTTP_CONFLICT, "not_started", NO_LLM_MESSAGE)
    jobs: JobManager = request.app.state.jobs
    result: ParsePreview = await asyncio.wrap_future(
        jobs.run_side(partial(preview, llm, body.text, request.app.state.settings.db_path)))
    return _response(result)  # an LLMError raised in the pool re-raises here: 502 via the handler
