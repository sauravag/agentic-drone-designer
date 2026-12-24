"""The blunt nose of a flat pod on wheels with a camera under it (`pod_shape`): where it is full, who gets it, what it
costs in drag, and that round pods and pointed flat ones stay as they were to the last bit."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from src.schemas.pod import PodRecord
from src.tools.aero_cad import build, components
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.electrical.placement import AvionicsPlacementError, gps_parts
from src.tools.fabrication.skin import pod_solid
from src.tools.sizing import pod_shape
from src.tools.sizing.aero_model import fuselage_drag_area_m2, nose_drag_area_m2
from src.tools.sizing.pod_contents import pod_for
from src.tools.sizing.pod_record import record_of, sized_pod
from src.tools.sizing.pod_shape import BLUNT_NOSE_RADIUS_M, POD_PROFILE, PodShape
from tests.pod_fixtures import closed_design, contents_design, on_pod

POINTED = PodShape.flat(0.1122, 0.1032, 0.687)
BLUNT = PodShape.flat(0.1122, 0.1032, 0.687, nose_radius_m=BLUNT_NOSE_RADIUS_M)
RANDOM_CASES: int = 300
SEED: int = 112


# ------------------------------------------------------------------------------------------------- the profile ---
def test_the_blunt_nose_is_full_from_its_radius_on() -> None:
    assert BLUNT.constant_section_m == (0.022, pytest.approx(0.8 * 0.687))
    assert BLUNT.section_at(0.022) == BLUNT.full_section  # exactly: the firewall stands there
    assert BLUNT.section_at(0.0215).half_height_m < BLUNT.full_section.half_height_m


def test_the_blunt_noses_edges_are_rounded_to_the_radius() -> None:
    """At every break the top edge lies on the quarter circle, and between two breaks at most 0.9 mm inside it."""
    def arc_m(x: float) -> float:
        return 0.0516 - 0.022 + math.sqrt(0.022**2 - (0.022 - x) ** 2)
    for x, scale in BLUNT.breaks[:4]:
        assert scale * 0.0516 == pytest.approx(arc_m(x), abs=1e-9)
    for x in np.linspace(BLUNT.breaks[0][0], 0.022, 60):
        assert 0.0 <= arc_m(x) - BLUNT.section_at(float(x)).half_height_m + 1e-9 < 0.0009


def test_the_blunt_nose_closes_within_a_millimetre() -> None:
    assert BLUNT.breaks[0][0] == pytest.approx(0.001, abs=1e-4)
    assert BLUNT.section_at(0.0).half_width_m == 0.0


def test_only_the_nose_differs() -> None:
    for x in np.linspace(0.25 * 0.687, 0.687, 200):
        assert BLUNT.section_at(float(x)) == POINTED.section_at(float(x))
    assert BLUNT.breaks[-2:] == POINTED.breaks[-2:]


def test_a_pointed_pod_keeps_the_old_profile_object() -> None:
    assert POINTED.profile is POD_PROFILE and PodShape.round_pod(0.16, 0.8).profile is POD_PROFILE
    assert POINTED == PodShape(0.1122, 0.1032, 0.0129, 0.687)
    assert POINTED.nose_radius_m == 0.0 and not POINTED.has_blunt_nose


def test_a_blunt_nose_needs_a_flat_pod_large_enough_for_it() -> None:
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.044, 0.6, nose_radius_m=0.022)
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape(0.1, 0.1, 0.05, 0.6, 0.022)  # round
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.1, 0.6, nose_radius_m=-0.001)
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.1, 0.6, nose_radius_m=math.nan)


def test_growing_and_widening_keep_the_blunt_nose() -> None:
    assert BLUNT.widened_to(0.13).nose_radius_m == 0.022
    assert BLUNT.grown_to(PodShape.flat(0.13, 0.12, 0.7)).nose_radius_m == 0.022
    assert PodShape.flat(0.13, 0.12, 0.7).grown_to(BLUNT).nose_radius_m == 0.022
    assert POINTED.grown_to(POINTED).nose_radius_m == 0.0


def test_random_blunt_pods_stay_inside_their_full_section_and_never_shrink_before_the_tail() -> None:
    rng = np.random.default_rng(SEED)
    for width, height, length in rng.uniform((0.07, 0.07, 0.35), (0.3, 0.3, 1.5), (RANDOM_CASES, 3)):
        pod = PodShape.flat(width, height, length, nose_radius_m=0.022)
        halves = [pod.section_at(float(x)).half_height_m for x in np.linspace(0.0, 0.8 * length, 80)]
        assert all(b >= a - 1e-15 for a, b in zip(halves, halves[1:])) and halves[-1] <= 0.5 * height
        assert pod.max_section(0.0, length) == pod.full_section


def test_the_solid_of_a_blunt_pod_is_whole_and_holds_the_pointed_one() -> None:
    blunt, pointed = pod_solid(BLUNT), pod_solid(POINTED)
    assert blunt.is_valid and blunt.volume > pointed.volume
    assert blunt.bounding_box().min.X == pytest.approx(0.0, abs=1e-6)
    mean = np.mean([BLUNT.section_at(float(x)).area_m2 for x in np.linspace(0.0, 0.687, 20001)])
    assert blunt.volume == pytest.approx(mean * 0.687, rel=2e-3)


# ------------------------------------------------------------------------------------------------- the record ---
def test_the_record_keeps_the_nose_and_an_old_record_is_pointed() -> None:
    sizing, _ = closed_design("g1")
    assert sized_pod(on_pod(sizing, BLUNT)) == BLUNT
    old = record_of(POINTED).model_dump()
    old.pop("nose_radius_m", None)
    assert PodRecord.model_validate(old).nose_radius_m == 0.0


def test_a_record_refuses_a_nose_its_section_cannot_hold() -> None:
    with pytest.raises(ValueError, match="nose"):
        PodRecord(width_m=0.1, height_m=0.044, corner_radius_m=0.005, length_m=0.6, nose_radius_m=0.022)


# ------------------------------------------------------------------------------------------------- who gets it ---
@pytest.mark.parametrize("case, is_blunt", [("g1", True), ("g1_vtail", True), ("g1_hand", False),
                                            ("g1_epp_hand", False)])
def test_a_flat_pod_on_wheels_with_a_nose_camera_is_blunt(case: str, is_blunt: bool) -> None:
    sizing, bom = contents_design(case)
    assert pod_for(components.pod_contents(sizing, bom), True).has_blunt_nose is is_blunt


def test_a_camera_inside_the_pod_needs_no_blunt_nose() -> None:
    sizing, bom = contents_design("g1")
    inside = bom.built_payload.model_copy(update={"mount": "internal_window"})
    held = bom.model_copy(update={"payload": inside, "payload_booked": inside})
    assert not pod_for(components.pod_contents(sizing, held), True).has_blunt_nose


def test_the_blunt_pod_has_the_pointed_ones_length() -> None:
    """The room the blunt nose frees goes to the tail boom's root (Task 11c)."""
    sizing, bom = contents_design("g1")
    held = components.pod_contents(sizing, bom)
    pointed = pod_for(dataclasses.replace(held, has_nose_camera_on_wheels=False), True)
    assert pod_for(held, True).has_blunt_nose and not pointed.has_blunt_nose
    assert dataclasses.replace(pod_for(held, True), nose_radius_m=0.0) == pointed


