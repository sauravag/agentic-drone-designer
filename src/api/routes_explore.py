"""POST /api/runs/{id}/explore: what would make a finished design lighter, checked on the side pool and saved to the
run folder as explore.json.

The search can take minutes, so one runs at a time for the whole server, and it goes on (and saves) when the page
leaves. `agent_service.explore` is called through its module and `write_explored` through this module's globals so a
test can replace either. Kept free of Streamlit.
"""
import asyncio
import logging
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Final, Optional

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool

from src.api.errors import HTTP_CONFLICT, HTTP_INTERNAL, ApiError
from src.api.finished_run import load_finished_run
from src.api.options_payload import can_explore, options_json
from src.api.run_gate import RunGate, submit_gated
from src.api.suggestions import suggestions
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.explore_store import write_explored
from src.ui.option_guard import is_usable
from src.ui.option_text import EXPLORE_FAILURE, NO_ALTERNATIVES, is_no_lighter, unevaluated

logger: Final[logging.Logger] = logging.getLogger(__name__)
router = APIRouter()
EXPLORE_KEY: Final[str] = "explore"  # one key: one explore at a time for the whole server
EXPLORE_RUN_ACTIVE: Final[str] = "This run is still being designed; explore it once it finishes."
EXPLORE_BUSY: Final[str] = "Alternatives are already being checked. Try again when that finishes."
EXPLORE_NEEDS_CONVERGED: Final[str] = "Alternatives need a design that works."
SAVE_FAILED: Final[str] = "The alternatives could not be saved to the run folder; details are in the server log."
SPOKEN: Final[str] = "Alternatives checked: {counts}."
SPOKEN_DAMAGED: Final[str] = "Alternatives were found but cannot be shown; details are in the server log."


@dataclass(frozen=True)
class Explored:
    options: tuple[dict[str, Any], ...]
    saved: bool


def explore_and_save(run_dir: Path, view: AgentRunView, db_path: Path) -> Explored:
    """The pool's work. It logs its own failure, because the request may be gone by then. A result that cannot be saved
    (disk, or a NaN, which JSON cannot hold) is still returned."""
    try:
        found = agent_service.explore(view, db_path)
        options = tuple(option.to_json() for option in found)
    except Exception:
        logger.exception("exploring alternatives of run %s failed", view.run_id)
        raise
    try:
        write_explored(run_dir, run_dir.name, options)
    except (OSError, ValueError):
        logger.exception("could not save the alternatives of run %s", view.run_id)
        return Explored(options, saved=False)
    return Explored(options, saved=True)


def _spoken(explored: Explored, panel: Optional[dict[str, Any]]) -> str:
    """The result in one sentence, for the page's status region. An option the time budget cut was never checked, so
    it is not counted as failing. When none of those that close is lighter, it says so: that is what was asked."""
    if not explored.options:
        return NO_ALTERNATIVES
    if panel is None:
        return SPOKEN_DAMAGED
    usable = [option for option in explored.options if is_usable(option)]
    unchecked = sum(unevaluated(option) for option in usable)
    closing, failing = len(panel["cards"]), len(panel["others"]) - unchecked
    closes = "closes" if closing == 1 else "close"
    if closing and all(is_no_lighter(option) for option in usable if option["closes"]):
        closes = f"{closes} but {'is no lighter' if closing == 1 else 'none is lighter'}"
    counts = [f"{closing} that {closes}",
              f"{failing} that {'does' if failing == 1 else 'do'} not"]
    return SPOKEN.format(counts=", ".join([*counts, f"{unchecked} not checked"] if unchecked else counts))


@router.post("/api/runs/{run_id}/explore")
async def post_explore(run_id: str, request: Request) -> dict[str, Any]:
    run_dir, view = await run_in_threadpool(load_finished_run, request, run_id, EXPLORE_RUN_ACTIVE,
                                            EXPLORE_NEEDS_CONVERGED)
    if not can_explore(view):
        raise ApiError(HTTP_CONFLICT, "not_started", EXPLORE_NEEDS_CONVERGED)
    gate: RunGate = request.app.state.explore_gate
    if not gate.claim(EXPLORE_KEY):
        raise ApiError(HTTP_CONFLICT, "busy", EXPLORE_BUSY)
    future = submit_gated(request.app.state.jobs, gate, EXPLORE_KEY,
                          partial(explore_and_save, run_dir, view, request.app.state.settings.db_path))
    try:
        # shielded: cancelling this request must not cancel work still waiting for a side worker
        explored = await asyncio.shield(asyncio.wrap_future(future))
    except Exception:  # logged by the pool's work
        raise ApiError(HTTP_INTERNAL, "internal", EXPLORE_FAILURE) from None
    options = options_json(view, explored.options)
    return {"options": options, "warning": None if explored.saved else SAVE_FAILED,
            "spoken": _spoken(explored, options["alternatives"]),
            "suggestions": suggestions(view, options, explored.options)}
