import math
from pathlib import Path
from types import SimpleNamespace
from typing import Final

import pytest

from src.agent.critic import PROPULSION_STAGE, RESERVE_MIN
from src.agent.evaluator import evaluate
from src.agent.explorer import (CRUISE_MAX_MS, CRUISE_MIN_MS, MAX_KIT_CLOSURE_TRIES, MODEL_ESTIMATE_BASIS_NOTE,
                                OUT_OF_RANGE_REASON,
                                TIME_BUDGET_REASON, explore_closure,
                                explore_improvement, explorer_mode, unchanged_closes, unchanged_closes_note)
from src.agent.graph import initial_state
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.changes import apply_changes
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import OperationalRequirements
from tests.reference_designs import G1_ELECTRIC_FW, G3_HYBRID_VTOL, REQ_FAILED


# Correctness tests search without a clock (the production CLOSURE_BUDGET_S is wall time: a slow or loaded
# machine would cut the search short); the budget itself is tested with a zero budget.
NO_BUDGET: Final[float] = math.inf
S = DEFAULT_FABRICATION  # the run's kit settings every explorer call is given (K-73)


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from src.tools.database.seed_data import seed_database

    path = tmp_path_factory.mktemp("db") / "catalog.db"
    seed_database(path)
    return path


@pytest.fixture(scope="module")
def closure_options(db: Path) -> list:
    return explore_closure(REQ_FAILED, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)


def test_closure_options_for_the_failed_run(db: Path, closure_options: list) -> None:
    options = closure_options
    by_lever = {o.lever: o for o in options}
    assert by_lever["propulsion"].closes
    # Measured (brief expected endurance to close): the 2 x 100 km transit at 30 m/s alone spirals the electric
    # quadplane, so even the 0.5 h endurance bound does not close; the option says so instead.
    endurance = by_lever["endurance"]
    assert not endurance.closes and OUT_OF_RANGE_REASON in endurance.result.reason
    assert endurance.change.requirements.endurance_hours == 0.5
    battery = by_lever["liion_specific_energy"]
    assert (not battery.closes) or battery.change.assumptions.liion_specific_energy_wh_kg > 350  # top of range only
    closing = [o for o in options if o.closes]
    assert closing == sorted(closing, key=lambda o: o.relative_change)
    for o in closing:  # every option re-validates and re-evaluates as closing
        req, a, knobs = apply_changes(REQ_FAILED, DEFAULT_ASSUMPTIONS, o.change)
        assert evaluate(req, a, knobs, db).closes


def test_closing_options_come_first_and_runway_lever_sets_both_fields(closure_options: list) -> None:
    flags = [o.closes for o in closure_options]
    assert flags == sorted(flags, reverse=True)
    runway = {o.lever: o for o in closure_options}["runway"].change.requirements
    assert runway.runway_available is True and runway.airframe_topology == "fixed_wing"


def test_hybrid_option_carries_the_reserve_it_was_checked_with(closure_options: list) -> None:  # spec 6.2
    propulsion = {o.lever: o for o in closure_options}["propulsion"]
    assert propulsion.change.requirements.propulsion_type == "series_hybrid"
    assert propulsion.change.assumptions.fuel_reserve_fraction == RESERVE_MIN
    assert propulsion.change.label.startswith("Propulsion")


def test_options_serialise_to_json(closure_options: list) -> None:
    payload = closure_options[0].to_json()
    assert {"lever", "change", "result", "relative_change", "closes", "mtow_saved_kg", "group_drop"} <= payload.keys()
    assert payload["result"]["closes"] == closure_options[0].closes


def test_time_budget_marks_unevaluated_levers(db: Path) -> None:
    options = explore_closure(REQ_FAILED, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=0.0)
    assert options and all(not o.closes and o.result.reason == TIME_BUDGET_REASON for o in options)


