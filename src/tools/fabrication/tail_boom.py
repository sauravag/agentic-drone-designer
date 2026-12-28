"""The tail-panel load that the tail-boom check (R26) and the tail spars use, and the tail-boom check.

Moved out of `tubes` (Task 6 of the gust-flutter plan: tubes.py was at the 800-line limit). All values SI.

A tail panel's load is the larger of (Task 7 of the gust-flutter plan):
- R35: q_A S CL_max with no extra n_limit factor (CL_max at V_A is already the ceiling of tail lift), or one third of
  CL_max at V_D, the larger (CS-VLA 423(c)(iii)/(iv); `manoeuvre_speed.tail_manoeuvre_q_pa`, fix round 1 of 13k);
- its gust load: the CS-VLA 425 (horizontal, downwash factor 1) / 443 (lateral) increment of the wing gust cases at
  V_C and V_Cmax (`gust_loads`; the design's gust rating when it has one), a V-tail panel on its panel-normal
  components (|cos G| of the vertical gust, |sin G| of the lateral). No trim balancing load is available, so the
  increment stands alone (`load_case_basis.GUST_METHOD_BASIS`).

Limitations:
- CS-VLA 443's K_gt comes from a yaw radius of gyration estimated from the booked masses on the layout
  (`yaw_inertia`, an estimate: the CAD inertia comes after the kit); its upper bound when no breakdown was booked.
"""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.fabrication.tubes import (
    RATIO_EPS, KitUnavailable, LoadCase, design_gust_cases, tube_ratio,
)
from src.tools.fabrication.manoeuvre_speed import tail_manoeuvre_q_pa
from src.tools.fabrication.yaw_inertia import yaw_gyration
from src.tools.structures.gust_loads import panel_count, tail_surface_panel_gust_n
from src.units import G0

SIDE_LOAD_EPS: Final[float] = 1e-9  # |sin G| below this: a flat tail panel, no side load
TAIL_CL_MAX: Final[float] = 1.0  # tail surface (NACA 0010, low Re, finite span) maximum lift coefficient


def tail_surface_load_n(sizing: SizingOutput, area_m2: float, settings: FabricationSettings) -> float:
    """R35: the most a tail surface of `area_m2` can lift, q S CL_max (q at V_A, R30, or one third of CL_max at V_D:
    `tail_manoeuvre_q_pa`), with no n_limit factor; the safety factor applies through the allowable. The gust is
    `tail_panel_gust_load_n`'s."""
    return (tail_manoeuvre_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, settings, sizing.v_cruise_ms) * area_m2
            * TAIL_CL_MAX)


@dataclass(frozen=True)
class BoomTipMass:
    """A mass carried at the tail boom's end (a boom-end pusher's motor and propeller): kg, and its CG station x."""

    mass_kg: float
    x_m: float


def tail_panel_count(surface: PlacedTailSurface) -> int:
    """Panels of a tail surface (`gust_loads.panel_count`): two for a mirrored one, one for a fin."""
    return panel_count(surface.planform.is_symmetric)


def r35_panel_load_n(sizing: SizingOutput, surface: PlacedTailSurface, settings: FabricationSettings) -> float:
    """R35 load of one panel, normal to its plane: q_max S_panel CL_max."""
    return tail_surface_load_n(sizing, surface.planform.area_m2 / tail_panel_count(surface), settings)


def tail_panel_gust_load_n(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface) -> float:
    """One panel's gust load normal to its plane, the larger over the wing gust cases (`design_gust_cases`: V_C and
    V_Cmax at the design's gust rating, if any): CS-VLA 425 on |cos G| U, 443 on |sin G| U with K_gt from the yaw
    radius of gyration of the booked masses on `layout` (`yaw_inertia`; the upper bound without a breakdown). 0.0 for
    a record without a cruise speed."""
    plan = surface.planform
    span = plan.semi_span_m * tail_panel_count(surface)  # tip to tip when mirrored, the fin's height otherwise
    return tail_surface_panel_gust_n(design_gust_cases(sizing), surface.dihedral_deg, plan.area_m2, span,
                                     plan.is_symmetric, yaw_gyration(sizing, layout, surface))


def tail_panel_load_n(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                      settings: FabricationSettings) -> float:
    """One panel's design load normal to its plane: the larger of R35 and its gust load."""
    return max(r35_panel_load_n(sizing, surface, settings), tail_panel_gust_load_n(sizing, layout, surface))


