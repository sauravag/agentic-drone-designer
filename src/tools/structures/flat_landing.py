"""How a flat-sided pod's belly pad stops a belly landing (SI): two foam runners side by side at the back end of the
pod's full section, each RUNNER_WIDTH_M wide. Pure figures, so that sizing and the kit use the same ones.

Short runners, unlike a pad under the whole belly, touch over their whole length at every attitude from level to
several degrees nose-up. Their area, and so the peak force, is then the same whatever the attitude, and small, because
the foam's whole allowed stroke is used. A long pad that lands level would stop within a millimetre or two.

A runner at `attitude` nose-up touches with its back end first. A crush of `stroke` there reaches forward until it runs
out, or to the runner's front end. Energy is counted at the foam's lower crush stress, which gives the longer stop;
forces at its upper one (EPP_UPPER_CRUSH_PA), which gives the harder push.
"""

import math
from typing import Final, Optional, Sequence

RUNNERS: Final[int] = 2
RUNNER_WIDTH_M: Final[float] = 0.015
RUNNER_LENGTH_STEP_M: Final[float] = 0.005
RUNNER_LENGTHS_M: Final[tuple[float, float]] = (0.040, 0.120)
STRIP_THICKNESS_M: Final[float] = 0.010
RUNNER_BASIS: Final[str] = (
    "stand-ins, 2026-12-24: a runner is as wide as the plywood panel over it can bear in shear between its plies, a "
    "strip of 10 mm keeps the ground off the belly ahead of them, and a runner is 40 to 120 mm long")
ATTITUDES_DEG: Final[tuple[float, ...]] = (0.0, 1.0, 3.0, 5.0, 7.0)  # nose-up
EPP_UPPER_CRUSH_PA: Final[float] = 475e3
EPP_UPPER_CRUSH_PA_BASIS: Final[str] = (
    "the ARPRO 5150 datasheet (EPP of 60 g/l, ISO 844): 340 kPa at 25 % strain and 475 kPa at 50 %, the most the pad's "
    "stroke rule allows (as cited in `foam_impact`, 2026-12-10). At impact speed foam is stiffer; no figure for that "
    "was found")


def crushed_volume_m3(stroke_m: float, length_m: float, attitude_deg: float) -> float:
    """What both runners lose when their back ends are crushed by `stroke_m`."""
    slope = math.sin(math.radians(attitude_deg))
    reach: float = length_m if stroke_m >= length_m * slope else stroke_m / slope
    return RUNNERS * RUNNER_WIDTH_M * (stroke_m * reach - 0.5 * slope * reach**2)


def stop_m(energy_j: float, stress_pa: float, length_m: float, attitude_deg: float) -> float:
    """The crush that absorbs `energy_j` at this crush stress."""
    slope = math.sin(math.radians(attitude_deg))
    side_m2: float = energy_j / stress_pa / (RUNNERS * RUNNER_WIDTH_M)  # of the crushed foam, seen from the side
    if side_m2 >= 0.5 * slope * length_m**2:
        return side_m2 / length_m + 0.5 * slope * length_m
    return math.sqrt(2.0 * side_m2 * slope)


def longest_stop_m(energy_j: float, stress_pa: float, length_m: float) -> float:
    return max(stop_m(energy_j, stress_pa, length_m, a) for a in ATTITUDES_DEG)


def runner_length_m(energy_j: float, stress_pa: float, stroke_m: float) -> Optional[float]:
    """The shortest runners that stop the landing within `stroke_m` at every attitude; None when none do."""
    shortest, longest = RUNNER_LENGTHS_M
    count = round((longest - shortest) / RUNNER_LENGTH_STEP_M)
    lengths: Sequence[float] = [shortest + k * RUNNER_LENGTH_STEP_M for k in range(count + 1)]
    return next((length for length in lengths if longest_stop_m(energy_j, stress_pa, length) <= stroke_m), None)


def peak_force_n(energy_j: float, length_m: float, attitude_deg: float) -> float:
    """What the ground pushes with when the aircraft stops, at the foam's upper crush stress."""
    slope = math.sin(math.radians(attitude_deg))
    stroke = stop_m(energy_j, EPP_UPPER_CRUSH_PA, length_m, attitude_deg)
    reach: float = length_m if stroke >= length_m * slope else stroke / slope
    return EPP_UPPER_CRUSH_PA * RUNNERS * RUNNER_WIDTH_M * reach


def greatest_force_n(energy_j: float, length_m: float) -> float:
    return max(peak_force_n(energy_j, length_m, a) for a in ATTITUDES_DEG)
