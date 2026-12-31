"""The kit that the closure books for a flat-sided pod: the smallest pod it builds on, with the lightest tail boom that
holds, everything in it that has mass, and why there is none when it is not ready to build (`as_built.closure`).

The tube is chosen on a kit whose contents stay put (`boom_choice.tail_boom_choice`): the fixed parts, the stand-in
battery and the avionics beside it, whose masses the boom's mounts feel in a landing. Balancing them anew for each tube
is the CAD step's work and would take minutes here. Most kits are ready on the pod that the search's cheap checks give.
Where this one is not, the whole search follows (`kit_pod`). It builds on the tube the design has, on the first pass the
pod's own rule; where that tube is why it was refused, it is asked again with the chosen one."""

import copy
import dataclasses
import functools
import logging
import pickle
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.clearances import COMPONENT_GAP_M
from src.tools.fabrication.boom_choice import (BoomChoice, TailBoomRefusal, held_choice, on_tube, tail_boom_choice,
                                               with_tube)
from src.tools.fabrication.build_kit import boom_tip_mass, build_kit
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.kit_gate import (PodRefusal, default_station_kit, default_station_layout,
                                            default_station_parts, not_ready)
from src.tools.fabrication.kit_pod import (POD_DIAMETER_TOLERANCE_M, KitPod, flat_width_cap_m, kit_pod,
                                          pod_before_kit, refusal_kind)
from src.tools.fabrication.slider_fit import fits_kit, seat_low
from src.tools.fabrication.spar_insert_plan import CapacityRecord, refusal_capacity
from src.tools.fabrication.tail_boom import tail_boom_loads
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint
from src.tools.parallel import active_workers, outcomes_in_order
from src.tools.pool_worker import replay


logger = logging.getLogger(__name__)
CLEAR_M: Final[float] = COMPONENT_GAP_M - 1e-9
# Kits kept within one closure (`forget_kits` empties it when the closure ends, so a server holds none between runs).
# Basis: a reference closure builds at most 20 distinct kits (g1_vtail, Task 13a fix round 3, 2026-12-25).
CHOICE_CACHE_SIZE: Final[int] = 32
# Task 13e: a closure chooses the tail boom's tube once, and again only when what decides it moved past this fraction:
# the arm, the bending moment and the twist at the boom's root, the pod's length (`TubeHold`).
TUBE_HOLD_TOL: Final[float] = 0.05
TUBE_HOLD_TOL_BASIS: Final[str] = (
    "stand-in, 2026-12-25: it sets only how often a closure chooses the tube again, never the tube a design gets: the "
    "state a closure settles on is built again with the tube chosen afresh, and has to come out the same kit "
    "(`as_built.closure`). Between closure passes of g1 and g1_vtail the mass moves by 1 to 4 %")
# How `no_bay_note` begins: the kit is not ready to build without its bay (a refusal since Task 13i, item 4)
NO_BAY_NOTE: Final[str] = "Do not build this kit as drawn: there is no place for the avionics bay"


@dataclass(frozen=True)
class TubeHold:
    """The tube a closure chose, (outside, inside) diameter, with what decided it: the arm, the bending moment and
    the twist at the boom's root (`tail_boom.tail_boom_loads`) and the pod's length."""

    tube_m: tuple[float, float]
    arm_m: float
    moment_nm: float
    torque_nm: float
    pod_length_m: float

    def holds(self, now: "TubeHold") -> bool:
        """The same tube, and what decided it within TUBE_HOLD_TOL of what it is now."""
        then = (self.arm_m, self.moment_nm, self.torque_nm, self.pod_length_m)
        moved = (now.arm_m, now.moment_nm, now.torque_nm, now.pod_length_m)
        return self.tube_m == now.tube_m and all(abs(a - b) <= TUBE_HOLD_TOL * abs(b) for a, b in zip(then, moved))


