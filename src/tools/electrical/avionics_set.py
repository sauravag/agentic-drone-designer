"""Named avionics chosen inside sizing (spec 7.1/7.4, ruling A1). Catalogue rows come from `catalog_rows` (no
database), so every sizing pass can choose them.

- Flight controller (+ Jetson companion): from the design assumptions, as before (`flight_controller_stack`).
- GPS: the lightest; airspeed sensor (when fitted): the lightest installed mass, like-for-like (ruling T3-5).
- RC receiver: `links.select_receiver` (range and protocol). Datalink air unit: `links.select_telemetry`, the least
  installed mass + energy-equivalent mass (ruling T3-9: typical-or-max draw x the mass sizing books per watt of hotel
  load, `mission_profile.hotel_energy_kg_per_w`, passed in by the solver); an inferred range is noted.
- Power module: among those the flight controller can read (interface vs its power ports, ruling F-2), the lightest
  rated for the charged pack voltage and the peak bus current of the matched set (`battery_points`, shared with the
  wiring's battery lead). Pass 0 has no matched set and uses PASS0_BUS_VOLTAGE_V / PASS0_PEAK_CURRENT_A; every
  converged design is a matched pass.
  A bus above every module (ruling R2) takes the highest-rated module for the low-voltage avionics feed, and a current
  above every module's rating (ruling T3-8) the highest-current module, each with a readable note - never a refusal,
  so no pass of the propulsion loop can refuse on a transient set (ruling T3-7).
  The module sits on the battery lead: in a series hybrid the generator carries its share of the bus, so the module
  sees the deficit above it (as sizing's buffer peak does), the generator taken as sizing sizes it
  (GENERATOR_MARGIN x (the cruise-speed point's electrical power + hotel)). The catalogue ratings are continuous,
  so the current is the highest over the sustained points: the transient points (`is_transient`, e.g. the
  zero-duration installed-peak hover point) are left out (ruling T3-1) and noted when over the rating.
"""

import math
from dataclasses import dataclass, replace
from typing import Final, Iterable, Optional, TypeVar

from src.schemas.assumptions import DesignAssumptions
from src.schemas.avionics_set import (BELOW_MODULE_CELLS_LOADED_NOTE, BELOW_MODULE_CELLS_NOTE, BELOW_MODULE_MINIMUM_NOTE,
                                      HV_BUS_NOTE, LOW_BUS_NOTE, OVER_CURRENT_NOTE,
                                      AvionicsSet,
                                      PowerModuleGap)
from src.schemas.payload_catalog import booked_mass_power
from src.schemas.avionics_catalog import FC_POWER_INTERFACES, label_cells
from src.schemas.components import AirspeedSensor, Cell, GpsUnit, PowerInterface, PowerModule, TelemetryLink
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import OperationalRequirements
from src.tools.database.matcher import flight_controller_stack
from src.tools.database.cell_voltages import LI_ION_LOADED_MIN_V_CELL
from src.tools.database.packs import charged_voltage_v, loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.links import select_receiver, select_telemetry
from src.tools.electrical.ampacity import PASS0_RUN_CURRENT_A
from src.tools.propulsion.match_search import ESC_BURST_DURATION_S
from src.tools.propulsion.match_types import CRUISE_SPEED_POINT
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_profile import generator_power_w
from src.tools.sizing.propulsion_loop import HOVER_PEAK_POINT

PASS0_BUS_VOLTAGE_V: Final[float] = 6 * 4.2  # pass-0 estimate: a fully charged 6S Li-ion pack
PASS0_SERIES: Final[int] = 6  # pass-0 estimate: the 6S Li-ion pack above
PASS0_LOADED_BUS_V: Final[float] = PASS0_SERIES * LI_ION_LOADED_MIN_V_CELL  # pass-0: that pack at its loaded floor
PASS0_PEAK_CURRENT_A: Final[float] = PASS0_RUN_CURRENT_A  # pass-0 estimate, as the wiring's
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
_P = TypeVar("_P", GpsUnit, AirspeedSensor, PowerModule)
ALL_INTERFACES: Final[tuple[PowerInterface, ...]] = ("analog", "i2c", "dronecan")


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


