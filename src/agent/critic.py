"""Deterministic half of the design critic (SRS 5.5): the hard gates and how sizing knobs move.

Gates: (1) SM inside the layout's static-margin band; (2) VSPAERO L/D within +-15 % of the sizing L/D at the
sizing cruise and loiter CLs (VSPAERO with the viscous lift-dependent drag, stability.ld_deviations); (3) zero CAD
collisions and the as-built mass inside the DoD group limit; (4) end-of-mission energy reserve >= 15 %
(installed battery margin for electric, fuel reserve for series hybrid); (5) a kit-built design's sized MTOW and
CAD as-built mass agree within MTOW_TOLERANCE (kit-fix spec 5.2; no rule-table fix; a cycle-resolved kit's gap
is a non-blocking warning, K-64, unless its heavier as-built mass breaks a mission limit, K-70); (6) the wing spar
carries the loads at the root (Task 6g): the kit is not refused by the wing spar, and the pod did not grow for the
centreline overwrap while a thicker root may still help (`wing_levers`); (7) flutter (gust-flutter Task 11, spec
decision 2): every surface whose panel is inside NACA TN 4197's calibrated range reaches 1.22 V_D, while a surface
outside it is an advisory estimate, a warning when short. The structure choice already tried the flutter fixes (the
D-box, a stiffer spar or tail tube), so no knob fixes this gate and it never moves the wing-capacity levers; (8) the
SITL gust cases (Task 15, `flight_gust_gate`), judged once SITL has flown: a case fails on an attitude breach or a stall
at the end of its window (user ruling 2026-12-19), and the gain retune inside SITL ran first, so the critic's fix is
the tail volume that resists the breached case (unflown cases get none). A failed
tool stage (e.g. the CAD cannot be packed) is reported as a failed "pipeline" gate so the critic can react to it too.

The LLM proposes knob/direction pairs; this module applies fixed step sizes within the solver's
override bounds, and adds the rule-table fix for every failed gate so each iteration makes progress
even if the LLM's choice is poor (SRS Zero-LLM-Math: the model never picks a number).
"""

import logging
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, Mapping, Optional, Sequence

from src.agent.agent_schemas import Adjustment, Knob
from src.agent.wing_levers import CapacityPlan, plan_capacity, pod_grew, reading_from_cad
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.knobs import (CD0_CORRECTION_KEY, GUST_RATING_KEY, MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS,
                               OVERRIDE_DEFAULTS, ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY, ROOT_THICKNESS_STEP)
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import (NO_KIT_PREFIX, AeroStabilityOutput, CADArtifacts, FailureKind, FCSArtifacts,
                               GustCaseResult, OverwrapPodGrowth, SizingOutput)
from src.schemas.structure import FlutterRecord, StructureChecks
from src.tools.aero_cad.stability import LD_DEVIATION_TOLERANCE, ld_deviations
from src.tools.as_built.agreement import as_built_agreement
from src.tools.fabrication.spar_inserts import MAX_INSERTS_PER_MEMBER
from src.tools.sizing import layouts
from src.tools.sizing.layouts import StaticMarginBand
from src.tools.sizing.mission_solver import reserve_fraction
from src.tools.sizing.reserve import RESERVE_MIN, installed_reserve  # re-exported: the critic's gate 4
from src.tools.sizing.topology import GROUP1_UPPER_KG, GROUP2_UPPER_KG, GROUP3_UPPER_KG
from src.tools.structures.flutter import comparison_text
from src.tools.structures.gust_basis import FLUTTER_MARGIN_ON_VD, TN4197_PANEL_AR_RANGE, TN4197_THICKNESS_RANGE
from src.tools.flight_control.gust_flight import NOT_FLOWN  # a case the flight never reached
from src.tools.structures.gust_loads import rating_warning

if TYPE_CHECKING:  # drag_correction reads GateResult from here
    from src.agent.drag_correction import DragCorrection

logger = logging.getLogger(__name__)

GROUP_UPPER_KG: Final[dict[int, float]] = {1: GROUP1_UPPER_KG, 2: GROUP2_UPPER_KG, 3: GROUP3_UPPER_KG}
# (operation, step) per knob: multiplicative for geometric ratios, additive for coefficients/fractions
STEPS: Final[dict[str, tuple[Literal["mul", "add"], float]]] = {
    "aspect_ratio": ("mul", 1.15), "fuselage_length_factor": ("mul", 1.15),
    "tail_volume_h": ("add", 0.10), "tail_volume_v": ("add", 0.01), "reserve_fraction": ("add", 0.05),
    ROOT_THICKNESS_SCALE_KEY: ("add", ROOT_THICKNESS_STEP),
}
TAILED_SM_KNOB: Final[str] = "tail_volume_h"  # the static-margin knob of the tailed layouts
VALUE_TOLERANCE: Final[float] = 1e-9
PERCENT: Final[float] = 100.0
STEP_DECIMALS: Final[int] = 6

GateStatus = Literal["pass", "fail", "not gated"]
NOT_GATED: Final[GateStatus] = "not gated"
GateName = Literal["static_margin", "lift_to_drag", "collisions_and_group", "reserve", "as_built_agreement",
                   "wing_capacity", "flutter", "flight_gust", "pipeline"]  # flight_gust: the SITL gust gate (Task 15)
