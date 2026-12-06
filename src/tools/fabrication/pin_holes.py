"""Anti-rotation pin hole checks (R31, kit-fix Task 7): edge distance, net section, tear-out and the pin boss width.

The pin hole in the wing-box plates (`WM-R` / `WM-L`), in the root doubler (`WR-01`) and in any pin boss must sit at
least PIN_EDGE_DISTANCE_RATIO hole diameters from the part's nearest edge (hole centre to edge, over the hole
diameter; ANC-18 2.9050, `load_case_basis`). The ligament beside the hole must carry the pin load in tension:
F / ((w - d) t) <= PLY_TENSILE_ALLOW_PA / FS, with w - d = 2 e - d (the nearest edge taken on both sides) and t the
part plus its pin boss when the `PinPlan` has one; and it must not tear out toward that edge (fix round 1, m5): two
shear planes 2 (e - d/2) t carry F against ANC-18's F_swx over FS. The edge distance is measured on the finished,
fully drilled part: every hole is an edge, and the wiring and lightening holes keep out of `edge_keep_out` (C1). The
wing bolt reacts the pin's couple (K-41), so its hole is checked in bearing and tear-out under the same load (m3). A
pin boss annulus is (e/d - 1/2) d wide round the hole, so a boss that fits whole meets the edge distance.
"""

import math
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.bolt_stock import BoltSize
from src.tools.fabrication.limit_text import limit_texts
from src.tools.fabrication.load_case_basis import (ANC18_BIRCH_FSWX_PSI, NYLON_BOLT_SHEAR_ALLOW_PA, PA66_COND_YIELD_PA,
                                                   PIN_EDGE_DISTANCE_RATIO, PLY_TENSILE_ALLOW_PA, PSI_TO_PA)
from src.tools.fabrication.rib_outline import Hole, rect_face
from src.tools.fabrication.tubes import BOSS_THICKNESS_FACTOR, MIN_WEB_M, RATIO_EPS, KitUnavailable
from src.units import MM_PER_M

PIN_BOSS_WIDTH_M: Final[float] = 0.003  # R31 pin boss annulus: the minimum radial width
HOLE_RADIUS_DIAMETERS: Final[float] = 0.5  # a hole's own edge sits half a diameter from its centre
# Edge distances come from the CAD kernel's point-to-edge distance; a micron (the kit's snapshot precision,
# tests/golden.py KIT_DECIMALS) absorbs its float noise, so a boss sized exactly at e/d passes.
EDGE_DISTANCE_TOL_M: Final[float] = 1e-6
EDGE_DISTANCE_SOURCE: Final[str] = "ANC-18 2.9050"
PA_TO_MPA: Final[float] = 1e-6
MM2_PER_M2: Final[float] = 1e6
SHEAR_PLANES: Final[int] = 2  # a pin tearing out toward an edge shears the ply along both sides of its path
# ANC-18 table 2-13, 3-ply birch, ultimate shear F_swx (load_case_basis ANC18_BIRCH_FSWX_PSI): 12.41 MPa.
PLY_TEAR_OUT_ALLOW_PA: Final[float] = ANC18_BIRCH_FSWX_PSI * PSI_TO_PA


def pin_boss_width_m(rod_m: float) -> float:
    """Radial width of a pin boss annulus round a pin hole `rod_m` across: the clear distance from the hole's edge
    that the sourced e/d asks for, (e/d - 1/2) d, never below PIN_BOSS_WIDTH_M. Callers pass the drilled hole's
    diameter (the d of e/d is the hole diameter, `PIN_EDGE_DISTANCE_RATIO_BASIS`)."""
    return max(PIN_BOSS_WIDTH_M, (PIN_EDGE_DISTANCE_RATIO - HOLE_RADIUS_DIAMETERS) * rod_m)


def pin_stack_thickness_m(sheet_m: float, has_boss: bool) -> float:
    """Ply thickness round the pin: the part's sheet, doubled by a pin boss of the same stock (R31)."""
    return sheet_m * (BOSS_THICKNESS_FACTOR if has_boss else 1.0)


def _is_own_arc(edge: bd.Edge, hole: Hole) -> bool:
    """`edge` is (part of) the hole's own circle: an arc on its centre and radius."""
    if edge.geom_type != bd.GeomType.CIRCLE:
        return False
    centre = edge.arc_center
    return (math.hypot(centre.X - hole.x_m, centre.Y - hole.y_m) < EDGE_DISTANCE_TOL_M
            and abs(edge.radius - hole.diameter_m / 2.0) < EDGE_DISTANCE_TOL_M)


