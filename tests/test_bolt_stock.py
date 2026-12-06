"""Wing bolt stock (kit-fix Task 7 fix round 2, ruling K-45): the bolt sizes the station search may pick, their sourced
dimensions, and the default bolt geometry-only callers use."""

import math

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


@pytest.mark.parametrize("size,pitch,root_d", [
    (M3, 0.0005, 0.0023866), (M4, 0.0007, 0.0031412), (M5, 0.0008, 0.0040185),  # ISO 261 coarse, ISO 724 d3
])
def test_each_size_carries_its_coarse_pitch_and_thread_root(size, pitch, root_d):
    """K-47: the bolt's shear is taken on its thread root, d3 = d - 1.226869 P (ISO 724), area pi d3^2 / 4."""
    assert size.pitch_m == pytest.approx(pitch)
    assert size.thread_root_diameter_m == pytest.approx(root_d, abs=1e-7)
    assert size.thread_root_area_m2 == pytest.approx(math.pi * root_d**2 / 4.0, rel=1e-4)


def test_the_default_bolt_is_the_r36_m5_at_47_5_percent_chord():
    assert DEFAULT_BOLT == BoltPlan(size=M5, chord_fraction=0.475)