CAPACITY_GATE: Final[GateName] = "wing_capacity"
CAPACITY_KIND: Final[FailureKind] = "wing_capacity"
ROOT_REASON: Final[str] = "a thicker root admits a deeper spar tube"
AR_DOWN_REASON: Final[str] = "a lower aspect ratio cuts the root moment and deepens the root"
POD_WIDTH_REASON: Final[str] = ("a wider pod moves the wing joint outboard (the EPP root's socket, insertion, bond and "
                                "reach)")
GUST_RATING_REASON: Final[str] = ("the capacity levers stopped at a hard limit: the design is built for the largest "
                                  "gust that closes within it (Task 6 decision A)")
FLUTTER_GATE: Final[GateName] = "flutter"
FLUTTER_NOT_ASSESSED: Final[str] = "not assessed (no laser-cut kit)"
# A gated short record that carries no `fix_tried` (a record saved before it existed): no search is claimed
FLUTTER_NO_FIX_RECORDED: Final[str] = "no fix tried is recorded for it"
FLIGHT_GUST_GATE: Final[GateName] = "flight_gust"
AFTER_FLIGHT_KEY: Final[str] = "after_flight"  # a critic-log entry written when SITL sent the design back
AFTER_FLIGHT_LABEL: Final[str] = "after the simulated flight"
_YAW_REASON: Final[str] = "more yaw stiffness and damping against the lateral gust and crosswind"
# The second flight-gust fix (spec "Critic fixes": the gain retune inside SITL ran first): the tail that resists the
# failed case's disturbance gets a larger volume, one STEPS step per pass within OVERRIDE_BOUNDS
GUST_TAIL_FIXES: Final[dict[str, tuple[str, str]]] = {
    "vertical_gust": ("tail_volume_h", "more pitch stiffness and damping against the vertical gust"),
    "lateral_gust": ("tail_volume_v", _YAW_REASON),
    "crosswind": ("tail_volume_v", _YAW_REASON),
}


@dataclass(frozen=True)
class GateResult:
    name: GateName
    passed: bool
    detail: str
    side: Literal["", "low", "high"] = ""  # which side of a two-sided band a failed value fell on
    # L/D gate, low side: whether VSPAERO's extra drag at the worst point is mostly zero-lift (parasite) or induced
    # also "propulsion": no catalogue set matches, which no sizing knob can change
    driver: Literal["", "induced", "parasite", "propulsion"] = ""
    # False for a gate that does not apply (the as-built agreement of a design without a kit, review M3): it never
    # blocks (`passed` stays True) and its status reads "not gated"
    gated: bool = True
    # a failed "pipeline" gate: the kind of failure, taken from the exception type (empty for every other gate)
    failure_kind: FailureKind | Literal[""] = ""
    # a passing gate that carries a non-blocking warning (a cycle-resolved kit's sized-vs-built gap)
    warned: bool = False
    # a failed "pipeline" gate: the stage that failed (stage_error["stage"]); empty for every other gate
    stage: str = ""
    # the as-built agreement gate: the mission limits a heavier cycle-resolved kit breaks at its as-built mass
    limit_failures: tuple[str, ...] = ()
    # the as-built agreement gate: False when those limits could not be re-checked (`limit_failures` then names what
    # is missing, never a breach)
    limits_checked: bool = True
    # the flutter gate (and the flight-gust gate, Task 15): the surfaces or cases that failed, in order
    failed_cases: tuple[str, ...] = ()


@dataclass(frozen=True)
class AppliedChange:
    knob: str
    direction: str
    old: float
    new: float
    source: Literal["llm", "rule", "measured"]
    reason: str


def evaluate_gates(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM,
                   aero: AeroStabilityOutput, cad: CADArtifacts,
                   correction_area_m2: float = 0.0) -> list[GateResult]:
    sm: float = cad.static_margin
    band: StaticMarginBand = layouts.static_margin_band(sizing.airframe_layout)
    group: int = req.group_constraint or sizing.dod_group
    limit: float = GROUP_UPPER_KG[group]
    reserve: float = installed_reserve(sizing, bom)
    return [
        GateResult("static_margin", band.minimum <= sm <= band.maximum,
                   f"SM {sm:.3f} (band {band.minimum}-{band.maximum})"),
        _ld_gate(sizing, aero, correction_area_m2),
        GateResult("collisions_and_group", cad.collision_count == 0 and cad.as_built_mass_kg < limit,
                   f"{cad.collision_count} collision(s); as-built mass {cad.as_built_mass_kg:.2f} kg vs Group {group} "
                   f"limit {limit} kg" + _prop_strike_note(cad) + _missing_kit_chain(cad, group, limit)),
        GateResult("reserve", reserve >= RESERVE_MIN, f"energy reserve {reserve:.0%} (min {RESERVE_MIN:.0%})"),
        agreement_gate(sizing, cad, req, bom),
        wing_capacity_gate(cad, sizing.overwrap_pod_growth,
                           growth_blocks=sizing.root_thickness_scale < ROOT_THICKNESS_CAP - VALUE_TOLERANCE,
                           gust_rating_ms=sizing.gust_rating_ms),
        flutter_gate(cad),
    ]


