"""The one description of the pod (`tools/sizing/pod_shape.py`): a round pod is today's pod to the last bit, a flat one
measures its rounded corners, and the layout carries it."""

import dataclasses
import math

import numpy as np
import pytest

from src.tools.aero_cad.layout import (FUSELAGE_CONSTANT_SECTION, FUSELAGE_PROFILE, fuselage_radius_at,
                                       layout_from_sizing)
from src.tools.sizing import aero_model, pod_shape
from src.tools.sizing.pod_shape import POD_PROFILE, PodSection, PodShape
from tests.reference_designs import saved_kit_design

ROUND = PodShape.round_pod(0.162, 0.809)
FLAT = PodShape.flat(0.116, 0.097, 0.68)
GRID_POINTS: int = 4001  # stations along the pod, some past both ends
INTEGRATION_STEPS: int = 20001


def _todays_radius(diameter_m: float, length_m: float, x_m: float) -> float:
    """`fuselage_radius_at` as it was before `PodShape` (kept here as the reference the new arithmetic must equal)."""
    stations = (0.0, 0.15, 0.25, 0.80, 0.95, 1.0)
    ratios = (0.0, 0.90, 1.00, 1.00, 0.50, 0.0)
    frac: float = x_m / length_m
    if not 0.0 <= frac <= 1.0:
        return 0.0
    return 0.5 * diameter_m * float(np.interp(frac, stations, ratios))


# ------------------------------------------------------------------------------------------- round pods ---
def test_a_round_pod_is_todays_pod_exactly() -> None:
    pod = PodShape.round_pod(0.162, 0.809)
    assert pod.is_round and pod.equivalent_diameter_m == 0.162
    assert pod.wetted_area_m2 == math.pi * 0.162 * 0.809 * 0.75  # bit-exact: goldens must not move
    assert pod.section_at(0.15 * 0.809).half_width_m == pytest.approx(0.9 * 0.081)


@pytest.mark.parametrize("diameter_m, length_m", [(0.162, 0.809), (0.197, 0.902), (0.716, 4.370)])
def test_a_round_section_is_todays_radius_to_the_last_bit(diameter_m: float, length_m: float) -> None:
    pod = PodShape.round_pod(diameter_m, length_m)
    for x in np.linspace(-0.05 * length_m, 1.05 * length_m, GRID_POINTS):
        section = pod.section_at(float(x))
        expected = _todays_radius(diameter_m, length_m, float(x))
        assert (section.half_width_m, section.half_height_m, section.corner_radius_m) == (expected,) * 3, x


def test_a_round_pods_equivalent_diameter_is_its_own_to_the_last_bit() -> None:
    for diameter in np.linspace(0.05, 0.9, GRID_POINTS):
        assert PodShape.round_pod(float(diameter), 1.0).equivalent_diameter_m == float(diameter)


def test_a_round_section_is_a_circle() -> None:
    section = ROUND.section_at(0.4)
    r = 0.081
    assert section.is_round
    assert section.perimeter_m == math.pi * 0.162 and section.area_m2 == pytest.approx(math.pi * r**2)
    assert section.half_width_at(0.05) == pytest.approx(math.sqrt(r**2 - 0.05**2))
    assert section.half_height_at(-0.05) == pytest.approx(math.sqrt(r**2 - 0.05**2))


def test_holds_box_is_the_old_corner_rule_on_a_round_section() -> None:
    s = PodShape.round_pod(0.2, 1.0).section_at(0.5).inset(0.0065)  # radius 93.5 mm
    assert s.holds_box(0.0, 0.0, 0.0560, 0.0748)  # corner at 93.4 mm
    assert not s.holds_box(0.0, 0.0, 0.0562, 0.0749)  # corner at 93.6 mm
    assert s.holds_box(0.0, 0.0, 0.0562, 0.0749, eps_m=2e-4)
    assert not s.holds_box(-0.001, 0.0, 0.0560, 0.0748)  # off the axis, either way, the corner reaches further
    assert not s.holds_box(0.0, -0.001, 0.0560, 0.0748)


# -------------------------------------------------------------------------------------------- flat pods ---
def test_a_flat_section_measures_its_corners() -> None:
    s = PodShape.flat(0.116, 0.097, 0.68).section_at(0.34)
    assert s.corner_radius_m == pytest.approx(0.125 * 0.097)
    assert s.half_width_at(0.0) == pytest.approx(0.058)
    assert s.half_width_at(0.0485) == pytest.approx(0.058 - 0.012125)  # the flat top's half-width
    assert s.half_width_at(0.05) == 0.0
    assert s.half_height_at(0.0) == pytest.approx(0.0485)
    assert s.half_height_at(-0.058) == pytest.approx(0.0485 - 0.012125)  # the flat side's half-height
    assert s.half_height_at(0.0581) == 0.0


