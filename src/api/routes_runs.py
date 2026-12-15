"""POST /api/runs (start a design on the worker), GET /api/jobs/{job_id}/events (its server-sent events), the history
(GET /api/runs), one run's JSON, its whitelisted file downloads and its sandboxed 3D viewer."""
import logging
from functools import partial
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from src import pipeline
from src.agent.report import inline
from src.api.errors import HTTP_CONFLICT, HTTP_NOT_FOUND, ApiError
from src.api.jobs import JobManager, JobQueueFull
from src.api.run_detail import run_detail
from src.api.run_service import ClarificationNeeded, RunRequest, RunSpec, build_spec
from src.api.settings import ApiSettings
from src.api.sse import job_stream
from src.ui.progress import plan_steps
from src.ui.run_files import resolve_download
from src.ui.run_folder import (STATUS_RUNNING, UnsupportedRunError, is_regular_file, load_run_view,
                                 read_chat, read_origin, run_dir_for, write_origin)
from src.ui.run_index import RUNS_PAGE_SIZE, list_runs
from src.viewer.build import VIEWER_FILE

logger = logging.getLogger(__name__)
router = APIRouter()
HTTP_ACCEPTED: Final[int] = 202
QUEUE_FULL_MESSAGE: Final[str] = "Too many designs are waiting for the current run. Try again when one finishes."
UNKNOWN_JOB_MESSAGE: Final[str] = "No such job (the server may have restarted since it was started)."
MAX_PAGE: Final[int] = 1_000_000  # far past any real history; keeps the offset arithmetic small
SSE_HEADERS: Final[dict[str, str]] = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
UNKNOWN_RUN_MESSAGE: Final[str] = "No such run (it may have been moved or deleted, or it cannot be opened here)."
UNKNOWN_FILE_MESSAGE: Final[str] = "No such file in this run."
NO_VIEWER_MESSAGE: Final[str] = "This run has no 3D viewer."
NOSNIFF: Final[dict[str, str]] = {"X-Content-Type-Options": "nosniff"}
# Decision 10: an opaque origin even when the page is opened directly; the iframe adds its own sandbox (Phase 4).
VIEWER_HEADERS: Final[dict[str, str]] = {"Content-Security-Policy": "sandbox allow-scripts; frame-ancestors 'self'",
                                         **NOSNIFF, "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
VIEWER_MEDIA_TYPE: Final[str] = "text/html; charset=utf-8"
DEFAULT_DOWNLOAD_TYPE: Final[str] = "application/octet-stream"
DOWNLOAD_MEDIA_TYPES: Final[dict[str, str]] = {".json": "application/json", ".md": "text/markdown; charset=utf-8",
                                               ".pdf": "application/pdf"}


def _write_origin(outputs_root: Path, spec: RunSpec, run_id: str) -> None:
    write_origin(outputs_root / run_id, spec.origin)


@router.post("/api/runs")
def post_run(body: RunRequest, request: Request) -> JSONResponse:
    """202 with the job id, or 200 with a clarification (FPV). Toolchain and sheet problems never reach the queue."""
    try:
        spec = build_spec(body, pipeline.aero_cad_available(), pipeline.sitl_available())
    except ClarificationNeeded as question:
        return JSONResponse({"job_id": None, "clarification": inline(question.message)})
    settings: ApiSettings = request.app.state.settings
    jobs: JobManager = request.app.state.jobs
    try:
        # origin.json is written with the run's first file, so even an interrupted run keeps it
        job_id = jobs.submit(partial(request.app.state.runner, spec, settings),
                             plan_steps(False, spec.with_aero_cad, spec.with_sitl),
                             on_run_folder=partial(_write_origin, settings.outputs_root, spec))
    except JobQueueFull:
        raise ApiError(HTTP_CONFLICT, "busy", QUEUE_FULL_MESSAGE) from None
    return JSONResponse({"job_id": job_id, "clarification": None}, status_code=HTTP_ACCEPTED)


@router.get("/api/runs")
def get_runs(request: Request, page: int = Query(1, ge=1, le=MAX_PAGE)) -> dict:
    """The history, newest first, 50 per page (a malformed or out-of-range `page` is a 422)."""
    settings: ApiSettings = request.app.state.settings
    jobs: JobManager = request.app.state.jobs
    listing = list_runs(settings.outputs_root, page, RUNS_PAGE_SIZE, jobs.active_run_id())
    return {"items": [item.to_json() for item in listing.items], "page": listing.page,
            "page_size": listing.page_size, "total": listing.total, "has_more": listing.has_more}


@router.get("/api/jobs/{job_id}/events")
async def get_job_events(job_id: str, request: Request) -> StreamingResponse:
    jobs: JobManager = request.app.state.jobs
    job = jobs.get(job_id)
    if job is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_JOB_MESSAGE)
    return StreamingResponse(job_stream(job, request.is_disconnected), media_type="text/event-stream",
                             headers=SSE_HEADERS)


def _run_dir(request: Request, run_id: str, message: str = UNKNOWN_RUN_MESSAGE) -> Path:
    """The run's folder (only a well-formed id naming a real folder directly under the outputs root), else 404."""
    settings: ApiSettings = request.app.state.settings
    run_dir = run_dir_for(settings.outputs_root, run_id)
    if run_dir is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", message)
    return run_dir


@router.get("/api/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict:
    """The run JSON; the active job's folder reads "running" whatever its files say so far."""
    run_dir = _run_dir(request, run_id)
    try:
        body = run_detail(load_run_view(run_dir), read_origin(run_dir), read_chat(run_dir))
    except UnsupportedRunError as exc:
        logger.warning("run %s cannot be opened: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_RUN_MESSAGE) from None
    jobs: JobManager = request.app.state.jobs
    return {**body, "status": STATUS_RUNNING} if jobs.active_run_id() == run_id else body


@router.get("/api/runs/{run_id}/files/{path:path}")
def get_run_file(run_id: str, path: str, request: Request) -> FileResponse:
    """A listed download only (whitelist by equality), as an attachment that is never sniffed into HTML."""
    target = resolve_download(_run_dir(request, run_id, UNKNOWN_FILE_MESSAGE), path)
    if target is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_FILE_MESSAGE)
    return FileResponse(target, media_type=DOWNLOAD_MEDIA_TYPES.get(target.suffix, DEFAULT_DOWNLOAD_TYPE),
                        filename=target.name, content_disposition_type="attachment", headers=NOSNIFF)


@router.get("/api/runs/{run_id}/viewer")
def get_run_viewer(run_id: str, request: Request) -> Response:
    """viewer.html (a plain file only) in a sandbox with an opaque origin."""
    page = _run_dir(request, run_id, NO_VIEWER_MESSAGE) / VIEWER_FILE
    if not is_regular_file(page):
        raise ApiError(HTTP_NOT_FOUND, "not_found", NO_VIEWER_MESSAGE)
    try:
        content = page.read_bytes()
    except OSError:  # removed since the check
        raise ApiError(HTTP_NOT_FOUND, "not_found", NO_VIEWER_MESSAGE) from None
    return Response(content, media_type=VIEWER_MEDIA_TYPE, headers=VIEWER_HEADERS)
