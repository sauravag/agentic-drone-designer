"""The limit loads on a blunt nose (SI, aircraft frame), for the heavier of the sized and the packed aircraft and a
reserve (`nose_checks` uses them).

**The motor.** Its thrust: the kit knows only the match's hardest point (`climb`): its power, speed and throttle. At
full throttle a propeller turns at most 1 / throttle times as fast, so its power is at most 1 / throttle^3 as large. The
thrust is then under that of an ideal propeller, standing still, with that power. It is a bound, deliberately loose
(Task 17b, fault (l), not a fault): the kit does not know the motor's rated current, and hobby speed controllers do not
hold it. On g1 (QAA2814-600KV, 10 x 10 in, 6S; 2026-12-29) it gives 47.0 N; the propeller's table gives 9.3 N at full
throttle held at the rated 19.5 A, and on a full pack without that limit 25.9 N up to 12 m/s, 28.4 N at 16 m/s, and at
most 29.7 N, near 22 m/s, from rest to the dive speed V_D of 25.2 m/s (tests/test_nose_motor_bound.py guards it over
that range). Before that g1 had 21.1 N against 8.1 (2212-1288KV, 8 x 8 in, 3S) and, from 6aedc512, 32.0 against 17.0
(2212-966KV, 10 x 7 in, 4S).

Its torque is the match's own bound (`PropulsionMatch.cruise_torque_bound_nm`, `propulsion.torque_bound`): the most
driving torque its propeller's table holds up to the motor's no-load speed on a full pack, from rest to V_D. The cube
law on the hardest point gave too little (g1: 0.745 N m against the real set's 0.858 near V_D; the builder's guard
d04ec0bb). The gyroscopic moment spins the propeller at that same no-load speed (`cruise_no_load_rpm`), the most it
turns; the cube law's speed is not a bound either. A record without them has both moments said as not checked
(TORQUE_NOT_CHECKED), and every row they load left out of the report, never passed at zero (`nose_checks`). No part of
the nose is sized by the motor: they are of set sizes (`nose_mount.SIZES_BASIS`) and checked under it with the safety
factor.

**The ground.** The nose wheel's loads of 14 CFR 23.499, and the nose slapping down on it: the part of the aircraft's
mass that moves with the nose, at the sink rate of 14 CFR 23.473, stopped by the leg's spring in its travel
(`nose_leg_strength`: the push is the spring's peak and the friction in the leg's bushings). And the whole aircraft
running into something nose first at that same speed, stopped by what is crushed ahead of the firewall
(NOSE_CRUSH_BASIS), whose push is taken to grow evenly too, so to peak at twice its mean. No nose survives running in at
flying speed, and none is checked for it."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.tail_contact import tail_point_of
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME, NoseLeg, nose_leg
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.kit_mass import residual_gear_item
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.fabrication.wheel_loads_basis import (LANDING_DRAG, LANDING_DRAG_BASIS, NOSE_WHEEL_AFT,  # noqa: F401
                                                     NOSE_WHEEL_BASIS, NOSE_WHEEL_SIDE, NOSE_WHEEL_VERTICAL)
from src.tools.fabrication.nose_leg_strength import LegSpring, LegWire, friction_rise, leg_spring, leg_wire
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.fabrication.yaw_inertia import pitch_radius_m
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.aero_model import air_properties
from src.units import G0, MIN_TO_S

RPM_TO_RAD_S: Final[float] = 2.0 * math.pi / MIN_TO_S
NOSE_CRUSH_M: Final[float] = 0.030
NOSE_CRUSH_BASIS: Final[str] = (
    "stand-in, 2026-12-24: 30 mm. With a motor in the nose its hollow plastic spinner, which the build sheet asks for "
    "with at least 40 mm of length, crushed by three quarters; without one half of the 60 mm of soft foam. Neither was "
    "crushed in a test")
WIRES_SHARE: Final[float] = 0.075
WIRES_BASIS: Final[str] = (
    "stand-in, 2026-12-24: the wires and small parts that the packing adds to a kit, its contents and its landing "
    "gear. The two aircraft with wheels have 8.5 and 9.4 %, which this share and RESERVE_KG cover with 124 and "
    "106 g to spare; a test asks for 95")
RESERVE_KG: Final[float] = 0.100  # for what else comes
YAW_RATE_RAD_S: Final[float] = 2.5
YAW_RATE_BASIS: Final[str] = (
    "14 CFR 23.371(a)(2), 1-1-11 edition (historical), read 2026-12-24 (govinfo.gov, sec23-371)")
PROPELLER_SHARE: Final[float] = 0.5
PROPELLER_SHARE_BASIS: Final[str] = (
    "stand-in: half the mass of motor and propeller turns as the propeller, a slender rod. g1's has 0.18 of it")
TORQUE_NOT_CHECKED: Final[str] = (
    "the motor's torque and its propeller's gyroscopic moment, which its propulsion match carries no bound on (a "
    "record sized before 2026-12-29, a motor without its winding's constants, or one that turns past its propeller's "
    "table), and so what they load")


@dataclass(frozen=True)
class MotorLoads:
    thrust_n: float
    torque_nm: float  # 0, with gyro_nm, where the match has no bound on it (`has_torque`): not checked
    gyro_nm: float
    mass_kg: float
    x_m: float
    has_torque: bool = True


@dataclass(frozen=True)
class WheelLoad:
    """A push on the nose wheel's axle: up, along the pod and across it, each of either sign."""

    case: str
    up_n: float
    along_n: float
    across_n: float