def edge_distance_m(hole: Hole, outline: bd.Face) -> float:
    """Distance from the hole's centre to the nearest edge of `outline` (its outer edge, openings and other holes);
    the hole itself counts as material, so `outline` may be drilled with it or not: its own arcs are skipped (K-46: no
    boolean, as this runs tens of thousands of times in a pod search)."""
    centre = bd.Vertex(hole.x_m, hole.y_m, 0.0)
    wires = [w for w in (outline.outer_wire(), *outline.inner_wires())
             if not all(_is_own_arc(edge, hole) for edge in w.edges())]  # one kernel call per wire, not per edge
    return min(centre.distance_to(wire) for wire in wires)


def edge_keep_out(hole: Hole) -> Hole:
    """C1: the circle round a pin or wing bolt hole that the rib's wiring and lightening holes keep MIN_WEB_M clear
    of, so their edges stay PIN_EDGE_DISTANCE_RATIO hole diameters from its centre (radius e/d x d - MIN_WEB_M, never
    below the hole's)."""
    radius = max(hole.diameter_m / 2.0, PIN_EDGE_DISTANCE_RATIO * hole.diameter_m - MIN_WEB_M)
    return Hole(hole.x_m, hole.y_m, 2.0 * radius)


def check_edge_distance(label: str, hole: Hole, edge_m: float, what: str = "anti-rotation pin hole") -> None:
    needed = PIN_EDGE_DISTANCE_RATIO * hole.diameter_m
    if edge_m < needed - EDGE_DISTANCE_TOL_M:
        edge, limit = limit_texts(edge_m * MM_PER_M, needed * MM_PER_M, 1, 1)
        ratio, ratio_limit = limit_texts(edge_m / hole.diameter_m, PIN_EDGE_DISTANCE_RATIO, 2, 1)
        raise KitUnavailable(
            f"{label}: {what} edge distance {edge} mm < {limit} mm "
            f"(e/d {ratio} < {ratio_limit}, {EDGE_DISTANCE_SOURCE})"
        )


def _check_net_section(label: str, hole: Hole, edge_m: float, load_n: float, thickness_m: float,
                       settings: FabricationSettings) -> None:
    stress = load_n / ((2.0 * edge_m - hole.diameter_m) * thickness_m)
    allowable = PLY_TENSILE_ALLOW_PA / settings.safety_factor
    if stress > allowable * (1.0 + RATIO_EPS):
        shown, limit = limit_texts(stress * PA_TO_MPA, allowable * PA_TO_MPA, 1, 1)
        raise KitUnavailable(
            f"{label}: anti-rotation pin net-section tension {shown} MPa > "
            f"{limit} MPa (ply tensile allowable / FS {settings.safety_factor:g})"
        )


def _check_tear_out(label: str, what: str, hole: Hole, edge_m: float, load_n: float, thickness_m: float,
                    settings: FabricationSettings) -> None:
    stress = load_n / (SHEAR_PLANES * (edge_m - hole.diameter_m / 2.0) * thickness_m)
    allowable = PLY_TEAR_OUT_ALLOW_PA / settings.safety_factor
    if stress > allowable * (1.0 + RATIO_EPS):
        shown, limit = limit_texts(stress * PA_TO_MPA, allowable * PA_TO_MPA, 1, 1)
        raise KitUnavailable(
            f"{label}: {what} tear-out shear {shown} MPa > {limit} MPa (ANC-18 "
            f"ply shear allowable / FS {settings.safety_factor:g})"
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
            label: str, what: str = "anti-rotation pin hole") -> list[bd.Face]:
    """K-40: the tab a wing-box plate grows below its pin hole (`pin_tab_bottom_m`), as wide as that reach either side
    of the hole within the plate body (clear of the formers' slots); empty when the plate needs none. The plate's top
    is the skin rim, so the tab only grows down, inside the fuselage; refused when it would reach the crutch."""
    bottom = pin_tab_bottom_m(pin, plate_bottom_m, sheet_m)
    if bottom >= plate_bottom_m:
        return []
    if bottom <= crutch_t_m / 2.0:
        raise KitUnavailable(f"{label}: the tab the {what} needs below the plate "
                             f"({(plate_bottom_m - bottom) * MM_PER_M:.1f} mm) would reach down to the crutch")
    half = pin.y_m - bottom
    x0, x1 = max(pin.x_m - half, body_x_m[0]), min(pin.x_m + half, body_x_m[1])
    return [rect_face(x0, bottom, x1, plate_bottom_m)]


def hole_tab_bottom_m(pin: Hole, bolt: Hole, plate_bottom_m: float, sheet_m: float) -> float:
    """K-45: the plate's lowest edge with the tabs both the pin and the wing bolt hole need (`pin_tab_bottom_m`)."""
    return min(pin_tab_bottom_m(hole, plate_bottom_m, sheet_m) for hole in (pin, bolt))


