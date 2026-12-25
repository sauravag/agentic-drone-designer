"""Holes on a surface's chordwise lines, shared by the wing and tail ribs (moved out of `wing_parts`, unchanged).

A rod on a surface's `fraction` line (its spar, the pin, the wing bolt) runs straight along the span, because chord and
dihedral height are linear in span; each rib it crosses gets the R19 oblique hole where the line meets the rib's slab
mid-plane. The line lies on the base section's camber line, which the blended root keeps (`aero_cad.root_blend`).
"""

import math
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import SurfacePlanform
from src.tools.fabrication.rib_outline import Hole, camber_point, keeps_web, oblique_diameter_m
from src.tools.fabrication.tubes import MIN_WEB_M, KitUnavailable

LEAD_HOLE_M: Final[float] = 0.004  # in a rib, for the three thin wires of a servo (26 AWG) without their plug


def line_lean(surface: SurfacePlanform, airfoil: AirfoilShape, fraction: float) -> float:
    """Off-normal travel per unit span (fin: per unit height) of the surface's line at `fraction` chord on the
    camber line; the line is straight because chord and dihedral height are linear in span."""
    span = surface.semi_span_m
    (x0, v0), (x1, v1) = (camber_point(airfoil, surface.chord_at(s), fraction) for s in (0.0, span))
    rise = surface.z_at(span) - surface.z_at(0.0) if surface.is_symmetric else 0.0
    back = surface.x_le_at(span) - surface.x_le_at(0.0)
    return math.hypot(x1 - x0 + back, v1 - v0 + rise) / span


def oblique_hole(surface: SurfacePlanform, airfoil: AirfoilShape, fraction: float, station_m: float, mid_m: float,
                 rod_od_m: float, thickness_m: float, settings: FabricationSettings,
                 clearance_m: Optional[float] = None) -> Hole:
    """R19: rib-local hole for a rod on the surface's `fraction` line through a rib at `station_m` whose slab
    mid-plane is at `mid_m`: centred where the line crosses the mid-plane, OD/cos + t tan + clearance across (the
    settings' fit clearance unless `clearance_m` is given, e.g. 0 for a bolt's own clearance hole)."""
    dx, dv = camber_point(airfoil, surface.chord_at(mid_m), fraction)
    dx += surface.x_le_at(mid_m) - surface.x_le_at(station_m)  # the rib is placed at its station's leading edge
    if surface.is_symmetric:  # the rib is placed at its station's dihedral height
        dv += surface.z_at(mid_m) - surface.z_at(station_m)
    lean = line_lean(surface, airfoil, fraction)
    clearance = settings.fit_clearance_m if clearance_m is None else clearance_m
    return Hole(dx, dv, oblique_diameter_m(rod_od_m, thickness_m, lean) + clearance)


def checked_hole(profile: bd.Face, hole: Hole, others: Sequence[Hole], label: str) -> Hole:
    if not keeps_web(profile, hole, others):
        raise KitUnavailable(
            f"no room for a {hole.diameter_m * 1e3:.1f} mm hole with a {MIN_WEB_M * 1e3:.0f} mm web in rib {label}"
        )
    return hole


def placed_hole(
    profile: bd.Face, airfoil: AirfoilShape, chord: float, fractions: Sequence[float], diameter_m: float,
    others: Sequence[Hole], label: str,
) -> Hole:
    """First camber-line station in `fractions` where the hole keeps the minimum web."""
    for fraction in fractions:
        hole = Hole(*camber_point(airfoil, chord, fraction), diameter_m)
        if keeps_web(profile, hole, others):
            return hole
    raise KitUnavailable(
        f"no room for a {diameter_m * 1e3:.1f} mm hole with a {MIN_WEB_M * 1e3:.0f} mm web in rib {label}"
    )
