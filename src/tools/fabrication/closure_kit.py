"""The kit that the closure books for a flat-sided pod: the smallest pod it builds on, with the lightest tail boom that
holds, everything in it that has mass, and why there is none when it is not ready to build (`as_built.closure`).

The tube is chosen on a kit whose contents stay put (`boom_choice.tail_boom_choice`): the fixed parts, the stand-in
battery and the avionics beside it, whose masses the boom's mounts feel in a landing. Balancing them anew for each tube
is the CAD step's work and would take minutes here. Most kits are ready on the pod that the search's cheap checks give.
Where this one is not, the whole search follows (`kit_pod`). It builds on the tube the design has, on the first pass the
pod's own rule; where that tube is why it was refused, it is asked again with the chosen one."""

import dataclasses
import logging
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.clearances import COMPONENT_GAP_M
from src.tools.fabrication.boom_choice import BoomChoice, TailBoomRefusal, tail_boom_choice, with_tube
from src.tools.fabrication.build_kit import boom_tip_mass, build_kit
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.kit_gate import (PodRefusal, default_station_kit, default_station_layout,
                                            default_station_parts, not_ready)
from src.tools.fabrication.kit_pod import KitPod, kit_pod, pod_before_kit
from src.tools.fabrication.slider_fit import fits_kit, seat_low
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint


logger = logging.getLogger(__name__)
CLEAR_M: Final[float] = COMPONENT_GAP_M - 1e-9
NO_BAY_NOTE: Final[str] = "Not ready to build: there is no place for the avionics bay"  # how `no_bay_note` begins


@dataclass(frozen=True)
class ClosureKit:
    """`kit` with the pod, the wing's joint and the tail boom's tube it has. `refusal`: why no kit is booked; `kit` is
    then None, or the one that is not ready."""

    pod: PodShape
    joint: Optional[WingJoint] = None
    tube: Optional[TubeStock] = None
    kit: Optional[Kit] = None
    refusal: Optional[str] = None
    note: Optional[str] = None  # what the kit was weighed without (NO_BAY_NOTE)


def no_bay_note(bay_m: Sequence[float], behind_m: float, ahead_m: float, gap_m: float) -> str:
    """The finding for a kit weighed without its avionics bay (round 3, item 5): the bay, its size and the room found
    beside the battery, for the pod branch's CAD step to place it."""
    need = bay_m[0] + 2.0 * gap_m
    return (f"{NO_BAY_NOTE} ({bay_m[0] * 1e3:.0f} x {bay_m[1] * 1e3:.0f} "
            f"x {bay_m[2] * 1e3:.0f} mm) beside the battery with the wing at its default station: "
            f"{max(behind_m, 0.0) * 1e3:.0f} mm behind the battery and {max(ahead_m, 0.0) * 1e3:.0f} mm ahead of it "
            "to the next packed component (structure not counted); it needs "
            f"{need * 1e3:.0f} mm, and no place passed the kit's fit. The kit was weighed without it; the pod branch's "
            "CAD step must place it")


def with_avionics(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout, parts: Sequence[PlacedComponent],
                  settings: FabricationSettings) -> tuple[tuple[PlacedComponent, ...], Optional[str]]:
    """`parts` and the avionics bay, a gap behind the battery or ahead of it, or right behind the camera. Without the
    bay where a wing this far from its balance leaves no such place, with NO_BAY_NOTE: the packer finds one, or says
    that there is none."""
    battery_group, bay = components.sliders(sizing, bom)
    battery = next(part for part in parts if part.name == battery_group.name)
    ahead = [part for part in parts if part is not battery and part.x_max < battery.x_min]
    seated, half_m = seat_low(bay, layout.pod, settings), 0.5 * bay.size_m[0] + COMPONENT_GAP_M
    stations = [battery.x_max + half_m, battery.x_min - half_m, *(part.x_max + half_m for part in ahead)]
    for placed in map(seated.at_x, stations):
        is_clear = all(part.x_max + CLEAR_M <= placed.x_min or placed.x_max + CLEAR_M <= part.x_min for part in parts)
        if is_clear and fits_kit(placed, layout, settings):
            return (*parts, placed), None
    behind = min((p.x_min for p in parts if p.x_min >= battery.x_max), default=layout.pod.length_m) - battery.x_max
    before = battery.x_min - max((p.x_max for p in ahead), default=0.0)
    said = no_bay_note(bay.size_m, behind, before, COMPONENT_GAP_M)
    logger.warning("%s", said)
    return tuple(parts), said


def _choice(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
            settings: FabricationSettings) -> tuple[BoomChoice, Optional[str]]:
    layout = default_station_layout(sizing, bom, pod, settings)
    parts, note = with_avionics(sizing, bom, layout, default_station_parts(sizing, bom, layout, settings), settings)

    def build(at: AircraftLayout) -> Kit:
        return build_kit(sizing, at, load_airfoil(at.airfoil), parts, settings)
    tip = boom_tip_mass(parts, layout.propeller.is_pusher)
    return tail_boom_choice(sizing, layout, settings, tip, build), note


def _refused(found: KitPod, text: str) -> ClosureKit:
    return ClosureKit(found.pod, found.joint, refusal=text if found.refusal is None else found.refusal.text)


def _on_its_own_tube(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings, found: KitPod,
                     text: str) -> ClosureKit:
    try:
        kit = default_station_kit(sizing, bom, found.pod, settings)
    except (KitUnavailable, PusherBoomClearanceError):
        return _refused(found, text)
    tube = next((part.tube for part in kit.tubes if part.role == "tail_boom"), None)
    return ClosureKit(found.pod, found.joint, tube, kit, text)


def flat_closure_kit(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                     anchor_m: Optional[float]) -> ClosureKit:
    """The kit on the pod that passes the search's cheap checks, when it is ready there; else the whole search."""
    quick = pod_before_kit(sizing, bom, settings, anchor_m)
    if quick.refusal is not None:
        return _refused(quick, "")
    try:
        choice, note = _choice(sizing, bom, quick.pod, settings)
        if not_ready(choice.kit) is None:
            return ClosureKit(quick.pod, quick.joint, choice.tube, choice.kit, note=note)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        logger.info("the closure's kit is not ready on the contents' own pod: %s", exc)
    return _searched(sizing, bom, settings, anchor_m)


def _searched(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
              anchor_m: Optional[float]) -> ClosureKit:
    found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
    if found.refusal is not None and not found.refusal.of_whole_kit:
        return _refused(found, "")
    try:
        choice, note = _choice(sizing, bom, found.pod, settings)
        if found.refusal is not None and _tube_m(choice.tube) != sizing.tail_boom_tube_m:
            sizing = with_tube(sizing, choice.tube)
            found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
            choice, note = _choice(sizing, bom, found.pod, settings) if found.refusal is None else (choice, note)
    except TailBoomRefusal as exc:  # every tube is too weak: the kit is cut with the one it has, and is not ready
        return _on_its_own_tube(sizing, bom, settings, found, str(exc))
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return _refused(found, str(exc))
    fault: Optional[PodRefusal] = found.refusal or not_ready(choice.kit)
    built = ClosureKit(found.pod, found.joint, choice.tube, choice.kit, note=note)
    return built if fault is None else dataclasses.replace(built, refusal=fault.text)


def _tube_m(tube: TubeStock) -> tuple[float, float]:
    return tube.od_m, tube.id_m
