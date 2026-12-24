"""The one description of the pod's shape: its width, height, rounded corners and length (SI, x aft from the nose,
y right, z up from the pod's axis). Every subsystem that needs the pod's size reads it from here.

A flat pod on wheels with a camera under its nose has a blunt one (`nose_length_m`): a foam cowl whose outline is an
ellipse of that length, full from there on, where the firewall stands. Every other pod's nose is pointed
(`POD_PROFILE`).

A round pod is the case of equal sides whose corner radius is half the side. Its results take exact branches, so a
design saved with a round pod keeps every figure to the last bit. That is also why the profile is read with
`np.interp`: the same formula written out in Python differs from it in the last bit on some machines.
"""

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

# Pod profile (x / length, share of the full section) between the nose and tail points: a long constant section for
# the internal bays. The width, the height and the corner radius all scale with it.
POD_PROFILE: Final[tuple[tuple[float, float], ...]] = ((0.15, 0.90), (0.25, 1.00), (0.80, 1.00), (0.95, 0.50))
_PROFILE_STATIONS: Final[tuple[float, ...]] = (0.0, *(f for f, _ in POD_PROFILE), 1.0)
_PROFILE_SCALES: Final[tuple[float, ...]] = (0.0, *(s for _, s in POD_PROFILE), 0.0)

POD_WETTED_FACTOR: Final[float] = 0.75
POD_WETTED_FACTOR_BASIS: Final[str] = (
    "stand-in: sizing's existing factor for the round pod's drag and mass (its wetted area over that of a straight "
    "tube of the full section), kept for a flat pod; it is not derived from POD_PROFILE, whose own average scale "
    "along the length is 0.8375")
POD_CORNER_RADIUS_FRACTION: Final[float] = 0.125
POD_CORNER_RADIUS_BASIS: Final[str] = "stand-in: a design choice (a flat pod's corner radius over its smaller side)"


# ------------------------------------------------------------------------------------------- the blunt nose ---
NOSE_LENGTH_M: Final[float] = 0.060
NOSE_LENGTH_BASIS: Final[str] = (
    "controller's ruling of 2026-12-24 on the review of Task 11b: 40 mm gets most of what a rounder nose saves, 80 "
    "mm no more than 60. The one setting of the nose's length, from the front of its cowl to the firewall")
NOSE_ARC_DEG: Final[tuple[float, ...]] = (12.0, 27.0, 42.0, 57.0, 73.0, 90.0)  # breaks along the ellipse; 0 is its tip
# (the nose's length over the radius of a circle of the pod's section, pressure drag on that section)
NOSE_DRAG: Final[tuple[tuple[float, float], ...]] = ((0.364, 0.15), (0.662, 0.040), (0.993, 0.015), (1.325, 0.010),
                                                     (1.656, 0.005))
NOSE_DRAG_BASIS: Final[str] = (
    "stand-in: a reading of measured noses, not one of ours. The pressure drag of an elliptical nose, without skin "
    "friction, which every pod's drag has already. The first figure is that of an edge rounded to a fifth of the "
    "width, where the flow tears off at our Reynolds number: 0.10 to 0.20 by the drag of bluff bodies with front edges "
    "of 8, 12 and 24 mm over Reynolds number, thesis, TU Delft, repository.tudelft.nl, File_8879f775-9332-4dde-8941-"
    "972bdf6a2338, figs. 4.11 to 4.13. The others, 0 to 0.03 at a length of one radius: S.F. Hoerner, Fluid-Dynamic "
    "Drag, 1965, figs. 20, 21 and 23. Both read by the reviewer of Task 11b, 2026-12-24")


def _average_scale(profile: tuple[tuple[float, float], ...]) -> float:
    """A profile's average share of the full section over the pod's length."""
    ends = ((0.0, 0.0), *profile, (1.0, 0.0))
    return sum(0.5 * (a + b) * (x1 - x0) for (x0, a), (x1, b) in zip(ends, ends[1:]))


def _half_extent_at(offset_m: float, half_along_m: float, half_across_m: float, corner_m: float) -> float:
    """Half the section's extent along one axis, `offset_m` from the centre along the other; 0.0 outside it."""
    offset: float = abs(offset_m)
    if offset > half_across_m:
        return 0.0
    into_corner: float = offset - (half_across_m - corner_m)
    if into_corner <= 0.0:
        return half_along_m
    return half_along_m - corner_m + math.sqrt(max(corner_m**2 - into_corner**2, 0.0))


