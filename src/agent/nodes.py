"""LangGraph node functions (SRS 5). Tool nodes run the deterministic modules and write their artifacts to
outputs/<run_id>/; LLM nodes go through the StructuredLLM protocol. A design error in a tool node does
not crash the run: it is recorded as `stage_error` and handed to the critic, like a failed gate.
"""

import json
import logging
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Final, Optional

from pydantic import BaseModel

from src import pipeline
from src.fs_atomic import write_text_atomic
from src.agent import critic, report, report_pdf
from src.agent.agent_schemas import CriticDecision, OptionsExplanation, ReportNarrative, RequirementsDraft
from src.agent.drag_correction import DragCorrection, measure_drag_correction
from src.agent.llm import LLMError, StructuredLLM
from src.agent.parsing import to_requirements
from src.agent.explorer import (AERO_CAD_STAGE, ExploreOption, explore_closure, explorer_mode, unchanged_closes,
                                unchanged_closes_note)
from src.agent.prompts import CRITIC_SYSTEM, OPTIONS_SYSTEM, PARSER_SYSTEM, REPORT_SYSTEM
from src.agent.wing_levers import (CapacityPlan, CapacityReading, MassLimit, hard_mass_limit, levers_end_text,
                                   plan_after_stage_failure, plan_capacity, reading_from_cad, reading_from_stage,
                                   rating_searched, restored_levers, root_spent, with_gust_rating,
                                   with_levers_restored)
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import (CD0_CORRECTION_KEY, GUST_RATING_KEY, ROOT_THICKNESS_CAP, ROOT_THICKNESS_STEP,
                               cd0_buildup)
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import DesignState, FailureKind, SizingOutput, StageError, WingCapacityFailure
from src.tools.cost.estimate import NO_CAD_REASON
from src.tools.cost.snapshot import price_run
from src.tools.as_built.closure import ClosedDesign, size_as_built
from src.tools.as_built.gust_rating import rating_closes, search_gust_rating
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, fos_warning
from src.tools.as_built.pod_growth import forecast_overwrap_gap, forecast_overwrap_growth
from src.tools.database.matcher import ComponentNotFoundError, select_bom
from src.tools.database.seed_data import DEFAULT_DB_PATH
from src.tools.electrical.ampacity import WiringError
from src.tools.electrical.avionics_set import PowerModuleError
from src.tools.electrical.links import LinkError
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.propulsion.match_types import PropulsionMatchError
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE
from src.tools.fabrication.spar_insert_plan import CAPACITY_CAUSES
from src.tools.sizing.epp_mass import pod_diameter_for_joint_m
from src.tools.sizing.errors import (BeyondGroup3Error, MassSpiralError, NeitherPowertrainError, SizingDivergenceError,
                                     SparTubeError)
from src.tools.sizing.topology import GroupClassificationError
from src.tools.sizing.mission_solver import component_needs
from src.viewer.build import viewer_warning

logger = logging.getLogger(__name__)

MAX_ITERATIONS: Final[int] = 8  # SRS hard cap on critic loops
# Progress lines the UI maps onto its step list (src/ui/progress.py); the text is matched, so change it only here.
EXPLORING_MESSAGE: Final[str] = "compile_report: exploring options that close the design"
REPORT_MESSAGE: Final[str] = "compile_report: writing design_report.md"
PDF_MESSAGE: Final[str] = "compile_report: writing design_report.pdf"
# a knob at its bound in a pass that moved nothing (Task 15 re-review)
NO_FIX_LEFT: Final[str] = "; no automatic fix left"
CAD_FAILED_REASON: Final[str] = "aero/CAD stage failed"  # the airframe cost line when the final CAD stage failed
Update = dict[str, Any]
ArtifactCallback = Callable[[str, str], None]


class AgentStateError(RuntimeError):
    """A node ran without the state an earlier node should have produced (a routing bug)."""


@dataclass(frozen=True)
class AgentContext:
    llm: Optional[StructuredLLM]
    outputs_root: Path = pipeline.DEFAULT_OUTPUTS_ROOT
    db_path: Path = DEFAULT_DB_PATH
    with_aero_cad: bool = True
    with_sitl: bool = True
    max_iterations: int = MAX_ITERATIONS
    progress: Callable[[str], None] = field(default=lambda message: None)
    on_artifact: Optional[ArtifactCallback] = None  # (run_id, file_name), fired once a file is written


def _require(state: DesignState, *keys: str) -> list[Any]:
    values: list[Any] = [state.get(key) for key in keys]  # type: ignore[misc]
    missing: list[str] = [key for key, value in zip(keys, values) if value is None]
    if missing:
        raise AgentStateError(f"node reached without {missing}")
    return values


def _write(state: DesignState, name: str, payload: BaseModel | list | dict) -> None:
    (out_dir,) = _require(state, "out_dir")
    data = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    write_text_atomic(Path(out_dir) / name, json.dumps(data, indent=2))


def _notify(ctx: AgentContext, state: DesignState, name: str) -> None:
    """Announce a written file to the UI hook. A hook failure is logged and never fails the run."""
    if ctx.on_artifact is None or not state.get("run_id"):
        return
    try:
        ctx.on_artifact(state["run_id"], name)
    except Exception:
        logger.exception("artifact callback failed for %s", name)


