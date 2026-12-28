"""Module C orchestration: OML + VSPAERO -> structure + packing, iterating the wing station until the
static margin lands inside the layout's static-margin band (the `build_aero_cad` tool node of SRS 5).

Static margin has two levers. The packer slides the battery and avionics bay (moves the CG). When
the fuselage runs out of room for that, this loop slides the wing+tail group (moves the neutral
point, and with it the fuel tank) with a discontinuity-aware scan + bracketed secant on wing station. A flat pod on
which no station balances with its kit is lengthened once and searched again (`pod_length`); a flat pod is never
shorter than the one sizing flew (a CAD re-run's, after such a retry). The aero analyser is injected so the loop is
testable without OpenVSP.
"""

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.aero_cad.cad_packer import (
    CADPackingError,
    OmlNotWatertightError,
    PackingResult,
    PackingSlotError,
    export_artifacts,
    log_strike,
    pack_layout,
)
from src.tools.aero_cad.camera_fit import camera_open_m2
from src.tools.aero_cad.components import HAND_LAUNCH, payload, required_fuselage_length_m, with_bom_propeller
from src.tools.aero_cad.layout import (DEFAULT_WING_STATION, WING_STATION_BOUNDS, WING_STATION_SCAN,
                                       AircraftLayout, layout_from_sizing)
from src.tools.aero_cad.pod_length import kept_note, pod_length_ask
from src.tools.avl.stage import avl_after_cad, vlm_after_cad
from src.tools.electrical.ampacity import WiringError
from src.tools.electrical.placement import AvionicsPlacementError
from src.tools.fabrication.build_kit import kit_eligible
from src.tools.fabrication.kit_pod import kit_pod
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_record import built_pod
from src.tools.sizing.pod_shape import PodShape

logger = logging.getLogger(__name__)

POD_REFUSED: Final[str] = "do not build this kit: no pod within the search's limits holds it"
# The default station, every scan station once, and three refining evaluations (12 with the 8 scan stations before
# Task 11b added 0.60 and 0.65).
MAX_BALANCE_ITERATIONS: Final[int] = 1 + len(WING_STATION_SCAN) + 3
# A kit-eligible design balanced at a station whose kit is refused looks at most this many more stations for a
# balanced one that builds its kit (ruling T4-2); each look is an OpenVSP run plus two kit builds.
MAX_KIT_HUNT_EVALUATIONS: Final[int] = 4
SCAN_STATIONS: Final[tuple[float, ...]] = WING_STATION_SCAN
STATION_TOLERANCE: Final[float] = 1e-4
STATION_DECIMALS: Final[int] = 6  # evaluated stations are keyed rounded to this
# Bisecting across a packing jump looks for a balanced station beside it, not for the jump itself: at most this
# many halvings, and never of a gap narrower than JUMP_MIN_WIDTH (fraction of fuselage length).
MAX_JUMP_BISECTIONS: Final[int] = 3
JUMP_MIN_WIDTH: Final[float] = 0.01
# OpenVSP's surface intersection can leave no solid OML when the wing root's leading edge lands on a fuselage
# cross-section (g1, Docker 2026-12-16: LE on the 0.15 L profile break gave 0 solids; 0.14, 0.155 and 0.16 gave 1; the
# LE on the 0.25 L break trimmed). When a station's OML has no solid, the search retries once at the nearest station
# whose root LE and TE keep this far (fraction of fuselage length) off every break: an estimate, the smallest step
# tried. (Those trials had spindle booms of twice the diameter. With the tube booms no design-loop layout of the seven
# references failed at a break in 1220 trials, 2026-12-23; the retry stays for layouts outside them.)
SECTION_BREAK_CLEARANCE: Final[float] = 0.005
RETRY_STATION_STEP: Final[float] = 0.001  # stations tried either side of an untrimmable one, nearest first


