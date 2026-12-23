"""Wing bolt stock (R36; kit-fix Task 7 fix round 2, ruling K-45): the nylon bolt sizes the kit may pick for the wing
retention bolt, smallest first, with their sourced hole, nut and washer dimensions (SI, metres).

The bolt reacts the anti-rotation pin's couple (K-41), so its hole meets the sourced edge distance like the pin's; the
station search (`pin_station`) picks the smallest size and a station that pass. This module imports nothing from the
kit, so `tubes.SparPlan` can carry a `BoltPlan`.

Sources: clearance holes ISO 273 (medium series); hex nuts DIN 934 (across flats s, height m); plain washers ISO 7089
(outside diameter d2, thickness h); coarse pitches ISO 261; the thread root (minor) diameter of the basic profile,
d3 = d - 1.226869 P, ISO 724 (K-47: the bolt's shear is taken on it).
"""

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Mapping

# The R36 nut plate: a 15 mm disc round the M5 nut's 8 mm across flats, a 3.5 mm rim kept for every size.
NUT_PLATE_RIM_M: Final[float] = 0.0035
ISO_724_ROOT_FACTOR: Final[float] = 1.226869  # d3 = d - 1.226869 P (ISO 724, external thread minor diameter)
BOLT_CHORD_FRACTION: Final[float] = 0.475  # R36's station: midway between the spar (25 %) and the pin's first station


@dataclass(frozen=True)
class BoltSize:
    """One stock nylon bolt size and the hole, nut and washer that go with it."""

    name: str
    diameter_m: float  # nominal (shank)
    clearance_hole_m: float  # ISO 273 medium
    nut_across_flats_m: float  # DIN 934 s
    nut_height_m: float  # DIN 934 m
    washer_diameter_m: float  # ISO 7089 d2
    washer_thickness_m: float  # ISO 7089 h
    pitch_m: float  # ISO 261 coarse

    @property
    def thread_root_diameter_m(self) -> float:
        """The external thread's minor diameter d3 (ISO 724)."""
        return self.diameter_m - ISO_724_ROOT_FACTOR * self.pitch_m

    @property
    def thread_root_area_m2(self) -> float:
        """The thread root's cross-section, the area the bolt shears on (K-47)."""
        return math.pi * self.thread_root_diameter_m**2 / 4.0

    @property
    def nut_plate_diameter_m(self) -> float:
        """The captive-nut plate disc: the nut's across flats plus NUT_PLATE_RIM_M either side."""
        return self.nut_across_flats_m + 2.0 * NUT_PLATE_RIM_M


M3: Final[BoltSize] = BoltSize("M3", 0.003, 0.0034, 0.0055, 0.0024, 0.007, 0.0005, 0.0005)
M4: Final[BoltSize] = BoltSize("M4", 0.004, 0.0045, 0.007, 0.0032, 0.009, 0.0008, 0.0007)
M5: Final[BoltSize] = BoltSize("M5", 0.005, 0.0055, 0.008, 0.004, 0.010, 0.001, 0.0008)
BOLT_SIZES: Final[tuple[BoltSize, ...]] = (M3, M4, M5)  # smallest first
# Task 11c: a root doubler too shallow for the M3's 3.4 mm hole at the sourced e/d (the G1 references on the NextVision
# Raptor: a ~17 mm deep, 187 mm root) takes an M2.5, from the same standards as the rows above (ISO 273 medium 2.9 mm;
# DIN 934 s 5.0, m 2.0 mm; ISO 7089 d2 6.0, h 0.5 mm; ISO 261 coarse pitch 0.45 mm). It is tried only after every
# M3-M5 candidate fails (`pin_station.bolt_candidates`), so a root that takes an M3-M5 bolt keeps it; its hole meets
# the same edge distance and the same bearing, tear-out and thread-root shear checks under the pin's couple.
M2_5: Final[BoltSize] = BoltSize("M2.5", 0.0025, 0.0029, 0.005, 0.002, 0.006, 0.0005, 0.00045)
FALLBACK_BOLT_SIZES: Final[tuple[BoltSize, ...]] = (M2_5,)
# Final review M4: the editions of the standards the M2.5 row's dimensions come from, as the standards bodies'
# catalogues list them (iso.org 4183, 13666, 4165; DIN Media 3074472; read 2026-12-18): ISO 273 is in its only
# edition (1979), ISO 7089 and ISO 261 in their second (2000, 1998), and DIN 934 was withdrawn in its 1987-10 edition
# (DIN EN ISO 4032 replaces it). The dimension values were not re-read from the standards' tables (paywalled).
M2_5_SOURCES: Final[str] = ("clearance hole ISO 273:1979 (medium series), nut DIN 934:1987-10 (withdrawn; "
                            "superseded by ISO 4032), washer ISO 7089:2000, coarse pitch ISO 261:1998")


@dataclass(frozen=True)
class LargeWasher:
    """A large-series plain washer: nominal outside diameter, the least the standard allows, hole and thickness."""

    diameter_m: float
    least_diameter_m: float
    hole_m: float
    thickness_m: float


# Under the heads of the wing saddle's bolts, by bolt size.
LARGE_WASHERS: Final[Mapping[str, LargeWasher]] = MappingProxyType({
    "M3": LargeWasher(0.009, 0.00864, 0.0032, 0.0008),
    "M4": LargeWasher(0.012, 0.01157, 0.0043, 0.001),
    "M5": LargeWasher(0.015, 0.01457, 0.0053, 0.001)})
LARGE_WASHERS_BASIS: Final[str] = (
    "ISO 7093-1:2000 'Plain washers - Large series - Part 1: Product grade A', Table 1, read 2026-12-23 in the "
    "standard's public preview, "
    "https://cdn.standards.iteh.ai/samples/13677/a0dc4c7265a048bcb627747f4d7cadf2/ISO-7093-1-2000.pdf: nominal size, "
    "d1 min and max, d2 max and min, h nominal, max and min: '3 3,20 3,38 9,00 8,64 0,8 0,9 0,7', '4 4,30 4,48 12,00 "
    "11,57 1 1,1 0,9', '5 5,30 5,48 15,00 14,57 1 1,1 0,9'. A supplier's sheet for DIN 9021 (westfieldfasteners.co.uk,"
    " read the same day) gives the same diameters. The washers must be steel, as the standard's are: a nylon one would"
    " bend instead of spreading the load. The bearing check uses the least outside diameter.")


@dataclass(frozen=True)
class BoltPlan:
    """The wing bolt the kit cuts: its size and the chord station of its line."""

    size: BoltSize
    chord_fraction: float


DEFAULT_BOLT: Final[BoltPlan] = BoltPlan(size=M5, chord_fraction=BOLT_CHORD_FRACTION)  # geometry-only callers
