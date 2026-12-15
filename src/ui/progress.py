"""Readable run progress: 'Step n of N: sizing the aircraft · 0:04' labels for the status box.

The agent emits raw progress lines (node names, tool calls); `step_of` maps each onto one of a few plain steps and
`StepTracker` turns the stream into labels. The totals are fixed from the plan when the run starts, so a critic loop
never changes them. Raw lines stay in the server log, and show in the box only with the technical log on.
"""
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Final, Literal, Optional, Sequence

from src import pipeline
from src.agent import nodes
from src.agent.nodes import MAX_ITERATIONS
# agent_service does not import progress, so no cycle
from src.ui.agent_service import STATUS_CLARIFY, STATUS_ERROR, AgentRunView
from src.ui.results_summary import VERDICT_LABELS, verdict

logger = logging.getLogger(__name__)

StepId = Literal["read", "size", "parts", "aero_cad", "check", "flight", "report"]
STEP_LABELS: Final[dict[StepId, str]] = {
    "read": "reading your request", "size": "sizing the aircraft", "parts": "picking parts",
    "aero_cad": "building the 3D model and checking aerodynamics", "check": "checking the design",
    "flight": "flying the simulated test", "report": "finding fixes and writing the report"}
FIXES_LABEL: Final[str] = "finding the closest fixes"
SLOW_HINT: Final[str] = "usually a few minutes"
SLOW_STEPS: Final[frozenset[StepId]] = frozenset({"aero_cad"})
MAX_ATTEMPTS: Final[int] = MAX_ITERATIONS + 1  # the first pass plus every critic loop
SECONDS_PER_MINUTE: Final[int] = 60
ELAPSED_SEP: Final[str] = " · "
# Built from the node names and the pipeline's constants, never retyped; the first matching prefix wins.
STEP_PREFIXES: Final[tuple[tuple[str, StepId], ...]] = (
    (f"{nodes.parse_requirements.__name__}:", "read"),
    (nodes.run_sizing.__name__, "size"),
    (f"{nodes.match_cots.__name__}:", "parts"),
    (pipeline.OPENVSP_WAIT_MESSAGE, "aero_cad"),
    (pipeline.AERO_CAD_MESSAGE, "aero_cad"),
    (pipeline.CAD_RESIZE_MESSAGE, "aero_cad"),
    (f"{nodes.design_critic.__name__}:", "check"),
    (pipeline.SITL_MESSAGE, "flight"),
    (f"{nodes.compile_report.__name__}:", "report"),
)


def plan_steps(described: bool, aero_cad: bool, sitl: bool) -> tuple[StepId, ...]:
    """The steps this run will take: 4 quick, 6 full, 5 full without the flight, +1 for a description."""
    steps: list[StepId] = ["read"] if described else []
    steps += ["size", "parts"]
    if aero_cad:
        steps.append("aero_cad")
    steps.append("check")
    if aero_cad and sitl:
        steps.append("flight")
    steps.append("report")
    return tuple(steps)


def step_of(message: str) -> Optional[StepId]:
    """The step a progress line starts; None for a line the table does not know."""
    for prefix, step in STEP_PREFIXES:
        if message.startswith(prefix):
            return step
    return None


def format_elapsed(seconds: float) -> str:
    """4.2 -> '0:04', 75 -> '1:15'."""
    minutes, secs = divmod(int(seconds), SECONDS_PER_MINUTE)
    return f"{minutes}:{secs:02d}"


@dataclass(frozen=True)
class StepUpdate:
    """One step change: where the run is, in words and numbers; `label` is the status-box string."""
    step_id: StepId
    index: int  # 1-based position in the plan
    total: int
    text: str
    elapsed_s: float
    label: str


class StepTracker:
    """Turns progress lines into labels. The one mutable object: it remembers the clock start and the attempt."""

    def __init__(self, steps: tuple[StepId, ...], clock: Callable[[], float] = time.monotonic) -> None:
        self._steps = steps
        self._clock = clock
        self._start = clock()
        self._attempt = 0

    def elapsed_s(self) -> float:
        return self._clock() - self._start

    def on_message(self, message: str) -> Optional[str]:
        """The new label, or None to keep the current one (an unknown line, or a step outside this plan)."""
        update = self.step_update(message)
        return None if update is None else update.label

    def step_update(self, message: str) -> Optional[StepUpdate]:
        """The step this line moves to, or None (an unknown line, or a step outside this plan)."""
        step = step_of(message)
        if step is None:
            logger.debug("progress line outside the step list: %s", message)
            return None
        if step not in self._steps:
            return None
        if step == "size":
            self._attempt = min(self._attempt + 1, MAX_ATTEMPTS)
        text = FIXES_LABEL if message == nodes.EXPLORING_MESSAGE else STEP_LABELS[step]
        if step == "size" and self._attempt > 1:
            text += f" (attempt {self._attempt} of up to {MAX_ATTEMPTS})"
        if step in SLOW_STEPS:
            text += f" ({SLOW_HINT})"
        position = self._steps.index(step) + 1
        total = len(self._steps)
        elapsed = self.elapsed_s()  # read the clock once, so the label and the number agree
        label = f"Step {position} of {total}: {text}{ELAPSED_SEP}{format_elapsed(elapsed)}"
        return StepUpdate(step_id=step, index=position, total=total, text=text, elapsed_s=elapsed, label=label)


def finished_label(number: Optional[int], result: str, elapsed_s: float) -> str:
    """'Run #3: works · 0:02'; without a number, 'Run: works · 0:02'."""
    head = "Run" if number is None else f"Run #{number}"
    return f"{head}: {result}{ELAPSED_SEP}{format_elapsed(elapsed_s)}"


def finish_label(view: AgentRunView, runs: Sequence[AgentRunView], tracker: StepTracker) -> str:
    """The status label for a finished run `view`, which `record_run` is about to append to `runs`."""
    number = len(runs) + 1 if view.run_id is not None else None
    return finished_label(number, VERDICT_LABELS[verdict(view).kind].lower(), tracker.elapsed_s())


def status_label(view: AgentRunView) -> str:
    """The status label for a finished view without a run folder: a question, a failure, or the verdict's words."""
    if view.status == STATUS_CLARIFY:
        return "Needs more information"
    if view.status == STATUS_ERROR:
        return "Design failed"
    return f"Run finished: {VERDICT_LABELS[verdict(view).kind].lower()}"


def status_progress(status: Any, tracker: StepTracker, show_log: bool) -> Callable[[str], None]:
    """The `progress` callback for a `st.status` box: a new step label goes to the box's title and its first line."""
    last: Optional[str] = None  # the label text without its time, so a repeated step is written once

    def write(message: str) -> None:
        nonlocal last
        logger.debug("progress: %s", message)
        if show_log:
            status.write(message)
        label = tracker.on_message(message)
        if label is None:
            return
        status.update(label=label)
        base = label.rsplit(ELAPSED_SEP, 1)[0]
        if last != base:
            last = base
            if not show_log:
                status.write(label)

    return write
