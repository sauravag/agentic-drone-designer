"""One FPV part set evaluated at its own MTOW (spec §7.2, the kit-fix K-38 rule; plan Task 10).

The rules run in a fixed order and the first that fails returns its rejection. The structural refusals (hub fit and
calibration) run before the air rule so that a refusal names the real cause first (ruling FR-31):

1. the pack's series count is within the motor's rated cells (RULE_CELLS);
2. the propeller's hub fits the motor's shaft (RULE_HUB, ruling FR-15);
3. the propeller passed its thrust-table gate and the calibration covers it and the motor's family (RULE_CALIBRATION,
   rulings FR-25 and FR-28: an uncalibrated pair is refused naming the gap, never modelled uncalibrated);
4. the site's air, and sea-level ISA air, are on the propeller table's FPV density axis (RULE_AIR, FR-26);
5. full throttle on the CHARGED pack has an operating point (RULE_MOTOR_CURRENT when none exists or its current reaches
   the motor's max) inside the propeller table (RULE_TABLE: never extrapolated);
6. a 4-in-1 ESC and flight controller carry that current per channel (RULE_STACK);
7. the true full-throttle pack current, (4 x rotor bus power + hotel power) / charged pack voltage, is within the
   pack's burst limit where the maker publishes the burst rating AND its duration, else its continuous limit
   (RULE_PACK_C, ruling FR-30). The rotor bus power already carries the ESC loss (`OperatingPoint.electrical_power_w`
   = motor V x I / ESC efficiency), so it is not divided by the efficiency again. The charged voltage is the one the
   full-throttle point is solved on;
8. MTOW = the set's air mass + the payload;
9. hover at W/4 on the nominal pack, also reachable on the sagged pack (RULE_HOVER), with hover tip Mach within
   PROP_TIP_MACH_MAX (RULE_TIP_MACH);
10. the true hover pack current, (4 x hover bus power + hotel power) / SAGGED pack voltage (the end-of-flight worst
    case, ruling FR-32), is within the continuous limit (RULE_PACK_C: hover is sustained);
11. T/W = 4 x full-throttle thrust on the SAGGED pack / (MTOW x G0); that point off the table is RULE_TABLE;
12. flight time = usable energy (after the reserve) / (4 x hover bus power + hotel power).

The current limits (rules 5-7 and 10) are checked in the WORST of the stated site air and sea-level ISA standard air,
and both must pass (USER DECISION 2026-12-05, review I-1): thin air unloads the propeller, so a hot-and-high site is
the best case for current and the same field on a standard day draws more. The performance figures (hover, T/W and
flight time) stay at the stated site.

Left out and reported, never estimated (spec §10 plan calls): wiring mass and any motor mass basis that leaves out the
leads (`FpvEvaluation.left_out`), and the draw of any part whose maker publishes none (`FpvEvaluation.unpowered`).
"""

import functools
from collections import OrderedDict
from dataclasses import dataclass
from typing import Final, Optional, Sequence, TypeVar, Union

from src.schemas.fpv_catalog.motors import motor_mass_basis_note
from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvEsc, FpvFlightController, FpvGps, FpvMotor,
                                        FpvPack, FpvPart, FpvPropeller, FpvReceiver, FpvVtx, hub_fits_shaft)
from src.schemas.fpv_references import CommercialFrame
from src.schemas.fpv_requirements import FpvRequirements
from src.schemas.propulsion import OperatingPoint
from src.tools.database.fpv_seed import FpvCatalog
from src.tools.fpv.calibration import (Calibration, CalibrationSet, calibrated_drive, motor_family,
                                       stored_calibration)
from src.tools.fpv.drive import (SEA_LEVEL_SITE, FpvDrive, FpvSite, OutsideTableError, air_on_table,
                                 drive_thrust_n)
from src.tools.fpv.prop_gate import PropGate, prop_gate
from src.tools.propulsion.match_types import PROP_TIP_MACH_MAX
from src.units import G0, WH_TO_J

