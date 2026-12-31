"""Whether a flat-sided pod's kit holds a motor in its nose (SI), measured on the parts as cut.

The motor's plate `MP-C` is glued and bolted to the firewall, and the firewall has to stand on the crutch, which carries
the motor's pull and weight into the pod. A camera in the nose spoils both: the firewall moves forward to where the nose
is thinner than the plate, and the crutch starts only behind the camera, which is also wider than the nose's cover. No
other size of pod cures that: such a kit is not ready to build. A blunt nose has a full-size firewall and two plates on
edge that lead past the camera (`nose_mount`); they count here when they really touch what they join. Whether they are
strong enough is `nose_checks`' question.

A motor at the end of the tail boom has no plate here. Its load, like the tail's, goes through the boom mounts into the
cover of the tail cone, which stays closed: `boom_end` checks the mounts and the cover beside them.
"""

from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.kit import KitPart, part_solid
from src.tools.fabrication.nose_mount import BOX_LABELS, CHEEK_PREFIX, LEAST_LAP_M
from src.tools.fabrication.tubes import AREA_EPS_M2, FIT_EPS_M
from src.units import MM_PER_M

NOSE_PLATE_LABEL: Final[str] = "MP-C"  # `fittings.cruise_motor_plate`
FIREWALL_PREFIX: Final[str] = "FW-"
CRUTCH_LABELS: Final[tuple[str, ...]] = ("C-1", "C-1a")  # whole, or its first piece


def _box(part: KitPart, settings: FabricationSettings) -> bd.BoundBox:
    return part_solid(part, settings).bounding_box()


def _is_led_past(parts: Sequence[KitPart], firewall_m: tuple[float, float], crutch: bd.BoundBox,
                 settings: FabricationSettings) -> bool:
    """Two plates on edge (`nose_mount`) lead from the firewall to the crutch, as cut: the tabs of each go through all
    of the firewall, its end stands against a former, and it lies against the crutch's edge for long enough."""
    cheeks = [_box(p, settings) for p in parts if p.label in (f"{CHEEK_PREFIX}R", f"{CHEEK_PREFIX}L")]  # outer sheets
    formers = [p.location.position.X for p in parts if p.family == "former"]
    beside = [_box(p, settings) for p in parts if p.family == "crutch"]
    half_m = max(max(abs(box.min.Y), abs(box.max.Y)) for box in beside)

    def holds(cheek: bd.BoundBox) -> bool:
        lap_m = cheek.max.X - max(crutch.min.X, cheek.min.X)
        return (cheek.min.X <= firewall_m[0] + FIT_EPS_M and lap_m >= LEAST_LAP_M - FIT_EPS_M
                and any(abs(x - cheek.max.X) <= FIT_EPS_M for x in formers)
                and max(abs(cheek.min.Y), abs(cheek.max.Y)) <= half_m + FIT_EPS_M)
    return len(cheeks) == 2 and cheeks[0].min.Y * cheeks[1].min.Y < 0.0 and all(holds(cheek) for cheek in cheeks)


def _is_on_a_box(parts: Sequence[KitPart], plate: KitPart, firewall: Sequence[KitPart],
                 settings: FabricationSettings) -> bool:
    """A box (`nose_mount`) joins the motor's plate to the firewall, as cut: its front lies against the plate, and both
    its sides reach from that front through all of the firewall."""
    held = {p.label: _box(p, settings) for p in parts if p.label in BOX_LABELS}
    if len(held) < len(BOX_LABELS):
        return False
    front, sides = held[BOX_LABELS[0]], [held[label] for label in BOX_LABELS[1:]]
    back_m = max(_box(p, settings).max.X for p in firewall)
    return abs(front.min.X - _box(plate, settings).max.X) <= FIT_EPS_M and all(
        side.min.X <= front.min.X + FIT_EPS_M and side.max.X >= back_m - FIT_EPS_M for side in sides)


def crutch_gap_m(parts: Sequence[KitPart], settings: FabricationSettings) -> float:
    """How far behind the firewall the crutch starts; 0 when the two touch, or when the nose's side plates lead from one
    to the other."""
    walls = [_box(p, settings) for p in parts if p.label.startswith(FIREWALL_PREFIX)]
    crutch = min((_box(p, settings) for p in parts if p.label in CRUTCH_LABELS), key=lambda box: box.min.X)
    front_m, back_m = min(wall.min.X for wall in walls), max(wall.max.X for wall in walls)
    gap_m: float = crutch.min.X - back_m
    return gap_m if gap_m > FIT_EPS_M and not _is_led_past(parts, (front_m, back_m), crutch, settings) else 0.0


def _overhangs(plate: KitPart, sheet: KitPart) -> bool:
    """Some of the plate's wood stands outside `sheet`; both are sections of the pod, y across and z up."""
    faces = [part.outline.moved(bd.Location((part.location.position.Y, part.location.position.Z, 0.0)))
             for part in (plate, sheet)]
    return bool(faces[0].cut(faces[1]).area > AREA_EPS_M2)


def mount_fault(parts: Sequence[KitPart], settings: FabricationSettings,
                motor: Optional[PlacedComponent] = None) -> Optional[str]:
    """Why the kit does not hold its motor, in words for its build sheet; None when it does, or when no motor stands in
    the nose. `motor`: where it is packed."""
    plate = next((p for p in parts if p.label == NOSE_PLATE_LABEL), None)
    if plate is None:
        return None
    firewall = [p for p in parts if p.label.startswith(FIREWALL_PREFIX)]
    faults = []
    if any(_overhangs(plate, sheet) for sheet in firewall):
        size, across = firewall[0].outline.bounding_box().size, plate.outline.bounding_box().size.X
        faults += [f"the firewall is only {size.X * MM_PER_M:.1f} x {size.Y * MM_PER_M:.1f} mm, and the plate "
                   f"{NOSE_PLATE_LABEL} that holds the motor is {across * MM_PER_M:.1f} mm across"]
    off_m = 0.0 if motor is None else _box(plate, settings).min.X - motor.x_max
    if abs(off_m) > FIT_EPS_M:
        where = "ahead of" if off_m > 0.0 else "inside"
        faults += [f"the motor stands {abs(off_m) * MM_PER_M:.1f} mm {where} its plate"]
    ahead_m = min(_box(p, settings).min.X for p in firewall) - _box(plate, settings).max.X
    if ahead_m > FIT_EPS_M and not _is_on_a_box(parts, plate, firewall, settings):
        faults += [f"the motor's plate stands {ahead_m * MM_PER_M:.0f} mm ahead of the firewall with nothing between "
                   "them"]
    gap_m = crutch_gap_m(parts, settings)
    if gap_m > 0.0:
        faults += [f"the crutch starts {gap_m * MM_PER_M:.0f} mm behind the firewall, so nothing carries the motor's "
                   "pull and weight into the pod"]
    if not faults:
        return None
    return f"Do not build or fly this kit: its nose does not hold the motor. In this kit {', and '.join(faults)}"