def hole_tabs(pin: Hole, bolt: Hole, body_x_m: tuple[float, float], plate_bottom_m: float, sheet_m: float,
              crutch_t_m: float, label: str) -> list[bd.Face]:
    """K-45: the tabs a wing-box plate grows below its pin and its wing bolt hole (`pin_tab`), each only if needed;
    the plate may grow only down, inside the fuselage, never to the crutch."""
    return [*pin_tab(pin, body_x_m, plate_bottom_m, sheet_m, crutch_t_m, label),
            *pin_tab(bolt, body_x_m, plate_bottom_m, sheet_m, crutch_t_m, label, "wing bolt hole")]


def check_pin_hole(label: str, hole: Hole, outline: bd.Face, load_n: float, thickness_m: float,
                   settings: FabricationSettings) -> None:
    """Raises `KitUnavailable` naming part `label` when its pin `hole` sits nearer an edge of `outline` (its finished,
    drilled outline: holes are edges) than PIN_EDGE_DISTANCE_RATIO diameters, or when the ligament beside it,
    `thickness_m` thick, overloads in tension or tears out under the pin's `load_n`."""
    edge = edge_distance_m(hole, outline)
    check_edge_distance(label, hole, edge)
    _check_net_section(label, hole, edge, load_n, thickness_m, settings)
    _check_tear_out(label, "anti-rotation pin", hole, edge, load_n, thickness_m, settings)


def check_bolt_hole(label: str, hole: Hole, outline: bd.Face, load_n: float, thickness_m: float,
                    settings: FabricationSettings) -> None:
    """m3/K-45: the wing bolt reacts the pin's couple (K-41), so its hole in part `label` meets the sourced edge
    distance on the finished `outline` like the pin's, carries `load_n` in bearing, F / (d t) <= ply_bearing_allow_pa
    / FS, and must not tear out toward the nearest edge."""
    edge = edge_distance_m(hole, outline)
    check_edge_distance(label, hole, edge, "wing bolt hole")
    bearing = load_n / (hole.diameter_m * thickness_m)
    allowable = settings.ply_bearing_allow_pa / settings.safety_factor
    if bearing > allowable * (1.0 + RATIO_EPS):
        shown, limit = limit_texts(bearing * PA_TO_MPA, allowable * PA_TO_MPA, 1, 1)
        raise KitUnavailable(f"{label}: wing bolt hole bearing {shown} MPa > "
                             f"{limit} MPa under the pin's couple load ({load_n:.0f} N)")
    _check_tear_out(label, "wing bolt hole", hole, edge, load_n, thickness_m, settings)


def check_bolt_shear(label: str, size: BoltSize, load_n: float, settings: FabricationSettings) -> None:
    """K-47: the nylon wing bolt itself, one shear plane at the plate/doubler interface, carries the pin's couple
    `load_n` on its thread root area: F / A_root <= NYLON_BOLT_SHEAR_ALLOW_PA (PA66 at 50 % RH) / FS. Raises
    `KitUnavailable` naming part `label` (the station search then tries the next station, then the next size)."""
    shear, allowable = bolt_shear_pa(size, load_n), bolt_shear_allow_pa(settings)
    if shear > allowable * (1.0 + RATIO_EPS):
        shown, limit = limit_texts(shear * PA_TO_MPA, allowable * PA_TO_MPA, 1, 1)
        raise KitUnavailable(
            f"{label}: {size.name} nylon wing bolt shear {shown} MPa on its thread root "
            f"({size.thread_root_area_m2 * MM2_PER_M2:.2f} mm²) > {limit} MPa "
            f"({bolt_shear_basis(settings)}) under the pin's couple load ({load_n:.0f} N)")


def bolt_shear_pa(size: BoltSize, load_n: float) -> float:
    """K-47: the bolt's shear stress, `load_n` over its thread root area (one shear plane)."""
    return load_n / size.thread_root_area_m2


def bolt_shear_allow_pa(settings: FabricationSettings) -> float:
    """K-47: the nylon bolt's shear allowable, NYLON_BOLT_SHEAR_ALLOW_PA / FS."""
    return NYLON_BOLT_SHEAR_ALLOW_PA / settings.safety_factor


def bolt_shear_basis(settings: FabricationSettings) -> str:
    """The allowable's derivation, as the refusal and the build sheet quote it."""
    return f"PA66 at 50 % RH: yield {PA66_COND_YIELD_PA * PA_TO_MPA:.0f} MPa / √3 / FS {settings.safety_factor:g}"