def _notify_if_file(ctx: AgentContext, state: DesignState, name: str) -> None:
    """Announce a file some other module wrote, only if it landed."""
    out_dir = state.get("out_dir")
    if out_dir and (Path(out_dir) / name).is_file():
        _notify(ctx, state, name)


def _save(ctx: AgentContext, state: DesignState, name: str, payload: BaseModel | list | dict) -> None:
    _write(state, name, payload)
    _notify(ctx, state, name)


def _tool(ctx: AgentContext, message: str) -> None:
    logger.info("[Tool] %s", message)
    ctx.progress(message)


# ------------------------------------------------------------------ parse ---
def parse_requirements(state: DesignState, ctx: AgentContext) -> Update:
    """LLM -> RequirementsDraft -> deterministic SI conversion. Structured requirements skip the LLM."""
    pipeline.ensure_catalog(ctx.db_path)
    req: Optional[OperationalRequirements] = state.get("requirements")
    assumptions: tuple[str, ...] = tuple(state.get("assumptions") or ())  # notes of a structured run
    if req is None:
        if ctx.llm is None:
            return {"fatal_error": "No LLM configured to parse a natural-language request."}
        _tool(ctx, "parse_requirements: extracting the mission requirements")
        try:
            draft: RequirementsDraft = ctx.llm.parse(PARSER_SYSTEM, state["user_prompt"], RequirementsDraft)
        except LLMError as exc:
            return {"fatal_error": f"Could not parse the request: {exc}"}
        outcome = to_requirements(draft, ctx.db_path)
        if outcome.requirements is None:
            return {"clarification_needed": outcome.clarification}
        req, assumptions = outcome.requirements, outcome.assumptions
    run_id, out_dir = pipeline.create_run_dir(ctx.outputs_root, pipeline.new_run_id(req.mission_name))
    update: Update = {"requirements": req, "run_id": run_id, "out_dir": str(out_dir),
                      "assumptions": list(assumptions), "clarification_needed": None}
    _save(ctx, update, "requirements.json", req)  # type: ignore[arg-type]
    design_assumptions = state.get("design_assumptions") or DEFAULT_ASSUMPTIONS
    _save(ctx, update, "assumptions.json", design_assumptions)  # type: ignore[arg-type]
    _save(ctx, update, "fabrication.json", state.get("fabrication") or DEFAULT_FABRICATION)  # type: ignore[arg-type]
    return update


# ------------------------------------------------------------- tool nodes ---
def _assumptions(state: DesignState) -> DesignAssumptions:
    return state.get("design_assumptions") or DEFAULT_ASSUMPTIONS


def _sizing_stage(exc: Exception) -> str:
    """The stage a sizing failure is reported at: the closure selects the BOM too, so a catalog refusal stays "cots"."""
    if isinstance(exc, PropulsionMatchError):
        return critic.PROPULSION_STAGE
    return "cots" if isinstance(exc, ComponentNotFoundError) else "sizing"


AVIONICS_ERRORS: Final[tuple[type[Exception], ...]] = (WiringError, LinkError, PowerModuleError,
                                                       IncompleteAvionicsError)


def _wing_spar_refusal(exc: BaseException) -> Optional[SparTubeError]:
    """The wing spar's refusal in `exc` or its `__cause__` chain (an EPP sizing wraps it in the closure's divergence
    and the neither-powertrain error): a `SparTubeError` with a bending multiplier or a capacity cause; None else."""
    seen: Optional[BaseException] = exc
    while seen is not None:
        if isinstance(seen, SparTubeError) and (seen.bending_multiplier is not None or seen.cause in CAPACITY_CAUSES):
            return seen
        seen = seen.__cause__
    return None


def failure_kind_of(exc: Exception) -> FailureKind:
    """The kind of a failed stage, from the exception's type (never its message). Order matters: the wing spar's
    refusal (Task 6g) is wrapped by the neither-powertrain error, which is also a propulsion match error."""
    if _wing_spar_refusal(exc) is not None:
        return "wing_capacity"
    if isinstance(exc, NeitherPowertrainError):
        return "neither_powertrain"
    if isinstance(exc, (BeyondGroup3Error, GroupClassificationError)):
        return "beyond_group3"
    if isinstance(exc, PropulsionMatchError):
        return "no_propulsion_match"
    if isinstance(exc, AVIONICS_ERRORS):
        return "avionics_wiring"
    if isinstance(exc, MassSpiralError):  # an untyped divergence (pack, spar, hand launch...) is "other"
        return "mass_spiral"
    return "other"


def stage_failure(stage: str, exc: Exception) -> StageError:
    """The stage error a failed tool node records; a wing spar refusal carries its record for the critic's levers."""
    failure: StageError = {"stage": stage, "message": str(exc), "failure_kind": failure_kind_of(exc)}
    spar = _wing_spar_refusal(exc)
    if spar is not None:
        failure["wing_capacity"] = WingCapacityFailure(
            cause=spar.cause, multiplier=spar.bending_multiplier, shortfall=spar.shortfall,
            pod_m=None if spar.joint_y_m is None else pod_diameter_for_joint_m(spar.joint_y_m),
            refused_at_kg=spar.mtow_kg, diverged=_diverged(exc))
    return failure