def _readable(modules: Iterable[PowerModule], interfaces: Iterable[PowerInterface]) -> list[PowerModule]:
    """The modules whose interface the flight controller reads (ruling F-2); PowerModuleError when there are none."""
    readable: frozenset[str] = frozenset(interfaces)
    rows: list[PowerModule] = list(modules)
    if not rows:
        raise PowerModuleError("the catalogue has no power modules")
    candidates: list[PowerModule] = [m for m in rows if m.interface in readable]
    if not candidates:
        raise PowerModuleError(f"the catalogue has no power module the flight controller can read "
                               f"({', '.join(sorted(readable))})")
    return candidates


@dataclass(frozen=True)
class PowerModuleChoice:
    """The module chosen, its selection notes, and the gap (None: a catalogue module fits the pack)."""

    module: PowerModule
    notes: tuple[str, ...]
    gap: Optional[PowerModuleGap]


def choose_power_module(modules: Iterable[PowerModule], bus_voltage_v: float, peak_current_a: float,
                        interfaces: Iterable[PowerInterface] = ALL_INTERFACES,
                        loaded_bus_voltage_v: Optional[float] = None,
                        series: Optional[int] = None) -> PowerModuleChoice:
    """The module among those the flight controller reads (`interfaces`, ruling F-2) and rated down to the pack's
    end-of-reserve loaded voltage (`loaded_bus_voltage_v`, ruling K-21; None skips that bound), the lightest rated for
    the charged bus voltage and peak current. Below every module's minimum: the lightest readable one with the
    builder-sensing note (gap "low_bus"); above every module's voltage the highest-rated one with ruling R2's note
    ("hv_bus"); a current above every rating the highest-current module with ruling T3-8's note ("over_current").
    PowerModuleError for a catalogue with no readable module. A module its maker rates by cell count
    (`avionics_catalog.label_cells`) also needs a pack of at least that many cells (`series`; None skips it). When
    the bound turned away the module the choice would otherwise take, a note names it with what its maker states
    (`BELOW_MODULE_MINIMUM_NOTE` for volts, `BELOW_MODULE_CELLS_NOTE` for cells)."""
    rows: list[PowerModule] = list(modules)
    choice: PowerModuleChoice = _choose(rows, bus_voltage_v, peak_current_a, interfaces, loaded_bus_voltage_v, series)
    if loaded_bus_voltage_v is None or choice.gap == "low_bus":  # LOW_BUS_NOTE names the bus already
        return choice
    unbounded: PowerModule = _choose(rows, bus_voltage_v, peak_current_a, interfaces, None, None).module
    if unbounded == choice.module or unbounded.min_voltage_v is None:
        return choice
    return replace(choice, notes=(*choice.notes, _turned_away(unbounded, loaded_bus_voltage_v, series)))


def _turned_away(module: PowerModule, loaded_v: float, series: Optional[int]) -> str:
    """Why `module` is not used, in what its maker states: volts, or a cell count read as volts."""
    cells: Optional[int] = label_cells(module)
    if cells is None:
        return BELOW_MODULE_MINIMUM_NOTE.format(module=module.name, minimum=module.min_voltage_v, loaded=loaded_v)
    if series is None:
        return BELOW_MODULE_CELLS_LOADED_NOTE.format(module=module.name, cells=cells, minimum=module.min_voltage_v,
                                                     loaded=loaded_v)
    return BELOW_MODULE_CELLS_NOTE.format(module=module.name, cells=cells, minimum=module.min_voltage_v,
                                          series=series, loaded=loaded_v)


def _admits(module: PowerModule, loaded_v: Optional[float], series: Optional[int]) -> bool:
    """The module's minimum admits the pack: its loaded voltage (when given) reaches the minimum, and a maker's
    cell-count rating (when the module has one and `series` is given) is met by the pack's cells."""
    cells: Optional[int] = label_cells(module)
    if series is not None and cells is not None and series < cells:
        return False
    return loaded_v is None or module.min_voltage_v is None or loaded_v >= module.min_voltage_v


