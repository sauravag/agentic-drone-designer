"""One landing-gear description shared by sizing (mass), the fabrication kit (residual mass) and the JSBSim model
(contact points). Depends on the pod's shape only."""
from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, Mapping, Optional

from src.tools.sizing.pod_shape import PodShape

GEAR_CLEARANCE_FRACTION: Final[float] = 0.25  # extra ground clearance, fraction of the larger radius
NOSE_GEAR_STATION: Final[float] = 0.12  # fraction of fuselage length
# A blunt nose (`PodShape.nose_length_m`): the leg slides and turns in blocks on the firewall's front face, a spring
# round it below them (`aero_cad.nose_gear`).
NOSE_LEG_AHEAD_M: Final[float] = 0.010  # its axis, ahead of that face
NOSE_WHEEL_DIAMETER_M: Final[float] = 0.040
NOSE_WHEEL_GAP_M: Final[float] = 0.005  # from the wheel to the propeller, the camera and anything else
NOSE_LEG_TRAVEL_M: Final[float] = 0.035  # how far the spring lets the leg slide up
NOSE_SPRING_ROOM_M: Final[float] = 0.062  # the longest spring that fits between its two seats
NOSE_SEATS_M: Final[tuple[float, float]] = (0.002, 0.003)  # the discs over and under the spring
NOSE_UNDER_POD_M: Final[float] = 0.0005  # from the pod's belly down to the upper one
NOSE_COLLAR_M: Final[float] = 0.006  # the collar under the lower seat, soldered on the wire
NOSE_CRANK_M: Final[float] = 0.024  # below it, where the wire is led past the tyre (6 mm wire bent at 12 mm)
NOSE_TIP_GROUND_M: Final[float] = 0.010  # from the propeller's tip to the ground with the nose leg all the way in
NOSE_WHEEL_BASIS: Final[str] = (
    "stand-ins, 2026-12-24: a bought 40 mm wheel, 5 mm clear of everything, on a leg whose axis stands 10 mm ahead of "
    "the firewall; 35 mm of travel, 10 mm left under the propeller's tip at the end of it. No rule for the wheel of an "
    "aircraft of 3 to 4 kg was found; a larger one needs a taller gear")
MAIN_GEAR_AFT_OF_CG_CHORDS: Final[float] = 0.15
TIP_BACK_ANGLE_DEG: Final[float] = 15.0  # main gear aft of the CG by at least h_cg * tan(15 deg)
MAIN_GEAR_TRACK_FRACTION: Final[float] = 0.15  # of wingspan, each side
ROTATION_ANGLE_DEG: Final[float] = 12.0  # runway take-off rotation the propeller must clear the ground at
PROP_TIP_CLEARANCE_FRACTION: Final[float] = 0.25  # propeller tip to ground, fraction of propeller radius
LEG_GIVE_M: Final[float] = 0.030
LEG_GIVE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: how far the main wheels' legs, which the kit does not know, bend up in a firm landing")
GEAR_FRACTION: Final[Mapping[str, float]] = MappingProxyType(
    {"fixed_wing": 0.04, "quadplane_vtol": 0.015})  # of MTOW, by topology
NOSE_LEG_SHARE: Final[float] = 1.0 / 3.0
NOSE_LEG_SHARE_BASIS: Final[str] = (
    "stand-in, 2026-12-25: GEAR_FRACTION is one figure for three legs of one height, and no split by leg was found, so "
    "each takes a third. A kit with a blunt nose cuts its own nose leg and books its parts (`nose_extras`)")


@dataclass(frozen=True)
class GearContact:
    name: str
    x_m: float
    y_m: float
    z_m: float
    steerable: bool


@dataclass(frozen=True)
class GearGeometry:
    """`leg_height_m` is the contact depth below the fuselage axis (0 for none); `base_leg_height_m` the height the
    pre-clearance rule gave, so the mass scales with the leg relative to it."""
    kind: Literal["none", "tricycle"]
    contacts: tuple[GearContact, ...]
    leg_height_m: float
    base_leg_height_m: float = 0.0


