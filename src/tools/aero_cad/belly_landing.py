"""Belly landing of an EPP aircraft (spec 6.5/6.6): what touches the ground first, and the pad's contact patch.

Plain geometry in body axes (x aft of the nose, z up, metres, the side view: every point is (x, z)), so this module
imports nothing from `fabrication` (ruling E1: the kit calls it). The attitude is phase 2's belly-landing pitch
(`clearance.BELLY_LANDING_PITCH_DEG`, 5 degrees nose-up) and heights are taken as `clearance.pitched_height_m` does
(aft points drop). The belly pad must touch first: every other named point set (the gimbal turret, the propeller tip
unless it folds, the tail surfaces, the tail booms and the pod skin outside the pad) must sit at or above the pad's
lowest point. A folded propeller counts as clear (spec 6.1, controller's call).

The clearances are taken with the pad crushed by `crush_m` (its assumed stroke): the ground plane then sits that much
above the pad's first contact, so a part that only clears the uncrushed pad strikes.

A flat-sided pod's pad is a slab under its flat belly, so all of its width touches at once wherever the crush reaches.

The contact patch: the length of the pad's bottom line (along body x) lying within the crush of its lowest point at
that attitude (exact per segment: the line is piecewise linear), and its area. With a round pod's section the pad
is conformal to the pod, so at each station its bottom is a circle of radius R = -z (the line's depth below the
axis), and a crush p there flattens a chord 2 sqrt(R^2 - (R - p')^2) wide (p' = p / cos(attitude), the crush
normal to the section), capped at the pad's own width. The pad's bottom is its outer skin: the internal cuts for the
components and kit parts do not reach it, so the line is the pod profile offset by the thickness.
"""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import numpy as np

from src.tools.aero_cad.clearance import BELLY_LANDING_PITCH_DEG, pitched_height_m
from src.tools.sizing.pod_shape import PodSection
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
        return (f"{self.struck} strikes before the belly pad ({depth * MM_PER_M:.1f} mm below the crushed pad's "
                f"contact at {self.attitude_deg:.0f}° nose-up)")


def _heights(points: Sequence[Point], pitch_rad: float) -> list[float]:
    return [pitched_height_m(x, z, pitch_rad) for x, z in points]


def _candidates(geometry: BellyGeometry) -> tuple[tuple[str, tuple[Point, ...]], ...]:
    prop = () if geometry.prop_folds or geometry.prop_tip is None else (geometry.prop_tip,)
    named = ((TURRET_NAME, geometry.turret), (PROPELLER_NAME, prop), (TAIL_NAME, geometry.tail),
             (TAIL_BOOM_NAME, geometry.tail_booms), (POD_NAME, geometry.pod))
    return tuple((name, points) for name, points in named if points)


def belly_landing_clearance(geometry: BellyGeometry, crush_m: float = 0.0,
                            attitude_deg: float = BELLY_ATTITUDE_DEG) -> BellyContact:
    """Which part touches down first at `attitude_deg` nose-up with the pad crushed by `crush_m`: the pad (struck
    None) or the lowest other part. Clearances are above the crushed pad's contact plane."""
    if not geometry.pad:
        raise ValueError("a belly landing needs the belly pad's bottom line")
    pitch = math.radians(attitude_deg)
    pad_low = min(_heights(geometry.pad, pitch)) + crush_m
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


def pad_contact_span_m(pad: Sequence[Point], stroke_m: float,
                       attitude_deg: float = BELLY_ATTITUDE_DEG) -> tuple[float, float]:
    """The first and the last station of the pad's bottom line within `stroke_m` of its lowest point."""
    heights = _heights(pad, math.radians(attitude_deg))
    limit = min(heights) + stroke_m
    touched = [x for (x, _), h in zip(pad, heights) if h <= limit]
    for (x0, _), h0, (x1, _), h1 in zip(pad, heights, pad[1:], heights[1:]):
        if (h0 <= limit) != (h1 <= limit):
            touched.append(x0 + (limit - h0) / (h1 - h0) * (x1 - x0))
    return min(touched), max(touched)


PATCH_SAMPLES_PER_SEGMENT: Final[int] = 40  # midpoint strips along each segment of the pad line
FLAT_PATCH_SAMPLES: Final[int] = 400  # on a flat belly, where a window's ends fall between strips
CRUSH_SAMPLES: Final[int] = 40  # midpoint steps of the crush integral
HALF_STRIP: Final[float] = 0.5  # a midpoint sits half a strip in


