"""Gust and flutter assessment of the built wing and tails (report only: no gate reads it yet).

- Wing gust: the two CS-VLA 341 cases (`gust_loads.wing_gust_cases`).
- Tail gust: each surface's panel takes the larger of its CS-VLA 425/443 gust increment over both cases and its R35
  load. No trim balancing load exists when the kit is planned, so the increment stands alone (NO_BALANCING_NOTE).
- Flutter: NACA TN 4197 on each surface's exposed panel, GJ at the panel's 50 % station from its built structure. The
  wing's GJ is the stiffness check's (spar member plus the balsa D-box when fitted). A tail's GJ is its carbon member
  only: ribs, film and foam are credited with none (TAIL_TORSION_NOTE), as `foam_assumptions` treats foam.

Material properties are the fabrication settings' (`carbon_shear_modulus_pa`, `balsa_shear_modulus_pa`), the same
figures the R43-R45 stiffness checks use.
"""

import re
from typing import Final, Mapping, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.schemas.structure import FlutterRecord, GustLoadRecord, StructureChecks, TailGustRecord
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout, PlacedTailSurface, SurfacePlanform
from src.tools.fabrication.tubes import (
    FIT_EPS_M, SparPlan, SparSegment, tail_panel_count, tail_panel_load_n, tube_torsional_stiffness_nm2,
)
from src.tools.fabrication.wing_parts import panel_planform, panel_start_m
from src.tools.fabrication.wing_stiffness import torsional_stiffness_nm2_at
from src.tools.structures.flutter import FlutterEstimate, PanelGeometry, estimate_flutter
from src.tools.structures.gust_loads import (
    WingGustCase, panel_gust_load_n, tail_lift_slope_per_rad, wing_gust_basis, wing_gust_cases,
)

__all__ = [
    "NACA_FOUR_DIGIT_BASIS", "NO_BALANCING_NOTE", "TAIL_TORSION_NOTE", "WING_SURFACE", "flutter_record",
    "member_at", "section_thickness_ratio", "structure_checks", "tail_flutter", "tail_gust_records",
    "tail_members_from_tubes", "tail_panel_geometry", "wing_flutter", "wing_panel_geometry",
]

NO_BALANCING_NOTE: Final[str] = (
    "No trim balancing tail load is available when the kit is planned: each tail takes the gust increment alone "
    "(CS-VLA 425/443) or its R35 load, whichever is larger.")
TAIL_TORSION_NOTE: Final[str] = (
    "Tail flutter stiffness is an estimate: GJ is the tail's carbon spar alone at the panel's mid-span; the ribs, "
    "film covering and any foam are credited with no torsional stiffness (conservative).")
NACA_FOUR_DIGIT_BASIS: Final[str] = (
    "NACA Report 460 (Jacobs, Ward & Pinkerton, 1933): a NACA four-digit section's last two digits are its maximum "
    "thickness in percent of chord. The defining thickness polynomial itself peaks about 0.03 % of t above it, so the "
    "measured coordinates read e.g. 10.003 % for a NACA 0010; TN 4197's range is checked on the designated value.")
WING_SURFACE: Final[str] = "wing"
MID_SPAN: Final[float] = 0.5  # TN 4197: chord and GJ at the panel's 50 % station
PERCENT: Final[float] = 100.0
_NACA_FOUR_DIGIT = re.compile(r"naca\s*(\d)(\d)(\d{2})", re.IGNORECASE)


def section_thickness_ratio(airfoil: AirfoilShape) -> float:
    """t/c for TN 4197: a NACA four-digit section's designated thickness (NACA_FOUR_DIGIT_BASIS), else the measured
    maximum thickness of the coordinates."""
    match = _NACA_FOUR_DIGIT.fullmatch(airfoil.name.strip())
    return int(match.group(3)) / PERCENT if match else airfoil.thickness_ratio


def _panel(plan: SurfacePlanform, start_m: float, airfoil: AirfoilShape) -> tuple[PanelGeometry, float]:
    """The exposed panel from `start_m` to the tip of `plan`, and its 50 % station."""
    length = plan.semi_span_m - start_m
    mid = start_m + MID_SPAN * length
    panel = PanelGeometry(length_m=length, mid_chord_m=plan.chord_at(mid),
                          thickness_ratio=section_thickness_ratio(airfoil),
                          taper_ratio=plan.tip_chord_m / plan.chord_at(start_m))
    return panel, mid


def wing_panel_geometry(layout: AircraftLayout, airfoil: AirfoilShape, joint_y_m: float) -> PanelGeometry:
    """The wing's exposed panel from the spar joint to the tip; taper is tip / joint chord."""
    return _panel(layout.wing, joint_y_m, airfoil)[0]


def tail_panel_geometry(layout: AircraftLayout, surface: PlacedTailSurface, tail_airfoil: AirfoilShape,
                        settings: FabricationSettings) -> PanelGeometry:
    """One tail panel in its own frame (`panel_planform`), from its root rib (`panel_start_m`) to the tip."""
    return _panel(panel_planform(surface), panel_start_m(layout, surface, settings), tail_airfoil)[0]