def flutter_gate(cad: CADArtifacts) -> GateResult:
    """Gate 7 (Task 11): fails when a gated surface (inside TN 4197's calibrated range) falls short of 1.22 V_D or
    could not be assessed, naming each with its shortfall and what the structure choice tried (`failed_cases`). An
    advisory surface never fails it; one whose estimate is short makes it a warning. Not gated without a kit (no
    `structure_checks`), nor when every surface is advisory."""
    checks: Optional[StructureChecks] = cad.structure_checks
    if checks is None:
        return GateResult(FLUTTER_GATE, True, FLUTTER_NOT_ASSESSED, gated=False)
    short = tuple(r.surface for r in checks.flutter_shortfalls)
    detail = "; ".join(_flutter_surface_text(r, checks.altitude_m) for r in checks.flutter)
    advisory_short = any(not r.gated and not r.passed for r in checks.flutter)
    return GateResult(FLUTTER_GATE, not short, detail, gated=any(r.gated for r in checks.flutter),
                      warned=not short and advisory_short, failed_cases=short)


def _flutter_surface_text(record: FlutterRecord, altitude_m: float) -> str:
    """One surface: an unassessed surface with its reason (gated: counted short; advisory: flagged), an advisory
    estimate with its margin and the parameter outside the range, or a gated estimate against 1.22 V_D, which when
    short quotes the fix the structure choice recorded trying (`fix_tried`) and never claims one it did not record."""
    if record.note is not None:
        unassessed = f"{record.surface}: not assessed ({record.note})"
        if not record.gated:
            return f"{unassessed} (advisory: {outside_range(record)})"
        return (f"{unassessed}, counted short of {FLUTTER_MARGIN_ON_VD:g} V_D {record.required_ms:.1f} m/s")
    if not record.gated:
        return (f"{record.surface}: {record.flutter_speed_ms:.1f} m/s vs {record.required_ms:.1f} m/s, margin "
                f"{record.flutter_speed_ms / record.required_ms:.2f} (advisory: {outside_range(record)})")
    text = f"{record.surface}: {comparison_text(record.flutter_speed_ms, record.required_ms, altitude_m)}"
    if record.passed:
        return text
    return f"{text}; {record.fix_tried or FLUTTER_NO_FIX_RECORDED}"


def outside_range(record: FlutterRecord) -> str:
    """Which TN 4197 range an advisory panel falls outside, e.g. "panel AR 5.6 outside TN 4197's 0.5–3"."""
    ar_min, ar_max = TN4197_PANEL_AR_RANGE
    t_min, t_max = TN4197_THICKNESS_RANGE
    parts: list[str] = []
    if not ar_min <= record.panel_aspect_ratio <= ar_max:
        parts.append(f"panel AR {record.panel_aspect_ratio:.1f} outside TN 4197's {ar_min:g}–{ar_max:g}")
    if not t_min <= record.thickness_ratio <= t_max:
        parts.append(f"t/c {record.thickness_ratio * PERCENT:.1f} % outside TN 4197's {t_min * PERCENT:g}–"
                     f"{t_max * PERCENT:g} %")
    return " and ".join(parts)


def flight_gust_gate(fcs: Optional[FCSArtifacts]) -> Optional[GateResult]:
    """The SITL gust gate (Task 15): None before SITL has flown or for a record flown without the gust cases (gusts
    off, or saved before Task 14). It fails when any case failed: on safety only (user ruling 2026-12-19: bank or
    pitch outside the limits the case was judged against, or a stall still there at the end of the window), or because
    the case was not flown or not scored, which is said as such and never as a limit. Recovery times and the in-pulse
    alpha are reported by the SITL report, never here. `failed_cases`: the failed case names, in flight order, once."""
    if fcs is None or not fcs.gust_cases:
        return None
    failed = [c for c in fcs.gust_cases if not c.passed]
    if not failed:
        plants = ", ".join(dict.fromkeys(c.plant for c in fcs.gust_cases))
        return GateResult(FLIGHT_GUST_GATE, True, f"all {len(fcs.gust_cases)} gust and crosswind cases ({plants}) "
                          "stayed within their bank and pitch limits and ended unstalled")
    detail = (f"{len(failed)} of {len(fcs.gust_cases)} gust and crosswind cases failed: "
              + "; ".join(f"{c.plant} {c.case}: {_gust_case_text(c)}" for c in failed))
    return GateResult(FLIGHT_GUST_GATE, False, detail, failed_cases=tuple(dict.fromkeys(c.case for c in failed)))


def _gust_case_text(case: GustCaseResult) -> str:
    """Why one case failed: not flown or not scored (its error), else each breach against the limit it was judged
    against (the same comparisons gust_flight scored it with), with the cut-window note when there is one."""
    if case.error is not None:
        return case.error if case.error.startswith(NOT_FLOWN) else f"not scored: {case.error}"
    roll, up, down, stall = case.roll_limit_deg, case.pitch_max_deg, case.pitch_min_deg, case.stall_alpha_deg
    if roll is None or up is None or down is None or stall is None:
        return (f"failed (its limits were not recorded): bank {case.peak_bank_deg:.1f}°, pitch "
                f"{case.peak_pitch_deg:.1f}°/{case.min_pitch_deg:.1f}°" + (", stalled" if case.stalled else ""))
    breaches = [text for breached, text in (
        (case.peak_bank_deg > roll, f"bank {case.peak_bank_deg:.1f}° > {roll:g}° limit"),
        (case.peak_pitch_deg > up, f"pitch {case.peak_pitch_deg:.1f}° > {up:g}° limit"),
        (case.min_pitch_deg < down, f"pitch {case.min_pitch_deg:.1f}° < {down:g}° limit"),
        (case.stalled, f"stall still present at the end of the window (stall alpha {stall:.1f}°)"),
    ) if breached]
    text = ", ".join(breaches) or "failed with no breach recorded"
    return text if case.detail is None else f"{text} ({case.detail})"


