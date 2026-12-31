"""The flat pod sized from what is inside it: the battery group, the avionics bay, an internal payload, a generator and
the fuel (SI; boxes are length x width x height along the pod). No CAD kernel is loaded here.

`pod_for` is the smallest pod that holds the contents, by the same clearances the kit's fit check and parts use
(`tools/clearances.py`): with a kit each box gets its opening (half a gap all round) plus the wood beside, below and
above it (`KIT_MARGINS`); without one the boxes sit in SHELL_FIT_FRACTION of the section, as the packer checks them.
The width comes from the widest box, the height then grows until the rounded corners clear every box, and the length
puts everything end to end in the constant section, whose share of the pod is the profile's.

Everything is a pure function of its arguments and the contents are frozen: sizing holds them, the fuel volume and
`kit_built` fixed through one mass iteration (ruling H4), so equal trial weights give equal pods.

The battery pack may be arranged longer and narrower (`pack_arrangements`) and the bay in one or two lanes (M11).
`best_pod` picks, among the options' pods no wider than the default pack's (WIDTH_CAP_BASIS), the one that costs the
aircraft the least weight: its shell, plus the battery or fuel its drag needs. A longer, slimmer pod can have less drag
and yet more skin, so neither area alone decides. It is an estimate before resizing: a lighter pod's smaller wing and
motor, and what a longer pod does to the tail's arm and size, are not in it.
"""

import functools
import math
from dataclasses import dataclass
from itertools import permutations
from typing import Callable, Final, Iterator, Optional, Sequence

from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import Cell, PowerModule
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.tools.clearances import (COMPONENT_GAP_M, MIN_WEB_M, SHELL_FIT_FRACTION, TAB_ROOM_M,
                                  TANK_SECTION_FRACTION, TANK_ULLAGE_FACTOR, former_reach_m)
from src.tools.electrical.avionics_boxes import battery_group_size, bay_boxes, bay_layouts
from src.tools.gear import NOSE_INSIDE_M, NOSE_LEG_BAY_M
from src.tools.sizing.aero_model import fuselage_drag_area_m2
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, POD_PROFILE, PodSection, PodShape

Box = tuple[float, float, float]  # (length, width, height)
CONSTANT_SECTION_SHARE: Final[float] = POD_PROFILE[2][0] - POD_PROFILE[1][0]  # of the pod's length
NOSE_WITHIN_M: Final[float] = 0.022  # of a blunt nose: so much takes no more length than a pointed one's taper
PAYLOAD_SPARE_GAPS: Final[int] = 1  # beyond the one every part brings: the sliders' run keeps its own end gap beside it
CORNER_PASSES: Final[int] = 40  # each pass shrinks the height's error by at least a third: far below a micrometre
ARRANGEMENT_BASIS: Final[str] = (
    "stand-in: a pack's cells stand in a plain grid scaled evenly to the pack's volume (its cells' own boxes, "
    "pack_rules.CYLINDER_VOLUME_BASIS, POUCH_VOLUME_BASIS), so the allowance takes the same share in every direction; "
    "no measured pack's arrangement is "
    "behind it. Not checked: "
    "the parallel groups may not line up with the rows of cells, which makes the pack harder to wire; a pack's length "
    "has no limit here but the pod's; and the kit has no battery tray, so nothing holds a long pack straight")
WIDTH_CAP_BASIS: Final[str] = (
    "controller's ruling, 2026-12-23, on the user's complaint that the pod is too fat: the lightest pod no wider than "
    "the default 3 : 1.5 : 1 pack's own (the narrowest pod there is, when every pack is wider). Reversible: "
    "the user has seen a drawing of both and may still choose the lightest of all. The cap is no invented margin but "
    "the width the usual pack shape asks for. The lightest pod of all can be short and wide, and what the weight estimate "
    "leaves out (room to balance, the boom's root, the camera) favours the longer one")
