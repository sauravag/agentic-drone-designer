"""Where the tail of a flat pod touches the ground first (Task 13f fix round 4), in structural axes (x aft, z up).

A runway aircraft with a centre tail boom carries a tail skid (`fabrication.tail_skid`): a carbon strip whose root is
glued in a block under the boom ahead of its end and which leads aft and down to its tip, under the boom's end. That
tip is the tail's ground point: the gear's height at the take-off rotation, the tail strike, the landing attitude, the
skid's effective mass and lever and the note's angle all read it from `tail_point_of` (sizing: `tail_ground_m`). Any
other design touches with the underside of the boom's end, as before."""
from __future__ import annotations

from typing import TYPE_CHECKING, Final, Optional, Sequence

from src.tools.gear import PropellerDisc

if TYPE_CHECKING:
    from src.tools.aero_cad.layout import AircraftLayout

Point = tuple[float, float]

SKID_DROP_M: Final[float] = 0.045
SKID_DROP_BASIS: Final[str] = (
    "design choice, 2026-12-26 (Task 13f fix round 4): the skid's tip, under the boom's end, 45 mm below the boom's "
    "underside. A sprung skid must touch below everything rigid at the tail by as much as it gives, or the rigid part "
    "touches before the strip has given; here the strip has 45 mm less its own thickness to give before its tip meets "
    "the boom (`tail_skid.holds`), and g1's searched give is about 37.5 mm (round 3). At the boom's end the touch keeps "
    "the lever of the boom's end and costs the gear the least height a give of that size can")
SKID_MOST_LONG_M: Final[float] = 0.25  # stand-in: the strip's free length under the boom ahead of its end
SKID_GROOVE_M: Final[float] = 0.060  # design choice: of the strip held in the block's slot


def skid_contact_m(end_m: Point) -> Point:
    """The skid's tip under the boom's end `end_m` (x, z of the end's underside): where it touches (SKID_DROP_BASIS)."""
    return end_m[0], end_m[1] - SKID_DROP_M


def skid_box_m(end_m: Point) -> tuple[float, float, float, float]:
    """(x_min, x_max, z_min, z_max) that the skid, its block and its give can take, the longest strip allowed: from its
    block ahead of the boom's end to its tip under it, nothing behind it."""
    return end_m[0] - SKID_MOST_LONG_M - SKID_GROOVE_M, end_m[0], end_m[1] - SKID_DROP_M, end_m[1]


def tail_ground_m(launch: str, end_m: Optional[Point], discs: Sequence[PropellerDisc]) -> Optional[Point]:
    """The tail's ground point: the skid's contact on a runway aircraft, else the boom end's underside `end_m`; None
    without a boom (`gear.GearInputs.tail_point`). `discs`: the propellers (round 4, B)."""
    if end_m is None or launch != "runway":
        return end_m
    return skid_contact_m(end_m)


def tail_point_of(layout: AircraftLayout, launch: str) -> Optional[Point]:
    """`tail_ground_m` of a laid-out aircraft."""
    prop = layout.propeller
    return tail_ground_m(launch, layout.boom_end_point, (PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m),))