def _diverged(exc: BaseException) -> bool:
    """Whether the sizing's mass iteration diverged on the way to `exc` (a `SizingDivergenceError` in its chain)."""
    seen: Optional[BaseException] = exc
    while seen is not None:
        if isinstance(seen, SizingDivergenceError) and not isinstance(seen, NeitherPowertrainError):
            return True
        seen = seen.__cause__
    return False


def _sizing_requirements(state: DesignState) -> OperationalRequirements:
    """The requirements sizing runs on: the user's, with an "auto" powertrain replaced by the one pinned when the
    measured drag correction was booked (a correction is only valid for the powertrain it was measured on).
    `state["requirements"]` itself never changes."""
    return pinned_requirements(state["requirements"], state.get("propulsion_pinned"))


def pinned_requirements(req: OperationalRequirements, pinned: Optional[str]) -> OperationalRequirements:
    """`req` sized on the pinned powertrain (unchanged when nothing is pinned)."""
    return req if pinned is None else req.model_copy(update={"propulsion_type": pinned})


def _with_pinned_choice(state: DesignState, sizing: SizingOutput) -> SizingOutput:
    """`sizing` carrying why "auto" chose the pinned powertrain: sizing on an explicit (pinned) powertrain records no
    choice, so the booking sizing's is re-attached. Unchanged when nothing is pinned or sizing recorded its own."""
    choice = state.get("propulsion_choice_pinned")
    if state.get("propulsion_pinned") is None or choice is None or sizing.propulsion_choice is not None:
        return sizing
    return sizing.model_copy(update={"propulsion_choice": choice})


def run_sizing(state: DesignState, ctx: AgentContext) -> Update:
    _require(state, "requirements")
    req = _sizing_requirements(state)
    overrides: dict[str, float] = state.get("sizing_overrides") or {}
    _tool(ctx, f"run_sizing (iteration {state.get('iteration_count', 0)}, overrides {overrides or 'none'})")
    cleared: Update = {"selected_bom": None, "aero_stability": None, "cad_artifacts": None, "fcs_artifacts": None,
                       "stage_error": None, "sitl_error": None}
    try:  # sized closed on the as-built kit at the default wing station (kit-fix 5.2), as every entry point
        closed = size_as_built(req, overrides, _assumptions(state), state.get("fabrication") or DEFAULT_FABRICATION,
                               ctx.db_path)
    except pipeline.DESIGN_ERRORS as exc:
        return cleared | {"sizing_results": None, "stage_error": stage_failure(_sizing_stage(exc), exc),
                          "closure_notes": []}
    sizing = _with_pinned_choice(state, closed.sizing)
    _save(ctx, state, "sizing.json", sizing)
    return cleared | {"sizing_results": sizing, "closure_notes": list(closed.warning_notes)}


def match_cots(state: DesignState, ctx: AgentContext) -> Update:
    req, sizing = _require(state, "requirements", "sizing_results")
    _tool(ctx, "match_cots: selecting catalog components")
    try:
        bom = select_bom(ctx.db_path, component_needs(sizing, req), _assumptions(state))
    except pipeline.DESIGN_ERRORS as exc:
        return {"stage_error": stage_failure("cots", exc)}
    _save(ctx, state, "bom.json", bom)
    return {"selected_bom": bom}


def _host_closed(state: DesignState, ctx: AgentContext) -> ClosedDesign:
    """The run's host closure (cached: run_sizing made it), with the BOM match_cots selected."""
    (bom,) = _require(state, "selected_bom")
    closed = size_as_built(_sizing_requirements(state), state.get("sizing_overrides") or {}, _assumptions(state),
                           state.get("fabrication") or DEFAULT_FABRICATION, ctx.db_path)
    return replace(closed, bom=bom)


def _cad_resize(state: DesignState, ctx: AgentContext) -> pipeline.Resize:
    """`closure.size_from_cad` bound to the run's inputs."""
    return pipeline.cad_resize(_sizing_requirements(state), state.get("sizing_overrides") or {}, _assumptions(state),
                               state.get("fabrication") or DEFAULT_FABRICATION, ctx.db_path)


def build_aero_cad(state: DesignState, ctx: AgentContext) -> Update:
    """Aero/CAD, re-sizing once on the CAD ledger when the balanced station's kit or pod moved (plan Task 15)."""
    if not ctx.with_aero_cad:
        return {}
    req, sizing, out_dir = _require(state, "requirements", "sizing_results", "out_dir")
    try:
        closed = replace(_host_closed(state, ctx), sizing=sizing)
        closed, aero, cad = pipeline.closed_aero_cad(_sizing_requirements(state), closed, Path(out_dir), ctx.progress,
                                                     state.get("fabrication") or DEFAULT_FABRICATION,
                                                     _cad_resize(state, ctx))
    except pipeline.DESIGN_ERRORS as exc:
        return {"stage_error": stage_failure("aero_cad", exc)}
    update: Update = {"aero_stability": aero, "cad_artifacts": cad, "closure_notes": list(closed.warning_notes)}
    if cad is not None and cad.cad_reruns:
        resized = _with_pinned_choice(state, closed.sizing)
        _save(ctx, state, "sizing.json", resized)
        _save(ctx, state, "bom.json", closed.bom)
        update |= {"sizing_results": resized, "selected_bom": closed.bom}
    _save(ctx, state, "aero.json", aero)
    _save(ctx, state, "cad.json", cad)
    return update


