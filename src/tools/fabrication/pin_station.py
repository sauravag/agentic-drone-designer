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
from typing import Callable, Final, Hashable, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.bolt_hatch import bolt_hatch_reason
from src.tools.fabrication.bolt_stock import BOLT_CHORD_FRACTION, BOLT_SIZES, FALLBACK_BOLT_SIZES, BoltPlan
from src.tools.fabrication.fuselage_parts import fuselage_parts, mount_stations, wing_box_mount
from src.tools.fabrication.tubes import (FALLBACK_PIN_RODS_M, MIN_WEB_M, NO_PLATE_LOADS, PIN_CHORD_FRACTION,
                                         KitUnavailable, PinOverload, PinPlan, SparPlan, StationRefusal, pin_for_load)
from src.tools.fabrication.wing_parts import root_bolt_check, root_pin_check, root_spar_outlines, socket_axis_m
from src.units import PERCENT

PIN_STATION_STEP: Final[float] = 0.05  # K-40: the controller's call, the pin moves forward 5 % chord per step
PIN_FORWARD_LIMIT: Final[float] = 0.20  # K-41: the controller's call, the search's forward end ("about 20 %")
STATION_EPS: Final[float] = 1e-9  # float tolerance on chord fractions
STATION_DECIMALS: Final[int] = 12  # stations are rounded so 0.70 - 3 x 0.05 reads 0.55
ROOT_DOUBLER_LABEL: Final[str] = "WR-01"
PLATE_LABEL_PREFIX: Final[str] = "WM-"  # the wing-box plates and their bosses (`fuselage_parts`)
BOLT_STATION_STEP: Final[float] = 0.025  # K-45: the wing bolt steps 2.5 % chord (the implementer's call)
BOLT_FORWARD_LIMIT: Final[float] = 0.275  # K-45 ("about 25-50 %"): forward to just aft of the spar (25 %)
BOLT_AFT_LIMIT: Final[float] = 0.50  # K-45: and aft to half chord, tried last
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
    best_e_over_d: Optional[float] = None  # the best checked station's e/d (None: no station's load was borne)
    best_reason: Optional[str] = None  # that station's own reason (K-47: the flat refusal quotes it)


@dataclass(frozen=True)
class WingBoxSearch:
    """K-45's outcome before `strict` is applied: the passing (bolt, pin), else the best refused pair and why."""

    passed: Optional[tuple[BoltPlan, PinPlan]]
    best: Optional[tuple[BoltPlan, PinPlan]]
    refusal: Optional[KitUnavailable]


def pin_stations() -> tuple[float, ...]:
    """PIN_CHORD_FRACTION, then forward in PIN_STATION_STEP steps to PIN_FORWARD_LIMIT."""
    count = math.floor((PIN_CHORD_FRACTION - PIN_FORWARD_LIMIT) / PIN_STATION_STEP + STATION_EPS)
    return tuple(round(PIN_CHORD_FRACTION - i * PIN_STATION_STEP, STATION_DECIMALS) for i in range(count + 1))


def bolt_stations() -> tuple[float, ...]:
    """K-45: the wing bolt's stations: R36's BOLT_CHORD_FRACTION first, forward in BOLT_STATION_STEP steps to
    BOLT_FORWARD_LIMIT, then aft to BOLT_AFT_LIMIT."""
    forward = math.floor((BOLT_CHORD_FRACTION - BOLT_FORWARD_LIMIT) / BOLT_STATION_STEP + STATION_EPS)
    aft = math.floor((BOLT_AFT_LIMIT - BOLT_CHORD_FRACTION) / BOLT_STATION_STEP + STATION_EPS)
    ahead = (round(BOLT_CHORD_FRACTION - i * BOLT_STATION_STEP, STATION_DECIMALS) for i in range(forward + 1))
    behind = (round(BOLT_CHORD_FRACTION + i * BOLT_STATION_STEP, STATION_DECIMALS) for i in range(1, aft + 1))
    return (*ahead, *behind)


def bolt_candidates() -> tuple[BoltPlan, ...]:
    """K-45: every stock size, smallest first, at every `bolt_stations` station; then (Task 11c) the fallback sizes for
    a root too shallow for any of them, so a root that takes an M3-M5 bolt keeps it."""
    return tuple(BoltPlan(size, fraction) for size in (*BOLT_SIZES, *FALLBACK_BOLT_SIZES)
                 for fraction in bolt_stations())


def pin_lever_fraction(fraction: float, bolt_fraction: float = BOLT_CHORD_FRACTION) -> float:
    """m2: the pin's lever in chords, to whichever of the torque-reacting wing bolt (K-41, at `bolt_fraction`) and the
    spar is nearer."""
    return min(abs(fraction - bolt_fraction), abs(fraction - SPAR_CHORD_STATION))