def gust_failures(fcs: Optional[FCSArtifacts]) -> tuple[tuple[str, ...], tuple[GustCaseResult, ...]]:
    """The failed gust cases split by why: the case names that breached a limit (in flight order, once each), and the
    cases not flown or not scored (their `error`), which are never a breach."""
    if fcs is None:
        return (), ()
    failed = [c for c in fcs.gust_cases if not c.passed]
    return tuple(dict.fromkeys(c.case for c in failed if c.error is None)), tuple(c for c in failed if c.error)


def _gust_fixes(fcs: Optional[FCSArtifacts]) -> list[Adjustment]:
    """The tail-volume fix for each case that breached a limit (`GUST_TAIL_FIXES`), each knob once. A case not flown
    or not scored gets none: no tail change makes a flight reach or score it."""
    fixes: dict[str, Adjustment] = {}
    for case in gust_failures(fcs)[0]:
        knob, reason = GUST_TAIL_FIXES[case]
        fixes.setdefault(knob, Adjustment(knob=knob, direction="increase", reason=reason))
    return list(fixes.values())


def sm_reason(knob: str) -> str:
    """The static-margin rule's reason for moving `knob` (written to the critic log; `gust_conflict` reads it)."""
    return f"{knob} moves the neutral point and hence the SM"


def _fix_label(change: AppliedChange) -> str:
    """Which fix made a change, for the conflict text."""
    if change.reason in {reason for _, reason in GUST_TAIL_FIXES.values()}:
        return "gust fix"
    if change.reason == sm_reason(change.knob):
        return "static-margin fix"
    return f"{change.source} move ({change.reason})"


def gust_conflict(changes: list[AppliedChange], critic_log: list[dict]) -> Optional[str]:
    """The text naming two fixes that pull a knob in opposite directions, when a change takes a knob straight back to
    where the knob's last change (in `critic_log`) took it from, and either of the two is the flight-gust fix: the
    design would return to one already built (A → B → A), so the loop cannot settle. None otherwise; reversals between
    other fixes (e.g. the wing-capacity root undo) are left as they are."""
    for change in changes:
        last = _last_change(change.knob, critic_log)
        if last is None or last.direction == change.direction or abs(change.new - last.old) > VALUE_TOLERANCE:
            continue
        labels = (_fix_label(last), _fix_label(change))
        if "gust fix" in labels:
            return (f"the {labels[0]} and the {labels[1]} pull {change.knob} in opposite directions ({last.old:g} → "
                    f"{last.new:g} → {change.new:g}); no automatic fix left")
    return None


def _last_change(knob: str, critic_log: list[dict]) -> Optional[AppliedChange]:
    for entry in reversed(critic_log):
        for applied in reversed(entry.get("applied", [])):
            if applied.get("knob") == knob:
                return AppliedChange(**applied)
    return None


def iteration_label(entry: dict) -> int | str:
    """A critic-log entry's iteration for the tables: the number, or "<n> (after the simulated flight)" for the pass
    SITL sent back, which shares its number with the design pass before the flight."""
    iteration = entry.get("iteration", "?")
    return f"{iteration} ({AFTER_FLIGHT_LABEL})" if entry.get(AFTER_FLIGHT_KEY) else iteration


def wing_capacity_gate(cad: CADArtifacts, growth: Optional[OverwrapPodGrowth] = None, *,
                       growth_blocks: bool = True, gust_rating_ms: Optional[float] = None) -> GateResult:
    """Gate 6 (Task 6g): fails when the kit is refused by the wing spar (`CADArtifacts.wing_capacity_*`), quoting the
    bending multiplier of a strength refusal and never one for a geometric refusal (bond, reach, socket, insertion,
    overwrap gap). A pod the overwrap grew (`pod_grew`) fails it while a thicker root may still help (`growth_blocks`, set by the
    lever state), else passes as a warning; with neither it is not gated."""
    reason: str = (cad.kit_warning or "").removeprefix(NO_KIT_PREFIX)
    multiplier = cad.wing_capacity_multiplier
    if multiplier is not None:
        return GateResult(CAPACITY_GATE, False, f"the wing spar needs ×{multiplier:.2f} its bending capacity "
                          f"after {MAX_INSERTS_PER_MEMBER} bonded inserts ({reason})")
    if cad.wing_capacity_cause is not None:
        return GateResult(CAPACITY_GATE, False, "the wing spar is refused at the root even with up to "
                          f"{MAX_INSERTS_PER_MEMBER} bonded inserts ({reason})")
    rated = "" if gust_rating_ms is None else rating_warning(gust_rating_ms)  # Task 6 decision A: a warning
    if growth is None or not pod_grew(growth.growth_m):
        if rated:
            return GateResult(CAPACITY_GATE, True, f"the wing spar carries the loads at the root, {rated}",
                              warned=True)
        return GateResult(CAPACITY_GATE, True, "the wing spar carries the loads at the root", gated=False)
    grew = (f"the pod grew {growth.growth_m * 1e3:.1f} mm ({growth.pod_without_m * 1e3:.1f} → "
            f"{growth.pod_m * 1e3:.1f} mm) for the centreline overwrap")
    if growth_blocks:
        return GateResult(CAPACITY_GATE, False, f"{grew}; a thicker root is tried first")
    rating = f"; {rated}" if rated else ""
    return GateResult(CAPACITY_GATE, True, f"{grew}; a thicker root does not reduce it{rating}", warned=True)