def generate_and_verify_fcs(state: DesignState, ctx: AgentContext) -> Update:
    req, sizing, bom, aero, cad, out_dir = _require(state, "requirements", "sizing_results", "selected_bom",
                                                    "aero_stability", "cad_artifacts", "out_dir")
    try:
        fcs = pipeline.run_sitl(req, sizing, bom, aero, cad, Path(out_dir), ctx.progress, _assumptions(state))
    except pipeline.DESIGN_ERRORS as exc:
        _notify_if_file(ctx, state, "sitl_report.json")
        return {"sitl_error": f"flight control / SITL could not complete: {exc}"}
    _notify_if_file(ctx, state, "sitl_report.json")
    _save(ctx, state, "fcs.json", fcs)
    return {"fcs_artifacts": fcs}


# ----------------------------------------------------------------- critic ---
def _gates(state: DesignState) -> list[critic.GateResult]:
    stage_error = state.get("stage_error")
    if stage_error:
        return [critic.pipeline_gate(stage_error["stage"], stage_error["message"],
                                     stage_error.get("failure_kind", ""))]
    req, sizing, bom = _require(state, "requirements", "sizing_results", "selected_bom")
    aero, cad = state.get("aero_stability"), state.get("cad_artifacts")
    if aero is None or cad is None:
        return critic.evaluate_sizing_gates(req, sizing, bom)
    gates = critic.evaluate_gates(req, sizing, bom, aero, cad,
                                  correction_area_m2=(state.get("sizing_overrides") or {}).get(CD0_CORRECTION_KEY, 0.0))
    gust = critic.flight_gust_gate(state.get("fcs_artifacts"))  # only once SITL has flown the gust cases (Task 15)
    return [_with_refusal(state, gate) for gate in gates] + ([] if gust is None else [gust])


def _with_refusal(state: DesignState, gate: critic.GateResult) -> critic.GateResult:
    """The L/D gate with the drag correction's refusal reason appended, so the failure tells the user why no fix ran."""
    sizing = state.get("sizing_results")
    if gate.name != "lift_to_drag" or sizing is None:
        return gate
    measured = measure_drag_correction(gate, sizing, state.get("aero_stability"), state.get("sizing_overrides") or {})
    if measured is None or not measured.refused:
        return gate
    return replace(gate, detail=f"{gate.detail}; {measured.reason}")


def _critic_prompt(state: DesignState, failed: list[critic.GateResult]) -> str:
    sizing = state.get("sizing_results")
    design: str = (f"{sizing.airframe_topology}, {sizing.propulsion_type}, MTOW {sizing.mtow_kg:.2f} kg, "
                   f"AR {sizing.aspect_ratio:.1f}") if sizing else "not sized"
    lines: list[str] = [f"Design: {design}", f"Current overrides: {state.get('sizing_overrides') or 'none'}",
                        "Failed gates:"] + [f"- {g.name}: {g.detail}" for g in failed]
    return "\n".join(lines)


def _llm_choices(state: DesignState, failed: list[critic.GateResult], ctx: AgentContext) -> CriticDecision:
    if ctx.llm is None:
        return CriticDecision(summary="rule-table adjustments only (no LLM)")
    try:
        return ctx.llm.parse(CRITIC_SYSTEM, _critic_prompt(state, failed), CriticDecision)
    except LLMError as exc:
        logger.warning("critic LLM unavailable, using the rule table: %s", exc)
        return CriticDecision(summary=f"rule-table adjustments only (LLM error: {exc})")


def _capacity_plan(state: DesignState, db_path: Optional[Path] = None) -> Optional[CapacityPlan]:
    """This pass's wing-capacity plan (`wing_levers`): from the wing spar refusal a stage failed on, or from the packed
    design's kit refusal and overwrap growth, judged against the critic log. None for a design with neither and no
    root step to judge (its run is unchanged). Levers stopped at a hard limit fall back to a gust rating
    (`_with_rating`, Task 6 decision A) when the run has a catalogue to size with (`db_path`)."""
    overrides: dict[str, float] = state.get("sizing_overrides") or {}
    stage_error = state.get("stage_error")
    req = state.get("requirements")
    limit = hard_mass_limit(req)
    epp = req is not None and req.wing_material == EPP_WING
    if stage_error:
        failure = stage_error.get("wing_capacity")
        if failure is None:  # another failure: a root step the previous pass took is undone (review minor 2)
            return plan_after_stage_failure(state.get("critic_log", []), overrides, stage_error["stage"],
                                            stage_error.get("failure_kind", "other"), epp)
        reading = reading_from_stage(failure, overrides, epp, limit)
    else:
        sizing, cad = state.get("sizing_results"), state.get("cad_artifacts")
        if sizing is None or cad is None:
            return None
        reading = reading_from_cad(sizing, cad, overrides, limit)
    plan = plan_capacity(reading, state.get("critic_log", []), _growth_forecast(state, reading))
    if plan.stopped and db_path is not None:
        plan = _with_rating(state, plan, db_path, limit)
    return None if reading.clean and not plan.verdict else plan


