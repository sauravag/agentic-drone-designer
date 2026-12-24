"""One landing-gear description shared by sizing (mass), the fabrication kit (residual mass) and the JSBSim model
(contact points). Depends on the pod's shape only."""
from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, Mapping

from src.tools.sizing.pod_shape import PodShape

GEAR_CLEARANCE_FRACTION: Final[float] = 0.25  # extra ground clearance, fraction of the larger radius
NOSE_GEAR_STATION: Final[float] = 0.12  # fraction of fuselage length
# A blunt nose (`PodShape.nose_radius_m`): the leg stands in blocks on the firewall's front face (`aero_cad.nose_gear`).
NOSE_LEG_AHEAD_M: Final[float] = 0.008  # its axis, ahead of that face
NOSE_WIRE_DIAMETER_M: Final[float] = 0.004
NOSE_WHEEL_DIAMETER_M: Final[float] = 0.040
NOSE_WHEEL_GAP_M: Final[float] = 0.005  # from the wheel to the propeller, the camera and anything else
NOSE_WHEEL_BASIS: Final[str] = (
    "stand-ins, 2026-12-24: a bought 40 mm wheel on a 4 mm steel wire, its axis 8 mm ahead of the firewall, 5 mm clear "
    "of everything. No rule for the wheel of an aircraft of 3 to 4 kg was found; a larger one needs a taller gear")
MAIN_GEAR_AFT_OF_CG_CHORDS: Final[float] = 0.15
TIP_BACK_ANGLE_DEG: Final[float] = 15.0  # main gear aft of the CG by at least h_cg * tan(15 deg)
MAIN_GEAR_TRACK_FRACTION: Final[float] = 0.15  # of wingspan, each side
ROTATION_ANGLE_DEG: Final[float] = 12.0  # runway take-off rotation the propeller must clear the ground at
PROP_TIP_CLEARANCE_FRACTION: Final[float] = 0.25  # propeller tip to ground, fraction of propeller radius
GEAR_FRACTION: Final[Mapping[str, float]] = MappingProxyType(
    {"fixed_wing": 0.04, "quadplane_vtol": 0.015})  # of MTOW, by topology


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


def nose_leg_x_m(pod: PodShape) -> float:
    """Where the nose wheel's leg stands."""
    return pod.nose_radius_m - NOSE_LEG_AHEAD_M if pod.has_blunt_nose else NOSE_GEAR_STATION * pod.length_m


def _wheel_under_propeller_m(inputs: GearInputs) -> float:
    """The leg with which a propeller ahead of a blunt nose clears the top of the nose wheel right behind it, standing
    level; 0 for any other design."""
    prop = inputs.propeller
    if not inputs.pod.has_blunt_nose or prop.x_m > inputs.pod.nose_radius_m:
        return 0.0
    return prop.diameter_m / 2 - prop.z_m + NOSE_WHEEL_DIAMETER_M + NOSE_WHEEL_GAP_M


def _rotation_leg_height_m(inputs: GearInputs, x_main_min_m: float) -> float:
    """Smallest leg height whose propeller tip clears the ground by PROP_TIP_CLEARANCE_FRACTION x radius with the
    aircraft rotated ROTATION_ANGLE_DEG about the main-gear contact. The main gear sits at
    max(x_main_min, x_cg + h tan(tip-back)); the clearance rises with h, so the answer is the smaller of the
    heights that satisfy each branch of that max."""
    prop = inputs.propeller
    radius: float = prop.diameter_m / 2
    theta: float = math.radians(ROTATION_ANGLE_DEG)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    tan_back: float = math.tan(math.radians(TIP_BACK_ANGLE_DEG))
    # clearance = (z_tip + h) cos - (x_prop - x_main) sin >= c
    required: float = PROP_TIP_CLEARANCE_FRACTION * radius - (prop.z_m - radius) * cos_t
    fixed_main: float = (required + (prop.x_m - x_main_min_m) * sin_t) / cos_t
    swung_main: float = (required + (prop.x_m - inputs.x_cg_m) * sin_t) / (cos_t + tan_back * sin_t)
    return min(fixed_main, swung_main)


def landing_gear(inputs: GearInputs) -> GearGeometry:
    """The one landing-gear rule, in structural axes (x aft of nose, y right, z up; fuselage axis at z = 0).
    hand launch: no gear. Otherwise a tricycle whose leg is the tallest of: the ground clearance of the larger of
    the pod's height and the propeller (`base`), the level propeller clearance (vertical), or the clearance at
    the rotation angle (runway); with a propeller ahead of a blunt nose also tall enough for the nose wheel under it."""
    if inputs.launch == "hand":
        return GearGeometry("none", (), 0.0)
    radius: float = max(inputs.pod.height_m, inputs.propeller.diameter_m) / 2
    base: float = radius * (1 + GEAR_CLEARANCE_FRACTION)
    x_main_min: float = inputs.x_cg_m + MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m
    prop = inputs.propeller
    if inputs.launch == "vertical":
        needed: float = (1 + PROP_TIP_CLEARANCE_FRACTION) * prop.diameter_m / 2 - prop.z_m
    else:
        needed = _rotation_leg_height_m(inputs, x_main_min)
    height: float = max(base, needed, _wheel_under_propeller_m(inputs))
    aft: float = max(MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m,
                     height * math.tan(math.radians(TIP_BACK_ANGLE_DEG)))
    x_main: float = inputs.x_cg_m + aft
    track: float = MAIN_GEAR_TRACK_FRACTION * inputs.wingspan_m
    z: float = -height
    return GearGeometry("tricycle", (GearContact("NOSE", nose_leg_x_m(inputs.pod), 0.0, z, True),
                                     GearContact("LEFT_MAIN", x_main, -track, z, False),
                                     GearContact("RIGHT_MAIN", x_main, track, z, False)), height, base)


def gear_mass_kg(gear: GearGeometry, airframe_topology: str, mtow_kg: float) -> float:
    """Landing-gear mass: GEAR_FRACTION of MTOW for the airframe topology, scaled by the leg height over its base
    height (so a tractor's mass is unchanged and a taller leg weighs proportionally more); 0 without gear."""
    if airframe_topology not in GEAR_FRACTION:
        raise ValueError(f"unknown airframe topology {airframe_topology!r}; expected one of {sorted(GEAR_FRACTION)}")
    if gear.kind == "none":
        return 0.0
    if gear.base_leg_height_m <= 0:
        raise ValueError(f"a {gear.kind!r} gear needs a positive base_leg_height_m, got {gear.base_leg_height_m}")
    return GEAR_FRACTION[airframe_topology] * mtow_kg * gear.leg_height_m / gear.base_leg_height_m
