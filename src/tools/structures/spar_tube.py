"""The EPP spar: ONE selection shared by sizing (mass) and the foam kit, so both use the same tubes by construction.

Foam carries no bending or torsion (spec 6.5), so the carbon spar alone must pass strength (R24/R25: flight bending
and the aerodynamic torque, R30, and the wing gust cases at V_C and V_Cmax, CS-VLA 341), tip deflection (R44) and
aileron reversal (R43); there is no D-box. The spar must also fit the foam: at every station its OD is at most the
foam channel depth (`tubes.foam_channel_depth_m` of the airfoil's thickness at the spar station). Where a uniform
tube does not fit the thinning outer panel, the spar telescopes down (the kit's own `tubes.telescoping_members` rule:
step where the depth stops admitting the member, to the largest nesting tube that carries the loads there), and the
stiffness checks run on the stepped spar. The wing spar is the first such spar, by root tube from the smallest stock
up, that passes them all. Tail spars are strength-sized (R35) with the same depth bound, and where a tail panel is
gated the lightest that also closes its flutter requirement is taken (Task 10, `epp_tail_spar`).

The formulas are the kit's own (`fabrication.tubes`, `fabrication.wing_stiffness`); this module only drives them,
so it sits beside sizing and fabrication and both import it. Signatures take plain numbers, not a `SizingOutput` or
a layout, because sizing calls them inside its MTOW loop.

Inserts (spec addendum, wing root capacity; Task 6c): a fallback only. When no plain root builds (strength, socket
or insertion), the wing spar is chosen again among the insert roots (`spar_insert_plan.insert_root_groups`: those
carrying the joint with one flush insert, then two), each telescoped with insert steps and bonded by
`attach_inserts` and, when the root fails plain at the joint, also as a bonded sleeve over the continuous next
tube (`spar_insert_plan.sleeved_members`, user decision 2026-12-17); the lighter that builds is kept. The socket
and the insertion are checked on the host (sleeve) tube. Stiffness credits the tubes alone.

Flutter (Task 9; spec decision 2): every candidate also carries the wing's NACA TN 4197 estimate (`_wing_flutter`,
the panel from the joint to the tip, GJ the tube at its 50 % station, at the inputs' `altitude_m`). Where the panel is
inside the TN's calibrated range (gated), `require_flutter` refuses a root that falls short of 1.22 V_D, so a stiffer
root is taken (there is no D-box on foam); when none closes it, the selection made without the requirement is kept
with its shortfall on `stiffness.flutter` (a critic gate, never a refusal). An advisory panel is never gated.

Simplifications: no lift booms (EPP is hand-launched fixed-wing); the socket is one stock tube over the fuselage
width; tail spars run each panel from its root line (the fuselage axis in sizing).
"""
import itertools
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Callable, Final, Iterator, Literal, Optional, Sequence

import aerosandbox as asb
import numpy as np

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.root_blend import section_at, thickness_scale_at
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.tail_boom import TAIL_CL_MAX
from src.tools.fabrication.tubes import (
    FIT_EPS_M, NOMINAL_PIN, RATIO_EPS, ROOT_SPAN_M,
    ChordsAt, GustTorque, KitUnavailable, LoadCase, SparPlan, SparSegment, SparTorsion, aero_torque_nm, check_insertion,
    elliptic_root_moment_nm, foam_channel_depth_m, lightest_buildable, lightest_first, load_cases, member_at,
    pick_socket, refusal_rank, spar_member_at, telescoping_members,
    tube_torsional_stiffness_nm2, tube_ratio, tube_size_label, wing_gust_torques,
)
from src.tools.fabrication.aileron_load import wing_aileron_load_from_q
from src.tools.fabrication.manoeuvre_speed import control_q_pa, flight_q_from_speeds
from src.tools.fabrication.spar_insert_plan import (attach_inserts, capacity_refusal, first_group_that_builds,
                                                    insert_root_groups, sleeved_members, socket_refusal)
from src.tools.fabrication.spar_inserts import TIGHT_INSERTION_MARK, SparInsert
from src.tools.fabrication.wing_stiffness import (FlutterFix, FlutterShortfall, WingStiffness, clear_strip_memos,
                                                  failures_text, wing_stiffness)
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import WING_TAPER_RATIO
from src.tools.structures import flutter
from src.tools.structures.flutter import (MID_SPAN, WING_SURFACE, FlutterEstimate, PanelGeometry, estimate_flutter,
                                         flutter_text, section_thickness_ratio)
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.gust_loads import WingGustBasis, wing_gust_cases
from src.units import MM_PER_M

