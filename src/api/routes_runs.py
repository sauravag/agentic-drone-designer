"""POST /api/runs (start a design on the worker) and GET /api/jobs/{job_id}/events (its server-sent events)."""
from functools import partial
from pathlib import Path
from typing import Final

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src import pipeline
from src.agent.report import inline
from src.api.errors import HTTP_CONFLICT, HTTP_NOT_FOUND, ApiError
from src.api.jobs import JobManager, JobQueueFull
from src.api.run_service import ClarificationNeeded, RunRequest, RunSpec, build_spec
from src.api.settings import ApiSettings
from src.api.sse import job_stream
from src.ui.progress import plan_steps
from src.ui.run_folder import write_origin

router = APIRouter()
HTTP_ACCEPTED: Final[int] = 202
QUEUE_FULL_MESSAGE: Final[str] = "Too many designs are waiting for the current run. Try again when one finishes."
UNKNOWN_JOB_MESSAGE: Final[str] = "No such job (the server may have restarted since it was started)."
SSE_HEADERS: Final[dict[str, str]] = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}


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


@router.get("/api/jobs/{job_id}/events")
async def get_job_events(job_id: str, request: Request) -> StreamingResponse:
    jobs: JobManager = request.app.state.jobs
    job = jobs.get(job_id)
    if job is None:
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_JOB_MESSAGE)
    return StreamingResponse(job_stream(job, request.is_disconnected), media_type="text/event-stream",
                             headers=SSE_HEADERS)