@dataclass(frozen=True)
class PodSection:
    """A cross-section of the pod, centred on its axis: a rectangle with rounded corners, or a circle when both half
    sides equal the corner radius. All zero at the nose and tail points and outside the pod."""

    half_width_m: float
    half_height_m: float
    corner_radius_m: float

    @property
    def is_round(self) -> bool:
        return self.half_width_m == self.half_height_m == self.corner_radius_m

    @property
    def perimeter_m(self) -> float:
        if self.is_round:
            return math.pi * (2.0 * self.half_width_m)
        straight: float = 4.0 * (self.half_width_m + self.half_height_m - 2.0 * self.corner_radius_m)
        return straight + 2.0 * math.pi * self.corner_radius_m

    @property
    def area_m2(self) -> float:
        if self.is_round:
            return math.pi * self.half_width_m**2
        return 4.0 * self.half_width_m * self.half_height_m - (4.0 - math.pi) * self.corner_radius_m**2

    def half_width_at(self, z_m: float) -> float:
        """Half the width at height `z_m`; 0.0 above or below the section."""
        return _half_extent_at(z_m, self.half_width_m, self.half_height_m, self.corner_radius_m)

    def half_height_at(self, y_m: float) -> float:
        """Half the height at `y_m` from the centreline; 0.0 beside the section."""
        return _half_extent_at(y_m, self.half_height_m, self.half_width_m, self.corner_radius_m)

    def scaled(self, factor: float) -> "PodSection":
        """The section with its width, height and corner radius multiplied by `factor`."""
        return PodSection(self.half_width_m * factor, self.half_height_m * factor, self.corner_radius_m * factor)

    def inset(self, d_m: float) -> "PodSection":
        """The section `d_m` inside this one (a skin's thickness, a web); empty when nothing is left."""
        half_width, half_height = self.half_width_m - d_m, self.half_height_m - d_m
        if min(half_width, half_height) <= 0.0:
            return EMPTY_SECTION
        return PodSection(half_width, half_height, max(self.corner_radius_m - d_m, 0.0))

    def holds_box(self, y_m: float, z_m: float, half_y_m: float, half_z_m: float, eps_m: float = 0.0) -> bool:
        """A box centred at (`y_m`, `z_m`) lies inside the section, to within `eps_m`: its outermost corner is inside
        the straight sides and, in a rounded corner, within the radius of that corner's centre."""
        y, z = abs(y_m) + half_y_m, abs(z_m) + half_z_m
        if not (y <= self.half_width_m + eps_m and z <= self.half_height_m + eps_m):  # so a NaN is outside too
            return False
        past_y: float = y - (self.half_width_m - self.corner_radius_m)
        past_z: float = z - (self.half_height_m - self.corner_radius_m)
        if past_y <= 0.0 or past_z <= 0.0:
            return True
        return math.hypot(past_y, past_z) <= self.corner_radius_m + eps_m


EMPTY_SECTION: Final[PodSection] = PodSection(0.0, 0.0, 0.0)


