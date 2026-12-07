"""Structured run facts: the recorded reason auto propulsion chose its powertrain (B2)."""

from typing import Any

import pytest

from src.schemas.state import PropulsionChoice, SizingOutput
from src.tools.sizing import mission_solver
from src.tools.sizing.mission_solver import SizingDivergenceError, size_aircraft
from src.tools.sizing.topology import ELECTRIC_MAX_ENDURANCE_H, ELECTRIC_MAX_MTOW_KG
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL


def test_auto_that_keeps_electric_records_the_choice_without_a_reason() -> None:
    s = size_aircraft(G1_ELECTRIC_FW)  # propulsion "auto"
    assert s.propulsion_choice == PropulsionChoice(chosen="electric", electric_mtow_kg=s.mtow_kg,
                                                   max_mtow_kg=ELECTRIC_MAX_MTOW_KG,
                                                   max_endurance_h=ELECTRIC_MAX_ENDURANCE_H)


def test_a_fixed_propulsion_records_no_choice() -> None:
    assert size_aircraft(G2_ELECTRIC_VTOL).propulsion_choice is None  # propulsion "electric"


def test_electric_outside_the_envelope_records_its_mtow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mission_solver, "select_propulsion", lambda req, mtow: "series_hybrid")
    s = size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto"}))
    c = s.propulsion_choice
    assert c is not None
    assert (s.propulsion_type, c.chosen, c.reason) == ("series_hybrid", "series_hybrid", "outside_electric_envelope")
    assert c.electric_mtow_kg is not None and c.electric_mtow_kg > 0


def test_electric_that_diverges_records_did_not_close(monkeypatch: pytest.MonkeyPatch) -> None:
    real = mission_solver._size_powertrain

    def electric_fails(req: Any, airframe: Any, propulsion: Any, *a: Any, **k: Any) -> Any:
        if propulsion == "electric":
            raise SizingDivergenceError("mass spiral")
        return real(req, airframe, propulsion, *a, **k)

    monkeypatch.setattr(mission_solver, "_size_powertrain", electric_fails)
    c = size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto"})).propulsion_choice
    assert c is not None
    assert (c.chosen, c.reason, c.electric_mtow_kg) == ("series_hybrid", "electric_did_not_close", None)


def test_a_record_saved_before_the_choice_loads_as_none() -> None:
    dump = size_aircraft(G1_ELECTRIC_FW).model_dump(mode="json")
    dump.pop("propulsion_choice")
    assert SizingOutput.model_validate(dump).propulsion_choice is None