__all__ = ["CURRENT_CLAMP_RTOL", "PROP_TIP_MACH_MAX", "ROTORS", "RULE_AIR", "RULE_CALIBRATION", "RULE_CELLS",
           "RULE_HOVER", "RULE_HUB", "RULE_MOTOR_CURRENT", "RULE_NO_ELECTRONICS", "RULE_PACK_C", "RULE_STACK",
           "RULE_TABLE", "RULE_TIP_MACH", "SEA_LEVEL_AIR", "SITE_AIR", "WIRING_LEFT_OUT", "FpvElectronics",
           "FpvEvaluation", "FpvParts", "FpvRejection", "clear_gate_cache", "current_airs", "evaluate_drive",
           "hotel_power_w", "lightest_electronics", "lightest_stack"]

RULE_CELLS: Final[str] = "cells"
RULE_HUB: Final[str] = "hub fit"
RULE_CALIBRATION: Final[str] = "calibration"
RULE_AIR: Final[str] = "air off table"
RULE_MOTOR_CURRENT: Final[str] = "motor current"
RULE_TABLE: Final[str] = "propeller table range"
RULE_STACK: Final[str] = "stack"
RULE_PACK_C: Final[str] = "pack C rating"
RULE_HOVER: Final[str] = "hover"
RULE_TIP_MACH: Final[str] = "hover tip Mach"
RULE_NO_ELECTRONICS: Final[str] = "electronics"

WIRING_LEFT_OUT: Final[str] = "wiring mass: not modelled (spec §10 plan call)"

# The airs the current limits are checked in (USER DECISION 2026-12-05, review I-1).
SITE_AIR: Final[str] = "the stated site air"
SEA_LEVEL_AIR: Final[str] = "sea-level ISA air"

ROTORS: Final[int] = 4
FULL_THROTTLE: Final[float] = 1.0
STATIC_AIRSPEED_MS: Final[float] = 0.0
SECONDS_PER_MINUTE: Final[float] = 60.0
# Full-throttle current at or above max_current_a x (1 - this) means `Propulsor._motor_torque_nm`'s current clamp
# was reached (the motor could not deliver the torque unclamped); the tolerance absorbs float noise only.
CURRENT_CLAMP_RTOL: Final[float] = 1e-6
# `thrust_n` solves the full-throttle rpm by a root search, so solving the point back at that thrust can put the motor
# voltage a few parts in 1e10 over the bus, and `point_for_thrust` would refuse it as unreachable. Measured: 4.8e-10
# for the Hobbywing 2807 1300KV + HQProp 7X3.5X3V1S on a charged 6S pack when the motor's current rating is raised to
# 1000 A (the rating changes the root bracket, hence the noise; the catalogued 56.7 A rating happens to land below the
# bus). The full-throttle point is therefore solved against bus x (1 + this): float noise only.
FULL_THROTTLE_BUS_RTOL: Final[float] = 1e-6
HOVER_POINT: Final[str] = "Hover"
FULL_THROTTLE_POINT: Final[str] = "Full throttle"
GATE_CACHE_SIZE: Final[int] = 64  # propeller gates kept (a handful of propellers per calibration)

PartT = TypeVar("PartT", bound=FpvPart)


@dataclass(frozen=True)
class FpvRejection:
    rule: str  # one of the RULE_* constants
    detail: str


@dataclass(frozen=True)
class FpvElectronics:
    gps: Optional[FpvGps]
    receiver: FpvReceiver
    camera: FpvCamera
    vtx: FpvVtx
    antenna: FpvAntenna

    @property
    def parts(self) -> tuple[FpvPart, ...]:
        fitted: tuple[Optional[FpvPart], ...] = (self.gps, self.receiver, self.camera, self.vtx, self.antenna)
        return tuple(p for p in fitted if p is not None)

    @property
    def mass_kg(self) -> float:
        return sum(p.mass_kg for p in self.parts)