@dataclass(frozen=True)
class NoseLoads:
    motor: Optional[MotorLoads]
    leg: Optional[NoseLeg]
    wheel: tuple[WheelLoad, ...]
    run_in_n: float  # all of the aircraft stopped along the pod, at its peak
    stop_ms2: float  # the peak deceleration of what hangs in the nose, in both landing cases
    static_n: float = 0.0  # what the nose wheel carries standing
    spring: Optional[LegSpring] = None
    wire: Optional[LegWire] = None


def _hardest_point(sizing: SizingOutput) -> Optional[tuple[float, float, float]]:
    """(shaft power, rpm, throttle) of the cruise motor's hardest matched point; None without a match."""
    match = sizing.propulsion_match
    points = [] if match is None else [p for p in match.operating_points if p.propulsor == "cruise"]
    if not points:
        return None
    worst = max(points, key=lambda p: p.electrical_power_w * p.motor_efficiency / min(p.throttle, 1.0) ** 3)
    return worst.electrical_power_w * worst.motor_efficiency, worst.rpm, min(worst.throttle, 1.0)


def motor_loads(sizing: SizingOutput, layout: AircraftLayout,
                components: Sequence[PlacedComponent]) -> Optional[MotorLoads]:
    """None without a motor in the nose. Raises `KitUnavailable` for one whose power no match has settled."""
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if motor is None or layout.propeller.is_pusher:
        return None
    point = _hardest_point(sizing)
    if point is None:
        raise KitUnavailable("the design has no matched motor, so what its nose has to hold is not known")
    power_w, rpm, throttle = point
    density, _ = air_properties(0.0)
    disc_m2 = 0.25 * math.pi * layout.propeller.diameter_m**2
    full_w = power_w / throttle**3
    inertia = PROPELLER_SHARE * motor.mass_kg * layout.propeller.diameter_m**2 / 12.0
    thrust_n = (2.0 * density * disc_m2 * full_w**2) ** (1.0 / 3.0)
    bound, spin = torque_bound_nm(sizing), no_load_rpm(sizing)
    if bound is None or spin is None:  # neither moment is known: the rows they load are not checked (`nose_checks`)
        return MotorLoads(thrust_n, 0.0, 0.0, motor.mass_kg, motor.center_m[0], has_torque=False)
    gyro = inertia * spin * RPM_TO_RAD_S * YAW_RATE_RAD_S  # the propeller at its fastest, the bound's own speed
    return MotorLoads(thrust_n, bound, gyro, motor.mass_kg, motor.center_m[0])


def no_load_rpm(sizing: SizingOutput) -> Optional[float]:
    """The cruise motor's no-load speed on a full pack, from its match; None without one."""
    match = sizing.propulsion_match
    return None if match is None else match.cruise_no_load_rpm