def wing_root_clear_of_section_breaks(layout: AircraftLayout) -> bool:
    """The wing root's leading and trailing edges keep SECTION_BREAK_CLEARANCE (fraction of the pod length) off every
    fuselage cross-section break, where OpenVSP cannot trim the wing into the pod."""
    wing, length = layout.wing, layout.fuselage_length_m
    edges = (wing.x_le_root_m / length, (wing.x_le_root_m + wing.root_chord_m) / length)
    return all(abs(e - b) >= SECTION_BREAK_CLEARANCE - 1e-12 for e in edges for b, _ in layout.pod.profile)


@dataclass(frozen=True)
class OmlAnalysis:
    aero: AeroStabilityOutput
    vsp3_path: Path
    step_path: Path
    fused_booms: str = ""  # the booms OpenVSP could not trim, put on by the CAD kernel (none: empty)


@dataclass(frozen=True)
class BalancedDesign:
    layout: AircraftLayout
    analysis: OmlAnalysis
    packing: PackingResult
    iterations: int  # evaluation that produced this (best) design
    total_iterations: int
    pod_refusal: Optional[str] = None  # why the pod found can't hold a kit at any station (`kit_pod.KitPod.refusal`)
    stations_without_oml: tuple[float, ...] = ()  # searched, but OpenVSP gave no solid there nor at the retry beside
    pod_length_note: Optional[str] = None  # the pod lengthened, or kept after a longer one did no better (`pod_length`)

    def score(self, kit_first: bool = False) -> tuple[float, ...]:
        """Lexicographic: fewest interferences first, then smallest static-margin error. With `kit_first` (a
        kit-eligible design, ruling T4-2) a balanced design ranks before an unbalanced one and, among those, one whose
        kit builds before one whose kit is refused."""
        error: float = abs(self.packing.static_margin - self.packing.band.target)
        if not kit_first:
            return self.packing.interference_count, error
        return (self.packing.interference_count, not self.packing.is_balanced, self.packing.kit is None, error)

    def signature(self) -> tuple[str, ...]:
        """Packing configuration: internal parts in fore-to-aft order. SM(station) is continuous
        only while this stays the same."""
        return tuple(c.name for c in sorted(self.packing.components, key=lambda c: c.x_min) if c.is_internal)


Analyser = Callable[[AircraftLayout], OmlAnalysis]


def _flown_length_m(sizing: SizingOutput) -> float:
    """The length of the flat pod sizing flew (its built pod: a CAD re-run's is the CAD's); 0 without one."""
    flown = built_pod(sizing)
    return 0.0 if flown is None or flown.is_round else flown.length_m


def _at_least(pod: PodShape, length_m: float) -> PodShape:
    """`pod`, at least `length_m` long; its section as it is."""
    return pod if length_m <= pod.length_m else replace(pod, length_m=length_m)


