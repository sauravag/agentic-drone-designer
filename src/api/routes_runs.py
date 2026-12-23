"""POST /api/runs (start a design on the worker), GET /api/jobs/{job_id}/events (its server-sent events), the history
(GET /api/runs), one run's JSON, its whitelisted file downloads, its sandboxed 3D viewer and its 3D scene data."""
import logging
import os
import tempfile
import weakref
from functools import partial
from pathlib import Path
from typing import Any, Final, Iterator, Optional
from urllib.parse import quote

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.types import Receive, Scope, Send

from src import pipeline
from src.api.errors import (HTTP_CONFLICT, HTTP_INTERNAL, HTTP_NOT_FOUND, HTTP_PAYLOAD_TOO_LARGE, INTERNAL_MESSAGE,
                            ApiError)
from src.api.jobs import JobManager, JobQueueFull
from src.api.chat_payload import CHAT_RUN_ACTIVE
from src.api.run_detail import running_placeholder, run_detail
from src.api.run_service import ClarificationNeeded, RunRequest, RunSpec, build_spec
from src.api.scene_payload import SceneUnavailable, scene_payload
from src.api.settings import ApiSettings
from src.api.sse import job_stream
from src.api.stage_cards import stage_card
from src.ui.agent_service import AgentRunView
from src.ui.design_archive import ZIP_MIME, write_zip, zip_name
from src.ui.progress import plan_steps
from src.ui.run_files import RunFile, open_run_file, resolve_download
from src.ui.run_folder import (STATUS_RUNNING, OriginRecord, UnsupportedRunError, load_run_view, read_origin,
                               run_dir_for, write_origin)
from src.ui.chat_store import read_chat_history
from src.ui.run_lineage import parent_run_id_of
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
ARCHIVE_UNAVAILABLE_MESSAGE: Final[str] = "This run's files cannot be zipped."
RUN_STILL_WRITING_MESSAGE: Final[str] = "This run is still being written; download it when it finishes."
ARCHIVE_TOO_LARGE_MESSAGE: Final[str] = "This run is too large to download as one zip; download its files one by one."
# Real full-depth runs measured 54-84 MiB (SITL .BIN logs and STEP files); quick runs are a few MB. The zip is written
# to a temp file on disk and streamed from it (never held in memory), so the cap only stops a runaway folder filling
# the temp disk: 1 GiB is over ten times the largest real run.
MAX_ARCHIVE_BYTES: Final[int] = 1024 * 1024 * 1024
ARCHIVE_TEMP_PREFIX: Final[str] = "isr-forge-archive-"
SCENE_STATUS: Final[dict[str, int]] = {"not_found": HTTP_NOT_FOUND, "too_large": HTTP_CONFLICT}  # N2: 409 too_large
VIEWER_DOWNLOAD_DISPOSITION: Final[str] = 'attachment; filename="viewer.html"'
NOSNIFF: Final[dict[str, str]] = {"X-Content-Type-Options": "nosniff"}
# Decision 10: an opaque origin even when the page is opened directly (the iframe adds its own sandbox in Phase 4),
# and nothing loads from anywhere: the page is self-contained (inline script and style, three.js as data: modules
# through its import map, the model inlined as JSON), so no fetch, beacon or CDN request can leave it.
VIEWER_CSP: Final[str] = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' data:; "
                          "style-src 'unsafe-inline'; img-src data: blob:")
