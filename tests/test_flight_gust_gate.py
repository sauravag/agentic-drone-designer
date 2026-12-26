"""Gust-flutter Task 15: the flight-gust critic gate, its tail-volume fix after the gain retune, and the SITL → critic
route. The gate fails only on safety (user ruling 2026-12-19): bank or pitch outside the flown limits, or a stall still
there at the end of the window; an unflown or unscorable case fails as such, never as a limit breach."""

from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

import pytest

from src.agent import critic, graph, nodes
from src.agent.agent_schemas import Adjustment
from src.schemas.state import FCSArtifacts, GustCaseResult
from src.tools.flight_control import gust_flight
from src.tools.sizing.layouts import TAILED_BAND
from src.ui import presenters
from src.ui.agent_service import _critic_line
from src.ui.gate_text import gate_sentence
from src.ui.results_summary import AgentRunView, checks_line
from tests.test_flight_control import load_design

# The limits a case was judged against, as Task 14 records them on each result: the flown ROLL_LIMIT_DEG and
# PTCH_LIM_MAX/MIN_DEG (param_generator) and a lift table's CL_max alpha (g1's 8.89°, Task 14 report)
LIMITS: dict[str, float] = {"roll_limit_deg": 45.0, "pitch_max_deg": 20.0, "pitch_min_deg": -20.0,
                            "stall_alpha_deg": 8.89}
H_REASON = "more pitch stiffness and damping against the vertical gust"


def _case(plant: str, case: str, *, bank: float = 1.0, pitch: float = 5.0, min_pitch: float = -5.0,
          stalled: bool = False, passed: bool = True, error: Optional[str] = None, detail: Optional[str] = None,
          limits: bool = True) -> GustCaseResult:
    return GustCaseResult(plant=plant, case=case, peak_bank_deg=bank, peak_pitch_deg=pitch, min_pitch_deg=min_pitch,
                          max_alpha_deg=30.0, stalled=stalled, track_recovery_s=6.0, altitude_recovery_s=6.0,
                          passed=passed, error=error, detail=detail, **(LIMITS if limits else {}))


def _passing() -> tuple[GustCaseResult, ...]:
    return tuple(_case(plant, case) for plant in ("nominal", "hot", "sluggish")
                 for case in ("vertical_gust", "lateral_gust", "crosswind"))


def _fcs(*cases: GustCaseResult) -> FCSArtifacts:
    gust_passed = all(c.passed for c in cases) if cases else None
    return FCSArtifacts(param_path="p", sitl_report_path="r", passed=bool(gust_passed), roll_overshoot=0.1,
                        pitch_overshoot=0.1, roll_settling_s=1.0, pitch_settling_s=1.0,
                        max_transition_altitude_loss_m=0.0, gust_cases=cases, gust_passed=gust_passed)


def _with(replaced: GustCaseResult) -> tuple[GustCaseResult, ...]:
    """The nine passing cases with one replaced (same plant and case)."""
    return tuple(replaced if (c.plant, c.case) == (replaced.plant, replaced.case) else c for c in _passing())


VERTICAL_BREACH = _case("sluggish", "vertical_gust", pitch=24.0, passed=False)
CROSSWIND_BREACH = _case("hot", "crosswind", bank=50.0, passed=False)


# ---------------------------------------------------------------------------------------------- the gate ---
def test_no_gate_before_sitl() -> None:
    assert critic.flight_gust_gate(None) is None


def test_no_gate_for_a_record_flown_without_gusts() -> None:
    assert critic.flight_gust_gate(_fcs()) is None  # gusts off, or a record saved before Task 14


def test_a_passing_gust_record_passes_the_gate() -> None:
    gate = critic.flight_gust_gate(_fcs(*_passing()))
    assert gate is not None and gate.name == "flight_gust" and gate.passed and gate.gated
    assert gate.failed_cases == () and critic.gate_status(gate) == "pass"
    assert gate.detail == ("all 9 gust and crosswind cases (nominal, hot, sluggish) stayed within their bank and "
                           "pitch limits and ended unstalled")


def test_a_pitch_breach_states_its_number_against_its_limit() -> None:
    gate = critic.flight_gust_gate(_fcs(*_with(VERTICAL_BREACH)))
    assert gate is not None and not gate.passed and critic.gate_status(gate) == "fail"
    assert "sluggish vertical_gust: pitch 24.0° > 20° limit" in gate.detail
    assert gate.failed_cases == ("vertical_gust",)