WIDTH_EPS_M: Final[float] = 1e-9  # two pods of the same width may differ by rounding
PACK_SIZE_DECIMALS: Final[int] = 4  # as `seed_data.pack_box` rounds a pack's sides
LITRES_PER_M3: Final[float] = 1e3
# A full grid of cells is at most the pack's volume (pack_rules.volume_allowance), but the pack's own box, whose volume
# is passed here, has its sides rounded to 0.1 mm, which can take up to about 0.5 % off a small pack's volume.
GRID_SCALE_SLACK: Final[float] = 3e-3
PACK_ROUNDING_M: Final[float] = 0.5 * 10**-PACK_SIZE_DECIMALS + 1e-9  # the most that rounding takes off a side


class NoPackArrangementError(ValueError):
    """The pack's cells fit in no box of its volume (the message says so): never a pack that can't be built."""


@dataclass(frozen=True)
class PodContents:
    """What rides inside the pod. `fuel_m3` is the fuel's own volume; the tank's ullage is added here."""

    battery_group: Box
    bay: Box
    payload: Optional[Box]
    generator: Optional[Box]
    fuel_m3: float
    has_nose_camera_on_wheels: bool = False  # such a pod's nose is blunt (`PodShape.nose_length_m`)

    def __post_init__(self) -> None:
        sides = [side for box in (self.battery_group, self.bay, self.payload, self.generator) if box for side in box]
        if not all(math.isfinite(s) and s > 0.0 for s in sides) or not 0.0 <= self.fuel_m3 < math.inf:
            raise ValueError(f"the pod's contents need positive, finite sizes and a fuel volume of 0 or more: {self}")

    @property
    def on_the_axis(self) -> tuple[Box, ...]:
        """The boxes the packer keeps on the pod's axis (the battery and the bay sit as low as they can in a kit)."""
        return tuple(box for box in (self.payload, self.generator) if box is not None)

    @property
    def boxes(self) -> tuple[Box, ...]:
        return (self.battery_group, self.bay, *self.on_the_axis)


@dataclass(frozen=True)
class PodOption:
    """One way to arrange the contents, with the choices to store when it wins (`SizingOutput.battery_box_m`,
    `avionics_lanes`)."""

    battery_box_m: Box
    avionics_lanes: int
    contents: PodContents


@dataclass(frozen=True)
class PodMargins:
    """What a kit pod keeps between its skin and a part's opening: beside it, under it and over it."""

    side_m: float
    bottom_m: float
    top_m: float


def kit_margins(settings: FabricationSettings) -> PodMargins:
    """What a kit cut with these settings needs, from the parts' own sizes. Side: the cover, then a former's tab or the
    crutch rail, whichever is wider. Bottom and top: the cover, a web and a stringer. The wing's tubes and side plates
    need no more over a box: only the avionics bay stands under them, and it is low enough to pass. `pod_for` always
    uses the default settings' margins (KIT_MARGINS), whatever the run's: with other stock the kit search has to make
    up the difference."""
    cover: float = settings.fuselage_cover_thickness_m
    above_and_below: float = cover + MIN_WEB_M + settings.stringer_side_m
    return PodMargins(side_m=cover + max(TAB_ROOM_M, settings.crutch_rail_min_m),
                      bottom_m=above_and_below, top_m=above_and_below)


KIT_MARGINS: Final[PodMargins] = kit_margins(DEFAULT_FABRICATION)  # the only margins `pod_for` uses
POD_CACHE_SIZE: Final[int] = 4096  # pods of contents kept (`pod_for`, the two sections)


# ----------------------------------------------------------------------------------------- the pod ---
def _corner_drop_m(room: PodSection, half_width_m: float) -> float:
    """How far the room's rounded corner comes in from its flat floor (or roof) at `half_width_m` from the middle."""
    return room.half_height_m - room.half_height_at(min(half_width_m, room.half_width_m))


def _settled_height_m(width_m: float, needed: Callable[[PodShape], float]) -> float:
    """The least height that is enough for the corners it brings. It starts from the largest corners this width can have
    and comes down: a lower pod has smaller corners, which ask for less height, by a quarter of the step at most,
    or two thirds of it for a fuel tank."""
    height: float = needed(PodShape.flat(width_m, width_m, width_m))
    for _ in range(CORNER_PASSES):
        height = needed(PodShape.flat(width_m, height, width_m))
    return height