@dataclass(frozen=True)
class FpvParts:
    motor: FpvMotor
    propeller: FpvPropeller
    pack: FpvPack
    esc: FpvEsc
    flight_controller: FpvFlightController
    electronics: FpvElectronics
    frame: CommercialFrame

    @property
    def air_mass_kg(self) -> float:
        """Frame + 4 x (motor + propeller) + ESC + pack + flight controller + electronics (wiring not modelled)."""
        return (self.frame.mass_kg + ROTORS * (self.motor.mass_kg + self.propeller.mass_kg) + self.esc.mass_kg
                + self.pack.mass_kg + self.flight_controller.mass_kg + self.electronics.mass_kg)

    @property
    def names(self) -> tuple[str, ...]:
        parts: tuple[FpvPart, ...] = (self.motor, self.propeller, self.pack, self.esc, self.flight_controller)
        return tuple(p.name for p in parts + self.electronics.parts) + (self.frame.name,)


@dataclass(frozen=True)
class FpvEvaluation:
    parts: FpvParts
    mtow_kg: float
    thrust_to_weight: float  # full throttle on the sagged pack
    flight_time_min: float  # hover, after the battery reserve
    hover: OperatingPoint  # one rotor at W/4 on the nominal pack
    hover_throttle: float  # the stick throttle of that point, through the calibrated throttle exponent
    full_throttle: OperatingPoint  # one rotor at full throttle on the charged pack, in the air drawing most power
    full_throttle_current_a: float  # one motor, charged pack, the worst of the current-check airs (I-1)
    pack_current_a: float  # true battery current at full throttle, charged pack (FR-30), worst air (I-1)
    current_air: str  # the air the full-throttle pack current is worst in: SITE_AIR or SEA_LEVEL_AIR
    pack_current_limit_a: float  # the limit it was checked against
    pack_current_basis: str  # which limit: the burst rating with its duration, or continuous
    hover_pack_current_a: float  # true battery current in hover over the sagged pack voltage (FR-32), worst air
    hotel_power_w: float  # published draws + payload power
    unpowered: tuple[str, ...]  # parts whose draw is unpublished: left out of hotel power, never estimated
    left_out: tuple[str, ...]  # other items not modelled (wiring; motor mass basis), reported never estimated


@dataclass(frozen=True)
class _Hotel:
    power_w: float
    unpowered: tuple[str, ...]


def _lightest(rows: Sequence[PartT]) -> Optional[PartT]:
    return min(rows, key=lambda r: (r.mass_kg, r.name), default=None)


def _lightest_video(catalog: FpvCatalog) -> Optional[tuple[FpvVtx, FpvAntenna]]:
    """The lightest VTX and antenna pair whose antenna connector is the VTX's."""
    pairs = [(v, a) for v in catalog.vtxs for a in catalog.antennas if a.connector == v.antenna_connector]
    return min(pairs, key=lambda p: (p[0].mass_kg + p[1].mass_kg, p[0].name, p[1].name), default=None)


def lightest_electronics(catalog: FpvCatalog, gps_fitted: bool) -> Union[FpvElectronics, FpvRejection]:
    """The lightest part in each role (GPS only when fitted), the antenna's connector equal to the VTX's."""
    gps: Optional[FpvGps] = _lightest(catalog.gps_units) if gps_fitted else None
    receiver, camera = _lightest(catalog.receivers), _lightest(catalog.cameras)
    video = _lightest_video(catalog)
    missing: list[str] = ["GPS"] if gps_fitted and gps is None else []
    missing += [role for role, part in (("receiver", receiver), ("camera", camera),
                                        ("VTX and antenna with matching connectors", video)) if part is None]
    if missing or receiver is None or camera is None or video is None:
        return FpvRejection(RULE_NO_ELECTRONICS, f"no catalogued {', '.join(missing)}")
    return FpvElectronics(gps=gps, receiver=receiver, camera=camera, vtx=video[0], antenna=video[1])