@dataclass(frozen=True)
class PropellerDisc:
    """The cruise propeller in structural axes: hub position and diameter."""
    x_m: float
    z_m: float
    diameter_m: float


@dataclass(frozen=True)
class GearInputs:
    launch: Literal["runway", "hand", "vertical"]
    pod: PodShape
    mean_chord_m: float
    wingspan_m: float
    x_cg_m: float
    propeller: PropellerDisc
    tail_point: Optional[tuple[float, float]] = None  # (x, z) of the tail boom end's underside; None: not looked at


def nose_leg_x_m(pod: PodShape) -> float:
    """Where the nose wheel's leg stands."""
    return pod.nose_length_m - NOSE_LEG_AHEAD_M if pod.has_blunt_nose else NOSE_GEAR_STATION * pod.length_m


def _sprung_leg_height_m(inputs: GearInputs, x_main_m: float) -> float:
    """The leg that a blunt nose needs: long enough for its spring, its crank and its wheel under the pod, and for the
    tip of a propeller in the nose to stay NOSE_TIP_GROUND_M off the ground with the nose leg all the way in and the
    main wheels, at `x_main_m`, standing; 0 for any other design."""
    pod, prop = inputs.pod, inputs.propeller
    if not pod.has_blunt_nose:
        return 0.0
    height: float = (0.5 * pod.height_m + NOSE_UNDER_POD_M + sum(NOSE_SEATS_M) + NOSE_SPRING_ROOM_M + NOSE_COLLAR_M
                     + NOSE_CRANK_M + NOSE_WHEEL_DIAMETER_M)
    if prop.x_m > pod.nose_length_m:
        return height
    lever: float = (x_main_m - prop.x_m) / (x_main_m - nose_leg_x_m(pod))
    return max(height, 0.5 * prop.diameter_m - prop.z_m + NOSE_TIP_GROUND_M + NOSE_LEG_TRAVEL_M * lever)


def _rotation_leg_height_m(inputs: GearInputs, x_main_min_m: float) -> float:
    """Smallest leg height whose propeller tip clears the ground by PROP_TIP_CLEARANCE_FRACTION x radius with the
    aircraft rotated ROTATION_ANGLE_DEG about the main-gear contact."""
    radius: float = inputs.propeller.diameter_m / 2
    return _clearing_height_m(inputs, x_main_min_m, (inputs.propeller.x_m, inputs.propeller.z_m - radius),
                              PROP_TIP_CLEARANCE_FRACTION * radius)


def _tail_leg_height_m(inputs: GearInputs, x_main_min_m: float) -> float:
    """Smallest leg height at which nothing at the back touches ROTATION_ANGLE_DEG nose-up while the main legs bend by
    LEG_GIVE_M: the end of the tail boom and, behind it, the tip of a pusher's propeller. To just clear is enough: no
    rule for more was found. 0 without a tail point."""
    if inputs.tail_point is None:
        return 0.0
    prop = inputs.propeller
    points = [inputs.tail_point]
    points += [(prop.x_m, prop.z_m - prop.diameter_m / 2)] if prop.x_m > inputs.tail_point[0] else []
    return max(_clearing_height_m(inputs, x_main_min_m, (x, z - LEG_GIVE_M), 0.0) for x, z in points)