VIEWER_HEADERS: Final[dict[str, str]] = {"Content-Security-Policy": VIEWER_CSP, **NOSNIFF,
                                         "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
READ_CHUNK_BYTES: Final[int] = 1 << 16
VIEWER_MEDIA_TYPE: Final[str] = "text/html; charset=utf-8"
DEFAULT_DOWNLOAD_TYPE: Final[str] = "application/octet-stream"
DOWNLOAD_MEDIA_TYPES: Final[dict[str, str]] = {".json": "application/json", ".md": "text/markdown; charset=utf-8",
                                               ".pdf": "application/pdf"}


def stage_card_json(outputs_root: Path, run_id: str, name: str) -> Optional[dict[str, Any]]:
    """The card for one stage file of a run, as JSON, or None (no card, or the run folder is not usable)."""
    run_dir = run_dir_for(outputs_root, run_id)
    card = None if run_dir is None else stage_card(run_dir, name)
    return None if card is None else card.to_json()


def _write_origin(outputs_root: Path, spec: RunSpec, run_id: str) -> None:
    write_origin(outputs_root / run_id, spec.origin)


def submit_design(request: Request, spec: RunSpec) -> str:
    """Queue the design (a new run or a re-run) and return its job id; ApiError 409 `busy` when the queue is full."""
    settings: ApiSettings = request.app.state.settings
    jobs: JobManager = request.app.state.jobs
    try:
        # origin.json is written with the run's first file, so even an interrupted run keeps it
        return jobs.submit(partial(request.app.state.runner, spec, settings),
                           plan_steps(False, spec.with_aero_cad, spec.with_sitl),
                           on_run_folder=partial(_write_origin, settings.outputs_root, spec),
                           describe_stage=partial(stage_card_json, settings.outputs_root),
                           mission_name=spec.requirements.mission_name)
    except JobQueueFull:
        raise ApiError(HTTP_CONFLICT, "busy", QUEUE_FULL_MESSAGE) from None


@router.post("/api/runs")
def post_run(body: RunRequest, request: Request) -> JSONResponse:
    """202 with the job id, or 200 with a clarification (FPV). Toolchain and sheet problems never reach the queue."""
    try:
        spec = build_spec(body, pipeline.aero_cad_available(), pipeline.sitl_available())
    except ClarificationNeeded as question:
        return JSONResponse({"job_id": None, "clarification": question.message})
    return JSONResponse({"job_id": submit_design(request, spec), "clarification": None}, status_code=HTTP_ACCEPTED)


@router.get("/api/runs")
def get_runs(request: Request, page: int = Query(1, ge=1, le=MAX_PAGE)) -> dict:
    """The history, newest first, 50 per page (a malformed or out-of-range `page` is a 422)."""
    settings: ApiSettings = request.app.state.settings
    jobs: JobManager = request.app.state.jobs
    listing = list_runs(settings.outputs_root, page, RUNS_PAGE_SIZE, jobs.active_run_id())
    return {"items": [item.to_json() for item in listing.items], "page": listing.page,
            "page_size": listing.page_size, "total": listing.total, "has_more": listing.has_more}


@router.get("/api/jobs")
def get_jobs(request: Request) -> dict:
    """The jobs still queued or running, oldest first: what a reloaded page offers to return to."""
    jobs: JobManager = request.app.state.jobs
    rows = (job.unfinished_summary() for job in jobs.unfinished())
    return {"jobs": [row for row in rows if row is not None]}  # a job that just finished drops out


@router.get("/api/jobs/{job_id}/events")
async def get_job_events(job_id: str, request: Request) -> StreamingResponse:
    jobs: JobManager = request.app.state.jobs
    job = jobs.get(job_id)
    if job is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_JOB_MESSAGE)
    return StreamingResponse(job_stream(job, request.is_disconnected), media_type="text/event-stream",
                             headers=SSE_HEADERS)


def run_dir_or_404(request: Request, run_id: str, message: str = UNKNOWN_RUN_MESSAGE) -> Path:
    """The run's folder (only a well-formed id naming a real folder directly under the outputs root), else 404."""
    settings: ApiSettings = request.app.state.settings
    run_dir = run_dir_for(settings.outputs_root, run_id)
    if run_dir is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", message)
    return run_dir


def _parent_view(outputs_root: Path, view: AgentRunView, origin: Optional[OriginRecord]) -> Optional[AgentRunView]:
    """The run this one was derived from, when its folder is still there and opens; else None."""
    parent_id = parent_run_id_of(view, origin)
    parent_dir = None if parent_id is None else run_dir_for(outputs_root, parent_id)
    if parent_dir is None:
        return None
    try:
        return load_run_view(parent_dir)
    except ValueError:  # not an operational run (UnsupportedRunError) or a record that does not validate
        logger.warning("parent run %s of %s cannot be opened", parent_id, view.run_id, exc_info=True)
        return None