def pin_arm_m(layout: AircraftLayout, joint_y_m: float, fraction: float,
              bolt_fraction: float = BOLT_CHORD_FRACTION) -> float:
    """The pin's lever at the joint (`pin_lever_fraction` x chord)."""
    return pin_lever_fraction(fraction, bolt_fraction) * layout.wing.chord_at(joint_y_m)


def _longest_lever() -> tuple[float, float]:
    """(pin station, bolt station) with the longest lever over every pin and bolt station: the lightest pin load."""
    return max(((p, b) for p in pin_stations() for b in bolt_stations()), key=lambda pb: pin_lever_fraction(*pb))


def longest_pin_arm_m(layout: AircraftLayout, joint_y_m: float) -> float:
    """The longest lever over every pin and wing bolt station (the lightest pin load the search can reach)."""
    return pin_arm_m(layout, joint_y_m, *_longest_lever())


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
    """The pin station of the longest lever over every pin and wing bolt station (`_longest_lever`)."""
    return _longest_lever()[0]


def overload_refusal(overload: PinOverload, fraction: Optional[float] = None) -> KitUnavailable:
    """The refusal for a pin no station's load is borne at: the root doubler, the stations searched and the ladder's
    reason at the longest arm, `fraction` (default `longest_arm_station`, where `kit_spar_plan`'s `plan_spar` sizes it
    first)."""
    stations, at = pin_stations(), longest_arm_station() if fraction is None else fraction
    return KitUnavailable(f"{ROOT_DOUBLER_LABEL}: no anti-rotation pin station from {_percent(stations[0])} to "
                          f"{_percent(stations[-1])} chord bears its load (at the longest arm, {_percent(at)} chord: "
                          f"{overload})")


def _station_pin(torque_nm: float, arm_m: float, fraction: float, settings: FabricationSettings,
                 rods_m: Optional[Sequence[float]] = None) -> PinPlan:
    """The ladder's pin (from `rods_m`, default the stock rods) for torque / arm at `fraction`; a zero lever (on the
    spar) bears no load (`PinOverload`)."""
    force = torque_nm / arm_m if arm_m > 0.0 else math.inf
    return dataclasses.replace(pin_for_load(force, settings, rods_m), chord_fraction=fraction)



def _stand_in_pin(torque_nm: float, arm_m: float, fraction: float, settings: FabricationSettings) -> PinPlan:
    """A wing-box geometry for the pod search's lenient ask when no station's load is borne: the ladder's heaviest pin
    (largest stock rod, bossed) at the longest arm. Never built: the kit's strict ask refuses."""
    force = torque_nm / arm_m if arm_m > 0.0 else math.inf
    return PinPlan(rod_m=max(settings.rods_m), load_n=force, plate_boss=True, root_boss=True, chord_fraction=fraction)


def search_pin_station(torque_nm: float, arm_at: Callable[[float], float], check: Callable[[PinPlan], StationCheck],
                       settings: FabricationSettings, rods_m: Optional[Sequence[float]] = None) -> StationSearch:
    """The first of `pin_stations` that `check` passes, the pin sized (`pin_for_load`) for torque / arm there (a
    station whose load overloads every rod is skipped); else the best checked station and the refusal (when every
    station overloads: the ladder's reason at the longest arm, and `_stand_in_pin` as the lenient geometry)."""
    stations = pin_stations()
    results: list[tuple[PinPlan, StationCheck]] = []
    overloads: list[tuple[float, float, PinOverload]] = []  # (arm, station, why)
    for fraction in stations:
        arm = arm_at(fraction)
        try:
            pin = _station_pin(torque_nm, arm, fraction, settings, rods_m)
        except PinOverload as exc:
            overloads.append((arm, fraction, exc))
            continue
        result = check(pin)
        if result.reason is None:
            return StationSearch(passed=pin, best=pin, refusal=None, best_e_over_d=result.e_over_d)
        results.append((pin, result))
    if not results:
        arm, fraction, overload = max(overloads, key=lambda o: o[0])
        return StationSearch(passed=None, best=_stand_in_pin(torque_nm, arm, fraction, settings),
                             refusal=overload_refusal(overload, fraction))
    best, check = _best(results)
    return StationSearch(passed=None, best=best, refusal=_refusal(stations, results), best_e_over_d=check.e_over_d,
                         best_reason=check.reason)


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
    rim, bottom, aft end, tabs and every hole checked, the plates alone (K-46: `fuselage_parts(plates_only=True)`, no
    formers). A plate's refusal, or any other that depends on the station (`StationRefusal`: the wing box aft of the
    pod or the tail-boom root, colliding former stations, plates reaching the crutch or too shallow; re-review minor
    1), fails this station; any other refusal does not depend on it and is left to the kit build, which raises it."""
    try:
        fuselage_parts(layout, spar, (), settings, loads=NO_PLATE_LOADS, plates_only=True)
    except KitUnavailable as exc:
        return str(exc) if isinstance(exc, StationRefusal) or PLATE_LABEL_PREFIX in str(exc) else None
    return None


def wing_box_pin_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """K-41: why the wing box cannot carry `spar.pin` at its chord station (None when it can): the pin rod must clear
    the socket formers, and the plates (which reach aft of the pin and the bolt) must take the pin and the bolt."""
    return _former_reason(layout, spar, settings) or _plate_reason(layout, spar, settings)


def _fine_percent(fraction: float) -> str:
    return f"{fraction * PERCENT:g} %"


def _own(reason: str) -> str:
    """A root doubler reason without its `WR-01: ` (the flat refusal names the part once); a plate's keeps its label."""
    return reason.removeprefix(f"{ROOT_DOUBLER_LABEL}: ")


