"""Gust and flutter assessment of the built wing and tails (the wing spar choice uses `wing_flutter`, Task 9).

- Wing gust: the two CS-VLA 341 cases (`gust_loads.wing_gust_cases`).
- Tail gust: each surface's panel takes the larger of its CS-VLA 425/443 gust increment over both cases and its R35
  load. No trim balancing load exists when the kit is planned, so the increment stands alone (NO_BALANCING_NOTE).
- Flutter: NACA TN 4197 on each surface's exposed panel, GJ at the panel's 50 % station from its built structure. The
  wing's GJ is the stiffness check's (spar member plus the balsa D-box when fitted). A tail's GJ is its carbon member
  only: ribs, film and foam are credited with none (TAIL_TORSION_NOTE), as `foam_assumptions` treats foam. A tail
  spar ends at the last rib that carries its hole (the kit's own rule, `first_rib_without_hole`) or where the depth
  stops admitting it; when that is inboard of the 50 % station, no GJ is credited and the surface is recorded as a
  failure, gated where its panel is in TN 4197's range (conservative: an unassessed tail never passes the gate).

Material properties are the fabrication settings' (`carbon_shear_modulus_pa`, `balsa_shear_modulus_pa`), the same
figures the R43-R45 stiffness checks use.
"""

from typing import Callable, Final, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.schemas.structure import FlutterRecord, GustLoadRecord, StructureChecks, TailGustRecord
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout, PlacedTailSurface, SurfacePlanform
from src.tools.fabrication.tail_boom import r35_panel_load_n, tail_panel_count
from src.tools.fabrication.tubes import FIT_EPS_M, SparPlan, SparSegment, member_at, tube_torsional_stiffness_nm2
from src.tools.fabrication.tail_parts import (first_rib_without_hole, panel_planform, panel_start_m,
                                              tail_spar_depth_end_m)
from src.tools.fabrication.wing_parts import panel_rib_stations
from src.tools.fabrication.wing_stiffness import fix_text, torsional_stiffness_nm2_at
from src.tools.fabrication.yaw_inertia import yaw_gyration
from src.tools.structures import flutter
from src.tools.structures.flutter import (
    MID_SPAN, NACA_FOUR_DIGIT_BASIS, WING_SURFACE, FlutterEstimate, PanelGeometry, estimate_flutter,
    required_flutter_speed_ms, section_thickness_ratio,
)
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.gust_loads import WingGustCase, tail_surface_panel_gust_n, wing_gust_basis, wing_gust_cases

__all__ = [
    "NACA_FOUR_DIGIT_BASIS", "NO_BALANCING_NOTE", "TAIL_TORSION_NOTE", "WING_SURFACE", "SparEndsInboard",
    "flutter_altitude_m", "flutter_record", "member_at", "section_thickness_ratio", "structure_checks", "tail_flutter",
    "tail_flutter_accept", "tail_gust_records", "tail_members_from_tubes", "tail_panel_geometry", "tail_spar_end_m",
    "tail_tube_flutter", "wing_flutter", "wing_panel_geometry",
]

NO_BALANCING_NOTE: Final[str] = (
    "No trim balancing tail load is available when the kit is planned: each tail takes the gust increment alone "
    "(CS-VLA 425/443) or its R35 load, whichever is larger.")
TailFixTried = Callable[[str], Optional[str]]  # a tail's name -> what its spar choice tried for flutter
TAIL_TORSION_NOTE: Final[str] = (
    "Tail flutter stiffness is an estimate: GJ is the tail's carbon spar alone at the panel's mid-span; the ribs, "
    "film covering and any foam are credited with no torsional stiffness (conservative).")


def flutter_altitude_m(sizing: SizingOutput) -> float:
    """The altitude of the TN 4197 estimates (spec, builder-check decisions: "the requirement's ceiling, or the
    existing default when none is declared"): the service ceiling the design was sized for, else the requirement's
    default ceiling for a record that predates it (`default_service_ceiling_m`)."""
    return sizing.service_ceiling_m if sizing.service_ceiling_m is not None else default_service_ceiling_m()