def agreement_gate(sizing: SizingOutput, cad: CADArtifacts, req: Optional[OperationalRequirements],
                   bom: Optional[SelectedBOM]) -> GateResult:
    """Gate 5 (kit-fix spec 5.2, `agreement.as_built_agreement`): a kit-built design's sized MTOW vs its CAD as-built
    mass within AGREEMENT_TOLERANCE. It fails for a plain kit design outside it, and for a cycle-resolved kit whose
    heavier as-built mass breaks a mission limit (K-70); any other cycle-resolved gap passes as a flagged WARNING
    (K-64), and a design without a delivered kit is not gated."""
    agreement = as_built_agreement(sizing, cad, req, bom)
    return GateResult("as_built_agreement", not agreement.blocks, agreement.detail, gated=agreement.gated,
                      warned=agreement.warning is not None, limit_failures=agreement.limit_failures,
                      limits_checked=agreement.limits_checked)


def _prop_strike_note(cad: CADArtifacts) -> str:
    """What the propeller strikes, when one of the collisions is a propeller strike (tail or ground)."""
    return f"; {cad.prop_strike}" if cad.prop_strike else ""


def _missing_kit_chain(cad: CADArtifacts, group: int, limit: float) -> str:
    """Why a design without a kit is over its group: the packer fell back to the shell mass model, whose mass is
    the one the gate saw. Empty when there is a kit or the mass is within the limit."""
    if not (cad.kit_warning or "").startswith(NO_KIT_PREFIX) or cad.as_built_mass_kg < limit:
        return ""
    reason: str = cad.kit_warning.removeprefix(NO_KIT_PREFIX)
    return (f"; no laser kit ({reason}), so the shell mass model gives {cad.as_built_mass_kg:.2f} kg, over the "
            f"Group {group} limit of {limit} kg")


def _ld_gate(sizing: SizingOutput, aero: AeroStabilityOutput, correction_area_m2: float = 0.0) -> GateResult:
    """Gate 2: VSPAERO and sizing L/D agree within the tolerance, either side, at both CLs. A low VSPAERO L/D also
    names its driver at the worst point: VSPAERO's extra zero-lift drag (CD0) against its extra induced drag
    (k CL^2). Only an induced gap is one a higher aspect ratio can close."""
    points = ld_deviations(sizing, aero)
    failed = [p for p in points if abs(p.deviation) > LD_DEVIATION_TOLERANCE]
    detail: str = "; ".join(f"{p.name} (CL {p.cl:.2f}): VSPAERO L/D {p.vspaero_ld:.1f} vs sizing {p.sizing_ld:.1f} "
                            f"({p.deviation:+.0%})" for p in points)
    detail += f" (band +-{LD_DEVIATION_TOLERANCE:.0%})"
    if correction_area_m2 != 0:
        detail += (f" (sizing includes a VSPAERO drag correction of +{correction_area_m2:.3f} m\u00b2 drag area, "
                   f"+{correction_area_m2 / sizing.wing_area_m2:.4f} CD0)")
    if not failed:
        return GateResult("lift_to_drag", True, detail)
    if not any(p.deviation < 0 for p in failed):
        return GateResult("lift_to_drag", False, detail, "high")
    worst = min(failed, key=lambda p: p.deviation)
    extra_parasite: float = worst.vspaero.cd0 - worst.sizing.cd0
    extra_induced: float = worst.vspaero.induced - worst.sizing.induced
    if extra_parasite < extra_induced:
        return GateResult("lift_to_drag", False, detail, "low", "induced")
    detail += (f"; the extra drag is mostly parasite (CD0 VSPAERO {aero.cd0:.4f} vs sizing {sizing.cd0:.4f}): "
               "a higher aspect ratio cannot close it")
    return GateResult("lift_to_drag", False, detail, "low", "parasite")


def evaluate_sizing_gates(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM) -> list[GateResult]:
    """Gates that need no aero/CAD (runs without OpenVSP): reserve, and the sized MTOW + COTS hardware
    estimate against the group limit. Static margin, L/D and collisions are not evaluated."""
    group: int = req.group_constraint or sizing.dod_group
    limit: float = GROUP_UPPER_KG[group]
    reserve: float = installed_reserve(sizing, bom)
    return [
        GateResult("collisions_and_group", sizing.mtow_kg < limit,
                   f"sized MTOW {sizing.mtow_kg:.2f} kg vs Group {group} limit {limit} kg (no CAD run)"),
        GateResult("reserve", reserve >= RESERVE_MIN, f"energy reserve {reserve:.0%} (min {RESERVE_MIN:.0%})"),
    ]


PROPULSION_STAGE: Final[str] = "propulsion_match"  # the stage_error name of a PropulsionMatchError


def pipeline_gate(stage: str, message: str, failure_kind: FailureKind | Literal[""] = "") -> GateResult:
    if stage == PROPULSION_STAGE:
        return GateResult("pipeline", False, f"propulsion match failed: {message}; no sizing knob can fix a "
                          "catalogue with no matching hardware", driver="propulsion", failure_kind=failure_kind,
                          stage=stage)
    return GateResult("pipeline", False, f"{stage} failed: {message}", failure_kind=failure_kind, stage=stage)