DepthAt = Callable[[float], float]
CasesAt = Callable[[float], tuple[LoadCase, ...]]
PERCENT: Final[float] = 100.0
PANELS: Final[int] = 2  # a wing has two panels, each with its own spar members and socket tube
# Memoised wing spar selections: sizing re-evaluates the same MTOW (and so the same frozen inputs) across its
# airfoil and matching passes; one sizing run sees a few hundred distinct wings.
WING_SPAR_CACHE_SIZE: Final[int] = 1024
# One wing's memoised basis (`_wing_basis`) is read by its gated selection and the one without the flutter requirement,
# which follow each other: a few entries keep both without holding every wing's station memos.
WING_BASIS_CACHE_SIZE: Final[int] = 4
# A flagged call, not a sourced figure (plan Task 6c; spec addendum decision 4): an insertion below 1.05 x the
# min_insertion_diameters x OD it needs is reported as tight (the spec's 55 mm of 54 mm for an 18 mm root).
TIGHT_INSERTION_FACTOR: Final[float] = 1.05


@lru_cache(maxsize=64)
def spar_station_thickness_ratio(airfoil_name: str) -> float:
    """The airfoil's thickness at the spar's chord station, over the chord: the foam the spar channel is cut in."""
    return float(asb.Airfoil(airfoil_name).local_thickness(SPAR_CHORD_STATION))


def flight_q_pa(v_stall_ms: float, v_loiter_ms: float, settings: FabricationSettings,
                v_cruise_ms: Optional[float] = None) -> float:
    """q_max for flight torsion and tail loads (`tubes.flight_dynamic_pressure_pa`, without a SizingOutput): at V_A
    (V_stall sqrt(n_limit), not above V_C) or the loiter speed, whichever is faster, not above V_D
    (`manoeuvre_speed.flight_q_from_speeds`, R30; Task 13k). Without `v_cruise_ms`, V_A is not bounded."""
    return flight_q_from_speeds(v_stall_ms, v_loiter_ms, settings, v_cruise_ms)


def foam_depth_at(thickness_ratio: float, chord_at: DepthAt, settings: FabricationSettings) -> DepthAt:
    """Foam channel depth at a span station: `foam_channel_depth_m` of thickness ratio x local chord."""
    def depth(y_m: float) -> float:
        return foam_channel_depth_m(thickness_ratio * chord_at(y_m), settings)
    return depth


def wing_foam_depth_at(wing: "WingSparInputs", settings: FabricationSettings) -> DepthAt:
    """The wing's foam channel depth envelope: `foam_depth_at` with the spar-station thickness ratio scaled by the
    blend law at each station (`root_blend.thickness_scale_at`; the scaled section's local thickness is the base's
    times the scale at every chord station). Exactly `foam_depth_at` at a scale of 1."""
    if wing.root_thickness_scale == 1.0:
        return foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, settings)

    def depth(y_m: float) -> float:
        scale: float = thickness_scale_at(min(abs(y_m) / wing.semi_span_m, 1.0), wing.root_thickness_scale)
        return foam_channel_depth_m(scale * wing.spar_thickness_ratio * wing.chord_at(y_m), settings)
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
    straight taper of `taper_ratio`. `root_thickness_scale` thickens the root section by the blend law
    (`aero_cad.root_blend`, user decision 2026-12-17: the EPP foam's depth envelope follows the blended root too).
    `airfoil_name` (required: no silent skip, fix round 1) and `altitude_m` (the service ceiling) set the TN 4197
    flutter estimate (Task 9). `pod_width_m` is the width of the pod the joint is on: the selection does not use it, a
    refusal carries it to the critic (None: not known)."""

    mtow_kg: float
    semi_span_m: float
    joint_y_m: float
    root_chord_m: float
    aspect_ratio: float
    v_cruise_ms: float
    spar_thickness_ratio: float
    flight_q_pa: float
    airfoil_name: str  # the wing's base section: the flutter panel's t/c
    cl_max: float  # the clean wing's CL_max (the sizing's): the gust cap's stall speed (Task 13k)
    taper_ratio: float = WING_TAPER_RATIO
    root_thickness_scale: float = 1.0
    gust_rating_ms: Optional[float] = None  # the design's V_C gust rating (Task 6 decision A); None: the standard's
    altitude_m: float = default_service_ceiling_m()  # the flutter estimate's altitude (the service ceiling)
    pod_width_m: Optional[float] = None

    def chord_at(self, y_m: float) -> float:
        return _taper_chord(self.root_chord_m, self.taper_ratio, self.semi_span_m, y_m)

    def chords_at(self, y_m: np.ndarray) -> np.ndarray:
        return _taper_chords(self.root_chord_m, self.taper_ratio, self.semi_span_m, y_m)

    def gust_basis(self) -> WingGustBasis:
        """The CS-VLA 341 inputs of this wing: the straight taper's area S = b_semi c_root (1 + taper), mean chord
        S / span, and the MTOW, aspect ratio and cruise speed (`gust_loads.wing_gust_basis` of the sizing record the
        inputs came from gives the same numbers)."""
        area = self.semi_span_m * self.root_chord_m * (1.0 + self.taper_ratio)
        return WingGustBasis(self.mtow_kg, area, area / (PANELS * self.semi_span_m), self.aspect_ratio,
                             self.v_cruise_ms, self.gust_rating_ms, cl_max=self.cl_max)


def panel_tube_volume_m3(segments: Sequence[SparSegment], root_start_m: float, settings: FabricationSettings) -> float:
    """Carbon volume of one panel's spar members as the kit cuts them: the root member from `root_start_m` (the
    centreline for a wing, inside its socket) to its step, each outer member over its segment plus its R18 overlap
    of min_insertion_diameters x OD into the member inboard, plus each bonded insert over its physical extent. A
    member continuing through a sleeve (`SparSegment.sleeved` inboard of it) has no overlap: its part inside the sleeve
    is the sleeve's first insert, so the continuous tube is booked once, at its real length."""
    root, *outer = segments
    volume = root.tube.area_m2 * (root.y_end_m - root_start_m)
    for inboard, seg in zip(segments, outer):
        overlap = 0.0 if inboard.sleeved else settings.min_insertion_diameters * seg.tube.od_m
        volume += seg.tube.area_m2 * (seg.y_end_m - seg.y_start_m + overlap)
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
        """Members, bonded inserts and sockets of both panels (`wing_spar_mass_kg`)."""
        return wing_spar_mass_kg(self.plan, settings)

    def insertion_note(self, settings: FabricationSettings) -> Optional[str]:
        """`root_insertion_note` of the plan."""
        return root_insertion_note(self.plan, settings)

    def insert_notes(self, settings: FabricationSettings) -> tuple[str, ...]:
        """`spar_insert_notes` of the plan."""
        return spar_insert_notes(self.plan, settings)


