"""The design critic's adjustment step (moved from nodes.py, gust-flutter Task 15 re-review: a pure move): ask the LLM
for knob moves, apply them with the rule table (`critic.apply_adjustments`), stop on a gust fix that would rebuild a
design already built or on no change, write the pass's critic-log summary, and pin the powertrain a booked drag
correction measured. `nodes.design_critic` calls `adjust`; nodes keeps the old private names as aliases."""

import logging
from collections.abc import Mapping
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Final, Optional

from src.agent import critic
from src.agent.agent_schemas import CriticDecision
from src.agent.drag_correction import DragCorrection, measure_drag_correction
from src.agent.llm import LLMError
from src.agent.prompts import CRITIC_SYSTEM
from src.agent.wing_levers import CapacityPlan
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.knobs import CD0_CORRECTION_KEY
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import DesignState, SizingOutput

if TYPE_CHECKING:  # nodes imports this module
    from src.agent.nodes import AgentContext

logger = logging.getLogger(__name__)

Update = dict[str, Any]
# a knob at its bound in a pass that moved nothing (Task 15 re-review)
NO_FIX_LEFT: Final[str] = "; no automatic fix left"


def design_assumptions_of(state: DesignState) -> DesignAssumptions:
    return state.get("design_assumptions") or DEFAULT_ASSUMPTIONS


def critic_prompt(state: DesignState, failed: list[critic.GateResult]) -> str:
    sizing = state.get("sizing_results")
    design: str = (f"{sizing.airframe_topology}, {sizing.propulsion_type}, MTOW {sizing.mtow_kg:.2f} kg, "
                   f"AR {sizing.aspect_ratio:.1f}") if sizing else "not sized"
    lines: list[str] = [f"Design: {design}", f"Current overrides: {state.get('sizing_overrides') or 'none'}",
                        "Failed gates:"] + [f"- {g.name}: {g.detail}" for g in failed]
    return "\n".join(lines)


def llm_choices(state: DesignState, failed: list[critic.GateResult], ctx: "AgentContext") -> CriticDecision:
    if ctx.llm is None:
        return CriticDecision(summary="rule-table adjustments only (no LLM)")
    try:
        return ctx.llm.parse(CRITIC_SYSTEM, critic_prompt(state, failed), CriticDecision)
    except LLMError as exc:
        logger.warning("critic LLM unavailable, using the rule table: %s", exc)
        return CriticDecision(summary=f"rule-table adjustments only (LLM error: {exc})")


def propulsion(state: DesignState) -> str:
    sizing, req = state.get("sizing_results"), state.get("requirements")
    if sizing is not None:
        return sizing.propulsion_type
    return req.propulsion_type if req is not None and req.propulsion_type != "auto" else "electric"


def packed_pod_m(state: Mapping[str, Any]) -> Optional[float]:
    """The pod diameter the iteration's CAD packed (what VSPAERO's drag was measured on); None without one."""
    cad = state.get("cad_artifacts")
    return None if cad is None else cad.fuselage_diameter_m


def adjust(state: DesignState, gates: list[critic.GateResult], failed: list[critic.GateResult],
           entry: dict[str, Any], ctx: "AgentContext", capacity: Optional[CapacityPlan] = None) -> Update:
    decision = llm_choices(state, failed, ctx)
    stage = (state.get("stage_error") or {}).get("stage")
    cad, sizing = state.get("cad_artifacts"), state.get("sizing_results")
    band, knob = (None, critic.TAILED_SM_KNOB) if sizing is None else critic.static_margin_basis(sizing.airframe_layout)
    current: dict[str, float] = state.get("sizing_overrides") or {}
    ld_gate = next((g for g in gates if g.name == "lift_to_drag"), None)
    measured = (measure_drag_correction(ld_gate, sizing, state.get("aero_stability"), current,
                                        pod_m=packed_pod_m(state))
                if ld_gate is not None and sizing is not None else None)
    fcs, powertrain, assumptions = state.get("fcs_artifacts"), propulsion(state), design_assumptions_of(state)
    overrides, changes = critic.apply_adjustments(current, powertrain, decision.adjustments, gates, cad,
                                                  stage, assumptions, band=band, sm_knob=knob,
                                                  measured=measured, sizing=sizing, capacity=capacity, fcs=fcs)
    conflict = critic.gust_conflict(changes, state.get("critic_log", []))
    if conflict is not None:  # the fixes would rebuild a design already built (A -> B -> A): stop (Task 15 review)
        changes = []
    stuck: list[str] = critic.unfixable(gates, cad, stage, band=band, sm_knob=knob, measured=measured, sizing=sizing,
                                        capacity=capacity, fcs=fcs)
    bound = critic.knobs_at_bound(current, powertrain, gates, cad, stage, assumptions, band=band, sm_knob=knob,
                                  sizing=sizing, capacity=capacity, fcs=fcs)
    notes = [f"{note}{'' if changes else NO_FIX_LEFT}" for note in bound] + ([conflict] if conflict else [])
    entry["summary"] = critic_summary(decision.summary, stuck, notes, capacity, measured)
    entry["changes"] = [f"{c.knob} {c.old:.3g} -> {c.new:.3g} ({c.source}: {c.reason})" for c in changes]
    entry["applied"] = [asdict(c) for c in changes]
    if not changes:
        return {"critic_exhausted": True}
    update: Update = {"sizing_overrides": overrides, "iteration_count": state.get("iteration_count", 0) + 1}
    return update | pin_update(state.get("requirements"), sizing, overrides, measured)


def critic_summary(llm_summary: str, stuck: list[str], notes: list[str], capacity: Optional[CapacityPlan],
                   measured: Optional[DragCorrection]) -> str:
    """The critic-log summary of a pass that tried to adjust: the LLM's summary, the gates with no automatic fix, the
    capacity plan, a refused drag correction, then each note (a knob at its bound, two fixes in conflict)."""
    summary = llm_summary + (f" No automatic fix for: {', '.join(stuck)}." if stuck else "")
    if capacity is not None and capacity.summary():
        summary += f" {capacity.summary()}"
    if measured is not None and measured.refused:
        summary += f" {measured.reason}."
    return summary + "".join(f" {note}." for note in notes)


def pin_update(req: Optional[OperationalRequirements], sizing: Optional[SizingOutput], overrides: dict[str, float],
               measured: Optional[DragCorrection]) -> Update:
    """The pin after this pass: booking a correction pins the measured powertrain and why "auto" chose it; a take-back
    to zero unpins it (no correction is left to hold the powertrain); anything else leaves the pin as it is."""
    if books_correction(req, sizing, overrides, measured):
        return {"propulsion_pinned": sizing.propulsion_type,  # type: ignore[union-attr]  # checked in books_correction
                "propulsion_choice_pinned": sizing.propulsion_choice}  # type: ignore[union-attr]
    if measured is not None and measured.moves and overrides.get(CD0_CORRECTION_KEY, 0.0) == 0.0:
        return {"propulsion_pinned": None, "propulsion_choice_pinned": None}
    return {}


def books_correction(req: Optional[OperationalRequirements], sizing: Optional[SizingOutput],
                     overrides: dict[str, float], measured: Optional[DragCorrection]) -> bool:
    """Whether this pass applied a non-zero measured correction to a run whose powertrain the user left on "auto"."""
    return (measured is not None and measured.moves and overrides.get(CD0_CORRECTION_KEY, 0.0) != 0.0
            and req is not None and req.propulsion_type == "auto" and sizing is not None)