def test_each_breach_kind_is_worded_against_its_own_limit() -> None:
    cases = _with(_case("nominal", "vertical_gust", min_pitch=-24.5, stalled=True, passed=False))
    cases = tuple(CROSSWIND_BREACH if (c.plant, c.case) == ("hot", "crosswind") else c for c in cases)
    gate = critic.flight_gust_gate(_fcs(*cases))
    assert gate is not None
    assert ("nominal vertical_gust: pitch -24.5° < -20° limit, stall still present at the end of the window "
            "(stall alpha 8.9°)") in gate.detail
    assert "hot crosswind: bank 50.0° > 45° limit" in gate.detail
    assert gate.failed_cases == ("vertical_gust", "crosswind")  # flight order, each case once


def test_a_case_failed_on_several_plants_is_named_once() -> None:
    cases = tuple(_case(c.plant, c.case, pitch=22.0, passed=False) if c.case == "vertical_gust" else c
                  for c in _passing())
    gate = critic.flight_gust_gate(_fcs(*cases))
    assert gate is not None and gate.failed_cases == ("vertical_gust",)
    assert gate.detail.count("pitch 22.0° > 20° limit") == 3


def test_an_unflown_case_is_reported_as_not_flown_not_as_a_limit() -> None:
    unflown = _case("hot", "crosswind", passed=False, error="not flown: mission upload refused")
    gate = critic.flight_gust_gate(_fcs(*_with(unflown)))
    assert gate is not None and not gate.passed and gate.failed_cases == ("crosswind",)
    assert "hot crosswind: not flown: mission upload refused" in gate.detail
    assert "limit" not in gate.detail


def test_an_unscorable_case_is_reported_as_not_scored() -> None:
    unscored = _case("nominal", "lateral_gust", passed=False, error="no JSBSim truth over the event at bridge t=40 s")
    gate = critic.flight_gust_gate(_fcs(*_with(unscored)))
    assert gate is not None
    assert "nominal lateral_gust: not scored: no JSBSim truth over the event at bridge t=40 s" in gate.detail
    assert "limit" not in gate.detail


def test_a_cut_window_breach_carries_its_detail() -> None:
    cut = _case("hot", "lateral_gust", bank=47.0, passed=False, detail="the window was cut short")
    gate = critic.flight_gust_gate(_fcs(*_with(cut)))
    assert gate is not None and "hot lateral_gust: bank 47.0° > 45° limit (the window was cut short)" in gate.detail


def test_a_failed_case_saved_without_its_limits_says_so() -> None:
    old = _case("hot", "vertical_gust", pitch=24.0, passed=False, limits=False)
    gate = critic.flight_gust_gate(_fcs(*_with(old)))
    assert gate is not None and not gate.passed
    assert "hot vertical_gust: failed (its limits were not recorded): bank 1.0°, pitch 24.0°/-5.0°" in gate.detail


# ---------------------------------------------------------------------------------------- the rule fix ---
def _fixes(fcs: FCSArtifacts) -> list[Adjustment]:
    gate = critic.flight_gust_gate(fcs)
    assert gate is not None
    return critic._rule_fixes([gate], None, None, TAILED_BAND, "tail_volume_h", fcs=fcs)


def test_a_vertical_gust_failure_raises_the_horizontal_tail_volume() -> None:
    assert _fixes(_fcs(*_with(VERTICAL_BREACH))) == [
        Adjustment(knob="tail_volume_h", direction="increase", reason=H_REASON)]


def test_a_crosswind_failure_raises_the_vertical_tail_volume() -> None:
    (fix,) = _fixes(_fcs(*_with(CROSSWIND_BREACH)))
    assert (fix.knob, fix.direction) == ("tail_volume_v", "increase")


def test_a_lateral_gust_failure_raises_the_vertical_tail_volume() -> None:
    (fix,) = _fixes(_fcs(*_with(_case("nominal", "lateral_gust", bank=46.0, passed=False))))
    assert (fix.knob, fix.direction) == ("tail_volume_v", "increase")


