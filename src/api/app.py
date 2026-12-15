"""The FastAPI app: `create_app` for tests, `app` for uvicorn (settings come from the environment at start-up)."""
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable, Optional

from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from src import pipeline
from src.api import routes_meta
from src.api.errors import install_handlers
from src.api.settings import ApiSettings

# Task 8 narrows this to Callable[[RunSpec, ApiSettings, RunHooks], AgentRunView]; accepted and unused until then.
DesignRunner = Callable[..., Any]


def create_app(settings: Optional[ApiSettings] = None, runner: Optional[DesignRunner] = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        resolved = settings if settings is not None else ApiSettings.from_env()
        pipeline.ensure_catalog(resolved.db_path)
        application.state.settings = resolved
        yield

    application = FastAPI(title="ISR-Forge", lifespan=lifespan)
    # The host check needs the settings before the lifespan runs, so resolve them for the middleware here too.
    allowed = (settings if settings is not None else ApiSettings.from_env()).allowed_hosts
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed))
    install_handlers(application)
    application.include_router(routes_meta.router)
    return application


app: FastAPI = create_app()
