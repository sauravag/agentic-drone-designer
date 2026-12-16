"""The EPP spar: ONE selection shared by sizing (mass) and the foam kit, so both use the same tubes by construction.

Foam carries no bending or torsion (spec 6.5), so the carbon spar alone must pass strength (R24/R25: flight bending
and the aerodynamic torque, R30), tip deflection (R44) and aileron reversal (R43); there is no D-box. The spar must
also fit the foam: at every station its OD is at most the foam channel depth (`tubes.foam_channel_depth_m` of the
airfoil's thickness at the spar station). Where a uniform tube does not fit the thinning outer panel, the spar
telescopes down (the kit's own `tubes.telescoping_members` rule: step where the depth stops admitting the member, to
the largest nesting tube that carries the loads there), and the stiffness checks run on the stepped spar. The wing
spar is the first such spar, by root tube from the smallest stock up, that passes them all. Tail spars are
strength-sized (R35) with the same depth bound.

The formulas are the kit's own (`fabrication.tubes`, `fabrication.wing_stiffness`); this module only drives them,
so it sits beside sizing and fabrication and both import it. Signatures take plain numbers, not a `SizingOutput` or
a layout, because sizing calls them inside its MTOW loop.

Simplifications: no lift booms (EPP is hand-launched fixed-wing); the socket is one stock tube over the fuselage
width; tail spars run each panel from its root line (the fuselage axis in sizing).
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Callable, Final, Iterator, Optional, Sequence

import aerosandbox as asb
import numpy as np

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.tubes import (
    DYNAMIC_PRESSURE_FACTOR, FIT_EPS_M, NOMINAL_PIN, RATIO_EPS, ROOT_SPAN_M, SEA_LEVEL_DENSITY_KG_M3, TAIL_CL_MAX,
    ChordsAt, KitUnavailable, LoadCase, SparPlan, SparSegment, SparTorsion, aero_torque_nm, check_insertion,
    elliptic_root_moment_nm, foam_channel_depth_m, lightest_buildable, lightest_first, load_cases,
    manoeuvre_dynamic_pressure_pa, pick_socket, telescoping_members, tube_ratio,
)
from src.tools.fabrication.wing_stiffness import WingStiffness, failures_text, wing_stiffness
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import WING_TAPER_RATIO
from src.units import MM_PER_M

DepthAt = Callable[[float], float]
CasesAt = Callable[[float], tuple[LoadCase, ...]]
PANELS: Final[int] = 2  # a wing has two panels, each with its own spar members and socket tube
# Memoised wing spar selections: sizing re-evaluates the same MTOW (and so the same frozen inputs) across its
# airfoil and matching passes; one sizing run sees a few hundred distinct wings.
WING_SPAR_CACHE_SIZE: Final[int] = 1024


@lru_cache(maxsize=64)
def spar_station_thickness_ratio(airfoil_name: str) -> float:
    """The airfoil's thickness at the spar's chord station, over the chord: the foam the spar channel is cut in."""
    return float(asb.Airfoil(airfoil_name).local_thickness(SPAR_CHORD_STATION))


def flight_q_pa(v_stall_ms: float, v_loiter_ms: float, settings: FabricationSettings) -> float:
    """q_max for flight torsion and tail loads (`tubes.flight_dynamic_pressure_pa`, without a SizingOutput): the
    manoeuvre pressure at V_A = V_stall sqrt(n_limit) or the loiter pressure, whichever is larger (R30)."""
    loiter = DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3 * v_loiter_ms**2
    return max(manoeuvre_dynamic_pressure_pa(v_stall_ms, settings), loiter)


def foam_depth_at(thickness_ratio: float, chord_at: DepthAt, settings: FabricationSettings) -> DepthAt:
    """Foam channel depth at a span station: `foam_channel_depth_m` of thickness ratio x local chord."""
    def depth(y_m: float) -> float:
        return foam_channel_depth_m(thickness_ratio * chord_at(y_m), settings)
    return depth


def _taper_chord(root_chord_m: float, taper_ratio: float, semi_span_m: float, y_m: float) -> float:
    frac = min(abs(y_m) / semi_span_m, 1.0)
    return root_chord_m * (1.0 + (taper_ratio - 1.0) * frac)


def _taper_chords(root_chord_m: float, taper_ratio: float, semi_span_m: float, y_m: np.ndarray) -> np.ndarray:
    """`_taper_chord` over an array of stations (the same arithmetic, element by element)."""
    frac = np.minimum(np.abs(y_m) / semi_span_m, 1.0)
    return root_chord_m * (1.0 + (taper_ratio - 1.0) * frac)


@dataclass(frozen=True)
class WingSparInputs:
    """The wing facts the spar selection needs (all SI): `joint_y_m` is where the spar meets the fuselage skin,
    `aspect_ratio` and `v_cruise_ms` feed the reversal check, `spar_thickness_ratio` (airfoil thickness at the spar
    station / chord) bounds the tube by the foam, `flight_q_pa` sets the aerodynamic torque (R30). The planform is a
    straight taper of `taper_ratio`."""

    mtow_kg: float
    semi_span_m: float
    joint_y_m: float
    root_chord_m: float
    aspect_ratio: float
    v_cruise_ms: float
    spar_thickness_ratio: float
    flight_q_pa: float
    taper_ratio: float = WING_TAPER_RATIO

    def chord_at(self, y_m: float) -> float:
        return _taper_chord(self.root_chord_m, self.taper_ratio, self.semi_span_m, y_m)

    def chords_at(self, y_m: np.ndarray) -> np.ndarray:
        return _taper_chords(self.root_chord_m, self.taper_ratio, self.semi_span_m, y_m)


def panel_tube_volume_m3(segments: Sequence[SparSegment], root_start_m: float, settings: FabricationSettings) -> float:
    """Carbon volume of one panel's spar members as the kit cuts them: the root member from `root_start_m` (the
    centreline for a wing, inside its socket) to its step, each outer member over its segment plus its R18 overlap
    of min_insertion_diameters x OD into the member inboard, plus each bonded insert over its physical extent."""
    root, *outer = segments
    volume = root.tube.area_m2 * (root.y_end_m - root_start_m)
    for seg in outer:
        volume += seg.tube.area_m2 * (seg.y_end_m - seg.y_start_m + settings.min_insertion_diameters * seg.tube.od_m)
    return volume + sum(i.tube.area_m2 * (i.y_end_m - i.y_start_m) for seg in segments for i in seg.inserts)


def wing_spar_mass_kg(plan: SparPlan, settings: FabricationSettings) -> float:
    """Both panels' spar members (from the centreline) plus both socket tubes (centreline to the skin joint)."""
    per_panel = (panel_tube_volume_m3(plan.segments, ROOT_SPAN_M, settings)
                 + plan.socket.area_m2 * (plan.joint_y_m - ROOT_SPAN_M))
    return PANELS * per_panel * settings.carbon_density_kg_m3


