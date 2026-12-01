"""Named avionics chosen inside sizing (spec 7.1/7.4, ruling A1). Catalogue rows come from `catalog_rows` (no
database), so every sizing pass can choose them.

- Flight controller (+ Jetson companion): from the design assumptions, as before (`flight_controller_stack`).
- GPS: the lightest; airspeed sensor (when fitted): the lightest installed mass, like-for-like (ruling T3-5).
- RC receiver: `links.select_receiver` (range and protocol). Datalink air unit: `links.select_telemetry`, the least
  installed mass + energy-equivalent mass (ruling T3-9: typical-or-max draw x mission duration / the design's energy
  source's specific energy); an inferred range is noted.
- Power module: the lightest rated for the charged pack voltage and the peak bus current of the matched set. Pass 0
  has no matched set and uses PASS0_BUS_VOLTAGE_V / PASS0_PEAK_CURRENT_A; every converged design is a matched pass.
  A bus above every module (ruling R2) takes the highest-rated module for the low-voltage avionics feed, and a current
  above every module's rating (ruling T3-8) the highest-current module, each with a readable note - never a refusal,
  so no pass of the propulsion loop can refuse on a transient set (ruling T3-7).
  The module sits on the battery lead: in a series hybrid the generator carries its share of the bus, so the module
  sees the deficit above it (as sizing's buffer peak does), the generator taken as sizing sizes it
  (GENERATOR_MARGIN x (the cruise-speed point's electrical power + hotel)). The catalogue ratings are continuous,
  so the current is the highest over the points flown for a duration: the zero-duration installed-peak hover point
  (HOVER_PEAK_POINT, the control-authority margin) is left out (ruling T3-1) and noted when over the rating.
"""

import math
from collections import defaultdict
from typing import Final, Iterable, Optional, TypeVar

from src.schemas.assumptions import DesignAssumptions
from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import AirspeedSensor, Cell, GpsUnit, PowerModule, TelemetryLink
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import OperationalRequirements
from src.tools.database.matcher import flight_controller_stack
from src.tools.database.packs import charged_voltage_v, loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.links import select_receiver, select_telemetry
from src.tools.electrical.wiring_estimate import PASS0_RUN_CURRENT_A
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_profile import GENERATOR_MARGIN
from src.tools.sizing.propulsion_loop import HOVER_PEAK_POINT
from src.units import KWH_TO_J, WH_TO_J

PASS0_BUS_VOLTAGE_V: Final[float] = 6 * 4.2  # pass-0 estimate: a fully charged 6S Li-ion pack
PASS0_PEAK_CURRENT_A: Final[float] = PASS0_RUN_CURRENT_A  # pass-0 estimate, as the wiring's
HV_BUS_NOTE: Final[str] = ("no COTS power module covers the {voltage:g} V bus; builder supplies HV voltage/current "
                           "sensing (price not found)")
OVER_CURRENT_NOTE: Final[str] = ("no catalogue power module carries {current:.0f} A; builder supplies a "
                                 "higher-current sensor (e.g. hall-effect), price not found")
RANGE_INFERRED_NOTE: Final[str] = "range inferred: {name} - {note}"
PEAK_OVER_RATING_NOTE: Final[str] = (
    "the {peak:.0f} A installed-peak hover current briefly exceeds the {module} continuous rating ({rating:g} A); "
    "the module is rated for the continuous flight points")
# Like-for-like airspeed masses (ruling T3-5), from the 3DR CAN Airspeed DLVR row (docs.3dr.com, retrieved
# 2026-12-01): 12.2 g total = sensor 3 g + pitot 3.2 g + tubing. A row whose mass leaves them out gets them added.
DLVR_TOTAL_KG: Final[float] = 0.0122
DLVR_SENSOR_KG: Final[float] = 0.003
PITOT_TUBE_ESTIMATE_KG: Final[float] = 0.0032
PITOT_TUBING_ESTIMATE_KG: Final[float] = DLVR_TOTAL_KG - DLVR_SENSOR_KG - PITOT_TUBE_ESTIMATE_KG
# What a row's `mass_covers` leaves out (an unstated row is taken as complete: nothing to add).
AIRSPEED_ALLOWANCE_KG: Final[dict[str, float]] = {
    "sensor": PITOT_TUBE_ESTIMATE_KG + PITOT_TUBING_ESTIMATE_KG, "sensor+pitot": PITOT_TUBING_ESTIMATE_KG,
    "complete": 0.0, "unstated": 0.0,
}
SECONDS_PER_HOUR: Final[float] = 3_600.0
M_PER_KM: Final[float] = 1_000.0
CRUISE_SPEED_POINT: Final[str] = "Ingress"  # the cruise-speed phase sizing sizes the generator at
_P = TypeVar("_P", GpsUnit, AirspeedSensor, PowerModule)


