"""POST /api/runs/{id}/rerun/draft, /rerun/review and /rerun: edit a finished run's inputs, review the change, and run
it on the design worker. Plain functions, so loading the run stays off the event loop. Kept free of Streamlit."""
from typing import Any, Final

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src import pipeline
from src.api.finished_run import load_finished_run
from src.api.rerun_service import DraftRequest, RerunRequest, ReviewRequest, draft_json, rerun_spec, review
from src.api.routes_runs import HTTP_ACCEPTED, submit_design
from src.ui.agent_service import AgentRunView

router = APIRouter()
RERUN_RUN_ACTIVE: Final[str] = "This run is still being designed; edit it once it finishes."
RERUN_NEEDS_DESIGN: Final[str] = "Only a finished design can be edited and re-run."


def _finished(request: Request, run_id: str) -> AgentRunView:
    return load_finished_run(request, run_id, RERUN_RUN_ACTIVE, RERUN_NEEDS_DESIGN)[1]


@router.post("/api/runs/{run_id}/rerun/draft")
def post_draft(run_id: str, body: DraftRequest, request: Request) -> dict[str, Any]:
    return draft_json(_finished(request, run_id), body, pipeline.aero_cad_available(), pipeline.sitl_available())


@router.post("/api/runs/{run_id}/rerun/review")
def post_review(run_id: str, body: ReviewRequest, request: Request) -> dict[str, Any]:
    return review(_finished(request, run_id), body)


@router.post("/api/runs/{run_id}/rerun")
def post_rerun(run_id: str, body: RerunRequest, request: Request) -> JSONResponse:
    """202 with the job id, in POST /api/runs' shape."""
    spec = rerun_spec(_finished(request, run_id), body, pipeline.aero_cad_available(), pipeline.sitl_available())
    return JSONResponse({"job_id": submit_design(request, spec), "clarification": None}, status_code=HTTP_ACCEPTED)
