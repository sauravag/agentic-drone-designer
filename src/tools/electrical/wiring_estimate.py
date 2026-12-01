"""Geometric wiring estimate booked by sizing (ruling A2): run lengths from the fuselage length, semi-span, tail arm
and boom length; power-run gauges from the matched currents (ruling A1). The packer later books the routed wiring
(Task 5) and a test bounds the difference.

Runs, all from a distribution point at the pod centre (where the battery sits):
- power: the cruise ESC run to the cruise motor and one run per lift rotor out to its boom, each a +/- pair gauged
  for the run's peak current on the end-of-reserve (loaded) pack voltage;
- signal: the ESC leads along each power run, the aileron and tail servo leads, and the avionics harness along the
  pod (GPS, airspeed, receiver, datalink, power-module sense), at SIGNAL_AWG.
Connectors and the generator lead of a hybrid are not in the estimate (the routed wiring books them).
"""

import math
from dataclasses import dataclass
from typing import Final, Iterable, Optional

from src.schemas.propulsion import PropulsionMatch, PropulsorRole
from src.tools.database.packs import loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.ampacity import (  # noqa: F401  (re-exported: the table moved to ampacity)
    AWG_TABLE, SIGNAL_AWG, SIGNAL_GAUGE, Gauge, WiringError, gauge_for)
from src.tools.sizing.layouts import (ROTOR_CLEARANCE_FRACTION, TAIL_BOOM_START_FRACTION, TRACTOR_PROPELLER, BoomSet,
                                      LayoutSpec)
from src.tools.sizing.mass_model import Geometry

POD_CENTRE_FRACTION: Final[float] = 0.5  # the distribution point / battery, fraction of the pod length from the nose
CONDUCTORS_PER_POWER_RUN: Final[int] = 2  # + and -
CONDUCTORS_PER_SERVO_LEAD: Final[int] = 3  # signal, + and - (ESC leads alike)
CONDUCTORS_PER_HARNESS: Final[int] = 4  # e.g. CAN / I2C / UART pairs with power
AILERON_SERVO_COUNT: Final[int] = 2
AILERON_SERVO_SPAN_FRACTION: Final[float] = 0.5  # aileron servos at mid semi-span
TAIL_SERVO_COUNT: Final[int] = 2
PASS0_RUN_CURRENT_A: Final[float] = 30.0  # pass 0 has no matched currents: every power run gauged for 30 A


@dataclass(frozen=True)
class WiringGeometry:
    """Run lengths of one sized airframe (m), measured from the pod-centre distribution point."""

    fuselage_length_m: float
    semi_span_m: float
    tail_arm_m: float
    cruise_run_m: float  # to the cruise motor
    lift_run_m: float  # to one lift motor (0 without lift rotors)
    lift_rotor_count: int


def _cruise_run_m(geom: Geometry, booms: Iterable[BoomSet], spec: LayoutSpec) -> float:
    centre: float = POD_CENTRE_FRACTION * geom.fuselage_length_m
    if spec.propeller != "pusher_boom_end":  # nose tractor or pod pusher: a pod end
        return centre if spec.propeller == TRACTOR_PROPELLER else geom.fuselage_length_m - centre
    tail = next((b for b in booms if b.name == "tail_boom"), None)
    if tail is None:
        return geom.fuselage_length_m - centre
    return TAIL_BOOM_START_FRACTION * geom.fuselage_length_m + tail.length_m - centre


def wiring_geometry(geom: Geometry, booms: Iterable[BoomSet], spec: LayoutSpec, rotor_count: int,
                    rotor_diameter_m: float) -> WiringGeometry:
    """Run lengths of a sized airframe; a lift run goes out to its boom (fuselage radius + rotor clearance, as the
    layout places it) and along half the boom."""
    boom_list: list[BoomSet] = list(booms)
    lift = next((b for b in boom_list if b.name == "lift_booms"), None)
    lift_run: float = 0.0
    if lift is not None and rotor_count > 0:
        lateral: float = geom.fuselage_diameter_m / 2 + rotor_diameter_m * (0.5 + ROTOR_CLEARANCE_FRACTION)
        lift_run = lateral + lift.length_m / 2
    return WiringGeometry(geom.fuselage_length_m, geom.wingspan_m / 2, geom.tail_arm_m,
                          _cruise_run_m(geom, boom_list, spec), lift_run, rotor_count if lift_run > 0 else 0)


def _loaded_bus_v(match: PropulsionMatch) -> float:
    chemistry = match.cell_chemistry or next(c.chemistry for c in catalog_rows("cells") if c.name == match.cell_name)
    return loaded_min_voltage_v(chemistry, match.series)


def run_current_a(match: Optional[PropulsionMatch], role: PropulsorRole) -> float:
    """Peak current of one propulsor's power run: its largest electrical power on the loaded pack voltage (pass 0,
    no match: PASS0_RUN_CURRENT_A)."""
    if match is None:
        return PASS0_RUN_CURRENT_A
    powers: list[float] = [p.electrical_power_w for p in match.operating_points if p.propulsor == role]
    return max(powers, default=0.0) / _loaded_bus_v(match)


def estimated_wiring_kg(geometry: WiringGeometry, match: Optional[PropulsionMatch], strict: bool = True) -> float:
    """Copper + insulation mass of the estimated runs (module docstring); `strict` as in `gauge_for`."""
    g = geometry
    power_kg: float = CONDUCTORS_PER_POWER_RUN * (
        g.cruise_run_m * gauge_for(run_current_a(match, "cruise"), strict).mass_kg_per_m
        + (g.lift_rotor_count * g.lift_run_m * gauge_for(run_current_a(match, "lift"), strict).mass_kg_per_m
           if g.lift_rotor_count else 0.0))
    servo_m: float = (g.cruise_run_m + g.lift_rotor_count * g.lift_run_m
                      + AILERON_SERVO_COUNT * AILERON_SERVO_SPAN_FRACTION * g.semi_span_m
                      + TAIL_SERVO_COUNT * g.tail_arm_m)
    signal_m: float = CONDUCTORS_PER_SERVO_LEAD * servo_m + CONDUCTORS_PER_HARNESS * g.fuselage_length_m
    total: float = power_kg + signal_m * SIGNAL_GAUGE.mass_kg_per_m
    if not math.isfinite(total):
        raise WiringError(f"wiring estimate is not finite for {geometry}")
    return total
