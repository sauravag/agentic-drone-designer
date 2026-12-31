"""Structured run facts: the recorded reason auto propulsion chose its powertrain (B2)."""

from typing import Any

import pytest

from src.agent import critic, nodes
from src.schemas.state import PropulsionChoice, SizingOutput
from src.tools.sizing import mission_solver, topology
from src.tools.sizing.mission_solver import SizingDivergenceError, size_aircraft
from src.tools.sizing.topology import ELECTRIC_MAX_ENDURANCE_H, ELECTRIC_MAX_MTOW_KG
from src.schemas.state import NO_KIT_PREFIX
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE
from src.tools.aero_cad.cad_packer import CADPackingError
from src.tools.database.matcher import ComponentNotFoundError
from src.tools.electrical.ampacity import WiringError
from src.tools.electrical.avionics_set import PowerModuleError
from src.tools.electrical.links import LinkError
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.propulsion.match_types import NeitherPowertrainMatchError, PropulsionMatchError
from src.tools.sizing.errors import BeyondGroup3Error, MassSpiralError, NeitherPowertrainError
from src.tools.sizing.topology import GROUP3_UPPER_KG, GroupClassificationError
from tests.agent_fakes import agent_context, seeded_catalog
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL
from tests.as_built_fixtures import agreement_gate, cad, kit_sizing, sized_on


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
    assert c.max_endurance_h == ELECTRIC_MAX_ENDURANCE_H and c.max_mtow_kg == 1e6


def test_electric_over_the_mass_limit_records_mtow_as_the_tripped_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 0.1)
    c = _auto(G2_ELECTRIC_VTOL).propulsion_choice
    assert c is not None and (c.reason, c.limit_tripped) == ("outside_electric_envelope", "mtow")
    assert c.max_mtow_kg == 0.1  # the record holds the limit the decision used (one binding)


def test_a_hybrid_record_carries_both_electric_limits() -> None:
    c = _auto(G2_ELECTRIC_VTOL, endurance_hours=ELECTRIC_MAX_ENDURANCE_H + 0.5).propulsion_choice
    assert c is not None
    assert (c.max_mtow_kg, c.max_endurance_h) == (ELECTRIC_MAX_MTOW_KG, ELECTRIC_MAX_ENDURANCE_H)


def test_both_limits_tripped_is_recorded_as_both(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 0.1)
    c = _auto(G2_ELECTRIC_VTOL, endurance_hours=ELECTRIC_MAX_ENDURANCE_H + 0.5).propulsion_choice
    assert c is not None and c.limit_tripped == "both" and c.max_mtow_kg == 0.1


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
    (IncompleteAvionicsError("x"), "avionics_wiring"), (MassSpiralError("x"), "mass_spiral"),
    (SizingDivergenceError("x"), "other"),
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
    gate = agreement_gate(sized_on(4.278, CYCLE_RESOLVED_KIT_SOURCE), cad(as_built=4.144))
    assert gate.passed and gate.warned


def test_a_plain_kit_gate_inside_tolerance_is_not_warned() -> None:
    gate = agreement_gate(kit_sizing(10.0), cad(as_built=10.0))
    assert gate.passed and not gate.warned


def test_an_undelivered_kit_gate_is_flagged_warned() -> None:
    shell = cad(as_built=10.6, kit_warning=f"{NO_KIT_PREFIX}plate bolt e/d")
    gate = agreement_gate(kit_sizing(10.0), shell)
    assert gate.passed and gate.warned and not gate.gated


def test_a_runaway_mass_search_raises_the_typed_mass_spiral(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: PLC0415

    # the error names what the mass went into since the sizing fix lane (spiral_reason): the stub carries those parts
    storage = SimpleNamespace(battery_mass_kg=1.0, fuel_mass_kg=0.5, draw=None)
    runaway = SimpleNamespace(mtow_out=float("inf"), storage=storage, empty_breakdown={"wing": 1.0})
    monkeypatch.setattr(mission_solver, "_evaluate", lambda mtow, design: runaway)
    design = SimpleNamespace(propulsion="series_hybrid", airframe="fixed_wing", match=None, assumptions=DEFAULT_ASSUMPTIONS,
                             req=SimpleNamespace(payload_mass_kg=1.0, pack_chemistry="li_ion"))
    with pytest.raises(MassSpiralError):
        mission_solver._checked_eval(1.0, design)  # type: ignore[arg-type]


def test_a_plain_neither_powertrain_error_gets_its_kind_from_a_real_closure(monkeypatch: pytest.MonkeyPatch,
                                                                            tmp_path: Any) -> None:
    def hybrid_fails(*args: Any, **kwargs: Any) -> Any:
        raise SizingDivergenceError("hybrid cannot close")

    real = mission_solver._size_powertrain

    def electric_closes_hybrid_fails(req: Any, airframe: Any, propulsion: str, *rest: Any) -> Any:
        return real(req, airframe, propulsion, *rest) if propulsion == "electric" else hybrid_fails()

    monkeypatch.setattr(topology, "ELECTRIC_MAX_MTOW_KG", 0.1)  # electric closes but is outside the envelope
    monkeypatch.setattr(mission_solver, "_size_powertrain", electric_closes_hybrid_fails)
    with pytest.raises(NeitherPowertrainError) as caught:
        size_aircraft(G1_ELECTRIC_FW.model_copy(update={"propulsion_type": "auto"}))
    assert nodes.failure_kind_of(caught.value) == "neither_powertrain"
    assert not isinstance(caught.value, PropulsionMatchError)


def test_every_avionics_error_is_a_design_error() -> None:
    from src import pipeline

    assert all(issubclass(kind, pipeline.DESIGN_ERRORS) for kind in nodes.AVIONICS_ERRORS)


def test_the_pipeline_gate_carries_its_stage_into_the_gate_dicts() -> None:
    (gate,) = critic.gates_as_dicts([critic.pipeline_gate("aero_cad", "boom", "other")])
    assert gate["stage"] == "aero_cad"


def test_a_genset_booking_mismatch_is_a_cots_stage_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Final review M2: a BOM genset that is not the one sizing booked (L-17; a catalogue other than the one sizing
    used) is a design error the critic sees as the cots stage's failure, not an uncaught crash of the run."""
    from src.tools.database.errors import GensetBookingMismatchError

    message = "the BOM's genset EFI genset 4 kW 6S (7.000 kg) is not the 3.260 kg sizing booked"

    def mismatch(*_args: Any, **_kwargs: Any) -> Any:
        raise GensetBookingMismatchError(message)

    monkeypatch.setattr(nodes, "select_bom", mismatch)
    monkeypatch.setattr(nodes, "component_needs", lambda *_args: None)
    state = {"requirements": G1_ELECTRIC_FW, "sizing_results": object(), "out_dir": str(tmp_path)}
    update = nodes.match_cots(state, agent_context(tmp_path, tmp_path / "c.db", None))  # type: ignore[arg-type]
    assert update["stage_error"] == {"stage": "cots", "message": message, "failure_kind": "other"}