@dataclass(frozen=True)
class ClosureKit:
    """`kit` with the pod, the wing's joint and the tail boom's tube it has. `refusal`: why no kit is booked; `kit` is
    then None, or the one that is not ready."""

    pod: PodShape
    joint: Optional[WingJoint] = None
    tube: Optional[TubeStock] = None
    kit: Optional[Kit] = None
    refusal: Optional[str] = None
    note: Optional[str] = None  # what the kit was weighed without (NO_BAY_NOTE): the closure refuses it for that
    hold: Optional[TubeHold] = None  # the tube the closure chose, and on what (None: none was chosen)
    is_held: bool = False  # the tube was held from an earlier pass, not chosen afresh
    search_cap_m: Optional[float] = None  # the width cap of the last pod search behind this kit (None: none ran)
    capacity: Optional[CapacityRecord] = None  # a wing spar refusal's record when no kit is cut (`refusal_capacity`)


def no_bay_note(bay_m: Sequence[float], behind_m: float, ahead_m: float, gap_m: float) -> str:
    """Why a kit weighed without its avionics bay is not ready (round 3, item 5; a refusal since Task 13i): the bay,
    its size and the room found beside the battery, for the pod branch's CAD step to place it."""
    need = bay_m[0] + 2.0 * gap_m
    return (f"{NO_BAY_NOTE} ({bay_m[0] * 1e3:.0f} x {bay_m[1] * 1e3:.0f} "
            f"x {bay_m[2] * 1e3:.0f} mm) beside the battery with the wing at its default station: "
            f"{max(behind_m, 0.0) * 1e3:.0f} mm behind the battery and {max(ahead_m, 0.0) * 1e3:.0f} mm ahead of it "
            "to the next packed component (structure not counted); it needs "
            f"{need * 1e3:.0f} mm, and no place passed the kit's fit. The kit was weighed without it; the pod branch's "
            "CAD step must place it")


def with_avionics(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout, parts: Sequence[PlacedComponent],
                  settings: FabricationSettings) -> tuple[tuple[PlacedComponent, ...], Optional[str]]:
    """`parts` and the avionics bay, a gap behind the battery or ahead of it, or right behind the camera; else the bay
    right behind what stands ahead of the battery and the battery moved back behind it, where both still fit the kit
    (the CAD step balances them anyway). Without the bay where there is no such place, with NO_BAY_NOTE: the packer
    finds one, or says that there is none (`no_bay_note`: the room it found)."""
    battery_group, bay = components.sliders(sizing, bom)
    battery = next(part for part in parts if part.name == battery_group.name)
    ahead = [part for part in parts if part is not battery and part.x_max < battery.x_min]
    seated, half_m = seat_low(bay, layout.pod, settings), 0.5 * bay.size_m[0] + COMPONENT_GAP_M
    stations = [battery.x_max + half_m, battery.x_min - half_m, *(part.x_max + half_m for part in ahead)]
    for placed in map(seated.at_x, stations):
        if all(_is_clear(placed, part) for part in parts) and fits_kit(placed, layout, settings):
            return (*parts, placed), None
    moved = _bay_ahead_of_battery(parts, battery, seated, layout, settings)
    if moved is not None:
        return moved, None
    behind = min((p.x_min for p in parts if p.x_min >= battery.x_max), default=layout.pod.length_m) - battery.x_max
    before = battery.x_min - max((p.x_max for p in ahead), default=0.0)
    said = no_bay_note(bay.size_m, behind, before, COMPONENT_GAP_M)
    logger.warning("%s", said)
    return tuple(parts), said


def _bay_ahead_of_battery(parts: Sequence[PlacedComponent], battery: PlacedComponent, bay: PlacedComponent,
                          layout: AircraftLayout,
                          settings: FabricationSettings) -> Optional[tuple[PlacedComponent, ...]]:
    """The bay a gap behind a part ahead of the battery, and the battery a gap behind the bay, never further forward;
    the first such pair that is clear of everything else and fits the kit."""
    others = [part for part in parts if part is not battery]
    for start_m in sorted({part.x_max + COMPONENT_GAP_M for part in others if part.x_max < battery.x_max}):
        placed = bay.at_x(start_m + 0.5 * bay.size_m[0])
        moved = battery.at_x(placed.x_max + COMPONENT_GAP_M + 0.5 * battery.size_m[0])
        pair_fits = all(fits_kit(item, layout, settings) for item in (placed, moved))
        if moved.x_min >= battery.x_min and pair_fits and all(_is_clear(item, part) for item in (placed, moved)
                                                              for part in others):
            return (*(moved if part is battery else part for part in parts), placed)
    return None