@functools.lru_cache(maxsize=POD_CACHE_SIZE)
def _kit_section_m(contents: PodContents, min_width_m: float) -> tuple[float, float]:
    """(width, height) of a kit pod, by the default settings' margins (KIT_MARGINS)."""
    side, bottom, top = KIT_MARGINS.side_m, KIT_MARGINS.bottom_m, KIT_MARGINS.top_m
    beside_tank: float = (1.0 - TANK_SECTION_FRACTION) if contents.fuel_m3 > 0.0 else math.inf
    width: float = max(min_width_m, *(box[1] + COMPONENT_GAP_M + 2.0 * side for box in contents.boxes),
                       (COMPONENT_GAP_M + 2.0 * side) / beside_tank)

    def needed(pod: PodShape) -> float:
        room = pod.full_section.inset(bottom)

        def height_for(box: Box, is_low: bool) -> float:
            foot: float = bottom + _corner_drop_m(room, 0.5 * (box[1] + COMPONENT_GAP_M))
            head: float = max(top, foot)
            return box[2] + COMPONENT_GAP_M + (foot + head if is_low else 2.0 * head)
        low = (height_for(box, True) for box in (contents.battery_group, contents.bay))
        tank_foot: float = bottom + _corner_drop_m(room, 0.5 * (TANK_SECTION_FRACTION * width + COMPONENT_GAP_M))
        return max(*low, (COMPONENT_GAP_M + 2.0 * max(top, tank_foot)) / beside_tank,
                   *(height_for(box, False) for box in contents.on_the_axis))
    return width, _settled_height_m(width, needed)


@functools.lru_cache(maxsize=POD_CACHE_SIZE)
def _shell_section_m(contents: PodContents, min_width_m: float) -> tuple[float, float]:
    """(width, height) of a pod without a kit: every box on the axis (`components.fits_section`)."""
    width: float = max(min_width_m, *(box[1] / SHELL_FIT_FRACTION for box in contents.boxes))

    def needed(pod: PodShape) -> float:
        room = pod.full_section.scaled(SHELL_FIT_FRACTION)
        return max((box[2] + 2.0 * _corner_drop_m(room, 0.5 * box[1])) / SHELL_FIT_FRACTION for box in contents.boxes)
    return width, _settled_height_m(width, needed)


# What a kit's fit check reads behind the last box beyond the gap kept there, so that any part may stand last: balance
# needs the battery ahead of the avionics bay on one design and behind it on another.
KIT_END_ROOM_M: Final[float] = max(0.0, max(former_reach_m(
    DEFAULT_FABRICATION.sheet_for("former").thickness_m, MIN_WEB_M)) - COMPONENT_GAP_M)


def _length_m(contents: PodContents, width_m: float, height_m: float, kit_built: bool) -> float:
    """Everything end to end in the constant section with a gap before, between and after, and a spare one beside a
    payload, as `components.required_fuselage_length_m` counts them; in a kit also KIT_END_ROOM_M."""
    lengths: list[float] = [box[0] for box in contents.boxes]
    if contents.fuel_m3 > 0.0:
        section_m2: float = TANK_SECTION_FRACTION * width_m * TANK_SECTION_FRACTION * height_m
        lengths.append(contents.fuel_m3 * TANK_ULLAGE_FACTOR / section_m2)
    gaps: int = len(lengths) + 1 + (0 if contents.payload is None else PAYLOAD_SPARE_GAPS)
    end_room: float = KIT_END_ROOM_M if kit_built else 0.0
    return (sum(lengths) + gaps * COMPONENT_GAP_M + end_room) / CONSTANT_SECTION_SHARE