def _with_rating(state: DesignState, plan: CapacityPlan, db_path: Path, limit: Optional[MassLimit]) -> CapacityPlan:
    """Task 6 decision A: the largest gust rating (`search_gust_rating`) with which the design closes within its
    limit, the levers put back where the run's first capacity pass found them; just the levers put back when that
    design closes at the full standard; the plan unchanged (the stop stands) when the run already fell back (searched
    once) or nothing closes even at the floor."""
    overrides: dict[str, float] = state.get("sizing_overrides") or {}
    if GUST_RATING_KEY in overrides or rating_searched(state.get("critic_log", [])):
        return plan
    restored = restored_levers(state.get("critic_log", []), overrides)
    closes = rating_closes(_sizing_requirements(state), restored, _assumptions(state),
                           state.get("fabrication") or DEFAULT_FABRICATION, db_path,
                           None if limit is None else limit.kg)
    rating = search_gust_rating(closes)
    if rating is None:
        return plan
    if rating >= GUST_UDE_AT_VC_MS:
        return with_levers_restored(plan, restored)
    return with_gust_rating(plan, rating, restored)


def _growth_forecast(state: DesignState, reading: CapacityReading) -> Optional[tuple[float, float]]:
    """The overwrap growth now and one root step on, from the kit pod search alone (ruling on 6g concern 1), for a kit
    that builds with a grown pod while the root can still step; None otherwise, and once the root lever is spent (a
    step was undone: the ~70 s search would decide nothing, review minor 1)."""
    bom, sizing = state.get("selected_bom"), state.get("sizing_results")
    gap = reading.refused and reading.cause == OVERWRAP_GAP_CAUSE  # ruling B1: the gap is forecast like the growth
    if (reading.refused and not gap) or (not reading.refused and not reading.grew) or bom is None or sizing is None:
        return None
    if reading.root_scale >= ROOT_THICKNESS_CAP - 1e-9 or root_spent(state.get("critic_log", [])):
        return None
    next_scale = round(min(reading.root_scale + ROOT_THICKNESS_STEP, ROOT_THICKNESS_CAP), 6)
    forecast = forecast_overwrap_gap if gap else forecast_overwrap_growth
    return forecast(sizing, bom, state.get("fabrication") or DEFAULT_FABRICATION, next_scale)


def _with_capacity(state: DesignState, gates: list[critic.GateResult],
                   plan: Optional[CapacityPlan]) -> list[critic.GateResult]:
    """The capacity gate judged with the lever state: an overwrap growth blocks only while the root may still help
    (or a step must be undone); a stage that stays refused once the levers ran out, or a design the levers stopped at
    a hard requirement limit (6g review I1), names where they ended."""
    if plan is None:
        return gates
    if state.get("stage_error"):
        if plan.lever or not plan.reading.refused:
            return gates
        return _with_levers_end(gates, plan)
    sizing, cad = state.get("sizing_results"), state.get("cad_artifacts")
    if sizing is None or cad is None:
        return gates
    judged = [critic.wing_capacity_gate(cad, sizing.overwrap_pod_growth, growth_blocks=plan.blocks,
                                        gust_rating_ms=sizing.gust_rating_ms)
              if gate.name == critic.CAPACITY_GATE else gate for gate in gates]
    return _with_levers_end(judged, plan) if plan.stopped else judged


def _with_levers_end(gates: list[critic.GateResult], plan: CapacityPlan) -> list[critic.GateResult]:
    """The failed capacity gates' details led by where the levers ended (`levers_end_text`)."""
    return [replace(gate, detail=f"{levers_end_text(plan.reading)}: {gate.detail}")
            if critic.is_capacity_failure(gate) else gate for gate in gates]


def design_critic(state: DesignState, ctx: AgentContext) -> Update:
    iteration: int = state.get("iteration_count", 0)
    _tool(ctx, f"design_critic: checking iteration {iteration}")  # first, so the UI sees the step start
    capacity = _capacity_plan(state, ctx.db_path)
    gates = _with_capacity(state, _gates(state), capacity)
    failed = [g for g in gates if not g.passed]
    entry: dict[str, Any] = {"iteration": iteration, "gates": critic.gates_as_dicts(gates),
                             "failed": [g.name for g in failed], "changes": [], "summary": ""}
    if capacity is not None:
        entry["wing_capacity"] = capacity.record()
    update: Update = {"gate_results": critic.gates_as_dicts(gates), "validation_errors": [g.detail for g in failed]}
    if failed and state.get("converged"):  # re-entered after SITL (a failed flight gate): not converged (Task 15)
        update |= {"converged": False}
        entry[critic.AFTER_FLIGHT_KEY] = True  # shares its iteration number with the pass before the flight
    if not failed:
        update |= {"converged": True}
        entry["summary"] = "" if capacity is None else capacity.summary()
    elif iteration >= ctx.max_iterations:
        update |= {"critic_exhausted": True}
        entry["summary"] = f"iteration cap ({ctx.max_iterations}) reached"
    else:
        update |= _adjust(state, gates, failed, entry, ctx, capacity)
    logger.info("design_critic: iteration %s, failed gates %s", iteration, entry["failed"] or "none")
    log: list[dict[str, Any]] = [*state.get("critic_log", []), entry]
    _save(ctx, state, "critic_log.json", log)
    return update | {"critic_log": log}