def _box_refusal(best: tuple[float, BoltPlan, Optional[PinPlan], str]) -> KitUnavailable:
    """K-45/K-47: no wing bolt and pin pass: "WR-01: <bolt reason>; pin: <pin reason>", the best pair's (by e/d)."""
    e_over_d, bolt, pin, reason = best
    stations, pins = bolt_stations(), pin_stations()
    fallback = "".join(f", then {s.name}" for s in FALLBACK_BOLT_SIZES)  # Task 11c: tried after M3-M5
    searched = (f"{BOLT_SIZES[0].name} to {BOLT_SIZES[-1].name}{fallback} at {_fine_percent(min(stations))[:-2]} to "
                f"{_fine_percent(max(stations))}")
    where = f"{bolt.size.name} at {_fine_percent(bolt.chord_fraction)}"
    if pin is None:
        return KitUnavailable(f"{ROOT_DOUBLER_LABEL}: no wing bolt ({searched} chord) passes, the best, {where}, gives "
                              f"e/d {e_over_d:.2f} ({_own(reason)}); pin: not searched, no wing bolt passed")
    return KitUnavailable(
        f"{ROOT_DOUBLER_LABEL}: the best wing bolt, {where} chord ({searched} searched), passes; pin: no station from "
        f"{_percent(pins[0])} to {_percent(pins[-1])} chord passes, the best, {_percent(pin.chord_fraction)} chord, "
        f"gives e/d {e_over_d:.2f} ({_own(reason)})")


def search_bolt_and_pin(bolts: Sequence[BoltPlan], bolt_check: Callable[[BoltPlan], StationCheck],
                        pin_search: Callable[[BoltPlan], StationSearch]) -> WingBoxSearch:
    """K-45: the first of `bolts` (smallest size first, `bolt_candidates`) whose quick `bolt_check` passes and whose
    pin search (`pin_search`: the pin stations re-armed to that bolt) passes; else the best refused pair, by e/d, and
    the refusal (the pin search's own when no bolt reached a checked pin station, e.g. every load overloads)."""
    records: list[tuple[float, BoltPlan, Optional[PinPlan], str]] = []
    unborne: list[tuple[BoltPlan, StationSearch]] = []
    for bolt in bolts:
        quick = bolt_check(bolt)
        if quick.reason is not None:
            records.append((quick.e_over_d, bolt, None, quick.reason))
            continue
        search = pin_search(bolt)
        if search.passed is not None:
            return WingBoxSearch(passed=(bolt, search.passed), best=(bolt, search.passed), refusal=None)
        if search.best_e_over_d is None:
            unborne.append((bolt, search))
        else:
            records.append((search.best_e_over_d, bolt, search.best, search.best_reason or str(search.refusal)))
    paired = [r for r in records if r[2] is not None]
    if paired or not unborne:
        best = max(paired or records, key=lambda r: r[0])
        return WingBoxSearch(passed=None, best=None if best[2] is None else (best[1], best[2]),
                             refusal=_box_refusal(best))
    bolt, search = unborne[0]
    return WingBoxSearch(passed=None, best=None if search.best is None else (bolt, search.best),
                         refusal=search.refusal)


def _apply_box(search: WingBoxSearch, strict: bool) -> tuple[BoltPlan, PinPlan]:
    """The passing (bolt, pin); else the refusal, or (`strict` False) the best pair."""
    if search.passed is not None:
        return search.passed
    if strict or search.best is None:
        raise KitUnavailable(str(search.refusal))  # a fresh exception: the cached one is shared (K-43)
    return search.best


