"""The plate the nose leg's spring pushes up on, inside the pod (Task 13f, Fix 1): `NT-1a` and `NT-1b`, two sheets of the
kit's plywood glued face to face, from the firewall's back face to just behind the coil, wall to wall across the pod,
glued to the firewall and to both of the pod's sides. The upper seat is screwed under it. It carries the spring's push
to the sides as a beam between them; how the sides then carry it to the cheeks below is not checked (NOT_CHECKED)."""

import math
from typing import Final

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.nose_gear import NoseLeg
from src.tools.fabrication import nose_leg_strength as strength
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import rect_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, ply_glue_pa
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA, BIRCH_PLY_BENDING_PA, BIRCH_PLY_PLANAR_SHEAR_PA
from src.tools.gear import NOSE_COIL_CLEAR_M, NOSE_SEAT_HALF_M

LABELS: Final[tuple[str, str]] = ("NT-1a", "NT-1b")
FAMILY: Final[str] = "plate"
SEAT_HOLE_M: Final[float] = strength.LEG_WIRES_M[-1] + 0.001  # the upper seat's hole, for the thickest wire
NOT_CHECKED: Final[str] = "how the pod's sides carry the spring's push from its plate NT-1 to the cheeks below"


def plate_x_m(leg: NoseLeg) -> tuple[float, float]:
    """Along the pod: from the firewall's back face to just behind the widest seat."""
    return leg.front_m, leg.x_m + NOSE_SEAT_HALF_M + NOSE_COIL_CLEAR_M


def plate_parts(leg: NoseLeg, spring: strength.LegSpring, half_width_m: float,
                settings: FabricationSettings) -> tuple[KitPart, ...]:
    """The two sheets over the upper seat, `half_width_m` to either side of the pod's middle."""
    x0, x1 = plate_x_m(leg)
    face = rect_face(x0, -half_width_m, x1, half_width_m)
    under, sheet = leg.plate_m(spring.free_m, strength.PRELOAD_M), settings.sheet_for(FAMILY).thickness_m
    return tuple(KitPart(label, FAMILY, face, bd.Location((0.0, 0.0, under + k * sheet)))
                 for k, label in enumerate(LABELS))


def plate_rows(leg: NoseLeg, spring: strength.LegSpring, half_width_m: float, case: str,
               settings: FabricationSettings) -> list[tuple[str, float, str, float]]:
    """(what, stress over its limit without the factor, case, push) under the spring's peak: the plate bent as a beam
    between the pod's sides with the push in its middle, its glue to the sides along its two ends, and the upper seat
    pressed into it."""
    x0, x1 = plate_x_m(leg)
    deep, thick = x1 - x0, 2.0 * settings.sheet_for(FAMILY).thickness_m
    push, span = spring.peak_n, 2.0 * half_width_m
    bent = BENDING_FACTOR * push * span / 4.0 / (deep * thick**2)
    glued = 0.5 * push / (deep * thick) / min(ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    pressed = push / (0.25 * math.pi * (spring.seat_m**2 - SEAT_HOLE_M**2)) / BIRCH_FLAT_CRUSH_PA
    return [("the spring's plate NT-1 bent", bent / BIRCH_PLY_BENDING_PA, case, push),
            ("glue of the spring's plate NT-1 to the pod's sides", glued, case, push),
            ("the spring's plate NT-1 pressed by the upper seat", pressed, case, push)]