def _rated_for(part: Union[FpvMotor, FpvEsc, FpvFlightController], series: int) -> bool:
    return part.cells_min <= series <= part.cells_max


def lightest_stack(catalog: FpvCatalog, series: int,
                   channel_current_a: float) -> Union[tuple[FpvEsc, FpvFlightController], FpvRejection]:
    """The lightest 4-in-1 ESC and flight controller, both rated for `series` cells, on the same mount pattern, the
    ESC's per-channel continuous current at least `channel_current_a`."""
    pairs = [(e, f) for e in catalog.escs if _rated_for(e, series) and e.continuous_current_a >= channel_current_a
             for f in catalog.flight_controllers if _rated_for(f, series) and f.mount_pattern == e.mount_pattern]
    if not pairs:
        return FpvRejection(RULE_STACK, f"no 4-in-1 ESC rated for {series}S with at least {channel_current_a:.1f} A "
                                        f"continuous per channel shares a mount pattern with a flight controller "
                                        f"rated for {series}S")
    return min(pairs, key=lambda p: (p[0].mass_kg + p[1].mass_kg, p[0].name, p[1].name))


def hotel_power_w(fc: FpvFlightController, electronics: FpvElectronics,
                  payload_power_w: float) -> tuple[float, tuple[str, ...]]:
    """(published draws + payload power, the names of parts whose draw is unpublished). The VTX counts at its top
    power level (ruling FR-19); an unpublished draw is listed, never estimated."""
    sensors: tuple[Optional[Union[FpvGps, FpvReceiver, FpvCamera]], ...] = (
        electronics.gps, electronics.receiver, electronics.camera)
    draws: list[tuple[str, Optional[float]]] = [(fc.name, fc.power_w)]
    draws += [(p.name, p.power_w) for p in sensors if p is not None]
    draws.append((electronics.vtx.name, electronics.vtx.max_level_power_w))
    published: float = sum(w for _, w in draws if w is not None)
    return published + payload_power_w, tuple(name for name, w in draws if w is None)


@dataclass(frozen=True)
class _GateEntry:
    """A cached gate with strong references to the catalogue and calibration it was computed on: while the entry is
    held their ids cannot be reused by another object, and both are immutable, so a hit can never be stale."""

    catalog: FpvCatalog
    calibration: Calibration
    gate: PropGate


# Keyed on object identity (no hashing of the whole catalogue per call); bounded, least recently used dropped first.
_GATE_CACHE: "OrderedDict[tuple[str, int, int], _GateEntry]" = OrderedDict()


def _cached_gate(propeller_name: str, catalog: FpvCatalog, calibration: Calibration) -> PropGate:
    """The propeller's gate, computed once per (propeller, catalogue object, calibration object) (review M-8)."""
    key: tuple[str, int, int] = (propeller_name, id(catalog), id(calibration))
    entry: Optional[_GateEntry] = _GATE_CACHE.get(key)
    if entry is not None and entry.catalog is catalog and entry.calibration is calibration:
        _GATE_CACHE.move_to_end(key)
        return entry.gate
    gate: PropGate = prop_gate(propeller_name, catalog, calibration)
    _GATE_CACHE[key] = _GateEntry(catalog, calibration, gate)
    while len(_GATE_CACHE) > GATE_CACHE_SIZE:
        _GATE_CACHE.popitem(last=False)
    return gate


# The stored calibration, built once: the gate cache keys on the calibration object, and `stored_calibration()` builds
# a new (equal) object on every call.
_default_calibration = functools.cache(stored_calibration)


def clear_gate_cache() -> None:
    """Forget every cached gate (tests that swap `prop_gate`)."""
    _GATE_CACHE.clear()


