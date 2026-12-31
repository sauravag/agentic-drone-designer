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


# ------------------------------------------------- Task 13i, item 3: the as-built mass counts the nose leg once ---
@pytest.fixture(scope="module")
def g1_first_pass(tmp_path_factory: pytest.TempPathFactory):
    """g1's first closure pass at the root where its kit is cut (x1.06): sized without a kit, so sizing's breakdown
    carries the nose leg apart (`gear.NOSE_LEG_KEY`), and the kit books that leg's parts in its fuselage."""
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY
    from src.tools.as_built import closure
    from src.tools.database.seed_data import seed_database
    from tests.reference_designs import CASES
    db = tmp_path_factory.mktemp("legs_once") / "c.db"
    seed_database(db)
    inputs = closure._Inputs(CASES["g1"], {ROOT_THICKNESS_SCALE_KEY: 1.06}, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                             db)
    return closure._pass(inputs, None, None)


def test_g1s_first_pass_counts_its_nose_leg_once(g1_first_pass) -> None:
    import math

    from src.tools.as_built.closed_design import as_built_kg
    # Arrange
    state = g1_first_pass
    breakdown, kit = state.sizing.empty_mass_breakdown, state.next_built
    assert kit is not None and gear.cuts_nose_leg(kit.pod) and gear.NOSE_LEG_KEY in breakdown
    assert gear.NOSE_LEG_KEY not in kit.items  # the kit's nose leg is in its fuselage
    # Act
    built = as_built_kg(state)
    # Assert: sizing's MTOW, each kit item in place of the model's, and sizing's own nose leg taken out
    swapped = math.fsum(mass - breakdown.get(key, 0.0) for key, mass in kit.items.items())
    assert built == pytest.approx(state.sizing.mtow_kg + swapped - breakdown[gear.NOSE_LEG_KEY], abs=1e-12)


def test_a_pass_sized_on_a_kit_has_no_nose_leg_to_take_out() -> None:
    from types import SimpleNamespace

    from src.tools.as_built.closed_design import as_built_kg
    sizing = SimpleNamespace(mtow_kg=4.0, empty_mass_breakdown={"landing_gear": 0.19, "fuselage": 0.5})
    state = SimpleNamespace(sizing=sizing, next_built=BuiltMass(MappingProxyType({"fuselage": 0.6}), BLUNT, 0.11))
    assert as_built_kg(state) == pytest.approx(4.1)
