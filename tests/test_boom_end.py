"""The two bulkheads that hold a flat pod's tail boom, checked on the kit as cut (pod and boom plan, Task 11a): glued to
1.5 mm balsa in the tail cone and close together, they do not hold it, and the kit says so."""

import dataclasses
from typing import Final

import pytest

pytest.importorskip("build123d")
from src.tools.aero_cad.components import PlacedComponent, cruise_motor  # noqa: E402
from src.tools.fabrication import boom_end, kit_gate  # noqa: E402
from src.tools.fabrication.formers import station_location  # noqa: E402
from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_loads, tail_boom_push_n  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, closed_design, flat_kit  # noqa: E402

CASES: Final[tuple[str, ...]] = tuple(FLAT_CASES)


def _mount(label: str, x_m: float, width_m: float, height_m: float) -> KitPart:
    return KitPart(label, "bulkhead", rect_face(-width_m / 2, -height_m / 2, width_m / 2, height_m / 2),
                   station_location(x_m))


def _load(case: str) -> boom_end.BoomLoad:
    built = flat_kit(case)
    return boom_end.boom_load(built.sizing, built.layout, (_motor(case),), S)


def _motor(case: str) -> PlacedComponent:
    return cruise_motor(closed_design(case)[1], flat_kit(case).layout)


def test_two_mounts_hold_a_boom_loaded_behind_them_by_a_lever() -> None:
    """By hand: 10 N at 1 m, mounts at 0.5 and 0.6 m. About the aft one 10 x 0.4 = 4 N m, over 0.1 m: 40 N. About the
    fore one 5 N m: 50 N. The aft one also holds the twist of 2 N m: its square of 100 x 100 mm has 400 mm of edge, 3 mm
    thick, 50 mm from the middle."""
    parts = [_mount("BM-1", 0.5 - 0.0015, 0.1, 0.1), _mount("BM-2", 0.6 - 0.0015, 0.1, 0.1)]
    load = boom_end.BoomLoad(push_n=10.0, moment_nm=6.0, at_m=0.4, torque_nm=2.0)
    built = flat_kit("g1")
    found = {check.name: check for check in boom_end.checks(parts, built.layout, load, S)}
    allowed = 0.18 * 2.1e6 / 1.5
    fore, aft = (found[f"glue of the boom's mount BM-{n} to the cover"] for n in (1, 2))
    assert (fore.load_n, aft.load_n) == (pytest.approx(40.0), pytest.approx(50.0))
    assert fore.ratio == pytest.approx(40.0 / (0.4 * 0.003) / allowed)
    assert aft.ratio == pytest.approx((50.0 / (0.4 * 0.003) + 2.0 / (0.4 * 0.003 * 0.05)) / allowed)
    corner = 2 * built.layout.pod.section_at(0.6).corner_radius_m
    cover = found["cover of the tail cone beside BM-2"]
    assert cover.ratio == pytest.approx(
        (1.5 * 50.0 / (2 * (0.1 - corner) * 0.0015) + 2.0 / (2 * 0.1 * 0.1 * 0.0015)) / (2.1e6 / 1.5), rel=0.01)


def test_mounts_far_enough_apart_on_a_large_section_hold_it_whatever_the_design_is_called() -> None:
    built, load = flat_kit("g1"), _load("g1")
    wide = [_mount("BM-1", 0.45, 0.109, 0.100), _mount("BM-2", 0.65, 0.109, 0.100)]
    assert boom_end.fault(boom_end.checks(wide, built.layout, load, S)) is None
    without = dataclasses.replace(built.layout, tail_booms=())
    assert boom_end.checks(wide, without, load, S) == ()


def test_a_boom_without_its_two_mounts_fails() -> None:
    """The check knows them by name. Renamed or gone, nothing is known to hold the boom."""
    built, load = flat_kit("g1"), _load("g1")
    fore, aft = _mount("BM-1", 0.45, 0.109, 0.100), _mount("BM-2", 0.65, 0.109, 0.100)
    other = dataclasses.replace(aft, label="BM-3")
    for parts, gone in (([], "BM-1 and BM-2"), ([fore], "BM-2"), ([fore, other], "BM-2"), ([aft], "BM-1")):
        fault = boom_end.fault(boom_end.checks(parts, built.layout, load, S))
        assert fault is not None and f"{gone}, which the kit does not have" in fault


def test_the_boom_s_load_is_the_tail_boom_check_s_own() -> None:
    built = flat_kit("g1_vtail")
    motor = _motor("g1_vtail")
    tip = BoomTipMass(motor.mass_kg, motor.center_m[0])
    moment, torque = tail_boom_loads(built.sizing, built.layout, S, tip)
    push = tail_boom_push_n(built.sizing, built.layout, S, tip)
    load = _load("g1_vtail")
    assert (load.moment_nm, load.torque_nm, load.push_n) == (moment, torque, push)
    assert load.at_m == built.layout.tail_boom.x_start_m
    assert push > tail_boom_push_n(built.sizing, built.layout, S)
    assert boom_end.boom_load(built.sizing, flat_kit("g1").layout, (_motor("g1"),), S).push_n == tail_boom_push_n(
        built.sizing, flat_kit("g1").layout, S)  # a motor in the nose hangs on nothing there


@pytest.mark.parametrize("case", CASES)
def test_every_flat_kit_says_that_its_boom_does_not_hold(case: str) -> None:
    kit = flat_kit(case).kit
    report = kit.side_plates
    assert report is not None and not report.is_ready
    said = str(report.fault)
    assert "Do not build or fly this kit: the two bulkheads that hold its tail boom are too weak" in said
    assert "glue of the boom's mount BM-2 to the cover" in said and kit.notes[0].startswith(said)
    assert report.mount_fault is not None and "BM-2" in report.mount_fault


def test_no_other_pod_is_asked_for_a_boom_that_does_not_hold() -> None:
    refusal = kit_gate._not_ready(flat_kit("g1_vtail").kit)
    assert refusal is not None and refusal.grows is None and "tail boom" in refusal.text
