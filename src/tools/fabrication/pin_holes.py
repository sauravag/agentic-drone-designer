"""Anti-rotation pin hole checks (R31, kit-fix Task 7): edge distance, ply net-section tension and the pin boss width.

The pin hole in the wing-box plates (`WM-R` / `WM-L`), in the root doubler (`WR-01`) and in any pin boss must sit at
least PIN_EDGE_DISTANCE_RATIO hole diameters from the part's nearest edge (hole centre to edge, over the hole
diameter; ANC-18 2.9050, `load_case_basis`). The ligament beside the hole must carry the pin load in tension:
F / ((w - d) t) <= PLY_TENSILE_ALLOW_PA / FS, with w - d = 2 e - d (the nearest edge taken on both sides) and t the
part plus its pin boss when the `PinPlan` has one. A pin boss annulus is (e/d - 1/2) d wide round the hole, so a boss
that fits whole meets the edge distance.
"""

from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.load_case_basis import PIN_EDGE_DISTANCE_RATIO, PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.fabrication.tubes import BOSS_THICKNESS_FACTOR, RATIO_EPS, KitUnavailable

PIN_BOSS_WIDTH_M: Final[float] = 0.003  # R31 pin boss annulus: the minimum radial width
HOLE_RADIUS_DIAMETERS: Final[float] = 0.5  # a hole's own edge sits half a diameter from its centre
# Edge distances come from the CAD kernel's point-to-edge distance; a micron (the kit's snapshot precision,
# tests/golden.py KIT_DECIMALS) absorbs its float noise, so a boss sized exactly at e/d passes.
EDGE_DISTANCE_TOL_M: Final[float] = 1e-6
EDGE_DISTANCE_SOURCE: Final[str] = "ANC-18 2.9050"
M_TO_MM: Final[float] = 1e3
PA_TO_MPA: Final[float] = 1e-6


def pin_boss_width_m(rod_m: float) -> float:
    """Radial width of a pin boss annulus round a pin hole `rod_m` across: the clear distance from the hole's edge
    that the sourced e/d asks for, (e/d - 1/2) d, never below PIN_BOSS_WIDTH_M. Callers pass the drilled hole's
    diameter (the d of e/d is the hole diameter, `PIN_EDGE_DISTANCE_RATIO_BASIS`)."""
    return max(PIN_BOSS_WIDTH_M, (PIN_EDGE_DISTANCE_RATIO - HOLE_RADIUS_DIAMETERS) * rod_m)


def pin_stack_thickness_m(sheet_m: float, has_boss: bool) -> float:
    """Ply thickness round the pin: the part's sheet, doubled by a pin boss of the same stock (R31)."""
    return sheet_m * (BOSS_THICKNESS_FACTOR if has_boss else 1.0)


def edge_distance_m(hole: Hole, outline: bd.Face) -> float:
    """Distance from the hole's centre to the nearest edge of `outline` (its outer edge, openings and other holes);
    the hole itself counts as material, so `outline` may be drilled with it or not."""
    material = outline.fuse(circle_face(hole)).clean()
    centre = bd.Vertex(hole.x_m, hole.y_m, 0.0)
    return min(centre.distance_to(edge) for edge in material.edges())


def check_edge_distance(label: str, hole: Hole, edge_m: float) -> None:
    needed = PIN_EDGE_DISTANCE_RATIO * hole.diameter_m
    if edge_m < needed - EDGE_DISTANCE_TOL_M:
        raise KitUnavailable(
            f"{label}: anti-rotation pin hole edge distance {edge_m * M_TO_MM:.1f} mm < {needed * M_TO_MM:.1f} mm "
            f"(e/d {edge_m / hole.diameter_m:.2f} < {PIN_EDGE_DISTANCE_RATIO:g}, {EDGE_DISTANCE_SOURCE})"
        )


def _check_net_section(label: str, hole: Hole, edge_m: float, load_n: float, thickness_m: float,
                       settings: FabricationSettings) -> None:
    stress = load_n / ((2.0 * edge_m - hole.diameter_m) * thickness_m)
    allowable = PLY_TENSILE_ALLOW_PA / settings.safety_factor
    if stress > allowable * (1.0 + RATIO_EPS):
        raise KitUnavailable(
            f"{label}: anti-rotation pin net-section tension {stress * PA_TO_MPA:.1f} MPa > "
            f"{allowable * PA_TO_MPA:.1f} MPa (ply tensile allowable / FS {settings.safety_factor:g})"
        )


def pin_tab_bottom_m(pin: Hole, plate_bottom_m: float, sheet_m: float) -> float:
    """K-40: the wing-box plate's lowest edge under its pin hole. A plate whose bottom edge is nearer the pin than
    PIN_EDGE_DISTANCE_RATIO diameters grows a tab down to that reach plus one sheet below the hole's centre (a pin
    boss's hole, where the oblique pin line crosses the next slab inboard, sits up to one sheet off the plate's: the
    line climbs less than one sheet per sheet across at any dihedral under 45°); otherwise the plate's own bottom."""
    reach = PIN_EDGE_DISTANCE_RATIO * pin.diameter_m
    if pin.y_m - plate_bottom_m >= reach - EDGE_DISTANCE_TOL_M:
        return plate_bottom_m
    return pin.y_m - reach - sheet_m


def pin_tab(pin: Hole, body_x_m: tuple[float, float], plate_bottom_m: float, sheet_m: float, crutch_t_m: float,
            label: str) -> list[bd.Face]:
    """K-40: the tab a wing-box plate grows below its pin hole (`pin_tab_bottom_m`), as wide as that reach either side
    of the hole within the plate body (clear of the formers' slots); empty when the plate needs none. The plate's top
    is the skin rim, so the tab only grows down, inside the fuselage; refused when it would reach the crutch."""
    bottom = pin_tab_bottom_m(pin, plate_bottom_m, sheet_m)
    if bottom >= plate_bottom_m:
        return []
    if bottom <= crutch_t_m / 2.0:
        raise KitUnavailable(f"{label}: the tab the anti-rotation pin hole needs below the plate "
                             f"({(plate_bottom_m - bottom) * M_TO_MM:.1f} mm) would reach down to the crutch")
    half = pin.y_m - bottom
    x0, x1 = max(pin.x_m - half, body_x_m[0]), min(pin.x_m + half, body_x_m[1])
    return [rect_face(x0, bottom, x1, plate_bottom_m)]


def check_pin_hole(label: str, hole: Hole, outline: bd.Face, load_n: float, thickness_m: float,
                   settings: FabricationSettings) -> None:
    """Raises `KitUnavailable` naming part `label` when its pin `hole` sits nearer an edge of `outline` than
    PIN_EDGE_DISTANCE_RATIO diameters, or when the ligament beside it, `thickness_m` thick, overloads in tension under
    the pin's `load_n`."""
    edge = edge_distance_m(hole, outline)
    check_edge_distance(label, hole, edge)
    _check_net_section(label, hole, edge, load_n, thickness_m, settings)
