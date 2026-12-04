"""Anti-rotation pin chord station (R31, kit-fix rulings K-40 and K-41).

The pin's line starts at PIN_CHORD_FRACTION (70 % chord). Where the root doubler there is too shallow for the
sourced edge distance (`pin_holes`), the kit steps the pin forward PIN_STATION_STEP at a time, past the wing bolt to
PIN_FORWARD_LIMIT, near the section's thickest point, and takes the first station where the root doubler's pin hole
passes edge distance, net section and bearing, and its pin boss, the nut plate and the wiring hole still fit (K-41).
The pin and the wing bolt react the spar's root torque as a couple, so the pin load is the torque over the pin's arm to
the bolt (BOLT_CHORD_FRACTION): a station near the bolt carries a load no rod bears and is skipped; no gap is imposed.
The wing-box plates reach aft of whichever of the pin and the bolt is aftmost (`fuselage_parts`). No station passing
refuses the kit, naming the root doubler, its best e/d and that station; the pod search asks leniently (the best
station's geometry) so a refused pin does not make every pod look infeasible.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Callable, Final, Optional

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.fuselage_parts import mount_stations
from src.tools.fabrication.pin_holes import check_edge_distance
from src.tools.fabrication.rib_outline import Hole
from src.tools.fabrication.tubes import (MIN_WEB_M, PIN_CHORD_FRACTION, KitUnavailable, PinOverload, PinPlan, SparPlan,
                                         pin_for_load)
from src.tools.fabrication.wing_parts import pin_hole_m, root_pin_check, root_pin_outlines, socket_axis_m
from src.tools.fabrication.wing_retention import BOLT_CHORD_FRACTION

PIN_STATION_STEP: Final[float] = 0.05  # K-40: the controller's call, the pin moves forward 5 % chord per step
PIN_FORWARD_LIMIT: Final[float] = 0.20  # K-41: the controller's call, the search's forward end ("about 20 %")
STATION_EPS: Final[float] = 1e-9  # float tolerance on chord fractions
STATION_DECIMALS: Final[int] = 12  # stations are rounded so 0.70 - 3 x 0.05 reads 0.55
ROOT_DOUBLER_LABEL: Final[str] = "WR-01"
PLATE_LABEL: Final[str] = "WM-R"  # the plates mirror: the right one is named
PERCENT: Final[float] = 100.0


@dataclass(frozen=True)
class StationCheck:
    """The root doubler's pin hole at one station: its e/d, and why it is refused (None: it passes)."""

    e_over_d: float
    reason: Optional[str]


def pin_stations() -> tuple[float, ...]:
    """PIN_CHORD_FRACTION, then forward in PIN_STATION_STEP steps to PIN_FORWARD_LIMIT."""
    count = math.floor((PIN_CHORD_FRACTION - PIN_FORWARD_LIMIT) / PIN_STATION_STEP + STATION_EPS)
    return tuple(round(PIN_CHORD_FRACTION - i * PIN_STATION_STEP, STATION_DECIMALS) for i in range(count + 1))


def pin_arm_m(layout: AircraftLayout, joint_y_m: float, fraction: float) -> float:
    """K-41: the pin's arm to the torque-reacting wing bolt at the joint, |pin station - bolt station| x chord."""
    return abs(fraction - BOLT_CHORD_FRACTION) * layout.wing.chord_at(joint_y_m)


def longest_pin_arm_m(layout: AircraftLayout, joint_y_m: float) -> float:
    """The longest arm over `pin_stations` (the lightest pin load any station sees)."""
    return max(pin_arm_m(layout, joint_y_m, fraction) for fraction in pin_stations())


def _percent(fraction: float) -> str:
    return f"{fraction * PERCENT:.0f} %"


def _best(results: list[tuple[PinPlan, StationCheck]]) -> tuple[PinPlan, StationCheck]:
    return max(results, key=lambda r: r[1].e_over_d)  # the first (aftmost) of equals


def _refusal(stations: tuple[float, ...], results: list[tuple[PinPlan, StationCheck]]) -> KitUnavailable:
    pin, best = _best(results)
    return KitUnavailable(
        f"{ROOT_DOUBLER_LABEL}: no anti-rotation pin station from {_percent(stations[0])} to "
        f"{_percent(stations[-1])} chord passes; the best, {_percent(pin.chord_fraction)} chord, gives e/d "
        f"{best.e_over_d:.2f} ({best.reason})"
    )


def _longest_arm_station() -> float:
    return max(pin_stations(), key=lambda f: abs(f - BOLT_CHORD_FRACTION))  # the first of equals