def test_an_unflown_case_gets_no_tail_volume_fix_and_is_unfixable() -> None:
    fcs = _fcs(*_with(_case("hot", "vertical_gust", passed=False, error="not flown: timeout")))
    gate = critic.flight_gust_gate(fcs)
    assert gate is not None
    assert _fixes(fcs) == []
    assert critic.unfixable([gate], None, None, band=TAILED_BAND, sm_knob="tail_volume_h", fcs=fcs) == ["flight_gust"]


def test_the_tail_volume_step_is_applied_within_its_bounds() -> None:
    fcs = _fcs(*_with(VERTICAL_BREACH))
    gate = critic.flight_gust_gate(fcs)
    assert gate is not None
    updated, changes = critic.apply_adjustments({"tail_volume_h": 0.5}, "electric", [], [gate], None, band=TAILED_BAND,
                                                sm_knob="tail_volume_h", fcs=fcs)
    assert updated["tail_volume_h"] == pytest.approx(0.6)
    assert [(c.knob, c.source, c.reason) for c in changes] == [("tail_volume_h", "rule", H_REASON)]


# ----------------------------------------------------------------------------- the critic on re-entry ---
def _reentry_state(tmp_path: Path, fcs: Optional[FCSArtifacts], **extra: Any) -> dict[str, Any]:
    """The matched V-tail pusher, g1_epp_hand (every design gate passes) after SITL flew it: the critic is entered again."""
    req, sizing, bom, aero, cad = load_design("g1_epp_hand")
    return {"requirements": req, "sizing_results": sizing, "selected_bom": bom, "aero_stability": aero,
            "cad_artifacts": cad, "out_dir": str(tmp_path), "sizing_overrides": {}, "critic_log": [],
            "iteration_count": 2, "converged": True, "fcs_artifacts": fcs, **extra}


def _ctx(tmp_path: Path, **kw: Any) -> nodes.AgentContext:
    return nodes.AgentContext(llm=None, outputs_root=tmp_path, db_path=tmp_path / "db", **kw)


def test_the_critic_appends_the_gate_and_applies_the_fix_after_sitl(tmp_path: Path) -> None:
    update = nodes.design_critic(_reentry_state(tmp_path, _fcs(*_with(VERTICAL_BREACH))), _ctx(tmp_path))
    names = [g["name"] for g in update["gate_results"]]
    assert names[-1] == "flight_gust" and update["critic_log"][-1]["failed"] == ["flight_gust"]
    assert update["converged"] is False and update["iteration_count"] == 3
    assert update["sizing_overrides"]["tail_volume_h"] > critic.OVERRIDE_DEFAULTS["tail_volume_h"]


def test_the_critic_has_no_flight_gust_row_before_sitl(tmp_path: Path) -> None:
    state = _reentry_state(tmp_path, None, converged=False)
    update = nodes.design_critic(state, _ctx(tmp_path))
    assert "flight_gust" not in [g["name"] for g in update["gate_results"]] and update["converged"] is True


def test_a_knob_at_its_bound_exhausts_the_critic(tmp_path: Path) -> None:
    state = _reentry_state(tmp_path, _fcs(*_with(CROSSWIND_BREACH)), sizing_overrides={"tail_volume_v": 0.10})
    update = nodes.design_critic(state, _ctx(tmp_path))
    assert update["critic_exhausted"] is True and update["converged"] is False
    assert update["critic_log"][-1]["changes"] == []
    assert "tail_volume_v is at its bound (0.1); no automatic fix left" in update["critic_log"][-1]["summary"]


def test_the_iteration_cap_exhausts_the_critic_and_the_run_is_not_converged(tmp_path: Path) -> None:
    state = _reentry_state(tmp_path, _fcs(*_with(VERTICAL_BREACH)), iteration_count=8)
    update = nodes.design_critic(state, _ctx(tmp_path, max_iterations=8))
    assert update["critic_exhausted"] is True and update["converged"] is False
    assert nodes.run_status({**state, **update}) == "not_converged"


# ------------------------------------------------------------------------------------------- the route ---
def test_failed_gust_routes_back_to_the_critic(tmp_path: Path) -> None:
    route = graph._after_fcs(_ctx(tmp_path))
    assert route({"fcs_artifacts": _fcs(*_with(VERTICAL_BREACH)), "iteration_count": 2}) == "design_critic"


