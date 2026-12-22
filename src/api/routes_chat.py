"""POST /api/runs/{id}/chat: one question about a finished design, answered on the side pool and saved."""
import asyncio
import logging
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from typing import Any, Final, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.agent.llm import LLMError
from src.api import chat_service
from src.api.chat_payload import CHAT_RUN_ACTIVE, chat_json
from src.api.chat_service import ChatClosed, ChatGate, ChatTurn
from src.api.errors import (HTTP_BAD_GATEWAY, HTTP_CONFLICT, HTTP_INTERNAL, HTTP_NOT_FOUND, HTTP_TOO_MANY_REQUESTS,
                            ApiError)
from src.api.jobs import JobManager
from src.api.limits import RateLimiter
from src.api.routes_runs import UNKNOWN_RUN_MESSAGE, run_dir_or_404
from src.ui import agent_service
from src.ui.chat_text import CHAT_FAILURE, LLM_FAILURE, MAX_MESSAGE_CHARS, SAVE_FAILURE
from src.ui.run_folder import UnsupportedRunError

logger: Final[logging.Logger] = logging.getLogger(__name__)
router = APIRouter()
RATE_LIMITED_CHAT_MESSAGE: Final[str] = "Too many questions in a minute. Wait a moment and try again."
CHAT_BUSY_MESSAGE: Final[str] = "The assistant is still answering the last question about this run."
BLANK_QUESTION: Final[str] = "Write a question first."


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("message")
    @classmethod
    def _not_blank(cls, message: str) -> str:
        if not message.strip():
            raise ValueError(BLANK_QUESTION)
        return message.strip()


def _submit(jobs: JobManager, gate: ChatGate, run_id: str, run_dir: Path, message: str,
            db_path: Path) -> "Future[ChatTurn]":
    """Queue the question; the run's claim is released when the pool's work ends (done, failed or cancelled),
    not when the request does, so a dropped connection cannot let a second question overlap the first."""
    try:
        future: Future[ChatTurn] = jobs.run_side(partial(chat_service.ask, run_dir, message, db_path))
    except BaseException:
        gate.release(run_id)
        raise
    future.add_done_callback(lambda _done: gate.release(run_id))
    return future


@router.post("/api/runs/{run_id}/chat")
async def post_chat(run_id: str, body: ChatRequest, request: Request) -> dict[str, Any]:
    run_dir: Path = run_dir_or_404(request, run_id)
    jobs: JobManager = request.app.state.jobs
    if jobs.active_run_id() == run_id:
        raise ApiError(HTTP_CONFLICT, "busy", CHAT_RUN_ACTIVE)
    limiter: RateLimiter = request.app.state.chat_limiter
    if not limiter.allow():
        raise ApiError(HTTP_TOO_MANY_REQUESTS, "rate_limited", RATE_LIMITED_CHAT_MESSAGE)
    problem: Optional[str] = agent_service.llm_problem()
    if problem is not None:
        raise ApiError(HTTP_CONFLICT, "not_started", problem)
    gate: ChatGate = request.app.state.chat_gate
    if not gate.claim(run_id):
        raise ApiError(HTTP_CONFLICT, "busy", CHAT_BUSY_MESSAGE)
    future = _submit(jobs, gate, run_id, run_dir, body.message, request.app.state.settings.db_path)
    try:
        turn: ChatTurn = await asyncio.wrap_future(future)
    except ChatClosed as exc:
        raise ApiError(HTTP_CONFLICT, "not_started", exc.message) from None
    except UnsupportedRunError as exc:
        logger.warning("run %s cannot take a question: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_RUN_MESSAGE) from None
    except LLMError as exc:
        raise ApiError(HTTP_BAD_GATEWAY, "llm_failed", LLM_FAILURE.format(error=str(exc))) from None
    except ValueError:  # LLMConfigError (409) and a view with no requirements (422) go to the handlers
        raise
    except Exception:
        logger.exception("design chat on run %s failed", run_id)
        raise ApiError(HTTP_INTERNAL, "internal", CHAT_FAILURE) from None
    return {"chat": chat_json(turn.history, turn.view), "warning": None if turn.saved else SAVE_FAILURE}
