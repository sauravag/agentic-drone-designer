"""Task 18 (user ruling): a run that hits the critic's iteration limit while the wing-capacity levers are still moving
never reaches the gust-rating search; its non-convergence note must say so and name the way on (`--max-iterations`).

The trace is the hand-launched EPP reference's full-agent run at the default limit (task18-logs/runs/g1_epp_hand,
critic_log.json), trimmed to the fields the note reads.
"""

from typing import Any

from src.agent.nodes import MAX_ITERATIONS, non_convergence_note

EPP_VALIDATION_ERROR = ("sizing failed: Neither powertrain closes the mission: electric: EPP foam wing does not close: "
                        "at 8.6 kg no stock spar works")


def _entry(iteration: int, lever: str, summary: str = "") -> dict[str, Any]:
    return {"iteration": iteration, "failed": ["pipeline"], "summary": summary,
            "wing_capacity": {"lever": lever, "stopped": False, "gust_rating_ms": None}}


EPP_DEFAULT_LIMIT_LOG: list[dict[str, Any]] = [
    _entry(0, "root"), _entry(1, "root"), _entry(2, "undo_root+pod_width"), _entry(3, "aspect_ratio"),
    _entry(4, "root"), _entry(5, "root"), _entry(6, "root"), _entry(7, "root"),
    _entry(8, "pod_width", "iteration cap (8) reached")]


def _state(log: list[dict[str, Any]]) -> dict[str, Any]:
    return {"converged": False, "critic_exhausted": True, "iteration_count": 8,
            "validation_errors": [EPP_VALIDATION_ERROR], "critic_log": log}


def test_a_run_capped_mid_levers_says_it_never_reached_its_gust_rating() -> None:
    note = non_convergence_note(_state(EPP_DEFAULT_LIMIT_LOG))
    assert note is not None and EPP_VALIDATION_ERROR in note
    assert "iteration limit (8)" in note and "gust rating" in note and "--max-iterations" in note
    assert f"the app always uses {MAX_ITERATIONS}" in note and "command line" in note


def test_a_run_whose_levers_ended_says_nothing_about_the_limit() -> None:
    searched = [*EPP_DEFAULT_LIMIT_LOG[:-1], _entry(8, "gust_rating", "iteration cap (8) reached")]
    note = non_convergence_note(_state(searched))
    assert note is not None and "--max-iterations" not in note