class _Search:
    """Evaluates wing stations (each = one OpenVSP + packing run) and keeps the best design."""

    def __init__(self, sizing: SizingOutput, bom: SelectedBOM, analyse: Analyser,
                 settings: FabricationSettings = DEFAULT_FABRICATION, length_m: Optional[float] = None) -> None:
        self.sizing, self.bom, self.analyse, self.settings = sizing, bom, analyse, settings
        # R23: one pod for aero and kit; its growth cap anchored where the host kit/mass closure froze it (Task 15)
        search = kit_pod(sizing, bom, settings, anchor_m=sizing.kit_pod_anchor_m)
        found: PodShape = search.pod
        self.kit_pod: PodShape = found  # before any floor on its length: what a longer pod's cap is a multiple of
        # what the pod itself fails, wherever the wing stands; a refusal of the whole kit is the default station's alone
        self.pod_refusal: Optional[str] = (None if search.refusal is None or search.refusal.of_whole_kit
                                           else search.refusal.text)
        self.min_pod: PodShape = PodShape.round_pod(found.width_m, required_fuselage_length_m(
            sizing, bom, max(found.width_m, sizing.fuselage_diameter_m))) if found.is_round else _at_least(
            found, max(length_m or 0.0, _flown_length_m(sizing)))
        self.evaluated: dict[float, BalancedDesign | None] = {}
        self.retried: dict[float, BalancedDesign | None] = {}  # a section-break station's answer: its retry design
        self.best: BalancedDesign | None = None
        self.kit_eligible: bool = kit_eligible(sizing)
        self.first_balanced: BalancedDesign | None = None  # kept apart from `best` (ruling T4-2)
        self.first_balanced_at: int = 0  # evaluations made when it was found
        self.reasons: dict[str, str] = {}  # last infeasibility message per exception type
        self.without_oml: tuple[float, ...] = ()  # stations with no solid OML, the retry beside them included

    @property
    def budget_left(self) -> bool:
        return len(self.evaluated) < MAX_BALANCE_ITERATIONS

    @property
    def done(self) -> bool:
        """A balanced best design; for a kit-eligible design (Group 1-2) also one that builds its kit, or
        MAX_KIT_HUNT_EVALUATIONS spent looking for one since the first balanced station (ruling T4-2)."""
        if self.best is None or not self.best.packing.is_balanced:
            return False
        if not self.kit_eligible or self.best.packing.kit is not None:
            return True
        return len(self.evaluated) - self.first_balanced_at >= MAX_KIT_HUNT_EVALUATIONS

    def result(self) -> BalancedDesign | None:
        """The best design; for a kit-eligible design whose balanced stations all refuse the kit, the first balanced
        station (the answer before the kit hunt), so a kitless design keeps its station."""
        best = self.best
        if best is None or not self.kit_eligible or best.packing.kit is not None or self.first_balanced is None:
            return best
        return self.first_balanced

    def _infeasible(self, n: int, station: float, exc: Exception) -> None:
        """Book `station` as infeasible (no packing slot, or no pusher boom clearance) and keep its reason."""
        logger.info("[Tool] build_aero_cad evaluation %d: wing station %.3f -> %s", n, station, exc)
        self.evaluated[station] = None
        self.reasons[type(exc).__name__] = str(exc)

    def _layout(self, station: float) -> AircraftLayout:
        """The layout at `station` with the BOM's propeller where the packing puts it (`components.with_bom_propeller`:
        a blunt nose's on the front of its motor), so that every reader of the layout sees one station."""
        layout = layout_from_sizing(self.sizing, station, self.min_pod,
                                    propeller_diameter_m=self.bom.cruise_propeller.diameter_m,
                                    plate_m=self.settings.sheet_for("plate").thickness_m)
        return with_bom_propeller(layout, self.bom)

    def _clear_station_near(self, station: float) -> Optional[float]:
        """The station nearest `station` (aft first on a tie, within WING_STATION_BOUNDS) whose wing root clears
        every fuselage section break (`wing_root_clear_of_section_breaks`); None when there is none."""
        lo, hi = WING_STATION_BOUNDS
        for k in range(1, int(round((hi - lo) / RETRY_STATION_STEP)) + 1):
            for candidate in (station + k * RETRY_STATION_STEP, station - k * RETRY_STATION_STEP):
                candidate = round(candidate, STATION_DECIMALS)
                if not lo <= candidate <= hi:
                    continue
                try:
                    if wing_root_clear_of_section_breaks(self._layout(candidate)):
                        return candidate
                except PusherBoomClearanceError:
                    continue
        return None

    def _no_oml(self, station: float, exc: OmlNotWatertightError) -> None:
        """`station` stays unjudged for want of a solid OML: a modelling failure, not a property of the design, so it
        is a warning, and the design's record names it."""
        self.without_oml = (*self.without_oml, station)
        logger.warning("build_aero_cad: wing station %.3f not judged, OpenVSP gave no solid model: %s", station, exc)

    def _retry_off_breaks(self, station: float, exc: OmlNotWatertightError) -> BalancedDesign | None:
        """`station`'s OML has no solid, or one that lacks part of the aircraft: book it unbuildable and evaluate, once,
        the nearest station whose wing root clears the section breaks (cached under the station built). A retry that
        fails too is booked, not raised."""
        retry = self._clear_station_near(station)
        if retry is None:
            self._no_oml(station, exc)
            return self._infeasible(len(self.evaluated) + 1, station, exc)
        logger.info("[Tool] build_aero_cad: wing station %.3f -> %s; retrying at %.3f", station, exc, retry)
        self.evaluated[station] = None  # it cost a run; nothing to bracket with
        if retry in self.evaluated:
            if self.evaluated[retry] is None:
                self._no_oml(station, exc)
            return self.evaluated[retry]
        try:
            return self._build(retry)
        except OmlNotWatertightError as again:
            self._no_oml(station, again)
            return self._infeasible(len(self.evaluated) + 1, retry, again)

    def evaluate(self, station: float) -> BalancedDesign | None:
        """The design at `station` (cached), None when it is infeasible; an untrimmable OML is retried once beside
        it (`_retry_off_breaks`)."""
        station = round(station, STATION_DECIMALS)
        if station in self.retried:  # booked None in `evaluated` (nothing to bracket with); the answer is the retry
            return self.retried[station]
        if station in self.evaluated:
            return self.evaluated[station]
        try:
            return self._build(station)
        except OmlNotWatertightError as exc:
            self.retried[station] = self._retry_off_breaks(station, exc)
            return self.retried[station]

    def _build(self, station: float) -> BalancedDesign | None:
        """Analyse and pack the layout at `station`; raises OmlNotWatertightError when its OML has no solid or lacks
        part of the aircraft, whether the analysis or the packer finds it."""
        n: int = len(self.evaluated) + 1
        try:
            layout = self._layout(station)
        except PusherBoomClearanceError as exc:  # floored pod, forward station: the boom cannot reach past its root
            return self._infeasible(n, station, exc)
        analysis = self.analyse(layout)
        try:
            packing = pack_layout(self.sizing, self.bom, analysis.aero, layout, analysis.step_path, self.settings)
        except (PackingSlotError, AvionicsPlacementError, WiringError) as exc:  # the wing station decides each
            return self._infeasible(n, station, exc)  # (a missing solid is `evaluate`'s to retry)
        logger.info("[Tool] build_aero_cad evaluation %d: wing station %.3f -> SM %.3f, %d interferences",
                    n, station, packing.static_margin, packing.interference_count)
        design = BalancedDesign(layout, analysis, packing, n, n)
        self.evaluated[station] = design
        if packing.is_balanced and self.first_balanced is None:
            self.first_balanced, self.first_balanced_at = design, n
        if self.best is None or design.score(self.kit_eligible) < self.best.score(self.kit_eligible):
            self.best = design
        return design


