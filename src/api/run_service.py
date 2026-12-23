"""Turning a POST /api/runs body into a run: validate the sheet, check the depth against this machine's toolchain,
and run the design (on the job manager's worker) with the run's notes and origin."""
from dataclasses import dataclass
from numbers import Real
from typing import Annotated, Any, Final, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src import pipeline
from src.agent.parse_preview import FPV_CLARIFICATION
from src.api.errors import HTTP_UNPROCESSABLE, ApiError
from src.api.jobs import RunHooks
from src.api.rule_words import worded_form_errors
from src.api.settings import ApiSettings
from src.schemas.assumptions import DesignAssumptions
from src.schemas.changes import ChangeSet
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.fpv_requirements import FPV_QUAD
from src.schemas.requirements import HAND_LAUNCH_DEFAULTS, OperationalRequirements
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from src.ui.change_format import approved_knobs
from src.ui.depth_rules import DOCKER_HINT, NO_SITL_HINT, RunDepth, depth_flags
from src.ui.edit_change import Source
from src.ui.kit_form import KitForm, settings_from_form
from src.ui.plain_labels import FIELD_LABELS
from src.ui.presenters import dropped_sensor_note, parse_form
from src.ui.run_folder import RUN_ID_PATTERN, OriginRecord

PARSE_NOTES_MAX: Final[int] = 20
PARSE_NOTE_MAX_CHARS: Final[int] = 500
INVALID_SHEET_MESSAGE: Final[str] = "The mission sheet has invalid values."
NOT_A_NUMBER: Final[str] = "Input should be a number"
KIT_AND_FABRICATION: Final[str] = "Send the kit settings as kit or as fabrication, not both."


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: dict[str, Any]  # the sheet's raw values, as the Streamlit form holds them ("auto" group, ...)
    depth: RunDepth
    design_assumptions: Optional[DesignAssumptions] = None
    fabrication: Optional[FabricationSettings] = None
    kit: Optional[KitForm] = None  # the kit settings as the form states them (display units), over the defaults
    parse_notes: list[Annotated[str, StringConstraints(max_length=PARSE_NOTE_MAX_CHARS)]] = Field(
        default_factory=list, max_length=PARSE_NOTES_MAX)
    source: Literal["form", "description"] = "form"
    parent_run_id: Optional[str] = Field(default=None, pattern=RUN_ID_PATTERN.pattern)


@dataclass(frozen=True)
class RerunPlan:
    """What a re-run changes: `change`, reviewed against the finished run `view`."""
    view: AgentRunView
    change: ChangeSet
    source: Source


@dataclass(frozen=True)
class RunSpec:
    """One design to run. A re-run's requirements and assumptions are its parent's with the change applied."""
    requirements: OperationalRequirements
    with_aero_cad: bool
    with_sitl: bool
    design_assumptions: Optional[DesignAssumptions]
    fabrication: Optional[FabricationSettings]
    parse_notes: tuple[str, ...]
    origin: OriginRecord
    rerun: Optional[RerunPlan] = None


class ClarificationNeeded(Exception):
    """The request is for something not designed here (an FPV quad): answer with a question, not an error."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message: str = message


def _unreadable_hand_limits(values: dict[str, Any]) -> list[str]:
    """parse_form subtracts the hand-launch limits from their defaults, so a non-number there must not reach it."""
    return [name for name in HAND_LAUNCH_DEFAULTS if values.get(name) is not None
            and (isinstance(values[name], bool) or not isinstance(values[name], Real))]


def _requirements(sheet: dict[str, Any]) -> tuple[Optional[OperationalRequirements], list[str]]:
    """The sheet as requirements, or every problem with it at once, in the form's words."""
    bad_limits = _unreadable_hand_limits(sheet)
    requirements, errors = parse_form({**sheet, **dict.fromkeys(bad_limits)})
    if requirements is not None and not bad_limits:
        return requirements, []
    return None, [*(f"{FIELD_LABELS.get(name, name)}: {NOT_A_NUMBER}" for name in bad_limits),
                  *(worded_form_errors(errors, sheet) if requirements is None else [])]


def check_toolchain(with_aero_cad: bool, with_sitl: bool, aero_available: bool, sitl_available: bool) -> None:
    """A 409 before anything is queued or written, rather than a job that fails at once."""
    if with_aero_cad and not aero_available:
        raise pipeline.PipelineError(DOCKER_HINT)
    if with_sitl and not sitl_available:
        raise pipeline.PipelineError(NO_SITL_HINT)


def _kit_settings(request: RunRequest) -> tuple[Optional[FabricationSettings], list[str]]:
    """The run's kit settings: `fabrication` as sent, or `kit` validated over the defaults, in the panel's words."""
    if request.kit is None:
        return request.fabrication, []
    return settings_from_form(request.kit, DEFAULT_FABRICATION)


def build_spec(request: RunRequest, aero_available: bool, sitl_available: bool) -> RunSpec:
    """Raises ClarificationNeeded (FPV), ApiError 422 (invalid sheet) or PipelineError (missing toolchain: 409)."""
    if request.requirements.get("airframe_topology") == FPV_QUAD:
        raise ClarificationNeeded(FPV_CLARIFICATION)
    if request.kit is not None and request.fabrication is not None:
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", KIT_AND_FABRICATION, [])
    requirements, errors = _requirements(request.requirements)
    fabrication, kit_errors = _kit_settings(request)
    if requirements is None or kit_errors:
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", INVALID_SHEET_MESSAGE, [*errors, *kit_errors])
    with_aero_cad, with_sitl = depth_flags(request.depth)
    dropped: Optional[str] = dropped_sensor_note(request.requirements)
    notes: tuple[str, ...] = (*request.parse_notes, *(() if dropped is None else (dropped,)))
    check_toolchain(with_aero_cad, with_sitl, aero_available, sitl_available)
    return RunSpec(requirements=requirements, with_aero_cad=with_aero_cad, with_sitl=with_sitl,
                   design_assumptions=request.design_assumptions, fabrication=fabrication,
                   parse_notes=notes,
                   origin=OriginRecord(kind=request.source, parent_run_id=request.parent_run_id))


def run_design(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
    """The default design runner: the same engine calls Streamlit's form and its re-run make."""
    if spec.rerun is not None:
        plan = spec.rerun
        return agent_service.rerun(plan.view, plan.change, plan.source, settings.outputs_root, settings.db_path,
                                   spec.with_aero_cad, spec.with_sitl, hooks.progress, fabrication=spec.fabrication,
                                   on_artifact=hooks.on_artifact, parent_knobs=approved_knobs(plan.view))
    return agent_service.run(settings.outputs_root, settings.db_path, spec.with_aero_cad, spec.with_sitl,
                             hooks.progress, requirements=spec.requirements,
                             design_assumptions=spec.design_assumptions, fabrication=spec.fabrication,
                             parse_notes=spec.parse_notes, on_artifact=hooks.on_artifact)