class PowerModuleError(SizingDivergenceError):
    """The catalogue has no power module at all; the message is user-facing."""


def _lightest(parts: Iterable[_P]) -> _P:
    """Lightest part (ties: lower published power, an unpublished one last, then name)."""
    return min(parts, key=lambda p: (p.mass_kg, p.power_w if p.power_w is not None else math.inf, p.name))


def airspeed_allowance_kg(sensor: AirspeedSensor) -> float:
    """The pitot and tubing mass the row's structured `mass_covers` leaves out (AIRSPEED_ALLOWANCE_KG)."""
    return AIRSPEED_ALLOWANCE_KG[sensor.mass_covers]


def select_airspeed(sensors: Iterable[AirspeedSensor]) -> tuple[AirspeedSensor, float]:
    """(sensor, pitot/tubing allowance kg): the lightest installed sensor, compared like-for-like (ruling T3-5)."""
    chosen: AirspeedSensor = min(sensors, key=lambda s: (s.mass_kg + airspeed_allowance_kg(s),
                                                        s.power_w if s.power_w is not None else math.inf, s.name))
    return chosen, airspeed_allowance_kg(chosen)


def select_power_module(modules: Iterable[PowerModule], bus_voltage_v: float,
                        peak_current_a: float) -> tuple[PowerModule, tuple[str, ...]]:
    """(module, notes): the lightest module rated for the bus voltage and peak current; above every module's voltage
    the highest-rated one with ruling R2's note; a current above every rating the highest-current module with ruling
    T3-8's note. PowerModuleError only for an empty catalogue."""
    candidates: list[PowerModule] = list(modules)
    if not candidates:
        raise PowerModuleError("the catalogue has no power modules")
    if bus_voltage_v > max(m.max_voltage_v for m in candidates):
        top: PowerModule = max(candidates, key=lambda m: (m.max_voltage_v, m.max_current_a, -m.mass_kg))
        return top, (HV_BUS_NOTE.format(voltage=round(bus_voltage_v, 1)),)
    eligible: list[PowerModule] = [m for m in candidates
                                   if m.max_voltage_v >= bus_voltage_v and m.max_current_a >= peak_current_a]
    if not eligible:
        best: PowerModule = max((m for m in candidates if m.max_voltage_v >= bus_voltage_v),
                                key=lambda m: (m.max_current_a, -m.mass_kg))
        return best, (OVER_CURRENT_NOTE.format(current=peak_current_a),)
    return _lightest(eligible), ()


def _cell(match: PropulsionMatch) -> Cell:
    found: Optional[Cell] = next((c for c in catalog_rows("cells") if c.name == match.cell_name), None)
    if found is None:
        raise SizingDivergenceError(f"matched cell {match.cell_name!r} is not in the cells catalogue")
    return found


def _peak_propulsion_w(match: PropulsionMatch, lift_rotor_count: int, include_peak: bool = False) -> float:
    """The largest bus power over the flight points flown for a duration (with `include_peak`, also the zero-duration
    installed-peak hover point): the cruise propulsor plus every lift rotor at the same point."""
    totals: defaultdict[tuple[str, bool], float] = defaultdict(float)
    for point in (p for p in match.operating_points if include_peak or p.flight_point != HOVER_PEAK_POINT):
        count: int = lift_rotor_count if point.propulsor == "lift" else 1
        totals[(point.flight_point, point.sagged)] += count * point.electrical_power_w
    if not totals:
        raise SizingDivergenceError(f"the matched set {match.cell_name} x {match.series}S has no operating points "
                                    "to size the bus current from")
    return max(totals.values())


def generator_share_w(match: PropulsionMatch, hotel_w: float) -> float:
    """A series hybrid's generator output as sizing sizes it: GENERATOR_MARGIN x (cruise-speed power + hotel)."""
    cruise: float = max((p.electrical_power_w for p in match.operating_points
                         if p.flight_point == CRUISE_SPEED_POINT and p.propulsor == "cruise"), default=0.0)
    return GENERATOR_MARGIN * (cruise + hotel_w)


def matched_bus(match: PropulsionMatch, hotel_w: float, lift_rotor_count: int = 0, generator_w: float = 0.0,
                include_peak: bool = False) -> tuple[float, float]:
    """(charged pack voltage, peak continuous battery current) of a matched set: the peak propulsion power plus the
    hotel load, less a hybrid's `generator_w`, on the end-of-reserve loaded voltage (the lowest voltage, so the
    highest current). `include_peak`: the installed-peak hover point too (the instantaneous peak, ruling T3-1)."""
    has_lift: bool = any(p.propulsor == "lift" for p in match.operating_points)
    if has_lift and lift_rotor_count < 1:
        raise ValueError("a matched set with lift rotors needs their count for the bus current")
    cell: Cell = _cell(match)
    loaded: float = loaded_min_voltage_v(cell.chemistry, match.series)
    battery_w: float = max(_peak_propulsion_w(match, lift_rotor_count, include_peak) + hotel_w - generator_w, 0.0)
    return charged_voltage_v(cell, match.series), battery_w / loaded