def _panel(plan: SurfacePlanform, start_m: float, airfoil: AirfoilShape,
           section_of: Optional[Callable[[float], AirfoilShape]] = None) -> tuple[PanelGeometry, float]:
    """The exposed panel from `start_m` to the tip of `plan`, and its 50 % station; its t/c is the section's there
    (`section_of`, the wing's blended root; None: `airfoil` along the whole panel)."""
    length = plan.semi_span_m - start_m
    mid = start_m + MID_SPAN * length
    section = airfoil if section_of is None else section_of(mid)
    panel = PanelGeometry(length_m=length, mid_chord_m=plan.chord_at(mid),
                          thickness_ratio=section_thickness_ratio(section),
                          taper_ratio=plan.tip_chord_m / plan.chord_at(start_m))
    return panel, mid


def wing_panel_geometry(layout: AircraftLayout, airfoil: AirfoilShape, joint_y_m: float) -> PanelGeometry:
    """The wing's exposed panel from the spar joint to the tip; taper is tip / joint chord; t/c is the layout's
    section at the panel's 50 % station (the blended root, `AircraftLayout.wing_section_at`)."""
    return _wing_panel(layout, airfoil, joint_y_m)[0]


def _wing_panel(layout: AircraftLayout, airfoil: AirfoilShape, joint_y_m: float) -> tuple[PanelGeometry, float]:
    return _panel(layout.wing, joint_y_m, airfoil, lambda y_m: layout.wing_section_at(airfoil, y_m))


def tail_panel_geometry(layout: AircraftLayout, surface: PlacedTailSurface, tail_airfoil: AirfoilShape,
                        settings: FabricationSettings) -> PanelGeometry:
    """One tail panel in its own frame (`panel_planform`), from its root rib (`panel_start_m`) to the tip."""
    return _panel(panel_planform(surface), panel_start_m(layout, surface, settings), tail_airfoil)[0]


class SparEndsInboard(ValueError):
    """A tail spar that stops inboard of its panel's 50 % station: TN 4197 has no GJ to credit there."""

    def __init__(self, spar_end_m: float, mid_m: float) -> None:
        super().__init__(f"spar ends at s = {spar_end_m:.3f} m, inboard of the 50 % station (s = {mid_m:.3f} m): "
                         f"no torsional stiffness credited")
        self.spar_end_m = spar_end_m
        self.mid_m = mid_m


def tail_spar_end_m(surface: SurfacePlanform, start_m: float, tube: TubeStock, airfoil: AirfoilShape,
                    settings: FabricationSettings) -> float:
    """Where a built-up tail spar ends, by the kit's rules: where the depth stops admitting it, and no farther than
    the last rib that carries its hole (the stub the kit runs past that rib into the bay is not credited)."""
    end = tail_spar_depth_end_m(surface, start_m, tube, airfoil, settings)
    blocked = first_rib_without_hole(surface, start_m, airfoil, tube, settings)
    if blocked is None:
        return end
    last_held = max((s for s in panel_rib_stations(start_m, surface.semi_span_m) if s < blocked), default=start_m)
    return min(end, last_held)


def wing_flutter(spar: SparPlan, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings,
                 v_cruise_ms: float, altitude_m: float) -> FlutterEstimate:
    """TN 4197 on the wing panel, GJ at its 50 % station with the spar's D-box when it has one (its D-cell on the
    section there)."""
    panel, mid = _wing_panel(layout, airfoil, spar.joint_y_m)
    gj = torsional_stiffness_nm2_at(spar, layout.wing_section_at(airfoil, mid), spar.dbox_thickness_m,
                                    layout.wing.chord_at, mid, settings)
    return estimate_flutter(WING_SURFACE, gj, panel, v_cruise_ms, altitude_m)


def tail_flutter(layout: AircraftLayout, surface: PlacedTailSurface, members: Sequence[SparSegment],
                 tail_airfoil: AirfoilShape, settings: FabricationSettings, v_cruise_ms: float,
                 altitude_m: float) -> FlutterEstimate:
    """TN 4197 on one tail panel; GJ is the carbon member at the 50 % station only (TAIL_TORSION_NOTE).
    SparEndsInboard when the members stop inboard of that station."""
    panel, mid = _panel(panel_planform(surface), panel_start_m(layout, surface, settings), tail_airfoil)
    spar_end = max(segment.y_end_m for segment in members)
    if mid > spar_end + FIT_EPS_M:
        raise SparEndsInboard(spar_end, mid)
    gj = tube_torsional_stiffness_nm2(member_at(members, mid), settings)
    return estimate_flutter(surface.name, gj, panel, v_cruise_ms, altitude_m)