def _pairing_rejection(motor: FpvMotor, propeller: FpvPropeller, pack: FpvPack, catalog: FpvCatalog,
                       calibration: Calibration) -> Optional[FpvRejection]:
    """Rules 1-3 (the gate part): cells, hub fit and the propeller's gate."""
    if not _rated_for(motor, pack.series):
        return FpvRejection(RULE_CELLS, f"{pack.name} is {pack.series}S; {motor.name} is rated "
                                        f"{motor.cells_min}-{motor.cells_max}S")
    if not hub_fits_shaft(propeller, motor):
        return FpvRejection(RULE_HUB, f"{propeller.name} hub fits a {propeller.hub_shaft_mm:g} mm shaft; "
                                      f"{motor.name} has a {motor.shaft_diameter_mm:g} mm shaft")
    gate = _cached_gate(propeller.name, catalog, calibration)
    if not gate.passed:
        return FpvRejection(RULE_CALIBRATION, f"{propeller.size_class_in}-inch propeller {propeller.name} is not "
                                              f"offered (no calibrated propeller, rulings FR-25/FR-28): {gate.reason}")
    return None


@dataclass(frozen=True)
class _Drives:
    """The calibrated drive on the charged, nominal and sagged pack."""

    charged: FpvDrive
    nominal: FpvDrive
    sagged: FpvDrive


def _calibration_gap(motor: FpvMotor, propeller: FpvPropeller, calibration: CalibrationSet) -> Optional[str]:
    """Why the calibration cannot drive this pair (no KV in the motor name, no factors for the propeller or no terms
    for the motor's family), or None. Checked up front so an unrelated table error is never read as "uncalibrated"."""
    try:
        family: str = motor_family(motor.name)
    except ValueError as error:
        return str(error)
    missing: list[str] = [] if calibration.prop(propeller.name) is not None else [f"propeller {propeller.name!r}"]
    missing += [] if calibration.drive(family) is not None else [f"motor family {family!r}"]
    return f"no calibration for {' or '.join(missing)}" if missing else None


def _calibrated_drives(motor: FpvMotor, propeller: FpvPropeller, pack: FpvPack,
                       calibration: CalibrationSet) -> Union[_Drives, FpvRejection]:
    gap: Optional[str] = _calibration_gap(motor, propeller, calibration)
    if gap is not None:
        return FpvRejection(RULE_CALIBRATION, f"{motor.name} + {propeller.name}: {gap}")
    return _Drives(*(calibrated_drive(motor, propeller, volts, calibration)
                     for volts in (pack.charged_voltage_v, pack.nominal_voltage_v, pack.sagged_voltage_v)))


@dataclass(frozen=True)
class _Air:
    label: str  # SITE_AIR or SEA_LEVEL_AIR
    site: FpvSite


@dataclass(frozen=True)
class _AirPoint:
    air: str
    point: OperatingPoint


def current_airs(site: FpvSite) -> tuple[tuple[str, FpvSite], ...]:
    """(label, air) pairs the current limits are checked in: the stated site and sea-level ISA standard air, the worst
    deciding (USER DECISION 2026-12-05, review I-1); one pair when the stated site is sea-level ISA."""
    sea: tuple[str, FpvSite] = (SEA_LEVEL_AIR, SEA_LEVEL_SITE)
    return (sea,) if site == SEA_LEVEL_SITE else ((SITE_AIR, site), sea)


def _airs(site: FpvSite) -> tuple[_Air, ...]:
    return tuple(_Air(label, air) for label, air in current_airs(site))


def _in_air(rejection: FpvRejection, air: _Air) -> FpvRejection:
    """The rejection with the air it was found in appended (a new object; the input is unchanged)."""
    return FpvRejection(rejection.rule, f"{rejection.detail} (in {air.label})")


def _site_kwargs(site: FpvSite) -> dict[str, float]:
    return {"rho": site.rho, "mu": site.mu, "speed_of_sound_ms": site.speed_of_sound_ms}


