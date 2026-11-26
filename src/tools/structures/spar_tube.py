"""The EPP spar tube: ONE selection shared by sizing (mass) and the laser-cut/foam kit.

Foam carries no bending or torsion (spec 6.5), so the carbon tube alone must pass strength, tip deflection (R44) and
aileron reversal (R43). The wing tube is the smallest stock tube, from the strength-sized pick upward (stock sorted
by OD, then lighter), that passes all three; tail spars are strength-sized as the kit does (R35).

The formulas are the kit's own (`fabrication.tubes` strength checks, `fabrication.wing_stiffness` R43/R44); this
module only drives them over the stock, so it sits beside sizing and fabrication and both import it.

Signatures take plain numbers, not a `SizingOutput` or a layout, because sizing calls them inside its MTOW loop.
Simplifications (Task 3 may refine them when it wires the kit): the wing tube is uniform from the joint to the tip
(no step-down) and its strength case is flight bending only (no aero torque, no lift booms: EPP is hand-launched
fixed-wing); the socket is one stock tube over the fuselage width; tail spars run the whole panel from the
fuselage axis.
"""
import math
from dataclasses import dataclass
from typing import Final

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.fabrication.tubes import (
    DYNAMIC_PRESSURE_FACTOR, FIT_EPS_M, NOMINAL_PIN, RATIO_EPS, ROOT_SPAN_M, SEA_LEVEL_DENSITY_KG_M3, TAIL_CL_MAX,
    KitUnavailable, SparPlan, SparSegment, elliptic_root_moment_nm, load_cases, manoeuvre_dynamic_pressure_pa,
    smallest_passing, tube_ratio,
)
from src.tools.fabrication.wing_stiffness import WingStiffness, failures_text, wing_stiffness
from src.tools.sizing.layouts import WING_TAPER_RATIO

UNBOUNDED_DEPTH_M: Final[float] = math.inf  # sizing does not know the rib depth: any stock OD may be chosen


class SparTubeError(Exception):
    """No stock tube gives a passing EPP spar; the message names the failing check (user-facing)."""


@dataclass(frozen=True)
class WingSparInputs:
    """The wing facts the tube selection needs (all SI): `joint_y_m` is where the spar meets the fuselage skin,
    `aspect_ratio` and `v_cruise_ms` feed the reversal check. The planform is a straight taper of `taper_ratio`."""

    mtow_kg: float
    semi_span_m: float
    joint_y_m: float
    root_chord_m: float
    aspect_ratio: float
    v_cruise_ms: float
    taper_ratio: float = WING_TAPER_RATIO

    def chord_at(self, y_m: float) -> float:
        frac = min(abs(y_m) / self.semi_span_m, 1.0)
        return self.root_chord_m * (1.0 + (self.taper_ratio - 1.0) * frac)


@dataclass(frozen=True)
class WingSpar:
    """The chosen wing tube with its stiffness report (tube alone, no D-box)."""

    tube: TubeStock
    stiffness: WingStiffness
    panel_length_m: float  # one panel, joint to tip

    def tube_mass_kg(self, settings: FabricationSettings) -> float:
        """Both panels' tubes (the socket is separate)."""
        return 2.0 * self.tube.area_m2 * self.panel_length_m * settings.carbon_density_kg_m3


def _single_member(tube: TubeStock, wing: WingSparInputs) -> SparPlan:
    """The kit's spar plan type carrying one uniform tube (what `wing_stiffness` reads)."""
    return SparPlan((SparSegment(tube, wing.joint_y_m, wing.semi_span_m),), tube, wing.joint_y_m, wing.joint_y_m,
                    0.0, NOMINAL_PIN)


def _stock(settings: FabricationSettings) -> list[TubeStock]:
    return sorted(settings.tubes, key=lambda t: (t.od_m, t.area_m2))