def static_margin_basis(layout: str) -> tuple[StaticMarginBand, str]:
    """The layout's static-margin band and the knob that moves the margin (both come from its spec)."""
    spec = layouts.layout_spec(layout)
    return spec.static_margin, spec.static_margin_knob


def is_capacity_failure(gate: GateResult) -> bool:
    """A failed wing-capacity gate, or a stage that failed on the wing spar (an EPP sizing)."""
    return not gate.passed and (gate.name == CAPACITY_GATE
                                or (gate.name == "pipeline" and gate.failure_kind == CAPACITY_KIND))


def _capacity_fixes(gates: list[GateResult], cad: Optional[CADArtifacts], sizing: Optional[SizingOutput],
                    capacity: Optional[CapacityPlan]) -> list[Adjustment]:
    """The wing-capacity levers on the agent knobs (`wing_levers.plan_capacity`): undo a root step that did not help,
    step the root, or lower the aspect ratio. Without a plan (no history), the plan of `sizing` and `cad` alone. The
    EPP pod width is not an agent knob: `apply_adjustments` sets it from the plan. A root step followed by another
    stage's failure (a failed "pipeline" gate of another kind) is undone too (review minor 2)."""
    if not any(is_capacity_failure(g) for g in gates):
        stage_failed = any(g.name == "pipeline" and not g.passed for g in gates)
        if capacity is None or not capacity.undo_root or not stage_failed:
            return []
        return [_undo_root(capacity, "another stage failed after it")]
    plan = capacity if capacity is not None else _stateless_plan(sizing, cad)
    if plan is None:
        return []
    fixes: list[Adjustment] = []
    if plan.undo_root:
        fixes.append(_undo_root(plan, "it did not reduce the pod growth or the shortfall"))
    if plan.move == "root":
        fixes.append(Adjustment(knob=ROOT_THICKNESS_SCALE_KEY, direction="increase", reason=ROOT_REASON))
    elif plan.move == "aspect_ratio":
        fixes.append(Adjustment(knob="aspect_ratio", direction="decrease", reason=AR_DOWN_REASON))
    return fixes


def _undo_root(plan: CapacityPlan, why: str) -> Adjustment:
    return Adjustment(knob=ROOT_THICKNESS_SCALE_KEY, direction="decrease",
                      reason=f"undo the root step: {why} ({plan.cost})")


def _stateless_plan(sizing: Optional[SizingOutput], cad: Optional[CADArtifacts]) -> Optional[CapacityPlan]:
    if sizing is None or cad is None:
        return None
    return plan_capacity(reading_from_cad(sizing, cad, {}), ())


def _rule_fixes(gates: list[GateResult], cad: Optional[CADArtifacts], stage: Optional[str],
                band: Optional[StaticMarginBand], knob: str, sizing: Optional[SizingOutput] = None,
                capacity: Optional[CapacityPlan] = None, fcs: Optional[FCSArtifacts] = None) -> list[Adjustment]:
    """Textbook response to each failed gate (the safety net under the LLM's choices). `knob` is the layout's
    static-margin knob; one the step table cannot move yet is an error, not a silent no-op. The wing-capacity levers
    come first, and while the wing capacity fails the L/D gate's aspect-ratio increase is dropped (ruling, 6g review
    I2: a higher AR raises the root moment the capacity levers are carrying)."""
    fixes: list[Adjustment] = _capacity_fixes(gates, cad, sizing, capacity)
    capacity_failing: bool = any(is_capacity_failure(g) for g in gates)
    for gate in (g for g in gates if not g.passed):
        if gate.name == "static_margin" and cad is not None:
            if band is None:
                raise ValueError("the static-margin fix needs the layout's band")
            if knob not in STEPS:
                raise ValueError(f"the static-margin knob {knob!r} cannot be adjusted yet")
            direction = "increase" if cad.static_margin < band.minimum else "decrease"
            fixes.append(Adjustment(knob=knob, direction=direction,
                                    reason=sm_reason(knob)))
        elif (gate.name == "lift_to_drag" and gate.side != "high" and gate.driver != "parasite"
              and not capacity_failing):
            # no knob fix for a VSPAERO L/D above sizing, nor for a CD0 gap (AR only cuts induced drag), nor while
            # the wing capacity fails
            fixes.append(Adjustment(knob="aspect_ratio", direction="increase", reason="higher AR cuts induced drag"))
        elif gate.name == "collisions_and_group" and cad is not None and cad.collision_count:
            fixes.append(Adjustment(knob="fuselage_length_factor", direction="increase",
                                    reason="a longer pod gives the parts room"))
        elif gate.name == "reserve":
            fixes.append(Adjustment(knob="reserve_fraction", direction="increase",
                                    reason="size the energy store for a larger end-of-mission reserve"))
        elif gate.name == "pipeline" and stage == "aero_cad":
            fixes.append(Adjustment(knob="fuselage_length_factor", direction="increase",
                                    reason="the CAD could not be packed or balanced in the pod"))
        elif gate.name == FLIGHT_GUST_GATE:
            fixes.extend(_gust_fixes(fcs))
    return fixes


