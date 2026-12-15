"""GET /api/meta: what this server can do right now (LLM, toolchain, run depths)."""
from typing import Any, Optional

from fastapi import APIRouter

from src import pipeline
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.ui import agent_service, depth_rules

router = APIRouter()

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
    return {"llm": _llm_block(), "toolchain": {"aero_cad": aero, "sitl": sitl},
            "depths": list(depth_rules.depth_options(aero, sitl))}