def epp_wing_spar(wing: WingSparInputs, settings: FabricationSettings) -> WingSpar:
    """Smallest stock tube whose strength (R24/R25 flight bending at the joint) AND tube-alone stiffness (R44 tip
    deflection <= 5 % of the semi-span at 1 g, R43 reversal > 1.15 x V_NE) pass. Raises `SparTubeError` naming the
    failing check of the largest tube when none does."""
    if wing.semi_span_m <= wing.joint_y_m + FIT_EPS_M:
        raise SparTubeError(f"the wing's semi-span ({wing.semi_span_m:.3f} m) does not reach past the fuselage "
                            f"joint (y = {wing.joint_y_m:.3f} m)")
    cases = load_cases(wing.mtow_kg, wing.semi_span_m, wing.joint_y_m, None, None, settings)
    last_report: WingStiffness | None = None
    strong_enough = False
    for tube in _stock(settings):
        if tube_ratio(tube, cases, settings) > 1.0 + RATIO_EPS:
            continue
        strong_enough = True
        report = wing_stiffness(_single_member(tube, wing), None, False, wing.mtow_kg, wing.semi_span_m,
                                wing.chord_at, wing.aspect_ratio, wing.v_cruise_ms, settings)
        last_report = report
        if report.passes:
            return WingSpar(tube, report, wing.semi_span_m - wing.joint_y_m)
    if not strong_enough:
        raise SparTubeError("no stock tube carries the wing bending load (R24/R25)")
    assert last_report is not None
    raise SparTubeError(f"even the largest stock tube is too flexible for the foam wing: {failures_text(last_report)}")


def socket_tube(wing: WingSparInputs, spar_tube: TubeStock, settings: FabricationSettings) -> TubeStock:
    """The fuselage socket: the lightest stock tube sleeving the spar tube (`tubes._pick_socket`'s rule) and carrying
    the centreline flight moment."""
    from src.tools.fabrication.tubes import _pick_socket  # noqa: PLC0415 (the kit's own rule, kept in one place)

    centre = max(m for m, _ in load_cases(wing.mtow_kg, wing.semi_span_m, ROOT_SPAN_M, None, None, settings))
    try:
        return _pick_socket(spar_tube, centre, settings)
    except KitUnavailable as exc:
        raise SparTubeError(str(exc)) from exc


def socket_mass_kg(wing: WingSparInputs, spar_tube: TubeStock, settings: FabricationSettings) -> float:
    """Socket tube mass: it spans the fuselage between the two joints (length 2 x joint y)."""
    socket = socket_tube(wing, spar_tube, settings)
    return socket.area_m2 * 2.0 * wing.joint_y_m * settings.carbon_density_kg_m3


def tail_panel_load_n(panel_area_m2: float, v_stall_ms: float, v_loiter_ms: float,
                      settings: FabricationSettings) -> float:
    """R35 load of one tail panel: q_max x S_panel x CL_max, q_max the larger of the manoeuvre pressure at
    V_A = V_stall sqrt(n_limit) and the loiter pressure (`tubes.flight_dynamic_pressure_pa`, without a SizingOutput)."""
    loiter = DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3 * v_loiter_ms**2
    return max(manoeuvre_dynamic_pressure_pa(v_stall_ms, settings), loiter) * panel_area_m2 * TAIL_CL_MAX


def epp_tail_spar_tube(panel_load_n: float, panel_semi_span_m: float, settings: FabricationSettings) -> TubeStock:
    """R35: the smallest stock tube or rod carrying one tail panel's limit load `panel_load_n` (q_max S_panel CL_max,
    elliptic over `panel_semi_span_m`) at the panel root, as `wing_parts.tail_spar_tubes` sizes it."""
    moment = elliptic_root_moment_nm(panel_load_n, panel_semi_span_m, 0.0)
    tube = smallest_passing(((moment, 0.0),), UNBOUNDED_DEPTH_M, settings)
    if tube is None:
        raise SparTubeError(f"no stock tube or rod carries the tail panel load ({moment:.1f} N·m)")
    return tube