def _clearing_height_m(inputs: GearInputs, x_main_min_m: float, point: tuple[float, float], gap_m: float) -> float:
    """Smallest leg height that keeps `point` (x, z) `gap_m` off the ground at ROTATION_ANGLE_DEG. The main gear sits at
    max(x_main_min, x_cg + h tan(tip-back)); the clearance rises with h, so the answer is the smaller of the
    heights that satisfy each branch of that max."""
    x, z = point
    theta: float = math.radians(ROTATION_ANGLE_DEG)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    tan_back: float = math.tan(math.radians(TIP_BACK_ANGLE_DEG))
    # clearance = (z + h) cos - (x - x_main) sin >= gap
    required: float = gap_m - z * cos_t
    fixed_main: float = (required + (x - x_main_min_m) * sin_t) / cos_t
    swung_main: float = (required + (x - inputs.x_cg_m) * sin_t) / (cos_t + tan_back * sin_t)
    return min(fixed_main, swung_main)


def has_wheels(launch: str) -> bool:
    """A hand-launched aircraft has none; every other has a nose wheel, which the controller steers."""
    return launch != "hand"


def landing_gear(inputs: GearInputs) -> GearGeometry:
    """The one landing-gear rule, in structural axes (x aft of nose, y right, z up; fuselage axis at z = 0).
    hand launch: no gear. Otherwise a tricycle whose leg is the tallest of: the ground clearance of the larger of
    the pod's height and the propeller (`base`), the level propeller clearance (vertical), or the clearance at
    the rotation angle (runway), of the propeller and of the tail; under a blunt nose also tall enough for the nose
    leg's spring and its travel."""
    if not has_wheels(inputs.launch):
        return GearGeometry("none", (), 0.0)
    radius: float = max(inputs.pod.height_m, inputs.propeller.diameter_m) / 2
    base: float = radius * (1 + GEAR_CLEARANCE_FRACTION)
    x_main_min: float = inputs.x_cg_m + MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m
    prop = inputs.propeller
    if inputs.launch == "vertical":
        needed: float = (1 + PROP_TIP_CLEARANCE_FRACTION) * prop.diameter_m / 2 - prop.z_m
    else:
        needed = max(_rotation_leg_height_m(inputs, x_main_min), _tail_leg_height_m(inputs, x_main_min))
    height: float = max(base, needed, _sprung_leg_height_m(inputs, x_main_min))
    aft: float = max(MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m,
                     height * math.tan(math.radians(TIP_BACK_ANGLE_DEG)))
    x_main: float = inputs.x_cg_m + aft
    track: float = MAIN_GEAR_TRACK_FRACTION * inputs.wingspan_m
    z: float = -height
    return GearGeometry("tricycle", (GearContact("NOSE", nose_leg_x_m(inputs.pod), 0.0, z, True),
                                     GearContact("LEFT_MAIN", x_main, -track, z, False),
                                     GearContact("RIGHT_MAIN", x_main, track, z, False)), height, base)


def cuts_nose_leg(pod: PodShape) -> bool:
    """A flat pod's blunt nose: its kit cuts the nose leg and books it by its parts."""
    return not pod.is_round and pod.has_blunt_nose


def gear_mass_kg(gear: GearGeometry, airframe_topology: str, mtow_kg: float, *, nose_leg_cut: bool = False) -> float:
    """Landing-gear mass: GEAR_FRACTION of MTOW for the airframe topology, scaled by the leg height over its base
    height (so a tractor's mass is unchanged and a taller leg weighs proportionally more); 0 without gear. The legs
    stand on one ground, so each is as tall as the gear. `nose_leg_cut`: the two main legs alone (NOSE_LEG_SHARE)."""
    if airframe_topology not in GEAR_FRACTION:
        raise ValueError(f"unknown airframe topology {airframe_topology!r}; expected one of {sorted(GEAR_FRACTION)}")
    if gear.kind == "none":
        return 0.0
    if gear.base_leg_height_m <= 0:
        raise ValueError(f"a {gear.kind!r} gear needs a positive base_leg_height_m, got {gear.base_leg_height_m}")
    share: float = 1.0 - NOSE_LEG_SHARE if nose_leg_cut else 1.0
    return share * GEAR_FRACTION[airframe_topology] * mtow_kg * gear.leg_height_m / gear.base_leg_height_m