def _is_clear(a: PlacedComponent, b: PlacedComponent) -> bool:
    """A gap between the two boxes along some axis: a chin camera under the pod or a pitot tube along its top shares
    the bay's length without being in its way."""
    return any(abs(ca - cb) - 0.5 * (sa + sb) >= CLEAR_M
               for ca, cb, sa, sb in zip(a.center_m, b.center_m, a.size_m, b.size_m))


Chosen = tuple[BoomChoice, Optional[str], TubeHold, bool]  # the choice, NO_BAY_NOTE or None, its hold, whether held


def _choice(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings,
            hold: Optional[TubeHold] = None) -> Chosen:
    """The tube and the kit on `pod` (`_chosen`), each once: a closure asks the same pod again within a pass and when a
    cycle repeats a pass (a g1_vtail run built 12 of its 32 kits a second time). Its refusals are kept too."""
    return _fresh_or_kept(_kept_choice(sizing.model_dump_json(), bom.model_dump_json(), pod,
                                       settings.model_dump_json(), hold))


def _fresh_or_kept(kept: Chosen | Exception) -> Chosen:
    """The kept choice, or a copy of the kept refusal raised afresh: the kept one stays without a traceback."""
    if isinstance(kept, Exception):
        raise copy.copy(kept)
    return kept


def forget_kits() -> None:
    """Let the kept kits go (a closure's end)."""
    _kept_choice.cache_clear()
    _KITS.clear()
    _AHEAD_RECORDS.clear()


_KITS: "OrderedDict[tuple[object, ...], Kit | Exception]" = OrderedDict()
# The log records of a kit refused in a worker (`_refusals_ahead`), replayed when the walk first reaches that kit, as
# the sequential build would have logged them then; a kit the walk never reaches logs nothing (fix round 1, M1).
_AHEAD_RECORDS: dict[tuple[object, ...], tuple[logging.LogRecord, ...]] = {}


def _kept_kit(key: tuple[object, ...], build: Callable[[], Kit]) -> Kit:
    """The kit on one tube for one design and pod, built once whatever tube was held (review M2 of Task 13e): a check
    afresh finds the held tube's kit kept. A refusal is kept without its traceback and raised as a fresh copy."""
    if key not in _KITS:
        try:
            _KITS[key] = build()
        except KitUnavailable as exc:
            exc.__traceback__, exc.__context__ = None, None
            _KITS[key] = exc
        if len(_KITS) > CHOICE_CACHE_SIZE:
            _KITS.popitem(last=False)
    kept = _KITS[key]
    replay(_AHEAD_RECORDS.pop(key, ()))
    if isinstance(kept, Exception):
        raise copy.copy(kept)
    return kept


@functools.lru_cache(maxsize=CHOICE_CACHE_SIZE)
def _kept_choice(sizing_json: str, bom_json: str, pod: PodShape, settings_json: str,
                 hold: Optional[TubeHold] = None) -> Chosen | Exception:
    sizing, bom = SizingOutput.model_validate_json(sizing_json), SelectedBOM.model_validate_json(bom_json)
    try:
        return _chosen(sizing, bom, pod, FabricationSettings.model_validate_json(settings_json), hold)
    except (KitUnavailable, PusherBoomClearanceError) as exc:  # TailBoomRefusal among them
        exc.__traceback__, exc.__context__ = None, None  # kept without the frames (and the kits) it was raised in
        return exc