def _side_lever_m(surface: PlacedTailSurface, boom_z_m: float) -> float:
    """Distance from the boom axis to the line of a panel's lift (normal to the panel, through its MAC station): the
    panel rises from (0, z_root) along its dihedral; a fin's lever is its MAC height above the axis."""
    plan, gamma = surface.planform, math.radians(surface.dihedral_deg)
    return abs(plan.y_mac_m + (plan.z_root_m - boom_z_m) * math.sin(gamma))


def _tail_lift(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
               boom_z_m: float) -> tuple[float, float, float]:
    """(up or down, sideways, twist about the boom) of all the tail panels (`tail_boom_loads`)."""
    pitch = side = torque = 0.0
    for surface in layout.tail_surfaces:
        load = tail_panel_count(surface) * tail_panel_load_n(sizing, layout, surface, settings)
        gamma = math.radians(surface.dihedral_deg)
        pitch += load * abs(math.cos(gamma))
        side += load * abs(math.sin(gamma))
        if not math.isclose(math.sin(gamma), 0.0, abs_tol=SIDE_LOAD_EPS):
            torque += load * _side_lever_m(surface, boom_z_m)
    return pitch, side, torque


def tail_boom_push_n(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                     tip_mass: Optional[BoomTipMass] = None) -> float:
    """What `tail_boom_loads` pushes across the boom with: the tail's lift and a boom-end `tip_mass` at n_limit g, the
    same way round; 0 when the tail sits on the fuselage."""
    boom = layout.tail_boom
    if boom is None:
        return 0.0
    pitch, side, _ = _tail_lift(sizing, layout, settings, boom.z_m)
    return math.hypot(pitch, side) + (0.0 if tip_mass is None else tip_mass.mass_kg * G0 * settings.n_limit)


def tail_boom_loads(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> LoadCase:
    """(moment, torque) on the tail boom (R26): each tail panel lifts its design load L normal to its plane
    (`tail_panel_load_n`: the larger of R35 and its gust load). Its components L |cos G| (pitch) and L |sin G| (side)
    are summed over the panels, and their resultant bends the boom over the arm from its root (where the cone first
    holds it, conservative) to the tails' aerodynamic centre; a boom-end `tip_mass` adds its weight at n_limit g over
    its own arm. Every panel that takes a side load (sin G != 0: a fin, a V-tail panel) twists the boom by its full lift
    at its lift line's distance from the boom axis, the antisymmetric (yaw) case, conservatively at full L
    (`_side_lever_m`; a fin: L times its MAC height); a flat horizontal tail loads symmetrically and does not twist it.
    (0, 0) when the tail sits on the fuselage."""
    boom = layout.tail_boom
    if boom is None:
        return 0.0, 0.0
    pitch, side, torque = _tail_lift(sizing, layout, settings, boom.z_m)
    arm = max(t.planform.x_ac_m for t in layout.tail_surfaces) - boom.x_start_m
    moment = math.hypot(pitch, side) * max(arm, 0.0)
    if tip_mass is not None:
        moment += tip_mass.mass_kg * G0 * settings.n_limit * max(tip_mass.x_m - boom.x_start_m, 0.0)
    return moment, torque


def tail_boom_ratio(tube: TubeStock, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> float:
    return tube_ratio(tube, (tail_boom_loads(sizing, layout, settings, tip_mass),), settings)


def tail_boom_check(tube: TubeStock, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass] = None) -> None:
    """Raises KitUnavailable when the stock tail boom (R13: the largest tube within the layout diameter) fails the
    tail loads' (and any boom-end motor's) bending + torsion interaction."""
    ratio = tail_boom_ratio(tube, sizing, layout, settings, tip_mass)
    if ratio > 1.0 + RATIO_EPS:
        moment, torque = tail_boom_loads(sizing, layout, settings, tip_mass)
        motor = "" if tip_mass is None else f" and the {tip_mass.mass_kg * 1e3:.0f} g boom-end motor"
        raise KitUnavailable(
            f"tail boom {tube.od_m * 1e3:.0f}x{tube.id_m * 1e3:.0f} mm is too weak for the tail loads{motor} "
            f"({moment:.0f} N·m bending, {torque:.0f} N·m torsion; interaction {ratio:.2f} > 1)"
        )
