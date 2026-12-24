"""The kit structure no component may cross (SI, aircraft frame: x aft, y right, z up), and the internal payload's
stations clear of it.

Socket tubes and their centreline overwrap, wing-box plates and socket bosses, firewall and boom-mount bulkheads take
no openings for components: a part must keep STRUCTURE_CLEARANCE_M from each along at least one axis (it may pass
beneath the socket). Both the packer (`cad_packer`, the slider rules) and the kit gate (`kit_gate`, pod sizing) keep
the payload out of that structure with the same rule, so both offer the payload the same stations. The gate takes the
first of them as a stand-in (it places no sliders); the packer may settle on another one when it balances.

In a flat-sided pod the battery is nearly as tall as the pod and comes out through the top. So it may not stand under
the wing's tubes at any height, nor in the former ahead of them, nor where no hatch can open (`battery_keepouts`).
The avionics are low enough to pass under the tubes.
"""

from dataclasses import dataclass
from typing import Final, Sequence

import build123d as bd
import numpy as np

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent, internal_payload_box, internal_payload_stations
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.hatch import battery_limits_m, hatches
from src.tools.fabrication.kit import Kit, KitPart, KitUnavailable, TubePart
from src.tools.fabrication.tubes import SparPlan
from src.tools.fabrication.wing_parts import socket_axis_m

STRUCTURE_CLEARANCE_M: Final[float] = COMPONENT_GAP_M / 2.0  # = the kit's opening allowance round a component
STRUCTURE_PART_PREFIXES: Final[tuple[str, ...]] = (
    "WM-", "FW-", "BM-",  # wing-box plates, firewall, boom mounts
    "NC-", "NS-", "CM-", "MB-", "NV-")  # a blunt nose's plates (`nose_mount`)
STRUCTURE_TUBE_ROLES: Final[tuple[str, ...]] = ("socket",)

HATCH_LOOK_M: Final[float] = 0.002  # how far apart the battery's places are looked at for a hatch
HATCH_EDGE_M: Final[float] = 1e-4  # how sharply a place without a hatch is known

Box3 = tuple[tuple[float, float, float], tuple[float, float, float]]  # axis-aligned (min corner, max corner)


def component_box(item: PlacedComponent) -> Box3:
    (x, y, z), (lx, ly, lz) = item.center_m, item.size_m
    return (x - lx / 2, y - ly / 2, z - lz / 2), (x + lx / 2, y + ly / 2, z + lz / 2)


def clear_of_structure(item: PlacedComponent, boxes: Sequence[Box3]) -> bool:
    """Kit structure blocks in 3D: the item's box must keep STRUCTURE_CLEARANCE_M from each structure box along at
    least one axis, so a part may pass beneath the socket (unlike the x-only rule between components) without the
    kit having to cut the wing-box plates."""
    lo, hi = component_box(item)
    c = STRUCTURE_CLEARANCE_M
    return all(any(hi[k] + c <= b_lo[k] or b_hi[k] + c <= lo[k] for k in range(3)) for b_lo, b_hi in boxes)


def _part_box(part: KitPart, settings: FabricationSettings) -> Box3:
    thickness: float = settings.sheet_for(part.family).thickness_m
    box = bd.extrude(part.outline, amount=thickness, dir=(0, 0, 1)).moved(part.location).bounding_box()
    return (box.min.X, box.min.Y, box.min.Z), (box.max.X, box.max.Y, box.max.Z)


def tube_box(tube: TubePart) -> Box3:
    """Axis-aligned box around the tube: its axis segment grown by the outer radius (conservative when oblique)."""
    end = np.asarray(tube.start_m) + tube.length_m * np.asarray(tube.axis)
    radius: float = tube.tube.od_m / 2
    lo = np.minimum(tube.start_m, end) - radius
    hi = np.maximum(tube.start_m, end) + radius
    return (float(lo[0]), float(lo[1]), float(lo[2])), (float(hi[0]), float(hi[1]), float(hi[2]))


def structure_boxes(kit: Kit, settings: FabricationSettings) -> tuple[Box3, ...]:
    """Kit structure no component may cross: socket tubes and their centreline overwrap (at its wrapped OD),
    wing-box plates and socket bosses, firewall and boom-mount bulkheads (formers, crutch and trays take openings or
    belong to components)."""
    plates = [_part_box(p, settings) for p in kit.parts if p.label.startswith(STRUCTURE_PART_PREFIXES)]
    tubes = [t for t in kit.tubes if t.role in STRUCTURE_TUBE_ROLES]
    return (*plates, *(tube_box(t) for t in (*tubes, *kit.overwrap_halves())))


def _x_clear(a: PlacedComponent, b: PlacedComponent) -> bool:
    gap = COMPONENT_GAP_M
    return a.x_max + gap <= b.x_min or a.x_min >= b.x_max + gap