@functools.lru_cache(maxsize=POD_CACHE_SIZE)
def pod_for(contents: PodContents, kit_built: bool, length_factor: float = 1.0, min_width_m: float = 0.0,
            min_height_m: float = 0.0) -> PodShape:
    """The smallest flat pod that holds the contents, at least `min_width_m` wide and `min_height_m` high.
    `length_factor` lengthens it; one below 1 changes nothing, since the contents would no longer fit. A kit pod always
    takes the default fabrication settings' margins (KIT_MARGINS), not the run's own. A blunt nose makes the pod as
    much longer as it reaches past NOSE_WITHIN_M, so that what lies behind the firewall keeps its room, the tail
    boom's root with it, and longer again by the bay of the nose leg's spring ahead of the camera (`gear.NOSE_LEG_BAY_M`,
    Task 13f); it is at least as high as that leg inside it (`gear.NOSE_INSIDE_M` and the two covers). Cached on its arguments: sizing asks for the same contents' pod thousands of times."""
    if not (math.isfinite(length_factor) and length_factor > 0.0):
        raise ValueError(f"the pod's length factor must be positive and finite, got {length_factor!r}")
    width, height = (_kit_section_m if kit_built else _shell_section_m)(contents, min_width_m)
    has_nose: bool = contents.has_nose_camera_on_wheels
    leg_m: float = NOSE_INSIDE_M + 2.0 * DEFAULT_FABRICATION.fuselage_cover_thickness_m if has_nose else 0.0
    height = max(height, min_height_m, leg_m)
    return PodShape.flat(width, height, max(1.0, length_factor) * _length_m(contents, width, height, kit_built)
                         + (NOSE_LENGTH_M - NOSE_WITHIN_M + NOSE_LEG_BAY_M if has_nose else 0.0),
                         NOSE_LENGTH_M if has_nose else 0.0)


# ------------------------------------------------------------------------------------- arrangements ---
def _is_pouch(cell: Cell) -> bool:
    return cell.height_m < cell.width_m


def _grids(count: int) -> Iterator[tuple[int, int, int]]:
    """Every (nx, ny, nz) that holds `count` cells with less than one spare layer in each direction."""
    for nx in range(1, count + 1):
        for ny in range(1, math.ceil(count / nx) + 1):
            nz: int = math.ceil(count / (nx * ny))
            if (nx - 1) * ny * nz < count and nx * (ny - 1) * nz < count:
                yield nx, ny, nz


def _raw_boxes(cell: Cell, count: int) -> Iterator[Box]:
    """The unscaled cell grids: a round cell's long axis along x, y or z; pouches in one stack, turned every way."""
    if _is_pouch(cell):
        yield from permutations((cell.length_m, cell.width_m, count * cell.height_m))
        return
    long, across = cell.length_m, cell.width_m
    for sides in ((long, across, across), (across, long, across), (across, across, long)):
        for nx, ny, nz in _grids(count):
            yield nx * sides[0], ny * sides[1], nz * sides[2]


def _holds_cells(cell: Cell, count: int, box: Box) -> bool:
    """Whether one of the grids of `_raw_boxes` fits the box, so a pack's own box and the ones offered beside it follow
    one rule: pouches stand in one stack in both."""
    return any(all(need <= side + PACK_ROUNDING_M for need, side in zip(raw, box)) for raw in _raw_boxes(cell, count))


def pack_arrangements(cell: Cell, series: int, parallel: int, box: Box) -> tuple[Box, ...]:
    """The boxes a pack of `series` x `parallel` cells can be built in: first its own (`pack_box`'s 3 : 1.5 : 1),
    where one of its cell grids fits it, then every cell grid scaled evenly to the same volume (ARRANGEMENT_BASIS).
    A grid larger than that volume is left out: the cells would not fit it. The pack's own box often has the volume but
    not the room; it still sets the width cap (`best_pod`'s `default`). NoPackArrangementError when no box is left."""
    volume: float = math.prod(box)
    count: int = series * parallel
    found: dict[Box, None] = {box: None} if _holds_cells(cell, count, box) else {}  # keeps the order, drops repeats
    for raw in _raw_boxes(cell, count):
        scale: float = (volume / math.prod(raw)) ** (1.0 / 3.0)
        if scale >= 1.0 - GRID_SCALE_SLACK:  # a grid within the box's rounding is taken at the cells' own size
            length, width, height = (round(max(scale, 1.0) * side, PACK_SIZE_DECIMALS) for side in raw)
            found[(length, width, height)] = None
    if not found:
        raise NoPackArrangementError(
            f"no battery box can be built for {cell.name} {series}S{parallel}P: its {count} cells do not fit in "
            f"{volume * LITRES_PER_M3:.2f} L in any arrangement")
    return tuple(found)


