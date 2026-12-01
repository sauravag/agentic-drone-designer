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

import logging
import math
from dataclasses import dataclass
from typing import Final, Iterable, NamedTuple, Optional

from src.schemas.propulsion import PropulsionMatch, PropulsorRole
from src.tools.database.packs import loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.layouts import (ROTOR_CLEARANCE_FRACTION, TAIL_BOOM_START_FRACTION, TRACTOR_PROPELLER, BoomSet,
                                      LayoutSpec)
from src.tools.sizing.mass_model import Geometry

logger: logging.Logger = logging.getLogger(__name__)

COPPER_DENSITY_KG_M3: Final[float] = 8_960.0
# Silicone insulation and strand packing on top of the bare copper: a typical 12 AWG silicone lead weighs about
# 1.3 x its copper (estimate, flagged; the routed wiring of Task 5 may refine it).
INSULATION_MASS_FACTOR: Final[float] = 1.3
MM2_TO_M2: Final[float] = 1e-6
POD_CENTRE_FRACTION: Final[float] = 0.5  # the distribution point / battery, fraction of the pod length from the nose
CONDUCTORS_PER_POWER_RUN: Final[int] = 2  # + and -
CONDUCTORS_PER_SERVO_LEAD: Final[int] = 3  # signal, + and - (ESC leads alike)
CONDUCTORS_PER_HARNESS: Final[int] = 4  # e.g. CAN / I2C / UART pairs with power
AILERON_SERVO_COUNT: Final[int] = 2
AILERON_SERVO_SPAN_FRACTION: Final[float] = 0.5  # aileron servos at mid semi-span
TAIL_SERVO_COUNT: Final[int] = 2
PASS0_RUN_CURRENT_A: Final[float] = 30.0  # pass 0 has no matched currents: every power run gauged for 30 A
SIGNAL_AWG: Final[int] = 26


class Gauge(NamedTuple):
    awg: int  # 0 is 1/0, -1 is 2/0 and so on
    area_mm2: float
    ampacity_a: float

    @property
    def mass_kg_per_m(self) -> float:
        return self.area_mm2 * MM2_TO_M2 * COPPER_DENSITY_KG_M3 * INSULATION_MASS_FACTOR


# Copper AWG cross-sections and the conservative "chassis wiring" ampacity (single conductor in free air), as in the
# PowerStream wire-gauge table; ascending current.
AWG_TABLE: Final[tuple[Gauge, ...]] = (
    Gauge(26, 0.129, 2.2), Gauge(22, 0.326, 7.0), Gauge(20, 0.518, 11.0), Gauge(18, 0.823, 16.0),
    Gauge(16, 1.31, 22.0), Gauge(14, 2.08, 32.0), Gauge(12, 3.31, 41.0), Gauge(10, 5.26, 55.0),
    Gauge(8, 8.37, 73.0), Gauge(6, 13.3, 101.0), Gauge(4, 21.2, 135.0), Gauge(2, 33.6, 181.0),
    Gauge(1, 42.4, 211.0), Gauge(0, 53.5, 245.0), Gauge(-1, 67.4, 283.0), Gauge(-2, 85.0, 328.0),
    Gauge(-3, 107.0, 380.0),
)
SIGNAL_GAUGE: Final[Gauge] = next(g for g in AWG_TABLE if g.awg == SIGNAL_AWG)


class WiringError(SizingDivergenceError):
    """A run whose current no gauge in the table carries; the message is user-facing."""


@dataclass(frozen=True)
class WiringGeometry:
    """Run lengths of one sized airframe (m), measured from the pod-centre distribution point."""

    fuselage_length_m: float
    semi_span_m: float
    tail_arm_m: float
    cruise_run_m: float  # to the cruise motor
    lift_run_m: float  # to one lift motor (0 without lift rotors)
    lift_rotor_count: int


def gauge_for(current_a: float, strict: bool = True) -> Gauge:
    """The lightest gauge whose ampacity covers `current_a`. Beyond the table: WiringError, or with `strict` False
    (an intermediate sizing pass, ruling T3-7) the largest gauge, logged; the settled pass is checked strictly."""
    found: Optional[Gauge] = next((g for g in AWG_TABLE if g.ampacity_a >= current_a), None)
    if found is None:
        top: Gauge = AWG_TABLE[-1]
        if not strict:
            logger.info("intermediate pass: a %.0f A run exceeds the ampacity table; booked at the largest gauge",
                        current_a)
            return top
        raise WiringError(f"A {current_a:.0f} A wire run exceeds every gauge in the ampacity table (largest: "
                          f"{top.area_mm2:g} mm², {top.ampacity_a:g} A): split the run or raise the pack voltage")
    return found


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
