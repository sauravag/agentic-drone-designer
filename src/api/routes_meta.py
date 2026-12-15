"""GET /api/meta: what this server can do right now (LLM, toolchain, run depths)."""
from typing import Any, Final, Optional

from fastapi import APIRouter

from src import pipeline
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.ui import agent_service

router = APIRouter()

# Task 1 only: the same three rows `run_depth` builds, restated because run_depth imports streamlit.
# Task 2 Step 3 replaces this with `depth_rules.depth_options`.
QUICK_LABEL: Final[str] = "Quick check (seconds)"
FULL_NO_FLIGHT_LABEL: Final[str] = "Full design (minutes)"
FULL_LABEL: Final[str] = "Full design with simulated flight (minutes)"
DOCKER_HINT: Final[str] = "Needs the Docker image: docker compose up ui"
NO_SITL_HINT: Final[str] = "ArduPilot SITL is not installed here, so the simulated flight cannot run."


def _depth_rows(aero: bool, sitl: bool) -> list[dict[str, Any]]:
    full_hint: Optional[str] = DOCKER_HINT if not aero else (None if sitl else NO_SITL_HINT)
    return [
        {"id": "quick", "label": QUICK_LABEL, "available": True, "hint": None},
        {"id": "full_no_flight", "label": FULL_NO_FLIGHT_LABEL, "available": aero,
         "hint": None if aero else DOCKER_HINT},
        {"id": "full", "label": FULL_LABEL, "available": aero and sitl, "hint": full_hint},
    ]


def _llm_block() -> dict[str, Any]:
    problem: Optional[str] = agent_service.llm_problem()
    if problem is not None:
        return {"available": False, "label": None, "problem": defang(problem)}
    try:
        return {"available": True, "label": inline(agent_service.llm_label()), "problem": None}
    except LLMConfigError as exc:
        return {"available": False, "label": None, "problem": defang(str(exc))}


@router.get("/api/meta")
def get_meta() -> dict[str, Any]:
    aero, sitl = pipeline.aero_cad_available(), pipeline.sitl_available()
    return {"llm": _llm_block(), "toolchain": {"aero_cad": aero, "sitl": sitl}, "depths": _depth_rows(aero, sitl)}
