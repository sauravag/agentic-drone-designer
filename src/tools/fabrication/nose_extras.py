"""What a blunt nose holds that is not cut from the kit's sheets (SI, aircraft frame): the foam cowl, the spinner, the
leg's spring with its seats and collar, its blocks and steering. (The tube of a pusher's pitot through the cowl went in
Task 13g: a blunt nose is a wheeled one, and no pusher has wheels.)
Each has its mass and its place, so that they count in the balance. They are booked with the fuselage (`kit_mass`,
`as_built.ledger`). The steering servo and the motor's speed controller are placed parts
(`aero_cad.nose_gear.nose_fittings`)."""

import math
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad import nose_gear
from src.tools.aero_cad.components import COWL_FRONT_M, cowl_opening_m
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import BLOCK_WIDTH_M, CRUISE_ESC_NAME, CRUISE_MOTOR_NAME, SERVO_NAME, NoseLeg
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.aero_cad.servo_record import SG92R
from src.tools.fabrication.kit import BoughtPart
from src.tools.fabrication.motor_screws import motor_screws_part
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.fabrication.nose_leg_parts import CLEAR_M, FIT_M, LUG_M, PIN_LENGTH_M, leg_solids
from src.tools.fabrication.nose_leg_strength import (NOSE_WHEEL_KG, NYLON_KG_M3, STEERING_KG,  # noqa: F401
                                                     BUSHINGS, COLLAR_M, RING_PREFIX, SEAT_KG_M3, STEEL_KG_M3,
                                                     LegSpring,
                                                     bend_radius_m)
from src.tools.fabrication.nose_leg_strength import PIN_AT_M, PIN_IN_CLAMP_M, PIN_M
from src.tools.fabrication.steering_rows import ear_screw_m, load_torque_nm
from src.tools.gear import NOSE_COLLAR_M

COWL_KG_M3: Final[float] = 30.0
COWL_BASIS: Final[str] = "stand-in: soft foam of 30 kg/m3, solid but for what stands in it, 5 mm of air round the motor"
SPINNER_M: Final[float] = 0.040
SPINNER_KG: Final[float] = 0.009
SPINNER_BASIS: Final[str] = "stand-in: a hollow plastic spinner 40 mm across and 40 mm long, 9 g; no maker's figure"
BUSHING_KG_M3: Final[float] = 1460.0  # stand-in for iglidur G, not read at the maker's
RING_M: Final[float] = 0.005  # the air round the motor
SLICES: Final[int] = 60

KG_CM_NM: Final[float] = 0.0980665  # a kilogram-force centimetre in newton metres


def _cowl(layout: AircraftLayout, components: Sequence[PlacedComponent], leg: Optional[NoseLeg]) -> BoughtPart:
    """The foam between the pod's outline and the firewall's front, less what stands in it."""
    pod, long = layout.pod, layout.pod.nose_length_m
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    has_motor = motor is not None and not layout.propeller.is_pusher
    front = cowl_opening_m(pod) if has_motor else 0.0
    if front >= long:  # the pod is never as large as the spinner's opening: no cowl to weigh
        raise KitUnavailable(f"the nose is nowhere {2e3 * COWL_FRONT_M:.0f} mm across, so its cowl has no room "
                             "to open round the spinner", grows="width")
    step, volume, moment = (long - front) / SLICES, 0.0, 0.0
    bore_m2 = math.pi * (0.5 * motor.size_m[1] + RING_M) ** 2 if motor is not None and has_motor else 0.0
    for k in range(SLICES):
        x = front + (k + 0.5) * step
        area = max(pod.section_at(x).area_m2 - bore_m2, 0.0)
        volume, moment = volume + area * step, moment + area * step * x
    held = [c for c in components if c.name in (CRUISE_ESC_NAME, SERVO_NAME)]
    gone = sum(math.prod(c.size_m) for c in held)  # the leg stands behind the firewall (Task 13f)
    left = max(volume - gone, 0.3 * volume)
    size = (long - front, pod.width_m, pod.height_m)
    return BoughtPart("nose cowl", COWL_KG_M3 * left, (moment / volume, 0.0, 0.0), size,
                      f"soft foam of about {COWL_KG_M3:.0f} kg/m³ for the cowl, {left * 1e3:.2f} litres")


