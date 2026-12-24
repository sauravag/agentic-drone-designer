"""Where the tail boom starts (pod and boom plan, Task 11c): one owner, `layouts.tail_boom_root_m`, that sizing and the
CAD layout read. A flat pod's boom starts in the full section; a round pod's stays where it was."""

import random
from typing import Final

import pytest

from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.sizing import layouts, mass_model
from src.tools.sizing.layouts import (TAIL_BOOM_START_FRACTION, layout_spec, pod_boom_diameter_m, tail_boom_diameter_m,
                                      tail_boom_root_m, tail_cone_mount_m)
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape
from tests.pod_fixtures import S, closed_design, contents_design, on_pod

SEED: Final[int] = 113
RANDOM_CASES: Final[int] = 300
ON_WHEELS: Final[dict[str, PodShape]] = {"g1": PodShape.flat(0.1122, 0.10323, 0.725, NOSE_LENGTH_M),
                                         "g1_vtail": PodShape.flat(0.1161, 0.10732, 0.838, NOSE_LENGTH_M)}


def _layout(case: str) -> AircraftLayout:
    sizing, bom = contents_design(case)
    return layout_from_sizing(on_pod(sizing, ON_WHEELS[case]), 0.40, None, bom.cruise_propeller.diameter_m)


def test_a_round_pods_boom_starts_where_it_did_to_the_last_bit() -> None:
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.round_pod(rng.uniform(0.05, 0.5), rng.uniform(0.3, 3.0))
        assert tail_boom_root_m(pod) == tail_cone_mount_m(pod) == TAIL_BOOM_START_FRACTION * pod.length_m


def test_a_flat_pods_boom_starts_just_inside_the_full_section() -> None:
    """Its front end stands far enough in for the mount, collar and all, to end with the full section."""
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.flat(rng.uniform(0.08, 0.3), rng.uniform(0.08, 0.3), rng.uniform(0.5, 2.0),
                            rng.choice((0.0, NOSE_LENGTH_M)))
        assert tail_boom_root_m(pod) == pytest.approx(0.80 * pod.length_m - 0.017)
        assert tail_cone_mount_m(pod) == pytest.approx(0.90 * pod.length_m)


@pytest.mark.parametrize(("case", "root_mm", "deeper_mm"), [("g1", 563.0, 89.5), ("g1_vtail", 653.4, 100.8)])
def test_only_the_front_end_of_the_boom_moves(monkeypatch: pytest.MonkeyPatch, case: str, root_mm: float,
                                              deeper_mm: float) -> None:
    """By hand for g1: 0.8 x 725 less 17 mm, against 0.9 x 725. The tail, the boom's end and the propeller stay."""
    now = _layout(case)
    monkeypatch.setattr("src.tools.aero_cad.layout.tail_boom_root_m", tail_cone_mount_m)
    before = _layout(case)
    assert now.tail_boom.x_start_m * 1e3 == pytest.approx(root_mm, abs=0.05)
    assert (now.tail_boom.length_m - before.tail_boom.length_m) * 1e3 == pytest.approx(deeper_mm, abs=0.05)
    assert now.tail_boom.x_end_m == pytest.approx(before.tail_boom.x_end_m, abs=1e-12)
    assert now.tail_surfaces == before.tail_surfaces and now.wing == before.wing and now.pod == before.pod
    assert now.propeller.x_m == pytest.approx(before.propeller.x_m, abs=1e-12)


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_sizing_and_the_layout_read_the_same_root(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    sizing, _ = closed_design(case)
    pod, spec = ON_WHEELS[case], layout_spec(sizing.airframe_layout)
    geometry = mass_model.Geometry(
        wing_area_m2=sizing.wing_area_m2, aspect_ratio=sizing.aspect_ratio, wingspan_m=sizing.wingspan_m,
        mean_chord_m=sizing.mean_chord_m, pod=pod, horizontal_tail_area_m2=sizing.horizontal_tail_area_m2,
        vertical_tail_area_m2=sizing.vertical_tail_area_m2, tail_arm_m=sizing.tail_arm_m,
        tail_surfaces=sizing.tail_surfaces)
    long = mass_model.sizing_booms(geometry, spec, 0.0, 0.25)[0].length_m
    end = mass_model._tail_boom_end_m(geometry, spec, 0.25)
    assert end - long == pytest.approx(tail_boom_root_m(pod), abs=1e-12)
    monkeypatch.setattr(mass_model, "tail_boom_root_m", lambda _pod: 0.5)
    assert mass_model.sizing_booms(geometry, spec, 0.0, 0.25)[0].length_m == pytest.approx(end - 0.5)


def test_the_basis_says_what_the_root_is_made_of() -> None:
    assert "collar" in layouts.BOOM_ROOT_BASIS and "stand-in" in layouts.BOOM_ROOT_BASIS


# ------------------------------------------------------------------------------------------------- the boom's tube ---
def test_a_round_pods_boom_is_as_thick_as_it_was() -> None:
    rng = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        pod = PodShape.round_pod(rng.uniform(0.05, 0.5), 1.0)
        assert pod_boom_diameter_m(pod) == tail_boom_diameter_m(pod.equivalent_diameter_m) == max(0.02, 0.25 * pod.width_m)


@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_a_flat_pods_boom_is_the_25_mm_tube(case: str) -> None:
    """By hand: 0.22 of the 121 and 125 mm of a circle of the pod's section, 26.5 and 27.5 mm: the largest stock tube
    within is 25 x 23, 121 g a metre, where 0.25 took 28 x 24 with 261."""
    from src.tools.fabrication.tubes import boom_tube  # noqa: PLC0415 (it loads the CAD kernel)

    diameter = _layout(case).tail_boom.diameter_m
    assert diameter == pod_boom_diameter_m(ON_WHEELS[case])
    assert diameter * 1e3 == pytest.approx({"g1": 26.55, "g1_vtail": 27.54}[case], abs=0.01)
    tubes = [boom_tube(d, S) for d in (diameter, tail_boom_diameter_m(ON_WHEELS[case].equivalent_diameter_m))]
    assert [(round(1e3 * t.od_m), round(1e3 * t.id_m)) for t in tubes] == [(25, 23), (28, 24)]
    assert [t.area_m2 * S.carbon_density_kg_m3 for t in tubes] == pytest.approx([0.1206, 0.2614], abs=1e-4)
    assert "stand-in" in layouts.FLAT_POD_BOOM_BASIS
