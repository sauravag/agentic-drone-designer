"""The tail skid under the boom's end (Task 13f fix round 2, ruling R4): its load by energy, stopped by its own give.

Called by `boom_loads` (the skid's case on the boom's mount) and `main_legs` (the kit's words, its rows and the part).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS, PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.fabrication.nose_leg_strength import MUSIC_WIRE_PA, STEEL_E_PA, STEEL_KG_M3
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
SKID_WIRES_M: Final[tuple[float, ...]] = (0.0025, 0.003, 0.0035, 0.004, 0.0045)
SKID_WIRE_ALLOW_PA: Final[float] = MUSIC_WIRE_PA[0][1] / 1.5  # 23.303 / 23.305, as R1
SKID_WIRE_BASIS: Final[str] = (
    "a straight music-wire bow trailing under the boom's end, bent up into a groove of a plywood block glued under "
    "the boom; its strength is MUSIC_WIRE_BASIS's 4.5 mm figure (thinner wire is stronger, so on the safe side) over "
    "1.5; its modulus STEEL_BASIS's stand-in")
SKID_MOST_LONG_M: Final[float] = 0.25  # stand-in: what trails behind the boom's end
SKID_GROOVE_M: Final[float] = 0.080  # design choice: of the wire held in the block's groove
SKID_FRICTION: Final[float] = 0.6
SKID_FRICTION_BASIS: Final[str] = (
    "stand-in, 2026-12-26: steel sliding on a dry hard runway; no sliding coefficient for the wire on the surface was "
    "read. It is the pull along the boom in the skid's case")


@dataclass(frozen=True)
class TailSkid:
    wire_m: float
    long_m: float
    give_m: float
    push_n: float
    energy_j: float
    ratio: float  # the wire's stress over its allowable

    @property
    def along_n(self) -> float:
        return SKID_FRICTION * self.push_n

    @property
    def mass_kg(self) -> float:
        return STEEL_KG_M3 * math.pi * self.wire_m**2 / 4 * (self.long_m + SKID_GROOVE_M)


def tail_kg(mass_kg: float, iyy_kgm2: float, arm_m: float) -> float:
    """The tail's effective mass at `arm_m` behind the CG (SKID_LOAD_BASIS)."""
    k2 = iyy_kgm2 / mass_kg
    return mass_kg * k2 / (k2 + arm_m**2)


def _bow(energy_j: float, wire_m: float) -> tuple[float, float, float]:
    """(length, push, stress ratio) of a cantilever of `wire_m` that stops `energy_j` in SKID_GIVE_M."""
    push = 2.0 * energy_j / SKID_GIVE_M
    second = math.pi * wire_m**4 / 64
    long_m = (3.0 * STEEL_E_PA * second * SKID_GIVE_M / push) ** (1.0 / 3.0)
    return long_m, push, push * long_m * 0.5 * wire_m / second / SKID_WIRE_ALLOW_PA


def tail_skid(mass_kg: float, iyy_kgm2: float, arm_m: float) -> TailSkid:
    """The thinnest wire that stops the tail within its strength and SKID_MOST_LONG_M; else the thickest, its ratio
    over 1."""
    energy = 0.5 * tail_kg(mass_kg, iyy_kgm2, arm_m) * SKID_SINK_MS**2
    bows = [(d, *_bow(energy, d)) for d in SKID_WIRES_M]
    fits = [b for b in bows if b[3] <= 1.0 and b[1] <= SKID_MOST_LONG_M]
    wire, long_m, push, ratio = fits[0] if fits else bows[-1]
    return TailSkid(wire, long_m, SKID_GIVE_M, push, energy, ratio)


def skid_rows(skid: TailSkid, boom_m: float, factor: float = 1.5) -> list[tuple[str, float, str, float]]:
    """The skid and its mount at its push, with the factor: (what, stress over its limit, case, push)."""
    case = "a tail-first touch on the tail skid"
    moment = skid.push_n * skid.long_m
    bearing = 6.0 * moment / (skid.wire_m * SKID_GROOVE_M**2) + skid.push_n / (skid.wire_m * SKID_GROOVE_M)
    glue = min(DEFAULT_FABRICATION.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    glued = (skid.push_n + moment / SKID_GROOVE_M) / (SKID_GROOVE_M * boom_m) / glue  # the moment as a couple
    return [("the tail skid's wire bent", skid.ratio, case, skid.push_n),
            ("the tail skid's wire pressed in its block", factor * bearing / BIRCH_FLAT_CRUSH_PA, case, skid.push_n),
            ("glue of the tail skid's block to the boom", factor * glued, case, skid.push_n)]