def _full_throttle(drive: FpvDrive, motor: FpvMotor, site: FpvSite) -> Union[OperatingPoint, FpvRejection]:
    """Rule 5: the full-throttle point on the charged pack, refused at the motor's current clamp or off the table."""
    try:
        thrust: float = drive_thrust_n(drive, FULL_THROTTLE, site)
    except OutsideTableError as error:
        return FpvRejection(RULE_TABLE, f"full throttle on the charged pack: {error}")
    point: Optional[OperatingPoint] = drive.propulsor.point_for_thrust(
        FULL_THROTTLE_POINT, thrust, STATIC_AIRSPEED_MS, **_site_kwargs(site),
        bus_voltage_v=drive.propulsor.bus_voltage_v * (1.0 + FULL_THROTTLE_BUS_RTOL))
    if point is None:
        return FpvRejection(RULE_MOTOR_CURRENT, f"no full-throttle point on the charged pack for {motor.name} at "
                                                f"{thrust:.3g} N (over its {motor.max_current_a:g} A max current, "
                                                f"above the bus voltage or outside the propeller table)")
    if point.current_a >= motor.max_current_a * (1.0 - CURRENT_CLAMP_RTOL):
        return FpvRejection(RULE_MOTOR_CURRENT, f"full throttle on the charged pack draws {point.current_a:.1f} A "
                                                f"against {motor.name}'s {motor.max_current_a:g} A max current")
    return point


def _full_throttle_points(drive: FpvDrive, motor: FpvMotor,
                          airs: tuple[_Air, ...]) -> Union[tuple[_AirPoint, ...], FpvRejection]:
    """Rule 5 in every current-check air: a refusal in any one of them refuses the set."""
    points: list[_AirPoint] = []
    for air in airs:
        found = _full_throttle(drive, motor, air.site)
        if isinstance(found, FpvRejection):
            return _in_air(found, air)
        points.append(_AirPoint(air.label, found))
    return tuple(points)


def _battery_current_a(rotor_bus_power_w: float, hotel_w: float, volts: float) -> float:
    """True pack current: four rotors' bus power (ESC loss included) plus the hotel load, over the pack voltage."""
    return (ROTORS * rotor_bus_power_w + hotel_w) / volts


def _full_throttle_limit(pack: FpvPack) -> tuple[float, str]:
    """The full-throttle (burst) pack limit and its basis: the burst rating only with its published duration."""
    if pack.max_burst_a is not None:
        return pack.max_burst_a, f"burst {pack.burst_c:g}C for {pack.burst_duration_s:g} s"
    unused: str = "" if pack.burst_c is None else f"; burst {pack.burst_c:g}C unused: no published duration"
    return pack.max_continuous_a, f"continuous {pack.continuous_c:g}C{unused}"


def _hover(drives: _Drives, weight_n: float, site: FpvSite) -> Union[OperatingPoint, FpvRejection]:
    """Rule 9: hover at W/4 on the nominal pack, also reachable on the sagged pack, tip Mach within the limit."""
    thrust: float = weight_n / ROTORS
    point: Optional[OperatingPoint] = drives.nominal.propulsor.point_for_thrust(
        HOVER_POINT, thrust, STATIC_AIRSPEED_MS, **_site_kwargs(site))
    sagged: Optional[OperatingPoint] = drives.sagged.propulsor.point_for_thrust(
        HOVER_POINT, thrust, STATIC_AIRSPEED_MS, **_site_kwargs(site), sagged=True)
    for pack_state, solved in (("nominal", point), ("sagged", sagged)):
        if solved is None:
            return FpvRejection(RULE_HOVER, f"no hover point for {thrust:.3g} N per rotor on the {pack_state} pack "
                                            f"(outside the propeller table, over the motor's max current or above "
                                            f"the bus voltage)")
    assert point is not None  # narrowed by the loop above
    if point.tip_mach > PROP_TIP_MACH_MAX:
        return FpvRejection(RULE_TIP_MACH, f"hover tip Mach {point.tip_mach:.3f} is above {PROP_TIP_MACH_MAX:g}")
    return point


