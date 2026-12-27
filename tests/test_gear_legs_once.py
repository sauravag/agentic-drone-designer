"""Each landing-gear leg is counted once (Task 13a review). The gear's share of the take-off mass holds three legs; a
kit with a blunt nose cuts its own nose leg and books it by its parts (`nose_extras`), so the share it leaves to the
gear is the two main legs'. Round pods have no such nose and keep their gear."""

from types import MappingProxyType

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools import gear  # noqa: E402
from src.tools.fabrication import nose_extras, nose_leg_strength  # noqa: E402
from src.tools.sizing import mission_solver  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402

BLUNT = PodShape.flat(0.111, 0.114, 0.715, 0.060)
POINTED = PodShape.flat(0.111, 0.114, 0.715)
ROUND = PodShape.round_pod(0.162, 0.809)
TRICYCLE = gear.GearGeometry("tricycle", (), 0.20, 0.16)


def test_the_nose_legs_share_is_a_labelled_stand_in() -> None:
    assert gear.NOSE_LEG_SHARE == pytest.approx(1.0 / 3.0) and "stand-in" in gear.NOSE_LEG_SHARE_BASIS


def test_a_kit_that_cuts_its_nose_leg_leaves_the_main_legs_to_the_gear() -> None:
    whole = gear.gear_mass_kg(TRICYCLE, "fixed_wing", 3.6)
    assert gear.gear_mass_kg(TRICYCLE, "fixed_wing", 3.6, nose_leg_cut=True) == pytest.approx(whole * 2.0 / 3.0)
    assert [gear.cuts_nose_leg(pod) for pod in (BLUNT, POINTED, ROUND)] == [True, False, False]


@pytest.mark.parametrize(("pod", "share"), [(BLUNT, 2.0 / 3.0), (ROUND, 1.0)])
def test_sizing_on_a_kit_books_each_leg_once(pod: PodShape, share: float) -> None:
    built = BuiltMass(MappingProxyType({"fuselage": 0.6}), pod, 0.11)
    breakdown = {"landing_gear": 0.18, "fuselage": 0.5}
    booked = mission_solver._with_built(breakdown, built, None)
    assert booked == {"landing_gear": pytest.approx(0.18 * share), "fuselage": 0.6}


def test_the_nose_wheel_is_booked_with_all_of_its_wire() -> None:
    wire = bd.Cylinder(0.003, 0.25)
    assert nose_extras.nose_wheel_kg(wire) == pytest.approx(nose_extras.NOSE_WHEEL_KG
                                                            + nose_extras.STEEL_KG_M3 * float(wire.volume))
    assert "stand-in" in nose_leg_strength.NOSE_WHEEL_BASIS  # moved there with the wheel's mass (Task 13f)