def torque_bound_nm(sizing: SizingOutput) -> Optional[float]:
    """The match's bound on the cruise motor's torque; None without one (TORQUE_NOT_CHECKED)."""
    match = sizing.propulsion_match
    return None if match is None else match.cruise_torque_bound_nm


def _balance(sizing: SizingOutput, layout: AircraftLayout, masses: Sequence[mp.MassItem]) -> tuple[float, float]:
    """(centre of gravity, radius of gyration in pitch) of the parts and what is packed, `masses`; what they lack of the
    aircraft's mass is taken to lie as they do. Without any the centre is taken at the wing's aerodynamic centre, a
    little ahead of a balanced design's, and the radius from sizing's pieces."""
    held = [item for item in masses if item.mass_kg > 0.0]
    if held:
        whole = mp.combine(held)
        return whole.cg_m[0], math.sqrt(float(whole.inertia_kgm2[1][1]) / whole.mass_kg)
    radius = pitch_radius_m(sizing, layout)
    return layout.wing.x_ac_m, math.inf if radius is None else radius


def _heaviest_kg(sizing: SizingOutput, held: Sequence[mp.MassItem]) -> float:
    """The heavier of sizing's take-off mass and what is packed, `held` and its wires, and a reserve on top."""
    return max(sizing.mtow_kg, (1.0 + WIRES_SHARE) * sum(item.mass_kg for item in held)) + RESERVE_KG


def _static_share(contacts: Sequence[tuple[float, bool]], x_cg_m: float) -> float:
    """The nose wheel's share of the weight; `contacts`: (station, steerable)."""
    nose = next(x for x, steers in contacts if steers)
    main = next(x for x, steers in contacts if not steers)
    return (main - x_cg_m) / (main - nose)


def nose_loads(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
               settings: FabricationSettings, masses: Sequence[mp.MassItem] = ()) -> NoseLoads:
    """`masses`: the kit's parts and what is packed in it (`_balance`); its landing gear is added here."""
    speed = LANDING_SINK_RATE_FLOOR_MS
    run_in_ms2 = speed**2 / NOSE_CRUSH_M
    prop = layout.propeller
    disc = PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m)
    # On the pod the kit is built on, which the pod search has not written into the sizing yet.
    z_cg = mp.combine([m for m in masses if m.mass_kg > 0.0]).cg_m[2] if any(m.mass_kg > 0.0 for m in masses) else None
    inputs = GearInputs(sizing.launch_method, layout.pod, sizing.mean_chord_m, sizing.wingspan_m,
                        _balance(sizing, layout, masses)[0], disc, tail_point_of(layout, sizing.launch_method),
                        sizing.mtow_kg, z_cg)
    wheels = residual_gear_item(sizing, layout, landing_gear(inputs)) if masses else None
    held = [*masses, *([] if wheels is None else [wheels])]
    heavy = _heaviest_kg(sizing, held)
    x_cg, radius = _balance(sizing, layout, held)
    gear = landing_gear(dataclasses.replace(inputs, x_cg_m=x_cg))
    leg, motor = nose_leg(layout, gear), motor_loads(sizing, layout, components)
    if leg is None:
        return NoseLoads(motor, None, (), heavy * run_in_ms2, run_in_ms2)
    static = heavy * G0 * _static_share([(c.x_m, c.steerable) for c in gear.contacts], x_cg)
    moving = heavy / (1.0 + ((x_cg - leg.x_m) / radius) ** 2)  # what moves with the nose
    spring = leg_spring(moving, speed, static, settings)
    up, slap = NOSE_WHEEL_VERTICAL * static, spring.peak_n * friction_rise(leg, LANDING_DRAG)[0]
    wheel = (WheelLoad("the nose wheel dragged", up, NOSE_WHEEL_AFT * up, 0.0),
             WheelLoad("the nose wheel pushed sideways", up, 0.0, NOSE_WHEEL_SIDE * up),
             WheelLoad("the nose slapping down", slap, LANDING_DRAG * slap, 0.0))
    wire = leg_wire(leg, slap, LANDING_DRAG * slap, settings)
    stop_ms2 = max(run_in_ms2, slap / moving)
    return NoseLoads(motor, leg, wheel, heavy * run_in_ms2, stop_ms2, static, spring, wire)
