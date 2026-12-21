"""The kit structure no component may cross (SI, aircraft frame: x aft, y right, z up), and the internal payload's
stations clear of it.

Socket tubes and their centreline overwrap, wing-box plates and socket bosses, firewall and boom-mount bulkheads take
no openings for components: a part must keep STRUCTURE_CLEARANCE_M from each along at least one axis (it may pass
beneath the socket). Both the packer (`cad_packer`, the slider rules) and the kit gate (`kit_gate`, pod sizing) keep
the payload out of that structure with the same rule, so both offer the payload the same stations. The gate takes the
first of them as a stand-in (it places no sliders); the packer may settle on another one when it balances.
"""

from typing import Final, Sequence

import build123d as bd
import numpy as np

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent, internal_payload_box, internal_payload_stations
from src.tools.fabrication.kit import Kit, KitPart, TubePart

STRUCTURE_CLEARANCE_M: Final[float] = COMPONENT_GAP_M / 2.0  # = the kit's opening allowance round a component
STRUCTURE_PART_PREFIXES: Final[tuple[str, ...]] = ("WM-", "FW-", "BM-")  # wing-box plates, firewall, boom mounts
STRUCTURE_TUBE_ROLES: Final[tuple[str, ...]] = ("socket",)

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
