"""What a blunt nose holds that is not cut from the kit's sheets (SI, aircraft frame): the foam cowl, the spinner, the
leg's spring, blocks and steering, and the tube of a pitot that stands ahead of the pod. Each has its mass and its
place, so that they count in the balance. They are booked with the fuselage (`kit_mass`, `as_built.ledger`). The
steering servo and the motor's speed controller are placed parts (`aero_cad.nose_gear.nose_fittings`)."""

import math
from typing import Final, Optional, Sequence

from src.tools.aero_cad import nose_gear
from src.tools.aero_cad.components import COWL_FRONT_M
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import BLOCK_WIDTH_M, CRUISE_ESC_NAME, CRUISE_MOTOR_NAME, SERVO_NAME, NoseLeg
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.kit import BoughtPart
from src.tools.fabrication.nose_leg_strength import SPRING_COIL_M, LegSpring

COWL_KG_M3: Final[float] = 30.0
COWL_BASIS: Final[str] = "stand-in: soft foam of 30 kg/m3, solid but for what stands in it, 5 mm of air round the motor"
SPINNER_M: Final[float] = 0.040
SPINNER_KG: Final[float] = 0.009
SPINNER_BASIS: Final[str] = "stand-in: a hollow plastic spinner 40 mm across and 40 mm long, 9 g; no maker's figure"
NYLON_KG_M3: Final[float] = 1150.0  # stand-in, a textbook figure
STEERING_KG: Final[float] = 0.008  # stand-in: arm, clamp with its pin, rod, two clevises
TUBE_KG: Final[float] = 0.003  # stand-in: a thin tube through the cowl
RING_M: Final[float] = 0.005  # the air round the motor
SLICES: Final[int] = 60


def _cowl(layout: AircraftLayout, components: Sequence[PlacedComponent], leg: Optional[NoseLeg]) -> BoughtPart:
    """The foam between the pod's outline and the firewall's front, less what stands in it."""
    pod, long = layout.pod, layout.pod.nose_length_m
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    has_motor = motor is not None and not layout.propeller.is_pusher
    front = next((x for x in (k / 1000.0 * long for k in range(1001))
                  if pod.section_at(x).half_height_m >= COWL_FRONT_M), long) if has_motor else 0.0
    step, volume, moment = (long - front) / SLICES, 0.0, 0.0
    bore_m2 = math.pi * (0.5 * motor.size_m[1] + RING_M) ** 2 if motor is not None and has_motor else 0.0
    for k in range(SLICES):
        x = front + (k + 0.5) * step
        area = max(pod.section_at(x).area_m2 - bore_m2, 0.0)
        volume, moment = volume + area * step, moment + area * step * x
    held = [c for c in components if c.name in (CRUISE_ESC_NAME, SERVO_NAME)]
    gone = sum(math.prod(c.size_m) for c in held) + (0.0 if leg is None else BLOCK_WIDTH_M * 2.0 * (
        leg.front_m - leg.x_m) * (leg.top_m - leg.foot_m))
    left = max(volume - gone, 0.3 * volume)
    size = (long - front, pod.width_m, pod.height_m)
    return BoughtPart("nose cowl", COWL_KG_M3 * left, (moment / volume, 0.0, 0.0), size,
                      f"soft foam of about {COWL_KG_M3:.0f} kg/m³ for the cowl, {left * 1e3:.2f} litres")


def _leg_parts(leg: NoseLeg, spring: LegSpring, wire_m: float) -> list[BoughtPart]:
    deep = 2.0 * (leg.front_m - leg.x_m)
    high = nose_gear.LOWER_BLOCK_M + nose_gear.UPPER_BLOCK_M
    middle = 0.5 * sum(leg.bearings_z_m)
    return [
        BoughtPart("nose leg spring", spring.mass_kg, (leg.x_m, 0.0, leg.foot_m - 0.5 * spring.free_m),
                   (SPRING_COIL_M, SPRING_COIL_M, spring.free_m),
                   f"1 compression spring of music wire (ASTM A228) for the nose leg: wire {spring.wire_m * 1e3:.1f} "
                   f"mm, {SPRING_COIL_M * 1e3:.0f} mm from wire middle to wire middle, {spring.turns:.1f} turns that "
                   f"give, ends closed, {spring.free_m * 1e3:.0f} mm long, {spring.rate_n_m / 1e3:.1f} N/mm, "
                   f"{leg.travel_m * 1e3:.0f} mm of travel"),
        BoughtPart("nose leg blocks", NYLON_KG_M3 * deep * BLOCK_WIDTH_M * high, (leg.x_m, 0.0, middle),
                   (deep, BLOCK_WIDTH_M, leg.bearing_m),
                   f"nylon for two blocks {BLOCK_WIDTH_M * 1e3:.0f} × {deep * 1e3:.0f} mm, "
                   f"{nose_gear.LOWER_BLOCK_M * 1e3:.0f} and {nose_gear.UPPER_BLOCK_M * 1e3:.0f} mm high, drilled for "
                   f"{wire_m * 1e3:.0f} mm wire"),
        BoughtPart("nose steering", STEERING_KG, (leg.x_m - 0.006, 0.020, leg.foot_m + 0.008), (0.012, 0.040, 0.010),
                   "1 steering set for the nose leg: a 12 mm arm, a clamp with a 40 mm long 2 mm pin, a 2 mm rod with "
                   "two clevises"),
        BoughtPart(SERVO_NAME.replace("_", " "), 0.0, (leg.x_m, 0.0350, 0.0), nose_gear.SERVO_SIZE_M,
                   "1 micro servo for the nose leg, 23 × 12.2 × 27 mm, 1.6 kg cm or more, 9 g"),
        BoughtPart("nose wheel", 0.0, (leg.x_m, 0.0, leg.axle_z_m), (0.040, 0.015, 0.040),
                   f"1 nose wheel 40 mm and {wire_m * 1e3:.0f} mm music wire (ASTM A228) for its leg, "
                   f"{(leg.top_m - leg.travel_m - leg.axle_z_m) * 1e3:.0f} mm and the axle's bend"),
    ]


def extras(layout: AircraftLayout, components: Sequence[PlacedComponent], leg: Optional[NoseLeg],
           spring: Optional[LegSpring], wire_m: Optional[float]) -> tuple[BoughtPart, ...]:
    found = [_cowl(layout, components, leg)]
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if motor is not None and not layout.propeller.is_pusher:
        found += [BoughtPart("spinner", SPINNER_KG, (motor.x_min - 0.5 * SPINNER_M, 0.0, 0.0), (SPINNER_M,) * 3,
                             "1 hollow plastic spinner, 40 mm across and at least 40 mm long")]
    if leg is not None and spring is not None and wire_m is not None:
        found += _leg_parts(leg, spring, wire_m)
    tube = nose_gear.pitot_tube(components, layout)
    if tube is not None:
        low, high = tube
        found += [BoughtPart("pitot tube", TUBE_KG, tuple(0.5 * (a + b) for a, b in zip(low, high)),
                             tuple(b - a for a, b in zip(low, high)),
                             f"1 thin tube the pitot fits in, {high[0] * 1e3:.0f} mm, for the way through the cowl")]
    return tuple(found)
