"""Named avionics chosen inside sizing (spec 7.1/7.4, ruling A1). Catalogue rows come from `catalog_rows` (no
database), so every sizing pass can choose them.

- Flight controller (+ Jetson companion): from the design assumptions, as before (`flight_controller_stack`).
- GPS and airspeed sensor (when fitted): the lightest in the catalogue.
- RC receiver and datalink air unit: `links.select_receiver` / `links.select_telemetry` (range and protocol).
- Power module: the lightest rated for the charged pack voltage and the peak bus current of the matched set. Pass 0
  has no matched set and uses PASS0_BUS_VOLTAGE_V / PASS0_PEAK_CURRENT_A; every converged design is a matched pass.
  A bus above every module (ruling R2) takes the highest-rated module for the low-voltage avionics feed, with a
  readable note; a bus within the modules' voltage whose peak current exceeds every rating is a readable refusal.
  The module sits on the battery lead: in a series hybrid the generator carries its share of the bus, so the module
  sees the deficit above it (as sizing's buffer peak does), the generator taken as sizing sizes it
  (GENERATOR_MARGIN x (the cruise-speed point's electrical power + hotel)). The catalogue ratings are continuous,
  so the current is the highest over the points flown for a duration: the zero-duration installed-peak hover point
  (HOVER_PEAK_POINT, the control-authority margin) is left out (controller's call, flagged for a ruling).
"""

import math
from collections import defaultdict
from typing import Final, Iterable, Optional, TypeVar

from src.schemas.assumptions import DesignAssumptions
from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import AirspeedSensor, Cell, GpsUnit, PowerModule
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

PASS0_BUS_VOLTAGE_V: Final[float] = 6 * 4.2  # pass-0 estimate: a fully charged 6S Li-ion pack
PASS0_PEAK_CURRENT_A: Final[float] = PASS0_RUN_CURRENT_A  # pass-0 estimate, as the wiring's
HV_BUS_NOTE: Final[str] = ("no COTS power module covers the {voltage:g} V bus; builder supplies HV voltage/current "
                           "sensing (price not found)")
CRUISE_SPEED_POINT: Final[str] = "Ingress"  # the cruise-speed phase sizing sizes the generator at
_P = TypeVar("_P", GpsUnit, AirspeedSensor, PowerModule)


class PowerModuleError(SizingDivergenceError):
    """No catalogue power module carries the bus current; the message is user-facing."""


def _lightest(parts: Iterable[_P]) -> _P:
    """Lightest part (ties: lower published power, an unpublished one last, then name)."""
    return min(parts, key=lambda p: (p.mass_kg, p.power_w if p.power_w is not None else math.inf, p.name))


def select_power_module(modules: Iterable[PowerModule], bus_voltage_v: float,
                        peak_current_a: float) -> tuple[PowerModule, tuple[str, ...]]:
    """(module, notes): the lightest module rated for the bus voltage and peak current; above every module's voltage
    the highest-rated one with ruling R2's note; PowerModuleError when the current exceeds every rating."""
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
                                key=lambda m: m.max_current_a)
        raise PowerModuleError(
            f"The {peak_current_a:.0f} A peak bus current on the {bus_voltage_v:.1f} V pack exceeds every catalogue "
            f"power module (the highest rated is {best.name}, {best.max_current_a:g} A): raise the pack voltage to "
            f"lower the current, or fit a higher-rated current sensor")
    return _lightest(eligible), ()


def _cell(match: PropulsionMatch) -> Cell:
    found: Optional[Cell] = next((c for c in catalog_rows("cells") if c.name == match.cell_name), None)
    if found is None:
        raise SizingDivergenceError(f"matched cell {match.cell_name!r} is not in the cells catalogue")
    return found


def _peak_propulsion_w(match: PropulsionMatch, lift_rotor_count: int) -> float:
    """The largest bus power over the flight points flown for a duration: the cruise propulsor plus every lift rotor
    at the same point."""
    totals: defaultdict[tuple[str, bool], float] = defaultdict(float)
    for point in (p for p in match.operating_points if p.flight_point != HOVER_PEAK_POINT):
        count: int = lift_rotor_count if point.propulsor == "lift" else 1
        totals[(point.flight_point, point.sagged)] += count * point.electrical_power_w
    return max(totals.values())


def generator_share_w(match: PropulsionMatch, hotel_w: float) -> float:
    """A series hybrid's generator output as sizing sizes it: GENERATOR_MARGIN x (cruise-speed power + hotel)."""
    cruise: float = max((p.electrical_power_w for p in match.operating_points
                         if p.flight_point == CRUISE_SPEED_POINT and p.propulsor == "cruise"), default=0.0)
    return GENERATOR_MARGIN * (cruise + hotel_w)


def matched_bus(match: PropulsionMatch, hotel_w: float, lift_rotor_count: int = 0,
                generator_w: float = 0.0) -> tuple[float, float]:
    """(charged pack voltage, peak continuous battery current) of a matched set: the peak propulsion power plus the
    hotel load, less a hybrid's `generator_w`, on the end-of-reserve loaded voltage (the lowest voltage, so the
    highest current)."""
    has_lift: bool = any(p.propulsor == "lift" for p in match.operating_points)
    if has_lift and lift_rotor_count < 1:
        raise ValueError("a matched set with lift rotors needs their count for the bus current")
    cell: Cell = _cell(match)
    loaded: float = loaded_min_voltage_v(cell.chemistry, match.series)
    battery_w: float = max(_peak_propulsion_w(match, lift_rotor_count) + hotel_w - generator_w, 0.0)
    return charged_voltage_v(cell, match.series), battery_w / loaded


def select_avionics(req: OperationalRequirements, assumptions: DesignAssumptions, bus_voltage_v: float,
                    peak_current_a: float) -> AvionicsSet:
    """The named avionics for a bus (module docstring)."""
    flight_controller, companion = flight_controller_stack(req.flight_controller, req.companion_computer, assumptions)
    module, notes = select_power_module(catalog_rows("power_modules"), bus_voltage_v, peak_current_a)
    return AvionicsSet(
        flight_controller=flight_controller, companion_computer=companion,
        gps=_lightest(catalog_rows("gps_units")),
        airspeed=_lightest(catalog_rows("airspeed_sensors")) if req.airspeed_sensor_fitted else None,
        power_module=module, receiver=select_receiver(catalog_rows("rc_receivers"), req.flight_controller),
        telemetry=select_telemetry(req, catalog_rows("telemetry_links")), notes=notes,
    )


def avionics_for_pass(req: OperationalRequirements, assumptions: DesignAssumptions,
                      match: Optional[PropulsionMatch], lift_rotor_count: int, is_hybrid: bool) -> AvionicsSet:
    """The set one sizing pass is frozen with: the pass-0 estimate without a match, else the power module for the
    matched bus (the hotel current counts the other parts' draw and the payload)."""
    estimate: AvionicsSet = select_avionics(req, assumptions, PASS0_BUS_VOLTAGE_V, PASS0_PEAK_CURRENT_A)
    if match is None:
        return estimate
    hotel: float = req.payload_power_w + estimate.power_w
    generator: float = generator_share_w(match, hotel) if is_hybrid else 0.0
    voltage, current = matched_bus(match, hotel, lift_rotor_count, generator)
    return select_avionics(req, assumptions, voltage, current)