def _propulsion(state: DesignState) -> str:
    sizing, req = state.get("sizing_results"), state.get("requirements")
    if sizing is not None:
        return sizing.propulsion_type
    return req.propulsion_type if req is not None and req.propulsion_type != "auto" else "electric"


def _adjust(state: DesignState, gates: list[critic.GateResult], failed: list[critic.GateResult],
            entry: dict[str, Any], ctx: AgentContext, capacity: Optional[CapacityPlan] = None) -> Update:
    decision = _llm_choices(state, failed, ctx)
    stage = (state.get("stage_error") or {}).get("stage")
    cad, sizing = state.get("cad_artifacts"), state.get("sizing_results")
    band, knob = (None, critic.TAILED_SM_KNOB) if sizing is None else critic.static_margin_basis(sizing.airframe_layout)
    current: dict[str, float] = state.get("sizing_overrides") or {}
    ld_gate = next((g for g in gates if g.name == "lift_to_drag"), None)
    measured = (measure_drag_correction(ld_gate, sizing, state.get("aero_stability"), current)
                if ld_gate is not None and sizing is not None else None)
    fcs, propulsion, assumptions = state.get("fcs_artifacts"), _propulsion(state), _assumptions(state)
    overrides, changes = critic.apply_adjustments(current, propulsion, decision.adjustments, gates, cad,
                                                  stage, assumptions, band=band, sm_knob=knob,
                                                  measured=measured, sizing=sizing, capacity=capacity, fcs=fcs)
    conflict = critic.gust_conflict(changes, state.get("critic_log", []))
    if conflict is not None:  # the fixes would rebuild a design already built (A -> B -> A): stop (Task 15 review)
        changes = []
    stuck: list[str] = critic.unfixable(gates, cad, stage, band=band, sm_knob=knob, measured=measured, sizing=sizing,
                                        capacity=capacity, fcs=fcs)
    bound = critic.knobs_at_bound(current, propulsion, gates, cad, stage, assumptions, band=band, sm_knob=knob,
                                  sizing=sizing, capacity=capacity, fcs=fcs)
    notes = [f"{note}{'' if changes else NO_FIX_LEFT}" for note in bound] + ([conflict] if conflict else [])
    entry["summary"] = _critic_summary(decision.summary, stuck, notes, capacity, measured)
    entry["changes"] = [f"{c.knob} {c.old:.3g} -> {c.new:.3g} ({c.source}: {c.reason})" for c in changes]
    entry["applied"] = [asdict(c) for c in changes]
    if not changes:
        return {"critic_exhausted": True}
    update: Update = {"sizing_overrides": overrides, "iteration_count": state.get("iteration_count", 0) + 1}
    return update | _pin_update(state.get("requirements"), sizing, overrides, measured)


def _critic_summary(llm_summary: str, stuck: list[str], notes: list[str], capacity: Optional[CapacityPlan],
                    measured: Optional[DragCorrection]) -> str:
    """The critic-log summary of a pass that tried to adjust: the LLM's summary, the gates with no automatic fix, the
    capacity plan, a refused drag correction, then each note (a knob at its bound, two fixes in conflict)."""
    summary = llm_summary + (f" No automatic fix for: {', '.join(stuck)}." if stuck else "")
    if capacity is not None and capacity.summary():
        summary += f" {capacity.summary()}"
    if measured is not None and measured.refused:
        summary += f" {measured.reason}."
    return summary + "".join(f" {note}." for note in notes)


def _pin_update(req: Optional[OperationalRequirements], sizing: Optional[SizingOutput], overrides: dict[str, float],
                measured: Optional[DragCorrection]) -> Update:
    """The pin after this pass: booking a correction pins the measured powertrain and why "auto" chose it; a take-back
    to zero unpins it (no correction is left to hold the powertrain); anything else leaves the pin as it is."""
    if _books_correction(req, sizing, overrides, measured):
        return {"propulsion_pinned": sizing.propulsion_type,  # type: ignore[union-attr]  # checked in _books_correction
                "propulsion_choice_pinned": sizing.propulsion_choice}  # type: ignore[union-attr]
    if measured is not None and measured.moves and overrides.get(CD0_CORRECTION_KEY, 0.0) == 0.0:
        return {"propulsion_pinned": None, "propulsion_choice_pinned": None}
    return {}


def _books_correction(req: Optional[OperationalRequirements], sizing: Optional[SizingOutput],
                      overrides: dict[str, float], measured: Optional[DragCorrection]) -> bool:
    """Whether this pass applied a non-zero measured correction to a run whose powertrain the user left on "auto"."""
    return (measured is not None and measured.moves and overrides.get(CD0_CORRECTION_KEY, 0.0) != 0.0
            and req is not None and req.propulsion_type == "auto" and sizing is not None)


# ----------------------------------------------------------------- report ---
def sitl_passed(state: DesignState) -> Optional[bool]:
    """True/False once the SITL test ran (an aborted test counts as failed); None if it never ran."""
    if state.get("sitl_error"):
        return False
    fcs = state.get("fcs_artifacts")
    return None if fcs is None else fcs.passed


