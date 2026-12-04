"""Anti-rotation pin chord station (R31, kit-fix rulings K-40, K-41 and K-43, Task 7 fix round 1).

The pin's line starts at PIN_CHORD_FRACTION (70 % chord). Where the root doubler there is too shallow for the
sourced edge distance (`pin_holes`), the kit steps the pin forward PIN_STATION_STEP at a time, past the wing bolt to
PIN_FORWARD_LIMIT, near the section's thickest point, and takes the first station where the FINISHED root doubler
(its wiring and lightening holes kept out of the pin's circle) passes edge distance, net section, tear-out and bearing,
its wing bolt hole bears the couple, its pin boss and nut plate fit, and the wing-box plates (rim, bottom, aft end,
socket and bolt holes) take the pin too. The root torque is reacted by the pin against whichever of the wing bolt
(K-41) and the spar is nearer (m2), so the pin load is the torque over that lever: a station near the bolt or on the
spar carries a load no rod bears and is skipped; no gap is imposed. No station passing refuses the kit, naming the root
doubler, its best e/d and that station; the pod search asks leniently (the best station's geometry) so a refused pin
does not make every pod look infeasible. One search per (layout, airfoil, spar, torque, settings) is cached and both
asks read it (K-43), `strict` applied after the lookup.
"""

import dataclasses
import math
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Final, Hashable, Optional

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.fuselage_parts import fuselage_parts, mount_stations
from src.tools.fabrication.tubes import (MIN_WEB_M, NO_PLATE_LOADS, PIN_CHORD_FRACTION, KitUnavailable, PinOverload,
                                         PinPlan, SparPlan, pin_for_load)
from src.tools.fabrication.wing_parts import root_pin_check, root_pin_outlines, socket_axis_m
from src.tools.fabrication.wing_retention import BOLT_CHORD_FRACTION

PIN_STATION_STEP: Final[float] = 0.05  # K-40: the controller's call, the pin moves forward 5 % chord per step
PIN_FORWARD_LIMIT: Final[float] = 0.20  # K-41: the controller's call, the search's forward end ("about 20 %")
STATION_EPS: Final[float] = 1e-9  # float tolerance on chord fractions
STATION_DECIMALS: Final[int] = 12  # stations are rounded so 0.70 - 3 x 0.05 reads 0.55
ROOT_DOUBLER_LABEL: Final[str] = "WR-01"
PLATE_LABEL_PREFIX: Final[str] = "WM-"  # the wing-box plates and their bosses (`fuselage_parts`)
PERCENT: Final[float] = 100.0
# K-43: a pod search probes some hundred layouts per design (stations x pods); the oldest searches are dropped beyond.
STATION_CACHE_SIZE: Final[int] = 512


@dataclass(frozen=True)
class StationCheck:
    """The root doubler's pin hole at one station: its e/d, and why it is refused (None: it passes)."""

    e_over_d: float
    reason: Optional[str]


@dataclass(frozen=True)
class StationSearch:
    """A search's outcome before `strict` is applied: the passing pin, else the best refused one and the refusal."""

    passed: Optional[PinPlan]
    best: Optional[PinPlan]
    refusal: Optional[KitUnavailable]


def pin_stations() -> tuple[float, ...]:
    """PIN_CHORD_FRACTION, then forward in PIN_STATION_STEP steps to PIN_FORWARD_LIMIT."""
    count = math.floor((PIN_CHORD_FRACTION - PIN_FORWARD_LIMIT) / PIN_STATION_STEP + STATION_EPS)
    return tuple(round(PIN_CHORD_FRACTION - i * PIN_STATION_STEP, STATION_DECIMALS) for i in range(count + 1))


def pin_lever_fraction(fraction: float) -> float:
    """m2: the pin's lever in chords, to whichever of the torque-reacting wing bolt (K-41) and the spar is nearer."""
    return min(abs(fraction - BOLT_CHORD_FRACTION), abs(fraction - SPAR_CHORD_STATION))


def pin_arm_m(layout: AircraftLayout, joint_y_m: float, fraction: float) -> float:
    """The pin's lever at the joint (`pin_lever_fraction` x chord)."""
    return pin_lever_fraction(fraction) * layout.wing.chord_at(joint_y_m)


def longest_pin_arm_m(layout: AircraftLayout, joint_y_m: float) -> float:
    """The longest lever over `pin_stations` (the lightest pin load any station sees)."""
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


def longest_arm_station() -> float:
    """The station of `pin_stations` with the longest lever (`pin_lever_fraction`)."""
    return max(pin_stations(), key=pin_lever_fraction)  # the first of equals


def overload_refusal(overload: PinOverload, fraction: Optional[float] = None) -> KitUnavailable:
    """The refusal for a pin no station's load is borne at: the root doubler, the stations searched and the ladder's
    reason at the longest arm, `fraction` (default `longest_arm_station`, where `kit_spar_plan`'s `plan_spar` sizes it
    first)."""
    stations, at = pin_stations(), longest_arm_station() if fraction is None else fraction
    return KitUnavailable(f"{ROOT_DOUBLER_LABEL}: no anti-rotation pin station from {_percent(stations[0])} to "
                          f"{_percent(stations[-1])} chord bears its load (at the longest arm, {_percent(at)} chord: "
                          f"{overload})")


def _station_pin(torque_nm: float, arm_m: float, fraction: float, settings: FabricationSettings) -> PinPlan:
    """The ladder's pin for torque / arm at `fraction`; a zero lever (on the spar) bears no load (`PinOverload`)."""
    force = torque_nm / arm_m if arm_m > 0.0 else math.inf
    return dataclasses.replace(pin_for_load(force, settings), chord_fraction=fraction)