def _choose(modules: list[PowerModule], bus_voltage_v: float, peak_current_a: float,
            interfaces: Iterable[PowerInterface], loaded_bus_voltage_v: Optional[float],
            series: Optional[int]) -> PowerModuleChoice:
    """`choose_power_module` without the note on a module the bound turned away."""
    readable: list[PowerModule] = _readable(modules, interfaces)
    candidates: list[PowerModule] = [m for m in readable if _admits(m, loaded_bus_voltage_v, series)]
    if not candidates:
        return PowerModuleChoice(_lightest(readable),
                                 (LOW_BUS_NOTE.format(voltage=round(float(loaded_bus_voltage_v), 1)),), "low_bus")
    if bus_voltage_v > max(m.max_voltage_v for m in candidates):
        top: PowerModule = max(candidates, key=lambda m: (m.max_voltage_v, m.max_current_a, -m.mass_kg))
        return PowerModuleChoice(top, (HV_BUS_NOTE.format(voltage=round(bus_voltage_v, 1)),), "hv_bus")
    eligible: list[PowerModule] = [m for m in candidates
                                   if m.max_voltage_v >= bus_voltage_v and m.max_current_a >= peak_current_a]
    if not eligible:
        best: PowerModule = max((m for m in candidates if m.max_voltage_v >= bus_voltage_v),
                                key=lambda m: (m.max_current_a, -m.mass_kg))
        return PowerModuleChoice(best, (OVER_CURRENT_NOTE.format(current=peak_current_a),), "over_current")
    return PowerModuleChoice(_lightest(eligible), (), None)


def _cell(match: PropulsionMatch) -> Cell:
    found: Optional[Cell] = next((c for c in catalog_rows("cells") if c.name == match.cell_name), None)
    if found is None:
        raise SizingDivergenceError(f"matched cell {match.cell_name!r} is not in the cells catalogue")
    return found


def is_transient(flight_point: str, duration_s: Optional[float]) -> bool:
    """Ruling T5-11: a point no longer than the ESC burst window (phase 1's rule); a record without durations treats
    only the installed-peak hover point as one."""
    if duration_s is None:
        return flight_point == HOVER_PEAK_POINT
    return duration_s <= ESC_BURST_DURATION_S


def battery_points(match: PropulsionMatch, hotel_w: float, lift_rotor_count: int,
                   generator_w: float = 0.0) -> tuple[tuple[float, bool], ...]:
    """(battery watts, is transient) per flight point: the cruise propulsor plus every lift rotor at once plus the
    hotel load, less a hybrid's generator share. The one current basis of the power module (`matched_bus`) and the
    battery lead (`run_set`), so both agree by construction (final review M5)."""
    totals: dict[tuple[str, bool], float] = {}
    transient: dict[tuple[str, bool], bool] = {}
    for p in match.operating_points:
        key = (p.flight_point, p.sagged)
        totals[key] = totals.get(key, 0.0) + (lift_rotor_count if p.propulsor == "lift" else 1) * p.electrical_power_w
        transient[key] = is_transient(p.flight_point, p.duration_s)
    if not totals:
        raise SizingDivergenceError(f"the matched set {match.cell_name} x {match.series}S has no operating points "
                                    "to size the bus current from")
    return tuple((max(w + hotel_w - generator_w, 0.0), transient[k]) for k, w in totals.items())


def generator_share_w(match: PropulsionMatch, hotel_w: float) -> float:
    """A series hybrid's generator output as sizing sizes it: GENERATOR_MARGIN x (cruise-speed power + hotel), the
    hotel at the typical (mission-energy) draw as sizing books it (`AvionicsSet.energy_power_w` + payload)."""
    cruise: float = max((p.electrical_power_w for p in match.operating_points
                         if p.flight_point == CRUISE_SPEED_POINT and p.propulsor == "cruise"), default=0.0)
    return generator_power_w(cruise, hotel_w)


