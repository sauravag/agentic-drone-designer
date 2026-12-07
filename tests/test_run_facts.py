"""Structured run facts: the recorded reason auto propulsion chose its powertrain (B2)."""

from typing import Any

import pytest

from src.schemas.state import PropulsionChoice, SizingOutput
from src.tools.sizing import mission_solver, topology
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


def _auto(case: Any, **update: Any) -> Any:
    return size_aircraft(case.model_copy(update={"propulsion_type": "auto", **update}))


def test_electric_that_closes_but_is_too_long_records_endurance_as_the_tripped_limit(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 1e6)  # isolate endurance: the long design is also heavy
    long_endurance_h = ELECTRIC_MAX_ENDURANCE_H + 0.5
    s = _auto(G2_ELECTRIC_VTOL, endurance_hours=long_endurance_h)
    c = s.propulsion_choice
    assert c is not None and s.propulsion_type == "series_hybrid"
    assert (c.chosen, c.reason, c.limit_tripped) == ("series_hybrid", "outside_electric_envelope", "endurance")
    electric = size_aircraft(G2_ELECTRIC_VTOL.model_copy(update={"endurance_hours": long_endurance_h}))
    assert c.electric_mtow_kg == pytest.approx(electric.mtow_kg)
    assert c.max_endurance_h == ELECTRIC_MAX_ENDURANCE_H


def test_electric_over_the_mass_limit_records_mtow_as_the_tripped_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 0.1)
    c = _auto(G2_ELECTRIC_VTOL).propulsion_choice
    assert c is not None and (c.reason, c.limit_tripped) == ("outside_electric_envelope", "mtow")


def test_a_hybrid_record_carries_both_electric_limits() -> None:
    c = _auto(G2_ELECTRIC_VTOL, endurance_hours=ELECTRIC_MAX_ENDURANCE_H + 0.5).propulsion_choice
    assert c is not None
    assert (c.max_mtow_kg, c.max_endurance_h) == (ELECTRIC_MAX_MTOW_KG, ELECTRIC_MAX_ENDURANCE_H)


def test_both_limits_tripped_is_recorded_as_both(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 0.1)
    c = _auto(G2_ELECTRIC_VTOL, endurance_hours=ELECTRIC_MAX_ENDURANCE_H + 0.5).propulsion_choice
    assert c is not None and c.limit_tripped == "both"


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
    assert c.limit_tripped is None


def test_a_record_saved_before_the_choice_loads_as_none() -> None:
    dump = size_aircraft(G1_ELECTRIC_FW).model_dump(mode="json")
    dump.pop("propulsion_choice")
    assert SizingOutput.model_validate(dump).propulsion_choice is None