def _stand_in_pin(torque_nm: float, arm_m: float, fraction: float, settings: FabricationSettings) -> PinPlan:
    """A wing-box geometry for the pod search's lenient ask when no station's load is borne: the ladder's heaviest pin
    (largest stock rod, bossed) at the longest arm. Never built: the kit's strict ask refuses."""
    force = torque_nm / arm_m if arm_m > 0.0 else math.inf
    return PinPlan(rod_m=max(settings.rods_m), load_n=force, plate_boss=True, root_boss=True, chord_fraction=fraction)


def search_pin_station(torque_nm: float, arm_at: Callable[[float], float], check: Callable[[PinPlan], StationCheck],
                       settings: FabricationSettings) -> StationSearch:
    """The first of `pin_stations` that `check` passes, the pin sized (`pin_for_load`) for torque / arm there (a
    station whose load overloads every rod is skipped); else the best checked station and the refusal (when every
    station overloads: the ladder's reason at the longest arm, and `_stand_in_pin` as the lenient geometry)."""
    stations = pin_stations()
    results: list[tuple[PinPlan, StationCheck]] = []
    overloads: list[tuple[float, float, PinOverload]] = []  # (arm, station, why)
    for fraction in stations:
        arm = arm_at(fraction)
        try:
            pin = _station_pin(torque_nm, arm, fraction, settings)
        except PinOverload as exc:
            overloads.append((arm, fraction, exc))
            continue
        result = check(pin)
        if result.reason is None:
            return StationSearch(passed=pin, best=pin, refusal=None)
        results.append((pin, result))
    if not results:
        arm, fraction, overload = max(overloads, key=lambda o: o[0])
        return StationSearch(passed=None, best=_stand_in_pin(torque_nm, arm, fraction, settings),
                             refusal=overload_refusal(overload, fraction))
    return StationSearch(passed=None, best=_best(results)[0], refusal=_refusal(stations, results))


def _apply(search: StationSearch, strict: bool) -> PinPlan:
    """The passing pin; else the refusal, or (`strict` False) the best station's pin."""
    if search.passed is not None:
        return search.passed
    if strict or search.best is None:
        raise KitUnavailable(str(search.refusal))  # a fresh exception: the cached one is shared (K-43)
    return search.best


def choose_pin_station(torque_nm: float, arm_at: Callable[[float], float], check: Callable[[PinPlan], StationCheck],
                       settings: FabricationSettings, strict: bool = True) -> PinPlan:
    """`search_pin_station` with `strict` applied: when none passes, `KitUnavailable` with the best station's e/d and
    reason, or (`strict` False) the pin at that best station."""
    return _apply(search_pin_station(torque_nm, arm_at, check, settings), strict)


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


def _plate_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """m4: the wing-box plates as the kit cuts them (no components placed yet: the pod search places them later),
    rim, bottom, aft end, tab and every hole checked (`fuselage_parts`). A plate's refusal fails this station; any
    other fuselage refusal is not the plates' and is left to the kit build, which raises it itself."""
    try:
        fuselage_parts(layout, spar, (), settings, loads=NO_PLATE_LOADS)
    except KitUnavailable as exc:
        return str(exc) if PLATE_LABEL_PREFIX in str(exc) else None
    return None


def wing_box_pin_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """K-41: why the wing box cannot carry `spar.pin` at its chord station (None when it can): the pin rod must clear
    the socket formers, and the plates (which reach aft of the pin and the bolt) must take the pin and the bolt."""
    return _former_reason(layout, spar, settings) or _plate_reason(layout, spar, settings)


_STATION_CACHE: "OrderedDict[Hashable, StationSearch]" = OrderedDict()


def clear_station_cache() -> None:
    """Forget every cached station search (K-43)."""
    _STATION_CACHE.clear()


def _cache_key(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
               settings: FabricationSettings) -> Hashable:
    """Everything `place_pin` reads: the layout and spar plan (frozen dataclasses: `repr` is exact for floats), the
    airfoil, the torque and the settings."""
    return (repr(layout), airfoil.name, airfoil.coordinates, repr(spar), torque_nm, settings.model_dump_json())


def _searched(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
              settings: FabricationSettings) -> StationSearch:
    """The station search for these inputs, run once and cached (K-43)."""
    key = _cache_key(spar, torque_nm, layout, airfoil, settings)
    if key in _STATION_CACHE:
        _STATION_CACHE.move_to_end(key)
        return _STATION_CACHE[key]
    outlines: tuple[bd.Face, bd.Face] = root_pin_outlines(layout, airfoil, spar, settings)

    def check(pin: PinPlan) -> StationCheck:
        candidate = dataclasses.replace(spar, pin=pin)
        e_over_d, reason = root_pin_check(layout, airfoil, candidate, settings, outlines)
        return StationCheck(e_over_d=e_over_d, reason=reason or wing_box_pin_reason(layout, candidate, settings))

    def arm_at(fraction: float) -> float:
        return pin_arm_m(layout, spar.joint_y_m, fraction)

    search = search_pin_station(torque_nm, arm_at, check, settings)
    _STATION_CACHE[key] = search
    if len(_STATION_CACHE) > STATION_CACHE_SIZE:
        _STATION_CACHE.popitem(last=False)
    return search


def place_pin(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
              settings: FabricationSettings, strict: bool = True) -> SparPlan:
    """`spar` with its anti-rotation pin at the first station both the root doubler and the wing box take, for the
    spar's root torque `torque_nm` (`search_pin_station`, cached); `strict` as `choose_pin_station`."""
    return dataclasses.replace(spar, pin=_apply(_searched(spar, torque_nm, layout, airfoil, settings), strict))
