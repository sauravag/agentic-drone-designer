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
    assert "found no take-off mass that carries this mission" in text
    assert "the battery is sized by the energy it delivers" in text  # the current ceiling does not bind
    assert "kg of battery" in text and "kg empty" in text and "kg payload" in text


def test_the_sentence_s_figures_are_the_evaluation_s(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review M1-M3: the figures named are the refused evaluation's own, its parts (fuel among them) add up to what the
    mission needs, and the sentence states what was observed (no slope it did not measure)."""
    from src.tools.sizing import mission_solver as ms
    seen: list = []
    real = ms._evaluate

    def spy(mtow: float, design: object) -> object:
        ev = real(mtow, design)
        seen.append((mtow, ev))
        return ev
    monkeypatch.setattr(ms, "_evaluate", spy)
    with pytest.raises(MassSpiralError) as refused:
        size_aircraft(REQ_FAILED, None, DesignAssumptions(liion_power_cell_max_c_rate=5.0,
                                                          allow_tentative_or_unconfirmed_cells=1.0))
    mtow, ev = seen[-1]
    parts = (ev.storage.battery_mass_kg, ev.storage.fuel_mass_kg, sum(ev.empty_breakdown.values()),
             REQ_FAILED.payload_mass_kg)
    assert sum(parts) == pytest.approx(ev.mtow_out)
    text = str(refused.value)
    assert f"At an assumed {mtow:.0f} kg the mission needs {ev.mtow_out:.0f} kg" in text
    fuel = f"{parts[1]:.0f} kg of fuel, " if parts[1] > 0.0 else ""  # a hybrid's fuel is named; none here
    assert f"({parts[0]:.0f} kg of battery, {fuel}{parts[2]:.0f} kg empty, {parts[3]:g} kg payload)" in text
    assert "grows faster" not in text  # one evaluation shows no slope


def test_a_hybrid_s_parts_name_its_fuel_and_add_up() -> None:
    """Review round 2 N6: the fuel branch. A hybrid's refused evaluation names its fuel among the parts, and the parts
    add up to what the mission needs; no battery-bound clause (a hybrid's buffer pack is not the cause)."""
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
    from src.tools.sizing.spiral_reason import spiral_reason
    parts = (12.0, 30.0, 140.0, 8.0)  # battery, fuel, empty, payload
    text = spiral_reason(150.0, sum(parts), parts, None, None, "lipo", DEFAULT_ASSUMPTIONS)
    assert text.startswith(f". At an assumed 150 kg the mission needs {sum(parts):.0f} kg (12 kg of battery, 30 kg of "
                           "fuel, 140 kg empty, 8 kg payload)")
    assert "found no take-off mass that carries this mission" in text and "battery is sized" not in text