# ---------------------------------------------------------------------------------------- the choice ---
def pod_options(pack_boxes: Sequence[Box], avionics: AvionicsSet, module_in_line: bool, payload: Optional[Box],
                generator: Optional[Box], fuel_m3: float,
                has_nose_camera_on_wheels: bool = False) -> tuple[PodOption, ...]:
    """Each pack box with the bay in one lane and in two, in the order given. `best_pod` takes these of the boxes from
    `pack_arrangements` as its options, and of the pack's own box alone as its default. `module_in_line`: the power
    module rides on the battery, else in the bay (`avionics_boxes.module_rides_in_line`). `has_nose_camera_on_wheels`:
    the pod's nose is blunt (`PodContents`)."""
    module: PowerModule = avionics.power_module
    bays = bay_layouts(bay_boxes(avionics.flight_controller, avionics.companion_computer,
                                 None if module_in_line else module, avionics.receiver, avionics.telemetry))
    return tuple(PodOption(box, lanes, PodContents(battery_group_size(box, module if module_in_line else None),
                                                   bay.size_m, payload, generator, fuel_m3, has_nose_camera_on_wheels))
                 for box in pack_boxes for lanes, bay in enumerate(bays, start=1))


def pod_cost_kg(pod: PodShape, reynolds_per_m: float, shell_kg_per_m2: float, drag_kg_per_m2: float) -> float:
    """What a pod costs the aircraft before resizing: its shell, and the battery or fuel that its drag needs."""
    drag_area_m2: float = fuselage_drag_area_m2(pod, reynolds_per_m * pod.length_m)
    return shell_kg_per_m2 * pod.wetted_area_m2 + drag_kg_per_m2 * drag_area_m2


def _width_cap_m(default: Sequence[PodShape], options: Sequence[PodShape]) -> float:
    """The widest a pod may be (WIDTH_CAP_BASIS): the default pack's own. Where that pack comes with several bay layouts
    its narrowest pod counts, so two lanes cannot raise the cap. A minimum width, or a payload, that makes the default's
    pod wide raises it. With every option wider than that, the narrowest option's: the cap is about looks, not
    feasibility. To take the lightest pod of any width, return math.inf."""
    return max(min(pod.width_m for pod in pods) for pods in (default, options)) + WIDTH_EPS_M


def best_pod(options: Sequence[PodContents], default: Sequence[PodContents], kit_built: bool, length_factor: float,
             min_width_m: float, reynolds_per_m: float, shell_kg_per_m2: float,
             drag_kg_per_m2: float, min_height_m: float = 0.0) -> tuple[int, PodShape]:
    """(index, pod) of the option whose pod costs the least weight before resizing, among those no wider than the
    default pack's pod; a tie goes to the shorter pod, then to the earlier option. `default` holds the default pack's
    own contents, one for each bay layout. They set the width cap (`_width_cap_m`) and are never picked themselves: a
    default pack that can be built is among the options too. When every option is wider, the narrowest is taken.

    The caller works the rates out once and holds them through a mass iteration, as it holds the contents (H4):
    - `shell_kg_per_m2`, of the pod's wetted area: `mass_model.pod_shell_areal_kg_m2`, the shell's own model in sizing;
    - `drag_kg_per_m2`, battery or fuel per m2 of the pod's drag area at `reynolds_per_m`:
      `mission_profile.drag_area_kg_per_m2`, which says what an electric and a hybrid design pass."""
    if not options or not default:
        raise ValueError("no contents to size a pod for: it needs the options and the default pack's own")
    if not all(math.isfinite(rate) and rate >= 0.0 for rate in (shell_kg_per_m2, drag_kg_per_m2)):
        raise ValueError(f"the weight rates must be finite and 0 or more, got {shell_kg_per_m2!r} and "
                         f"{drag_kg_per_m2!r} kg/m2")

    def pod_of(contents: PodContents) -> PodShape:
        return pod_for(contents, kit_built, length_factor, min_width_m, min_height_m)
    pods = [pod_of(contents) for contents in options]
    cap_m: float = _width_cap_m([pod_of(contents) for contents in default], pods)
    allowed = [index for index, pod in enumerate(pods) if pod.width_m <= cap_m]

    def rank(index: int) -> tuple[float, float]:
        pod = pods[index]
        return pod_cost_kg(pod, reynolds_per_m, shell_kg_per_m2, drag_kg_per_m2), pod.length_m
    best: int = min(allowed, key=rank)
    return best, pods[best]
