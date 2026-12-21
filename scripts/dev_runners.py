"""Dev-only design runners for trying the web UI by hand. They wrap the real engine and change only its pacing or ending:

    ISR_FORGE_SLOW_RUN_DELAY_S=15 python -m src.api.server --design-runner scripts.dev_runners:slow_run
    python -m src.api.server --design-runner scripts.dev_runners:failing_run

`slow_run` waits before forwarding each progress line, so a quick check lasts long enough to reload, start a new
design, or stop the server mid-run. `failing_run` raises on the third step, so the page's failure path can be seen.
"""
import math
import os
import time
from typing import Final

from src.api.jobs import RunHooks
from src.api.run_service import RunSpec, run_design
from src.api.settings import ApiSettings
from src.ui.agent_service import AgentRunView
from src.ui.progress import step_of

SLOW_RUN_DELAY_S_ENV: Final[str] = "ISR_FORGE_SLOW_RUN_DELAY_S"
DEFAULT_SLOW_RUN_DELAY_S: Final[float] = 20.0
FAIL_ON_STEP: Final[int] = 3
FAILING_MESSAGE: Final[str] = "dev: failing after the third step"


def slow_run_delay_s() -> float:
    """The pause before each progress line, from SLOW_RUN_DELAY_S_ENV (a finite number of seconds, 0 or more)."""
    raw: str = os.environ.get(SLOW_RUN_DELAY_S_ENV, str(DEFAULT_SLOW_RUN_DELAY_S))
    try:
        delay: float = float(raw)
    except ValueError:
        delay = math.nan
    if not math.isfinite(delay) or delay < 0:
        raise ValueError(f"{SLOW_RUN_DELAY_S_ENV} must be a number of seconds, 0 or more; got {raw!r}")
    return delay


def slow_run(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
    """The real design, with a pause before each progress line reaches the job."""
    delay: float = slow_run_delay_s()

    def progress(line: str) -> None:
        time.sleep(delay)
        hooks.progress(line)

    return run_design(spec, settings, RunHooks(progress=progress, on_artifact=hooks.on_artifact))


def failing_run(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
    """The real design, stopped by an exception on the third line that changes the step."""
    steps_seen: list[int] = [0]  # a cell the closure can update

    def progress(line: str) -> None:
        hooks.progress(line)
        if step_of(line) is None:
            return
        steps_seen[0] += 1
        if steps_seen[0] == FAIL_ON_STEP:
            raise RuntimeError(FAILING_MESSAGE)

    return run_design(spec, settings, RunHooks(progress=progress, on_artifact=hooks.on_artifact))
