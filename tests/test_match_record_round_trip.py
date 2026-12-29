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
