"""A blunt nose with no camera in its chin (fault (d) of Task 17b): with an internal payload instead, the crutch starts
at the firewall's back face, so the cheeks have no length beside a camera where they stand free. The nose's checks
must still end in a kit or a refusal, never in an exception."""

import dataclasses
import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.payload_catalog import payload_spec
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication import nose_checks, nose_extras
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.kit_gate import default_station_parts
from src.tools.fabrication.nose_loads import NoseLoads
from src.tools.fabrication.nose_mount import camera_of
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.sizing.pod_shape import PodShape
from tests.cad_helpers import _fitted_layout, _placed
from tests.pod_fixtures import closed_design

WINDOW_PAYLOAD: str = "Multispectral 5-band camera"  # an internal window payload: no camera in the chin
BUCKLED: str = "the cheeks buckled beside the camera"


@pytest.fixture(scope="module")
def windowed_g1() -> tuple:
    sizing, bom = closed_design("g1")
    bom = bom.model_copy(update={"payload": payload_spec(WINDOW_PAYLOAD), "payload_booked": None})
    return sizing, bom, _fitted_layout(sizing, bom)


def test_g1_with_an_internal_window_payload_builds_a_kit_with_its_nose_checked(windowed_g1: tuple) -> None:
    sizing, bom, layout = windowed_g1
    placed = default_station_parts(sizing, bom, layout, S)
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, S)
    assert kit.nose is not None and kit.nose.checks
    assert all(c.name != BUCKLED for c in kit.nose.checks)  # no camera to buckle beside
    # task 17d: the crutch starts behind the leg's room (129 mm), not at the firewall (69 mm) through the leg's spring;
    # ahead of it the cheeks stand free, and their buckling row says what they stand beside
    crutch = next(p for p in kit.parts if p.family == "crutch")
    assert crutch.location.position.X + crutch.outline.bounding_box().min.X == pytest.approx(0.129, abs=1e-6)
    buckled = next(c for c in kit.nose.checks if c.name == "the cheeks buckled beside the leg's room")
    assert 0.0 < buckled.ratio <= 1.0


def test_cheeks_held_by_the_crutch_from_the_firewall_on_have_nothing_to_buckle(g1_kit: Kit,
                                                                               g1_kit_inputs: tuple) -> None:
    layout = g1_kit_inputs[0]
    at = nose_checks.geometry_of(g1_kit.parts, layout, S)
    flush = dataclasses.replace(at, crutch_m=at.x_m[0])
    push = nose_checks._Push(nose_checks.RUN_IN, along_n=600.0)
    rows = nose_checks._cheek_rows(flush, push, S)
    assert BUCKLED not in [name for name, *_ in rows]
    assert all(0.0 <= ratio < float("inf") for _, ratio, _, _ in rows)
    with_camera = {name: ratio for name, ratio, _, _ in nose_checks._cheek_rows(at, push, S)}
    assert with_camera[BUCKLED] > 0.0  # g1's own kit, with its chin camera, keeps the check



@pytest.mark.parametrize("long_mm, refused", [(2.0, True), (30.0, True), (55.0, True), (56.0, False)])
def test_a_camera_shorter_than_its_four_hangers_is_refused_by_its_length(kit_designs: dict, g1_kit: Kit,
                                                                         g1_kit_inputs: tuple, long_mm: float,
                                                                         refused: bool) -> None:
    """Two hangers 26 mm wide a side, each 2 mm in from an end: 56 mm. Shorter, they are cut one into the other."""
    layout = g1_kit_inputs[0]
    at = nose_checks.geometry_of(g1_kit.parts, layout, S)
    real = camera_of(_placed(kit_designs, "g1", layout))
    camera = dataclasses.replace(real, size_m=(long_mm / 1e3, *real.size_m[1:]))
    rows = nose_checks._camera_rows(at, camera, NoseLoads(None, None, (), 0.0, 10.0), S)
    said = f"the camera's hangers, which run into each other: the camera is {long_mm:.0f} mm long"
    assert (len(rows) == 1 and math.isinf(rows[0][1]) and rows[0][0].startswith(said)) == refused
    assert all(math.isfinite(r[1]) for r in rows) != refused


def test_a_pod_never_as_wide_as_the_spinners_opening_is_refused_in_words(kit_designs: dict,
                                                                        g1_kit_inputs: tuple) -> None:
    """A 54 x 54 mm blunt pod is nowhere 56 mm across: its cowl has no opening and nothing to weigh (review M1)."""
    layout = g1_kit_inputs[0]
    small = dataclasses.replace(layout, pod=PodShape.flat(0.054, 0.054, layout.pod.length_m, layout.pod.nose_length_m))
    try:
        nose_extras._cowl(small, _placed(kit_designs, "g1", layout), None)
    except Exception as said:  # noqa: BLE001  (the class is what is tested: a refusal, not a crash)
        assert isinstance(said, KitUnavailable) and "nowhere 56 mm across" in str(said), repr(said)
    else:
        raise AssertionError("a cowl was weighed on a pod with no room for its opening")
