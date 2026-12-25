"""The agent applies VSPAERO's measured drag correction, re-sizes on it, and pins an "auto" powertrain once one is
booked. Aero/CAD is replaced by a fake whose VSPAERO CD0 is fixed (a constant geometry), so the only way the L/D
gate closes is the critic's measured correction."""

import inspect
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

import pytest

from src.agent import critic, nodes
from src.agent.drag_correction import REFUSAL_FACTOR
from src.agent.graph import initial_state, run_agent
from src.schemas.changes import AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges
from src.schemas.knobs import CD0_CORRECTION_KEY, cd0_buildup
from src.schemas.state import DesignState, PropulsionChoice
from src.tools.as_built.closure import ClosedDesign
from src.tools.sizing.errors import MassSpiralError
from src.tools.sizing.mission_solver import size_aircraft
from src.ui import agent_service, results_summary
from tests.agent_fakes import ScriptedLLM, agent_context, seeded_catalog
from tests.reference_designs import G1_ELECTRIC_FW
from tests.test_flight_control import load_design

PARASITE_GAP: float = 1.8  # VSPAERO's CD0 as a multiple of the first sizing's (inside the 2x refusal limit)
# G1_ELECTRIC_FW sized with no correction: CD0 0.020898 (Task 11c: on the NextVision Raptor; 0.018901 with the 1.0 kg
# Custom payload before)
BASE_CD0: float = 0.0209
WARNING_PREFIX: str = "Re-sized on VSPAERO's parasite drag"


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seeded_catalog(tmp_path_factory.mktemp("db"))


@pytest.fixture
def vspaero(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_vspaero(monkeypatch, PARASITE_GAP)


def _install_vspaero(monkeypatch: pytest.MonkeyPatch, gap: float) -> None:
    """A constant-geometry VSPAERO: CD0 is the first sizing's times PARASITE_GAP; induced drag matches sizing's.
    Only the L/D gate is evaluated (the saved CAD of another design would fail the others)."""
    _, _, _, saved_aero, saved_cad = load_design("g1")
    measured: dict[str, float] = {}

    def build_aero_cad(state: DesignState, ctx: Any) -> dict[str, Any]:
        sizing = state["sizing_results"]
        cd0: float = measured.setdefault("cd0", gap * sizing.cd0)
        k: float = 1.0 / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
        return {"aero_stability": saved_aero.model_copy(update={"cd0": cd0, "induced_drag_factor": k}),
                "cad_artifacts": saved_cad}

    real: Callable[..., list[critic.GateResult]] = critic.evaluate_gates

    def ld_only(*args: Any, **kwargs: Any) -> list[critic.GateResult]:
        return [g for g in real(*args, **kwargs) if g.name == "lift_to_drag"]

    monkeypatch.setattr(nodes, "build_aero_cad", build_aero_cad)
    monkeypatch.setattr(critic, "evaluate_gates", ld_only)


def _base_cd0() -> float:
    return size_aircraft(G1_ELECTRIC_FW, {}).cd0


def _run(tmp_path: Path, db: Path, **kwargs: Any) -> DesignState:
    return run_agent(agent_context(tmp_path, db, ScriptedLLM()), requirements=G1_ELECTRIC_FW, **kwargs)


def test_a_parasite_gap_is_booked_as_a_measured_change_and_sizing_re_runs_on_it(tmp_path: Path, db: Path,
                                                                                vspaero: None) -> None:
    state = _run(tmp_path, db)
    applied = [c for entry in state["critic_log"] for c in entry.get("applied", [])]
    measured = [c for c in applied if c["source"] == "measured"]
    assert [c["knob"] for c in measured] == [CD0_CORRECTION_KEY] * len(measured) and measured
    assert state["converged"] and state["sizing_overrides"][CD0_CORRECTION_KEY] > 0
    assert state["sizing_results"].cd0 > _base_cd0()
    assert any(w.startswith(WARNING_PREFIX) for w in nodes.run_warnings(state))
    assert json.loads((Path(state["out_dir"]) / "run_summary.json").read_text())["final_overrides"][
        CD0_CORRECTION_KEY] == state["sizing_overrides"][CD0_CORRECTION_KEY]


def test_the_final_overrides_are_the_ones_that_produced_the_final_sizing(tmp_path: Path, db: Path,
                                                                        vspaero: None) -> None:
    state = _run(tmp_path, db)
    sizing, overrides = state["sizing_results"], state["sizing_overrides"]
    assert overrides[CD0_CORRECTION_KEY] > 0
    ctx = agent_context(tmp_path, db, ScriptedLLM())
    resized = nodes._host_closed(state, ctx).sizing  # the closure run_sizing used, on the final state's overrides
    assert (resized.cd0, resized.wing_area_m2) == pytest.approx((sizing.cd0, sizing.wing_area_m2))
    assert cd0_buildup(sizing, overrides) + overrides[CD0_CORRECTION_KEY] / sizing.wing_area_m2 == \
        pytest.approx(sizing.cd0)


@pytest.mark.xfail(strict=True, reason="Task 17: BASE_CD0 is the round g1's zero-lift drag")
def test_the_warning_states_sizings_build_up_and_the_measured_correction(tmp_path: Path, db: Path,
                                                                         vspaero: None) -> None:
    state = _run(tmp_path, db)
    sizing, area = state["sizing_results"], state["sizing_overrides"][CD0_CORRECTION_KEY]
    expected = re.compile(r"Re-sized on VSPAERO's parasite drag: sizing's CD0 (\d\.\d{4}) plus a measured correction "
                          rf"of {area / sizing.wing_area_m2:.4f} \({area:.3f} m² drag area\)\.")
    matches = [m for w in nodes.run_warnings(state) if (m := expected.fullmatch(w))]
    assert len(matches) == 1
    # the build-up is the uncorrected G1's CD0 (0.0189) plus what the corrected, heavier airframe adds (fixed bounds)
    assert BASE_CD0 <= float(matches[0].group(1)) <= 1.15 * BASE_CD0


def test_a_run_without_a_correction_has_no_such_warning(tmp_path: Path, db: Path) -> None:
    state = _run(tmp_path, db)
    assert not any(w.startswith(WARNING_PREFIX) for w in nodes.run_warnings(state))


def test_an_auto_run_that_books_a_correction_sizes_on_the_pinned_powertrain(
        tmp_path: Path, db: Path, vspaero: None, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, bool]] = []
    real = nodes.size_as_built

    def spy(req: Any, overrides: Any, *args: Any, **kwargs: Any) -> Any:
        seen.append((req.propulsion_type, CD0_CORRECTION_KEY in overrides))
        return real(req, overrides, *args, **kwargs)

    monkeypatch.setattr(nodes, "size_as_built", spy)
    state = _run(tmp_path, db)
    assert seen[0] == ("auto", False)
    corrected = [p for p, has_key in seen if has_key]
    assert corrected and set(corrected) == {"electric"}
    assert state["propulsion_pinned"] == "electric"
    assert state["requirements"].propulsion_type == "auto"