_STATION_CACHE: "OrderedDict[Hashable, WingBoxSearch]" = OrderedDict()


def clear_station_cache() -> None:
    """Forget every cached station search (K-43)."""
    _STATION_CACHE.clear()


def _cache_key(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
               settings: FabricationSettings) -> Hashable:
    """Everything `place_pin` reads: the layout and spar plan (frozen dataclasses: `repr` is exact for floats), the
    airfoil, the torque and the settings (K-46: pods with the same of all of these share one search)."""
    return (repr(layout), airfoil.name, airfoil.coordinates, repr(spar), torque_nm, settings.model_dump_json())


def _pin_search(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
                settings: FabricationSettings, outlines: tuple[bd.Face, bd.Face],
                rods_m: Optional[Sequence[float]] = None) -> StationSearch:
    """The pin stations for `spar` (its bolt chosen), re-armed to that bolt (`search_pin_station`; pins from `rods_m`,
    default the stock rods)."""
    def check(pin: PinPlan) -> StationCheck:
        candidate = dataclasses.replace(spar, pin=pin)
        e_over_d, reason = root_pin_check(layout, airfoil, candidate, settings, outlines)
        return StationCheck(e_over_d=e_over_d, reason=reason or wing_box_pin_reason(layout, candidate, settings))

    def arm_at(fraction: float) -> float:
        return pin_arm_m(layout, spar.joint_y_m, fraction, spar.bolt.chord_fraction)

    return search_pin_station(torque_nm, arm_at, check, settings, rods_m)


def _fallback_tried(search: WingBoxSearch) -> WingBoxSearch:
    """The stock search's refusal, saying the fallback pin rod was tried too (and failed)."""
    rods = ", ".join(f"{r * 1e3:.0f} mm" for r in FALLBACK_PIN_RODS_M)
    tried = KitUnavailable(f"{search.refusal}; the {rods} fallback pin rod was tried too")
    return dataclasses.replace(search, refusal=tried)


def _searched(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
              settings: FabricationSettings) -> WingBoxSearch:
    """The wing bolt and pin search for these inputs, run once and cached (K-43)."""
    key = _cache_key(spar, torque_nm, layout, airfoil, settings)
    if key in _STATION_CACHE:
        _STATION_CACHE.move_to_end(key)
        return _STATION_CACHE[key]
    outlines: tuple[bd.Face, bd.Face] = root_spar_outlines(layout, airfoil, spar, settings)

    def bolt_check(bolt: BoltPlan) -> StationCheck:
        candidate = dataclasses.replace(spar, bolt=bolt)
        e_over_d, reason = root_bolt_check(layout, airfoil, candidate, settings, outlines[1])
        return StationCheck(e_over_d=e_over_d, reason=reason or bolt_hatch_reason(layout, candidate, settings))

    def pin_search(bolt: BoltPlan, rods_m: Optional[Sequence[float]] = None) -> StationSearch:
        return _pin_search(dataclasses.replace(spar, bolt=bolt), torque_nm, layout, airfoil, settings, outlines, rods_m)

    search = search_bolt_and_pin(bolt_candidates(), bolt_check, pin_search)
    if search.passed is None:  # Task 11c: the fallback pin rod, only once no stock rod passes with any bolt
        fallback = search_bolt_and_pin(bolt_candidates(), bolt_check,
                                       lambda bolt: pin_search(bolt, FALLBACK_PIN_RODS_M))
        search = fallback if fallback.passed is not None else _fallback_tried(search)
    _STATION_CACHE[key] = search
    if len(_STATION_CACHE) > STATION_CACHE_SIZE:
        _STATION_CACHE.popitem(last=False)
    return search


def place_pin(spar: SparPlan, torque_nm: float, layout: AircraftLayout, airfoil: AirfoilShape,
              settings: FabricationSettings, strict: bool = True) -> SparPlan:
    """`spar` with its wing bolt (size and station, K-45) and anti-rotation pin at the first pair the root doubler and
    the wing box take, for the spar's root torque `torque_nm` (`search_bolt_and_pin`, cached); `strict` as
    `choose_pin_station`. In a flat pod whose best pair is refused because the wing box stands on a taper, the refusal
    is that one (`flat_box.WingBoxOffSection`), with its two lengths."""
    search = _searched(spar, torque_nm, layout, airfoil, settings)
    if strict and search.passed is None and search.best is not None and not layout.pod.is_round:
        best_bolt, best_pin = search.best
        wing_box_mount(layout, dataclasses.replace(spar, bolt=best_bolt, pin=best_pin), settings)
    bolt, pin = _apply_box(search, strict)
    return dataclasses.replace(spar, bolt=bolt, pin=pin)