def tail_flutter_accept(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                        tail_airfoil: AirfoilShape, settings: FabricationSettings) -> Callable[[TubeStock], bool]:
    """Task 10: which stock tubes close `surface`'s flutter requirement, for the tail spar choice
    (`tail_spars.tail_spar_tubes`). Gating is decided once, on the panel: outside TN 4197's calibrated range every tube
    is accepted (advisory). Inside it, a tube is accepted when its estimate (`tail_flutter`, the member as the kit runs
    it, `tail_spar_end_m`) reaches 1.22 V_D; a tube that ends inboard of the 50 % station gets no credit and is not."""
    if not flutter.in_calibrated_range(tail_panel_geometry(layout, surface, tail_airfoil, settings)):
        return lambda _tube: True
    v_cruise_ms, altitude_m = wing_gust_basis(sizing).v_cruise_ms, flutter_altitude_m(sizing)

    def accept(tube: TubeStock) -> bool:
        estimate = _tube_flutter(layout, surface, tube, tail_airfoil, settings, v_cruise_ms, altitude_m)
        return estimate is not None and estimate.passes
    return accept


def tail_tube_flutter(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface, tube: TubeStock,
                      tail_airfoil: AirfoilShape, settings: FabricationSettings) -> Optional[FlutterEstimate]:
    """`tube`'s TN 4197 estimate on `surface` as the kit runs it (`tail_spar_end_m`); None when it ends inboard of
    the 50 % station (no GJ to credit)."""
    return _tube_flutter(layout, surface, tube, tail_airfoil, settings, wing_gust_basis(sizing).v_cruise_ms,
                         flutter_altitude_m(sizing))


def _tube_flutter(layout: AircraftLayout, surface: PlacedTailSurface, tube: TubeStock, tail_airfoil: AirfoilShape,
                  settings: FabricationSettings, v_cruise_ms: float, altitude_m: float) -> Optional[FlutterEstimate]:
    member = _tail_member(layout, surface, tube, tail_airfoil, settings)
    try:
        return tail_flutter(layout, surface, (member,), tail_airfoil, settings, v_cruise_ms, altitude_m)
    except SparEndsInboard:
        return None


def _tail_member(layout: AircraftLayout, surface: PlacedTailSurface, tube: TubeStock, tail_airfoil: AirfoilShape,
                 settings: FabricationSettings) -> SparSegment:
    start = panel_start_m(layout, surface, settings)
    return SparSegment(tube, start, tail_spar_end_m(panel_planform(surface), start, tube, tail_airfoil, settings))


def tail_members_from_tubes(layout: AircraftLayout, tubes: Mapping[str, TubeStock], tail_airfoil: AirfoilShape,
                            settings: FabricationSettings) -> dict[str, tuple[SparSegment, ...]]:
    """A built-up tail's one stock tube per surface, as a single segment from its root rib to where it ends
    (`tail_spar_end_m`)."""
    return {t.name: (_tail_member(layout, t, tubes[t.name], tail_airfoil, settings),) for t in layout.tail_surfaces}


def _tail_gust_record(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                      cases: Sequence[WingGustCase], settings: FabricationSettings) -> TailGustRecord:
    plan = surface.planform
    gust = tail_surface_panel_gust_n(cases, surface.dihedral_deg, plan.area_m2,
                                     plan.semi_span_m * tail_panel_count(surface), plan.is_symmetric,
                                     yaw_gyration(sizing, layout, surface))
    r35 = r35_panel_load_n(sizing, surface, settings)  # the R35 load alone, not the governing one
    return TailGustRecord(surface=surface.name, gust_panel_load_n=gust, r35_panel_load_n=r35,
                          governing="gust" if gust > r35 else "r35", balancing_load_included=False)


def tail_gust_records(sizing: SizingOutput, layout: AircraftLayout,
                      settings: FabricationSettings) -> tuple[TailGustRecord, ...]:
    """Per tail surface: the larger panel gust load over both wing gust cases against its R35 load."""
    return _tail_gust_records(sizing, layout, wing_gust_cases(wing_gust_basis(sizing)), settings)


def _tail_gust_records(sizing: SizingOutput, layout: AircraftLayout, cases: Sequence[WingGustCase],
                       settings: FabricationSettings) -> tuple[TailGustRecord, ...]:
    return tuple(_tail_gust_record(sizing, layout, t, cases, settings) for t in layout.tail_surfaces)


