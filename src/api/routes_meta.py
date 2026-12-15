"""GET /api/meta (what this server can do now), /api/schema (form bounds, words, defaults), /api/references."""
from typing import Any, Optional

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from src import pipeline
from src.agent.providers import LLMConfigError
from src.agent.report import defang, inline
from src.api import schema_payload
from src.api.errors import HTTP_NOT_FOUND, respond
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


@router.get("/api/schema")
def get_schema() -> dict[str, Any]:
    return schema_payload.build_schema()


@router.get("/api/references")
def get_references() -> list[dict[str, Any]]:
    return schema_payload.build_references()


@router.get("/api/references/{ref_id}/image", response_model=None)
def get_reference_image(ref_id: str) -> Response:
    path = schema_payload.reference_image_path(ref_id)  # only ever a file named in REFERENCE_IMAGES
    if path is None:
        return respond(HTTP_NOT_FOUND, "not_found", "No such reference image.")
    return FileResponse(path, media_type="image/png")
