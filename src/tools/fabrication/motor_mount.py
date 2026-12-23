"""Whether a flat-sided pod's kit holds a motor in its nose (SI), measured on the parts as cut.

The motor's plate `MP-C` is glued and bolted to the firewall, and the firewall has to stand on the crutch, which carries
the motor's pull and weight into the pod. A camera in the nose spoils both: the firewall moves forward to where the nose
is thinner than the plate, and the crutch starts only behind the camera, which is also wider than the nose's cover. No
other size of pod cures that, so the kit is not ready to build until it has another mount.

A motor at the end of the tail boom has no plate here. Its load, like the tail's, goes through the boom mounts into the
cover of the tail cone, which stays closed. No check follows it there, and the build sheet says so.
"""

from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.kit import KitPart, part_solid
from src.tools.fabrication.tubes import AREA_EPS_M2, FIT_EPS_M
from src.units import MM_PER_M

NOSE_PLATE_LABEL: Final[str] = "MP-C"  # `fittings.cruise_motor_plate`
FIREWALL_PREFIX: Final[str] = "FW-"
CRUTCH_LABELS: Final[tuple[str, ...]] = ("C-1", "C-1a")  # whole, or its first piece


def crutch_gap_m(parts: Sequence[KitPart], settings: FabricationSettings) -> float:
    """How far behind the firewall the crutch starts; 0 when the two touch."""
    firewall = max(part_solid(p, settings).bounding_box().max.X for p in parts if p.label.startswith(FIREWALL_PREFIX))
    crutch = min(part_solid(p, settings).bounding_box().min.X for p in parts if p.label in CRUTCH_LABELS)
    gap_m: float = crutch - firewall
    return gap_m if gap_m > FIT_EPS_M else 0.0


def _overhangs(plate: KitPart, sheet: KitPart) -> bool:
    """Some of the plate's wood stands outside `sheet`; both are sections of the pod, y across and z up."""
    faces = [part.outline.moved(bd.Location((part.location.position.Y, part.location.position.Z, 0.0)))
             for part in (plate, sheet)]
    return bool(faces[0].cut(faces[1]).area > AREA_EPS_M2)


def mount_fault(parts: Sequence[KitPart], settings: FabricationSettings) -> Optional[str]:
    """Why the kit does not hold its motor, in words for its build sheet; None when it does, or when no motor stands in
    the nose."""
    plate = next((p for p in parts if p.label == NOSE_PLATE_LABEL), None)
    if plate is None:
        return None
    firewall = [p for p in parts if p.label.startswith(FIREWALL_PREFIX)]
    faults = []
    if any(_overhangs(plate, sheet) for sheet in firewall):
        size, across = firewall[0].outline.bounding_box().size, plate.outline.bounding_box().size.X
        faults += [f"the firewall is only {size.X * MM_PER_M:.1f} x {size.Y * MM_PER_M:.1f} mm, and the plate "
                   f"{NOSE_PLATE_LABEL} that holds the motor is {across * MM_PER_M:.1f} mm across"]
    gap_m = crutch_gap_m(parts, settings)
    if gap_m > 0.0:
        faults += [f"the crutch starts {gap_m * MM_PER_M:.0f} mm behind the firewall, so nothing carries the motor's "
                   "pull and weight into the pod"]
    if not faults:
        return None
    return f"Do not build or fly this kit: its nose does not hold the motor. In this kit {', and '.join(faults)}"