def flutter_record(estimate: FlutterEstimate, fix_tried: Optional[str] = None) -> FlutterRecord:
    return FlutterRecord(surface=estimate.surface, flutter_speed_ms=estimate.flutter_speed_ms,
                         required_ms=estimate.required_ms, gated=estimate.gated,
                         panel_aspect_ratio=estimate.panel.aspect_ratio,
                         thickness_ratio=estimate.panel.thickness_ratio, passed=estimate.passes, fix_tried=fix_tried)


def _wing_fix_tried(spar: SparPlan) -> Optional[str]:
    """The best fix the spar choice tried on a gated wing no fix closed (`WingStiffness.flutter_best_fix`), for the
    critic's flutter gate (Task 11); None when none was needed."""
    best = spar.stiffness.flutter_best_fix if spar.stiffness is not None else None
    return fix_text(best) if best is not None else None


def _unassessed_record(surface: str, panel: PanelGeometry, required_ms: float, reason: str) -> FlutterRecord:
    """A surface with no GJ to credit: recorded as a failure (conservative), with the reason; gated only where its
    panel is inside TN 4197's calibrated range (an advisory panel never reaches the flutter gate)."""
    return FlutterRecord(surface=surface, flutter_speed_ms=0.0, required_ms=required_ms,
                         gated=flutter.in_calibrated_range(panel),
                         panel_aspect_ratio=panel.aspect_ratio, thickness_ratio=panel.thickness_ratio, passed=False,
                         note=reason)


def _tail_flutter_record(layout: AircraftLayout, surface: PlacedTailSurface, members: Sequence[SparSegment],
                         tail_airfoil: AirfoilShape, settings: FabricationSettings, v_cruise_ms: float,
                         altitude_m: float, fix_tried: Optional[TailFixTried]) -> FlutterRecord:
    """The tail's record; a gated estimate left short asks its spar choice what it tried (`fix_tried`, called only
    then). An unassessed tail carries its reason in `note` and no search."""
    try:
        estimate = tail_flutter(layout, surface, members, tail_airfoil, settings, v_cruise_ms, altitude_m)
    except SparEndsInboard as exc:
        return _unassessed_record(surface.name, tail_panel_geometry(layout, surface, tail_airfoil, settings),
                                  required_flutter_speed_ms(v_cruise_ms, altitude_m), str(exc))
    short = estimate.gated and not estimate.passes
    return flutter_record(estimate, fix_tried(surface.name) if short and fix_tried is not None else None)


def _gust_record(case: WingGustCase) -> GustLoadRecord:
    return GustLoadRecord(case=case.label, speed_ms=case.speed_ms, gust_ms=case.gust_ms,
                          load_factor=case.load_factor, alleviation=case.alleviation,
                          pratt_load_factor=case.pratt_load_factor, cl_needed=case.cl_needed, cl_max=case.cl_max,
                          down_load_factor=case.down_load_factor, cl_min=case.cl_min)


def structure_checks(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                     tail_members: Mapping[str, Sequence[SparSegment]], settings: FabricationSettings,
                     altitude_m: float, *, tail_fix_tried: Optional[TailFixTried] = None) -> StructureChecks:
    """The built airframe's wing gust cases, tail gust loads and flutter estimates (the wing, then each tail) at
    `altitude_m`. A gated wing left short carries the best fix its spar choice tried; a gated tail left short carries
    what `tail_fix_tried` (its spar choice: `tail_spars.tail_flutter_tried`, `epp_kit.epp_tail_flutter_tried`) says
    it tried. ValueError when the sizing record carries no cruise speed."""
    basis = wing_gust_basis(sizing)
    cases = wing_gust_cases(basis)
    tail_airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    wing = flutter_record(wing_flutter(spar, layout, airfoil, settings, basis.v_cruise_ms, altitude_m),
                          _wing_fix_tried(spar))
    tails = tuple(_tail_flutter_record(layout, t, tail_members[t.name], tail_airfoil, settings, basis.v_cruise_ms,
                                       altitude_m, tail_fix_tried) for t in layout.tail_surfaces)
    return StructureChecks(
        altitude_m=altitude_m,
        wing_gust=tuple(_gust_record(case) for case in cases),
        tail_gust=_tail_gust_records(sizing, layout, cases, settings),
        flutter=(wing, *tails),
        notes=(NO_BALANCING_NOTE, TAIL_TORSION_NOTE),
    )
