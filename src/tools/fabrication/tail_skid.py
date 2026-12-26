"""The tail skid under the boom's end (Task 13f fix round 2, ruling R4): its load by energy, stopped by its own give.

Called by `boom_loads` (the skid's case on the boom's mount) and `main_legs` (the kit's words, its rows and the part).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS, PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.main_leaf import LEAF_ALLOW_PA, LEAF_E_PA, LEAF_KG_M3, STRIPS_M
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA
from src.schemas.fabrication import DEFAULT_FABRICATION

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
    "one strip of the main leaves' carbon stock (`main_leaf.STRIPS_M`, Rock West), trailing straight back under the "
    "boom's end, its front SKID_GROOVE_M glued in a slot of a plywood block glued under the boom; it is held to the "
    "leaves' allowable (`main_leaf.LEAF_ALLOW_PA`, factor 1.5 and the 0.8 knock-down in it) and bends at the leaves' "
    "modulus. Carbon, not music wire: it stores about six times the energy for its weight, and the steel bow's 17 g "
    "at the boom's end cost g1 its static margin")
SKID_MOST_LONG_M: Final[float] = 0.25  # stand-in: what trails behind the boom's end
SKID_GROOVE_M: Final[float] = 0.060  # design choice: of the strip held in the block's slot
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


def _bow(energy_j: float, strip: int) -> TailSkid:
    """A cantilever of strip `strip` that stops `energy_j` in SKID_GIVE_M."""
    thick, wide = STRIPS_M[strip]
    push = 2.0 * energy_j / SKID_GIVE_M
    second = wide * thick**3 / 12.0
    long_m = (3.0 * LEAF_E_PA * second * SKID_GIVE_M / push) ** (1.0 / 3.0)
    ratio = push * long_m * 0.5 * thick / second / LEAF_ALLOW_PA
    return TailSkid(strip, long_m, SKID_GIVE_M, push, energy_j, ratio)


def _bows(energy_j: float) -> list[TailSkid]:
    return [_bow(energy_j, strip) for strip in range(len(STRIPS_M))]


def _pressed(skid: TailSkid) -> float:
    """The strip's push on its block's slot over the plywood's crush, without the factor."""
    moment = skid.push_n * skid.long_m
    return (6.0 * moment / (skid.wide_m * SKID_GROOVE_M**2) + skid.push_n / (skid.wide_m * SKID_GROOVE_M)) \
        / BIRCH_FLAT_CRUSH_PA


def _holds(skid: TailSkid, factor: float = 1.5) -> bool:
    return skid.ratio <= 1.0 and skid.long_m <= SKID_MOST_LONG_M and factor * _pressed(skid) <= 1.0


def tail_skid(mass_kg: float, iyy_kgm2: float, arm_m: float) -> TailSkid:
    """The lightest strip that stops the tail and holds (`_holds`); else the one nearest to holding."""
    energy = 0.5 * tail_kg(mass_kg, iyy_kgm2, arm_m) * SKID_SINK_MS**2
    bows = _bows(energy)
    holding = [b for b in bows if _holds(b)]
    return min(holding, key=lambda b: b.mass_kg) if holding else min(bows, key=lambda b: max(b.ratio, _pressed(b)))


def skid_rows(skid: TailSkid, boom_m: float, factor: float = 1.5) -> list[tuple[str, float, str, float]]:
    """The skid and its mount at its push, with the factor: (what, stress over its limit, case, push)."""
    case = "a tail-first touch on the tail skid"
    moment = skid.push_n * skid.long_m
    glue = min(DEFAULT_FABRICATION.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    glued = (skid.push_n + moment / SKID_GROOVE_M) / (SKID_GROOVE_M * boom_m) / glue  # the moment as a couple
    return [("the tail skid bent", skid.ratio, case, skid.push_n),
            ("the tail skid pressed in its block", factor * _pressed(skid), case, skid.push_n),
            ("glue of the tail skid's block to the boom", factor * glued, case, skid.push_n)]
