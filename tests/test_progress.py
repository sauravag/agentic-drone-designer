"""The step tracker: 'Step n of N: ... · m:ss' labels, and how the agent's progress lines map onto the steps."""
from types import SimpleNamespace

import pytest

from src.agent.nodes import EXPLORING_MESSAGE, MAX_ITERATIONS
from src.pipeline import AERO_CAD_MESSAGE, CAD_RESIZE_MESSAGE, OPENVSP_WAIT_MESSAGE, SITL_MESSAGE
from src.ui import agent_service
from src.ui.progress import (FIXES_LABEL, StepTracker, finished_label, format_elapsed, plan_steps, status_progress,
                             step_of)
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED


class Clock:
    """A settable clock: the tracker starts at 0.0 and reads `now` when a line arrives."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_plan_totals_are_fixed_by_depth_and_input() -> None:
    assert len(plan_steps(False, False, False)) == 4 and len(plan_steps(False, True, True)) == 6
    assert len(plan_steps(False, True, False)) == 5 and len(plan_steps(True, False, False)) == 5


def test_labels_read_step_n_of_total_with_elapsed_time() -> None:
    times = iter([0.0, 4.2])
    t = StepTracker(plan_steps(False, False, False), clock=lambda: next(times))
    assert t.on_message("match_cots: selecting catalog components") == "Step 2 of 4: picking parts · 0:04"


def test_a_critic_loop_returns_to_sizing_with_the_attempt_count() -> None:
    clock = Clock()
    t = StepTracker(plan_steps(False, False, False), clock=clock)
    for m in ("run_sizing (iteration 0, overrides none)", "match_cots: x", "design_critic: checking iteration 0"):
        t.on_message(m)
    clock.now = 9.0
    assert t.on_message("run_sizing (iteration 1, overrides {...})") == (
        f"Step 1 of 4: sizing the aircraft (attempt 2 of up to {MAX_ITERATIONS + 1}) · 0:09")


def test_the_exploring_variant_is_labelled_closest_fixes() -> None:
    t = StepTracker(plan_steps(False, False, False), clock=lambda: 0.0)
    assert FIXES_LABEL in t.on_message(EXPLORING_MESSAGE)


def test_a_long_step_says_how_long_it_usually_takes() -> None:
    clock = Clock()
    t = StepTracker(plan_steps(False, True, True), clock=clock)
    clock.now = 12.0
    assert t.on_message(AERO_CAD_MESSAGE) == ("Step 3 of 6: building the 3D model and checking aerodynamics "
                                              "(usually a few minutes) · 0:12")


def test_a_described_run_starts_with_reading_the_request() -> None:
    t = StepTracker(plan_steps(True, False, False), clock=lambda: 0.0)
    assert t.on_message("parse_requirements: extracting the mission requirements") == (
        "Step 1 of 5: reading your request · 0:00")


def test_tracker_survives_skips_loops_and_unknown_lines() -> None:  # Review Focus 3
    t = StepTracker(plan_steps(False, False, False), clock=lambda: 0.0)
    assert t.on_message("something new") is None
    assert t.on_message("design_critic: checking iteration 0").startswith("Step 3 of 4")  # skipped 1 and 2
    assert t.on_message(SITL_MESSAGE) is None                                          # not in a quick plan
    for _ in range(MAX_ITERATIONS + 5):
        label = t.on_message("run_sizing (iteration 9, overrides x)")
    assert f"attempt {MAX_ITERATIONS + 1} of up to {MAX_ITERATIONS + 1}" in label


@pytest.mark.parametrize("req", [G1_ELECTRIC_FW, REQ_FAILED], ids=["converges", "refused"])
def test_every_message_of_a_real_quick_run_maps_to_a_step(req, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(agent_service, "llm_problem", lambda: "no LLM")
    messages: list[str] = []
    agent_service.run(tmp_path / "o", tmp_path / "c.db", with_aero_cad=False, with_sitl=False,
                      progress=messages.append, requirements=req)
    assert messages and [m for m in messages if step_of(m) is None] == []


def test_full_run_messages_map_to_their_steps() -> None:
    assert [step_of(m) for m in (OPENVSP_WAIT_MESSAGE, AERO_CAD_MESSAGE, CAD_RESIZE_MESSAGE, SITL_MESSAGE)] == [
        "aero_cad", "aero_cad", "aero_cad", "flight"]


def test_no_label_shows_an_internal_node_name() -> None:
    t = StepTracker(plan_steps(True, True, True), clock=lambda: 0.0)
    for m in ("parse_requirements: x", "run_sizing (iteration 0)", "match_cots: x", AERO_CAD_MESSAGE,
              "design_critic: checking iteration 0", SITL_MESSAGE, EXPLORING_MESSAGE):
        label = t.on_message(m)
        assert label and not any(n in label for n in ("run_sizing", "match_cots", "design_critic", "compile_report"))


def test_elapsed_time_formats_as_minutes_and_seconds() -> None:
    assert [format_elapsed(s) for s in (4.2, 75, 0, 3600)] == ["0:04", "1:15", "0:00", "60:00"]


def test_finished_label_and_the_status_writer() -> None:
    assert finished_label(3, "works", 2.4) == "Run #3: works · 0:02"
    status = SimpleNamespace(labels=[], lines=[])
    status.update = lambda **kw: status.labels.append(kw["label"])
    status.write = status.lines.append
    write = status_progress(status, StepTracker(plan_steps(False, False, False), clock=lambda: 0.0), show_log=False)
    write("match_cots: x"); write("unmapped raw line")
    assert status.lines == ["Step 2 of 4: picking parts · 0:00"] and status.labels == status.lines


def test_the_technical_log_writes_raw_lines_too() -> None:
    status = SimpleNamespace(lines=[], update=lambda **kw: None)
    status.write = status.lines.append
    write = status_progress(status, StepTracker(plan_steps(False, False, False), clock=lambda: 0.0), show_log=True)
    write("unmapped raw line")
    assert status.lines == ["unmapped raw line"]