def matched_bus(match: PropulsionMatch, hotel_w: float, lift_rotor_count: int = 0, generator_w: float = 0.0,
                include_peak: bool = False) -> tuple[float, float]:
    """(charged pack voltage, peak battery current) of a matched set (`battery_points`) on the end-of-reserve loaded
    voltage (the lowest voltage, so the highest current): the largest sustained point, or with `include_peak` the
    largest over every point including the transients (the instantaneous peak, ruling T3-1)."""
    has_lift: bool = any(p.propulsor == "lift" for p in match.operating_points)
    if has_lift and lift_rotor_count < 1:
        raise ValueError("a matched set with lift rotors needs their count for the bus current")
    cell: Cell = _cell(match)
    loaded: float = loaded_min_voltage_v(cell.chemistry, match.series)
    points = battery_points(match, hotel_w, lift_rotor_count, generator_w)
    peak: float = max(w for w, _ in points)
    sustained: float = max((w for w, transient in points if not transient), default=peak)
    return charged_voltage_v(cell, match.series), (peak if include_peak else sustained) / loaded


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
                    energy_kg_per_w: float = 0.0, loaded_bus_voltage_v: Optional[float] = None,
                    series: Optional[int] = None) -> AvionicsSet:
    """The named avionics for a bus (module docstring). `peak_current_a` is the continuous peak the module is rated
    for; `instant_peak_a` (optional) the installed-peak hover current, noted when it exceeds the rating;
    `energy_kg_per_w` prices a datalink's draw as mass (`energy_kg_per_w`; 0 = the lightest link);
    `loaded_bus_voltage_v` the pack's end-of-reserve loaded voltage, checked against each module's minimum, and
    `series` its cell count, against a maker's cell-count rating."""
    flight_controller, companion = flight_controller_stack(req.flight_controller, req.companion_computer, assumptions)
    choice = choose_power_module(catalog_rows("power_modules"), bus_voltage_v, peak_current_a,
                                 FC_POWER_INTERFACES[req.flight_controller], loaded_bus_voltage_v, series)
    module, notes = choice.module, choice.notes
    peak_note: tuple[str, ...] = () if notes else _peak_note(module, instant_peak_a)  # those notes say it already
    airspeed, allowance = (select_airspeed(catalog_rows("airspeed_sensors")) if req.airspeed_sensor_fitted
                           else (None, 0.0))
    telemetry: TelemetryLink = select_telemetry(req, catalog_rows("telemetry_links"), energy_kg_per_w)
    return AvionicsSet(
        flight_controller=flight_controller, flight_controller_id=req.flight_controller, companion_computer=companion,
        gps=_lightest(catalog_rows("gps_units")), airspeed=airspeed, airspeed_allowance_kg=allowance,
        power_module=module, receiver=select_receiver(catalog_rows("rc_receivers"), req.flight_controller),
        telemetry=telemetry, notes=(*notes, *peak_note, *_range_note(telemetry)),
        builder_supplied_sensing=choice.gap is not None, power_module_gap=choice.gap,
    )


def avionics_for_pass(req: OperationalRequirements, assumptions: DesignAssumptions,
                      match: Optional[PropulsionMatch], lift_rotor_count: int, is_hybrid: bool,
                      energy_kg_per_w: float) -> AvionicsSet:
    """The set one sizing pass is frozen with: the pass-0 estimate without a match, else the power module for the
    matched bus (the hotel current counts the other parts' draw and the payload)."""
    cost: float = energy_kg_per_w  # sizing's own booking per watt (mission_profile.hotel_energy_kg_per_w)
    estimate: AvionicsSet = select_avionics(req, assumptions, PASS0_BUS_VOLTAGE_V, PASS0_PEAK_CURRENT_A,
                                            energy_kg_per_w=cost, loaded_bus_voltage_v=PASS0_LOADED_BUS_V,
                                            series=PASS0_SERIES)
    if match is None:
        return estimate
    payload_w: float = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)[1]
    hotel: float = payload_w + estimate.power_w  # the maximum draw: electrical sizing (T3-9)
    typical: float = payload_w + estimate.energy_power_w  # sizing's generator basis (M5)
    generator: float = generator_share_w(match, typical) if is_hybrid else 0.0
    voltage, current = matched_bus(match, hotel, lift_rotor_count, generator)
    _, instant = matched_bus(match, hotel, lift_rotor_count, generator, include_peak=True)
    loaded: float = loaded_min_voltage_v(_cell(match).chemistry, match.series)
    return select_avionics(req, assumptions, voltage, current, instant, cost, loaded, match.series)
