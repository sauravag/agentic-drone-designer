"""A blunt nose with no camera in its chin (fault (d) of Task 17b): with an internal payload instead, the crutch starts
at the firewall's back face, so the cheeks have no length beside a camera where they stand free. The nose's checks
must still end in a kit or a refusal, never in an exception."""

import dataclasses
import math

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.payload_catalog import payload_spec
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication import nose_checks
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.kit_gate import default_station_parts
from src.tools.fabrication.nose_loads import NoseLoads
from src.tools.fabrication.nose_mount import camera_of
from src.tools.fabrication.tubes import KitUnavailable
from tests.cad_helpers import _fitted_layout, _placed
from tests.pod_fixtures import closed_design

WINDOW_PAYLOAD: str = "Multispectral 5-band camera"  # an internal window payload: no camera in the chin
BUCKLED: str = "the cheeks buckled beside the camera"


@pytest.fixture(scope="module")
def windowed_g1() -> tuple:
    sizing, bom = closed_design("g1")
    bom = bom.model_copy(update={"payload": payload_spec(WINDOW_PAYLOAD), "payload_booked": None})
    return sizing, bom, _fitted_layout(sizing, bom)


def test_g1_with_an_internal_window_payload_ends_in_a_kit_or_a_refusal(windowed_g1: tuple) -> None:
    sizing, bom, layout = windowed_g1
    try:
        placed = default_station_parts(sizing, bom, layout, S)
        kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, S)
    except KitUnavailable as refusal:  # a typed refusal in plain words is an answer too
        assert str(refusal) and "\n" not in str(refusal)
        return
    assert kit.nose is not None
    assert all(c.name != BUCKLED for c in kit.nose.checks)  # no camera, no free length beside it


def test_cheeks_held_by_the_crutch_from_the_firewall_on_have_nothing_to_buckle(g1_kit, g1_kit_inputs) -> None:
    layout = g1_kit_inputs[0]
    at = nose_checks.geometry_of(g1_kit.parts, layout, S)
    flush = dataclasses.replace(at, crutch_m=at.x_m[0])
    push = nose_checks._Push(nose_checks.RUN_IN, along_n=600.0)
    rows = nose_checks._cheek_rows(flush, push, S)
    assert BUCKLED not in [name for name, *_ in rows]
    assert all(0.0 <= ratio < float("inf") for _, ratio, _, _ in rows)
    with_camera = {name: ratio for name, ratio, _, _ in nose_checks._cheek_rows(at, push, S)}
    assert with_camera[BUCKLED] > 0.0  # g1's own kit, with its chin camera, keeps the check



def _along(part: KitPart, by_m: float) -> KitPart:
    """The part drawn `by_m` further along the pod (a hanger's outline holds its station)."""
    return dataclasses.replace(part, outline=part.outline.moved(bd.Location((by_m, 0.0, 0.0))))


def test_a_camera_shorter_than_its_hangers_is_refused_by_name_not_divided_by_zero(kit_designs, g1_kit,
                                                                                  g1_kit_inputs) -> None:
    """Hangers that stand one on the other (as on a camera 56 mm long) leave no lever along the pod: a refusal."""
    layout = g1_kit_inputs[0]
    at = nose_checks.geometry_of(g1_kit.parts, layout, S)
    middle = {label: at.parts[label].outline.bounding_box().center().X for label in ("CM-R1", "CM-R2")}
    by_m = middle["CM-R1"] - middle["CM-R2"]
    stacked = {label: (_along(p, by_m) if label in ("CM-R2", "CM-L2") else p) for label, p in at.parts.items()}
    camera = camera_of(_placed(kit_designs, "g1", layout))
    loads = NoseLoads(None, None, (), 0.0, 10.0)
    rows = nose_checks._camera_rows(dataclasses.replace(at, parts=stacked), camera, loads, S)
    assert len(rows) == 1 and math.isinf(rows[0][1]) and "hangers, which run into each other" in rows[0][0]
