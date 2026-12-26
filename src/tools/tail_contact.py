"""Where the tail of a flat pod touches the ground first (Task 13f fix round 4), in structural axes (x aft, z up).

A runway aircraft with a centre tail boom carries a tail skid (`fabrication.tail_skid`): a carbon strip whose root is
glued in a block under the boom ahead of its end and which leads aft and down to its tip, under the boom's end. That
tip is the tail's ground point: the gear's height at the take-off rotation, the tail strike, the landing attitude, the
skid's effective mass and lever and the note's angle all read it from `tail_point_of` (sizing: `tail_ground_m`). Any
other design, and one whose skid would reach a propeller (`skid_refusal`), touches with the underside of the boom's
end, as before."""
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


def skid_refusal(end_m: Point, discs: Sequence[PropellerDisc], rotors: Sequence[PropellerDisc] = ()) -> Optional[str]:
    """Why a skid under the boom's end `end_m` may not be fitted (round 4, B); None when it may. It may never reach a
    propeller: no cruise propeller's plane (`discs`, turning across the flight) and no lift rotor's level plane
    (`rotors`) may cross what the skid can take (`skid_box_m`); and a propeller behind its tip that hangs lower touches
    the ground first at every nose-up attitude, so a skid there keeps nothing off it."""
    x_min, x_max, z_min, z_max = skid_box_m(end_m)
    tip_x, tip_z = skid_contact_m(end_m)
    for disc in discs:
        if x_min <= disc.x_m <= x_max:
            return (f"the propeller's plane, {disc.x_m * 1e3:.0f} mm from the nose, crosses where the skid would be "
                    f"({x_min * 1e3:.0f} to {x_max * 1e3:.0f} mm)")
        if disc.x_m >= tip_x and disc.z_m - 0.5 * disc.diameter_m < tip_z:
            return (f"the propeller behind the boom's end hangs {(tip_z - disc.z_m + 0.5 * disc.diameter_m) * 1e3:.0f} "
                    "mm lower than a skid's tip would: it touches the ground first at every nose-up attitude, so a "
                    "skid would keep nothing off it")
    for rotor in rotors:
        if z_min <= rotor.z_m <= z_max:
            return f"a lift rotor's plane, {rotor.z_m * 1e3:.0f} mm high, crosses the depth the skid would take"
    return None


def tail_ground_m(launch: str, end_m: Optional[Point], discs: Sequence[PropellerDisc],
                  rotors: Sequence[PropellerDisc] = ()) -> Optional[Point]:
    """The tail's ground point: the skid's contact on a runway aircraft that may carry one (`skid_refusal`), else the
    boom end's underside `end_m`; None without a boom (`gear.GearInputs.tail_point`)."""
    if end_m is None or launch != "runway" or skid_refusal(end_m, discs, rotors) is not None:
        return end_m
    return skid_contact_m(end_m)


def _discs(layout: AircraftLayout) -> tuple[tuple[PropellerDisc, ...], tuple[PropellerDisc, ...]]:
    """The layout's cruise propeller and its lift rotors (level discs)."""
    prop = layout.propeller
    rotors = tuple(PropellerDisc(x, z, layout.rotor_diameter_m) for x, _, z in layout.rotor_positions)
    return (PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m),), rotors


def tail_point_of(layout: AircraftLayout, launch: str) -> Optional[Point]:
    """`tail_ground_m` of a laid-out aircraft."""
    return tail_ground_m(launch, layout.boom_end_point, *_discs(layout))


def skid_refusal_of(layout: AircraftLayout) -> Optional[str]:
    """`skid_refusal` of a laid-out aircraft; None without a boom's end."""
    end = layout.boom_end_point
    return None if end is None else skid_refusal(end, *_discs(layout))
