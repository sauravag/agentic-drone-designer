"""The dev-only design runners in scripts/dev_runners.py: a slow run and a run that fails after its third step."""
from typing import Any, Callable, List

import pytest

from scripts import dev_runners
from src.api.jobs import RunHooks
from src.ui.agent_service import AgentRunView
from src.ui.progress import step_of

# Four step-changing lines with one plain line between the first two (prefixes from src.ui.progress.STEP_PREFIXES).
STEP_LINES: List[str] = ["run_sizing: sizing", "loading the propeller table", "match_cots: picking parts",
                         "design_critic: pass 1", "compile_report: writing"]


def _hooks(progress: Callable[[str], Any]) -> RunHooks:
    return RunHooks(progress=progress, on_artifact=lambda run_id, name: None)


def _fake_engine(lines: List[str], view: AgentRunView) -> Callable[[Any, Any, RunHooks], AgentRunView]:
    def fake_run_design(spec: Any, settings: Any, hooks: RunHooks) -> AgentRunView:
        for line in lines:
            hooks.progress(line)
        return view
    return fake_run_design


def test_the_fixture_lines_change_the_step_where_expected() -> None:
    assert [step_of(line) is not None for line in STEP_LINES] == [True, False, True, True, True]


def test_slow_run_delays_every_progress_line(monkeypatch: pytest.MonkeyPatch) -> None:
    view = AgentRunView("converged", run_id=None)
    monkeypatch.setattr(dev_runners, "run_design", _fake_engine(["a", "b", "c"], view))
    events: List[str] = []
    monkeypatch.setattr(dev_runners.time, "sleep", lambda seconds: events.append(f"sleep {seconds}"))
    monkeypatch.setenv(dev_runners.SLOW_RUN_DELAY_S_ENV, "0.5")

    result = dev_runners.slow_run(None, None, _hooks(events.append))  # type: ignore[arg-type]

    assert result is view
    assert events == ["sleep 0.5", "a", "sleep 0.5", "b", "sleep 0.5", "c"]


def test_slow_run_defaults_to_twenty_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(dev_runners.SLOW_RUN_DELAY_S_ENV, raising=False)

    assert dev_runners.SLOW_RUN_DELAY_S_ENV == "ISR_FORGE_SLOW_RUN_DELAY_S"
    assert dev_runners.slow_run_delay_s() == 20.0


@pytest.mark.parametrize("raw", ["soon", "-1", "nan"])
def test_slow_run_rejects_a_delay_that_is_not_a_finite_non_negative_number(monkeypatch: pytest.MonkeyPatch,
                                                                            raw: str) -> None:
    monkeypatch.setenv(dev_runners.SLOW_RUN_DELAY_S_ENV, raw)

    with pytest.raises(ValueError, match=dev_runners.SLOW_RUN_DELAY_S_ENV):
        dev_runners.slow_run_delay_s()


def test_failing_run_raises_after_the_third_step(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dev_runners, "run_design", _fake_engine(STEP_LINES, AgentRunView("converged")))
    forwarded: List[str] = []

    with pytest.raises(RuntimeError, match="^dev: failing after the third step$"):
        dev_runners.failing_run(None, None, _hooks(forwarded.append))  # type: ignore[arg-type]

    # The third step's own line is forwarded first, so the page shows the step the run failed on.
    assert forwarded == STEP_LINES[:4]