def _drawn(label: str, solid: bd.Shape, kg_m3: float, words: str) -> BoughtPart:
    """A piece of the leg with the size, the place and the mass it is drawn with."""
    box = solid.bounding_box()
    middle = box.center()
    return BoughtPart(label, kg_m3 * solid.volume, (middle.X, middle.Y, middle.Z), (box.size.X, box.size.Y, box.size.Z),
                      words)


def _wire_length_m(wire: bd.Shape, wire_m: float) -> float:
    return float(wire.volume) / (0.25 * math.pi * wire_m**2)


def nose_wheel_kg(wire: bd.Shape) -> float:
    """The wheel and all of its leg's wire: the landing gear's share leaves the nose leg to the kit
    (`gear.NOSE_LEG_SHARE`)."""
    return NOSE_WHEEL_KG + STEEL_KG_M3 * float(wire.volume)


def _leg_parts(leg: NoseLeg, spring: LegSpring, wire_m: float) -> list[BoughtPart]:
    deep = leg.block_x_m[1] - leg.block_x_m[0]
    high = nose_gear.LOWER_BLOCK_M
    middle, solids = 0.5 * sum(leg.bearings_z_m), leg_solids(leg, spring, wire_m)
    coil_z = leg.collar_m + NOSE_COLLAR_M + nose_gear.LOWER_SEAT_M + 0.5 * spring.free_m
    seat_words = f"of 5754 H22 aluminium sheet, {spring.seat_m * 1e3:.1f} mm across"
    ring, bore, ring_high = spring.ring_m
    turns = f"bent round an inside radius of {(bend_radius_m(wire_m) - 0.5 * wire_m) * 1e3:.1f} mm"
    return [
        _drawn("upper spring seat", solids["upper seat"], SEAT_KG_M3,
               f"1 disc {seat_words} and {nose_gear.UPPER_SEAT_M * 1e3:.0f} mm thick, with a hole of "
               f"{(wire_m + 2.0 * CLEAR_M) * 1e3:.1f} mm for the wire, and 2 M3 x 8 countersunk screws for it"),
        _drawn("lower spring seat", solids["lower seat"], SEAT_KG_M3,
               f"1 disc {seat_words} and {nose_gear.LOWER_SEAT_M * 1e3:.0f} mm thick, with a hole of "
               f"{(wire_m + 2.0 * FIT_M) * 1e3:.1f} mm for the wire"),
        BoughtPart("spring rings", 0.0,
                   (leg.x_m, 0.0, coil_z), (ring, ring, spring.free_m),
                   f"2 rings {RING_PREFIX}1 and {RING_PREFIX}2 cut with the kit from its plywood, {ring * 1e3:.1f} mm "
                   f"across and {bore * 1e3:.1f} mm inside, for the 2 discs: epoxy and a sheet of emery cloth"),
        BoughtPart("nose leg bushings", BUSHING_KG_M3 * 2.0 * solids["upper bushing"].volume, (leg.x_m, 0.0, middle),
                   (BUSHINGS[wire_m].flange_m, BUSHINGS[wire_m].flange_m, leg.bearing_m),
                   f"2 flange bushings igus iglidur G {BUSHINGS[wire_m].name} for {wire_m * 1e3:.0f} mm wire"),
        _drawn("spring collar", solids["collar"], STEEL_KG_M3,
               f"1 steel collar {2e3 * COLLAR_M:.0f} mm across and {NOSE_COLLAR_M * 1e3:.0f} mm high for "
               f"{wire_m * 1e3:.0f} mm wire, of AISI 1018 steel or stronger, without a screw, with a nose "
               f"{2e3 * LUG_M[1]:.1f} mm wide reaching {LUG_M[0] * 1e3:.1f} mm from the wire's middle, drilled "
               f"{PIN_M * 1e3:g} mm, {PIN_IN_CLAMP_M * 1e3:g} mm deep, {PIN_AT_M * 1e3:g} mm from it, and tin "
               "solder with 3.5 % silver and flux for steel"),
        BoughtPart("nose leg spring", spring.mass_kg,
                   (leg.x_m, 0.0, coil_z), (spring.coil_m, spring.coil_m, spring.free_m),
                   f"1 compression spring of music wire (ASTM A228) for the nose leg: wire {spring.wire_m * 1e3:.1f} "
                   f"mm, {spring.coil_m * 1e3:.1f} mm from wire middle to wire middle, {spring.turns:.1f} turns that "
                   f"give, ends closed and ground flat, {spring.free_m * 1e3:.0f} mm long, "
                   f"{spring.rate_n_m / 1e3:.1f} N/mm, "
                   f"{leg.travel_m * 1e3:.0f} mm of travel"),
        BoughtPart("nose leg block", NYLON_KG_M3 * deep * BLOCK_WIDTH_M * high, (0.5 * sum(leg.block_x_m), 0.0,
                                                                                   middle),
                   (deep, BLOCK_WIDTH_M, high),
                   f"nylon for a block {BLOCK_WIDTH_M * 1e3:.0f} × {deep * 1e3:.0f} × {high * 1e3:.0f} mm, bored for "
                   "the two bushings"),
        BoughtPart("nose steering", STEERING_KG, (leg.x_m - 0.006, 0.020, leg.foot_m + nose_gear.ARM_M[0]),
                   (0.012, 0.040, 0.010),
                   "1 steering set for the nose leg: a 12 mm arm, "
                   f"a pin of {PIN_M * 1e3:g} mm music wire {PIN_LENGTH_M * 1e3:.1f} mm long, "
                   f"a 1.5 mm music wire rod, Z-bent at one end for the leg's arm, a clevis at the other for the "
                   "servo's horn, "
                   f"{nose_gear.ROD_LONG_M * 1e3:.0f} mm from the bend to the clevis's pin, straight across to the "
                   "servo"),
        BoughtPart(SERVO_NAME.replace("_", " "), 0.0,
                   nose_gear.servo_at(nose_gear.steering_at(leg.x_m, leg.foot_m)).center_m, nose_gear.SERVO_SIZE_M,
                   f"1 micro servo for the nose leg, {SG92R.name} or one of its size: {SG92R.long_m * 1e3:.1f} × "
                   f"{SG92R.thick_m * 1e3:.1f} × {SG92R.high_m * 1e3:.1f} mm, {SG92R.over_ears_m * 1e3:.1f} mm over "
                   f"its ears, {SG92R.torque_nm / KG_CM_NM:.1f} to {SG92R.stall_high_nm / KG_CM_NM:.1f} kg cm at "
                   f"{SG92R.stall_high_v:.1f} V, no stronger: what holds it is checked for "
                   f"{load_torque_nm() / KG_CM_NM:.1f} kg cm (its stall on the 5 V rail), {SG92R.mass_kg * 1e3:.0f} g, "
                   f"with a single arm, and two 2 mm wood screws at least "
                   f"{ear_screw_m(DEFAULT_FABRICATION) * 1e3:.1f} mm long for its "
                   "ears (its own are for one sheet)"),
        BoughtPart("nose wheel", nose_wheel_kg(solids["wire"]), (leg.x_m, 0.0, leg.axle_z_m),
                   (0.040, 0.015, 0.040),
                   f"1 nose wheel 40 mm and {wire_m * 1e3:.0f} mm music wire (ASTM A228) for its leg, "
                   f"{_wire_length_m(solids['wire'], wire_m) * 1e3:.0f} mm with its crank and its axle, {turns}; 1 "
                   "collar and a 1 mm washer to keep the wheel on it. The wheel needs a "
                   f"hub that takes a {wire_m * 1e3:.0f} mm axle, which one this small may not have: drill out a solid hub "
                   "that is bored for less, or glue a bush into one that is bored for more"),
    ]


def extras(layout: AircraftLayout, components: Sequence[PlacedComponent], leg: Optional[NoseLeg],
           spring: Optional[LegSpring], wire_m: Optional[float]) -> tuple[BoughtPart, ...]:
    found = [_cowl(layout, components, leg)]
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if motor is not None and not layout.propeller.is_pusher:
        found += [BoughtPart("spinner", SPINNER_KG, (motor.x_min - 0.5 * SPINNER_M, 0.0, 0.0), (SPINNER_M,) * 3,
                             "1 hollow plastic spinner, 40 mm across and at least 40 mm long")]
        # MP-C and MB-F (`nose_mount._motor_box`), of the default plate the motor is placed with (`components`)
        plates = 2.0 * DEFAULT_FABRICATION.sheet_for("plate").thickness_m
        found += [motor_screws_part(motor, motor.x_max + plates)]
    if leg is not None and spring is not None and wire_m is not None:
        found += _leg_parts(leg, spring, wire_m)
    return tuple(found)