def clear_payload_stations(bom: SelectedBOM, layout: AircraftLayout, keep_clear: Sequence[PlacedComponent],
                           boxes: Sequence[Box3]) -> list[float]:
    """The internal payload's candidate stations (`internal_payload_stations`: nearest the constant section's centre
    first) that keep it COMPONENT_GAP_M clear in x of every internal `keep_clear` part (a hybrid's tank and generator)
    and out of the kit structure `boxes` (`clear_of_structure`); empty for an external payload."""
    box = internal_payload_box(bom)
    if box is None:
        return []
    fixed = [o for o in keep_clear if o.is_internal]
    return [x for x in internal_payload_stations(box.size_m[0], layout)
            if all(_x_clear(box.at_x(x), o) for o in fixed) and clear_of_structure(box.at_x(x), boxes)]


# ------------------------------------------------------------------------------- the battery in a flat pod ---
@dataclass(frozen=True)
class Keepout:
    """A band along the pod that the battery's box may not enter, whatever its height."""

    x0_m: float
    x1_m: float
    what: str

    def is_met(self, x0_m: float, x1_m: float) -> bool:
        return x0_m < self.x1_m and self.x0_m < x1_m


def wing_box_keepout(layout: AircraftLayout, spar: SparPlan, wrap_od_m: float,
                     settings: FabricationSettings) -> Keepout:
    """From the front of the fore former, with as many sheets as it may have, to the back of the wing's sleeve and its
    wrap, STRUCTURE_CLEARANCE_M more on either side."""
    front_m, back_m = battery_limits_m(wing_box_mount(layout, spar, settings), spar,
                                       settings.sheet_for("former").thickness_m)
    tubes_x = [socket_axis_m(layout, y)[0] for y in (0.0, spar.joint_y_m)]
    back_m = max(back_m, max(tubes_x) + 0.5 * wrap_od_m)
    return Keepout(front_m - STRUCTURE_CLEARANCE_M, back_m + STRUCTURE_CLEARANCE_M, "the wing's tubes and fore former")


def _no_hatch(kit: Kit, layout: AircraftLayout, battery: PlacedComponent, wing_box: Keepout,
              settings: FabricationSettings) -> list[Keepout]:
    """Bands of the battery's middle in which no hatch could open over it."""
    half_m = 0.5 * battery.size_m[0]
    lo, hi = half_m, layout.pod.length_m - half_m

    def is_open(x_m: float) -> bool:
        if wing_box.is_met(x_m - half_m, x_m + half_m):
            return True  # refused already
        try:
            hatches(layout, kit.spar, (battery.at_x(x_m),), settings)
        except KitUnavailable:
            return False
        return True

    def edge(good_m: float, bad_m: float) -> float:
        while abs(good_m - bad_m) > HATCH_EDGE_M:
            middle = 0.5 * (good_m + bad_m)
            good_m, bad_m = (middle, bad_m) if is_open(middle) else (good_m, middle)
        return good_m
    count = max(2, int((hi - lo) / HATCH_LOOK_M) + 2)
    looks = [(x, is_open(x)) for x in (float(v) for v in np.linspace(lo, hi, count))]
    found: list[Keepout] = []
    start = None if looks[0][1] else lo
    for (a, a_open), (b, b_open) in zip(looks, looks[1:]):
        if a_open and not b_open:
            start = edge(a, b)
        elif b_open and not a_open and start is not None:
            found += [Keepout(start, edge(b, a), "no hatch can open over the battery")]
            start = None
    return found if start is None else [*found, Keepout(start, hi, "no hatch can open over the battery")]


@dataclass(frozen=True)
class BatteryKeepouts:
    """`boxes`: bands the battery's box may not enter. `middles`: bands its middle may not stand in, because no hatch
    could open over it there."""

    boxes: tuple[Keepout, ...] = ()
    middles: tuple[Keepout, ...] = ()

    def allow(self, battery: PlacedComponent) -> bool:
        x = battery.center_m[0]
        return not (any(k.is_met(battery.x_min, battery.x_max) for k in self.boxes)
                    or any(k.x0_m < x < k.x1_m for k in self.middles))


def battery_keepouts(kit: Kit, layout: AircraftLayout, battery: PlacedComponent,
                     settings: FabricationSettings) -> BatteryKeepouts:
    """Where the `battery` may not stand along a flat pod with the wing box of `kit`; nothing in a round one."""
    if layout.pod.is_round:
        return BatteryKeepouts()
    wing_box = wing_box_keepout(layout, kit.spar, kit.overwrap.od_m, settings)
    return BatteryKeepouts((wing_box,), tuple(_no_hatch(kit, layout, battery, wing_box, settings)))