def _straddles(a: BalancedDesign, b: BalancedDesign) -> bool:
    """SM on opposite sides of the band target at the two designs."""
    return (a.packing.static_margin - a.packing.band.target) * (b.packing.static_margin - b.packing.band.target) < 0


def _adjacent_straddles(search: _Search, same_configuration: bool) -> list[tuple[BalancedDesign, BalancedDesign]]:
    """Adjacent evaluated stations whose SM straddles the target, with the same (or a different) packing
    configuration at the two ends."""
    feasible = sorted((d for d in search.evaluated.values() if d is not None), key=lambda d: d.layout.wing_station)
    return [(a, b) for a, b in zip(feasible, feasible[1:])
            if _straddles(a, b) and (a.signature() == b.signature()) == same_configuration]


def _only_collides(design: BalancedDesign) -> bool:
    """The static margin is in its band already and something still collides (a propeller strike, say): a better margin
    does not cure that."""
    packing = design.packing
    return packing.band.minimum <= packing.static_margin <= packing.band.maximum and packing.interference_count > 0


def _bracket(search: _Search, skip_collisions: bool = False) -> tuple[BalancedDesign, BalancedDesign] | None:
    """Adjacent evaluated stations with SM on opposite sides of the target and the same packing
    configuration (so a root exists between them), narrowest first. With `skip_collisions` none that has an end whose
    margin is in the band and which only collides (`_only_collides`)."""
    pairs = [pair for pair in _adjacent_straddles(search, same_configuration=True)
             if not (skip_collisions and any(map(_only_collides, pair)))]
    return min(pairs, key=lambda p: p[1].layout.wing_station - p[0].layout.wing_station) if pairs else None


