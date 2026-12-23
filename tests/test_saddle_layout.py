"""One saddle layout that can be cut and bolted together across each Group 1 pod (Task 7, fix round 1): the parts'
places are worked out here from the geometry alone, not with the code's own fit rules. The loads are the four closed
designs' worst case, typed in."""

import dataclasses
import math
from typing import Final

import pytest

pytest.importorskip("build123d")
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.bolt_stock import LARGE_WASHERS, M4, M5
from src.tools.fabrication.saddle_checks import (FRAME_SLITS_M, RATIO_LIMIT, SADDLE_BOLTS, SaddleCase, SaddleGeometry,
                                                 SaddleRefusal, SaddleSeat, _candidates, choose_saddle,
                                                 nut_ring_diameter_m, pair_half_thickness_m, saddle_checks,
                                                 stands_on_full_section)
from src.tools.sizing.pod_shape import PodSection, PodShape

S = DEFAULT_FABRICATION
WEB: Final[float] = 0.002
SHEET: Final[float] = 0.003
COVER: Final[float] = 0.0015

# pod; unsymmetrical lift N, pitch and roll N m, along N, yaw N m; lateral gust's side N, yaw N m; frame gap, headroom
DESIGNS: Final[dict[str, tuple]] = {
    "g1": (PodShape.flat(0.111, 0.106, 0.687), 173.3, 6.85, 9.20, 38.1, 2.02, 2.2, 4.55, 0.1056, 0.0162),
    "g1_vtail": (PodShape.flat(0.116, 0.110, 0.707), 202.7, 6.02, 11.71, 44.6, 2.58, 1.6, 5.87, 0.0862, 0.0167),
    "g1_epp_hand": (PodShape.flat(0.110, 0.105, 0.643), 196.6, 17.84, 17.77, 82.1, 3.91, 10.7, 13.99, 0.1731, 0.0222),
    "g1_hand": (PodShape.flat(0.122, 0.117, 0.687), 326.3, 38.81, 28.86, 79.5, 6.16, 17.6, 26.21, 0.2362, 0.0256)}


def _saddle(name: str) -> tuple[PodSection, tuple[SaddleCase, ...], SaddleGeometry]:
    pod, lift, pitch, roll, along, yaw, side, gust_yaw, gap, headroom = DESIGNS[name]
    cases = (SaddleCase("unsymmetrical lift", lift, pitch, roll, fore_aft_n=along, yaw_nm=yaw),
             SaddleCase("lateral gust", 40.0, 5.0, 0.3, side_n=side, yaw_nm=gust_yaw))
    return pod.full_section, cases, choose_saddle(gap, SaddleSeat(pod.full_section, headroom), cases, S)


def _half_width(section: PodSection, depth: float, inset: float) -> float:
    """Half the width `depth` under the pod's top, `inset` inside its outline: a flat top with round corners."""
    radius, flat = section.corner_radius_m - inset, section.half_width_m - section.corner_radius_m
    rise = max(0.0, radius - (depth - inset))
    return flat + math.sqrt(radius**2 - rise**2)


def _assert_fits_across(section: PodSection, g: SaddleGeometry) -> None:
    bolt_y, washer = 0.5 * g.bolt_span_m, LARGE_WASHERS[g.bolt.name].diameter_m
    # on the frames: the head's washer clear of the side plate (3 mm) and its socket boss (3 mm), at the pod's side
    assert bolt_y + washer / 2 + WEB <= section.half_width_m - 2 * SHEET + 1e-9
    # under the deck: the ring that holds washer and nut, clear of the shear tabs' slots and inside the cover
    ring, inside = nut_ring_diameter_m(g.bolt), _half_width(section, g.deck_thickness_m, COVER)
    assert ring >= washer + 2 * WEB
    assert bolt_y - ring / 2 >= g.shear_tab_width_m / 2 + WEB - 1e-9
    assert bolt_y + ring / 2 <= inside - g.former_post_m + 1e-9
    # in the formers: a deck tab centred on each bolt, wood outside it and between the two
    half_tab = g.deck_tab_width_m / 2
    assert half_tab > g.bolt.clearance_hole_m / 2 + WEB
    assert bolt_y + half_tab <= inside - g.former_post_m + 1e-9 and bolt_y - half_tab >= g.former_post_m - 1e-9
    assert g.former_post_m >= WEB


@pytest.mark.parametrize("name", DESIGNS)
def test_everything_across_the_pod_fits_together(name: str) -> None:
    section, _, g = _saddle(name)
    _assert_fits_across(section, g)


@pytest.mark.parametrize("width", [0.075, 0.085, 0.100, 0.111, 0.122, 0.160])
def test_no_layout_is_even_tried_that_does_not_fit(width: float) -> None:
    """Every spacing, bolt and deck on pods from too slim to roomy, square-cornered ones included."""
    round_corners = PodShape.flat(width, 0.110, 0.687).full_section
    case = SaddleCase("x", 60.0, 2.0, 2.0)
    counts = []
    for section in (round_corners, PodSection(0.5 * width, 0.055, 0.0016)):
        tried = [g for group in _candidates(0.1056, section, (case,), S) for g in group]
        for g in tried:
            _assert_fits_across(section, g)
        # and the widest spacing tried is the widest there is: one step more breaks a rule
        for g in {(g.bolt.name, g.deck_thickness_m): g for g in reversed(tried)}.values():
            with pytest.raises(AssertionError):
                _assert_fits_across(section, dataclasses.replace(g, bolt_span_m=g.bolt_span_m + 0.00101))
        counts.append(len(tried))
    assert (counts[0] == 0) == (width == 0.075)


