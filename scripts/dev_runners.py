"""Dev-only design runners for trying the web UI by hand. They wrap the real engine and change only its pacing or ending:

    ISR_FORGE_SLOW_RUN_DELAY_S=15 python -m src.api.server --design-runner scripts.dev_runners:slow_run
    python -m src.api.server --design-runner scripts.dev_runners:failing_run
    ISR_FORGE_REPLAY_RUN_DIR=../outputs/<run> python -m src.api.server --design-runner scripts.dev_runners:replay_run

`slow_run` waits before forwarding each progress line, so a quick check lasts long enough to reload, start a new
design, or stop the server mid-run. `failing_run` raises on the third step, so the page's failure path can be seen.
`replay_run` skips the engine: it copies a saved run folder (a full-depth Docker run, say) as a new run and reports its
stage files, so the results screen can be tried on the host with every stage present.
"""
import math
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Final

from src.api.jobs import RunHooks
from src.api.run_service import RunSpec, run_design
from src.api.settings import ApiSettings
from src.ui.agent_service import AgentRunView
from src.ui.progress import step_of
from src.ui.run_folder import load_run_view

SLOW_RUN_DELAY_S_ENV: Final[str] = "ISR_FORGE_SLOW_RUN_DELAY_S"
DEFAULT_SLOW_RUN_DELAY_S: Final[float] = 20.0
FAIL_ON_STEP: Final[int] = 3
FAILING_MESSAGE: Final[str] = "dev: failing after the third step"
REPLAY_RUN_DIR_ENV: Final[str] = "ISR_FORGE_REPLAY_RUN_DIR"
# The stage files a run writes, in the order the pipeline writes them; each present one is reported as an artifact.
REPLAY_STAGE_FILES: Final[tuple[str, ...]] = ("sizing.json", "bom.json", "aero.json", "cad.json", "viewer_model.json",
                                              "viewer.html", "critic_log.json", "sitl_report.json", "cost.json",
                                              "design_report.md")
REPLAY_RUN_SUFFIX: Final[str] = "replay"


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


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _replay_source() -> Path:
    """The saved run folder named by REPLAY_RUN_DIR_ENV."""
    raw: str = os.environ.get(REPLAY_RUN_DIR_ENV, "")
    source = Path(raw)
    if not raw or not source.is_dir():
        raise ValueError(f"{REPLAY_RUN_DIR_ENV} must name a saved run folder; got {raw!r}")
    return source


def _free_run_dir(outputs_root: Path, stem: str) -> Path:
    """outputs_root/stem, or stem-2, stem-3, ... when a replay in the same second already took it."""
    candidate = outputs_root / stem
    number = 2
    while candidate.exists():
        candidate = outputs_root / f"{stem}-{number}"
        number += 1
    return candidate


def replay_run(spec: RunSpec, settings: ApiSettings, hooks: RunHooks) -> AgentRunView:
    """No design: the saved folder in REPLAY_RUN_DIR_ENV is copied as a new run, each stage file it holds is reported
    in pipeline order, and the run reads back as the copy. The sheet's values are ignored."""
    source = _replay_source()
    settings.outputs_root.mkdir(parents=True, exist_ok=True)
    target = _free_run_dir(settings.outputs_root, f"{_utc_now():%Y%m%dT%H%M%SZ}-{REPLAY_RUN_SUFFIX}")
    shutil.copytree(source, target)
    for name in REPLAY_STAGE_FILES:
        if (target / name).is_file():
            hooks.on_artifact(target.name, name)
    return load_run_view(target)
