"""The FPV drive model: one catalogued motor turning one catalogued propeller on a pack's bus voltage, through a
4-in-1 ESC channel (spec §10.1, §10.3).

It reuses the existing physics unchanged (ruling PF-10): `Propulsor.thrust_n` / `point_for_thrust`, `motor_point` and
the BEMT propeller table for the propeller's diameter, pitch and blade count. The site's air is passed to them by field
name (ruling PF-13). A static point outside the table's rpm range is refused, never extrapolated or held at the table
edge (ruling FR-22): below the table floor (the BEMT Reynolds floor) or above its tip-Mach ceiling.
"""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.fpv_components import FpvMotor, FpvPropeller
from src.schemas.propulsion import OperatingPoint
from src.tools.database.catalog_variants import ESC_EFFICIENCY_SMALL
from src.tools.propulsion.prop_tables import FPV_GRID, PropellerTable, equivalent_density, propeller_table
from src.tools.propulsion.propulsor import Propulsor, rpm_window
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms

STATIC_AIRSPEED_MS: Final[float] = 0.0
# Relative thrust margin below the table's top-rpm thrust at which a static point counts as held at the ceiling:
# `Propulsor.thrust_n` returns exactly the top-rpm thrust there, so this only absorbs float noise.
CEILING_THRUST_RTOL: Final[float] = 1e-9
# Which limit a refused point hit (OutsideTableError.limit).
BELOW_FLOOR: Final[str] = "below table floor"
ABOVE_CEILING: Final[str] = "above table ceiling"
AIR_OFF_TABLE: Final[str] = "air off table"
NO_POINT: Final[str] = "no operating point"


class OutsideTableError(ValueError):
    """A drive point the propeller table cannot evaluate (out of range: never extrapolated); `limit` names which."""

    def __init__(self, limit: str, message: str) -> None:
        super().__init__(message)
        self.limit: str = limit


@dataclass(frozen=True)
class FpvSite:
    rho: float  # kg/m^3
    mu: float  # Pa s
    speed_of_sound_ms: float


def fpv_site(altitude_m: float, isa_offset_c: float) -> FpvSite:
    """The air at an altitude on an ISA day shifted by `isa_offset_c`."""
    rho, mu = air_properties(altitude_m, isa_offset_c)
    return FpvSite(rho=rho, mu=mu, speed_of_sound_ms=speed_of_sound_ms(altitude_m, isa_offset_c))


SEA_LEVEL_SITE: Final[FpvSite] = fpv_site(0.0, 0.0)


def fpv_table(propeller: FpvPropeller) -> PropellerTable:
    """The cached BEMT table for the propeller's diameter, pitch and blade count, on the FPV density axis (FR-26)."""
    return propeller_table(propeller.diameter_m, propeller.pitch_m, propeller.blades, FPV_GRID)


def fpv_propulsor(motor: FpvMotor, propeller: FpvPropeller, bus_voltage_v: float) -> Propulsor:
    """One FPV motor and propeller on `bus_voltage_v`: a lift rotor through a small ESC."""
    return Propulsor(table=fpv_table(propeller), kv=motor.kv, rm_ohm=motor.rm_ohm, i0_a=motor.i0_a,
                     max_current_a=motor.max_current_a, esc_efficiency=ESC_EFFICIENCY_SMALL,
                     bus_voltage_v=bus_voltage_v, role="lift")


def air_on_table(propeller: FpvPropeller, site: FpvSite) -> bool:
    """True when the site's equivalent density lies on the propeller table's density axis."""
    table: PropellerTable = fpv_table(propeller)
    rho_eq: float = equivalent_density(site.rho, site.mu, site.speed_of_sound_ms)
    return table.rho_eq[0] <= rho_eq <= table.rho_eq[-1]