def test_a_failed_gust_at_the_iteration_cap_still_goes_to_the_critic(tmp_path: Path) -> None:
    # the critic records the failed gate and ends the run not converged (spec "Failing gates"), never re-flies
    route = graph._after_fcs(_ctx(tmp_path, max_iterations=8))
    assert route({"fcs_artifacts": _fcs(*_with(VERTICAL_BREACH)), "iteration_count": 8}) == "design_critic"


def test_a_passing_or_exhausted_run_goes_to_the_report(tmp_path: Path) -> None:
    route = graph._after_fcs(_ctx(tmp_path))
    assert route({"fcs_artifacts": _fcs(*_passing()), "iteration_count": 0}) == "compile_report"
    assert route({"fcs_artifacts": _fcs(*_with(VERTICAL_BREACH)), "critic_exhausted": True}) == "compile_report"
    assert route({"fcs_artifacts": _fcs(), "iteration_count": 0}) == "compile_report"  # gusts off
    assert route({"fcs_artifacts": None, "sitl_error": "SITL could not complete"}) == "compile_report"


def test_a_converged_design_that_already_flew_is_not_flown_again(tmp_path: Path) -> None:
    route = graph._after_critic(_ctx(tmp_path))
    state = {"converged": True, "cad_artifacts": object(), "fcs_artifacts": _fcs(*_passing())}
    assert route(state) == "compile_report"
    assert route({**state, "fcs_artifacts": None}) == "generate_and_verify_fcs"


def _tool_nodes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fcs: FCSArtifacts,
                overrides_seen: list[dict[str, float]]) -> None:
    """The tool nodes stand in for the pipeline (the matched V-tail pusher every pass, and a flight that always fails the
    vertical gust); the REAL design_critic and the real graph routing run. Sizing clears the flight as the real one
    does (nodes.run_sizing)."""
    req, sizing, bom, aero, cad = load_design("g1_epp_hand")
    monkeypatch.setattr(nodes, "parse_requirements",
                        lambda state, ctx: {"requirements": req, "out_dir": str(tmp_path), "run_id": "gusty"})
    monkeypatch.setattr(nodes, "run_sizing", lambda state, ctx: {
        "sizing_results": sizing, "selected_bom": bom, "fcs_artifacts": None, "stage_error": None,
        "sitl_error": None})
    monkeypatch.setattr(nodes, "match_cots", lambda state, ctx: {})
    monkeypatch.setattr(nodes, "build_aero_cad", lambda state, ctx: {"aero_stability": aero, "cad_artifacts": cad})
    monkeypatch.setattr(nodes, "compile_report", lambda state, ctx: {})

    def fly(state: Any, ctx: Any) -> dict[str, Any]:
        overrides_seen.append(dict(state.get("sizing_overrides") or {}))
        return {"fcs_artifacts": fcs}

    monkeypatch.setattr(nodes, "generate_and_verify_fcs", fly)


def test_the_real_critic_ends_the_loop_when_the_tail_volume_reaches_its_bound(monkeypatch: pytest.MonkeyPatch,
                                                                              tmp_path: Path) -> None:
    flown: list[dict[str, float]] = []
    _tool_nodes(monkeypatch, tmp_path, _fcs(*_with(VERTICAL_BREACH)), flown)
    state = graph.run_agent(_ctx(tmp_path), user_prompt="a gusty design")  # the real recursion limit
    assert state["critic_exhausted"] is True and state["converged"] is False
    # 0.50 (default) up in 0.10 steps (critic.STEPS) to the 1.2 bound (OVERRIDE_BOUNDS): eight flights, each design once
    assert [f.get("tail_volume_h", 0.5) for f in flown] == pytest.approx([0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2])
    assert "tail_volume_h is at its bound (1.2); no automatic fix left" in state["critic_log"][-1]["summary"]
    assert "flight_gust" in state["critic_log"][-1]["failed"]