def test_a_flat_sections_area_and_perimeter_match_its_outline() -> None:
    s = FLAT.section_at(0.34)
    z = np.linspace(-s.half_height_m, s.half_height_m, INTEGRATION_STEPS)
    y = np.array([s.half_width_at(float(v)) for v in z])
    trapezoids = 0.5 * (y[1:] + y[:-1]) * np.diff(z)  # written out: numpy 1.26 has no `np.trapezoid`, 2.x no `trapz`
    assert s.area_m2 == pytest.approx(2.0 * float(trapezoids.sum()), rel=1e-5)
    sides = 2.0 * float(np.hypot(np.diff(y), np.diff(z)).sum())
    assert s.perimeter_m == pytest.approx(sides + 4.0 * float(y[0]), rel=1e-4)  # both sides, the flat top and bottom


def test_a_flat_pods_derived_sizes_follow_its_full_section() -> None:
    s = FLAT.section_at(0.34)
    assert not FLAT.is_round
    assert FLAT.equivalent_diameter_m == pytest.approx(math.sqrt(4.0 * s.area_m2 / math.pi))
    assert FLAT.wetted_area_m2 == pytest.approx(s.perimeter_m * 0.68 * 0.75)


def test_all_three_section_dimensions_taper_together() -> None:
    tail = FLAT.section_at(0.95 * 0.68)
    assert (tail.half_width_m, tail.half_height_m, tail.corner_radius_m) == pytest.approx((0.029, 0.02425, 0.0060625))


def test_holds_box_uses_the_rounded_corner_of_a_flat_section() -> None:
    s = PodSection(0.050, 0.040, 0.010)
    assert s.holds_box(0.0, 0.0, 0.050, 0.030)  # the full width, below the corner's start
    assert s.holds_box(0.0, 0.0, 0.040, 0.040)  # the full height, inside the corner's start
    assert s.holds_box(0.0, 0.0, 0.050, 0.005) and s.holds_box(0.0, 0.0, 0.005, 0.040)  # far from any corner
    assert s.holds_box(0.0, 0.0, 0.0470, 0.0370)  # 7 and 7 mm into the corner: 9.9 mm from its centre
    assert not s.holds_box(0.0, 0.0, 0.0472, 0.0372)  # 7.2 and 7.2 mm: 10.2 mm
    assert not s.holds_box(0.0, 0.0, 0.0501, 0.010) and not s.holds_box(0.0, 0.0, 0.010, 0.0401)
    assert s.holds_box(0.020, -0.010, 0.030, 0.020) and not s.holds_box(0.021, -0.010, 0.030, 0.020)


@pytest.mark.parametrize("section", [PodSection(0.050, 0.040, 0.010), ROUND.section_at(0.4)])
@pytest.mark.parametrize("position", range(5))
def test_holds_box_refuses_a_nan(section: PodSection, position: int) -> None:
    box = [0.0, 0.0, 0.001, 0.001, 0.0]
    assert section.holds_box(*box)
    assert not section.holds_box(*(math.nan if i == position else v for i, v in enumerate(box)))


def test_inset_shrinks_every_side_and_the_corner() -> None:
    s = PodSection(0.050, 0.040, 0.010)
    assert dataclasses.astuple(s.inset(0.004)) == pytest.approx((0.046, 0.036, 0.006))
    assert dataclasses.astuple(s.inset(0.015)) == pytest.approx((0.035, 0.025, 0.0))  # deeper than the corner: square
    assert s.inset(0.040) == PodSection(0.0, 0.0, 0.0)  # nothing is left of it
    assert not s.inset(0.040).holds_box(0.0, 0.0, 0.001, 0.001)


# ------------------------------------------------------------------------------------- along the length ---
def test_the_constant_section_and_the_corners_come_from_the_profile() -> None:
    assert FUSELAGE_PROFILE is POD_PROFILE
    assert FLAT.constant_section_m == tuple(f * 0.68 for f in FUSELAGE_CONSTANT_SECTION)
    assert FLAT.corners_between(0.0, 0.68) == [f * 0.68 for f, _ in POD_PROFILE]
    assert FLAT.corners_between(0.25 * 0.68, 0.80 * 0.68) == []  # strictly inside only


def test_least_and_largest_sections_see_the_corners_between_the_ends() -> None:
    x0, x1 = 0.10 * 0.68, 0.90 * 0.68  # width factors 0.6 and 0.667, the full section between them
    assert FLAT.min_section(x0, x1) == FLAT.section_at(x0)
    assert FLAT.max_section(x0, x1).half_width_m == pytest.approx(0.058)
    assert FLAT.min_section(x0, 0.95 * 0.68) == FLAT.section_at(0.95 * 0.68)


