"""The blunt nose of a flat pod on wheels with a camera under it (`pod_shape`): where it is full, who gets it, what it
costs in drag, and that round pods and pointed flat ones stay as they were to the last bit."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.gear import NOSE_INSIDE_M, NOSE_LEG_BAY_M

from src.schemas.pod import PodRecord
from src.tools.aero_cad import build, components
from src.tools.aero_cad.camera_fit import camera_fit, camera_note, camera_open_m2
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.placed import PlacedComponent, chin_payload
from src.tools.electrical.placement import AvionicsPlacementError, gps_parts
from src.tools.fabrication.skin import pod_solid
from src.tools.sizing import aero_model, pod_shape
from src.tools.sizing.aero_model import camera_drag_area_m2, fuselage_drag_area_m2, nose_drag_area_m2
from src.tools.sizing.pod_contents import pod_for
from src.tools.sizing.pod_record import record_of, sized_pod
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, POD_PROFILE, PodShape
from tests.pod_fixtures import closed_design, contents_design, on_pod

POINTED = PodShape.flat(0.1122, 0.1032, 0.725)
BLUNT = PodShape.flat(0.1122, 0.1032, 0.725, nose_length_m=NOSE_LENGTH_M)
RANDOM_CASES: int = 300
SEED: int = 112


# ------------------------------------------------------------------------------------------------- the profile ---
def test_the_nose_is_full_from_its_length_on() -> None:
    assert NOSE_LENGTH_M == 0.060
    assert BLUNT.constant_section_m == (0.060, pytest.approx(0.8 * 0.725))
    assert BLUNT.section_at(0.060) == BLUNT.full_section  # exactly: the firewall stands there
    assert BLUNT.section_at(0.0595).half_height_m < BLUNT.full_section.half_height_m


@pytest.mark.parametrize("length_m", [0.040, 0.060, 0.080])
def test_the_noses_outline_is_an_ellipse(length_m: float) -> None:
    """At every break the outline lies on the ellipse, and between two breaks at most 1.5 mm inside it, but for the last
    2 mm at the tip."""
    pod = PodShape.flat(0.1122, 0.1032, 0.725, nose_length_m=length_m)

    def outline_m(x: float) -> float:
        return 0.0516 * math.sqrt(1.0 - (1.0 - x / length_m) ** 2)
    for x, scale in pod.breaks[:-2]:
        if x <= length_m:
            assert scale * 0.0516 == pytest.approx(outline_m(x), abs=1e-9)
    for x in np.linspace(0.002, length_m, 90):
        assert -1e-9 <= outline_m(float(x)) - pod.section_at(float(x)).half_height_m < 0.0015
    assert pod.section_at(0.0).half_width_m == 0.0


def test_only_the_nose_differs() -> None:
    for x in np.linspace(0.25 * 0.725, 0.725, 200):
        assert BLUNT.section_at(float(x)) == POINTED.section_at(float(x))
    assert BLUNT.breaks[-2:] == POINTED.breaks[-2:]


def test_a_pointed_pod_keeps_the_old_profile_object() -> None:
    assert POINTED.profile is POD_PROFILE and PodShape.round_pod(0.16, 0.8).profile is POD_PROFILE
    assert POINTED == PodShape(0.1122, 0.1032, 0.0129, 0.725)
    assert POINTED.nose_length_m == 0.0 and not POINTED.has_blunt_nose


def test_a_blunt_nose_needs_a_flat_pod_large_enough_for_it() -> None:
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.1, 0.07, nose_length_m=0.060)
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape(0.1, 0.1, 0.05, 0.6, 0.060)  # round
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.1, 0.6, nose_length_m=-0.001)
    with pytest.raises(ValueError, match="blunt nose"):
        PodShape.flat(0.1, 0.1, 0.6, nose_length_m=math.nan)


def test_growing_and_widening_keep_the_blunt_nose() -> None:
    assert BLUNT.widened_to(0.13).nose_length_m == 0.060
    assert BLUNT.grown_to(PodShape.flat(0.13, 0.12, 0.7)).nose_length_m == 0.060
    assert PodShape.flat(0.13, 0.12, 0.7).grown_to(BLUNT).nose_length_m == 0.060
    assert POINTED.grown_to(POINTED).nose_length_m == 0.0


def test_random_blunt_pods_stay_inside_their_full_section_and_never_shrink_before_the_tail() -> None:
    rng = np.random.default_rng(SEED)
    for width, height, length in rng.uniform((0.07, 0.07, 0.35), (0.3, 0.3, 1.5), (RANDOM_CASES, 3)):
        pod = PodShape.flat(width, height, length, nose_length_m=0.060)
        halves = [pod.section_at(float(x)).half_height_m for x in np.linspace(0.0, 0.8 * length, 80)]
        assert all(b >= a - 1e-15 for a, b in zip(halves, halves[1:])) and halves[-1] <= 0.5 * height
        assert pod.max_section(0.0, length) == pod.full_section


def test_the_solid_of_a_blunt_pod_is_whole_and_holds_the_pointed_one() -> None:
    blunt, pointed = pod_solid(BLUNT), pod_solid(POINTED)
    assert blunt.is_valid and blunt.volume > pointed.volume
    assert blunt.bounding_box().min.X == pytest.approx(0.0, abs=1e-6)
    mean = np.mean([BLUNT.section_at(float(x)).area_m2 for x in np.linspace(0.0, 0.725, 20001)])
    assert blunt.volume == pytest.approx(mean * 0.725, rel=2e-3)


# ------------------------------------------------------------------------------------------------- the record ---
def test_the_record_keeps_the_nose_and_an_old_record_is_pointed() -> None:
    sizing, _ = closed_design("g1")
    assert sized_pod(on_pod(sizing, BLUNT)) == BLUNT
    old = record_of(POINTED).model_dump()
    old.pop("nose_length_m", None)
    assert PodRecord.model_validate(old).nose_length_m == 0.0


def test_a_record_refuses_a_nose_its_section_cannot_hold() -> None:
    with pytest.raises(ValueError, match="nose"):
        PodRecord(width_m=0.1, height_m=0.1, corner_radius_m=0.005, length_m=0.07, nose_length_m=0.060)


# ------------------------------------------------------------------------------------------------- who gets it ---
@pytest.mark.parametrize("case, is_blunt", [("g1", True), ("g1_hand", False), ("g1_epp_hand", False)])
def test_a_flat_pod_on_wheels_with_a_nose_camera_is_blunt(case: str, is_blunt: bool) -> None:
    sizing, bom = contents_design(case)
    assert pod_for(components.pod_contents(sizing, bom), True).has_blunt_nose is is_blunt


def test_a_camera_inside_the_pod_needs_no_blunt_nose() -> None:
    sizing, bom = contents_design("g1")
    inside = bom.built_payload.model_copy(update={"mount": "internal_window"})
    held = bom.model_copy(update={"payload": inside, "payload_booked": inside})
    assert not pod_for(components.pod_contents(sizing, held), True).has_blunt_nose


def test_a_longer_nose_makes_the_pod_as_much_longer() -> None:
    """What lies behind the firewall keeps its room. The blunt nose on wheels also has the nose leg's bay behind its
    firewall (Task 13f), which a pointed nose has no leg for (Task 17b: rewritten, it was the nose's 38 mm alone)."""
    sizing, bom = contents_design("g1")
    held = components.pod_contents(sizing, bom)
    pointed = pod_for(dataclasses.replace(held, has_nose_camera_on_wheels=False), True)
    blunt = pod_for(held, True)
    assert blunt.length_m == pytest.approx(pointed.length_m + 0.038 + NOSE_LEG_BAY_M)
    # and the leg's height inside the pod (Task 13f: the spring and its cover, as `pod_for` asks for them)
    leg_high_m = NOSE_INSIDE_M + 2.0 * DEFAULT_FABRICATION.fuselage_cover_thickness_m
    assert blunt.width_m == pointed.width_m and blunt.height_m == pytest.approx(max(pointed.height_m, leg_high_m))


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
def test_the_noses_drag_follows_its_shape() -> None:
    """About 1.7 cm2 at 60 mm on g1, a third more of it at 40 mm than the flow's tearing off costs at 22, and little to
    win beyond 60."""
    def coefficient(length_m: float) -> float:
        pod = PodShape.flat(0.1122, 0.1032, 0.725, nose_length_m=length_m)
        return nose_drag_area_m2(pod) / pod.full_section.area_m2
    assert nose_drag_area_m2(POINTED) == 0.0
    assert nose_drag_area_m2(BLUNT) == pytest.approx(1.7e-4, rel=0.05)
    assert coefficient(0.022) == pytest.approx(0.15, rel=0.05) and coefficient(0.040) == pytest.approx(0.04, rel=0.05)
    assert coefficient(0.060) == pytest.approx(0.015, rel=0.05) and 0.005 < coefficient(0.080) < 0.012
    values = [coefficient(float(x)) for x in np.linspace(0.015, 0.12, 60)]
    assert all(b <= a for a, b in zip(values, values[1:]))
    for words in ("stand-in", "Delft", "figs. 4.11", "Hoerner"):
        assert words in pod_shape.NOSE_DRAG_BASIS


def test_skin_friction_is_counted_once() -> None:
    reynolds = 9.0e5
    skin = fuselage_drag_area_m2(POINTED, reynolds) * BLUNT.wetted_area_m2 / POINTED.wetted_area_m2
    assert 1.0 < BLUNT.wetted_area_m2 / POINTED.wetted_area_m2 < 1.12
    assert fuselage_drag_area_m2(BLUNT, reynolds) == pytest.approx(skin + nose_drag_area_m2(BLUNT))
    assert "without skin friction" in pod_shape.NOSE_DRAG_BASIS


def _camera(pod: PodShape) -> tuple[PlacedComponent, AircraftLayout]:
    layout, bom = _layout(pod)
    return chin_payload(bom, layout), layout


def test_the_camera_in_the_open_is_measured() -> None:
    """Below a blunt nose: the ball's lower part, 34 mm deep. Ahead of a pointed one: nearly the whole camera."""
    camera, layout = _camera(BLUNT)
    deep = -0.5 * BLUNT.height_m - (camera.center_m[2] - 0.0645)
    r = 0.0425
    angle = math.acos((r - deep) / r)
    cap = r**2 * (angle - math.sin(angle) * math.cos(angle))
    assert camera_open_m2([camera], layout) == pytest.approx(cap, rel=0.01)
    ahead = camera_open_m2(*(lambda c, l: ([c], l))(*_camera(POINTED)))
    assert 0.0075 < ahead < 0.0102
    inside = dataclasses.replace(camera, center_m=(0.4, 0.0, 0.0), is_internal=True)
    assert camera_open_m2([inside], layout) == 0.0 == camera_open_m2([], layout)


def test_the_cameras_drag_is_what_the_surcharge_does_not_already_hold() -> None:
    """0.30 of its area, less a quarter of the 15 %: one of the four things that surcharge names; never below none."""
    assert camera_drag_area_m2(0.0020, 0.0046) == pytest.approx(0.30 * 0.0020 - 0.25 * 0.15 * 0.0046)
    assert camera_drag_area_m2(0.0, 0.0046) == 0.0 == camera_drag_area_m2(0.0001, 0.0046)
    assert "stand-in" in aero_model.CAMERA_DRAG_BASIS and "gimbal" in aero_model.CAMERA_DRAG_BASIS


def test_sizings_cd0_takes_the_camera_outside_the_surcharge() -> None:
    def cd0(**camera: float) -> float:
        return aero_model.parasite_drag_coefficient(0.25, 0.05, 0.012, BLUNT, 9.0e5, (), 0, 0.0, **camera)
    others = cd0() * 0.25 / 1.15
    assert cd0(camera_open_m2=0.0020) - cd0() == pytest.approx(camera_drag_area_m2(0.0020, others) / 0.25)


@pytest.mark.parametrize("pod", [BLUNT, POINTED])
def test_the_openvsp_drag_adds_nose_and_camera_as_sizing_does(pod: PodShape, monkeypatch: pytest.MonkeyPatch,
                                                              tmp_path: Path) -> None:
    builder = pytest.importorskip("src.tools.aero_cad.openvsp_builder", reason="needs OpenVSP", exc_type=ImportError)
    sizing, bom = contents_design("g1")
    held = on_pod(sizing, pod)
    layout = layout_from_sizing(held, 0.40, None, bom.cruise_propeller.diameter_m)
    found: list[float] = []
    monkeypatch.setattr(builder, "derive_stability", lambda _c, _r, _l, cd0, _cl: found.append(cd0))
    monkeypatch.setattr(builder, "run_vspaero", lambda *_: (None, None))
    monkeypatch.setattr(builder, "parasite_cd0", lambda *_, **__: 0.02)
    builder.analyse_layout(layout, held, 1500.0, tmp_path, camera_open_m2=0.0020)
    area = held.wing_area_m2
    assert found == [pytest.approx(0.02 + (1.15 * nose_drag_area_m2(pod) + camera_drag_area_m2(0.0020, 0.02 * area
                                           / 1.15)) / area)]


def test_the_sheet_no_longer_says_that_a_blunt_nose_is_thin_or_the_drag_uncounted() -> None:
    camera, layout = _camera(BLUNT)
    note = camera_note(camera_fit([camera], layout))
    assert "below its belly" in note and "thinner" not in note and "not counted" not in note
    assert "counted" in note
    camera, layout = _camera(POINTED)
    assert "thinner there" in camera_note(camera_fit([camera], layout))
