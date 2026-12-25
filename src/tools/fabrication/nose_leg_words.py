"""How to make and fit the nose wheel's leg, step by step, for the build sheet. Every size is the one that the leg is
drawn and checked with (`nose_leg_parts`, `nose_leg_strength`)."""

import math

from src.tools.aero_cad.nose_gear import (ARM_M, BLOCK_WIDTH_M, LOWER_BLOCK_M, LOWER_SEAT_M, UPPER_BLOCK_M,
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
    return (f"(1) Bend it from {_mm(wire_m)} mm music wire (ASTM A228), cold, in a bender, never heated: by "
            f"hand it cannot be bent so tight. Every bend goes round an inside radius of "
            f"{_mm(bend - 0.5 * wire_m, 1)} mm: straight for {_mm(straight_m)} mm at least, then the crank, two bends "
            f"of {turned:.0f} degrees that lead it {_mm(beside)} mm aside on a height of {_mm(parts.crank_m(wire_m))} "
            "mm, down beside the wheel, and square back through it as its axle, which ends "
            f"{_mm(parts.AXLE_END_M, 1)} mm past the wheel's middle. The axle stands "
            f"{_mm(leg.top_m - leg.travel_m - leg.axle_z_m)} mm below the wire's upper end. The middle of the wheel "
            "has to run within 1 mm of the wire's own line, or a landing turns it: put a 1 mm washer between the wheel "
            "and the bend and a collar on its other side")


def _collar(collar_from_top_m: float) -> str:
    return (f"(2) Solder the steel collar on the wire, its upper edge {_mm(collar_from_top_m)} mm below the wire's "
            "upper end: tin solder with 3.5 % silver only, no silver brazing, whose heat takes the wire's temper. Flux "
            "for steel, both parts bright, the gap filled all round")


def _blocks(leg: NoseLeg, spring: LegSpring, wire_m: float) -> str:
    deep = 2.0 * (leg.front_m - leg.x_m)
    slot = f"{_mm(2.0 * parts.SLOT_M[1])} mm wide and {_mm(0.5 * deep + parts.SLOT_M[0])} mm deep"
    notch = f"{_mm(2.0 * parts.NOTCH_M[1])} mm wide and {_mm(0.5 * deep - parts.NOTCH_M[0], 1)} mm deep"
    pin_at = _mm(strength.PIN_AT_M)
    bushing = strength.BUSHINGS[wire_m]
    cut = ("" if not parts.is_flange_cut(wire_m) else
           " In the lower block cut the flange off flush with the notch, or the steering pin runs into it.")
    ring, bore, high = spring.ring_m
    return (f"(3) Cut two nylon blocks, {_mm(BLOCK_WIDTH_M)} mm wide and {_mm(deep)} mm deep, the lower "
            f"{_mm(LOWER_BLOCK_M)} and the upper {_mm(UPPER_BLOCK_M)} mm high. Drill them right through "
            f"{_mm(2.0 * parts.CLEAR_M)} mm wider than the wire: it must touch nothing but its two bushings, igus "
            f"{bushing.name} "
            "of iglidur G. Drill and ream the foot of the lower and the top of the upper block to "
            f"{_mm(bushing.across_m)} mm "
            f"(H7), {_mm(bushing.long_m)} mm deep, with a recess for the flange, about {_mm(bushing.flange_m)} mm "
            f"across and {_mm(strength.FLANGE_M)} mm deep (measure it), and press the bushings in flush. The lower "
            "block gets a slot for the arm from its front, "
            f"{slot}, {_mm(ARM_M[0])} to {_mm(ARM_M[1])} mm above its foot, and in the middle of its front a notch "
            f"{notch} for the pin, over its whole height.{cut} Screw the upper seat under it, a disc "
            f"{_mm(spring.seat_m, 1)} mm "
            f"across and {_mm(UPPER_SEAT_M)} mm thick with a hole of {_mm(wire_m + 2.0 * parts.CLEAR_M, 1)} mm for the "
            "wire, which must not touch it, with two M3 x 8 countersunk screws flush with the disc, 11 mm to "
            f"either side of the wire. The disc has a slot 10 x {_mm(parts.SEAT_SLOT_M[1] - parts.SEAT_SLOT_M[0], 1)} "
            f"mm, its middle {pin_at} mm ahead of the wire's, under the notch. Roughen both seats, and glue the two plywood rings "
            f"{strength.RING_PREFIX}1 and {strength.RING_PREFIX}2 of the kit, {_mm(ring, 1)} "
            f"mm across, {_mm(bore, 1)} mm inside and {_mm(high)} mm high, with epoxy in the middle of "
            "each seat, on the side of the spring: they keep the coil in its place. The arm is "
            f"{_mm(ARM_M[1] - ARM_M[0])} mm thick, {_mm(2.0 * parts.ARM_HALF_M)} mm wide and {_mm(parts.ARM_TIP_M)} mm "
            "long from the wire's middle, and turns freely on the wire. Its holes for the pin and the rod are "
            f"{pin_at} and {_mm(parts.ROD_AT_M)} mm from the wire's middle. The clamp is 5 mm of brass, "
            f"{_mm(2.0 * parts.CLAMP_M)} mm across, with a nose for the pin")


def _spring(leg: NoseLeg, spring: LegSpring, wire_m: float) -> str:
    return (f"(4) From above slide on the wire: the lower seat, a disc {_mm(spring.seat_m, 1)} mm across and "
            f"{_mm(LOWER_SEAT_M)} mm thick with a hole of {_mm(wire_m + 2.0 * parts.FIT_M, 1)} mm, which lies loose "
            f"on the collar, its ring up; the spring, its ends ground flat, wire {_mm(spring.wire_m, 1)} "
            f"mm, coil {_mm(spring.coil_m, 1)} mm from wire middle to wire middle, {spring.turns:.1f} turns that "
            f"give, {_mm(spring.free_m)} mm long, {spring.rate_n_m / 1e3:.1f} N/mm, {_mm(leg.travel_m)} mm of travel, "
            f"{spring.peak_n:.0f} N at the end of it; the lower block with the arm in its slot; the steering clamp; "
            "the upper block")


def _fitting(leg: NoseLeg) -> str:
    return ("(5) Screw the blocks on the front of the firewall, each with two M3 screws 23 mm apart, the lower one's "
            "11 mm above its foot, the upper one's at half its height, with 12 mm washers behind the firewall: the "
            f"foot of the lower one {_mm(-leg.foot_m)} mm below the pod's axis, half a millimetre under the pod, that "
            f"of the upper one {_mm(leg.upper_foot_m)} mm above it. (6) Push the leg up until the spring is "
            f"{_mm(strength.PRELOAD_M)} mm shorter than it is free, lay the clamp on the lower block and tighten its "
            "grub screw, with thread lock, on a small flat filed on the wire there: the spring is then held between "
            "its seats, and the leg can go up but not down. This one screw steers the wheel and stops the leg when it "
            "springs back: look at it and at the two centring rings before each flight. Its pin, 2 mm music wire "
            f"{_mm(parts.PIN_LENGTH_M)} mm long, {_mm(parts.PIN_IN_CLAMP_M)} mm of it soldered in the clamp, goes down "
            "through the hole in the arm, the notch and the slot of the upper seat. Push the leg all the way in, "
            f"{_mm(leg.travel_m)} mm: the pin must still stand out {_mm(parts.PIN_END_M)} mm under the arm. (7) A "
            "1.5 mm rod with a clevis at each end joins the arm to the servo on NV-1: at the servo it goes in the hole "
            f"{_mm(parts.ROD_AT_M)} mm from the middle of its shaft, with the servo's arm at mid travel pointing "
            f"forward like the leg's. Set the servo to {parts.STEER_DEG:.0f} degrees each way. Leave the leg a slot in "
            f"the cowl and {_mm(leg.travel_m)} mm of free way above its end. To change the spring, loosen the clamp's "
            "screw, draw the leg down out of its blocks and slide it off the top of the wire")


def leg_words(leg: NoseLeg, spring: LegSpring, wire_m: float, drag_share: float) -> str:
    risen, locks = strength.friction_rise(leg, drag_share)
    collar = leg.top_m - leg.travel_m - (leg.foot_m - UPPER_SEAT_M - spring.free_m + strength.PRELOAD_M
                                        - LOWER_SEAT_M)
    steps = (_wire(leg, wire_m, collar + NOSE_COLLAR_M), _collar(collar), _blocks(leg, spring, wire_m),
             _spring(leg, spring, wire_m),
             _fitting(leg))
    return (f" The nose wheel's leg, {_mm(leg.x_m)} mm behind the front of the cowl. {'. '.join(steps)}. Polish the "
            "wire where it slides with fine emery cloth, and grease it lightly. The bushings' maker gives a friction "
            f"of up to {strength.FRICTION}, and with that it is checked: it raises the leg's peak push by "
            f"{100.0 * (risen - 1.0):.0f} %. At {locks:.1f} the leg would lock: keep dirt out and change a worn "
            "bushing. Another spring, a stiffer, softer, shorter or loose one, breaks the camera's mount")