def member_at(segments: Sequence[SparSegment], s_m: float) -> TubeStock:
    """The member at station s (the inboard one on a step); ValueError when no segment holds it."""
    for segment in segments:
        if segment.y_start_m - FIT_EPS_M <= s_m <= segment.y_end_m + FIT_EPS_M:
            return segment.tube
    raise ValueError(f"no spar member at s = {s_m:.4f} m")


def wing_flutter(spar: SparPlan, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings,
                 v_cruise_ms: float, altitude_m: float) -> FlutterEstimate:
    """TN 4197 on the wing panel, GJ at its 50 % station with the spar's D-box when it has one."""
    panel, mid = _panel(layout.wing, spar.joint_y_m, airfoil)
    gj = torsional_stiffness_nm2_at(spar, airfoil, spar.dbox_thickness_m, layout.wing.chord_at, mid, settings)
    return estimate_flutter(WING_SURFACE, gj, panel, v_cruise_ms, altitude_m)


def tail_flutter(layout: AircraftLayout, surface: PlacedTailSurface, members: Sequence[SparSegment],
                 tail_airfoil: AirfoilShape, settings: FabricationSettings, v_cruise_ms: float,
                 altitude_m: float) -> FlutterEstimate:
    """TN 4197 on one tail panel; GJ is the carbon member at the 50 % station only (TAIL_TORSION_NOTE)."""
    panel, mid = _panel(panel_planform(surface), panel_start_m(layout, surface, settings), tail_airfoil)
    gj = tube_torsional_stiffness_nm2(member_at(members, mid), settings)
    return estimate_flutter(surface.name, gj, panel, v_cruise_ms, altitude_m)


def tail_members_from_tubes(layout: AircraftLayout, tubes: Mapping[str, TubeStock],
                            settings: FabricationSettings) -> dict[str, tuple[SparSegment, ...]]:
    """A built-up tail's one stock tube per surface, as a single segment from its root rib to the tip."""
    return {t.name: (SparSegment(tubes[t.name], panel_start_m(layout, t, settings), panel_planform(t).semi_span_m),)
            for t in layout.tail_surfaces}


def _tail_gust_record(sizing: SizingOutput, surface: PlacedTailSurface, cases: Sequence[WingGustCase],
                      settings: FabricationSettings) -> TailGustRecord:
    plan = surface.planform
    is_fin = not plan.is_symmetric
    span = plan.semi_span_m if is_fin else 2.0 * plan.semi_span_m
    slope = tail_lift_slope_per_rad(span, plan.area_m2, is_fin)
    panel_area = plan.area_m2 / tail_panel_count(surface)
    gust = max(panel_gust_load_n(case, surface.dihedral_deg, panel_area, slope) for case in cases)
    r35 = tail_panel_load_n(sizing, surface, settings)
    return TailGustRecord(surface=surface.name, gust_panel_load_n=gust, r35_panel_load_n=r35,
                          governing="gust" if gust > r35 else "r35", balancing_load_included=False)


def tail_gust_records(sizing: SizingOutput, layout: AircraftLayout,
                      settings: FabricationSettings) -> tuple[TailGustRecord, ...]:
    """Per tail surface: the larger panel gust load over both wing gust cases against its R35 load."""
    cases = wing_gust_cases(wing_gust_basis(sizing))
    return tuple(_tail_gust_record(sizing, t, cases, settings) for t in layout.tail_surfaces)


def flutter_record(estimate: FlutterEstimate) -> FlutterRecord:
    return FlutterRecord(surface=estimate.surface, flutter_speed_ms=estimate.flutter_speed_ms,
                         required_ms=estimate.required_ms, gated=estimate.gated,
                         panel_aspect_ratio=estimate.panel.aspect_ratio,
                         thickness_ratio=estimate.panel.thickness_ratio, passed=estimate.passes)


def _gust_record(case: WingGustCase) -> GustLoadRecord:
    return GustLoadRecord(case=case.label, speed_ms=case.speed_ms, gust_ms=case.gust_ms,
                          load_factor=case.load_factor, alleviation=case.alleviation)


def structure_checks(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                     tail_members: Mapping[str, Sequence[SparSegment]], settings: FabricationSettings,
                     altitude_m: float) -> StructureChecks:
    """The built airframe's wing gust cases, tail gust loads and flutter estimates (the wing, then each tail) at
    `altitude_m`. ValueError when the sizing record carries no cruise speed."""
    basis = wing_gust_basis(sizing)
    tail_airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    wing = wing_flutter(spar, layout, airfoil, settings, basis.v_cruise_ms, altitude_m)
    tails = tuple(tail_flutter(layout, t, tail_members[t.name], tail_airfoil, settings, basis.v_cruise_ms,
                               altitude_m) for t in layout.tail_surfaces)
    return StructureChecks(
        altitude_m=altitude_m,
        wing_gust=tuple(_gust_record(case) for case in wing_gust_cases(basis)),
        tail_gust=tail_gust_records(sizing, layout, settings),
        flutter=tuple(flutter_record(e) for e in (wing, *tails)),
        notes=(NO_BALANCING_NOTE, TAIL_TORSION_NOTE),
    )
