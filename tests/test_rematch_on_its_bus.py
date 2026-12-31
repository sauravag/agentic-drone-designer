"""A design the bus closure chose is matched at its own mass on its own bus (rebaseline fixes 2, item (t)).

The 0.75 h light EPP pusher's passes settle on 4S with the Molicel P50B (2.967 kg); the bus closure then closes the
Samsung 50E's voltage class to its own fixed point at 2.942 kg, lighter, and that design is used. The matcher's
own price still prefers the P50B, so re-matching the chosen design over every bus gives the P50B: not a tie broken
by order, and not a second fixed point of the same loop, but the closure's choice between two buses by take-off mass
(`propulsion_loop._Loop.close_on_buses`). Restricted to the chosen design's bus, as the closure matched it, the
re-match repeats its set and cell: the fixed-point property holds on that bus.
"""

import pytest

from src.tools.propulsion.matching import match_propulsion, on_bus
from src.tools.sizing import mission_solver as ms
from src.tools.sizing import propulsion_loop as loop
from tests.test_matched_at_own_mass import STALE_ENDURANCE_H, _converged, epp_requirements

CLOSED_NOTE: str = "were closed to their own take-off mass"


@pytest.fixture(scope="module")
def light_pusher() -> object:
    return _converged(epp_requirements("single_boom_vtail_pusher", endurance_hours=STALE_ENDURANCE_H))


def test_the_closure_chose_another_bus_than_the_passes(light_pusher) -> None:
    record = light_pusher.record
    assert any(CLOSED_NOTE in note and "using the lightest" in note and record.cell_name in note.split("using")[1]
               for note in record.notes)
    anywhere = match_propulsion(ms._match_context(light_pusher.evaluation))  # over every bus
    assert anywhere.cell_name != record.cell_name  # the matcher's own price prefers the passes' cell


def test_on_its_own_bus_the_chosen_design_rematches_its_set(light_pusher) -> None:
    record = light_pusher.record
    again = match_propulsion(on_bus(ms._match_context(light_pusher.evaluation), (record.series, record.cell_name)))
    assert (again.set_key, again.cell_name) == (record.set_key, record.cell_name)
    for found, sized in zip(again.operating_points, record.operating_points):
        assert found.current_a == pytest.approx(sized.current_a, rel=loop.OPERATING_POINT_REL_TOL)
        assert found.electrical_power_w == pytest.approx(sized.electrical_power_w, rel=loop.OPERATING_POINT_REL_TOL)