def _chosen(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings,
            hold: Optional[TubeHold] = None) -> Chosen:
    """The tube chosen (`tail_boom_choice`), or the held one when what decided it has not moved past TUBE_HOLD_TOL and
    it still passes its own checks on this kit (`held_choice`)."""
    layout = default_station_layout(sizing, bom, pod, settings)
    parts, note = with_avionics(sizing, bom, layout, default_station_parts(sizing, bom, layout, settings), settings)

    design = (sizing.model_dump_json(), bom.model_dump_json(), pod, settings.model_dump_json())

    def build(at: AircraftLayout) -> Kit:
        if at.tail_boom is None:
            raise ValueError("internal: a tail boom's tube is chosen only for a design with a tail boom")
        return _kept_kit((*design, at.tail_boom.diameter_m, at.tail_boom.bore_m),
                         lambda: build_kit(sizing, at, load_airfoil(at.airfoil), parts, settings))
    tip = boom_tip_mass(parts, layout.propeller.is_pusher)

    def ahead(tubes: Sequence[TubeStock]) -> None:
        _refusals_ahead(design, tubes)
    moment, torque = tail_boom_loads(sizing, layout, settings, tip)
    now = TubeHold(sizing.tail_boom_tube_m or (0.0, 0.0), sizing.tail_arm_m, moment, torque, layout.pod.length_m)
    tube = None if hold is None or not hold.holds(now) else next(
        (stock for stock in settings.tubes if _tube_m(stock) == hold.tube_m), None)
    held = None if tube is None else held_choice(sizing, layout, settings, tip, build, tube)
    if held is not None and hold is not None:
        return held, note, hold, True
    choice = tail_boom_choice(sizing, layout, settings, tip, build, ahead)
    return choice, note, dataclasses.replace(now, tube_m=_tube_m(choice.tube)), False


Design = tuple[str, str, PodShape, str]  # sizing, BOM and settings as JSON, and the pod: what `_chosen` builds on


def _refusal_on_tube(job: tuple[Design, TubeStock]) -> Optional[KitUnavailable]:
    """In a worker (Task 13n): the kit `_chosen` builds on one tube, built as it builds it; its refusal, without its
    frames, or None when it builds (the parent then builds it itself when the choice asks for it: a kit does not
    pickle). Raises anything else, which the parent then meets in order by building the kit itself."""
    (sizing_json, bom_json, pod, settings_json), tube = job
    sizing, bom = SizingOutput.model_validate_json(sizing_json), SelectedBOM.model_validate_json(bom_json)
    settings = FabricationSettings.model_validate_json(settings_json)
    layout = default_station_layout(sizing, bom, pod, settings)
    parts, _ = with_avionics(sizing, bom, layout, default_station_parts(sizing, bom, layout, settings), settings)
    at = on_tube(layout, tube)
    try:
        build_kit(sizing, at, load_airfoil(at.airfoil), parts, settings)
    except KitUnavailable as exc:
        exc.__traceback__, exc.__context__ = None, None
        pickle.dumps(exc)  # a refusal that does not travel back is left to the parent
        return exc
    return None


def _refusals_ahead(design: Design, tubes: Sequence[TubeStock]) -> None:
    """The kits on `tubes` built at once in the closure's workers (`parallel`), their refusals kept as `_kept_kit`
    keeps them, so the choice's own walk raises the same copies without building those kits; a kit that builds, or a
    worker's error, is left to the walk. Nothing happens with one worker."""
    if active_workers() < 2 or len(tubes) < 2:
        return
    jobs = [(design, tube) for tube in tubes if (*design, tube.od_m, tube.id_m) not in _KITS]
    for (_, tube), job in zip(jobs, outcomes_in_order(_refusal_on_tube, jobs)):
        outcome = job.returned()  # what a worker sent back; nothing runs here
        if outcome is not None and outcome.error is None and outcome.value is not None:
            key = (*design, tube.od_m, tube.id_m)
            _KITS[key], _AHEAD_RECORDS[key] = outcome.value, outcome.records
            if len(_KITS) > CHOICE_CACHE_SIZE:
                _AHEAD_RECORDS.pop(_KITS.popitem(last=False)[0], None)


def _refused(found: KitPod, text: str, exc: Optional[BaseException] = None) -> ClosureKit:
    """No kit: the pod search's refusal, else `text` (`exc`'s), with its capacity record."""
    if found.refusal is not None:
        return ClosureKit(found.pod, found.joint, refusal=found.refusal.text, capacity=found.refusal.capacity)
    return ClosureKit(found.pod, found.joint, refusal=text, capacity=None if exc is None else refusal_capacity(exc))


