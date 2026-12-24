"""The limit loads on a blunt nose (SI, aircraft frame), from the sized design alone (`nose_checks` uses them).

**The motor.** Nothing in a kit knows the motor's full-throttle thrust, only the match's hardest point (`climb`): its
power, speed and throttle. At full throttle a propeller turns at most 1 / throttle times as fast, so its power is at
most 1 / throttle^3 as large. The thrust is then under that of an ideal propeller, standing still, with that power. On
g1 that gives about 21 N, where the propeller's table gives 8. The checks have the room for it.

**The ground.** The nose wheel's loads of 14 CFR 23.499, and the nose slapping down on it: the part of the aircraft's
mass that moves with the nose, at the sink rate of 14 CFR 23.473, stopped by the bending of the wire. And the whole
aircraft running into something nose first at that same speed. No nose survives running in at flying speed, and none is
checked for it."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME, NoseLeg, nose_leg
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.fabrication.yaw_inertia import pitch_radius_m
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.aero_model import air_properties
from src.units import G0, MIN_TO_S

RPM_TO_RAD_S: Final[float] = 2.0 * math.pi / MIN_TO_S
STOP_M: Final[float] = 0.020
STOP_BASIS: Final[str] = (
    "stand-in, 2026-12-24: the way in which the nose comes to rest at the sink rate, half the 40 mm of the smallest "
    "foam nose block of the foam kits. No figure for a small nose gear was found "
    "(`load_case_basis.GEAR_STROKE_M_BASIS`)")
NOSE_WHEEL_VERTICAL: Final[float] = 2.25
NOSE_WHEEL_AFT: Final[float] = 0.8
NOSE_WHEEL_SIDE: Final[float] = 0.7
NOSE_WHEEL_BASIS: Final[str] = (
    "14 CFR 23.499, 1-1-11 edition (historical), read 2026-12-24 at "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-499.pdf: at the axle "
    "2.25 times the static load on the wheel, and with it 0.8 of that aft, 0.4 of it forward (the aft push is taken "
    "either way) or 0.7 of it sideways")
LANDING_DRAG: Final[float] = 0.25
LANDING_DRAG_BASIS: Final[str] = (
    "14 CFR 23.479(b), 1-1-11 edition (historical), read 2026-12-24 (govinfo.gov, sec23-479): 'the drag loads may not "
    "be less than 25 percent of the maximum vertical ground reactions'. The least it allows; appendix D's spin-up is "
    "not worked out")
YAW_RATE_RAD_S: Final[float] = 2.5
YAW_RATE_BASIS: Final[str] = (
    "14 CFR 23.371(a)(2), 1-1-11 edition (historical), read 2026-12-24 (govinfo.gov, sec23-371)")
PROPELLER_SHARE: Final[float] = 0.5
PROPELLER_SHARE_BASIS: Final[str] = (
    "stand-in: half the mass of motor, propeller and speed controller turns as the propeller, a slender rod. g1's has "
    "0.14 of it, g1_vtail's 0.20")


@dataclass(frozen=True)
class MotorLoads:
    thrust_n: float
    torque_nm: float
    gyro_nm: float
    mass_kg: float
    x_m: float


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
    run_in_n: float  # all of the aircraft stopped along the pod
    stop_ms2: float  # the deceleration in both landing cases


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
    full_w, speed = power_w / throttle**3, rpm / throttle * RPM_TO_RAD_S
    inertia = PROPELLER_SHARE * motor.mass_kg * layout.propeller.diameter_m**2 / 12.0
    thrust_n = (2.0 * density * disc_m2 * full_w**2) ** (1.0 / 3.0)
    return MotorLoads(thrust_n, full_w / speed, inertia * speed * YAW_RATE_RAD_S, motor.mass_kg, motor.center_m[0])


def _moving_mass_kg(sizing: SizingOutput, layout: AircraftLayout, ahead_m: float) -> float:
    """The mass that a push `ahead_m` in front of the centre of gravity has to stop; all of it when nothing says how the
    mass lies."""
    radius = pitch_radius_m(sizing, layout)
    return sizing.mtow_kg if radius is None else sizing.mtow_kg / (1.0 + (ahead_m / radius) ** 2)


def _static_share(contacts: Sequence[tuple[float, bool]], x_cg_m: float) -> float:
    """The nose wheel's share of the weight; `contacts`: (station, steerable)."""
    nose = next(x for x, steers in contacts if steers)
    main = next(x for x, steers in contacts if not steers)
    return (main - x_cg_m) / (main - nose)


def nose_loads(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
               settings: FabricationSettings) -> NoseLoads:
    """The centre of gravity is taken at the wing's aerodynamic centre: a balanced design has it a little behind, which
    puts less on the nose wheel."""
    stop = LANDING_SINK_RATE_FLOOR_MS**2 / (2.0 * STOP_M)
    x_cg, prop = layout.wing.x_ac_m, layout.propeller
    disc = PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m)
    # On the pod the kit is built on, which the pod search has not written into the sizing yet.
    inputs = GearInputs(sizing.launch_method, layout.pod, sizing.mean_chord_m, sizing.wingspan_m, x_cg, disc)
    gear = landing_gear(inputs)
    leg = nose_leg(layout, gear)
    wheel: tuple[WheelLoad, ...] = ()
    if leg is not None:
        static = sizing.mtow_kg * G0 * _static_share([(c.x_m, c.steerable) for c in gear.contacts], x_cg)
        up, slap = NOSE_WHEEL_VERTICAL * static, _moving_mass_kg(sizing, layout, x_cg - leg.x_m) * stop
        wheel = (WheelLoad("the nose wheel dragged", up, NOSE_WHEEL_AFT * up, 0.0),
                 WheelLoad("the nose wheel pushed sideways", up, 0.0, NOSE_WHEEL_SIDE * up),
                 WheelLoad("the nose slapping down", slap, LANDING_DRAG * slap, 0.0))
    return NoseLoads(motor_loads(sizing, layout, components), leg, wheel, sizing.mtow_kg * stop, stop)
