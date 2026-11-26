"""Belly landing of an EPP aircraft (spec 6.5/6.6): what touches the ground first, and the pad's contact patch.

Plain geometry in body axes (x aft of the nose, z up, metres, the side view: every point is (x, z)), so this module
imports nothing from `fabrication` (ruling E1: the kit calls it). The attitude is phase 2's belly-landing pitch
(`clearance.BELLY_LANDING_PITCH_DEG`, 5 degrees nose-up) and heights are taken as `clearance.pitched_height_m` does
(aft points drop). The belly pad must touch first: every other named point set (the gimbal turret, the propeller tip
unless it folds, the tail surfaces, the tail booms and the pod skin outside the pad) must sit at or above the pad's
lowest point. A folded propeller counts as clear (spec 6.1, controller's call).

The contact patch: the length of the pad's bottom line (projected on x) lying within the crush stroke of its lowest
point at that attitude. The line is piecewise linear, so the length is exact per segment.
"""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.tools.aero_cad.clearance import BELLY_LANDING_PITCH_DEG, pitched_height_m
from src.units import MM_PER_M

Point = tuple[float, float]  # (x, z), body axes

BELLY_ATTITUDE_DEG: Final[float] = BELLY_LANDING_PITCH_DEG  # nose-up attitude at belly touchdown (phase 2's)
TURRET_NAME: Final[str] = "gimbal turret"
PROPELLER_NAME: Final[str] = "propeller tip"
TAIL_NAME: Final[str] = "tail"
TAIL_BOOM_NAME: Final[str] = "tail boom"
POD_NAME: Final[str] = "pod skin aft of the belly pad"


@dataclass(frozen=True)
class BellyGeometry:
    """The side-view points that can touch down. `pad` is the belly pad's bottom line (fore to aft); the others are
    candidate strike points by part. `prop_tip` is the disc's lowest tip, ignored when `prop_folds`."""

    pad: tuple[Point, ...]
    turret: tuple[Point, ...]
    tail: tuple[Point, ...]
    tail_booms: tuple[Point, ...]
    pod: tuple[Point, ...]
    prop_tip: Optional[Point]
    prop_folds: bool


@dataclass(frozen=True)
class BellyContact:
    """Each part's clearance above the pad's first contact at the attitude (m; negative strikes first), the pad's
    lowest height, and the part that strikes first (None when the pad touches first)."""

    pad_lowest_m: float
    clearances: tuple[tuple[str, float], ...]
    struck: Optional[str]
    attitude_deg: float

    @property
    def pad_touches_first(self) -> bool:
        return self.struck is None

    @property
    def strike_message(self) -> Optional[str]:
        """'<part> strikes before the belly pad (...)'; None when the pad touches first."""
        if self.struck is None:
            return None
        depth = -dict(self.clearances)[self.struck]
        return (f"{self.struck} strikes before the belly pad ({depth * MM_PER_M:.0f} mm below the pad's first contact "
                f"at {self.attitude_deg:.0f}° nose-up)")


def _heights(points: Sequence[Point], pitch_rad: float) -> list[float]:
    return [pitched_height_m(x, z, pitch_rad) for x, z in points]


def _candidates(geometry: BellyGeometry) -> tuple[tuple[str, tuple[Point, ...]], ...]:
    prop = () if geometry.prop_folds or geometry.prop_tip is None else (geometry.prop_tip,)
    named = ((TURRET_NAME, geometry.turret), (PROPELLER_NAME, prop), (TAIL_NAME, geometry.tail),
             (TAIL_BOOM_NAME, geometry.tail_booms), (POD_NAME, geometry.pod))
    return tuple((name, points) for name, points in named if points)


def belly_landing_clearance(geometry: BellyGeometry, attitude_deg: float = BELLY_ATTITUDE_DEG) -> BellyContact:
    """Which part touches down first at `attitude_deg` nose-up: the pad (struck None) or the lowest other part."""
    if not geometry.pad:
        raise ValueError("a belly landing needs the belly pad's bottom line")
    pitch = math.radians(attitude_deg)
    pad_low = min(_heights(geometry.pad, pitch))
    clearances = tuple((name, min(_heights(points, pitch)) - pad_low) for name, points in _candidates(geometry))
    strikes = [(gap, name) for name, gap in clearances if gap < 0.0]
    return BellyContact(pad_lowest_m=pad_low, clearances=clearances, struck=min(strikes)[1] if strikes else None,
                        attitude_deg=attitude_deg)


def _within(x0: float, h0: float, x1: float, h1: float, limit: float) -> float:
    """x-length of the segment (x0, h0)-(x1, h1) whose height is at most `limit` (heights linear in x)."""
    if h0 <= limit and h1 <= limit:
        return x1 - x0
    if h0 > limit and h1 > limit:
        return 0.0
    cross = x0 + (limit - h0) / (h1 - h0) * (x1 - x0)
    return cross - x0 if h0 <= limit else x1 - cross


def pad_contact_length_m(pad: Sequence[Point], stroke_m: float, attitude_deg: float = BELLY_ATTITUDE_DEG) -> float:
    """Length (along x) of the pad's bottom line within `stroke_m` of its lowest point at the attitude: the contact
    patch's length once the pad has crushed by the stroke."""
    if len(pad) < 2:
        raise ValueError("the belly pad's bottom line needs at least two points")
    pitch = math.radians(attitude_deg)
    heights = _heights(pad, pitch)
    limit = min(heights) + stroke_m
    return sum(_within(pad[k][0], heights[k], pad[k + 1][0], heights[k + 1], limit) for k in range(len(pad) - 1))