def overload_refusal(overload: PinOverload) -> KitUnavailable:
    """The refusal for a pin no station's load is borne at: the root doubler, the stations searched and the ladder's
    reason at the longest arm (the lightest load), where `kit_spar_plan`'s `plan_spar` sizes it first."""
    stations = pin_stations()
    return KitUnavailable(f"{ROOT_DOUBLER_LABEL}: no anti-rotation pin station from {_percent(stations[0])} to "
                          f"{_percent(stations[-1])} chord bears its load (at the longest arm, "
                          f"{_percent(_longest_arm_station())} chord: {overload})")


def choose_pin_station(torque_nm: float, arm_at: Callable[[float], float], check: Callable[[PinPlan], StationCheck],
                       settings: FabricationSettings, strict: bool = True) -> PinPlan:
    """The pin at the first of `pin_stations` that `check` passes, sized (`pin_for_load`) for torque / arm there; a
    station whose load overloads every rod is skipped. When none passes: `KitUnavailable` with the best station's e/d
    and reason (or, `strict` False, the pin at that best station); naming the root doubler and the ladder's overload
    reason at the longest arm when every station overloads."""
    stations = pin_stations()
    results: list[tuple[PinPlan, StationCheck]] = []
    overloads: list[tuple[float, PinOverload]] = []  # (arm, why)
    for fraction in stations:
        arm = arm_at(fraction)
        try:
            pin = dataclasses.replace(pin_for_load(torque_nm / arm, settings), chord_fraction=fraction)
        except PinOverload as exc:
            overloads.append((arm, exc))
            continue
        result = check(pin)
        if result.reason is None:
            return pin
        results.append((pin, result))
    if not results:
        raise overload_refusal(max(overloads, key=lambda o: o[0])[1])
    if not strict:
        return _best(results)[0]
    raise _refusal(stations, results)


def _former_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """The pin rod runs from the plates out to the root doubler: its x band along the line (rod radius, fit clearance
    and MIN_WEB_M either side) must miss the socket formers' slabs."""
    t = settings.sheet_for("former").thickness_m
    fore, aft, _ = mount_stations(layout, spar)
    xs = [socket_axis_m(layout, y, spar.pin.chord_fraction)[0] for y in (0.0, spar.joint_y_m)]
    band = spar.pin.rod_m / 2.0 + settings.fit_clearance_m + MIN_WEB_M
    for name, x in (("forward", fore), ("aft", aft)):
        if min(xs) - band < x + t and max(xs) + band > x:
            return (f"the anti-rotation pin at {_percent(spar.pin.chord_fraction)} chord runs through the {name} "
                    f"socket former")
    return None


def _plate_socket_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """In the wing-box plates the socket hole is an edge: the pin hole's centre must sit PIN_EDGE_DISTANCE_RATIO pin
    hole diameters from it (at the root plane; the kit's own check on the built plate stays authoritative)."""
    (sx, sz), (px, pz) = socket_axis_m(layout, 0.0), socket_axis_m(layout, 0.0, spar.pin.chord_fraction)
    d = pin_hole_m(spar.pin.rod_m, settings)
    edge = math.hypot(px - sx, pz - sz) - (spar.socket.od_m + settings.fit_clearance_m) / 2.0
    try:
        check_edge_distance(PLATE_LABEL, Hole(px, pz, d), edge)
    except KitUnavailable as exc:
        return f"{exc} to the socket hole"
    return None


def wing_box_pin_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """K-41: why the wing box cannot carry `spar.pin` at its chord station (None when it can). The plates reach aft
    of the pin and the bolt (`fuselage_parts.mount_stations`); the pin rod must clear the socket formers, and the
    plates' pin hole the socket hole."""
    return _former_reason(layout, spar, settings) or _plate_socket_reason(layout, spar, settings)


def place_pin(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
              settings: FabricationSettings, strict: bool = True) -> SparPlan:
    """`spar` with its anti-rotation pin at the first station both the root doubler and the wing box take
    (`choose_pin_station`). The doubler's outlines are built once; each station drills only its pin hole."""
    outlines: tuple[bd.Face, bd.Face] = root_pin_outlines(layout, airfoil, spar, settings)

    def check(pin: PinPlan) -> StationCheck:
        candidate = dataclasses.replace(spar, pin=pin)
        e_over_d, reason = root_pin_check(layout, airfoil, candidate, settings, outlines)
        return StationCheck(e_over_d=e_over_d, reason=reason or wing_box_pin_reason(layout, candidate, settings))

    def arm_at(fraction: float) -> float:
        return pin_arm_m(layout, spar.joint_y_m, fraction)

    return dataclasses.replace(spar, pin=choose_pin_station(torque_nm, arm_at, check, settings, strict))
