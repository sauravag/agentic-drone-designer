"""Second master merge (web UI Phase 3's stage cards x the gust-flutter branch): the gust stages reach the Designing
moment's cards or fall back gracefully. The gust flight's cases sit inside each SITL attempt (`AttemptResult.gust`),
so a failed case is named on the flight card; the structure and flutter results and the gust rating reach the design
check card through their gates (whose detail carries the rating's caveat); fcs.json has no card of its own."""
import json
from dataclasses import asdict, replace

import pytest
from pathlib import Path

from src.api.stage_cards import sitl_attempt_lines, stage_card
from src.tools.flight_control.gust_flight import GustCaseScore
from src.tools.flight_control.sitl_validator import AttemptResult
from src.tools.flight_control.step_metrics import StepResponse
from src.tools.structures.gust_loads import GUST_RATING_CAVEAT, rating_warning

STEP = StepResponse(step_deg=15.0, target_deg=15.0, peak_deg=15.0, overshoot=0.05, settling_s=1.0, final_deg=15.0,
                    steady_state_error=0.01)
HELD = GustCaseScore(case="lateral_gust", passed=True, peak_bank_deg=6.0, peak_pitch_deg=7.0, min_pitch_deg=1.0,
                     attitude_limit_exceeded=False, stalled=False, max_alpha_deg=9.0, post_pulse_peak_alpha_deg=6.0,
                     time_above_stall_s=0.0, track_recovery_s=3.0, track_settled=True, track_residual_m=0.1,
                     altitude_recovery_s=3.0, altitude_settled=True, altitude_residual_m=0.1)
BREACHED = replace(HELD, case="vertical_gust", passed=False, peak_pitch_deg=24.0, attitude_limit_exceeded=True)
STALLED = replace(HELD, case="crosswind", passed=False, stalled=True)
NOT_FLOWN = replace(HELD, case="vertical_gust", passed=False, error="the gust leg did not start")


def _attempt(*gust: GustCaseScore) -> dict:
    return asdict(AttemptResult(gain_scale=1.0, passed=all(g.passed for g in gust), roll=STEP, pitch=STEP,
                                transition_alt_loss_m=5.0, gust=gust))


def test_a_gust_case_that_fails_is_named_on_the_flight_card(tmp_path: Path) -> None:
    (tmp_path / "sitl_report.json").write_text(json.dumps({"passed": False,
                                                           "attempts": [_attempt(HELD, BREACHED, STALLED)]}))
    card = stage_card(tmp_path, "sitl_report.json")
    assert card is not None and card.tone == "fail"
    (line,) = card.lines
    assert "gust case vertical_gust: bank or pitch outside the flown limits" in line[1]
    assert "gust case crosswind: stalled at the end of its window" in line[1]
    assert "lateral_gust" not in line[1]  # a case that held is not a miss


def test_a_gust_case_that_was_not_flown_says_why() -> None:
    (_, text), = sitl_attempt_lines({"attempts": [_attempt(NOT_FLOWN)]})
    assert "gust case vertical_gust: not flown (the gust leg did not start)" in text


def test_the_gust_gates_and_the_rating_caveat_reach_the_design_check_card(tmp_path: Path) -> None:
    warning = rating_warning(9.0)
    (tmp_path / "critic_log.json").write_text(json.dumps([{"iteration": 0, "failed": [], "gates": [
        {"name": "wing_capacity", "passed": True, "status": "pass", "detail": warning},
        {"name": "flight_gust", "passed": True, "status": "pass", "detail": "all 9 gust and crosswind cases held"}]}]))
    card = stage_card(tmp_path, "critic_log.json")
    assert card is not None and GUST_RATING_CAVEAT in dict(card.lines)["wing_capacity"]
    assert "flight_gust" in dict(card.lines)


def test_fcs_json_has_no_card(tmp_path: Path) -> None:
    (tmp_path / "fcs.json").write_text("{}")
    assert stage_card(tmp_path, "fcs.json") is None


def test_the_after_flight_check_card_says_so(tmp_path: Path) -> None:
    """Third master merge (Phase 4 carry M2): the pass SITL sent back shares its iteration number with the pass before
    the flight, so its card says it came after the simulated flight (`critic_text.iteration_label`)."""
    from src.api.stage_cards import critic_pass_cards
    from src.agent.critic_text import AFTER_FLIGHT_KEY

    log = [{"iteration": 0, "failed": [], "gates": []},  # review minor 1: the live card and history number alike
           {"iteration": 0, "failed": ["flight_gust"], "gates": [], AFTER_FLIGHT_KEY: True}]
    (tmp_path / "critic_log.json").write_text(json.dumps(log))
    assert stage_card(tmp_path, "critic_log.json").title == "Design check 2 (after the simulated flight)"
    assert [c.title for c in critic_pass_cards(tmp_path)] == ["Design check 1",
                                                              "Design check 2 (after the simulated flight)"]


def test_the_api_critic_rows_are_the_panels_rows() -> None:
    """Third master merge: the run detail's critic table is `presenters.critic_rows(log, with_summary=True)`, the
    after-flight label included, and a malformed entry still never raises."""
    from src.agent.critic_text import AFTER_FLIGHT_KEY
    from src.api.results_rows import critic_iteration_rows
    from src.ui.presenters import critic_rows

    log = [{"iteration": 0, "failed": ["flutter"], "changes": ["root 1 -> 1.03"], "summary": "s"},
           {"iteration": 0, "failed": [], "changes": [], "summary": "", AFTER_FLIGHT_KEY: True}]
    assert critic_iteration_rows(log) == [{k: str(v) for k, v in row.items()}
                                          for row in critic_rows(log, with_summary=True)]
    assert critic_iteration_rows([{"iteration": 2, "failed": None, "changes": [1, "ok"]}])[0]["Changes"] == "ok"


@pytest.mark.parametrize("gate", [
    {"name": "flutter", "passed": True, "status": "pass", "detail": "wing: 35.8 m/s vs 31.5 m/s, margin 1.14"},
    {"name": "flight_gust", "passed": False, "status": "fail", "detail": "vertical_gust breached",
     "failed_cases": ["vertical_gust"]}])
def test_the_gust_gates_have_written_sentences_not_the_technical_fallback(gate: dict) -> None:
    """Third master merge (Phase 4 shows `gate_sentence` in the web UI): the flutter and flight_gust gates get their
    own sentences (`gate_text.GATE_WRITERS`), never the raw "(technical)" detail."""
    from src.ui.agent_service import AgentRunView
    from src.ui.gate_text import TECHNICAL_LABEL, gate_sentence

    text = gate_sentence(gate, AgentRunView("converged"))
    assert text and TECHNICAL_LABEL not in text