def _pad_strips(pad: Sequence[Point], pitch_rad: float,
                samples: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The patch integral's midpoint strips, `samples` over every segment of the pad line: each strip's section radius
    (-z), its pitched height, its x-width and its station x."""
    f = (np.arange(samples) + HALF_STRIP) / samples
    (x0, z0), (x1, z1) = (np.array(pad[:-1], dtype=float).T, np.array(pad[1:], dtype=float).T)
    x = x0[:, None] + f[None, :] * (x1 - x0)[:, None]
    z = z0[:, None] + f[None, :] * (z1 - z0)[:, None]
    dx = np.broadcast_to(((x1 - x0) / samples)[:, None], x.shape)
    heights = z * math.cos(pitch_rad) - x * math.sin(pitch_rad)  # `pitched_height_m`, element by element
    return -z.ravel(), heights.ravel(), dx.ravel(), x.ravel()


Hole = tuple[float, float, float, float]  # a hole through the pad (a belly window): (x0, x1, y centre, half-width)


def _hole_overlap_m(x: np.ndarray, half: np.ndarray, holes: Sequence[Hole]) -> np.ndarray:
    """Width of each strip's contact chord (y within +-half) that falls in a hole at that strip's station: the union of
    the holes there, so foam under two overlapping holes is taken off once (never more than the chord)."""
    cut = np.zeros_like(half)
    reach = -half  # how far in y the holes swept so far (in order of their low edge) cover the chord
    for x0, x1, y, h in sorted(holes, key=lambda hole: hole[2] - hole[3]):
        active = ((x >= x0) & (x <= x1))[None, :]
        lo, hi = np.maximum(-half, y - h), np.minimum(half, y + h)
        cut = cut + np.where(active, np.clip(hi - np.maximum(lo, reach), 0.0, None), 0.0)
        reach = np.where(active, np.maximum(reach, hi), reach)
    return cut


def _patch_areas_m2(pad: Sequence[Point], width_m: float, crushes_m: np.ndarray, attitude_deg: float,
                    holes: Sequence[Hole] = (), section: Optional[PodSection] = None) -> np.ndarray:
    """The pad's contact area at each crush in `crushes_m` (module docstring): each strip's flattened chord
    (a circle of the strip's radius flattened by the crush, capped at the pad's width, less any hole through the pad
    at that station) times its width, summed. With a flat `section` a touched strip has the pad's whole width, as far as
    the flat between the section's corners goes."""
    pitch = math.radians(attitude_deg)
    samples = PATCH_SAMPLES_PER_SEGMENT if section is None else FLAT_PATCH_SAMPLES
    radius, heights, dx, x = _pad_strips(pad, pitch, samples)
    limits = min(_heights(pad, pitch)) + crushes_m
    normal = (limits[:, None] - heights[None, :]) / math.cos(pitch)
    if section is None:
        depth = np.minimum(normal, radius[None, :])
        chord = np.sqrt(np.maximum(radius[None, :] ** 2 - (radius[None, :] - depth) ** 2, 0.0))
        half = np.minimum(chord, width_m / 2.0)
    else:
        half = np.full_like(normal, min(width_m / 2.0, section.half_width_m - section.corner_radius_m))
    widths = np.where(normal > 0.0, 2.0 * half - _hole_overlap_m(x, half, holes), 0.0)
    return np.sum(widths * dx[None, :], axis=1)


def pad_patch_area_m2(pad: Sequence[Point], width_m: float, crush_m: float,
                      attitude_deg: float = BELLY_ATTITUDE_DEG) -> float:
    """Contact area of the round-section pad crushed by `crush_m` (module docstring), capped at `width_m`."""
    return float(_patch_areas_m2(pad, width_m, np.array([crush_m]), attitude_deg)[0])


def pad_crushed_volume_m3(pad: Sequence[Point], width_m: float, stroke_m: float,
                          attitude_deg: float = BELLY_ATTITUDE_DEG, holes: Sequence[Hole] = (),
                          section: Optional[PodSection] = None) -> float:
    """Integral of the contact area over the crush from 0 to `stroke_m`: the foam volume crushed (the energy the pad
    absorbs at a crush stress sigma is sigma times this), net of `holes` through the pad. Midpoint steps of the crush,
    every step's patch at once. `section`: a flat-sided pod's where the pad touches (None: a round pod's pad)."""
    step = stroke_m / CRUSH_SAMPLES
    crushes = (np.arange(CRUSH_SAMPLES) + HALF_STRIP) * step
    return float(np.sum(_patch_areas_m2(pad, width_m, crushes, attitude_deg, holes, section)) * step)
