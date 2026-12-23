"""A finished design loaded for a follow-up (explore, re-run), or the error that says why it cannot take one.

`load_run_view` is called through this module's globals so a test can replace it. Kept free of Streamlit.
"""
import logging
from pathlib import Path
from typing import Final

from fastapi import Request

from src.api.errors import HTTP_CONFLICT, HTTP_INTERNAL, HTTP_NOT_FOUND, INTERNAL_MESSAGE, ApiError
from src.api.jobs import JobManager
from src.api.routes_runs import UNKNOWN_RUN_MESSAGE, run_dir_or_404
from src.ui.agent_service import AgentRunView
from src.ui.run_folder import FINISHED_DESIGN_STATUSES, UnsupportedRunError, load_run_view

logger: Final[logging.Logger] = logging.getLogger(__name__)


def load_finished_run(request: Request, run_id: str, active_message: str,
                      needs_design_message: str) -> tuple[Path, AgentRunView]:
    """The run's folder and view. Raises ApiError: 404 for an unknown or unsupported run, 409 `busy` for the active
    one, 409 `not_started` when no design came out, 500 for a record that does not validate (as GET the run does).
    Reads the whole run folder, so an async route calls it in the threadpool."""
    run_dir = run_dir_or_404(request, run_id)
    jobs: JobManager = request.app.state.jobs
    if jobs.active_run_id() == run_id:
        raise ApiError(HTTP_CONFLICT, "busy", active_message)
    try:
        view = load_run_view(run_dir)
    except UnsupportedRunError as exc:
        logger.warning("run %s cannot be opened: %s", run_id, exc)
        raise ApiError(HTTP_NOT_FOUND, "not_found", UNKNOWN_RUN_MESSAGE) from None
    except ValueError:
        logger.exception("run %s could not be loaded", run_id)
        raise ApiError(HTTP_INTERNAL, "internal", INTERNAL_MESSAGE) from None
    if view.status not in FINISHED_DESIGN_STATUSES:
        raise ApiError(HTTP_CONFLICT, "not_started", needs_design_message)
    return run_dir, view
