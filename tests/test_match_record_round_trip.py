"""A sizing record round-trips (fix round 1 of rebaseline fixes 2, review I2).

`PropulsionMatch.matched_draw` is a working figure of the sizing (the draw the set was matched on, which prices a
matched pass's hotel load): it is not saved, so it must not decide whether two records are the same. A record saved
and loaded again, or copied through JSON as the closure's cache copies it, equals the live one.
"""

import pytest

from src.schemas.state import SizingOutput
from src.tools.as_built import closure
from src.tools.sizing.mission_solver import size_aircraft
from src.ui.examples import G1_HAND_LAUNCH
from tests.reference_designs import DESIGN_KNOBS


@pytest.fixture(scope="module")
def g1_hand() -> SizingOutput:
    return size_aircraft(G1_HAND_LAUNCH, DESIGN_KNOBS["g1_hand"])


def test_a_saved_record_loads_equal_to_the_live_one(g1_hand: SizingOutput) -> None:
    assert g1_hand.propulsion_match is not None and g1_hand.propulsion_match.matched_draw is not None
    assert SizingOutput.model_validate_json(g1_hand.model_dump_json()) == g1_hand


def test_the_closure_s_fresh_copy_equals_the_record(g1_hand: SizingOutput) -> None:
    assert closure._fresh(g1_hand) == g1_hand


def test_the_cruise_torque_bound_is_saved_and_reloaded(g1_hand: SizingOutput) -> None:
    """The kit reads the nose's torque bound from the record (`PropulsionMatch.cruise_torque_bound_nm`, kit fix lane
    d6b40cc2): a saved record keeps it and equals the live one, and it takes part in equality."""
    match = g1_hand.propulsion_match
    assert match is not None and match.cruise_torque_bound_nm is not None and match.cruise_torque_bound_nm > 0
    again = SizingOutput.model_validate_json(g1_hand.model_dump_json())
    assert again.propulsion_match.cruise_torque_bound_nm == match.cruise_torque_bound_nm and again == g1_hand
    other = match.model_copy(update={"cruise_torque_bound_nm": 2.0 * match.cruise_torque_bound_nm})
    assert other != match


def test_the_cruise_no_load_rpm_is_saved_and_reloaded(g1_hand: SizingOutput) -> None:
    """The motor's no-load speed (`PropulsionMatch.cruise_no_load_rpm`, kit fix lane c7f6b614: the torque bound runs to
    it, and the kit's gyroscopic moment spins the propeller at it) survives a save and takes part in equality."""
    match = g1_hand.propulsion_match
    assert match is not None and match.cruise_no_load_rpm is not None and match.cruise_no_load_rpm > 0
    again = SizingOutput.model_validate_json(g1_hand.model_dump_json())
    assert again.propulsion_match.cruise_no_load_rpm == match.cruise_no_load_rpm and again == g1_hand
    assert match.model_copy(update={"cruise_no_load_rpm": 2.0 * match.cruise_no_load_rpm}) != match
