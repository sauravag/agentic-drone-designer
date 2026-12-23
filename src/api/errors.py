"""One error envelope for every failure: {"error": code, "message": text, "field_errors": [...]}.

Messages are returned verbatim (every client renders them as text nodes). Only exceptions the API raises on purpose
(ApiError, PipelineError, LLMConfigError, NoChangeError, LLMError) carry their own text; any other exception, a stray
ValueError included, is logged in full and answered with a fixed message, never its text.
"""
import logging
from typing import Final, Literal, Mapping, Optional, Sequence, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from src import pipeline
from src.agent import llm, providers
from src.ui import agent_service
from src.ui.kit_errors import shape_error
from src.ui.plain_labels import FIELD_LABELS

logger = logging.getLogger(__name__)

ErrorCode = Literal["not_started", "busy", "invalid", "forbidden", "unsupported_media_type", "rate_limited",
                    "llm_failed", "not_found", "too_large", "internal"]
INTERNAL_MESSAGE: Final[str] = "Something went wrong on the server; details are in the server log."
INVALID_MESSAGE: Final[str] = "The request is not valid."
KIT_LOC: Final[tuple[str, str]] = ("body", "kit")  # where a request holds the laser kit settings
HTTP_CONFLICT: Final[int] = 409
HTTP_TOO_MANY_REQUESTS: Final[int] = 429
HTTP_UNPROCESSABLE: Final[int] = 422
HTTP_BAD_GATEWAY: Final[int] = 502
HTTP_INTERNAL: Final[int] = 500
HTTP_NOT_FOUND: Final[int] = 404
HTTP_PAYLOAD_TOO_LARGE: Final[int] = 413
HTTP_BAD_REQUEST: Final[int] = 400
HTTP_FORBIDDEN: Final[int] = 403
HTTP_UNSUPPORTED_MEDIA_TYPE: Final[int] = 415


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


def respond(status: int, code: ErrorCode, message: str, field_errors: Sequence[str] = (),
            headers: Optional[Mapping[str, str]] = None) -> JSONResponse:
    body = ErrorBody(error=code, message=message, field_errors=list(field_errors))
    return JSONResponse(status_code=status, content=body.model_dump(), headers=dict(headers or {}))


def _field_error(error: dict, body: object = None) -> str:
    """`body` is the request as it was sent. An error inside its kit settings is worded as the kit form's own."""
    loc = tuple(error.get("loc", ()))
    if loc[:2] == KIT_LOC and isinstance(body, dict):
        return shape_error(error, loc[len(KIT_LOC):], body.get("kit"))
    names = [part for part in error.get("loc", ()) if isinstance(part, str)]
    name = names[-1] if names else "request"
    return f"{FIELD_LABELS.get(name, name)}: {error.get('msg', 'invalid')}"


async def _on_api_error(_: Request, exc: ApiError) -> JSONResponse:
    return respond(exc.status, exc.code, exc.message, exc.field_errors)


async def _on_not_started(_: Request, exc: Exception) -> JSONResponse:
    return respond(HTTP_CONFLICT, "not_started", str(exc))


async def _on_no_change(_: Request, exc: Exception) -> JSONResponse:
    return respond(HTTP_UNPROCESSABLE, "invalid", str(exc))


async def _on_value_error(request: Request, exc: Exception) -> JSONResponse:
    """A ValueError the API did not raise on purpose: its text may carry paths or internals, so it stays in the log."""
    logger.error("ValueError on %s %s", request.method, request.url.path, exc_info=exc)
    return respond(HTTP_UNPROCESSABLE, "invalid", INVALID_MESSAGE)


async def _on_validation_error(request: Request, exc: Exception) -> JSONResponse:
    """A pydantic model built inside a route: labelled field errors (field name and message, never the input)."""
    logger.warning("Validation error on %s %s", request.method, request.url.path, exc_info=exc)
    return respond(HTTP_UNPROCESSABLE, "invalid", INVALID_MESSAGE,
                   [_field_error(dict(e)) for e in cast(ValidationError, exc).errors()])


async def _on_request_validation(_: Request, exc: Exception) -> JSONResponse:
    validation = cast(RequestValidationError, exc)
    return respond(HTTP_UNPROCESSABLE, "invalid", INVALID_MESSAGE,
                    [_field_error(e, validation.body) for e in validation.errors()])


async def _on_http_error(_: Request, exc: Exception) -> JSONResponse:
    """Starlette's own 404 / 405 (unknown path, wrong method) in the same envelope."""
    http_exc = cast(StarletteHTTPException, exc)
    code: ErrorCode = "not_found" if http_exc.status_code == HTTP_NOT_FOUND else "invalid"
    return respond(http_exc.status_code, code, str(http_exc.detail), headers=http_exc.headers)


async def _on_llm_error(_: Request, exc: Exception) -> JSONResponse:
    return respond(HTTP_BAD_GATEWAY, "llm_failed", str(exc))


async def _on_unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return respond(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE)


def install_handlers(app: FastAPI) -> None:
    """Starlette picks a handler by the exception's MRO, so LLMConfigError (a ValueError) still gets 409."""
    app.add_exception_handler(ApiError, _on_api_error)
    app.add_exception_handler(pipeline.PipelineError, _on_not_started)
    app.add_exception_handler(providers.LLMConfigError, _on_not_started)
    app.add_exception_handler(agent_service.NoChangeError, _on_no_change)
    app.add_exception_handler(ValueError, _on_value_error)
    app.add_exception_handler(ValidationError, _on_validation_error)
    app.add_exception_handler(RequestValidationError, _on_request_validation)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)
    app.add_exception_handler(llm.LLMError, _on_llm_error)
    app.add_exception_handler(Exception, _on_unexpected)
