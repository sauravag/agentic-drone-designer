"""Structured run facts: the recorded reason auto propulsion chose its powertrain (B2)."""

from typing import Any

import pytest

from src.agent import critic, nodes
from src.schemas.state import PropulsionChoice, SizingOutput
from src.tools.sizing import mission_solver, topology
from src.tools.sizing.mission_solver import SizingDivergenceError, size_aircraft
from src.tools.sizing.topology import ELECTRIC_MAX_ENDURANCE_H, ELECTRIC_MAX_MTOW_KG
from src.tools.aero_cad.cad_packer import CADPackingError
from src.tools.database.matcher import ComponentNotFoundError
from src.tools.electrical.ampacity import WiringError
from src.tools.electrical.avionics_set import PowerModuleError
from src.tools.electrical.links import LinkError
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.propulsion.match_types import NeitherPowertrainMatchError, PropulsionMatchError
from src.tools.sizing.errors import BeyondGroup3Error, NeitherPowertrainError
from src.tools.sizing.topology import GROUP3_UPPER_KG, GroupClassificationError
from tests.agent_fakes import agent_context, seeded_catalog
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL
from tests.test_as_built_gate import CYCLE_RESOLVED_KIT_SOURCE, cad, kit_sizing
from tests.test_as_built_gate import agreement_gate as built_agreement_gate
from tests.test_as_built_gate import _sizing as built_sizing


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


@pytest.mark.parametrize("exc, kind", [
    (NeitherPowertrainMatchError("x"), "neither_powertrain"), (NeitherPowertrainError("x"), "neither_powertrain"),
    (BeyondGroup3Error("x"), "beyond_group3"), (GroupClassificationError("x"), "beyond_group3"),
    (PropulsionMatchError("x"), "no_propulsion_match"), (WiringError("x"), "avionics_wiring"),
    (LinkError("x"), "avionics_wiring"), (PowerModuleError("x"), "avionics_wiring"),
    (IncompleteAvionicsError("x"), "avionics_wiring"), (SizingDivergenceError("x"), "mass_spiral"),
    (ComponentNotFoundError("x"), "other"), (CADPackingError("x"), "other")])
def test_failure_kind_comes_from_the_exception_type(exc: Exception, kind: str) -> None:
    assert nodes.failure_kind_of(exc) == kind


def test_beyond_group3_is_typed() -> None:
    with pytest.raises(BeyondGroup3Error):
        mission_solver._group(GROUP3_UPPER_KG + 1.0)


def test_a_non_physical_mass_stays_a_mass_spiral() -> None:
    with pytest.raises(SizingDivergenceError) as caught:
        mission_solver._group(-1.0)
    assert not isinstance(caught.value, BeyondGroup3Error)


def test_neither_powertrain_is_typed_and_keeps_the_propulsion_stage(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Any) -> None:
    from src.tools.propulsion import matching

    real_rows = matching.catalog_rows  # the catalogue trim of test_auto_propulsion_matching_failure_reaches_...
    monkeypatch.setattr(matching, "catalog_rows", lambda table: [
        row for row in real_rows(table) if table != "propellers" or row.application == "vtol"])
    db = seeded_catalog(tmp_path / "db")
    update = nodes.run_sizing({"requirements": G1_ELECTRIC_FW, "out_dir": str(tmp_path)},  # type: ignore[arg-type]
                              agent_context(tmp_path, db, None))
    assert update["stage_error"]["stage"] == critic.PROPULSION_STAGE
    assert update["stage_error"]["failure_kind"] == "neither_powertrain"


def test_the_pipeline_gate_carries_the_kind_into_the_gate_dicts() -> None:
    (gate,) = critic.gates_as_dicts([critic.pipeline_gate("sizing", "spiral", "mass_spiral")])
    assert gate["failure_kind"] == "mass_spiral" and gate["warned"] is False


def test_a_cycle_resolved_gap_is_flagged_warned() -> None:
    gate = built_agreement_gate(built_sizing(4.278, CYCLE_RESOLVED_KIT_SOURCE), cad(as_built=4.144))
    assert gate.passed and gate.warned


def test_a_plain_kit_gate_inside_tolerance_is_not_warned() -> None:
    gate = built_agreement_gate(kit_sizing(10.0), cad(as_built=10.0))
    assert gate.passed and not gate.warned