def root_insertion_note(plan: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """The root's insertion when it carries bonded inserts or is a sleeve: the joint distance (skin to centreline)
    available against min_insertion_diameters x the host OD needed, TIGHT_INSERTION_MARK below
    TIGHT_INSERTION_FACTOR x needed. None when the root member has no insert (`spar_insert_notes` names an outer
    member's)."""
    root = plan.segments[0]
    if not root.inserts:
        return None
    available, needed = plan.joint_y_m, settings.min_insertion_diameters * root.tube.od_m
    tight = f" {TIGHT_INSERTION_MARK}" if available < TIGHT_INSERTION_FACTOR * needed else ""
    insertion = f"insertion {available * MM_PER_M:.0f} mm of {needed * MM_PER_M:.0f} mm needed{tight}"
    if root.sleeved:
        continuous, *inside = root.inserts
        extra = f" ({_inserts_text(inside)} inside it)" if inside else ""
        return (f"spar root: a {tube_size_label(continuous.tube)} tube continuous from the centreline{extra} "
                f"with a bonded {tube_size_label(root.tube)} sleeve to y = {root.y_end_m * MM_PER_M:.0f} mm: "
                f"{insertion}")
    return f"spar root {root.tube.od_m * MM_PER_M:.0f} mm with {_inserts_text(root.inserts)}: {insertion}"


def spar_insert_notes(plan: SparPlan, settings: FabricationSettings) -> tuple[str, ...]:
    """Every bonded insert or sleeve on the spar: the root's `root_insertion_note`, then one note per outer member
    with inserts (its size and span, and where its inserts run). The EPP kit's build sheet carries them after its
    bonding lines (`spar_inserts.insert_notes`)."""
    root_note = root_insertion_note(plan, settings)
    notes = [] if root_note is None else [root_note]
    for k, seg in enumerate(plan.segments[1:], start=2):
        if seg.inserts:
            start, end = seg.inserts[0].y_start_m, seg.inserts[0].y_end_m
            notes.append(f"spar member {k} ({tube_size_label(seg.tube)}, y = {seg.y_start_m * MM_PER_M:.0f}-"
                         f"{seg.y_end_m * MM_PER_M:.0f} mm) with {_inserts_text(seg.inserts)} from y = "
                         f"{start * MM_PER_M:.0f} to {end * MM_PER_M:.0f} mm")
    return tuple(notes)


def _inserts_text(inserts: Sequence[SparInsert]) -> str:
    """'a bonded 16x14 mm insert', or 'bonded 16x14 mm and 14x12 mm inserts'."""
    labels = [tube_size_label(insert.tube) for insert in inserts]
    return f"a bonded {labels[0]} insert" if len(labels) == 1 else f"bonded {' and '.join(labels)} inserts"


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
    """The wing's flight torque (R30, with the aileron's pitching-moment increment: `aileron_load`) and its gust cases'
    torques (V_C and V_Cmax, `tubes.wing_gust_torques`), each station integrated once: the root-tube candidates query
    the same stations (the joint, the steps where the foam stops admitting a member)."""
    chords: ChordsAt = wing.chords_at
    aileron = wing_aileron_load_from_q(wing.semi_span_m, wing.flight_q_pa, wing.v_cruise_ms)

    @lru_cache(maxsize=None)
    def flight(y_m: float) -> float:
        return aero_torque_nm(wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.flight_q_pa, y_m, settings,
                              chords_at=chords, aileron=aileron)
    gusts = wing_gust_torques(wing_gust_cases(wing.gust_basis()), wing.mtow_kg, wing.semi_span_m, wing.chord_at,
                              settings, chords_at=chords)
    memoised = tuple(GustTorque(g.case, lru_cache(maxsize=None)(g.torque_at)) for g in gusts)
    return SparTorsion(flight, hover_torque_nm=0.0, hover_thrust_n=0.0, gusts=memoised)


def _checked_plan(segments: tuple[SparSegment, ...], wing: WingSparInputs) -> SparPlan:
    """A plan `wing_stiffness` can read (it uses the members and the joint only; the socket is set afterwards)."""
    return SparPlan(segments, segments[0].tube, wing.joint_y_m, wing.joint_y_m, 0.0, NOMINAL_PIN)


@lru_cache(maxsize=WING_SPAR_CACHE_SIZE)
def wing_flutter_panel(wing: WingSparInputs) -> tuple[PanelGeometry, float]:
    """The wing's exposed panel from the joint to the tip and its 50 % station, as `structure_checks` builds the
    kit's (taper: tip / joint chord; t/c: `section_thickness_ratio` of the blended section there)."""
    length = wing.semi_span_m - wing.joint_y_m
    mid = wing.joint_y_m + MID_SPAN * length
    section = load_airfoil(wing.airfoil_name)
    if wing.root_thickness_scale != 1.0:
        section = section_at(section, wing.semi_span_m, mid, wing.root_thickness_scale)
    panel = PanelGeometry(length_m=length, mid_chord_m=wing.chord_at(mid),
                          thickness_ratio=section_thickness_ratio(section),
                          taper_ratio=wing.chord_at(wing.semi_span_m) / wing.chord_at(wing.joint_y_m))
    return panel, mid


def _wing_flutter(plan: SparPlan, wing: WingSparInputs, settings: FabricationSettings) -> FlutterEstimate:
    """TN 4197 on the foam wing: GJ is the carbon member at the panel's 50 % station (foam credited with none, spec
    6.5)."""
    panel, mid = wing_flutter_panel(wing)
    gj = tube_torsional_stiffness_nm2(spar_member_at(plan, mid), settings)
    return estimate_flutter(WING_SURFACE, gj, panel, wing.v_cruise_ms, wing.altitude_m)


def _stiffness(plan: SparPlan, wing: WingSparInputs, settings: FabricationSettings) -> WingStiffness:
    """R43/R44 of the plan's tubes (`wing_stiffness` reads the wing's strip chords once for every root it tries)."""
    report = wing_stiffness(plan, None, None, wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.aspect_ratio,
                            wing.v_cruise_ms, settings)
    return replace(report, flutter=_wing_flutter(plan, wing, settings))


def _wing_failure(roots: Sequence[TubeStock], last: Optional[WingStiffness], search: "_WingSearch") -> str:
    """Why no wing spar works, naming the check (strength in the foam, the step-down toward the tip, or stiffness).
    A root that fits the joint but cannot step down names the station where it stops (Task 6g): on a blended root
    that is inside the blend's fade, not at the tip."""
    wing, depth = search.wing, search.depth
    if not roots:
        return (f"no stock tube carries the wing bending and torsion (R24/R25) within the "
                f"{depth(wing.joint_y_m) * MM_PER_M:.1f} mm foam depth at the wing root")
    if last is None:
        return ("no telescoping stock spar steps down through the foam to the tip "
                f"({_step_down_refusals(search, roots)})")
    return f"even the largest stock spar that fits the foam is too flexible: {failures_text(last)}"


def _step_down_refusals(search: "_WingSearch", roots: Sequence[TubeStock]) -> str:
    """Each root's own step-down refusal (`telescoping_members`: the station where no tube fits and carries)."""
    wing, texts = search.wing, []
    for root in roots:
        try:
            telescoping_members(root, wing.joint_y_m, wing.semi_span_m, search.depth, search.cases, search.settings)
        except KitUnavailable as exc:
            texts.append(f"the {tube_size_label(root)} root: {exc}")
    return "; ".join(texts)


def _centre_moment_nm(wing: WingSparInputs, torsion: SparTorsion, settings: FabricationSettings) -> float:
    """The socket's moment at the centreline: flight and the gusts (no lift booms, so no hover moment)."""
    return max(m for m, _ in load_cases(wing.mtow_kg, wing.semi_span_m, ROOT_SPAN_M, None, None, settings,
                                        gusts=torsion.gusts))


class _TooFlexible(KitUnavailable):
    """A root whose telescoping spar fails R43/R44 with the tube alone (`epp_wing_spar` reports `_wing_failure`)."""


@dataclass(frozen=True)
class _WingBasis:
    """What every root candidate of one wing queries, each memoised by station (exact: a pure function of the
    station on fixed inputs). The root candidates walk the same stations (the span stations, the step bisections,
    the joint), so one wing's selection computes each once (EPP sizing speed, rebaseline fixes 2 item (e)); the
    stiffness check's strip chords are memoised per wing by `wing_stiffness` itself."""

    torsion: SparTorsion
    depth: DepthAt
    cases: CasesAt


@lru_cache(maxsize=WING_BASIS_CACHE_SIZE)
def _wing_basis(wing: WingSparInputs, settings: FabricationSettings) -> _WingBasis:
    """The wing's torsion, foam depth and load cases, memoised by station (`_WingBasis`); shared by the gated
    selection and the one without the flutter requirement on the same wing."""
    torsion = _wing_torsion(wing, settings)

    def cases(y_m: float) -> tuple[LoadCase, ...]:
        return load_cases(wing.mtow_kg, wing.semi_span_m, y_m, None, torsion, settings, gusts=torsion.gusts)
    return _WingBasis(torsion, lru_cache(maxsize=None)(wing_foam_depth_at(wing, settings)),
                      lru_cache(maxsize=None)(cases))


@dataclass(frozen=True)
class _WingSearch:
    """One `epp_wing_spar` call's fixed inputs: the wing, its settings, whether the kit checks the R14 insertion,
    the wing's memoised basis (flight torsion, foam depth, load cases, chord), the centreline moment the socket
    carries and whether a flutter shortfall refuses a root (the wing is gated and the requirement on)."""

    wing: WingSparInputs
    settings: FabricationSettings
    insertion: bool
    basis: _WingBasis
    centre_moment_nm: float
    require_flutter: bool = False

    @property
    def torsion(self) -> SparTorsion:
        return self.basis.torsion

    @property
    def depth(self) -> DepthAt:
        return self.basis.depth

    def cases(self, y_m: float) -> tuple[LoadCase, ...]:
        return self.basis.cases(y_m)

    def mass_kg(self, spar: WingSpar) -> float:
        return spar.mass_kg(self.settings)


Layout = Literal["plain", "inserts", "sleeve"]


def _members(search: _WingSearch, root: TubeStock, layout: Layout) -> tuple[SparSegment, ...]:
    """The root's members to the tip: plain (today's rule), with insert steps and `attach_inserts`, or as a sleeve
    over the continuous next tube (`sleeved_members`)."""
    wing, settings = search.wing, search.settings
    if layout == "sleeve":
        return sleeved_members(root, wing.joint_y_m, wing.semi_span_m, search.depth, search.cases, settings)
    members = telescoping_members(root, wing.joint_y_m, wing.semi_span_m, search.depth, search.cases, settings,
                                  with_inserts=layout == "inserts")
    return members if layout == "plain" else attach_inserts(members, wing.joint_y_m, search.cases, settings)


def _build_spar(search: _WingSearch, root: TubeStock, *, layout: Layout,
                reports: Optional[list[WingStiffness]] = None,
                refusals: Optional[list[KitUnavailable]] = None) -> WingSpar:
    """One root's spar in `layout` (`_members`), checked for R43/R44 with the tubes alone (a sleeve or insert is not
    credited), then its socket and (with `insertion`) its R14 insertion on the host tube. When given, appends the
    stiffness report to `reports` and a socket or insertion refusal to `refusals` (the plain pass's message)."""
    wing, settings = search.wing, search.settings
    segments = _members(search, root, layout)
    plan = _checked_plan(segments, wing)
    report = _stiffness(plan, wing, settings)
    if reports is not None:
        reports.append(report)
    if not report.passes:
        raise _TooFlexible(failures_text(report))
    if search.require_flutter and report.flutter is not None and not report.flutter_ok:
        raise FlutterShortfall(f"the {tube_size_label(root)} root: {flutter_text(report.flutter)}")
    try:
        try:
            socket = pick_socket(root, search.centre_moment_nm, settings)
        except KitUnavailable as exc:
            if not segments[0].inserts:
                raise
            raise socket_refusal(exc, wing.joint_y_m, root) from exc
        if search.insertion:
            check_insertion(wing.joint_y_m, root, settings)
    except KitUnavailable as exc:
        if refusals is not None:
            refusals.append(exc)
        raise
    root_torque = max(t for _, t in search.cases(wing.joint_y_m))  # R31: the pin reacts the worst joint torque
    return WingSpar(replace(plan, socket=socket, centre_moment_nm=search.centre_moment_nm, stiffness=report,
                            dbox_thickness_m=None), root_torque)


def _insert_spar(search: _WingSearch) -> WingSpar:
    """The fallback: the lightest spar over the roots carrying the joint with one flush insert, else over those
    needing two (`insert_root_groups`). Each root whose plain tube fails at the joint is built as a sleeve over the
    continuous next tube and with insert steps and `attach_inserts`; the lighter that builds is kept. When none
    builds, raises `_deepest_refusal`."""
    joint = search.wing.joint_y_m
    met: list[tuple[TubeStock, KitUnavailable]] = []  # each root's own refusal per layout (no `all_refused` roll-up)

    def build(root: TubeStock) -> WingSpar:
        fails_plain = tube_ratio(root, search.cases(joint), search.settings) > 1.0 + RATIO_EPS
        built: list[WingSpar] = []
        # the sleeve first (the user's EPP root, 2026-12-17): it leads a tied refusal and keeps a tied mass
        for layout in ("sleeve", "inserts") if fails_plain else ("inserts",):
            try:
                built.append(_build_spar(search, root, layout=layout))
            except KitUnavailable as exc:
                met.append((root, exc))
        if not built:
            raise met[-1][1]
        return min(built, key=search.mass_kg)

    def lightest(group: Sequence[TubeStock]) -> WingSpar:
        return lightest_buildable(group, build, search.mass_kg, none_fits=KitUnavailable("no insert root"))

    groups = insert_root_groups(search.depth(joint), search.cases(joint), search.settings)
    if not groups:
        raise _deepest_refusal(search, met)
    try:  # `none_fits` is never raised here: the groups are not empty
        return first_group_that_builds(groups, lightest, none_fits=KitUnavailable("no insert root"))
    except KitUnavailable:
        raise _deepest_refusal(search, met) from None


def _deepest_refusal(search: _WingSearch, met: Sequence[tuple[TubeStock, KitUnavailable]]) -> KitUnavailable:
    """Ruling (Task 6c fix round 1; spec lever 4): the refusal of the deepest stock tube that fits the joint, so its
    cause, text and multiplier agree. Its own strongest layout refusal (`refusal_rank`, the first on a tie) when it
    was built; else `capacity_refusal` at the joint, which names the deepest tube with its longest flush chain and
    the bending capacity it still needs (or that no tube fits)."""
    joint, settings = search.wing.joint_y_m, search.settings
    depth = search.depth(joint)
    fits = [t.od_m for t in settings.tubes if t.od_m <= depth + FIT_EPS_M]
    deepest = [exc for root, exc in met if fits and root.od_m >= max(fits) - FIT_EPS_M]
    if deepest:
        return max(deepest, key=refusal_rank)

    def own_refusal(root: TubeStock) -> Optional[KitUnavailable]:
        """Ruling B2: a deepest root that carries the bending is refused by its own plain build (insertion,
        socket, stiffness or the step-down): that is the binding cause, not a multiplier of 1 or less."""
        try:
            _build_spar(search, root, layout="plain")
        except KitUnavailable as exc:
            text = f"{exc} (the {tube_size_label(root)} root, which carries the bending at the joint)"
            rebuild = getattr(exc, "with_message", None)  # keep a typed refusal's cause and figures
            return rebuild(text) if rebuild is not None else KitUnavailable(text)
        return None
    return capacity_refusal(joint, depth, search.cases(joint), settings, binding=own_refusal)


def clear_wing_spar_caches() -> None:
    """Empty every memo an EPP wing spar selection reads (review M8): the selections (`epp_wing_spar`), each wing's
    station basis (`_wing_basis`) and flutter panel, and the stiffness check's strip moments and chords
    (`wing_stiffness.clear_strip_memos`); for a cold timing."""
    for memo in (epp_wing_spar, _wing_basis, wing_flutter_panel):
        memo.cache_clear()
    clear_strip_memos()


@lru_cache(maxsize=WING_SPAR_CACHE_SIZE)
def epp_wing_spar(wing: WingSparInputs, settings: FabricationSettings, *, insertion: bool = False,
                  require_flutter: bool = True) -> WingSpar:
    """K-36: the lightest spar (`WingSpar.mass_kg`, members, inserts and sockets; ties to the smaller root OD)
    over every root tube that fits the foam depth to the tip (telescoping down where needed), carries the flight
    bending and torque and the wing gust cases at every member's root (R24/R25), passes R44 (tip deflection <= 5 %
    semi-span at 1 g) and R43 (reversal > 1.15 V_NE) with the tubes alone, has a fuselage socket
    (`tubes.pick_socket`) and, with `insertion` (the kit, at its pod's joint), reaches min_insertion_diameters x OD
    into it (R14). Sizing leaves `insertion` off: its analytic pod's joint is not the kit's, whose pod the kit search
    widens.

    The plain roots first, exactly as before Task 6c; only when none builds (strength, socket or insertion) the
    bonded-insert fallback (`_insert_spar`). Raises `SparTubeError` when that refuses too: the plain refusal (the
    first socket or insertion refusal when only those failed, else `_wing_failure`), then the fallback's, with the
    `bending_multiplier` of a strength refusal. With `require_flutter` a root short of its gated flutter requirement
    is refused too (module docstring); when that leaves no spar, the selection without it is returned, carrying the
    shortfall. Memoised on the frozen inputs (the result is immutable)."""
    if wing.semi_span_m <= wing.joint_y_m + FIT_EPS_M:
        raise SparTubeError(f"the wing's semi-span ({wing.semi_span_m:.3f} m) does not reach past the fuselage "
                            f"joint (y = {wing.joint_y_m:.3f} m)")
    basis = _wing_basis(wing, settings)
    gated = require_flutter and flutter.in_calibrated_range(wing_flutter_panel(wing)[0])
    search = _WingSearch(wing, settings, insertion, basis, _centre_moment_nm(wing, basis.torsion, settings), gated)
    if not gated:  # an advisory panel: the requirement never applies
        return _select_wing_spar(search)
    try:
        return _select_wing_spar(search)
    except SparTubeError:  # the selection without it, with its own refusal if it refuses too
        return _with_best_fix(epp_wing_spar(wing, settings, insertion=insertion, require_flutter=False), search)


def _only_flutter(refusal: KitUnavailable) -> bool:
    """Every root of the roll-up (`tubes.all_refused`: the lead, then `root_causes`) was refused for flutter."""
    causes = (getattr(refusal, "cause", None), *getattr(refusal, "root_causes", ()))
    return all(cause == FlutterShortfall.cause for cause in causes)


def _root_estimate(search: _WingSearch, root: TubeStock) -> Optional[FlutterEstimate]:
    """The flutter estimate of `root`'s plain telescoping spar, or None when it does not step down to the tip."""
    try:
        members = _members(search, root, "plain")
    except KitUnavailable:
        return None
    return _wing_flutter(_checked_plan(members, search.wing), search.wing, search.settings)


def _with_best_fix(spar: WingSpar, search: _WingSearch) -> WingSpar:
    """`spar` (the selection without the flutter requirement) with the best fix the gated selection tried: the
    plain root whose spar reaches the highest flutter speed (no D-box on foam), and every root tried."""
    roots = _roots(_stock(search.settings), search.wing.joint_y_m, search.depth, search.cases, search.settings)
    tried = tuple((root, estimate) for root in roots
                  for estimate in (_root_estimate(search, root),) if estimate is not None)
    root, estimate = max(tried, key=lambda pair: pair[1].flutter_speed_ms,
                         default=(spar.plan.segments[0].tube, spar.stiffness.flutter))
    fix = FlutterFix(root, None, estimate, tuple(r for r, _ in tried))
    return replace(spar, plan=replace(spar.plan, stiffness=replace(spar.stiffness, flutter_best_fix=fix)))


def _select_wing_spar(search: _WingSearch) -> WingSpar:
    """`epp_wing_spar`'s selection on one search: the plain roots, then the bonded-insert fallback."""
    wing, settings = search.wing, search.settings
    roots = _roots(_stock(settings), wing.joint_y_m, search.depth, search.cases, settings)
    reports: list[WingStiffness] = []  # the stiffness of each root that telescoped to the tip, in root order
    refusals: list[KitUnavailable] = []  # socket and insertion refusals of roots that passed the stiffness checks

    def build(root: TubeStock) -> WingSpar:
        return _build_spar(search, root, layout="plain", reports=reports, refusals=refusals)

    try:
        return lightest_buildable(roots, build, search.mass_kg, none_fits=KitUnavailable("no root tube"))
    except KitUnavailable as exc:
        if search.require_flutter and roots and _only_flutter(exc):  # fix round 1, Minor 1: no inserts for flutter
            raise SparTubeError(f"every root falls short of the gated flutter requirement: {exc}") from exc
        plain = str(refusals[0]) if refusals else _wing_failure(roots, reports[-1] if reports else None, search)
    try:
        return _insert_spar(search)
    except KitUnavailable as fallback:
        raise SparTubeError(f"{plain}; with bonded inserts: {fallback}",
                            bending_multiplier=getattr(fallback, "multiplier", None),
                            cause=getattr(fallback, "cause", None), shortfall=getattr(fallback, "shortfall", None),
                            joint_y_m=wing.joint_y_m, mtow_kg=wing.mtow_kg,
                            pod_width_m=wing.pod_width_m) from fallback


def tail_panel_load_n(panel_area_m2: float, v_stall_ms: float, v_loiter_ms: float,
                      settings: FabricationSettings, gust_load_n: float = 0.0,
                      v_cruise_ms: Optional[float] = None) -> float:
    """One tail panel's design load: the larger of R35, q x S_panel x CL_max (`manoeuvre_speed.control_q_pa`:
    the full deflection at V_A bounded by `v_cruise_ms`, or one third of it at V_D), and the panel's gust load
    (`gust_loads.tail_surface_panel_gust_n`; 0.0: R35 alone)."""
    return max(control_q_pa(v_stall_ms, v_loiter_ms, settings, v_cruise_ms) * panel_area_m2 * TAIL_CL_MAX,
               gust_load_n)


@dataclass(frozen=True)
class TailPanelInputs:
    """One tail panel (SI): its design limit load (`tail_panel_load_n`: R35 or its gust load, the larger; elliptic
    over the panel), length from its root line, root chord, taper and the tail airfoil's thickness at the spar
    station / chord; and, for its TN 4197 flutter estimate (Task 10), the surface's name, its panel
    (`tail_flutter_panel`), the cruise speed and the altitude (the service ceiling)."""

    load_n: float
    semi_span_m: float
    root_chord_m: float
    taper_ratio: float
    spar_thickness_ratio: float
    surface: str
    panel: PanelGeometry
    v_cruise_ms: float
    altitude_m: float

    def chord_at(self, s_m: float) -> float:
        return _taper_chord(self.root_chord_m, self.taper_ratio, self.semi_span_m, s_m)


def tail_flutter_panel(semi_span_m: float, root_chord_m: float, taper_ratio: float,
                       airfoil_name: str) -> PanelGeometry:
    """A tail panel as sizing sees it, from its root line to the tip (sizing has no fuselage to start it at; the
    kit's record starts it at its root rib, `structure_checks.tail_panel_geometry`): mid chord at its 50 % station,
    t/c the tail section's (`section_thickness_ratio`)."""
    return PanelGeometry(length_m=semi_span_m,
                         mid_chord_m=_taper_chord(root_chord_m, taper_ratio, semi_span_m, MID_SPAN * semi_span_m),
                         thickness_ratio=section_thickness_ratio(load_airfoil(airfoil_name)), taper_ratio=taper_ratio)


def epp_tail_flutter(segments: Sequence[SparSegment], panel: TailPanelInputs,
                     settings: FabricationSettings) -> FlutterEstimate:
    """TN 4197 on the foam tail panel: GJ is the carbon member at the panel's 50 % station (foam credited with
    none, spec 6.5)."""
    geometry = panel.panel
    mid = panel.semi_span_m - (1.0 - MID_SPAN) * geometry.length_m
    gj = tube_torsional_stiffness_nm2(member_at(segments, mid), settings)
    return estimate_flutter(panel.surface, gj, geometry, panel.v_cruise_ms, panel.altitude_m)


def epp_tail_spar(panel: TailPanelInputs, settings: FabricationSettings, *,
                  require_flutter: bool = True) -> tuple[SparSegment, ...]:
    """The panel's design load with the foam bound: the lightest stock tube or rod (K-35) carrying the panel's
    elliptic root moment that fits the foam at the root and telescopes down to fit it to the tip, each member
    carrying the moment at its root. Where the panel is gated (TN 4197's calibrated range, decided once) and
    `require_flutter`, the lightest such spar whose estimate (`epp_tail_flutter`) reaches 1.22 V_D; when none does,
    the lightest spar (Task 10: the shortfall is reported by the kit's structure checks, never refused)."""
    def cases(s_m: float) -> tuple[LoadCase, ...]:
        return ((elliptic_root_moment_nm(panel.load_n, panel.semi_span_m, s_m), 0.0),)

    depth = foam_depth_at(panel.spar_thickness_ratio, panel.chord_at, settings)
    roots = _roots(_tail_stock(settings), 0.0, depth, cases, settings)
    spars = _telescoping_spars(roots, 0.0, panel.semi_span_m, depth, cases, settings)
    lightest = next(spars, None)
    if lightest is not None:
        if not (require_flutter and flutter.in_calibrated_range(panel.panel)):
            return lightest
        closing = (s for s in itertools.chain((lightest,), spars) if epp_tail_flutter(s, panel, settings).passes)
        return next(closing, lightest)
    moment = cases(0.0)[0][0]
    if not roots:
        raise SparTubeError(f"no stock tube or rod carries the tail panel load ({moment:.1f} N·m) within the "
                            f"{depth(0.0) * MM_PER_M:.1f} mm foam depth at the tail root")
    raise SparTubeError(f"no telescoping stock tail spar steps down to fit the "
                        f"{depth(panel.semi_span_m) * MM_PER_M:.1f} mm foam depth at the tail panel tip")


def epp_tail_search_text(segments: Sequence[SparSegment], panel: TailPanelInputs,
                         settings: FabricationSettings) -> str:
    """What `epp_tail_spar`'s flutter search did for a panel the kit's record finds short (Task 11 fix round 1).
    Sizing decides the gate on its own panel from the axis, which the kit's root-rib panel need not match: no search
    ran when that panel was advisory; when it was gated, either no spar closed it or the kept spar closed it there."""
    geometry = panel.panel
    if not flutter.in_calibrated_range(geometry):
        return (f"no stiffer-spar search ran: sizing judged its panel from the axis advisory (panel AR "
                f"{geometry.aspect_ratio:.2f}, t/c {geometry.thickness_ratio * PERCENT:.1f} %, outside TN 4197's "
                f"calibrated range)")
    estimate = epp_tail_flutter(segments, panel, settings)
    if estimate.passes:
        return (f"the spar choice closed it on sizing's panel from the axis ({flutter_text(estimate)}); the kit's "
                f"panel from its root rib is shorter and falls short")
    return ("the EPP tail spar choice tried every telescoping stock spar that carries its load and fits the foam; "
            f"none closes it on sizing's panel from the axis ({flutter_text(estimate)})")


def tail_spar_mass_kg(segments: Sequence[SparSegment], settings: FabricationSettings) -> float:
    """One tail panel's spar members as cut (`panel_tube_volume_m3` from the panel root)."""
    return panel_tube_volume_m3(segments, segments[0].y_start_m, settings) * settings.carbon_density_kg_m3