def _on_its_own_tube(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings, found: KitPod,
                     text: str) -> ClosureKit:
    try:
        kit = default_station_kit(sizing, bom, found.pod, settings)
    except (KitUnavailable, PusherBoomClearanceError):
        return _refused(found, text)
    tube = next((part.tube for part in kit.tubes if part.role == "tail_boom"), None)
    return ClosureKit(found.pod, found.joint, tube, kit, text)


def flat_closure_kit(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                     anchor_m: Optional[float], hold: Optional[TubeHold] = None,
                     refused_before: Optional[str] = None, cap_before_m: Optional[float] = None) -> ClosureKit:
    """The kit on the pod that passes the search's cheap checks, when it is ready there; else the whole search. `hold`:
    the tube an earlier pass of the closure chose, kept while it holds (`TubeHold`, `_chosen`). `refused_before`: why
    the previous pass's kit was not ready after its search, whose width cap was `cap_before_m`; a kit refused here for
    the same check (`refusal_kind`) is booked as it is, not ready, without searching again (Task 13e fix round 2: the
    search cures it no better now), unless this pass's search may reach a wider pod (review minor 1 of Task 13e). A
    fault that no pod cures (`PodRefusal.grows` None: a mount, an arrangement) is booked as it is on any pass, without
    the search's kits (Task 13b fix round 1: g1's second pass spent about 30 s on them)."""
    quick = pod_before_kit(sizing, bom, settings, anchor_m)
    if quick.refusal is not None:
        return _refused(quick, "")
    try:
        choice, note, chose, is_held = _choice(sizing, bom, quick.pod, settings, hold)
        refused = not_ready(choice.kit)
        if refused is None or refused.grows is None or _searched_before(
                refused, refused_before, cap_before_m, lambda: flat_width_cap_m(sizing, bom, settings, anchor_m)):
            text = None if refused is None else refused.text
            return ClosureKit(quick.pod, quick.joint, choice.tube, choice.kit, text, note=note, hold=chose,
                              is_held=is_held, search_cap_m=None if refused is None else cap_before_m)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        logger.info("the closure's kit is not ready on the contents' own pod: %s", exc)
    return _searched(sizing, bom, settings, anchor_m, hold)


def _searched_before(refused: PodRefusal, refused_before: Optional[str], cap_before_m: Optional[float],
                     cap_now_m: Callable[[], float]) -> bool:
    """The last search refused the kit for the same check, and this pass's search could widen the pod no further
    (its width cap within POD_DIAMETER_TOLERANCE_M of the last one's)."""
    if refused_before is None or cap_before_m is None or refusal_kind(refused.text) != refusal_kind(refused_before):
        return False
    return cap_now_m() <= cap_before_m + POD_DIAMETER_TOLERANCE_M


def _searched(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
              anchor_m: Optional[float], hold: Optional[TubeHold]) -> ClosureKit:
    found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
    cap_m = flat_width_cap_m(sizing, bom, settings, anchor_m)
    if found.refusal is not None and not found.refusal.of_whole_kit:
        return dataclasses.replace(_refused(found, ""), search_cap_m=cap_m)
    try:
        choice, note, chose, is_held = _choice(sizing, bom, found.pod, settings, hold)
        if found.refusal is not None and _tube_m(choice.tube) != sizing.tail_boom_tube_m:
            sizing = with_tube(sizing, choice.tube)
            found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
            if found.refusal is None:
                choice, note, chose, is_held = _choice(sizing, bom, found.pod, settings, hold)
    except TailBoomRefusal as exc:  # every tube is too weak: the kit is cut with the one it has, and is not ready
        return dataclasses.replace(_on_its_own_tube(sizing, bom, settings, found, str(exc)), search_cap_m=cap_m)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return dataclasses.replace(_refused(found, str(exc), exc), search_cap_m=cap_m)
    fault: Optional[PodRefusal] = found.refusal or not_ready(choice.kit)
    built = ClosureKit(found.pod, found.joint, choice.tube, choice.kit, note=note, hold=chose, is_held=is_held,
                       search_cap_m=cap_m)
    return built if fault is None else dataclasses.replace(built, refusal=fault.text)


def _tube_m(tube: TubeStock) -> tuple[float, float]:
    return tube.od_m, tube.id_m