@dataclass(frozen=True)
class WingSpar:
    """The chosen wing spar (`plan`: members, socket, the tube-alone stiffness report, no D-box; the pin is nominal,
    the kit sizes it from `root_torque_nm` at its own arm, R31)."""

    plan: SparPlan
    root_torque_nm: float

    @property
    def stiffness(self) -> WingStiffness:
        if self.plan.stiffness is None:
            raise ValueError("an EPP wing spar always carries its stiffness report")
        return self.plan.stiffness

    def mass_kg(self, settings: FabricationSettings) -> float:
        return wing_spar_mass_kg(self.plan, settings)


def _stock(settings: FabricationSettings) -> list[TubeStock]:
    """Wing root candidates: stock tubes by OD, then lighter. `epp_wing_spar` builds each and keeps the lightest
    (K-36); this order only decides which refusal is reported when none builds."""
    return sorted(settings.tubes, key=lambda t: (t.od_m, t.area_m2))


def _tail_stock(settings: FabricationSettings) -> list[TubeStock]:
    """Tail root candidates: stock tubes and rods, lightest first (K-35), so new stock never makes a tail heavier."""
    return lightest_first((*settings.tubes, *(TubeStock(od_m=r, id_m=0.0) for r in settings.rods_m)))


def _roots(stock: Sequence[TubeStock], root_m: float, depth: DepthAt, cases: CasesAt,
           settings: FabricationSettings) -> list[TubeStock]:
    """Stock tubes that fit the root depth and carry the root load cases, in `stock` order."""
    root_depth, root_cases = depth(root_m), cases(root_m)
    return [t for t in stock if t.od_m <= root_depth + FIT_EPS_M
            and tube_ratio(t, root_cases, settings) <= 1.0 + RATIO_EPS]