def test_a_reference_that_fails_once_kit_closed_still_gets_options(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Ruling K-69: G1 closes on the model estimate; here its kit closure is made to fail, so the explorer must not
    # report "no options needed" for a design that fails as built. K-72: its levers are then searched on the kit
    # closure (the real closure is tested in tests/test_explorer_kit_basis.py), so every option is kit-closed, labelled
    # so, and says it does not close as built.
    from src.agent import explorer
    from src.agent.evaluator import Evaluation

    real = explorer.evaluate

    def kit_fails(req, assumptions, knobs, db_path, settings=None):  # type: ignore[no-untyped-def]
        if settings is not None:
            return Evaluation(False, None, None, None, None, None, "")  # an empty reason: the review's guard
        return real(req, assumptions, knobs, db_path)

    monkeypatch.setattr(explorer, "evaluate", kit_fails)

    options = explore_closure(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)

    assert options and all(o.basis == explorer.KIT_SEARCH_BASIS_NOTE and o.kit_closed for o in options)
    assert all(not o.closes and o.result.reason.startswith(explorer.NOT_AS_BUILT_REASON) for o in options)
    assert not any(o.result.reason.rstrip().endswith(":") for o in options)  # the empty-reason guard


def test_closure_explorer_offers_nothing_when_the_unchanged_design_closes(db: Path) -> None:
    assert unchanged_closes(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S)
    assert not unchanged_closes(REQ_FAILED, DEFAULT_ASSUMPTIONS, db, S)
    assert explore_closure(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET) == []


def test_unchanged_closes_note_names_the_propulsion_step_in_words() -> None:
    state = {"stage_error": {"stage": PROPULSION_STAGE, "message": "no propeller reaches the climb thrust"}}
    note = unchanged_closes_note(state)
    assert "the propulsion matching step" in note and PROPULSION_STAGE not in note
    assert "the aero_cad stage" in unchanged_closes_note({"stage_error": {"stage": "aero_cad", "message": "x"}})


def test_cruise_scan_limits_come_from_the_requirements_schema() -> None:
    meta = {type(m).__name__: m for m in OperationalRequirements.model_fields["cruise_speed_ms"].metadata}
    assert CRUISE_MIN_MS > meta["Gt"].gt and CRUISE_MAX_MS == meta["Le"].le


def test_improvement_mode_reports_savings(db: Path) -> None:
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    assert any(o.mtow_saved_kg and o.mtow_saved_kg > 0 for o in options)
    by_lever = {o.lever: o for o in options}
    assert by_lever["endurance"].change.requirements.endurance_hours == G1_ELECTRIC_FW.endurance_hours - 1.0


@pytest.mark.parametrize(("update", "mode"), [
    ({"converged": True}, "improvement"),
    ({"stage_error": {"stage": "sizing", "message": "spiral"}}, "closure"),
    ({"stage_error": {"stage": "cots", "message": "no motor"}}, "closure"),
    ({"gate_results": [{"name": "static_margin", "passed": False, "detail": ""}]}, "airframe"),
    ({"gate_results": [{"name": "lift_to_drag", "passed": False, "detail": ""}]}, "airframe"),
    ({"gate_results": [{"name": "reserve", "passed": False, "detail": ""}]}, "closure"),
    ({"gate_results": [{"name": "collisions_and_group", "passed": False, "detail": ""}]}, "closure"),
    ({"gate_results": [{"name": "collisions_and_group", "passed": False, "detail": ""}],
      "cad_artifacts": SimpleNamespace(collision_count=2)}, "airframe"),
    ({"stage_error": {"stage": "aero_cad", "message": "pack"}}, "airframe"),
    ({"clarification_needed": "which payload?"}, "none"),
    ({"fatal_error": "x"}, "none")])
def test_explorer_mode(update: dict, mode: str) -> None:
    assert explorer_mode(initial_state("", G1_ELECTRIC_FW) | update) == mode


def test_endurance_bisects_to_the_closing_value_nearest_the_request(db: Path) -> None:
    req = REQ_FAILED.model_copy(update={"combat_radius_km": 20.0})  # short transit: endurance can close it
    options = explore_closure(req, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    endurance = {o.lever: o for o in options}["endurance"]
    value = endurance.change.requirements.endurance_hours
    assert endurance.closes and 0.5 <= value < req.endurance_hours
    assert endurance.relative_change == pytest.approx((req.endurance_hours - value) / req.endurance_hours)
    one_step_more = req.model_copy(update={"endurance_hours": round(value + 0.1, 6)})
    assert not evaluate(one_step_more, DEFAULT_ASSUMPTIONS, {}, db).closes


def test_group_lever_names_the_group_the_design_closes_in(db: Path) -> None:
    req = REQ_FAILED.model_copy(update={"propulsion_type": "series_hybrid", "group_constraint": 1})
    group = {o.lever: o for o in explore_closure(req, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)}["group"]
    # Task 3 fix round (T3-6): with the 5 kg BluSDR-200 datalink the hybrid closes in Group 3
    assert group.closes and group.change.requirements.group_constraint == 3
    new_req, a, knobs = apply_changes(req, DEFAULT_ASSUMPTIONS, group.change)
    assert evaluate(new_req, a, knobs, db).closes


def test_improvement_compares_against_the_evaluated_unchanged_design(db: Path) -> None:
    options = explore_improvement(G3_HYBRID_VTOL, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    by_lever = {o.lever: o for o in options}
    shorter = G3_HYBRID_VTOL.model_copy(update={"endurance_hours": G3_HYBRID_VTOL.endurance_hours - 1.0})
    expected = (evaluate(G3_HYBRID_VTOL, DEFAULT_ASSUMPTIONS, {}, db).mtow_kg
                - evaluate(shorter, DEFAULT_ASSUMPTIONS, {}, db).mtow_kg)
    assert expected > 0
    assert by_lever["endurance"].mtow_saved_kg == pytest.approx(expected, rel=1e-6)
    assert "liion_max_c_rate" not in by_lever and "liion_specific_energy" not in by_lever  # no-ops on a hybrid


def test_a_no_op_step_saves_nothing(db: Path) -> None:
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    c_rate = {o.lever: o for o in options}["liion_max_c_rate"]
    assert abs(c_rate.mtow_saved_kg) < 0.01


def test_explorers_never_touch_avionics(db: Path, closure_options: list) -> None:
    improved = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    for option in [*closure_options, *improved]:
        assert option.change.requirements.flight_controller is None
        assert option.change.requirements.companion_computer is None


def test_hand_launched_design_is_offered_no_runway_lever() -> None:
    """The explorer reads the launch through resolved_launch_method: a thrown fixed-wing has no runway to allow."""
    from src.agent.explorer import _discrete_candidates

    hand = OperationalRequirements.model_validate({**G1_ELECTRIC_FW.model_dump(), "runway_available": False,
                                                   "launch_method": "hand"})
    assert [lever for lever, _ in _discrete_candidates(hand)] == ["propulsion"]
    no_runway_vtol = G1_ELECTRIC_FW.model_copy(update={"runway_available": False, "airframe_topology": "auto"})
    assert "runway" in [lever for lever, _ in _discrete_candidates(no_runway_vtol)]


# ------------------------------------------------------------------------- kit-fix Task 14: ruling K-58 ---
def test_g1_improvement_options_are_ranked_on_the_model_estimate_within_the_budget(db: Path) -> None:
    """K-58: a closure per lever does not fit the 10 s improvement budget (g1's cold closure alone takes ~25 s), so the
    levers are ranked on the plain sizing and only the chosen (first) option is closed on its kit."""
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S)  # the production budget, unchanged
    evaluated = [o for o in options if o.result.reason != TIME_BUDGET_REASON]
    assert evaluated and options[0] in evaluated
    assert all(o.basis == MODEL_ESTIMATE_BASIS_NOTE for o in options)
    assert options[0].kit_closed and not any(o.kit_closed for o in options[1:])
    req, assumptions, knobs = apply_changes(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, options[0].change)
    assert options[0].result == evaluate(req, assumptions, knobs, db, S)  # the chosen option's kit-closed evaluation
    assert options[0].to_json()["basis"] == MODEL_ESTIMATE_BASIS_NOTE


def test_improvement_levers_use_the_model_estimate(db: Path) -> None:
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    second = options[1]
    req, assumptions, knobs = apply_changes(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, second.change)
    assert second.result == evaluate(req, assumptions, knobs, db)  # K-73: the model estimate by default


def test_closure_options_are_ranked_on_the_model_estimate(closure_options: list) -> None:
    # Ruling K-67 (Task 17): the closure explorer follows K-58; every option is labelled with the model-estimate basis
    # and only the first-ranked closing option is closed on its kit (was: no basis, nothing kit-closed); if it stops
    # closing as built the next is tried (`_close_chosen`). Since payload placement's final review I1, REQ_FAILED's
    # first, liion_specific_energy, does (no kit: sizing flies its parts' pod), so the closing option, propulsion,
    # comes first and the tried one after it; only the first of the kit-closed options closes.
    assert all(o.basis == MODEL_ESTIMATE_BASIS_NOTE for o in closure_options)
    assert closure_options[0].closes and closure_options[0].kit_closed
    tried = [o for o in closure_options if o.kit_closed]
    assert len(tried) <= MAX_KIT_CLOSURE_TRIES and not any(o.closes for o in tried[1:])
    assert [o.lever for o in tried] == ["propulsion", "liion_specific_energy"]


RUN_KNOBS: Final[dict[str, float]] = {"aspect_ratio": 9.0}  # a critic-adjusted knob the run sized with


def test_g1_chosen_option_is_closed_on_the_run_basis(db: Path) -> None:
    """K-59 + re-review minor 1: the chosen option's kit-closed saving is the run's closed MTOW minus the chosen option
    closed on the run's own basis (its reserves, critic knobs and kit settings), so both share one reference."""
    from src.agent.explorer import RunBasis
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.as_built.closure import size_as_built

    run = size_as_built(G1_ELECTRIC_FW, RUN_KNOBS, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, db).sizing
    basis = RunBasis(RUN_KNOBS, run.mtow_kg)
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET, run_basis=basis)
    chosen = options[0]
    assert chosen.kit_closed and chosen.closes and chosen.result.mtow_kg is not None
    req, assumptions, knobs = apply_changes(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, chosen.change)
    on_run_basis = size_as_built(req, {**RUN_KNOBS, **knobs}, assumptions, DEFAULT_FABRICATION, db).sizing
    assert chosen.result.mtow_kg == on_run_basis.mtow_kg
    assert chosen.kit_closed_saved_kg == pytest.approx(run.mtow_kg - on_run_basis.mtow_kg, rel=1e-12)
    assert all(o.kit_closed_saved_kg is None for o in options if not o.kit_closed)
    assert chosen.to_json()["kit_closed_saved_kg"] == round(chosen.kit_closed_saved_kg, 2)


def test_without_a_run_basis_the_chosen_option_has_no_kit_saving(db: Path) -> None:
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    assert options[0].kit_closed and options[0].kit_closed_saved_kg is None


def _scripted_closures(monkeypatch: pytest.MonkeyPatch, closing_levers: set[str]) -> list[str]:
    """Stub the chosen-option closure: options whose lever is in `closing_levers` close, the others fail."""
    from src.agent import explorer
    from src.agent.evaluator import Evaluation

    tried: list[str] = []

    def close(_search: object, option: "explorer.ExploreOption", _basis: object) -> Evaluation:
        tried.append(option.lever)
        if option.lever in closing_levers:
            return Evaluation(True, 3.0, 1, "electric", 1.0, 0.0, "")
        return Evaluation(False, 6.0, 1, "electric", 1.0, 0.0, "reserve: 12 % < 20 %")

    monkeypatch.setattr(explorer, "_kit_closed_evaluation", close)
    return tried


def test_a_chosen_option_that_stops_closing_hands_on_to_the_next(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """Re-review minor 3: the closing option is shown first; the one the closure broke is marked as not closing."""
    ranked = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    first, second = ranked[0].lever, ranked[1].lever
    tried = _scripted_closures(monkeypatch, {second})
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    assert tried == [first, second]
    assert options[0].lever == second and options[0].closes and options[0].kit_closed
    assert options[1].lever == first and not options[1].closes and options[1].kit_closed


def test_closing_the_chosen_option_stops_after_its_named_tries(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    from src.agent.explorer import MAX_KIT_CLOSURE_TRIES

    tried = _scripted_closures(monkeypatch, set())
    options = explore_improvement(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, db, S, time_budget_s=NO_BUDGET)
    assert len(tried) == MAX_KIT_CLOSURE_TRIES == 3
    assert [o.kit_closed for o in options[:MAX_KIT_CLOSURE_TRIES]] == [True] * MAX_KIT_CLOSURE_TRIES
    assert not any(o.closes for o in options[:MAX_KIT_CLOSURE_TRIES])
