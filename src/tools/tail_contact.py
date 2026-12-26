"""Where the tail of a flat pod touches the ground first (Task 13f fix rounds 4 and 5), in structural axes (x aft, z
up).

A wheeled runway aircraft with a centre tail boom carries a flush wear strip under the boom's end (WEAR_STRIP_BASIS):
the tail's ground point is the underside of the boom's end lowered by the strip's thickness. The gear's height at the
take-off rotation, the tail strike, the landing attitude and the note of a tail-first touch all read it from
`tail_point_of` (sizing: `tail_ground_m`). Any other design, and one whose strip would reach a propeller's plane
(`strip_refusal`), touches with the underside of the boom's end, as before. A tail-first touch in a landing is told to
the user (`tail_touch_note`), never a fault."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.gear import GearGeometry, PropellerDisc
from src.tools.main_leaf import LEAF_KG_M3, STRIPS_M

if TYPE_CHECKING:
    from src.tools.aero_cad.layout import AircraftLayout

Point = tuple[float, float]

WEAR_STRIP: Final[int] = 1  # into `main_leaf.STRIPS_M`: 0.040 x 0.166 in
WEAR_STRIP_LONG_M: Final[float] = 0.060
WEAR_STRIP_BASIS: Final[str] = (
    "coordinator's ruling, Task 13f fix round 5, 2026-12-26: on a wheeled tractor the tail gets a flush wear strip, not "
    "a sprung skid (the user, 2026-12-26: 'A little rounded metal strip on the tail will prevent damage by accepting "
    "the bumps'; and a tail-first touch is told, not optimised). No wear strip exists on this branch, so it is one "
    "strip of the main leaves' carbon stock (`main_leaf.STRIPS_M`, Rock West's 0.040 x 0.166 in, R-REC-166) laid flat "
    "and epoxied under the boom's end, its ends and edges rounded with fine abrasive; 60 mm long, a design choice. It "
    "adds only its thickness below the boom")


def strip_thick_m() -> float:
    """The wear strip's thickness: all it adds below the boom."""
    return STRIPS_M[WEAR_STRIP][0]


def strip_kg(settings: FabricationSettings) -> float:
    """The strip and its epoxy, at the kit's glue fraction."""
    thick, wide = STRIPS_M[WEAR_STRIP]
    return LEAF_KG_M3 * thick * wide * WEAR_STRIP_LONG_M * (1.0 + settings.glue_fraction)


def strip_contact_m(end_m: Point) -> Point:
    """Where the strip under the boom's end `end_m` (x, z of the end's underside) touches."""
    return end_m[0], end_m[1] - strip_thick_m()


def strip_box_m(end_m: Point) -> tuple[float, float, float, float]:
    """(x_min, x_max, z_min, z_max) of the strip: under the boom, ending at its end, nothing behind it."""
    return end_m[0] - WEAR_STRIP_LONG_M, end_m[0], end_m[1] - strip_thick_m(), end_m[1]


def strip_refusal(end_m: Point, discs: Sequence[PropellerDisc], rotors: Sequence[PropellerDisc] = ()) -> Optional[str]:
    """Why no strip may go under the boom's end `end_m`; None when it may. It may never reach a propeller: no cruise
    propeller's plane (`discs`, turning across the flight) and no lift rotor's level plane (`rotors`) may cross it."""
    x_min, x_max, z_min, z_max = strip_box_m(end_m)
    for disc in discs:
        if x_min <= disc.x_m <= x_max:
            return (f"the propeller's plane, {disc.x_m * 1e3:.0f} mm from the nose, crosses where the strip would be "
                    f"({x_min * 1e3:.0f} to {x_max * 1e3:.0f} mm)")
    for rotor in rotors:
        if z_min <= rotor.z_m <= z_max:
            return f"a lift rotor's plane, {rotor.z_m * 1e3:.1f} mm high, crosses where the strip would be"
    return None


def tail_ground_m(launch: str, end_m: Optional[Point], discs: Sequence[PropellerDisc],
                  rotors: Sequence[PropellerDisc] = ()) -> Optional[Point]:
    """The tail's ground point: the wear strip's on a runway aircraft that may carry one (`strip_refusal`), else the
    boom end's underside `end_m`; None without a boom (`gear.GearInputs.tail_point`)."""
    if end_m is None or launch != "runway" or strip_refusal(end_m, discs, rotors) is not None:
        return end_m
    return strip_contact_m(end_m)


def _discs(layout: AircraftLayout) -> tuple[tuple[PropellerDisc, ...], tuple[PropellerDisc, ...]]:
    """The layout's cruise propeller and its lift rotors (level discs)."""
    prop = layout.propeller
    rotors = tuple(PropellerDisc(x, z, layout.rotor_diameter_m) for x, _, z in layout.rotor_positions)
    return (PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m),), rotors


def tail_point_of(layout: AircraftLayout, launch: str) -> Optional[Point]:
    """`tail_ground_m` of a laid-out aircraft."""
    return tail_ground_m(launch, layout.boom_end_point, *_discs(layout))


def strip_refusal_of(layout: AircraftLayout) -> Optional[str]:
    """`strip_refusal` of a laid-out aircraft; None without a boom's end."""
    end = layout.boom_end_point
    return None if end is None else strip_refusal(end, *_discs(layout))


def has_wear_strip(layout: AircraftLayout, launch: str) -> bool:
    """Whether the laid-out aircraft carries the wear strip under its boom's end."""
    point = tail_point_of(layout, launch)
    return point is not None and point != layout.boom_end_point


def landing_touch_deg(gear: GearGeometry, point: Point) -> float:
    """The nose-up angle on the main wheels, their legs at their landing give, at which `point` touches the ground."""
    main = next(c for c in gear.contacts if not c.steerable)
    return math.degrees(math.atan2(point[1] - main.z_m - gear.main_give_m, point[0] - main.x_m))


def tail_touch_note(angle_deg: float) -> str:
    """The sheet's words on a tail-first touch at `angle_deg` (`landing_touch_deg`): information, never a fault. The
    build sheet ends each note with its full stop (`kit_export`)."""
    return (f"If the aircraft is landed with the nose more than about {math.floor(angle_deg)} degrees up, the end of the "
            "tail boom touches the ground before the main wheels. The wear strip takes a light touch; a hard one can "
            "damage the boom")
