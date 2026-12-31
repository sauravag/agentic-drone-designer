"""The web tests' re-run draft: the server's own answer to POST /api/runs/{id}/rerun/draft for a chat proposal on the
"Coast watch" run of the web fixtures. Built from `draft_json` on a constructed run view (no pipeline run);
tests/test_web_rerun_fixture.py checks that the route gives the same for a real run.
"""
from typing import Any, Final

from src.api.rerun_service import DraftRequest, draft_json
from src.schemas.requirements import OperationalRequirements
from src.ui.agent_service import STATUS_CONVERGED, AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW

RUN_ID: Final[str] = "20261218T090000Z-coast"  # COAST_ID in web/src/test/shellHarness.tsx
MISSION_NAME: Final[str] = "Coast watch"
# The label is the model's own words, so it may hold markup: it must reach the page as text.
PROPOSAL: Final[dict[str, Any]] = {
    "label": "Longer, slimmer <img src=x onerror=alert(1)>", "requirements": {"endurance_hours": 3.0},
    "assumptions": {}, "knobs": {"aspect_ratio": 14.0}}
QUICK_STAGES: Final[dict[str, bool]] = {"aero_cad": False, "sitl": False}


def build_rerun_draft() -> dict[str, Any]:
    requirements = OperationalRequirements.model_validate({**G1_ELECTRIC_FW.model_dump(),
                                                           "mission_name": MISSION_NAME})
    view = AgentRunView(STATUS_CONVERGED, run_id=RUN_ID, requirements=requirements, run_stages=QUICK_STAGES)
    request = DraftRequest.model_validate({"source": "chat", "change": PROPOSAL})
    return draft_json(view, request, aero_available=False, sitl_available=False)