# ------------------------------------------------------------------------------------------------- its readers ---
def _layout(pod: PodShape, station: float = 0.40):  # noqa: ANN202
    sizing, bom = contents_design("g1")
    return layout_from_sizing(on_pod(sizing, pod), station, None, bom.cruise_propeller.diameter_m), bom


def test_the_wing_root_is_kept_off_the_breaks_the_pod_really_has() -> None:
    blunt, _ = _layout(BLUNT, 0.25)
    pointed, _ = _layout(POINTED, 0.25)
    assert not build.wing_root_clear_of_section_breaks(pointed)
    assert build.wing_root_clear_of_section_breaks(blunt)


def test_the_gps_mast_never_stands_on_the_rounding() -> None:
    layout, bom = _layout(BLUNT)
    lids = (("hatch A", 0.03, 0.30), ("hatch B", 0.31, 0.56))
    with pytest.raises(AvionicsPlacementError, match="no clear spot"):
        gps_parts(bom, layout, None, lids)


# ------------------------------------------------------------------------------------------------- the drag ---
def test_the_blunt_nose_has_its_own_drag_term() -> None:
    reynolds = 8.5e5
    own = nose_drag_area_m2(BLUNT)
    assert own == pytest.approx(0.17 * BLUNT.full_section.area_m2) and nose_drag_area_m2(POINTED) == 0.0
    more_skin = BLUNT.wetted_area_m2 / POINTED.wetted_area_m2
    assert 1.05 < more_skin < 1.15
    assert fuselage_drag_area_m2(BLUNT, reynolds) == pytest.approx(
        fuselage_drag_area_m2(POINTED, reynolds) * more_skin + own)
    assert "stand-in" in pod_shape.BLUNT_NOSE_DRAG_BASIS and "NASA/TP-1999-206574" in pod_shape.BLUNT_NOSE_DRAG_BASIS


@pytest.mark.parametrize("pod", [BLUNT, POINTED])
def test_the_openvsp_drag_adds_the_noses_term_once(pod: PodShape, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    builder = pytest.importorskip("src.tools.aero_cad.openvsp_builder", reason="needs OpenVSP", exc_type=ImportError)
    sizing, bom = contents_design("g1")
    held = on_pod(sizing, pod)
    layout = layout_from_sizing(held, 0.40, None, bom.cruise_propeller.diameter_m)
    found: list[float] = []
    monkeypatch.setattr(builder, "derive_stability", lambda _c, _r, _l, cd0, _cl: found.append(cd0))
    monkeypatch.setattr(builder, "run_vspaero", lambda *_: (None, None))
    monkeypatch.setattr(builder, "parasite_cd0", lambda *_, **__: 0.02)
    builder.analyse_layout(layout, held, 1500.0, tmp_path)
    assert found == [pytest.approx(0.02 + nose_drag_area_m2(pod) / held.wing_area_m2)]