def run_status(state: DesignState) -> str:
    if not state.get("converged"):
        return "not_converged"
    return "converged_sitl_failed" if sitl_passed(state) is False else "converged"


def non_convergence_note(state: DesignState) -> Optional[str]:
    """The critic's "did not pass every gate" note with its raw failure detail; None for a converged run."""
    if state.get("converged"):
        return None
    return ("NON-CONVERGENCE: the design did not pass every critic gate: "
            + "; ".join(state.get("validation_errors", [])))


def run_warnings(state: DesignState, include_non_convergence: bool = True) -> list[str]:
    """Everything the report must flag, most serious first. The web form passes `include_non_convergence=False`
    and shows the note (`non_convergence_note`) under its verdict's "Technical detail" instead."""
    sizing, aero, cad, fcs = (state.get("sizing_results"), state.get("aero_stability"),
                              state.get("cad_artifacts"), state.get("fcs_artifacts"))
    notes = state.get("closure_notes") or []
    req, bom = state.get("requirements"), state.get("selected_bom")
    # the critic's failed gate carries a blocking agreement into NON-CONVERGENCE, so it is not repeated here
    warnings: list[str] = (list(pipeline.design_warnings(sizing, aero, cad, fcs, notes, req=req, bom=bom,
                                                         show_blocking=False)) if sizing else [])
    if req is not None:
        warnings += pipeline.payload_warnings(req, bom)
    warnings += _correction_warnings(state)
    # AEP-83 UL2.3: a warning only, never a gate, since the user sets the factor (gust-flutter spec, Task 11)
    fos = fos_warning((state.get("fabrication") or DEFAULT_FABRICATION).safety_factor)
    if fos is not None:
        warnings.append(fos)
    note = non_convergence_note(state)
    if note is not None and include_non_convergence:
        warnings.insert(0, note)
    if state.get("sitl_error"):
        warnings.insert(0, state["sitl_error"])
    if state.get("viewer_error"):
        warnings.append(state["viewer_error"])
    if state.get("cost_error"):
        warnings.append(state["cost_error"])
    return warnings


def correction_area(state: DesignState) -> float:
    """The run's booked VSPAERO drag correction (m^2 drag area); 0.0 when none is booked."""
    return (state.get("sizing_overrides") or {}).get(CD0_CORRECTION_KEY, 0.0)


def _correction_warnings(state: DesignState) -> list[str]:
    """The note on a booked drag correction: what sizing booked on it, or that sizing did not close with it."""
    area, sizing = correction_area(state), state.get("sizing_results")
    if area == 0.0:
        return []
    if sizing is None:
        return [f"Sizing did not close with the measured drag correction of {area:.3f} m\u00b2 drag area."]
    return [f"Re-sized on VSPAERO's parasite drag: sizing's CD0 {cd0_buildup(sizing, state['sizing_overrides']):.4f} "
            f"plus a measured correction of {area / sizing.wing_area_m2:.4f} ({area:.3f} m\u00b2 drag area)."]


def _build_viewer(state: DesignState) -> tuple[DesignState, bool]:
    """Write viewer.html when the final design's CAD stage exported a mesh; a failure becomes a run warning.
    The flag says whether this call wrote a fresh viewer.html."""
    if not state.get("out_dir"):
        return state, False
    cad = state.get("cad_artifacts")
    if cad is None or cad.viewer_model_path is None:
        return {**state, "viewer_error": None}, False  # never build from a stale mesh of an earlier iteration
    error: Optional[str] = viewer_warning(Path(state["out_dir"]))
    return {**state, "viewer_error": error}, error is None


def _price(state: DesignState) -> DesignState:
    """Write the final design's cost.json snapshot; a pricing failure or an unreadable cost input becomes a run
    warning (`cost_error`). A failed final aero/CAD stage is named on the airframe line, not "not run"."""
    out_dir, req = state.get("out_dir"), state.get("requirements")
    if not out_dir or req is None:
        return {**state, "cost_estimate": None, "cost_error": None}
    stage_error = state.get("stage_error")
    no_cad = (f"{CAD_FAILED_REASON}: {stage_error['message']}"
              if stage_error and stage_error.get("stage") == AERO_CAD_STAGE else NO_CAD_REASON)
    cost, error = price_run(Path(out_dir), req, state.get("sizing_results"), state.get("selected_bom"),
                            state.get("cad_artifacts"), no_cad_reason=no_cad)
    return {**state, "cost_estimate": cost, "cost_error": error}


def _report_inputs(state: DesignState) -> report.ReportInputs:
    req, run_id, out_dir = _require(state, "requirements", "run_id", "out_dir")
    sizing, aero, cad, fcs = (state.get("sizing_results"), state.get("aero_stability"),
                              state.get("cad_artifacts"), state.get("fcs_artifacts"))
    warnings: list[str] = run_warnings(state)
    return report.ReportInputs(
        run_id=run_id, out_dir=Path(out_dir), requirements=req, sizing=sizing, bom=state.get("selected_bom"),
        aero=aero, cad=cad, fcs=fcs, converged=bool(state.get("converged")),
        iterations=state.get("iteration_count", 0), final_gates=state.get("gate_results", []),
        critic_log=state.get("critic_log", []), assumptions=state.get("assumptions", []), design_assumptions=_assumptions(state),
        warnings=tuple(warnings), lineage=state.get("lineage"), cost=state.get("cost_estimate"),
        closure_notes=tuple(state.get("closure_notes") or ()),
        sizing_overrides=dict(state.get("sizing_overrides") or {}))


