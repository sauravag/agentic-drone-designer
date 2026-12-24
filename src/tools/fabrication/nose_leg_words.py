"""How to make and fit the nose wheel's leg, step by step, for the build sheet. Every size is the one that the leg is
drawn and checked with (`nose_leg_parts`, `nose_leg_strength`)."""

import math

from src.tools.aero_cad.nose_gear import (ARM_M, BLOCK_WIDTH_M, LOWER_BLOCK_M, LOWER_SEAT_M, SEAT_M, UPPER_BLOCK_M,
                                          UPPER_SEAT_M, NoseLeg)
from src.tools.fabrication import nose_leg_parts as parts
from src.tools.fabrication import nose_leg_strength as strength
from src.tools.fabrication.nose_leg_strength import LegSpring
from src.tools.gear import NOSE_COLLAR_M
from src.units import MM_PER_M


def _mm(length_m: float, digits: int = 0) -> str:
    return f"{length_m * MM_PER_M:.{digits}f}"


def _wire(leg: NoseLeg, wire_m: float, straight_m: float) -> str:
    bend, beside = strength.bend_radius_m(wire_m), strength.wheel_beside_m(wire_m)
    turned = math.degrees(math.acos(1.0 - beside / (2.0 * bend)))
    return (f"(1) Bend it from {_mm(wire_m)} mm music wire (ASTM A228), every bend round an inside radius of "
            f"{_mm(bend - 0.5 * wire_m, 1)} mm: straight for {_mm(straight_m)} mm at least, then the crank, two bends "
            f"of {turned:.0f} degrees that lead it {_mm(beside)} mm aside on a height of {_mm(parts.crank_m(wire_m))} "
            "mm, down beside the wheel, and square back through it as its axle. The axle stands "
            f"{_mm(leg.top_m - leg.travel_m - leg.axle_z_m)} mm below the wire's upper end. The middle of the wheel "
            "has to run within 1 mm of the wire's own line, or a landing turns it: put a 1 mm washer between the wheel "
            "and the bend and a collar on its other side")


def _collar(collar_from_top_m: float) -> str:
    return (f"(2) Solder the steel collar on the wire, its upper edge {_mm(collar_from_top_m)} mm below the wire's "
            "upper end: tin solder with 3.5 % silver, flux for steel, both parts bright, the gap filled all round")


def _blocks(leg: NoseLeg) -> str:
    deep = 2.0 * (leg.front_m - leg.x_m)
    slot = f"{_mm(2.0 * parts.SLOT_M[1])} mm wide and {_mm(0.5 * deep + parts.SLOT_M[0])} mm deep"
    notch = f"{_mm(2.0 * parts.NOTCH_M[1])} mm wide and {_mm(0.5 * deep - parts.NOTCH_M[0], 1)} mm deep"
    pin_at = _mm(strength.PIN_AT_M)
    return (f"(3) Cut two nylon blocks, {_mm(BLOCK_WIDTH_M)} mm wide and {_mm(deep)} mm deep, the lower "
            f"{_mm(LOWER_BLOCK_M)} and the upper {_mm(UPPER_BLOCK_M)} mm high, and drill them 0.2 mm wider than the "
            f"wire. The lower one gets a slot for the arm from its front, {slot}, {_mm(ARM_M[0])} to {_mm(ARM_M[1])} "
            f"mm above its foot, and in the middle of its front a notch {notch} for the pin, over its whole height. "
            f"Screw the upper seat under it, a disc {_mm(SEAT_M)} mm across and {_mm(UPPER_SEAT_M)} mm thick, with two "
            "M3 x 8 countersunk screws flush with the disc, 11 mm to either side of the wire. The disc has a slot 10 x "
            f"{_mm(parts.SEAT_SLOT_M[1] - parts.SEAT_SLOT_M[0], 1)} mm, its middle {pin_at} mm ahead of the wire's, "
            f"under the notch. The arm is {_mm(ARM_M[1] - ARM_M[0])} mm thick, {_mm(2.0 * parts.ARM_HALF_M)} mm wide "
            f"and {_mm(parts.ARM_TIP_M)} mm long from the wire's middle, and turns freely on the wire. Its holes for "
            f"the pin and the rod are {pin_at} and {_mm(parts.ROD_AT_M)} mm from the wire's middle. The clamp is 5 mm "
            f"of brass, {_mm(2.0 * parts.CLAMP_M)} mm across, with a nose for the pin")


def _spring(leg: NoseLeg, spring: LegSpring) -> str:
    return (f"(4) From above slide on the wire: the lower seat, a disc {_mm(SEAT_M)} mm across and "
            f"{_mm(LOWER_SEAT_M)} mm thick, which lies loose on the collar; the spring, wire {_mm(spring.wire_m, 1)} "
            f"mm, coil {_mm(strength.SPRING_COIL_M)} mm from wire middle to wire middle, {spring.turns:.1f} turns that "
            f"give, {_mm(spring.free_m)} mm long, {spring.rate_n_m / 1e3:.1f} N/mm, {_mm(leg.travel_m)} mm of travel, "
            f"{spring.peak_n:.0f} N at the end of it; the lower block with the arm in its slot; the steering clamp; "
            "the upper block")


def _fitting(leg: NoseLeg) -> str:
    return ("(5) Screw the blocks on the front of the firewall, each with two M3 screws 23 mm apart, the lower one's "
            "11 mm above its foot, the upper one's at half its height, with 12 mm washers behind the firewall: the "
            f"foot of the lower one {_mm(-leg.foot_m)} mm below the pod's axis, half a millimetre under the pod, that "
            f"of the upper one {_mm(leg.upper_foot_m)} mm above it. (6) With the spring just touching both seats and "
            "not pressed, the clamp lies on the lower block: tighten its grub screw on a small flat filed on the wire "
            "there. It keeps the leg from falling out. Its pin, 2 mm music wire "
            f"{_mm(parts.PIN_LENGTH_M)} mm long, {_mm(parts.PIN_IN_CLAMP_M)} mm of it soldered in the clamp, goes down "
            "through the hole in the arm, the notch and the slot of the upper seat. Push the leg all the way in, "
            f"{_mm(leg.travel_m)} mm: the pin must still stand out {_mm(parts.PIN_END_M)} mm under the arm. (7) A rod "
            f"joins the arm to an arm of the servo on NV-1, {_mm(parts.ROD_AT_M)} mm long as well. Set the servo to "
            f"{parts.STEER_DEG:.0f} degrees each way. Leave the leg a slot in the cowl and {_mm(leg.travel_m)} mm of "
            "free way above its end")


def leg_words(leg: NoseLeg, spring: LegSpring, wire_m: float, drag_share: float) -> str:
    risen, locks = strength.friction_rise(leg, drag_share)
    collar = leg.top_m - leg.travel_m - (leg.foot_m - UPPER_SEAT_M - spring.free_m - LOWER_SEAT_M)
    steps = (_wire(leg, wire_m, collar + NOSE_COLLAR_M), _collar(collar), _blocks(leg), _spring(leg, spring),
             _fitting(leg))
    return (f" The nose wheel's leg, {_mm(leg.x_m)} mm behind the front of the cowl. {'. '.join(steps)}. Grease the "
            f"wire in both blocks and keep it greased: a friction of {strength.FRICTION} raises the leg's peak push by "
            f"{100.0 * (risen - 1.0):.0f} %, and at {locks:.1f} the leg locks. Another spring, a stiffer, softer, "
            "shorter or loose one, breaks the camera's mount")
