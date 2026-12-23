"""The FastAPI app: `create_app` for tests and `src.api.server`; `app` for `uvicorn src.api.app:app`, built (with the
settings from the environment) on first access, not at import.
"""
import threading
from contextlib import asynccontextmanager
from typing import AsyncIterator, Callable, Optional

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from src import pipeline
from src.api import routes_chat, routes_explore, routes_meta, routes_parse, routes_rerun, routes_runs
from src.api.errors import HTTP_BAD_REQUEST, install_handlers, respond
from src.api.jobs import JobManager, RunHooks
from src.api.limits import CHAT_CALLS_PER_MINUTE, MINUTE_S, PARSE_CALLS_PER_MINUTE, RateLimiter
from src.api.run_gate import RunGate
from src.api.run_service import RunSpec, run_design
from src.api.request_guard import CrossSiteGuardMiddleware, host_allowed, split_authority
from src.api.settings import ApiSettings
from src.api.web_page import add_web_page
from src.ui.agent_service import AgentRunView

DesignRunner = Callable[[RunSpec, ApiSettings, RunHooks], AgentRunView]  # tests swap in a fake engine


class EnvelopeTrustedHostMiddleware(TrustedHostMiddleware):
    """TrustedHostMiddleware whose rejection is the JSON error envelope instead of plain text.

    Relies on attributes Starlette's TrustedHostMiddleware.__init__ sets (not public API, hence the starlette floor in
    pyproject's `api` extra): `self.app`, `self.allowed_hosts` and `self.allow_any`."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.allow_any or scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        authority = split_authority(Headers(scope=scope).get("host", ""), scope.get("scheme", "http"))
        if authority is not None and host_allowed(authority[0], self.allowed_hosts):
            await self.app(scope, receive, send)
            return
        response = respond(HTTP_BAD_REQUEST, "invalid", "Invalid host header")
        await response(scope, receive, send)


def create_app(settings: Optional[ApiSettings] = None, runner: Optional[DesignRunner] = None) -> FastAPI:
    # Resolved once: the host middleware needs the hosts at construction, the lifespan uses the same object.
    resolved: ApiSettings = settings if settings is not None else ApiSettings.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        pipeline.ensure_catalog(resolved.db_path)
        application.state.settings = resolved
        jobs = JobManager()  # after the catalog is seeded, so no worker starts before it exists
        application.state.jobs = jobs
        try:
            yield
        finally:
            jobs.shutdown()

    application = FastAPI(title="ISR-Forge", lifespan=lifespan)
    # Added first, so it runs inside the host check (Starlette runs the last-added middleware outermost).
    application.add_middleware(CrossSiteGuardMiddleware)
    application.add_middleware(EnvelopeTrustedHostMiddleware, allowed_hosts=list(resolved.allowed_hosts))
    install_handlers(application)
    application.state.parse_limiter = RateLimiter(PARSE_CALLS_PER_MINUTE, MINUTE_S)
    application.state.chat_limiter = RateLimiter(CHAT_CALLS_PER_MINUTE, MINUTE_S)
    application.state.chat_gate = RunGate()
    application.state.explore_gate = RunGate()
    application.state.runner = runner if runner is not None else run_design
    application.include_router(routes_meta.router)
    application.include_router(routes_parse.router)
    application.include_router(routes_runs.router)
    application.include_router(routes_chat.router)
    application.include_router(routes_explore.router)
    application.include_router(routes_rerun.router)
    if resolved.web_dir is not None:
        add_web_page(application, resolved.web_dir)
    return application


_app: Optional[FastAPI] = None
_app_lock = threading.Lock()


def __getattr__(name: str) -> FastAPI:
    """`app`, built once on first access (PEP 562), so importing this module never builds or discards an app."""
    global _app
    if name != "app":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    with _app_lock:
        if _app is None:
            _app = create_app()
        return _app
