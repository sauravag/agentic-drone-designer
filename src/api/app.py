"""The FastAPI app: `create_app` for tests, `app` for uvicorn (settings come from the environment at start-up)."""
from contextlib import asynccontextmanager
from typing import AsyncIterator, Callable, Optional

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from src import pipeline
from src.api import routes_meta, routes_parse, routes_runs
from src.api.errors import HTTP_BAD_REQUEST, install_handlers, respond
from src.api.jobs import JobManager, RunHooks
from src.api.limits import MINUTE_S, PARSE_CALLS_PER_MINUTE, RateLimiter
from src.api.run_service import RunSpec, run_design
from src.api.request_guard import CrossSiteGuardMiddleware, host_allowed, split_authority
from src.api.settings import ApiSettings
from src.ui.agent_service import AgentRunView

DesignRunner = Callable[[RunSpec, ApiSettings, RunHooks], AgentRunView]  # tests swap in a fake engine


class EnvelopeTrustedHostMiddleware(TrustedHostMiddleware):
    """TrustedHostMiddleware whose rejection is the JSON error envelope instead of plain text."""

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
    application.state.runner = runner if runner is not None else run_design
    application.include_router(routes_meta.router)
    application.include_router(routes_parse.router)
    application.include_router(routes_runs.router)
    return application


app: FastAPI = create_app()
