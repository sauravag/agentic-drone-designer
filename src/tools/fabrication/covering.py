"""What the kit is covered with (moved out of `build_kit`; frame convention: see `kit.py`): film over the wing and the
tails, the pod's skin, and the balsa D-box on the wing's leading edge."""

import functools
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface, SurfacePlanform
from src.tools.fabrication.kit import CoverSurface, Vec3
from src.tools.fabrication.skin import pod_skin
from src.tools.fabrication.tubes import SparPlan
from src.tools.fabrication.tail_parts import panel_point, panel_start_m, tail_panels
from src.tools.fabrication.wing_parts import spar_member_at
from src.tools.fabrication.wing_stiffness import dbox_material_m2, dbox_web_x_m

LE_FRACTION: Final[float] = 0.0
TE_FRACTION: Final[float] = 1.0


def _planform_face(surface: SurfacePlanform, side: float, start_m: float, fore: float = LE_FRACTION,
                   aft: float = TE_FRACTION) -> bd.Face:
    """One wing panel's exposed planform between the chord fractions `fore` and `aft`, from span station `start_m`
    to the tip, in its dihedral plane."""
    def at(s: float, fraction: float) -> Vec3:
        return surface.x_le_root_m + fraction * surface.chord_at(s), side * s, surface.z_at(s)
    span = surface.semi_span_m
    corners = [at(start_m, fore), at(start_m, aft), at(span, aft), at(span, fore)]
    return bd.Face(bd.Wire.make_polygon(corners, close=True))


def _panel_face(surface: PlacedTailSurface, side: float, start_m: float) -> bd.Face:
    """One tail panel's exposed planform from `start_m` (its panel station) to the tip, in the panel's plane."""
    plan = surface.planform

    def at(s: float, fraction: float) -> Vec3:
        return panel_point(surface, side, s, plan.x_le_root_m + fraction * plan.chord_at(s), 0.0)
    span = plan.semi_span_m
    corners = [at(start_m, LE_FRACTION), at(start_m, TE_FRACTION), at(span, TE_FRACTION), at(span, LE_FRACTION)]
    return bd.Face(bd.Wire.make_polygon(corners, close=True))


def _film(label: str, faces: bd.Compound) -> CoverSurface:
    """Film over both faces of an exposed planform (M3: none inside the fuselage or over the boom)."""
    return CoverSurface(label, "film", faces, 2.0 * faces.area)  # film on both faces


def _tail_film(layout: AircraftLayout, surface: PlacedTailSurface, settings: FabricationSettings) -> CoverSurface:
    start = panel_start_m(layout, surface, settings)
    faces = bd.Compound([_panel_face(surface, side, start) for side, _ in tail_panels(surface)])
    return _film(f"film_{surface.name}", faces)


def fuselage_cover(layout: AircraftLayout) -> CoverSurface:
    """The pod's skin (`skin.pod_skin`, lateral area only)."""
    shell = pod_skin(layout.pod)
    return CoverSurface("fuselage_cover", "fuselage", shell, shell.area)


def _dbox(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
          ) -> CoverSurface:
    """The leading-edge D-box (R45): the planform strip from the leading edge back to the web, on both panels."""
    wing, root = layout.wing, spar.joint_y_m
    chord = wing.chord_at(root)
    web_fraction = dbox_web_x_m(chord, spar_member_at(spar, root).od_m, settings) / chord
    faces = bd.Compound([_planform_face(wing, side, root, LE_FRACTION, web_fraction) for side in (1.0, -1.0)])
    area_m2 = dbox_material_m2(spar, airfoil, wing.semi_span_m, wing.chord_at, settings,
                               section_of=functools.partial(layout.wing_section_at, airfoil))
    return CoverSurface("dbox_wing", "dbox", faces, area_m2)


def kit_covering(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
              ) -> tuple[CoverSurface, ...]:
    """Film over the exposed wing (from the skin joint) and each tail surface (from its panels' root station: the
    tail root, R20, the fin start, or the V-tail root block), the fuselage cover, and the balsa D-box when the spar
    has one."""
    wing = bd.Compound([_planform_face(layout.wing, side, spar.joint_y_m) for side in (1.0, -1.0)])
    covering = (_film("film_wing", wing), *(_tail_film(layout, t, settings) for t in layout.tail_surfaces),
                fuselage_cover(layout))
    return (*covering, _dbox(layout, airfoil, spar, settings)) if spar.dbox else covering
