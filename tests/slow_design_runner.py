"""A design runner for the server subprocess test (`--design-runner tests.slow_design_runner:run`): it blocks until
the file named in RELEASE_ENV exists, at most MAX_WAIT_S, so the test controls when the "design" finishes."""
import os
import time
from pathlib import Path
from typing import Final

from src.api.jobs import RunHooks
from src.api.run_service import RunSpec
from src.api.settings import ApiSettings
from src.ui.agent_service import AgentRunView

RELEASE_ENV: Final[str] = "ISR_FORGE_TEST_RELEASE_FILE"
MAX_WAIT_S: Final[float] = 30.0
POLL_S: Final[float] = 0.05


def run(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
    release = Path(os.environ[RELEASE_ENV])
    deadline = time.monotonic() + MAX_WAIT_S
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(POLL_S)
    return AgentRunView("converged", run_id=None)