def _options_facts(options: list[ExploreOption], state: DesignState) -> str:
    return json.dumps({"failure": state.get("validation_errors", []),
                       "options": [option.to_json() for option in options]}, indent=1)


def _explain_options(ctx: AgentContext, facts: str) -> Optional[OptionsExplanation]:
    """The optional LLM prose; an outage costs the explanation, never the run."""
    if ctx.llm is None:
        return None
    try:
        return ctx.llm.parse(OPTIONS_SYSTEM, facts, OptionsExplanation)
    except LLMError as exc:
        logger.warning("options explanation unavailable: %s", exc)
        return None


def _closure_basis(state: DesignState) -> tuple[OperationalRequirements, dict[str, float]]:
    """What the closure explorer starts from: the user's requirements on the run's pinned powertrain, and default
    knobs plus the run's measured drag correction (the explorers carry it, spec "Lifetime of a correction")."""
    area: float = correction_area(state)
    return _sizing_requirements(state), ({CD0_CORRECTION_KEY: area} if area != 0.0 else {})


def compile_report(state: DesignState, ctx: AgentContext) -> Update:
    state, viewer_built = _build_viewer(state)  # before the report inputs, so the report sees any viewer warning
    if viewer_built:  # a viewer.html an earlier iteration left behind is not announced as this run's
        _notify_if_file(ctx, state, "viewer.html")
    state = _price(state)  # likewise: the cost warning joins the run warnings (ReportInputs.cost carries the estimate)
    _notify_if_file(ctx, state, "cost.json")
    inputs = _report_inputs(state)
    mode = explorer_mode(state)
    options: list[ExploreOption] = []
    explanation: Optional[OptionsExplanation] = None
    note: Optional[str] = None
    settings = state.get("fabrication") or DEFAULT_FABRICATION  # the run's kit settings (K-73)
    req, knobs = _closure_basis(state)
    if mode == "closure" and unchanged_closes(req, inputs.design_assumptions, ctx.db_path, settings, knobs=knobs):
        mode, note = "airframe", unchanged_closes_note(state)  # no closure option would be a real fix
        inputs = replace(inputs, explorer_note=note)
    if mode == "closure":
        _tool(ctx, EXPLORING_MESSAGE)
        options = explore_closure(req, inputs.design_assumptions, ctx.db_path, settings, knobs=knobs)
        _save(ctx, state, "options.json", [option.to_json() for option in options])
        facts = _options_facts(options, state)
        explanation = _explain_options(ctx, facts) if options else None
        inputs = replace(inputs, options=tuple(options), options_explanation=explanation, options_facts=facts)
    _tool(ctx, REPORT_MESSAGE)
    narrative: ReportNarrative
    if ctx.llm is None:
        narrative = report.fallback_narrative(inputs, "no LLM configured")
    else:
        try:
            narrative = ctx.llm.parse(REPORT_SYSTEM, report.facts(inputs), ReportNarrative)
        except LLMError as exc:
            narrative = report.fallback_narrative(inputs, str(exc))
    path: Path = report.write_report(inputs, narrative)
    _tool(ctx, PDF_MESSAGE)
    pdf: Optional[Path] = report_pdf.write_pdf_report(inputs, path)
    lineage = state.get("lineage")
    options_explanation: Optional[str] = (None if explanation is None else
                                          f"{explanation.why_it_failed}\n\n{explanation.trade_offs}")
    _save(ctx, state, "run_summary.json", {
        "run_id": inputs.run_id, "status": run_status(state), "converged": inputs.converged,
        "sitl_passed": sitl_passed(state), "iterations": inputs.iterations,
        "final_overrides": state.get("sizing_overrides") or {}, "report": path.name,
        "propulsion_pinned": state.get("propulsion_pinned"),  # an "auto" run's powertrain once a correction is booked
        "run_stages": {"aero_cad": ctx.with_aero_cad, "sitl": ctx.with_sitl},  # reread on Open (run depth)
        "report_pdf": pdf.name if pdf else None,
        "non_default_assumptions": {k: list(v) for k, v in inputs.design_assumptions.non_default().items()},
        "explorer_note": note, "lineage": lineage.model_dump(mode="json") if lineage else None,
        "explorer_mode": mode, "options_explanation": options_explanation,  # reread on Open (web UI)
        "warnings": run_warnings(state, include_non_convergence=False), "non_convergence": non_convergence_note(state),
        "validation_errors": state.get("validation_errors", []), "assumption_notes": state.get("assumptions", []),
        "used_llm": ctx.llm is not None})
    return {"final_report_path": str(path), "viewer_error": state.get("viewer_error"),
            "cost_estimate": state.get("cost_estimate"), "cost_error": state.get("cost_error"),
            "explorer_mode": mode, "explorer_note": note,
            "explore_options": [option.to_json() for option in options],
            "options_explanation": options_explanation}
