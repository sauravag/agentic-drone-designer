"""The tail skid under the boom's end (Task 13f fix round 2, ruling R4): its load by energy, stopped by its own give.
Its place and its tip's depth are `tail_contact`'s (fix round 4): nothing of it lies behind the boom's end.

Called by `boom_loads` (the skid's case on the boom's mount) and `main_legs` (the kit's words, its rows and the part).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS, PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.main_leaf import LEAF_ALLOW_PA, LEAF_E_PA, LEAF_KG_M3, STRIPS_M
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA
from src.schemas.fabrication import BIRCH_DENSITY_KG_M3, DEFAULT_FABRICATION, FabricationSettings
from src.tools.tail_contact import SKID_DROP_M, SKID_GROOVE_M, SKID_MOST_LONG_M

SKID_LOAD_BASIS: Final[str] = (
    "coordinator's ruling R4, 2026-12-26: 14 CFR 23.481(a)(2) lands a nose-wheel aircraft tail-down at the lesser of "
    "its stalling attitude and the most that clears every part, so in the design landing nothing touches; the skid "
    "takes a touch past it. It is not a tail-wheel obstruction load (23.497(a) is a tail-wheel condition) and not the "
    "main leaf's peak. On a pusher it is the device of 23.497(c) / 23.925(b), for which 'design loads must be "
    "established': here by energy, the tail's effective mass m k^2 / (k^2 + l^2) (k from the packed pitch inertia, l "
    "the CG to the skid) arriving at 23.473(d)'s 2.13 m/s, stopped by the skid's own give: push = 2 E / give")
SKID_SINK_MS: Final[float] = LANDING_SINK_RATE_FLOOR_MS
SKID_GIVE_M: Final[float] = 0.030
SKID_GIVE_BASIS: Final[str] = (
    "design choice, 2026-12-26: 30 mm, above the reviewer's sum of about 26 mm for BM-2 to hold the push; checked by "
    "the boom's mount at the push it gives")
SKID_BASIS_STRIP: Final[str] = (
    "one strip of the main leaves' carbon stock (`main_leaf.STRIPS_M`, Rock West), its root's SKID_GROOVE_M glued in "
    "a slot of a wedge block of the kit's plywood glued under the boom forward of its end, the rest leading aft and "
    "down to its tip under the boom's end (`tail_contact.SKID_DROP_BASIS`), so nothing of it lies behind the end; a "
    "give that would press its tip into the boom does not hold. It is taken as a push across the strip, though the "
    "strip slopes a few degrees and the boom is nose-up at the touch: the push across it is the most there is. It is "
    "held to the "
    "leaves' allowable (`main_leaf.LEAF_ALLOW_PA`, factor 1.5 and the 0.8 knock-down in it) and bends at the leaves' "
    "modulus. Carbon, not music wire: it stores about six times the energy for its weight, and the steel bow's 17 g "
    "at the boom's end cost g1 its static margin")
SKID_BLOCK_WIDE_M: Final[float] = 0.012  # design choice: the block's width across the boom, as round 2's
GIVE_STEP_M: Final[float] = 0.0005  # the step of the search for the largest give that fits
SKID_FRICTION: Final[float] = 0.6
SKID_FRICTION_BASIS: Final[str] = (
    "stand-in, 2026-12-26: a hard strip sliding on a dry hard runway; no sliding coefficient for it on the surface was "
    "read. It is the pull along the boom in the skid's case")


@dataclass(frozen=True)
class TailSkid:
    strip: int  # into STRIPS_M
    long_m: float
    give_m: float
    push_n: float
    energy_j: float
    ratio: float  # its stress over the allowable, the factor in it

    @property
    def thick_m(self) -> float:
        return STRIPS_M[self.strip][0]

    @property
    def wide_m(self) -> float:
        return STRIPS_M[self.strip][1]

    @property
    def along_n(self) -> float:
        return SKID_FRICTION * self.push_n

    @property
    def mass_kg(self) -> float:
        return LEAF_KG_M3 * self.thick_m * self.wide_m * (self.long_m + SKID_GROOVE_M)


def tail_kg(mass_kg: float, iyy_kgm2: float, arm_m: float) -> float:
    """The tail's effective mass at `arm_m` behind the CG (SKID_LOAD_BASIS)."""
    k2 = iyy_kgm2 / mass_kg
    return mass_kg * k2 / (k2 + arm_m**2)


def _bow(energy_j: float, strip: int, give_m: float = SKID_GIVE_M) -> TailSkid:
    """A cantilever of strip `strip` that stops `energy_j` in `give_m`."""
    thick, wide = STRIPS_M[strip]
    push = 2.0 * energy_j / give_m
    second = wide * thick**3 / 12.0
    long_m = (3.0 * LEAF_E_PA * second * give_m / push) ** (1.0 / 3.0)
    ratio = push * long_m * 0.5 * thick / second / LEAF_ALLOW_PA
    return TailSkid(strip, long_m, give_m, push, energy_j, ratio)


def _bows(energy_j: float, give_m: float = SKID_GIVE_M) -> list[TailSkid]:
    return [_bow(energy_j, strip, give_m) for strip in range(len(STRIPS_M))]