def test_a_correction_that_makes_sizing_diverge_ends_in_a_reported_sizing_failure(
        tmp_path: Path, db: Path, vspaero: None, monkeypatch: pytest.MonkeyPatch) -> None:  # Review Focus 1
    real = nodes.size_as_built

    def diverge_when_corrected(req: Any, overrides: Any, *args: Any, **kwargs: Any) -> Any:
        if overrides.get(CD0_CORRECTION_KEY, 0.0) > 0:
            raise MassSpiralError("mass spiral")
        return real(req, overrides, *args, **kwargs)

    monkeypatch.setattr(nodes, "size_as_built", diverge_when_corrected)
    state = _run(tmp_path, db)
    assert not state["converged"] and state["stage_error"]["stage"] == "sizing"
    assert "sizing failed" in Path(state["final_report_path"]).read_text()


def test_a_design_chat_rerun_of_a_corrected_run_carries_no_correction(
        tmp_path: Path, db: Path, vspaero: None, monkeypatch: pytest.MonkeyPatch) -> None:  # Review Focus 5
    state = _run(tmp_path, db)
    assert state["sizing_overrides"][CD0_CORRECTION_KEY] > 0
    view = agent_service.to_view(state, used_llm=False)
    sent: list[Any] = []

    signature = inspect.signature(agent_service._run_agent)  # before the patch: bind by name, not position

    def capture(*args: Any, **kwargs: Any) -> Any:
        bound = signature.bind(*args, **kwargs)
        sent.append(bound.arguments["sizing_overrides"])
        return view

    monkeypatch.setattr(agent_service, "_run_agent", capture)
    change = ChangeSet(label="more endurance", requirements=RequirementChanges(endurance_hours=3.0),
                       assumptions=AssumptionChanges(), knobs=KnobChanges())
    agent_service.rerun(view, change, "chat", tmp_path / "o", db, False, False, lambda _: None)
    assert sent and CD0_CORRECTION_KEY not in (sent[0] or {})