def _worst_hover_current(drives: _Drives, weight_n: float, pack: FpvPack, hotel: _Hotel,
                         airs: tuple[_Air, ...]) -> Union[float, FpvRejection]:
    """Rule 10 in every current-check air: the worst true hover pack current over the sagged pack voltage (FR-32),
    refused above the continuous limit. The hover point is solved through `_hover` in each air, so its reachability
    and tip-Mach rules run there too; a refusal from any air carries that air's label (rereview minor 1)."""
    worst: float = 0.0
    for air in airs:
        hover = _hover(drives, weight_n, air.site)
        if isinstance(hover, FpvRejection):
            return _in_air(hover, air)
        current_a: float = _battery_current_a(hover.electrical_power_w, hotel.power_w, pack.sagged_voltage_v)
        if current_a > pack.max_continuous_a:
            return FpvRejection(RULE_PACK_C, f"{pack.name}: {current_a:.1f} A in hover is above its "
                                             f"{pack.max_continuous_a:.1f} A continuous rating (in {air.label})")
        worst = max(worst, current_a)
    return worst


def _left_out(parts: FpvParts) -> tuple[str, ...]:
    note: Optional[str] = motor_mass_basis_note(parts.motor.name)
    return (WIRING_LEFT_OUT,) + (() if note is None else (f"{parts.motor.name} mass: {note}",))


@dataclass(frozen=True)
class _Electrical:
    """Rules 5-7 passed in every current-check air: the set with its stack, the hotel load, the full-throttle point
    drawing the most power and the worst motor current (review I-1)."""

    parts: FpvParts
    hotel: _Hotel
    full: _AirPoint
    motor_current_a: float


def _performance(electrical: _Electrical, drives: _Drives, req: FpvRequirements, site: FpvSite,
                 airs: tuple[_Air, ...], reserve_fraction: float) -> Union[FpvEvaluation, FpvRejection]:
    """Rules 8-12 at the set's own MTOW: hover, T/W and flight time at the stated site, the hover pack current in the
    worst current-check air."""
    parts, hotel, full = electrical.parts, electrical.hotel, electrical.full.point
    pack: FpvPack = parts.pack
    mtow_kg: float = parts.air_mass_kg + req.payload_mass_kg
    hover = _hover(drives, mtow_kg * G0, site)
    if isinstance(hover, FpvRejection):
        return hover
    hover_pack_a = _worst_hover_current(drives, mtow_kg * G0, pack, hotel, airs)
    if isinstance(hover_pack_a, FpvRejection):
        return hover_pack_a
    try:
        sagged_thrust: float = drive_thrust_n(drives.sagged, FULL_THROTTLE, site)
    except OutsideTableError as error:
        return FpvRejection(RULE_TABLE, f"full throttle on the sagged pack: {error}")
    limit_a, basis = _full_throttle_limit(pack)
    usable_j: float = pack.capacity_wh * WH_TO_J * (1.0 - reserve_fraction)
    return FpvEvaluation(
        parts=parts, mtow_kg=mtow_kg, thrust_to_weight=ROTORS * sagged_thrust / (mtow_kg * G0),
        flight_time_min=usable_j / (ROTORS * hover.electrical_power_w + hotel.power_w) / SECONDS_PER_MINUTE,
        hover=hover, hover_throttle=drives.nominal.throttle_for(hover.throttle), full_throttle=full,
        full_throttle_current_a=electrical.motor_current_a,
        pack_current_a=_battery_current_a(full.electrical_power_w, hotel.power_w, pack.charged_voltage_v),
        current_air=electrical.full.air, pack_current_limit_a=limit_a, pack_current_basis=basis,
        hover_pack_current_a=hover_pack_a, hotel_power_w=hotel.power_w, unpowered=hotel.unpowered,
        left_out=_left_out(parts))