def _jump(search: _Search) -> tuple[BalancedDesign, BalancedDesign] | None:
    """Adjacent stations that straddle the target across a configuration change, at least JUMP_MIN_WIDTH apart:
    the band may still be reached on either side of the jump, so the gap is bisected (never extrapolated). Of
    several, the one with an end nearest the target first (the band is likeliest beside it), then the narrowest."""
    pairs = [(a, b) for a, b in _adjacent_straddles(search, same_configuration=False)
             if b.layout.wing_station - a.layout.wing_station >= JUMP_MIN_WIDTH]

    def key(pair: tuple[BalancedDesign, BalancedDesign]) -> tuple[float, float]:
        error = min(abs(d.packing.static_margin - d.packing.band.target) for d in pair)
        return error, pair[1].layout.wing_station - pair[0].layout.wing_station

    return min(pairs, key=key) if pairs else None


def _seen(search: _Search, station: float) -> bool:
    """`station` was already evaluated (as `_Search.evaluate` keys it): evaluating it again adds nothing."""
    return round(station, STATION_DECIMALS) in search.evaluated


def _untried_in(search: _Search, jump: tuple[BalancedDesign, BalancedDesign]) -> Optional[float]:
    """The next station to bisect a jump at: its midpoint; where that had no packable slot, the midpoint of the half
    beside the end nearer the target, and so on, no narrower than JUMP_MIN_WIDTH (g1_vtail, Task 13b: 0.40 too far aft
    with the battery behind the wing box, 0.475 no slot, 0.55 far too far forward, and the band between 0.40 and
    0.44). None when that point was packed already, or the half is too narrow."""
    (a, b) = jump
    def error(design: BalancedDesign) -> float:
        return abs(design.packing.static_margin - design.packing.band.target)
    near_a = error(a) <= error(b)
    lo, hi = a.layout.wing_station, b.layout.wing_station
    mid = 0.5 * (lo + hi)
    while _seen(search, mid):
        if search.evaluated[round(mid, STATION_DECIMALS)] is not None or hi - lo < 2.0 * JUMP_MIN_WIDTH:
            return None
        lo, hi = (lo, mid) if near_a else (mid, hi)
        mid = 0.5 * (lo + hi)
    return mid


def _refine(search: _Search, is_final: bool = False) -> None:
    """Secant (regula falsi) inside same-configuration brackets, until balanced or out of budget. Two kinds of bracket
    wait for the final, post-scan refine (`is_final`), so that the scan's budget is never spent on them: one with an end
    whose margin is in the band and which only collides, since homing in on the target cures no collision; and a
    straddle that crosses a configuration change, bisected up to MAX_JUMP_BISECTIONS times to look for a balanced
    station beside the jump."""
    jumps_left: int = MAX_JUMP_BISECTIONS if is_final else 0
    while search.budget_left and not search.done:
        pair = _bracket(search, skip_collisions=not is_final)
        if pair is None:
            jump = _jump(search) if jumps_left > 0 else None
            if jump is None:
                return
            mid = _untried_in(search, jump)
            if mid is None:  # every point bisection would try had no packable slot: no progress possible here
                return
            jumps_left -= 1
            search.evaluate(mid)
            continue
        (a, b) = pair
        sa, sb = a.packing.static_margin - a.packing.band.target, b.packing.static_margin - b.packing.band.target
        xa, xb = a.layout.wing_station, b.layout.wing_station
        x_new: float = xa - sa * (xb - xa) / (sb - sa)
        if min(abs(x_new - xa), abs(x_new - xb)) < STATION_TOLERANCE or _seen(search, x_new):
            return
        search.evaluate(x_new)