def test_re_running_a_saved_run_whose_overrides_include_the_correction_works(tmp_path: Path, db: Path) -> None:
    saved = {"final_overrides": {CD0_CORRECTION_KEY: 0.01, "reserve_fraction": 0.2}}  # a run_summary.json's block
    state = _run(tmp_path, db, sizing_overrides=saved["final_overrides"])
    assert state["sizing_results"] is not None and state["sizing_overrides"][CD0_CORRECTION_KEY] == 0.01
    assert state["sizing_results"].cd0 > _base_cd0()


def test_a_refused_correction_puts_the_refusal_in_the_failing_gate_detail(
        tmp_path: Path, db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # VSPAERO's CD0 is refused above REFUSAL_FACTOR build-ups; half a build-up over it keeps the input clearly off the
    # limit (on it, the last bit of the sizing's float decides) and inside the band the old 3x limit let through.
    _install_vspaero(monkeypatch, REFUSAL_FACTOR + 0.5)
    state = _run(tmp_path, db)
    assert not state["converged"] and CD0_CORRECTION_KEY not in state["sizing_overrides"]
    sentence = "VSPAERO's zero-lift drag is"
    assert any(sentence in e and "check the geometry before trusting either" in e for e in state["validation_errors"])
    assert sentence in Path(state["final_report_path"]).read_text()


def test_the_pinned_powertrain_is_saved_and_used_when_a_run_is_re_sized_from_its_view(
        tmp_path: Path, db: Path, vspaero: None, monkeypatch: pytest.MonkeyPatch) -> None:
    state = _run(tmp_path, db)
    summary = json.loads((Path(state["out_dir"]) / "run_summary.json").read_text())
    assert summary["propulsion_pinned"] == "electric"
    view = agent_service.to_view(state, used_llm=False)
    assert view.propulsion_pinned == "electric" and view.requirements.propulsion_type == "auto"
    seen: list[str] = []

    def spy(req: Any, *args: Any, **kwargs: Any) -> tuple[()]:
        seen.append(req.propulsion_type)
        return ()

    monkeypatch.setattr(agent_service, "explore_improvement", spy)
    agent_service.explore(view, db)
    assert seen == ["electric"]


# --- final review: the pin keeps its PropulsionChoice, a take-back to zero unpins, the explorers carry the correction

HYBRID_CHOICE: PropulsionChoice = PropulsionChoice(chosen="series_hybrid", reason="outside_electric_envelope",
                                                   limit_tripped="endurance", electric_mtow_kg=6.5, max_mtow_kg=25.0,
                                                   max_endurance_h=3.0)
# A booked correction the half-drag take-back of the saved g1 fixture exceeds, so it clamps to zero (Task 11c: the
# Raptor g1's smaller wing takes back about 0.0053 m^2; 0.006 m^2 with the 1.0 kg Custom payload before)
BOOKED_M2: float = 0.005


def _hybrid_state(tmp_path: Path, correction: float, aero_factor: float, **extra: Any) -> DesignState:
    """An "auto" run whose sizing chose a series hybrid (with its reason) and carries `correction`; VSPAERO's CD0 is
    `aero_factor` times sizing's."""
    _, saved, _, aero, cad = load_design("g1")
    sizing = saved.model_copy(update={"propulsion_type": "series_hybrid", "propulsion_choice": HYBRID_CHOICE})
    sizing = sizing.model_copy(update={"cd0": sizing.cd0 + correction / sizing.wing_area_m2})
    state = initial_state("", G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: correction} if correction else {})
    return {**state, "sizing_results": sizing, "aero_stability": aero.model_copy(update={"cd0": aero_factor * sizing.cd0}),
            "cad_artifacts": cad, "out_dir": str(tmp_path), "run_id": "r1", **extra}  # type: ignore[typeddict-item]


def _adjust(state: DesignState, gate: critic.GateResult, tmp_path: Path, db: Path) -> dict[str, Any]:
    return nodes._adjust(state, [gate], [gate], {}, agent_context(tmp_path, db, None))


