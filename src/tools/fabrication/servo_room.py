"""Whether a servo, with its ears, and what it moves over their travel stand clear of every part round them and inside
the pod's skin (SI, aircraft frame; task 17d), as `cowl_fit` does for the motor. The servo's box alone hid its ears:
g1's steering servo had them 0.45 mm into the motor's box and 0.55 mm into the pod's side.

`servo_solids` builds the servo as it is from its record (`aero_cad.servo_record`): its body where the placed box is,
its ears' plate over both ends of its length, `ears_up_m` above its foot (the foot at the top when it hangs, output
down). `faults` says each solid that runs into another, by how deep (the overlap's least extent), and each that stands
out of the pod's section inside its covering (`formers.inner_section`) at any of SKIN_LOOKS stations along it."""

from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.aero_cad.servo_record import ServoRecord
from src.tools.fabrication.formers import inner_section
from src.units import MM_PER_M

TOUCH_M3: Final[float] = 1e-10  # faces that only touch are no overlap
SKIN_LOOKS: Final[int] = 12
WHO: Final[str] = "the steering servo's"


def _box(lo: tuple[float, float, float], hi: tuple[float, float, float]) -> bd.Shape:
    size = tuple(b - a for a, b in zip(lo, hi))
    return bd.Box(*size, align=(bd.Align.MIN, bd.Align.MIN, bd.Align.MIN)).moved(bd.Location(lo))


def servo_solids(servo: PlacedComponent, record: ServoRecord, hanging: bool) -> dict[str, bd.Shape]:
    """Its body (the placed box) and its ears' plate, along the box's longer side across the floor."""
    lo = tuple(c - 0.5 * s for c, s in zip(servo.center_m, servo.size_m))
    hi = tuple(c + 0.5 * s for c, s in zip(servo.center_m, servo.size_m))
    along = 0 if servo.size_m[0] >= servo.size_m[1] else 1
    under = hi[2] - record.ears_up_m - record.ear_thick_m if hanging else lo[2] + record.ears_up_m
    ears_lo, ears_hi = list(lo), list(hi)
    ears_lo[along], ears_hi[along] = lo[along] - record.ear_m, hi[along] + record.ear_m
    across = 1 - along
    middle = servo.center_m[across]
    ears_lo[across], ears_hi[across] = middle - 0.5 * record.ear_width_m, middle + 0.5 * record.ear_width_m
    ears_lo[2], ears_hi[2] = under, under + record.ear_thick_m
    return {"body": _box(lo, hi), "ears": _box(tuple(ears_lo), tuple(ears_hi))}


def _depth_m(a: bd.Shape, b: bd.Shape) -> Optional[float]:
    common = a.intersect(b)
    pieces = [] if common is None else (list(common) if isinstance(common, bd.ShapeList) else [common])
    pieces = [piece for piece in pieces if piece.volume > TOUCH_M3]
    if not pieces:
        return None
    return min(bd.Compound(pieces).bounding_box().size)


def _skin_m(solid: bd.Shape, layout: AircraftLayout, settings: FabricationSettings) -> float:
    """How far the solid's box stands out of the pod's section inside its covering, at its worst station."""
    box, worst = solid.bounding_box(), 0.0
    for k in range(SKIN_LOOKS + 1):
        x = box.min.X + (box.max.X - box.min.X) * k / SKIN_LOOKS
        section = inner_section(layout, settings, x)
        for z in (box.min.Z, box.max.Z):
            half = section.half_width_at(z) if abs(z) <= section.half_height_m else 0.0
            worst = max(worst, max(abs(box.min.Y), abs(box.max.Y)) - half)
    return worst


def faults(moving: dict[str, bd.Shape], around: Sequence[tuple[str, bd.Shape]],
           layout: Optional[AircraftLayout] = None, settings: Optional[FabricationSettings] = None,
           who: str = WHO) -> list[str]:
    """Each of `moving` that runs into any of `around`, and (given the layout) each that stands out of the skin."""
    said = []
    for name, solid in moving.items():
        for other, shape in around:
            deep = _depth_m(solid, shape)
            if deep is not None:
                said += [f"{who} {name} run {deep * MM_PER_M:.2f} mm into {other}"]
        if layout is not None and settings is not None:
            out = _skin_m(solid, layout, settings)
            if out > 0.0:
                said += [f"{who} {name} stand {out * MM_PER_M:.2f} mm out of the pod's skin"]
    return said