@pytest.mark.parametrize("name", DESIGNS)
def test_everything_along_the_pod_fits_together(name: str) -> None:
    """At the bolt: half its hole, a sheet of the frame, the fit clearance, then the former. The deck's tab must have a
    web left between the hole and the former, and the two sheets' slots a web between them."""
    _, _, g = _saddle(name)
    slit = FRAME_SLITS_M[g.bolt.name]
    assert slit >= g.bolt.clearance_hole_m and slit in (0.0045, 0.006)  # spacers of 3 + 1.5 or 3 + 3 mm ply
    assert slit / 2 + SHEET + S.fit_clearance_m - g.bolt.clearance_hole_m / 2 >= WEB
    assert slit >= WEB
    washer = LARGE_WASHERS[g.bolt.name].least_diameter_m
    assert washer / 2 > slit / 2 + 0.002  # it reaches well onto both sheets
    assert pair_half_thickness_m(S) == pytest.approx(0.006)


@pytest.mark.parametrize("name", DESIGNS)
def test_every_ratio_keeps_the_margin_an_unproven_joint_needs(name: str) -> None:
    _, cases, g = _saddle(name)
    ratios = {check.name: check.ratio for check in saddle_checks(g, cases, S)}
    assert RATIO_LIMIT == 0.85 and max(ratios.values()) <= 0.85 + 1e-9, ratios
    assert g.frame_depth_m <= DESIGNS[name][-1] and g.former_head_m <= DESIGNS[name][-1]
    assert g.bolt in (M4, M5) and SADDLE_BOLTS == (M4, M5)


def test_the_four_layouts() -> None:
    found = {name: (g.bolt.name, round(1e3 * g.deck_thickness_m)) for name in DESIGNS for g in (_saddle(name)[2],)}
    assert found == {"g1": ("M4", 6), "g1_vtail": ("M4", 6), "g1_epp_hand": ("M5", 6), "g1_hand": ("M5", 9)}


@pytest.mark.parametrize(("name", "need"), [("g1", "frame"), ("g1_vtail", "frame"), ("g1_epp_hand", "frame")])
def test_a_wing_too_low_for_the_frames_is_refused_with_the_depth_they_need(name: str, need: str) -> None:
    pod, lift, pitch, roll, *_, gap, _ = DESIGNS[name]
    case = SaddleCase("unsymmetrical lift", lift, pitch, roll)
    with pytest.raises(SaddleRefusal, match=rf"{need}.* mm deep.*9\.0 mm") as caught:
        choose_saddle(gap, SaddleSeat(pod.full_section, 0.009), (case,), S)
    deepest = float(str(caught.value).split("would be ")[1].split(" mm")[0])  # what it asks for is just enough
    choose_saddle(gap, SaddleSeat(pod.full_section, 1e-3 * deepest), (case,), S)
    with pytest.raises(SaddleRefusal):
        choose_saddle(gap, SaddleSeat(pod.full_section, 1e-3 * deepest - 1e-5), (case,), S)


def test_a_pod_too_narrow_says_what_width_would_do() -> None:
    pod, lift, pitch, roll, *_, gap, headroom = DESIGNS["g1_hand"]
    case = SaddleCase("unsymmetrical lift", lift, pitch, roll)
    slim = PodShape.flat(0.100, 0.117, 0.687).full_section
    with pytest.raises(SaddleRefusal, match=r"100 mm wide pod.*a pod (\d+) mm wide") as caught:
        choose_saddle(gap, SaddleSeat(slim, headroom), (case,), S)
    width = int(str(caught.value).split("a pod ")[1].split(" mm")[0])
    assert 100 < width <= 122
    just_enough, too_slim = (PodShape.flat(1e-3 * w, 0.117, 0.687).full_section for w in (width, width - 1))
    choose_saddle(gap, SaddleSeat(just_enough, headroom), (case,), S)
    with pytest.raises(SaddleRefusal):
        choose_saddle(gap, SaddleSeat(too_slim, headroom), (case,), S)


@pytest.mark.parametrize("name", DESIGNS)
@pytest.mark.parametrize("station", [0.0, 0.5, 1.0])  # of the room the frames have to move along the full section
def test_the_saddle_stands_on_the_full_section_at_every_station_allowed(name: str, station: float) -> None:
    pod, gap = DESIGNS[name][0], DESIGNS[name][-2]
    start, end = pod.constant_section_m
    reach = 0.006 + S.fit_clearance_m + SHEET  # half a frame pair, the clearance and the former outside it
    room = (end - start) - gap - 2 * reach
    assert room > 0.0
    fore = start + reach + station * room
    assert stands_on_full_section(pod, (fore, fore + gap), S)
    assert not stands_on_full_section(pod, (start + reach - 1e-4, start + reach + gap), S)
    assert not stands_on_full_section(pod, (end - reach - gap, end - reach + 1e-4), S)


def test_a_worse_load_never_gets_a_lighter_saddle() -> None:
    pod, lift, pitch, roll, *_, gap, headroom = DESIGNS["g1"]
    seat = SaddleSeat(pod.full_section, 0.030)
    order = []
    for factor in (0.5, 1.0, 1.5, 1.8):
        case = SaddleCase("x", factor * lift, factor * pitch, factor * roll)
        g = choose_saddle(gap, seat, (case,), S)
        order.append((g.deck_thickness_m, g.bolt.diameter_m))
        assert max(c.ratio for c in saddle_checks(g, (case,), S)) <= RATIO_LIMIT + 1e-9
    assert order == sorted(order) and order[0] < order[-1]
    assert dataclasses.replace(g, deck_tab_width_m=0.010) != g