def _telescoping_spars(roots: Sequence[TubeStock], root_m: float, semi_span_m: float, depth: DepthAt,
                       cases: CasesAt, settings: FabricationSettings) -> Iterator[tuple[SparSegment, ...]]:
    """Each root tube's telescoping spar to the tip, skipping roots that cannot step down to fit the foam."""
    for root in roots:
        # a later (larger) root may find no nesting stock that fits the thin outer foam and carries its load: skip it
        try:
            yield telescoping_members(root, root_m, semi_span_m, depth, cases, settings)
        except KitUnavailable:
            continue


def _wing_torsion(wing: WingSparInputs, settings: FabricationSettings) -> SparTorsion:
    """The wing's flight torque (R30), each station integrated once: the root-tube candidates query the same
    stations (the joint, the steps where the foam stops admitting a member)."""
    chords: ChordsAt = wing.chords_at

    @lru_cache(maxsize=None)
    def flight(y_m: float) -> float:
        return aero_torque_nm(wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.flight_q_pa, y_m, settings,
                              chords_at=chords)
    return SparTorsion(flight, hover_torque_nm=0.0, hover_thrust_n=0.0)


def _checked_plan(segments: tuple[SparSegment, ...], wing: WingSparInputs) -> SparPlan:
    """A plan `wing_stiffness` can read (it uses the members and the joint only; the socket is set afterwards)."""
    return SparPlan(segments, segments[0].tube, wing.joint_y_m, wing.joint_y_m, 0.0, NOMINAL_PIN)


def _stiffness(plan: SparPlan, wing: WingSparInputs, settings: FabricationSettings) -> WingStiffness:
    return wing_stiffness(plan, None, None, wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.aspect_ratio,
                          wing.v_cruise_ms, settings)


def _wing_failure(roots: Sequence[TubeStock], last: Optional[WingStiffness], wing: WingSparInputs,
                  depth: DepthAt) -> str:
    """Why no wing spar works, naming the check (strength in the foam, the depth to the tip, or stiffness)."""
    if not roots:
        return (f"no stock tube carries the wing bending and torsion (R24/R25) within the "
                f"{depth(wing.joint_y_m) * MM_PER_M:.1f} mm foam depth at the wing root")
    if last is None:
        return (f"no telescoping stock spar steps down to fit the {depth(wing.semi_span_m) * MM_PER_M:.1f} mm foam "
                f"depth at the wing tip")
    return f"even the largest stock spar that fits the foam is too flexible: {failures_text(last)}"


def _centre_moment_nm(wing: WingSparInputs, settings: FabricationSettings) -> float:
    return max(m for m, _ in load_cases(wing.mtow_kg, wing.semi_span_m, ROOT_SPAN_M, None, None, settings))


class _TooFlexible(KitUnavailable):
    """A root whose telescoping spar fails R43/R44 with the tube alone (`epp_wing_spar` reports `_wing_failure`)."""