def _scan(search: _Search, wing_station: float) -> None:
    """Try `wing_station`, then the scan stations nearest-first (refining same-configuration brackets after
    each), then one final refine that may also bisect across a packing jump."""
    search.evaluate(wing_station)
    for station in sorted(SCAN_STATIONS, key=lambda s: abs(s - wing_station)):
        if search.done or not search.budget_left:
            break
        search.evaluate(station)
        _refine(search)
    _refine(search, is_final=True)


def _infeasibility(search: _Search) -> str:
    """Why every station failed: no free battery/avionics-bay slot, no place for a named avionics part (GPS mast, pitot),
    wiring no gauge carries at the packed positions, and/or the pusher boom ending ahead of its root."""
    causes: list[str] = []
    if PackingSlotError.__name__ in search.reasons:
        causes.append("no free battery/avionics-bay slot")
    if AvionicsPlacementError.__name__ in search.reasons:
        causes.append(f"avionics placement ({search.reasons[AvionicsPlacementError.__name__]})")
    if WiringError.__name__ in search.reasons:  # routing at the packed positions (final review M11)
        causes.append(f"wiring ({search.reasons[WiringError.__name__]})")
    if OmlNotWatertightError.__name__ in search.reasons:  # OpenVSP's trimmed STEP held no solid (Task 18)
        causes.append(f"the OpenVSP OML is not watertight ({search.reasons[OmlNotWatertightError.__name__]})")
    if PusherBoomClearanceError.__name__ in search.reasons:
        causes.append(f"pusher boom clearance ({search.reasons[PusherBoomClearanceError.__name__]})")
    return "; ".join(causes) or "no station evaluated"


def balance_design(sizing: SizingOutput, bom: SelectedBOM, analyse: Analyser,
                   wing_station: float = DEFAULT_WING_STATION,
                   settings: FabricationSettings = DEFAULT_FABRICATION) -> BalancedDesign:
    """Find a wing station whose packing is balanced and interference-free.

    SM(station) jumps whenever a slider changes slot (e.g. battery ahead of / behind the tank), so a
    plain secant can bounce across the jump forever. Instead: try the default station, scan the
    station range nearest-first, and refine inside brackets whose two ends share a packing
    configuration; only after the scan, bisect (a capped number of times) across a jump that straddles the
    target. Returns the best attempt (fewest interferences, then smallest SM error) even if
    unbalanced, so the critic can act on it. A Group 1-2 design prefers a balanced station that builds its kit
    (`_Search.done`/`result`, ruling T4-2). The pod is floored so the internal COTS parts fit."""
    search = _Search(sizing, bom, analyse, settings)
    _scan(search, wing_station)
    best = search.result()
    if best is None:
        raise CADPackingError(f"no wing station produced a packable layout: {_infeasibility(search)}")
    total: int = len(search.evaluated)
    note: Optional[str] = None
    if _wants_longer_pod(search, best):
        best, search, total, note = _on_a_longer_pod(search, best, wing_station)
    log_strike(best.packing.clearance, logging.WARNING)
    if not best.packing.is_balanced:
        logger.warning("design not balanced after %d evaluation(s): SM %.3f, %d interferences at wing station %.3f",
                       total, best.packing.static_margin, best.packing.interference_count, best.layout.wing_station)
    return replace(best, total_iterations=total, pod_refusal=search.pod_refusal,
                   stations_without_oml=tuple(sorted(search.without_oml)), pod_length_note=note)


def _wants_longer_pod(search: _Search, best: BalancedDesign) -> bool:
    """A flat pod whose best station does not balance, or, for a design the kit covers, builds no kit there."""
    if search.min_pod.is_round:
        return False
    return not best.packing.is_balanced or (search.kit_eligible and best.packing.kit is None)


