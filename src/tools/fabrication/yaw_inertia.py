"""The yaw radius of gyration CS-VLA 443 needs (K in mu_gt), estimated when the kit is planned (Task 7 of the
gust-flutter plan, fix round 1, ruling I1).

AN ESTIMATE built from the masses sizing booked (`SizingOutput.empty_mass_breakdown` and the MTOW), placed on the
layout. It introduces no figure: each item sits where the layout puts it, spread by a stated rule (the CAD inertia
exists only after the kit is planned):
- wing: a uniform strip across its projected span (2 x semi-span x cos dihedral) at its aerodynamic centre;
- tail: split over the tail surfaces by planform area, each a uniform strip across its projected span at its
  aerodynamic centre (a fin, standing on the axis, has none);
- tail boom: split equally over the tail booms, each a uniform rod along its length at its own y;
- VTOL system: split equally over the lift booms, each a uniform rod along its length at its own y;
- cruise propulsion: a point mass at the propeller station;
- every other item and the rest of the MTOW (fuselage, avionics, systems, wiring, payload, battery, fuel, and a VTOL
  system with no lift booms): a uniform rod along the fuselage (0 to its length). Their stations come from the CAD
  packing, which runs after the kit is planned.
K = sqrt(I_zz / M) about the estimate's own CG, I_zz = sum m ((Lx^2 + Ly^2) / 12 + dx^2 + dy^2) over the pieces; l_t
is the x distance from that CG to the surface's aerodynamic centre. With no booked breakdown (a record that predates
it) there is no estimate: CS-VLA 443's K_gt then takes its upper bound (`gust_loads.vertical_gust_alleviation`).
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Optional

from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, Boom, PlacedTailSurface
from src.tools.structures.gust_loads import YawGyration

__all__ = ["MassPiece", "mass_pieces", "wing_shares", "yaw_gyration"]

WING_ITEM: Final[str] = "wing"
TAIL_ITEM: Final[str] = "tail"
TAIL_BOOM_ITEM: Final[str] = "tail_boom"
VTOL_ITEM: Final[str] = "vtol_system"
PROPULSION_ITEM: Final[str] = "cruise_propulsion"
_STRIP_DIVISOR: Final[float] = 12.0  # a uniform strip's own moment of inertia: m L^2 / 12


@dataclass(frozen=True)
class MassPiece:
    """A mass (kg) centred at (x, y) and spread uniformly over `length_x_m` along x and `length_y_m` along y. `on_wing`:
    the wing itself, or what hangs on it."""

    mass_kg: float
    x_m: float
    y_m: float = 0.0
    length_x_m: float = 0.0
    length_y_m: float = 0.0
    on_wing: bool = False


def _projected_span_m(surface: PlacedTailSurface) -> float:
    plan = surface.planform
    if surface.is_vertical or not plan.is_symmetric:
        return 0.0
    return 2.0 * plan.semi_span_m * abs(math.cos(math.radians(plan.dihedral_deg)))


def _rods(mass_kg: float, booms: tuple[Boom, ...], on_wing: bool) -> list[MassPiece]:
    share = mass_kg / len(booms)
    return [MassPiece(share, b.x_start_m + b.length_m / 2.0, b.y_m, length_x_m=b.length_m, on_wing=on_wing)
            for b in booms]


def _tail_pieces(mass_kg: float, layout: AircraftLayout) -> list[MassPiece]:
    area = math.fsum(t.planform.area_m2 for t in layout.tail_surfaces)
    return [MassPiece(mass_kg * t.planform.area_m2 / area, t.planform.x_ac_m, length_y_m=_projected_span_m(t))
            for t in layout.tail_surfaces]


def mass_pieces(sizing: SizingOutput, layout: AircraftLayout) -> list[MassPiece]:
    """The booked masses placed on the layout by the module's rule; they sum to the MTOW."""
    items = sizing.empty_mass_breakdown
    wing = layout.wing
    span = 2.0 * wing.semi_span_m * abs(math.cos(math.radians(wing.dihedral_deg)))
    pieces = [MassPiece(items.get(WING_ITEM, 0.0), wing.x_ac_m, length_y_m=span, on_wing=True)]
    placed = items.get(WING_ITEM, 0.0)
    if layout.tail_surfaces:
        pieces += _tail_pieces(items.get(TAIL_ITEM, 0.0), layout)
        placed += items.get(TAIL_ITEM, 0.0)
    for key, booms in ((TAIL_BOOM_ITEM, layout.tail_booms), (VTOL_ITEM, layout.vtol_booms)):
        if booms and items.get(key, 0.0) > 0.0:
            pieces += _rods(items[key], booms, on_wing=key == VTOL_ITEM)
            placed += items[key]
    propulsion = items.get(PROPULSION_ITEM, 0.0)
    pieces.append(MassPiece(propulsion, layout.propeller.x_m, layout.propeller.y_m))
    placed += propulsion
    pod = max(sizing.mtow_kg - placed, 0.0)  # every other item and the payload, battery and fuel
    pieces.append(MassPiece(pod, layout.fuselage_length_m / 2.0, length_x_m=layout.fuselage_length_m))
    return pieces


def _centre_and_inertia(pieces: list[MassPiece]) -> tuple[float, float, tuple[float, ...]]:
    """(total mass, CG station, each piece's yaw inertia about the CG)."""
    mass = math.fsum(p.mass_kg for p in pieces)
    x_cg = math.fsum(p.mass_kg * p.x_m for p in pieces) / mass
    y_cg = math.fsum(p.mass_kg * p.y_m for p in pieces) / mass
    return mass, x_cg, tuple(p.mass_kg * ((p.length_x_m**2 + p.length_y_m**2) / _STRIP_DIVISOR
                                          + (p.x_m - x_cg) ** 2 + (p.y_m - y_cg) ** 2) for p in pieces)


def wing_shares(sizing: SizingOutput, layout: AircraftLayout) -> tuple[float, float]:
    """The wing's share of the aircraft's mass and of its yaw inertia, lift booms and all; (1, 1), all of it, with no
    booked mass breakdown."""
    if not sizing.empty_mass_breakdown:
        return 1.0, 1.0
    pieces = mass_pieces(sizing, layout)
    mass, _, inertias = _centre_and_inertia(pieces)
    return (math.fsum(p.mass_kg for p in pieces if p.on_wing) / mass,
            math.fsum(i for p, i in zip(pieces, inertias) if p.on_wing) / math.fsum(inertias))


def pitch_radius_m(sizing: SizingOutput, layout: AircraftLayout) -> Optional[float]:
    """The radius of gyration in pitch, estimated from the same pieces: where they lie along the pod, and for what the
    estimate does not know, their heights, half the pod's height. None with no booked mass breakdown."""
    if not sizing.empty_mass_breakdown:
        return None
    flat = [replace(piece, y_m=0.0, length_y_m=0.0) for piece in mass_pieces(sizing, layout)]
    mass, _, inertias = _centre_and_inertia(flat)
    return math.hypot(math.sqrt(math.fsum(inertias) / mass), 0.5 * layout.pod.height_m)


def yaw_gyration(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface) -> Optional[YawGyration]:
    """M, the yaw radius of gyration K and the arm l_t to `surface` (module docstring), or None with no booked mass
    breakdown."""
    if not sizing.empty_mass_breakdown:
        return None
    mass, x_cg, inertias = _centre_and_inertia(mass_pieces(sizing, layout))
    return YawGyration(mass_kg=mass, radius_m=math.sqrt(math.fsum(inertias) / mass),
                       arm_m=abs(surface.planform.x_ac_m - x_cg))