def test_a_section_outside_the_pod_is_empty() -> None:
    assert FLAT.section_at(-0.001) == FLAT.section_at(0.681) == PodSection(0.0, 0.0, 0.0)


# -------------------------------------------------------------------------------------- growth, refusals ---
def test_growing_takes_the_larger_of_each_dimension() -> None:
    assert ROUND.grown_to(PodShape.round_pod(0.150, 0.900)) == PodShape.round_pod(0.162, 0.900)
    assert ROUND.grown_to(PodShape.round_pod(0.180, 0.700)) == PodShape.round_pod(0.180, 0.809)
    assert FLAT.grown_to(PodShape.flat(0.100, 0.120, 0.70)) == PodShape.flat(0.116, 0.120, 0.70)


def test_growing_a_flat_pod_gives_it_the_standard_corners() -> None:
    square = PodShape(0.116, 0.097, 0.002, 0.68)  # nearly sharp corners
    assert square.grown_to(PodShape.flat(0.100, 0.090, 0.60)) == PodShape.flat(0.116, 0.097, 0.68)
    assert PodShape.flat(0.100, 0.090, 0.60).grown_to(square) == PodShape.flat(0.116, 0.097, 0.68)


def test_a_round_and_a_flat_pod_do_not_grow_into_each_other() -> None:
    with pytest.raises(ValueError, match="round pod .* flat"):
        ROUND.grown_to(FLAT)
    with pytest.raises(ValueError, match="round pod .* flat"):
        FLAT.grown_to(ROUND)


@pytest.mark.parametrize("bad", [(0.0, 0.1, 0.5), (0.1, -1.0, 0.5), (0.1, 0.1, math.nan), (0.1, math.inf, 0.5)])
def test_a_pod_needs_positive_finite_sizes(bad: tuple[float, float, float]) -> None:
    with pytest.raises(ValueError, match="positive and finite"):
        PodShape.flat(*bad)
    with pytest.raises(ValueError, match="positive and finite"):
        PodShape.round_pod(bad[0] * bad[1], bad[2])


def test_a_corner_cannot_be_larger_than_half_the_smaller_side() -> None:
    with pytest.raises(ValueError, match="corner radius"):
        PodShape(0.116, 0.097, 0.049, 0.68)


def test_the_stand_in_constants_say_where_they_come_from() -> None:
    assert "stand-in: a design choice" in pod_shape.POD_CORNER_RADIUS_BASIS
    assert "stand-in" in pod_shape.POD_WETTED_FACTOR_BASIS


def test_the_wetted_factor_is_sizings_own_not_the_profiles_average() -> None:
    stations, scales = zip((0.0, 0.0), *POD_PROFILE, (1.0, 0.0))
    average = sum(0.5 * (s0 + s1) * (x1 - x0)
                  for x0, x1, s0, s1 in zip(stations, stations[1:], scales, scales[1:]))
    assert average == pytest.approx(0.8375)
    assert pod_shape.POD_WETTED_FACTOR == 0.75
    assert "0.8375" in pod_shape.POD_WETTED_FACTOR_BASIS and "not derived" in pod_shape.POD_WETTED_FACTOR_BASIS


def test_the_wetted_factor_has_one_definition() -> None:
    assert not hasattr(aero_model, "FUSELAGE_WETTED_FACTOR")


# --------------------------------------------------------------------------------------------- the layout ---
def test_the_layout_carries_the_sized_pod_and_the_larger_floor() -> None:
    _, sizing, _ = saved_kit_design("g1")
    diameter, length = sizing.fuselage_diameter_m, sizing.fuselage_length_m
    plain = layout_from_sizing(sizing)
    assert plain.pod == PodShape.round_pod(diameter, length)
    assert (plain.fuselage_diameter_m, plain.fuselage_length_m) == (diameter, length)
    wide = layout_from_sizing(sizing, 0.30, PodShape.round_pod(1.2 * diameter, 0.5 * length))
    assert wide.pod == PodShape.round_pod(1.2 * diameter, length)


def test_the_skin_radius_is_for_round_pods_only() -> None:
    layout = layout_from_sizing(saved_kit_design("g1")[1])
    x = 0.1 * layout.fuselage_length_m
    assert fuselage_radius_at(layout, x) == _todays_radius(layout.fuselage_diameter_m, layout.fuselage_length_m, x)
    flat = dataclasses.replace(layout, pod=FLAT)
    assert flat.fuselage_diameter_m == FLAT.equivalent_diameter_m and flat.fuselage_length_m == 0.68
    with pytest.raises(ValueError, match="flat"):
        fuselage_radius_at(flat, 0.34)