def _does_better(found: Optional[BalancedDesign], best: BalancedDesign, kit_eligible: bool) -> bool:
    """`found` balances where `best` does not, or builds the kit `best` lacks."""
    if found is None or not found.packing.is_balanced:
        return False
    return not best.packing.is_balanced or (kit_eligible and best.packing.kit is None and found.packing.kit is not None)


def _on_a_longer_pod(first: _Search, best: BalancedDesign,
                     wing_station: float) -> tuple[BalancedDesign, _Search, int, Optional[str]]:
    """The search run again on the pod `pod_length.longer_pod_m` asks for (POD_LENGTH_RETRIES: once): its design when
    it does better, else `best`, with the note that says which; (best, its search, evaluations, note). Every
    evaluation of both searches counts; a design of the second is numbered after the first's."""
    asked = pod_length_ask(tuple(first.evaluated.values()), first.kit_pod)
    total = len(first.evaluated)
    if asked.length_m is None or asked.reason is None:  # none asked; a reason says why not
        return best, first, total, asked.reason
    length_m, reason = asked.length_m, asked.reason
    logger.info("[Tool] build_aero_cad: %s; searching again", reason)
    second = _Search(first.sizing, first.bom, first.analyse, first.settings, length_m=length_m)
    _scan(second, wing_station)
    found = second.result()
    if _does_better(found, best, first.kit_eligible):
        assert found is not None
        return replace(found, iterations=total + found.iterations), second, total + len(second.evaluated), reason
    kept = kept_note(best.layout.fuselage_length_m, length_m, reason, first.kit_eligible)
    logger.warning("%s", kept)
    return best, first, total + len(second.evaluated), kept


def build_aero_cad(sizing: SizingOutput, bom: SelectedBOM, cruise_altitude_m: float, out_dir: Path,
                   settings: FabricationSettings = DEFAULT_FABRICATION,
                   temperature_offset_c: float = 0.0) -> tuple[AeroStabilityOutput, CADArtifacts]:
    """Full Module C run with OpenVSP/VSPAERO (Docker toolchain); temperature_offset_c is the ISA offset."""
    from src.tools.aero_cad import openvsp_builder  # needs the compiled OpenVSP API

    def analyse(layout: AircraftLayout) -> OmlAnalysis:
        camera = payload(bom, layout, hand_launched=sizing.launch_method == HAND_LAUNCH)
        return OmlAnalysis(*openvsp_builder.analyse_layout(layout, sizing, cruise_altitude_m, out_dir,
                                                           temperature_offset_c, camera_open_m2([camera], layout)))

    design: BalancedDesign = balance_design(sizing, bom, analyse, settings=settings)
    if design.iterations != design.total_iterations:  # best attempt was not the last: rewrite its OML files
        design = replace(design, analysis=analyse(design.layout))
    artifacts: CADArtifacts = export_artifacts(design.packing, design.analysis.vsp3_path,
                                               design.analysis.step_path, out_dir)
    refused = None if design.pod_refusal is None else f"{POD_REFUSED}: {design.pod_refusal}"
    said = [text for text in (artifacts.kit_warning, refused) if text]
    # Task 13m: AVL once, on the balanced layout, kit or no kit
    avl = avl_after_cad(sizing, design.layout, design.analysis.aero, design.packing.mass, out_dir)
    vlm = None if avl is not None else vlm_after_cad(sizing, design.layout, design.analysis.aero, design.packing.mass)
    return design.analysis.aero, artifacts.model_copy(update={"kit_warning": "; ".join(said) or None,
                                                              "stations_without_oml": design.stations_without_oml,
                                                              "oml_fused_booms": design.analysis.fused_booms or None,
                                                              "pod_length_note": design.pod_length_note,
                                                              "wing_station": design.layout.wing_station,
                                                              "z_cg_m": design.packing.mass.cg_m[2], "avl": avl,
                                                              "asb_vlm": vlm})