def _peak_note(module: PowerModule, instant_peak_a: Optional[float]) -> tuple[str, ...]:
    """Ruling T3-1: the installed-peak hover current over the module's continuous rating is shown, not refused."""
    if instant_peak_a is None or instant_peak_a <= module.max_current_a:
        return ()
    return (PEAK_OVER_RATING_NOTE.format(peak=instant_peak_a, module=module.name, rating=module.max_current_a),)


def _range_note(link: TelemetryLink) -> tuple[str, ...]:
    if not link.range_inferred:
        return ()
    return (RANGE_INFERRED_NOTE.format(name=link.name, note=link.range_note or "no published range for this unit"),)


def select_avionics(req: OperationalRequirements, assumptions: DesignAssumptions, bus_voltage_v: float,
                    peak_current_a: float, instant_peak_a: Optional[float] = None,
                    energy_kg_per_w: float = 0.0) -> AvionicsSet:
    """The named avionics for a bus (module docstring). `peak_current_a` is the continuous peak the module is rated
    for; `instant_peak_a` (optional) the installed-peak hover current, noted when it exceeds the rating;
    `energy_kg_per_w` prices a datalink's draw as mass (`energy_kg_per_w`; 0 = the lightest link)."""
    flight_controller, companion = flight_controller_stack(req.flight_controller, req.companion_computer, assumptions)
    module, notes = select_power_module(catalog_rows("power_modules"), bus_voltage_v, peak_current_a)
    peak_note: tuple[str, ...] = () if notes else _peak_note(module, instant_peak_a)  # those notes say it already
    airspeed, allowance = (select_airspeed(catalog_rows("airspeed_sensors")) if req.airspeed_sensor_fitted
                           else (None, 0.0))
    telemetry: TelemetryLink = select_telemetry(req, catalog_rows("telemetry_links"), energy_kg_per_w)
    return AvionicsSet(
        flight_controller=flight_controller, companion_computer=companion,
        gps=_lightest(catalog_rows("gps_units")), airspeed=airspeed, airspeed_allowance_kg=allowance,
        power_module=module, receiver=select_receiver(catalog_rows("rc_receivers"), req.flight_controller),
        telemetry=telemetry, notes=(*notes, *peak_note, *_range_note(telemetry)),
    )


def mission_duration_s(req: OperationalRequirements) -> float:
    """The hotel load's flight time for link pricing: the endurance on station plus the transit out and back."""
    return req.endurance_hours * SECONDS_PER_HOUR + 2.0 * req.combat_radius_km * M_PER_KM / req.cruise_speed_ms


def energy_kg_per_w(req: OperationalRequirements, assumptions: DesignAssumptions,
                    match: Optional[PropulsionMatch], is_hybrid: bool) -> float:
    """Mass of energy source one watt of whole-flight draw costs (ruling T3-9): fuel through the generator's BSFC for
    a hybrid, else the matched cell chemistry's pack specific energy (Li-ion on pass 0)."""
    if is_hybrid:
        specific_j_per_kg: float = KWH_TO_J / assumptions.bsfc_kg_per_kwh
    else:
        chemistry = (match.cell_chemistry or _cell(match).chemistry) if match is not None else "li_ion"
        specific_j_per_kg = assumptions.specific_energy_wh_kg(chemistry) * WH_TO_J
    return mission_duration_s(req) / specific_j_per_kg


def avionics_for_pass(req: OperationalRequirements, assumptions: DesignAssumptions,
                      match: Optional[PropulsionMatch], lift_rotor_count: int, is_hybrid: bool) -> AvionicsSet:
    """The set one sizing pass is frozen with: the pass-0 estimate without a match, else the power module for the
    matched bus (the hotel current counts the other parts' draw and the payload)."""
    cost: float = energy_kg_per_w(req, assumptions, match, is_hybrid)
    estimate: AvionicsSet = select_avionics(req, assumptions, PASS0_BUS_VOLTAGE_V, PASS0_PEAK_CURRENT_A,
                                            energy_kg_per_w=cost)
    if match is None:
        return estimate
    hotel: float = req.payload_power_w + estimate.power_w  # the maximum draw: electrical sizing (T3-9)
    generator: float = generator_share_w(match, hotel) if is_hybrid else 0.0
    voltage, current = matched_bus(match, hotel, lift_rotor_count, generator)
    _, instant = matched_bus(match, hotel, lift_rotor_count, generator, include_peak=True)
    return select_avionics(req, assumptions, voltage, current, instant, cost)