def _full_throttle_pack_rejection(pack: FpvPack, full: _AirPoint, hotel: _Hotel) -> Optional[FpvRejection]:
    """Rule 7: the true full-throttle pack current against the burst (with duration) or continuous limit."""
    current_a: float = _battery_current_a(full.point.electrical_power_w, hotel.power_w, pack.charged_voltage_v)
    limit_a, basis = _full_throttle_limit(pack)
    if current_a <= limit_a:
        return None
    return FpvRejection(RULE_PACK_C, f"{pack.name}: {current_a:.1f} A at full throttle is above its {limit_a:.1f} A "
                                     f"limit ({basis}; in {full.air})")


def _air_off_table(propeller: FpvPropeller, airs: tuple[_Air, ...]) -> Optional[FpvRejection]:
    """Rule 4 in every current-check air."""
    off: Optional[_Air] = next((air for air in airs if not air_on_table(propeller, air.site)), None)
    if off is None:
        return None
    return FpvRejection(RULE_AIR, f"{off.label} lies outside {propeller.name}'s table density axis")


def _electrical(motor: FpvMotor, propeller: FpvPropeller, pack: FpvPack, frame: CommercialFrame,
                electronics: FpvElectronics, catalog: FpvCatalog, req: FpvRequirements, charged: FpvDrive,
                airs: tuple[_Air, ...]) -> Union[_Electrical, FpvRejection]:
    """Rules 5-7 in every current-check air: the stack is sized on the worst motor current and the pack checked on
    the full-throttle point drawing the most power (review I-1)."""
    points = _full_throttle_points(charged, motor, airs)
    if isinstance(points, FpvRejection):
        return points
    motor_worst: _AirPoint = max(points, key=lambda found: found.point.current_a)
    stack = lightest_stack(catalog, pack.series, motor_worst.point.current_a)
    if isinstance(stack, FpvRejection):
        return FpvRejection(stack.rule, f"{stack.detail} (in {motor_worst.air})")
    parts = FpvParts(motor=motor, propeller=propeller, pack=pack, esc=stack[0], flight_controller=stack[1],
                     electronics=electronics, frame=frame)
    hotel = _Hotel(*hotel_power_w(stack[1], electronics, req.payload_power_w))
    full: _AirPoint = max(points, key=lambda found: found.point.electrical_power_w)
    rejection = _full_throttle_pack_rejection(pack, full, hotel)
    if rejection is not None:
        return rejection
    return _Electrical(parts, hotel, full, motor_worst.point.current_a)


def evaluate_drive(motor: FpvMotor, propeller: FpvPropeller, pack: FpvPack, frame: CommercialFrame,
                   electronics: FpvElectronics, catalog: FpvCatalog, req: FpvRequirements, site: FpvSite,
                   reserve_fraction: float,
                   calibration: Optional[Calibration] = None) -> Union[FpvEvaluation, FpvRejection]:
    """The set's performance at its own MTOW, or the first rule it fails (module docstring). `calibration` defaults
    to the stored fit; its gate decides whether the propeller is offered and its final set drives the model."""
    calibration = _default_calibration() if calibration is None else calibration
    rejection: Optional[FpvRejection] = _pairing_rejection(motor, propeller, pack, catalog, calibration)
    if rejection is not None:
        return rejection
    drives = _calibrated_drives(motor, propeller, pack, calibration.final)
    if isinstance(drives, FpvRejection):
        return drives
    airs: tuple[_Air, ...] = _airs(site)
    rejection = _air_off_table(propeller, airs)
    if rejection is not None:
        return rejection
    electrical = _electrical(motor, propeller, pack, frame, electronics, catalog, req, drives.charged, airs)
    if isinstance(electrical, FpvRejection):
        return electrical
    return _performance(electrical, drives, req, site, airs, reserve_fraction)