@lru_cache(maxsize=WING_SPAR_CACHE_SIZE)
def epp_wing_spar(wing: WingSparInputs, settings: FabricationSettings, *, insertion: bool = False) -> WingSpar:
    """K-36: the lightest spar (`WingSpar.mass_kg`, members and sockets; ties to the smaller root OD) over every root
    tube that fits the foam depth to the tip (telescoping down where needed), carries the flight bending and torque at
    every member's root (R24/R25), passes R44 (tip deflection <= 5 % semi-span at 1 g) and R43 (reversal > 1.15 V_NE)
    with the tubes alone, has a fuselage socket (`tubes.pick_socket`) and, with `insertion` (the kit, at its pod's
    joint), reaches min_insertion_diameters x OD into it (R14). Sizing leaves `insertion` off: its analytic pod's
    joint is not the kit's, whose pod the kit search widens. Raises `SparTubeError` naming the failing check when none
    passes: the first socket or insertion refusal when only those failed, else `_wing_failure`. Memoised on the
    frozen inputs (the result is immutable)."""
    if wing.semi_span_m <= wing.joint_y_m + FIT_EPS_M:
        raise SparTubeError(f"the wing's semi-span ({wing.semi_span_m:.3f} m) does not reach past the fuselage "
                            f"joint (y = {wing.joint_y_m:.3f} m)")
    torsion = _wing_torsion(wing, settings)

    def cases(y_m: float) -> tuple[LoadCase, ...]:
        return load_cases(wing.mtow_kg, wing.semi_span_m, y_m, None, torsion, settings)

    depth = foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, settings)
    roots = _roots(_stock(settings), wing.joint_y_m, depth, cases, settings)
    centre_moment = _centre_moment_nm(wing, settings)
    reports: list[WingStiffness] = []  # the stiffness of each root that telescoped to the tip, in root order
    refusals: list[KitUnavailable] = []  # socket and insertion refusals of roots that passed the stiffness checks

    def build(root: TubeStock) -> WingSpar:
        segments = telescoping_members(root, wing.joint_y_m, wing.semi_span_m, depth, cases, settings)
        plan = _checked_plan(segments, wing)
        report = _stiffness(plan, wing, settings)
        reports.append(report)
        if not report.passes:
            raise _TooFlexible(failures_text(report))
        try:
            socket = pick_socket(root, centre_moment, settings)
            if insertion:
                check_insertion(wing.joint_y_m, root, settings)
        except KitUnavailable as exc:
            refusals.append(exc)
            raise
        return WingSpar(replace(plan, socket=socket, centre_moment_nm=centre_moment, stiffness=report,
                                dbox_thickness_m=None), torsion.flight_torque_at(wing.joint_y_m))

    try:
        return lightest_buildable(roots, build, lambda spar: spar.mass_kg(settings),
                                  none_fits=KitUnavailable("no root tube"))
    except KitUnavailable:
        if refusals:
            raise SparTubeError(str(refusals[0])) from refusals[0]
        raise SparTubeError(_wing_failure(roots, reports[-1] if reports else None, wing, depth)) from None


def tail_panel_load_n(panel_area_m2: float, v_stall_ms: float, v_loiter_ms: float,
                      settings: FabricationSettings) -> float:
    """R35 load of one tail panel: q_max x S_panel x CL_max (`flight_q_pa`)."""
    return flight_q_pa(v_stall_ms, v_loiter_ms, settings) * panel_area_m2 * TAIL_CL_MAX


@dataclass(frozen=True)
class TailPanelInputs:
    """One tail panel (SI): its R35 limit load (elliptic over the panel), length from its root line, root chord,
    taper and the tail airfoil's thickness at the spar station / chord."""

    load_n: float
    semi_span_m: float
    root_chord_m: float
    taper_ratio: float
    spar_thickness_ratio: float

    def chord_at(self, s_m: float) -> float:
        return _taper_chord(self.root_chord_m, self.taper_ratio, self.semi_span_m, s_m)


def epp_tail_spar(panel: TailPanelInputs, settings: FabricationSettings) -> tuple[SparSegment, ...]:
    """R35 with the foam bound: the lightest stock tube or rod (K-35) carrying the panel's elliptic root moment that
    fits the foam at the root and telescopes down to fit it to the tip, each member carrying the moment at its
    root."""
    def cases(s_m: float) -> tuple[LoadCase, ...]:
        return ((elliptic_root_moment_nm(panel.load_n, panel.semi_span_m, s_m), 0.0),)

    depth = foam_depth_at(panel.spar_thickness_ratio, panel.chord_at, settings)
    roots = _roots(_tail_stock(settings), 0.0, depth, cases, settings)
    spar = next(_telescoping_spars(roots, 0.0, panel.semi_span_m, depth, cases, settings), None)
    if spar is not None:
        return spar
    moment = cases(0.0)[0][0]
    if not roots:
        raise SparTubeError(f"no stock tube or rod carries the tail panel load ({moment:.1f} N·m) within the "
                            f"{depth(0.0) * MM_PER_M:.1f} mm foam depth at the tail root")
    raise SparTubeError(f"no telescoping stock tail spar steps down to fit the "
                        f"{depth(panel.semi_span_m) * MM_PER_M:.1f} mm foam depth at the tail panel tip")


def tail_spar_mass_kg(segments: Sequence[SparSegment], settings: FabricationSettings) -> float:
    """One tail panel's spar members as cut (`panel_tube_volume_m3` from the panel root)."""
    return panel_tube_volume_m3(segments, segments[0].y_start_m, settings) * settings.carbon_density_kg_m3
