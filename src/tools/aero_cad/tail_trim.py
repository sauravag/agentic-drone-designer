"""How far a tail has to be turned nose-down on its boom for the aircraft to cruise with its controls straight (SI).

The flight model takes it for granted (`flight_model._coefficients`: "tail incidence set so the cruise point trims with
zero elevator"), and the kit has to be built to it. This is the balance behind that rule, about the centre of gravity:
the wing's lift, its section's own nose-down moment, the pod, and the tail in the wing's downwash. The tail's share has
the flight model's own efficiency. OpenVSP draws the tail level with the wing, so this turn is not in its geometry."""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.stability import ReferenceGeometry, cruise_lift_coefficient, fuselage_cm_alpha_per_rad
from src.tools.sizing.aero_model import (air_properties, airfoil_cm0, airfoil_zero_lift_deg, helmbold_lift_slope,
                                         reynolds_number)
from src.tools.sizing.layouts import static_margin_band

TAIL_EFFICIENCY: Final[float] = 0.9  # `flight_model.TAIL_EFFICIENCY`; a test holds the two together
PASSES: Final[int] = 30  # the wing gives up what little the tail lifts
TRIM_BASIS: Final[str] = (
    "wing and tail by Helmbold's lift slope, the section's zero-lift angle and moment by NeuralFoil at the cruise "
    "Reynolds number, the downwash of an elliptic wing far behind it, 2 CL / (pi AR), the pod by the kit's own "
    "fuselage term, the balance point the design's target margin ahead of the neutral point, that one with a tail "
    "without losses, as OpenVSP has it for the packer. OpenVSP itself asks for "
    "1.7 degrees a panel on g1_vtail and 2.0 on g1 (2026-12-24, upright tails, stations 0.44 and 0.385)")


@dataclass(frozen=True)
class TailTrim:
    """In level cruise: the wing's chord against the air, the whole tail's turn nose-down against that chord, and how
    much of the aircraft's lift the tail then carries (less than nothing: it pushes down)."""

    wing_deg: float
    nose_down_deg: float
    tail_share: float

    def panel_deg(self, dihedral_deg: float) -> float:
        """The same turn for one panel about its own spar."""
        return self.nose_down_deg * math.cos(math.radians(dihedral_deg))


def lifting_tail(layout: AircraftLayout) -> Optional[PlacedTailSurface]:
    """The surface that balances the aircraft: a horizontal tail or a V-tail."""
    return next((t for t in layout.tail_surfaces if t.planform.is_symmetric), None)


def tail_trim(sizing: SizingOutput, layout: AircraftLayout) -> Optional[TailTrim]:
    """None without such a tail, or for a record without a cruise speed."""
    tail, speed = lifting_tail(layout), sizing.v_cruise_ms
    if tail is None or speed is None:
        return None
    wing, plan = layout.wing, tail.planform
    area, chord, ratio = sizing.wing_area_m2, wing.mac_m, sizing.aspect_ratio
    rho, mu = air_properties(0.0)
    reynolds = reynolds_number(rho, speed, chord, mu)
    lift = cruise_lift_coefficient(sizing.mtow_kg, rho, speed, area)
    wing_slope = helmbold_lift_slope(ratio)
    tail_slope = helmbold_lift_slope((2.0 * plan.semi_span_m) ** 2 / plan.area_m2)
    # lift coefficient on the wing's area, for a radian of the whole tail; a V's panels feel and give the cosine of it
    share = TAIL_EFFICIENCY * plan.area_m2 / area * tail_slope * math.cos(math.radians(plan.dihedral_deg)) ** 2
    downwash = 2.0 / (math.pi * ratio)  # radians for each unit of the wing's lift coefficient
    pod = fuselage_cm_alpha_per_rad(layout, ReferenceGeometry(area, chord, 2.0 * wing.semi_span_m, wing.x_ac_m))
    arm = (plan.x_ac_m - wing.x_ac_m) / chord
    steady = share / TAIL_EFFICIENCY * (1.0 - downwash * wing_slope)
    neutral = (steady * arm - pod) / (wing_slope + steady)
    balance = neutral - static_margin_band(sizing.airframe_layout).target
    zero, moment = math.radians(airfoil_zero_lift_deg(sizing.airfoil, reynolds)), airfoil_cm0(sizing.airfoil, reynolds)
    on_tail = angle = on_wing = 0.0
    for _ in range(PASSES):
        on_wing = lift - on_tail
        angle = zero + on_wing / wing_slope
        on_tail = (on_wing * balance + moment + pod * angle) / (arm - balance)
    turn = angle - downwash * on_wing - on_tail / share
    return TailTrim(math.degrees(angle), math.degrees(turn), on_tail / lift)


def wing_stall_deg(sizing: SizingOutput) -> float:
    """The wing's angle to the air when it stalls: from no lift up to the design's greatest lift coefficient."""
    rho, mu = air_properties(0.0)
    zero = airfoil_zero_lift_deg(sizing.airfoil, reynolds_number(rho, sizing.v_stall_ms, sizing.mean_chord_m, mu))
    return zero + math.degrees(sizing.cl_max / helmbold_lift_slope(sizing.aspect_ratio))