def _pressed(skid: TailSkid) -> float:
    """The strip's push on its block's slot over the plywood's crush, without the factor."""
    moment = skid.push_n * skid.long_m
    return (6.0 * moment / (skid.wide_m * SKID_GROOVE_M**2) + skid.push_n / (skid.wide_m * SKID_GROOVE_M)) \
        / BIRCH_FLAT_CRUSH_PA


def _room_ratio(skid: TailSkid) -> float:
    """The give over the room between the strip's tip and the boom's underside (SKID_DROP_M less the strip)."""
    return skid.give_m / (SKID_DROP_M - skid.thick_m)


def holds(skid: TailSkid, factor: float = 1.5) -> bool:
    return (skid.ratio <= 1.0 and skid.long_m <= SKID_MOST_LONG_M and factor * _pressed(skid) <= 1.0
            and _room_ratio(skid) <= 1.0)


def slope_sin(skid: TailSkid) -> float:
    """The sine of the strip's slope under the boom: from its slot's front end against the boom to its tip's
    underside SKID_DROP_M below it, over its whole length."""
    return min((SKID_DROP_M - skid.thick_m) / (skid.long_m + SKID_GROOVE_M), 1.0)


def block_kg(skid: TailSkid, settings: FabricationSettings) -> float:
    """The wedge block that holds the strip's root at its slope, SKID_BLOCK_WIDE_M wide over the slot, the strip deep
    at its front and the slope's drop over the slot deeper at its back: the kit's birch plywood, and its glue at the
    kit's fraction (`glue_fraction`)."""
    deep = skid.thick_m + 0.5 * SKID_GROOVE_M * slope_sin(skid)
    return BIRCH_DENSITY_KG_M3 * SKID_GROOVE_M * SKID_BLOCK_WIDE_M * deep * (1.0 + settings.glue_fraction)


def tail_skid(mass_kg: float, iyy_kgm2: float, arm_m: float, give_m: float = SKID_GIVE_M) -> TailSkid:
    """The lightest strip that stops the tail in `give_m` and holds (`holds`); else the one nearest to holding."""
    energy = 0.5 * tail_kg(mass_kg, iyy_kgm2, arm_m) * SKID_SINK_MS**2
    bows = _bows(energy, give_m)
    holding = [b for b in bows if holds(b)]
    return min(holding, key=lambda b: b.mass_kg) if holding else min(bows, key=lambda b: max(b.ratio, _pressed(b)))


def skid_rows(skid: TailSkid, boom_m: float, factor: float = 1.5) -> list[tuple[str, float, str, float]]:
    """The skid and its mount at its push, with the factor: (what, stress over its limit, case, push)."""
    case = "a tail-first touch on the tail skid"
    moment = skid.push_n * skid.long_m
    glue = min(DEFAULT_FABRICATION.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    glued = (skid.push_n + moment / SKID_GROOVE_M) / (SKID_GROOVE_M * boom_m) / glue  # the moment as a couple
    return [("the tail skid bent", skid.ratio, case, skid.push_n),
            ("the tail skid pressed in its block", factor * _pressed(skid), case, skid.push_n),
            ("glue of the tail skid's block to the boom", factor * glued, case, skid.push_n),
            ("the tail skid's tip against the boom at its give", _room_ratio(skid), case, skid.push_n)]


def searched_give_m(worst_ratio: float, fits: Callable[[float], bool]) -> Optional[float]:
    """The least give at which the skid's case passes the boom's and the tail cone's checks (round 3, item 1): they go
    as the push, so as 1 / give, and the least is SKID_GIVE_M times the worst ratio at SKID_GIVE_M; None when the strip
    does not fit at it (`fits`: within SKID_MOST_LONG_M and holding)."""
    give = SKID_GIVE_M * max(worst_ratio, 1.0)
    return give if fits(give) else None


SKID_NOTE_BASIS: Final[str] = (
    "coordinator's ruling, round 3, 2026-12-26: per 14 CFR 23.481(a)(2) nothing touches in the design tail-down "
    "landing, so a skid touch is off-design; where no give clears what holds the boom, the calculation is kept and the "
    "user is told (the user's principle: 'inform the user instead of trying to optimize this minor issue')")


def skid_note(angle_deg: float, push_n: float, overloaded: Sequence[tuple[str, float]], give_m: float) -> str:
    """The kit's note for a skid touch that what holds the boom does not take (SKID_NOTE_BASIS), at the skid's give
    `give_m` and its push."""
    said = "; ".join(f"{what}, {ratio:.2f} times its limit" for what, ratio in overloaded)
    return (f"Tail skid: landed more than about {angle_deg:.0f} degrees nose-up, the tail touches the ground first, on "
            f"its skid, which gives about {give_m * 1e3:.0f} mm and pushes about {push_n:.0f} N; that is more than what "
            f"holds the tail boom takes ({said}), so the boom's mount or the tail cone may be damaged: look at them after "
            "such a landing. This is past the design landing (14 CFR 23.481(a)(2)), in which nothing touches, and it is "
            "not checked further")



def largest_give_m(fits: Callable[[float], bool]) -> Optional[float]:
    """The largest give, in GIVE_STEP_M from the room under the boom (SKID_DROP_M) down, at which the strip `fits`;
    None when it fits at none."""
    steps = round(SKID_DROP_M / GIVE_STEP_M)
    return next((SKID_DROP_M - k * GIVE_STEP_M for k in range(steps) if fits(SKID_DROP_M - k * GIVE_STEP_M)), None)