@router.get("/api/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict:
    """The run JSON; the active job's folder reads "running" whatever its files say so far (before its
    requirements.json exists, a minimal running body)."""
    run_dir = run_dir_or_404(request, run_id)
    jobs: JobManager = request.app.state.jobs
    is_active = jobs.active_run_id() == run_id
    try:
        view, origin = load_run_view(run_dir), read_origin(run_dir)
        settings: ApiSettings = request.app.state.settings
        body = run_detail(view, origin, read_chat_history(run_dir), _parent_view(settings.outputs_root, view, origin))
    except UnsupportedRunError as exc:
        if is_active:
            return running_placeholder(run_id)
        logger.warning("run %s cannot be opened: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_RUN_MESSAGE) from None
    except ValueError:  # a record that does not validate (pydantic) or a bug: a server fault, not a missing run
        if is_active:  # the run is still writing its files; a half-written one reads as running
            logger.warning("active run %s does not read yet", run_id, exc_info=True)
            return running_placeholder(run_id)
        logger.exception("run %s could not be turned into its JSON", run_id)
        raise ApiError(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE) from None
    if not is_active:
        return body
    # never offer a link that would answer 409 while the run is still writing its files
    return {**body, "status": STATUS_RUNNING, "archive_url": None, "viewer_download_url": None, "scene_url": None,
            "chat_info": {**body["chat_info"], "closed_reason": CHAT_RUN_ACTIVE},
            "options": {**body["options"], "can_explore": False}}


def close_fd(fd: int) -> None:
    os.close(fd)


def _close_later(fd: int) -> None:
    close_fd(fd)  # looked up at call time


class FdStream:
    """Owns an open file descriptor for one response: closed exactly once, whether the body is streamed to the end,
    abandoned part-way, or never iterated at all (the response's background task, the generator's `finally` and,
    for a response dropped before it was sent, garbage collection all call the same idempotent close)."""

    def __init__(self, fd: int) -> None:
        self._fd: int = fd
        self._finalizer = weakref.finalize(self, _close_later, fd)  # runs at most once

    def close(self) -> None:
        self._finalizer()

    def chunks(self) -> Iterator[bytes]:
        try:
            while chunk := os.read(self._fd, READ_CHUNK_BYTES):
                yield chunk
        finally:
            self.close()


def _attachment(name: str) -> str:
    """Content-Disposition for a download (RFC 6266 filename* when the name is not plain ASCII)."""
    quoted = quote(name)
    return f'attachment; filename="{name}"' if quoted == name else f"attachment; filename*=utf-8''{quoted}"


def _stream(opened: RunFile, media_type: str, headers: dict[str, str]) -> StreamingResponse:
    stream = FdStream(opened.fd)
    return StreamingResponse(stream.chunks(), media_type=media_type, background=BackgroundTask(stream.close),
                             headers={**headers, "Content-Length": str(opened.size)})


@router.get("/api/runs/{run_id}/files/{path:path}")
def get_run_file(run_id: str, path: str, request: Request) -> StreamingResponse:
    """A listed download only (whitelist by equality), streamed from the descriptor that was checked (no link, a
    regular file), as an attachment that is never sniffed into HTML."""
    run_dir = run_dir_or_404(request, run_id, UNKNOWN_FILE_MESSAGE)
    listed = resolve_download(run_dir, path)
    opened = open_run_file(run_dir, path) if listed is not None else None
    if listed is None or opened is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_FILE_MESSAGE)
    return _stream(opened, DOWNLOAD_MEDIA_TYPES.get(listed.suffix, DEFAULT_DOWNLOAD_TYPE),
                   {**NOSNIFF, "Content-Disposition": _attachment(listed.name)})


@router.get("/api/runs/{run_id}/viewer")
def get_run_viewer(run_id: str, request: Request, download: bool = False) -> StreamingResponse:
    """viewer.html (a regular file, never through a link, never a FIFO) in a sandbox with an opaque origin;
    `?download=true` adds an attachment disposition (a fixed filename) so the browser saves it."""
    opened = open_run_file(run_dir_or_404(request, run_id, NO_VIEWER_MESSAGE), VIEWER_FILE)
    if opened is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", NO_VIEWER_MESSAGE)
    headers = {**VIEWER_HEADERS, "Content-Disposition": VIEWER_DOWNLOAD_DISPOSITION} if download else VIEWER_HEADERS
    return _stream(opened, VIEWER_MEDIA_TYPE, headers)


def _folder_bytes(run_dir: Path) -> int:
    """The summed size of the regular files under the run folder (links are not followed or counted).

    A guard, not an exact figure: it may overcount (temp files and design.json, which build_zip skips or replaces),
    which only errs toward refusing. It is checked before build_zip and not atomically with it; a file grown in
    between would need local write access to the outputs folder, the active run already returns 409, and build_zip is
    shared with Streamlit, so it is left unchanged."""
    total = 0
    for path in run_dir.rglob("*"):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return total


@router.get("/api/runs/{run_id}/archive")
def get_run_archive(run_id: str, request: Request) -> FileResponse:
    """The run as one zip, the one Streamlit offers (design.json plus every regular file in the run folder; links
    and files outside the folder are skipped by `build_zip`). The active run is 409; a run that cannot be zipped
    (unsupported, folder gone, a file that cannot be read) is 404 in words; a record that does not validate is 500."""
    run_dir = run_dir_or_404(request, run_id)
    jobs: JobManager = request.app.state.jobs
    if jobs.active_run_id() == run_id:
        raise ApiError(HTTP_CONFLICT, "busy", RUN_STILL_WRITING_MESSAGE)
    try:
        view = load_run_view(run_dir)
    except UnsupportedRunError as exc:
        logger.warning("run %s cannot be zipped: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", ARCHIVE_UNAVAILABLE_MESSAGE) from None
    except ValueError:  # a record that does not validate: a server fault, as in GET /api/runs/{id}
        logger.exception("run %s could not be read for its zip", run_id)
        raise ApiError(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE) from None
    # Everything that can fail is done before the temp file exists, so nothing comes between making it and handing it
    # to the response, which removes it.
    headers = {**NOSNIFF, "Cache-Control": "no-store", "Content-Disposition": _attachment(zip_name(view))}
    try:
        if _folder_bytes(run_dir) > MAX_ARCHIVE_BYTES:
            raise ApiError(HTTP_PAYLOAD_TOO_LARGE, "too_large", ARCHIVE_TOO_LARGE_MESSAGE)
        zip_path = _zip_to_temp_file(view)
    except (ValueError, OSError) as exc:  # a path outside the folder, the folder gone, or a file that cannot be read
        logger.warning("run %s cannot be zipped: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", ARCHIVE_UNAVAILABLE_MESSAGE) from None
    return TempFileResponse(zip_path, media_type=ZIP_MIME, headers=headers)


class TempFileResponse(FileResponse):
    """A FileResponse for a temp file it owns: the file is removed however the send ends. Not a background task:
    on ASGI 2.4+ a client that goes away raises inside `send`, and Starlette then skips the background task."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            Path(self.path).unlink(missing_ok=True)


def _zip_to_temp_file(view: AgentRunView) -> Path:
    """The run's zip written to a new private temp file (removed here if writing fails; `TempFileResponse` removes it
    once sent)."""
    fd, name = tempfile.mkstemp(prefix=ARCHIVE_TEMP_PREFIX, suffix=".zip")
    zip_path = Path(name)
    try:
        with os.fdopen(fd, "wb") as target:
            write_zip(view, target)
    except BaseException:
        zip_path.unlink(missing_ok=True)
        raise
    return zip_path


@router.get("/api/runs/{run_id}/scene")
def get_run_scene(run_id: str, request: Request) -> JSONResponse:
    """The aircraft mesh and flight replay as drawable JSON (every file read through `open_run_file`). The active run
    is 409 `busy`; no model, a linked or unreadable one is 404 in words; a mesh over the triangle cap is 409
    `too_large`; a replay that cannot be read is dropped (`replay: null`) and the mesh is still served."""
    run_dir = run_dir_or_404(request, run_id)
    jobs: JobManager = request.app.state.jobs
    if jobs.active_run_id() == run_id:
        raise ApiError(HTTP_CONFLICT, "busy", RUN_STILL_WRITING_MESSAGE)
    try:
        view = load_run_view(run_dir)
    except UnsupportedRunError as exc:
        logger.warning("run %s has no scene: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_RUN_MESSAGE) from None
    except ValueError:  # a record that does not validate: a server fault, as in GET /api/runs/{id}
        logger.exception("run %s could not be read for its scene", run_id)
        raise ApiError(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE) from None
    try:
        body = scene_payload(run_dir, view)
    except SceneUnavailable as exc:
        raise ApiError(SCENE_STATUS[exc.code], exc.code, exc.message) from None
    return JSONResponse(body, headers={**NOSNIFF, "Cache-Control": "no-store"})