@dataclass(frozen=True)
class PodShape:
    """The pod: its full section's width, height and corner radius, and its length."""

    width_m: float
    height_m: float
    corner_radius_m: float
    length_m: float
    nose_length_m: float = 0.0  # 0: a pointed nose

    def __post_init__(self) -> None:
        sizes = (self.width_m, self.height_m, self.corner_radius_m, self.length_m)
        if not all(math.isfinite(s) and s > 0.0 for s in sizes):
            raise ValueError("a pod's width, height, corner radius and length must be positive and finite, "
                             f"got {sizes}")
        if self.corner_radius_m > 0.5 * min(self.width_m, self.height_m):
            raise ValueError(f"the pod's corner radius {self.corner_radius_m} m is more than half its smaller side "
                             f"({self.width_m} x {self.height_m} m)")
        if self.nose_length_m == 0.0:
            return
        room_m = POD_PROFILE[2][0] * self.length_m
        if not 0.0 < self.nose_length_m < room_m or self.is_round:
            raise ValueError(f"a blunt nose {self.nose_length_m} m long needs a flat-sided pod still full behind "
                             f"it, got {self.width_m} x {self.height_m} x {self.length_m} m")

    @classmethod
    def round_pod(cls, diameter_m: float, length_m: float) -> "PodShape":
        return cls(diameter_m, diameter_m, 0.5 * diameter_m, length_m)

    @classmethod
    def flat(cls, width_m: float, height_m: float, length_m: float, nose_length_m: float = 0.0) -> "PodShape":
        """A flat-sided pod with the standard corners (`POD_CORNER_RADIUS_FRACTION` of the smaller side)."""
        return cls(width_m, height_m, POD_CORNER_RADIUS_FRACTION * min(width_m, height_m), length_m, nose_length_m)

    @property
    def has_blunt_nose(self) -> bool:
        return self.nose_length_m > 0.0

    @property
    def profile(self) -> tuple[tuple[float, float], ...]:
        """(x / length, share of the full section) between the nose and tail points."""
        if not self.has_blunt_nose:
            return POD_PROFILE
        share: float = self.nose_length_m / self.length_m
        nose = tuple(((1.0 - math.cos(a)) * share, math.sin(a)) for a in map(math.radians, NOSE_ARC_DEG[:-1]))
        return *nose, (share, 1.0), *POD_PROFILE[2:]

    @property
    def is_round(self) -> bool:
        return self.full_section.is_round

    @property
    def full_section(self) -> PodSection:
        """The constant section's cross-section."""
        return PodSection(0.5 * self.width_m, 0.5 * self.height_m, self.corner_radius_m)

    @property
    def constant_section_m(self) -> tuple[float, float]:
        """Where the full section starts and ends, from the nose."""
        start_m = self.nose_length_m if self.has_blunt_nose else POD_PROFILE[1][0] * self.length_m
        return start_m, POD_PROFILE[2][0] * self.length_m

    @property
    def equivalent_diameter_m(self) -> float:
        """The diameter of the circle of the full section's area."""
        if self.is_round:
            return self.width_m
        return math.sqrt(4.0 * self.full_section.area_m2 / math.pi)

    @property
    def wetted_area_m2(self) -> float:
        pointed_m2: float = self.full_section.perimeter_m * self.length_m * POD_WETTED_FACTOR
        if not self.has_blunt_nose:
            return pointed_m2
        return pointed_m2 * _average_scale(self.profile) / _average_scale(POD_PROFILE)  # fuller, so more skin

    def section_at(self, x_m: float) -> PodSection:
        """The section `x_m` aft of the nose: the full one scaled by `profile`; empty outside the pod."""
        fraction: float = x_m / self.length_m
        if not 0.0 <= fraction <= 1.0:
            return EMPTY_SECTION
        stations, scales = _PROFILE_STATIONS, _PROFILE_SCALES
        if self.has_blunt_nose:
            stations, scales = zip((0.0, 0.0), *self.profile, (1.0, 0.0))
        scale: float = float(np.interp(fraction, stations, scales))
        return self.full_section.scaled(scale)

    @property
    def breaks(self) -> tuple[tuple[float, float], ...]:
        """(x, share of the full section) where the profile turns, from nose to tail."""
        return tuple((f * self.length_m, scale) for f, scale in self.profile)

    def corners_between(self, x0_m: float, x1_m: float) -> list[float]:
        """The profile's break stations strictly inside (x0, x1): the section changes linearly between them."""
        return [x for x, _ in self.breaks if x0_m < x < x1_m]

    def stations(self, x0_m: float, x1_m: float) -> tuple[float, ...]:
        """x0, the break stations between and x1: the skin is straight from each to the next."""
        return x0_m, *self.corners_between(x0_m, x1_m), x1_m

    def _sections(self, x0_m: float, x1_m: float) -> list[PodSection]:
        """The sections that bound every other one over [x0, x1]: at its ends and at the breaks between them."""
        return [self.section_at(x) for x in (x0_m, x1_m, *self.corners_between(x0_m, x1_m))]

    def min_section(self, x0_m: float, x1_m: float) -> PodSection:
        """The smallest section over [x0, x1] (one scale sets all three dimensions, so the width orders them)."""
        return min(self._sections(x0_m, x1_m), key=lambda s: s.half_width_m)

    def max_section(self, x0_m: float, x1_m: float) -> PodSection:
        """The largest section over [x0, x1]."""
        return max(self._sections(x0_m, x1_m), key=lambda s: s.half_width_m)

    def widened_to(self, width_m: float) -> "PodShape":
        """The pod at least `width_m` wide: itself when it is, else a round pod of that diameter, or a flat one of the
        same height with the standard corners."""
        if width_m <= self.width_m:
            return self
        if self.is_round:
            return PodShape.round_pod(width_m, self.length_m)
        return PodShape.flat(width_m, self.height_m, self.length_m, self.nose_length_m)

    def grown_to(self, other: "PodShape") -> "PodShape":
        """The pod with the larger of each dimension of the two. Both must be round, or both flat: a mix has no one
        shape to grow into. A grown flat pod always has the standard corners (`flat`), whatever corners the two had,
        and a blunt nose when one of the two has it (it is the fuller)."""
        if self.is_round != other.is_round:
            raise ValueError("a round pod cannot grow into a flat-sided one, nor a flat-sided pod into a round one")
        length: float = max(self.length_m, other.length_m)
        width: float = max(self.width_m, other.width_m)
        if self.is_round:
            return PodShape.round_pod(width, length)
        return PodShape.flat(width, max(self.height_m, other.height_m), length,
                             max(self.nose_length_m, other.nose_length_m))
