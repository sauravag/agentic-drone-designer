"""Geometric wiring estimate booked by sizing (rulings A2, T5-1): the same run set, gauges, connectors and mass per
metre as the routed wiring (`run_set`), on nominal end positions from the sized geometry, so the estimate differs from
the routed wiring by geometry only.

Nominal positions (x aft of the nose, y to starboard; z is not modelled): the battery and its distribution node (an
in-line power module) and the GPS at the pod centre (POD_CENTRE_FRACTION of the length); the avionics bay (flight
controller, receiver, datalink, companion, and on an HV bus the power module and DC-DC) and the generator
POD_SPREAD_FRACTION of the length aft of it - the expected distance between two parts placed independently along the
pod's constant section (a third of its length; an estimate, since the packer solves the bay and battery for balance);
the payload at the nose bay; the cruise motor at its pod end or boom end; each lift motor its lift run out (fuselage
radius + rotor clearance, then half the boom); the aileron servos at AILERON_SERVO_SPAN_FRACTION of each semi-span; the
tail servos one tail arm aft; the pitot out on the wing (tractor) or at the nose (pusher). Pass 0 (no matched set)
uses the pass-0 currents.
"""

import math
from dataclasses import dataclass
from typing import Final, Iterable, Optional

from src.schemas.avionics_set import AvionicsSet
from src.schemas.propulsion import PropulsionMatch
from src.tools.electrical.ampacity import WiringError
from src.tools.electrical.run_set import (AILERON_SERVO_SPAN_FRACTION, AILERON_SERVOS, BATTERY, CRUISE_MOTOR, DC_DC,
                                          CURRENT_SENSOR, DISTRIBUTION, FLIGHT_CONTROLLER, POWER_MODULE, RunInputs,
                                          Vec3, WireRun,
                                          bus, pm_inline, servo_names, wire_runs)
from src.tools.electrical.supply_rails import UNKNOWN, SupplyRange
from src.tools.aero_cad.layout import FUSELAGE_CONSTANT_SECTION, NOSE_BAY_START_FRACTION
from src.tools.sizing.layouts import (ROTOR_CLEARANCE_FRACTION, TAIL_BOOM_START_FRACTION, TRACTOR_PROPELLER, BoomSet,
                                      LayoutSpec)
from src.tools.sizing.mass_model import Geometry

POD_CENTRE_FRACTION: Final[float] = 0.5  # the battery / distribution node, fraction of the pod length from the nose
DEFAULT_TAIL_SERVOS: Final[tuple[str, ...]] = ("htail_servo", "vtail_servo")  # a geometry without tail surfaces
POD_SPREAD_FRACTION: Final[float] = (FUSELAGE_CONSTANT_SECTION[1] - FUSELAGE_CONSTANT_SECTION[0]) / 3.0
NODE_PARTS: Final[tuple[str, ...]] = (BATTERY, DISTRIBUTION, CURRENT_SENSOR, "gps")
BAY_PARTS: Final[tuple[str, ...]] = (FLIGHT_CONTROLLER, "rc_receiver", "telemetry", "companion_computer", DC_DC,
                                     "generator")


@dataclass(frozen=True)
class WiringGeometry:
    """Run lengths of one sized airframe (m), measured from the pod-centre distribution point."""

    fuselage_length_m: float
    semi_span_m: float
    tail_arm_m: float
    cruise_run_m: float  # to the cruise motor
    lift_run_m: float  # to one lift motor (0 without lift rotors)
    lift_rotor_count: int
    tail_servos: tuple[str, ...] = DEFAULT_TAIL_SERVOS
    pitot_on_wing: bool = True  # tractor: on the wing; pusher: at the nose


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
    tails = tuple(n for t in geom.tail_surfaces for n in servo_names(t.name, t.control, t.is_symmetric))
    return WiringGeometry(geom.fuselage_length_m, geom.wingspan_m / 2, geom.tail_arm_m,
                          _cruise_run_m(geom, boom_list, spec), lift_run, rotor_count if lift_run > 0 else 0,
                          tails or DEFAULT_TAIL_SERVOS, spec.propeller == TRACTOR_PROPELLER)


def lift_names(count: int) -> tuple[str, ...]:
    return tuple(f"vtol_motor_{i}" for i in range(count))


def nominal_positions(g: WiringGeometry, pm_in_bay: bool = False) -> dict[str, Vec3]:
    """Every end part's nominal station (module docstring); `pm_in_bay`: an HV bus's power module (else in-line at
    the battery)."""
    length: float = g.fuselage_length_m
    xc: float = POD_CENTRE_FRACTION * length
    bay: Vec3 = (xc + POD_SPREAD_FRACTION * length, 0.0, 0.0)
    aileron_y: float = AILERON_SERVO_SPAN_FRACTION * g.semi_span_m
    positions: dict[str, Vec3] = {**{name: (xc, 0.0, 0.0) for name in NODE_PARTS},
                                  **{name: bay for name in BAY_PARTS}}
    positions[POWER_MODULE] = bay if pm_in_bay else (xc, 0.0, 0.0)
    positions["payload"] = (NOSE_BAY_START_FRACTION * length, 0.0, 0.0)
    positions[CRUISE_MOTOR] = (xc + g.cruise_run_m, 0.0, 0.0)
    positions["pitot"] = (xc, aileron_y, 0.0) if g.pitot_on_wing else (0.0, 0.0, 0.0)
    for i, name in enumerate(lift_names(g.lift_rotor_count)):
        positions[name] = (xc, g.lift_run_m * (1.0 if i % 2 else -1.0), 0.0)
    for name, sign in zip(AILERON_SERVOS, (1.0, -1.0)):
        positions[name] = (xc, sign * aileron_y, 0.0)
    for name in g.tail_servos:
        positions[name] = (xc + g.tail_arm_m, 0.0, 0.0)
    return positions


def estimated_runs(geometry: WiringGeometry, match: Optional[PropulsionMatch], avionics: AvionicsSet,
                   payload_power_w: float = 0.0, is_hybrid: bool = False,
                   strict: bool = True, payload_supply: SupplyRange = UNKNOWN) -> tuple[WireRun, ...]:
    """The run set on the nominal positions; `strict` as in `run_set.wire_runs` (the settled pass refuses);
    `payload_supply` the payload's input range (ruling F-1)."""
    inputs = RunInputs(match, avionics, payload_power_w, is_hybrid, lift_names(geometry.lift_rotor_count),
                       (*AILERON_SERVOS, *geometry.tail_servos), payload_supply)
    pm_in_bay: bool = not pm_inline(bus(match), avionics)
    return wire_runs(inputs, nominal_positions(geometry, pm_in_bay), strict)


def estimated_wiring_kg(geometry: WiringGeometry, match: Optional[PropulsionMatch], avionics: AvionicsSet,
                        payload_power_w: float = 0.0, is_hybrid: bool = False, strict: bool = True,
                        payload_supply: SupplyRange = UNKNOWN) -> float:
    """Mass of the estimated runs, regulated rails included (module docstring)."""
    total: float = sum(r.mass_kg for r in estimated_runs(geometry, match, avionics, payload_power_w, is_hybrid,
                                                         strict, payload_supply))
    if not math.isfinite(total):
        raise WiringError(f"wiring estimate is not finite for {geometry}")
    return total
