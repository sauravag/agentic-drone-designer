"""One error envelope for every failure: {"error": code, "message": text, "field_errors": [...]}.

Messages pass through `report.defang` (they can carry user or LLM text); an unexpected exception is logged in full
and answered with a fixed generic message, never its text.
"""
import logging
from typing import Final, Literal, Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from src import pipeline
from src.agent import llm, providers
from src.agent.report import defang
from src.ui import agent_service
from src.ui.plain_labels import FIELD_LABELS

logger = logging.getLogger(__name__)

ErrorCode = Literal["not_started", "invalid", "rate_limited", "llm_failed", "not_found", "internal"]
INTERNAL_MESSAGE: Final[str] = "Something went wrong on the server; details are in the server log."
HTTP_CONFLICT: Final[int] = 409
HTTP_UNPROCESSABLE: Final[int] = 422
HTTP_BAD_GATEWAY: Final[int] = 502
HTTP_INTERNAL: Final[int] = 500


class ErrorBody(BaseModel):
    error: ErrorCode
    message: str
    field_errors: list[str] = []


class ApiError(Exception):
    def __init__(self, status: int, code: ErrorCode, message: str, field_errors: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.status: int = status
        self.code: ErrorCode = code
        self.message: str = message
        self.field_errors: tuple[str, ...] = tuple(field_errors)


def _respond(status: int, code: ErrorCode, message: str, field_errors: Sequence[str] = ()) -> JSONResponse:
    body = ErrorBody(error=code, message=defang(message), field_errors=[defang(e) for e in field_errors])
    return JSONResponse(status_code=status, content=body.model_dump())


def _field_error(error: dict) -> str:
    names = [part for part in error.get("loc", ()) if isinstance(part, str)]
    name = names[-1] if names else "request"
    return f"{FIELD_LABELS.get(name, name)}: {error.get('msg', 'invalid')}"


async def _on_api_error(_: Request, exc: ApiError) -> JSONResponse:
    return _respond(exc.status, exc.code, exc.message, exc.field_errors)


async def _on_not_started(_: Request, exc: Exception) -> JSONResponse:
    return _respond(HTTP_CONFLICT, "not_started", str(exc))


async def _on_invalid(_: Request, exc: Exception) -> JSONResponse:
    return _respond(HTTP_UNPROCESSABLE, "invalid", str(exc))


async def _on_request_validation(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return _respond(HTTP_UNPROCESSABLE, "invalid", "The request is not valid.",
                    [_field_error(e) for e in exc.errors()])


async def _on_llm_error(_: Request, exc: Exception) -> JSONResponse:
    return _respond(HTTP_BAD_GATEWAY, "llm_failed", str(exc))


async def _on_unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return _respond(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE)


def install_handlers(app: FastAPI) -> None:
    """Starlette picks a handler by the exception's MRO, so LLMConfigError (a ValueError) still gets 409."""
    app.add_exception_handler(ApiError, _on_api_error)
    app.add_exception_handler(pipeline.PipelineError, _on_not_started)
    app.add_exception_handler(providers.LLMConfigError, _on_not_started)
    app.add_exception_handler(agent_service.NoChangeError, _on_invalid)
    app.add_exception_handler(ValueError, _on_invalid)
    app.add_exception_handler(ValidationError, _on_invalid)
    app.add_exception_handler(RequestValidationError, _on_request_validation)
    app.add_exception_handler(llm.LLMError, _on_llm_error)
    app.add_exception_handler(Exception, _on_unexpected)