def static_rpm_window(propulsor: Propulsor, site: FpvSite) -> tuple[float, float]:
    """(lowest, highest) static rpm the table covers in the site's air; OutsideTableError when the air is off it."""
    window: Optional[tuple[float, float]] = rpm_window(
        propulsor.table, STATIC_AIRSPEED_MS, rho=site.rho, mu=site.mu, speed_of_sound_ms=site.speed_of_sound_ms)
    if window is None:
        raise OutsideTableError(AIR_OFF_TABLE, "the air lies outside the table's density axis: no static rpm range")
    return window


def static_thrust_n(propulsor: Propulsor, throttle: float, site: FpvSite) -> float:
    """Static thrust (N) at `throttle` x the propulsor's bus voltage. OutsideTableError when the motor cannot spin
    the propeller up to the table's lowest rpm, or would spin it past the table's top rpm."""
    low_rpm, high_rpm = static_rpm_window(propulsor, site)
    thrust: float = propulsor.thrust_n(throttle, STATIC_AIRSPEED_MS, rho=site.rho, mu=site.mu,
                                       speed_of_sound_ms=site.speed_of_sound_ms)
    if thrust <= 0.0:
        raise OutsideTableError(BELOW_FLOOR, f"throttle {throttle:.3g}: the static point is below the table "
                                             f"floor ({low_rpm:.0f} rpm)")
    top_thrust: float = propulsor.installation_factor * propulsor.table.thrust_n(
        high_rpm, STATIC_AIRSPEED_MS, rho=site.rho, mu=site.mu, speed_of_sound_ms=site.speed_of_sound_ms)
    if thrust >= top_thrust * (1.0 - CEILING_THRUST_RTOL):
        raise OutsideTableError(ABOVE_CEILING, f"throttle {throttle:.3g}: the static point is above the table "
                                               f"ceiling ({high_rpm:.0f} rpm)")
    return thrust


def static_point(propulsor: Propulsor, thrust_n: float, site: FpvSite) -> OperatingPoint:
    """The static operating point making `thrust_n` (rpm, current, bus electrical power with the ESC loss);
    OutsideTableError when it is not achievable on the table."""
    point: Optional[OperatingPoint] = propulsor.point_for_thrust(
        "static", thrust_n, STATIC_AIRSPEED_MS, rho=site.rho, mu=site.mu, speed_of_sound_ms=site.speed_of_sound_ms)
    if point is None:
        raise OutsideTableError(NO_POINT, f"no static operating point for {thrust_n:.4g} N on this drive")
    return point


@dataclass(frozen=True)
class FpvDrive:
    """A propulsor plus the throttle mapping: the motor sees `throttle ** throttle_exponent` x the bus voltage (an
    exponent of 1 is the linear PWM assumption; a calibrated drive carries a fitted one, ruling FR-25)."""

    propulsor: Propulsor
    throttle_exponent: float = 1.0

    def __post_init__(self) -> None:
        if not self.throttle_exponent > 0.0:
            raise ValueError(f"throttle_exponent must be positive, got {self.throttle_exponent!r}")

    def voltage_fraction(self, throttle: float) -> float:
        """The fraction of the bus voltage the motor sees at `throttle`."""
        return throttle ** self.throttle_exponent

    def throttle_for(self, voltage_fraction: float) -> float:
        """The throttle at which the motor sees `voltage_fraction` x the bus voltage (inverse of voltage_fraction)."""
        return voltage_fraction ** (1.0 / self.throttle_exponent)


def drive_thrust_n(drive: FpvDrive, throttle: float, site: FpvSite) -> float:
    """Static thrust (N) at `throttle` through the drive's throttle mapping; OutsideTableError off the table."""
    return static_thrust_n(drive.propulsor, drive.voltage_fraction(throttle), site)


def drive_point(drive: FpvDrive, thrust_n: float, site: FpvSite) -> OperatingPoint:
    """The static operating point of the drive making `thrust_n`; OutsideTableError off the table."""
    return static_point(drive.propulsor, thrust_n, site)
