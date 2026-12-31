"""The nose leg's spring inside the pod (Task 13f, Fix 1): the leg behind the firewall, both bushings in a block on
the belly, the stroke inside the coil, the spring's top on a plate between the cheeks; under the pod only the wire and
the wheel. The pod is as long and as high as that needs, and the camera stands behind the coil."""
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools import gear as g, gear_drag as gd
from src.tools.clearances import BLUNT_FIREWALL_SHEETS
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.pod_contents import PodContents, pod_for
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

FLAT = PodShape.flat(0.1122, 0.10323, 0.725, NOSE_LENGTH_M)
# three sheets since 251c69ce (2026-12-28: "a blunt nose's firewall is three sheets"; Task 17b: was two)
FIREWALL_M = BLUNT_FIREWALL_SHEETS * S.sheet_for("bulkhead").thickness_m


def test_the_leg_stands_behind_the_firewall_and_its_coil_clears_it() -> None:
    x = g.nose_leg_x_m(FLAT)
    assert x == pytest.approx(NOSE_LENGTH_M + FIREWALL_M + g.NOSE_LEG_BEHIND_M)
    assert x - g.NOSE_SEAT_HALF_M >= NOSE_LENGTH_M + FIREWALL_M + g.NOSE_COIL_CLEAR_M - 1e-12


def test_inside_the_pod_the_leg_needs_its_stack() -> None:
    stack = (g.NOSE_LOWER_BLOCK_M + g.NOSE_COLLAR_M + sum(g.NOSE_SEATS_M) + g.NOSE_SPRING_ROOM_M
             + g.NOSE_TOP_PLATE_M)
    assert g.NOSE_INSIDE_M == pytest.approx(stack)
    contents = PodContents((0.10, 0.05, 0.04), (0.10, 0.05, 0.03), None, None, 0.0, True)
    assert pod_for(contents, True).height_m >= g.NOSE_INSIDE_M + 2.0 * S.fuselage_cover_thickness_m - 1e-12
    plain = PodContents((0.10, 0.05, 0.04), (0.10, 0.05, 0.03), None, None, 0.0, False)
    assert pod_for(plain, True).height_m < g.NOSE_INSIDE_M  # no nose, no change


def test_the_camera_stands_behind_the_coil() -> None:
    from src.tools.aero_cad.placed import chin_centre_m
    size = (0.085, 0.085, 0.129)
    x, _, _ = chin_centre_m(FLAT, size)
    assert x - 0.5 * size[0] >= g.nose_leg_x_m(FLAT) + g.NOSE_SEAT_HALF_M + g.NOSE_COIL_CLEAR_M - 1e-12


def test_under_the_pod_only_the_wire_travel_crank_and_wheel() -> None:
    pusher = GearInputs("runway", FLAT, 0.157, 1.875, 0.32, PropellerDisc(1.1, 0.0, 0.254))
    assert g._sprung_leg_height_m(pusher, 0.4) == pytest.approx(0.5 * FLAT.height_m + g.NOSE_BELOW_M)
    assert g.NOSE_BELOW_M == pytest.approx(g.NOSE_LEG_TRAVEL_M + g.NOSE_WHEEL_GAP_M + g.NOSE_CRANK_M
                                           + g.NOSE_WHEEL_DIAMETER_M)


def test_only_the_wire_and_the_wheel_stand_in_the_stream() -> None:
    gear = landing_gear(GearInputs("runway", FLAT, 0.157, 1.875, 0.30, PropellerDisc(-0.01, 0.0, 0.33)))
    found = gd.gear_drag(gear, FLAT, 3.65, 17.0, 1.2, 1.8e-5)
    assert [t.name for t in found.terms] == ["main legs", "main wheels", "nose wheel", "nose leg wire",
                                             "steering pin under the belly"]
    assert gd.NOSE_OPEN_WIRE_M == pytest.approx(g.NOSE_BELOW_M - 0.5 * g.NOSE_WHEEL_DIAMETER_M + gd.NOSE_AXLE_END_M)


def test_a_distance_the_kernel_cannot_find_falls_back_to_the_boxes_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    """g1_vtail's closure stopped on 'BRepExtrema_DistShapeShape::Value: There's no solution' (Task 13f)."""
    pytest.importorskip("build123d")
    import build123d as bd
    from src.tools.fabrication import nose_leg_parts as parts
    one, other = bd.Box(0.01, 0.01, 0.01), bd.Location((0.03, 0.0, 0.0)) * bd.Box(0.01, 0.01, 0.01)
    assert parts._distance_m(one, other) == pytest.approx(0.02)

    from OCP.Standard import Standard_Failure

    def fails(*_args: object) -> float:
        raise Standard_Failure("BRepExtrema_DistShapeShape::Value: There's no solution")
    monkeypatch.setattr(bd.Shape, "distance_to", fails)
    assert parts._distance_m(one, other) == pytest.approx(0.02)  # boxes' gap: never more than the true distance

    def broken(*_args: object) -> float:
        raise ValueError("a fault of ours")
    monkeypatch.setattr(bd.Shape, "distance_to", broken)
    with pytest.raises(ValueError):  # only the kernel's own failure falls back
        parts._distance_m(one, other)


def test_the_crush_words_survive_a_missing_part() -> None:
    """g1_vtail's closure stopped on math.ceil(inf): a check that finds no part reads infinite (Task 13f)."""
    pytest.importorskip("build123d")
    import math
    from src.tools.fabrication import nose_checks
    from src.tools.fabrication.nose_loads import NoseLoads
    from src.tools.fabrication.side_plate_tabs import TabCheck
    found = [TabCheck("the cheeks' corner blocks, which the kit does not have", math.inf, nose_checks.RUN_IN, 1.0)]
    said = nose_checks._crush_words(found, NoseLoads(None, None, (), 1.0, 1.0))
    assert "no crush is enough" in said


def test_the_landing_and_full_thrust_are_separate_cases() -> None:
    """Task 13f fix round 1 (I8): 14 CFR 23.473 (landing) and 23.361 (engine torque) are separate conditions; no source
    pairs a landing's peak with full thrust, so the firewall is checked under each alone."""
    pytest.importorskip("build123d")
    from src.tools.fabrication import nose_checks
    assert "23.361" in nose_checks.SEPARATE_CASES_BASIS and "23.473" in nose_checks.SEPARATE_CASES_BASIS
    from tests.test_nose_mount import packed
    assert not any("with the motor at full thrust" in c.case for c in packed("g1").kit.nose.checks)