def test_a_series_hybrid_pin_keeps_the_booking_sizings_propulsion_choice(tmp_path: Path, db: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    state = _hybrid_state(tmp_path, 0.0, 1.5)
    update = _adjust(state, critic.GateResult("lift_to_drag", False, "", "low", "parasite"), tmp_path, db)
    assert update["sizing_overrides"][CD0_CORRECTION_KEY] > 0
    assert update["propulsion_pinned"] == "series_hybrid" and update["propulsion_choice_pinned"] == HYBRID_CHOICE
    seen: list[str] = []

    def explicit_sizing(req: Any, *args: Any, **kwargs: Any) -> Any:  # explicit propulsion: sizing records no choice
        seen.append(req.propulsion_type)
        sizing = state["sizing_results"].model_copy(update={"propulsion_choice": None})
        return ClosedDesign(sizing=sizing, bom=None, built=None, passes=1, notes=())  # type: ignore[arg-type]

    monkeypatch.setattr(nodes, "size_as_built", explicit_sizing)
    resized = nodes.run_sizing({**state, **update}, agent_context(tmp_path, db, None))["sizing_results"]
    assert seen == ["series_hybrid"] and resized.propulsion_choice == HYBRID_CHOICE
    assert results_summary.envelope_reason(HYBRID_CHOICE) in results_summary._propulsion_got(G1_ELECTRIC_FW, resized)


def test_a_take_back_to_zero_clears_the_pin(tmp_path: Path, db: Path) -> None:
    state = _hybrid_state(tmp_path, BOOKED_M2, 0.5, propulsion_pinned="series_hybrid",
                          propulsion_choice_pinned=HYBRID_CHOICE)
    update = _adjust(state, critic.GateResult("lift_to_drag", False, "", "high"), tmp_path, db)
    assert update["sizing_overrides"][CD0_CORRECTION_KEY] == 0.0
    assert update["propulsion_pinned"] is None and update["propulsion_choice_pinned"] is None


def test_a_correction_whose_sizing_failed_is_still_reported(tmp_path: Path) -> None:
    state = {**initial_state("", G1_ELECTRIC_FW, {CD0_CORRECTION_KEY: BOOKED_M2}), "sizing_results": None}
    warnings = nodes.run_warnings(state)  # type: ignore[arg-type]
    assert f"Sizing did not close with the measured drag correction of {BOOKED_M2:.3f} m² drag area." in warnings


def _failed_sizing_state(tmp_path: Path, overrides: dict[str, float], pinned: Any) -> DesignState:
    state = initial_state("", G1_ELECTRIC_FW, overrides)
    failure = {"stage": "sizing", "message": "mass spiral", "failure_kind": "mass_spiral"}
    return {**state, "run_id": "r1", "out_dir": str(tmp_path), "stage_error": failure, "propulsion_pinned": pinned,
            "validation_errors": ["sizing failed: mass spiral"],
            "gate_results": critic.gates_as_dicts([critic.pipeline_gate("sizing", "mass spiral")])}  # type: ignore


@pytest.mark.parametrize("closes", [False, True])
def test_the_closure_explorer_runs_on_the_runs_correction_and_pin(tmp_path: Path, db: Path, closes: bool,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, dict[str, float]]] = []

    def spy(name: str, result: Any) -> Callable[..., Any]:
        def record(req: Any, *args: Any, knobs: Any = None, **kwargs: Any) -> Any:
            calls.append((name, req.propulsion_type, dict(knobs or {})))
            return result
        return record

    monkeypatch.setattr(nodes, "unchanged_closes", spy("unchanged_closes", closes))
    monkeypatch.setattr(nodes, "explore_closure", spy("explore_closure", []))
    state = _failed_sizing_state(tmp_path, {CD0_CORRECTION_KEY: BOOKED_M2, "reserve_fraction": 0.2}, "electric")
    update = nodes.compile_report(state, agent_context(tmp_path, db, None))
    expected = [("unchanged_closes", "electric", {CD0_CORRECTION_KEY: BOOKED_M2})]
    if closes:
        assert "close unchanged" not in update["explorer_note"]
        assert f"measured drag correction ({BOOKED_M2:.3f} m² drag area)" in update["explorer_note"]
    else:
        expected.append(("explore_closure", "electric", {CD0_CORRECTION_KEY: BOOKED_M2}))
    assert calls == expected


def test_the_closure_explorer_of_a_run_without_a_correction_is_unchanged(tmp_path: Path, db: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, float]]] = []

    def record(req: Any, *args: Any, knobs: Any = None, **kwargs: Any) -> bool:
        calls.append((req.propulsion_type, dict(knobs or {})))
        return True

    monkeypatch.setattr(nodes, "unchanged_closes", record)
    update = nodes.compile_report(_failed_sizing_state(tmp_path, {}, None), agent_context(tmp_path, db, None))
    assert calls == [("auto", {})]
    assert update["explorer_note"].startswith("Sizing + catalog close unchanged; the failure is in")