def test_the_real_critic_ends_the_loop_at_the_iteration_cap(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    flown: list[dict[str, float]] = []
    _tool_nodes(monkeypatch, tmp_path, _fcs(*_with(VERTICAL_BREACH)), flown)
    state = graph.run_agent(_ctx(tmp_path, max_iterations=2), user_prompt="a gusty design")
    assert state["critic_exhausted"] is True and state["converged"] is False and len(flown) == 3
    assert nodes.run_status(state) == "not_converged"


# --------------------------------------------------------------------- review fixes (Task 15 round 1) ---
SM_BAND_HIGH = 0.20  # above TAILED_BAND's 0.14 maximum: the static-margin rule lowers tail_volume_h


def test_a_fix_that_undoes_the_gust_fix_stops_the_critic_and_names_the_conflict(tmp_path: Path) -> None:
    # the previous pass raised tail_volume_h 0.5 -> 0.6 for the vertical gust; now the static margin is too high,
    # and its fix would take tail_volume_h back to 0.5, the design that already failed the gust
    gust_step = critic.AppliedChange("tail_volume_h", "increase", 0.5, 0.6, "rule", H_REASON)
    log = [{"iteration": 2, "failed": ["flight_gust"], "changes": [], "applied": [asdict(gust_step)]}]
    req, sizing, bom, aero, cad = load_design("g1_epp_hand")
    state = {"requirements": req, "sizing_results": sizing, "selected_bom": bom, "aero_stability": aero,
             "cad_artifacts": cad.model_copy(update={"static_margin": SM_BAND_HIGH}), "out_dir": str(tmp_path),
             "sizing_overrides": {"tail_volume_h": 0.6}, "critic_log": log, "iteration_count": 3}
    update = nodes.design_critic(state, _ctx(tmp_path))
    assert update["critic_exhausted"] is True and "sizing_overrides" not in update
    entry = update["critic_log"][-1]
    assert entry["changes"] == [] and entry["applied"] == []
    assert ("the gust fix and the static-margin fix pull tail_volume_h in opposite directions (0.5 → 0.6 → 0.5)"
            in entry["summary"])


def test_a_reversal_that_does_not_involve_the_gust_fix_is_left_alone() -> None:
    root_step = critic.AppliedChange("root_thickness_scale", "increase", 1.0, 1.1, "rule", critic.ROOT_REASON)
    undo = critic.AppliedChange("root_thickness_scale", "decrease", 1.1, 1.0, "rule", "undo the root step")
    assert critic.gust_conflict([undo], [{"applied": [asdict(root_step)]}]) is None


def test_the_gust_conflict_is_found_both_ways() -> None:
    sm_reason = critic.sm_reason("tail_volume_h")
    sm_down = critic.AppliedChange("tail_volume_h", "decrease", 0.6, 0.5, "rule", sm_reason)
    gust_up = critic.AppliedChange("tail_volume_h", "increase", 0.5, 0.6, "rule", H_REASON)
    text = critic.gust_conflict([gust_up], [{"applied": [asdict(sm_down)]}])
    assert text is not None and text.startswith(
        "the static-margin fix and the gust fix pull tail_volume_h in opposite directions (0.6 → 0.5 → 0.6)")


def _gate_view(*cases: GustCaseResult) -> tuple[dict[str, Any], AgentRunView]:
    fcs = _fcs(*cases)
    gate = critic.flight_gust_gate(fcs)
    assert gate is not None
    return critic.gates_as_dicts([gate])[0], AgentRunView("not_converged", fcs=fcs)


def test_an_unflown_only_failure_is_never_worded_as_a_breach() -> None:
    unflown = [_case(plant, "crosswind", passed=False, error="not flown: mission upload refused")
               for plant in ("nominal", "hot")]
    cases = tuple(next((u for u in unflown if u.plant == c.plant and u.case == c.case), c) for c in _passing())
    gate, view = _gate_view(*cases)
    assert gate_sentence(gate, view) == "2 gust cases could not be flown or scored (crosswind)."


def test_a_mixed_failure_names_the_breach_and_counts_the_unflown() -> None:
    unflown = _case("hot", "crosswind", passed=False, error="not flown: timeout")
    cases = tuple(unflown if (c.plant, c.case) == ("hot", "crosswind") else c for c in _with(VERTICAL_BREACH))
    gate, view = _gate_view(*cases)
    assert gate_sentence(gate, view) == (
        "The aircraft did not hold the AUTO leg through the gust or crosswind: vertical_gust; 1 more gust case "
        "could not be flown or scored (crosswind).")


def test_a_breach_only_failure_keeps_its_sentence() -> None:
    gate, view = _gate_view(*_with(VERTICAL_BREACH))
    assert gate_sentence(gate, view) == (
        "The aircraft did not hold the AUTO leg through the gust or crosswind: vertical_gust.")


def test_the_not_flown_wording_comes_from_gust_flight() -> None:
    assert critic.NOT_FLOWN is gust_flight.NOT_FLOWN
    gate = critic.flight_gust_gate(_fcs(*_with(_case("hot", "crosswind", passed=False,
                                                     error=gust_flight.not_flown_error("timeout")))))
    assert gate is not None and "hot crosswind: not flown: timeout" in gate.detail


def test_the_re_entry_entry_is_marked_after_the_flight(tmp_path: Path) -> None:
    update = nodes.design_critic(_reentry_state(tmp_path, _fcs(*_with(VERTICAL_BREACH))), _ctx(tmp_path))
    entry = update["critic_log"][-1]
    assert entry["iteration"] == 2 and entry[critic.AFTER_FLIGHT_KEY] is True
    rows = presenters.critic_rows([{"iteration": 2, "failed": [], "changes": []}, entry])
    assert [r["Iteration"] for r in rows] == [2, "2 (after the simulated flight)"]
    assert "Summary" not in rows[0] and "Summary" in presenters.critic_rows([entry], with_summary=True)[0]
    assert _critic_line(entry).startswith("iteration 2 (after the simulated flight): failed flight_gust")


def test_a_design_pass_entry_is_unchanged(tmp_path: Path) -> None:
    state = _reentry_state(tmp_path, None, converged=False)
    entry = nodes.design_critic(state, _ctx(tmp_path))["critic_log"][-1]
    assert critic.AFTER_FLIGHT_KEY not in entry
    assert presenters.critic_rows([entry])[0]["Iteration"] == 2


# ---------------------------------------------------------------------------- the simulated-flight part ---
def test_the_simulated_flight_part_names_the_failed_gust_cases() -> None:
    view = AgentRunView("converged_sitl_failed", fcs=_fcs(*_with(VERTICAL_BREACH)))
    assert checks_line(view).endswith("simulated flight: failed (gust cases: vertical_gust)")


def test_the_simulated_flight_part_says_the_gust_cases_were_flown() -> None:
    view = AgentRunView("converged", fcs=_fcs(*_passing()))
    assert checks_line(view).endswith("simulated flight: passed (gust and crosswind cases included)")


def test_the_simulated_flight_part_is_unchanged_without_gusts() -> None:
    assert checks_line(AgentRunView("converged", fcs=_fcs())).endswith("simulated flight: failed")


# ---------------------------------------------------------------- re-review fixes (Task 15 round 2) ---
def test_a_knob_at_its_bound_reads_plainly_without_the_no_fix_clause() -> None:
    fcs = _fcs(*_with(CROSSWIND_BREACH))
    gate = critic.flight_gust_gate(fcs)
    assert gate is not None
    assert critic.knobs_at_bound({"tail_volume_v": 0.10}, "electric", [gate], None, None, band=TAILED_BAND,
                                 sm_knob="tail_volume_h", fcs=fcs) == ["tail_volume_v is at its bound (0.1)"]


def test_a_bound_knob_beside_a_moving_one_is_noted_without_the_no_fix_clause(tmp_path: Path) -> None:
    cases = tuple(CROSSWIND_BREACH if (c.plant, c.case) == ("hot", "crosswind") else c for c in _with(VERTICAL_BREACH))
    state = _reentry_state(tmp_path, _fcs(*cases), sizing_overrides={"tail_volume_v": 0.10})
    update = nodes.design_critic(state, _ctx(tmp_path))
    entry = update["critic_log"][-1]
    assert update["sizing_overrides"]["tail_volume_h"] == pytest.approx(0.6)  # the horizontal tail still moves
    assert "tail_volume_v is at its bound (0.1)." in entry["summary"]
    assert "no automatic fix left" not in entry["summary"]


def test_the_gate_text_pass_sentence_for_the_gust_cases() -> None:
    gate, view = _gate_view(*_passing())
    assert gate_sentence(gate, view) == "The aircraft held the AUTO leg through the gust and crosswind cases."


def test_the_critic_adjustment_lives_in_its_own_module_and_nodes_keeps_its_names() -> None:
    from src.agent import critic_node
    assert nodes._adjust is critic_node.adjust and nodes._propulsion is critic_node.propulsion
    assert critic_node.pin_update.__module__ == "src.agent.critic_node"
