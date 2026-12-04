"""Wing bolt stock (kit-fix Task 7 fix round 2, ruling K-45): the bolt sizes the station search may pick, their sourced
dimensions, and the default bolt geometry-only callers use."""

import pytest

from src.tools.fabrication.bolt_stock import (
    BOLT_SIZES,
    DEFAULT_BOLT,
    M3,
    M4,
    M5,
    NUT_PLATE_RIM_M,
    BoltPlan,
)


def test_stock_sizes_run_smallest_first():
    assert [b.name for b in BOLT_SIZES] == ["M3", "M4", "M5"]
    assert [b.diameter_m for b in BOLT_SIZES] == sorted(b.diameter_m for b in BOLT_SIZES)


@pytest.mark.parametrize("size,d,hole,af,nut_h,washer,washer_t", [
    (M3, 0.003, 0.0034, 0.0055, 0.0024, 0.007, 0.0005),  # ISO 273 medium, DIN 934, ISO 7089
    (M4, 0.004, 0.0045, 0.007, 0.0032, 0.009, 0.0008),
    (M5, 0.005, 0.0055, 0.008, 0.004, 0.010, 0.001),
])
def test_each_size_carries_its_sourced_dimensions(size, d, hole, af, nut_h, washer, washer_t):
    assert (size.diameter_m, size.clearance_hole_m, size.nut_across_flats_m, size.nut_height_m,
            size.washer_diameter_m, size.washer_thickness_m) == pytest.approx((d, hole, af, nut_h, washer, washer_t))


def test_the_nut_plate_keeps_the_m5_plate_rim_round_every_nut():
    assert M5.nut_plate_diameter_m == pytest.approx(0.015)  # the R36 plate before the bolt stock grew
    for size in BOLT_SIZES:
        assert size.nut_plate_diameter_m == pytest.approx(size.nut_across_flats_m + 2.0 * NUT_PLATE_RIM_M)


def test_the_default_bolt_is_the_r36_m5_at_47_5_percent_chord():
    assert DEFAULT_BOLT == BoltPlan(size=M5, chord_fraction=0.475)
