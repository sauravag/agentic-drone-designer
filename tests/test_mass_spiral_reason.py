"""A mission no take-off mass carries says why in plain words (rebaseline fixes 2, item (i)).

REQ_FAILED (an electric quadplane, 5 kg payload, 6 h) does not close under the datasheet battery model, even with the
tentative cells and the Li-ion power-cell ceiling at its 5 C top: from its seed the mass the mission adds grows faster
than the mass assumed (about 1.2 kg per kg, the battery alone about 0.8), and its pack is sized by the energy it
delivers, not its current, so the ceiling does not bind. The refusal says so instead of only "MTOW exceeded".
"""

import pytest

from src.schemas.assumptions import DesignAssumptions
from src.tools.sizing.errors import MassSpiralError
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import REQ_FAILED


@pytest.mark.parametrize("c_rate", [4.0, 5.0])
def test_the_li_ion_quadplane_spiral_names_its_cause(c_rate: float) -> None:
    assumptions = DesignAssumptions(liion_power_cell_max_c_rate=c_rate, allow_tentative_or_unconfirmed_cells=1.0)
    with pytest.raises(MassSpiralError) as refused:
        size_aircraft(REQ_FAILED, None, assumptions)
    text = str(refused.value)
    assert text.startswith("electric quadplane_vtol mass spiral: MTOW exceeded")
    assert "no take-off mass carries this mission" in text
    assert "the battery is sized by the energy it delivers" in text  # the current ceiling does not bind
    assert "kg of battery" in text and "kg empty" in text and "kg payload" in text