def _current(knob: str, overrides: dict[str, float], propulsion: str,
             assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> float:
    if knob == "reserve_fraction":
        return reserve_fraction(overrides, propulsion, assumptions)  # type: ignore[arg-type]
    return overrides.get(knob, OVERRIDE_DEFAULTS[knob])


def _step(knob: str, direction: str, value: float) -> float:
    op, step = STEPS[knob]
    sign: float = 1.0 if direction == "increase" else -1.0
    raw: float = value * step**sign if op == "mul" else value + sign * step
    low, high = OVERRIDE_BOUNDS[knob]
    return round(min(max(raw, low), high), STEP_DECIMALS)  # 0.10 + 0.05 must be exactly 0.15 for the gate


def apply_adjustments(overrides: dict[str, float], propulsion: str, llm_choices: list[Adjustment],
                      gates: list[GateResult], cad: Optional[CADArtifacts],
                      stage: Optional[str] = None,
                      assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS, *,
                      band: Optional[StaticMarginBand], sm_knob: str,
                      measured: Optional["DragCorrection"] = None, sizing: Optional[SizingOutput] = None,
                      capacity: Optional[CapacityPlan] = None,
                      fcs: Optional[FCSArtifacts] = None) -> tuple[dict[str, float], list[AppliedChange]]:
    """New overrides (a copy) plus the changes made. One move per knob. The rule table wins on every knob
    a failed gate governs (so a poor or prompt-injected LLM choice cannot push a knob the wrong way); the
    LLM may add moves on other knobs. The designer's reserve is a floor: a reserve step that would cross
    it is dropped (the critic may only raise the reserve). A non-refused `measured` drag correction is applied first,
    then the wing-capacity plan's EPP pod width (`capacity`; rule-only, not an agent knob). The gust-rating
    pass takes no LLM move (`_llm_moves`). `fcs` is the flown record whose gust cases the flight-gust fix reads."""
    chosen: dict[Knob, tuple[Adjustment, Literal["llm", "rule"]]] = {}
    for adj in _rule_fixes(gates, cad, stage, band, sm_knob, sizing, capacity, fcs):
        chosen.setdefault(adj.knob, (adj, "rule"))
    for adj in _llm_moves(llm_choices, gates, capacity):
        chosen.setdefault(adj.knob, (adj, "llm"))
    updated: dict[str, float] = dict(overrides)
    changes: list[AppliedChange] = []
    if measured is not None and measured.moves:
        updated[CD0_CORRECTION_KEY] = measured.new_area_m2
        changes.append(AppliedChange(CD0_CORRECTION_KEY, "increase" if measured.new_area_m2 > measured.old_area_m2
                                     else "decrease", measured.old_area_m2, measured.new_area_m2, "measured",
                                     measured.reason))
    width = _pod_width_change(gates, capacity, overrides)
    if width is not None:
        updated[MIN_POD_DIAMETER_KEY] = width.new
        changes.append(width)
    for rated in _gust_rating_changes(gates, capacity, overrides):
        updated[rated.knob] = rated.new
        changes.append(rated)
    for knob, (adj, source) in chosen.items():
        old: float = _current(knob, overrides, propulsion, assumptions)
        new: float = _step(knob, adj.direction, old)
        below_floor: bool = knob == "reserve_fraction" and new < assumptions.reserve_for(propulsion) - VALUE_TOLERANCE
        if abs(new - old) > VALUE_TOLERANCE and not below_floor:
            updated[knob] = new
            changes.append(AppliedChange(knob, adj.direction, old, new, source, adj.reason))
    return updated, changes


def knobs_at_bound(overrides: dict[str, float], propulsion: str, gates: list[GateResult],
                   cad: Optional[CADArtifacts], stage: Optional[str],
                   assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS, *, band: Optional[StaticMarginBand],
                   sm_knob: str, sizing: Optional[SizingOutput] = None, capacity: Optional[CapacityPlan] = None,
                   fcs: Optional[FCSArtifacts] = None) -> list[str]:
    """A note for each rule fix whose knob is already at the end of its OVERRIDE_BOUNDS in the fix's direction, so
    the step cannot move it, e.g. "tail_volume_v is at its bound (0.1)"; the caller says when no fix is left."""
    notes: list[str] = []
    for adj in _rule_fixes(gates, cad, stage, band, sm_knob, sizing, capacity, fcs):
        old: float = _current(adj.knob, overrides, propulsion, assumptions)
        if abs(_step(adj.knob, adj.direction, old) - old) <= VALUE_TOLERANCE:
            notes.append(f"{adj.knob} is at its bound ({old:g})")
    return list(dict.fromkeys(notes))


def _pod_width_change(gates: list[GateResult], capacity: Optional[CapacityPlan],
                      overrides: dict[str, float]) -> Optional[AppliedChange]:
    """The EPP minimum pod width the wing-capacity plan sets (Task 6f2's rule-only parameter), when a capacity gate
    failed and the plan's lever is the pod; None otherwise."""
    if capacity is None or capacity.move != "pod_width" or capacity.pod_width_m is None:
        return None
    if not any(is_capacity_failure(g) for g in gates):
        return None
    old: float = overrides.get(MIN_POD_DIAMETER_KEY, OVERRIDE_DEFAULTS[MIN_POD_DIAMETER_KEY])
    low, high = OVERRIDE_BOUNDS[MIN_POD_DIAMETER_KEY]
    new: float = round(min(max(capacity.pod_width_m, low), high), STEP_DECIMALS)
    if new <= old + VALUE_TOLERANCE:
        return None
    return AppliedChange(MIN_POD_DIAMETER_KEY, "increase", old, new, "rule", POD_WIDTH_REASON)


def _gust_rating_changes(gates: list[GateResult], capacity: Optional[CapacityPlan],
                         overrides: dict[str, float]) -> list[AppliedChange]:
    """Task 6 decision A: the capacity levers stopped at a hard limit and a gust rating closes the design, so the
    rating is set and the levers are put back where the run's first capacity pass found them (rule-only); when that
    design closes at the full standard (move "restore"), only the levers are put back."""
    if capacity is None or not _falls_back(capacity) or not any(is_capacity_failure(g) for g in gates):
        return []
    rating = () if capacity.move == "restore" else ((GUST_RATING_KEY, capacity.gust_rating_ms),)
    changes: list[AppliedChange] = []
    for knob, new in (*capacity.restore, *rating):
        old: float = overrides.get(knob, OVERRIDE_DEFAULTS[knob])
        if abs(new - old) > VALUE_TOLERANCE:
            reason = (GUST_RATING_REASON if knob == GUST_RATING_KEY
                      else "put back for the gust rating: the levers pushed the design past its limit")
            changes.append(AppliedChange(knob, "increase" if new > old else "decrease", old, new, "rule", reason))
    return changes


def _falls_back(capacity: CapacityPlan) -> bool:
    """The plan is the gust-rating fallback: a rating with its levers put back, or the levers put back alone."""
    return capacity.move == "restore" or (capacity.move == "gust_rating" and capacity.gust_rating_ms is not None)


def _llm_moves(llm_choices: list[Adjustment], gates: list[GateResult],
               capacity: Optional[CapacityPlan]) -> list[Adjustment]:
    """The LLM moves this pass may make. In the gust-rating pass (or its restore) none (review N1): it puts the levers
    back to the design the rating search verified, and any other move would build a design the search never closed."""
    if capacity is not None and capacity.move in ("gust_rating", "restore"):
        if llm_choices:
            logger.info("gust rating pass: refused every LLM move (%s), the rated design is the one the search "
                        "verified", ", ".join(f"{a.knob} {a.direction}" for a in llm_choices))
        return []
    return [adj for adj in llm_choices if not _refused(adj, gates)]


def _refused(adj: Adjustment, gates: list[GateResult]) -> bool:
    """An LLM move the gates rule out: any knob against a propulsion no-match (no knob fixes the catalogue), a
    higher aspect ratio against a parasite-driven L/D gap (it cannot close it and walks the wing toward its
    stiffness limits) or against a wing-capacity failure (it raises the root moment). The root thickness is rule-only
    (user decision 2026-12-17): an LLM move on it is always refused."""
    if adj.knob == ROOT_THICKNESS_SCALE_KEY:
        return True
    if any(g.name == "pipeline" and not g.passed and g.driver == "propulsion" for g in gates):
        return True
    parasite_gap: bool = any(g.name == "lift_to_drag" and not g.passed and g.driver == "parasite" for g in gates)
    capacity_gap: bool = any(is_capacity_failure(g) for g in gates)
    return (parasite_gap or capacity_gap) and adj.knob == "aspect_ratio" and adj.direction == "increase"


def unfixable(gates: list[GateResult], cad: Optional[CADArtifacts], stage: Optional[str],
              *, band: Optional[StaticMarginBand], sm_knob: str,
              measured: Optional["DragCorrection"] = None, sizing: Optional[SizingOutput] = None,
              capacity: Optional[CapacityPlan] = None, fcs: Optional[FCSArtifacts] = None) -> list[str]:
    """Failed gates the rule table has no automatic fix for (e.g. a mass overrun, a sizing divergence). A measured
    drag correction that moves (not refused, area changes) fixes the L/D gate; the wing-capacity plan's pod width
    fixes a capacity failure, and so does the gust-rating fallback (`_falls_back`)."""
    fixed_by_rule: set[str] = set()
    if measured is not None and measured.moves:
        fixed_by_rule.add("lift_to_drag")
    for gate in (g for g in gates if not g.passed):
        if (_rule_fixes([gate], cad, stage, band, sm_knob, sizing, capacity, fcs)
                or _pod_width_change([gate], capacity, {}) is not None
                or (capacity is not None and _falls_back(capacity) and is_capacity_failure(gate))):
            fixed_by_rule.add(gate.name)
    return [g.name for g in gates if not g.passed and g.name not in fixed_by_rule]


def gate_status(gate: GateResult) -> GateStatus:
    """"not gated" for a gate that does not apply, else "pass" or "fail" (review M3)."""
    if not gate.gated:
        return NOT_GATED
    return "pass" if gate.passed else "fail"


def gates_as_dicts(gates: list[GateResult]) -> list[dict[str, object]]:
    return [asdict(g) | {"status": gate_status(g)} for g in gates]


def gates_with_flight_gust(gates: Sequence[Mapping[str, Any]],
                           fcs: Optional[FCSArtifacts]) -> tuple[Mapping[str, Any], ...]:
    """The gates with the flight-gust row added when the record flew the gust cases and the gates lack it: the critic
    sees SITL only on a failure, so a passing run would otherwise show no row (Task 15 concern 1). A row the critic
    recorded is kept as it is, and records without the gust cases come back unchanged."""
    gate = flight_gust_gate(fcs)
    if gate is None or any(g.get("name") == FLIGHT_GUST_GATE for g in gates):
        return tuple(gates)
    return (*gates, *gates_as_dicts([gate]))
