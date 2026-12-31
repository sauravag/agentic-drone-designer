"""Design jobs: one worker thread runs every design (quick ones too), so two OpenVSP/SITL runs never overlap.

Each job keeps an append-only event log (queued, started, step, stage, done | error) that any number of readers
replay from the start while the worker appends; parse, chat and explore calls use a small side pool instead.
Jobs live in memory only; the oldest finished jobs are dropped beyond `max_finished`.
"""
import json
import logging
import threading
import time
import uuid
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from types import MappingProxyType
from typing import Any, Callable, Final, Literal, Mapping, Optional, TypeVar

from src import pipeline
from src.agent import providers
from src.agent.nodes import ArtifactCallback
from src.api.errors import INTERNAL_MESSAGE
from src.schemas.kit_readiness import kit_fault
from src.ui.agent_service import STATUS_CLARIFY, AgentRunView
from src.ui.progress import STEP_LABELS, StepId, StepTracker
from src.ui.results_summary import VERDICT_LABELS
from src.ui.run_folder import STATUS_LABELS

logger = logging.getLogger(__name__)

T = TypeVar("T")
EventKind = Literal["queued", "started", "step", "log", "stage", "done", "error"]
JobState = Literal["queued", "running", "done", "error"]
TERMINAL_KINDS: Final[frozenset[str]] = frozenset({"done", "error"})
SIDE_POOL_WORKERS: Final[int] = 2
MAX_FINISHED_JOBS: Final[int] = 20
MAX_QUEUED_JOBS: Final[int] = 5  # waiting, not counting the running job
SERVER_STOPPED_MESSAGE: Final[str] = "The server stopped before this run finished."
# UI robustness limits, not engineering figures: they keep one chatty run from flooding a job's log and its stream.
LOG_LINE_MAX_CHARS: Final[int] = 500
LOG_EVENTS_MAX: Final[int] = 500  # per job; steps, stages and the terminal event are never counted or dropped
LOG_OMITTED_TEXT: Final[str] = "Further log lines omitted"
NEEDS_INFO_LABEL: Final[str] = VERDICT_LABELS["needs_info"]
_STATE_OF_KIND: Final[Mapping[str, JobState]] = MappingProxyType({
    "queued": "queued", "started": "running", "step": "running", "log": "running", "stage": "running", "done": "done",
    "error": "error"})


@dataclass(frozen=True)
class JobEvent:
    seq: int  # the event's position in its job's log, from 0
    kind: EventKind
    data: Mapping[str, Any]


@dataclass(frozen=True)
class RunHooks:
    """What a design run reports back through: raw progress lines and each file it writes."""
    progress: Callable[[str], None]
    on_artifact: ArtifactCallback


DesignWork = Callable[[RunHooks], AgentRunView]
# (run_id, file_name) -> the stage's card as JSON, or None when the file has no card
StageDescriber = Callable[[str, str], Optional[Mapping[str, Any]]]


class JobQueueFull(Exception):
    """MAX_QUEUED_JOBS designs already wait for the worker."""


def _noop(_: str) -> None:
    return None


def _no_card(_run_id: str, _name: str) -> Optional[Mapping[str, Any]]:
    return None


class Job:
    """One design run's event log. Thread-safe: the worker appends while stream readers replay."""

    def __init__(self, job_id: str, closed: Optional[threading.Event] = None, mission_name: str = "",
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.job_id: str = job_id
        self.mission_name: str = mission_name
        self._clock: Callable[[], float] = clock
        self._tracker: Optional[StepTracker] = None  # set when the worker starts the job; owns the clock start
        self._final_elapsed_s: Optional[float] = None
        self._log_count: int = 0
        self._closed: threading.Event = closed if closed is not None else threading.Event()
        self._cond: threading.Condition = threading.Condition()
        self._events: list[JobEvent] = []
        self._run_id: Optional[str] = None

    @property
    def state(self) -> JobState:
        with self._cond:
            return _STATE_OF_KIND[self._events[-1].kind]  # never empty: `queued` is appended at submit

    @property
    def server_stopped(self) -> bool:
        """True once the manager has shut down: an open stream should end even if the job has not."""
        return self._closed.is_set()

    @property
    def run_id(self) -> Optional[str]:
        with self._cond:
            return self._run_id

    def unfinished_summary(self) -> Optional[dict[str, Any]]:
        """The job's listing row, read in one snapshot, or None once it has finished (so a row is never stale)."""
        with self._cond:
            state = _STATE_OF_KIND[self._events[-1].kind]
            if state not in ("queued", "running"):
                return None
            return {"job_id": self.job_id, "state": state, "run_id": self._run_id, "mission_name": self.mission_name}

    def elapsed_s(self) -> Optional[float]:
        """None before `started`, live while running, frozen at the terminal event (the tracker's own clock)."""
        with self._cond:
            if self._final_elapsed_s is not None or self._tracker is None:
                return self._final_elapsed_s
            return self._tracker.elapsed_s()

    def start(self, steps: tuple[StepId, ...]) -> StepTracker:
        """Begin the job: the clock starts here, and `started` carries the step plan."""
        with self._cond:
            self._tracker = StepTracker(steps, clock=self._clock)
            tracker = self._tracker
        self.append("started", {"steps": [{"step_id": s, "text": STEP_LABELS[s]} for s in steps]})
        return tracker

    def finish(self, kind: EventKind, data: Mapping[str, Any]) -> Optional[float]:
        """Freeze the elapsed time and append the terminal event with it; returns the elapsed seconds."""
        with self._cond:
            if self._tracker is not None:
                self._final_elapsed_s = self._tracker.elapsed_s()
            elapsed = self._final_elapsed_s
            self._append_locked(kind, {**data, "elapsed_s": elapsed})
            return elapsed

    def events_after(self, seq: int) -> tuple[JobEvent, ...]:
        """Events with a seq greater than `seq`; -1 gives them all. A snapshot: later appends do not change it."""
        with self._cond:
            return tuple(self._events[max(seq + 1, 0):])

    def wait_finished(self, timeout: float) -> bool:
        """Block until the terminal event or `timeout` seconds; True when the job has finished."""
        with self._cond:
            return self._cond.wait_for(self._is_finished, timeout)

    def _is_finished(self) -> bool:  # called with the condition held
        return bool(self._events) and self._events[-1].kind in TERMINAL_KINDS

    def append(self, kind: EventKind, data: Mapping[str, Any]) -> None:
        with self._cond:
            self._append_locked(kind, data)

    def append_log(self, text: str, elapsed_s: float) -> None:
        """A `log` event, its line truncated; past LOG_EVENTS_MAX one notice is added and later lines are dropped."""
        with self._cond:
            if self._log_count > LOG_EVENTS_MAX:
                return
            if self._log_count == LOG_EVENTS_MAX:
                text = LOG_OMITTED_TEXT
            elif len(text) > LOG_LINE_MAX_CHARS:
                text = text[:LOG_LINE_MAX_CHARS - 1] + "…"
            self._log_count += 1
            self._append_locked("log", {"text": text, "elapsed_s": elapsed_s})

    def _append_locked(self, kind: EventKind, data: Mapping[str, Any]) -> None:
        # seq is the list index, assigned under the lock, so every replay is a gap-free prefix
        self._events.append(JobEvent(len(self._events), kind, MappingProxyType(dict(data))))
        self._cond.notify_all()

    def _claim_run(self, run_id: str) -> bool:
        """Record the run folder; True only the first time, so the folder callback fires once per job."""
        with self._cond:
            first = self._run_id is None
            self._run_id = run_id
            return first


class JobManager:
    """The single design worker, a side pool, and the jobs they ran (all finished ones up to `max_finished`)."""

    def __init__(self, side_workers: int = SIDE_POOL_WORKERS, max_finished: int = MAX_FINISHED_JOBS) -> None:
        if max_finished < 1:  # 0 would evict a finishing job before its stream sees the terminal event
            raise ValueError(f"max_finished must be >= 1, got {max_finished}")
        self._design: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="design")
        self._side: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=side_workers, thread_name_prefix="side")
        self._max_finished: int = max_finished
        # Lock order: the manager's lock may be held while taking a job's condition, never the reverse.
        self._lock: threading.Lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._finished: deque[str] = deque()
        self._pending: int = 0  # queued plus running
        self._running: Optional[Job] = None
        self._closed: threading.Event = threading.Event()

    def submit(self, work: DesignWork, steps: tuple[StepId, ...],
               on_run_folder: Callable[[str], None] = _noop, describe_stage: StageDescriber = _no_card,
               mission_name: str = "") -> str:
        """Queue a design; JobQueueFull when MAX_QUEUED_JOBS already wait (RuntimeError once shut down)."""
        job = Job(uuid.uuid4().hex, self._closed, mission_name)
        with self._lock:
            waiting = self._pending - (0 if self._running is None else 1)
            if waiting >= MAX_QUEUED_JOBS:
                raise JobQueueFull(f"{waiting} designs are already waiting for the current run.")
            # `queued` goes in before the worker can see the job, so it is always seq 0
            job.append("queued", {"position": self._pending})
            future = self._design.submit(self._run, job, work, steps, on_run_folder, describe_stage)  # raises once shut down
            self._pending += 1
            self._jobs[job.job_id] = job
        # Outside the lock: a future already cancelled runs the callback here, and the callback takes the lock.
        future.add_done_callback(partial(self._on_cancelled, job))
        return job.job_id

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def unfinished(self) -> tuple[Job, ...]:
        """Queued and running jobs, in submit order."""
        with self._lock:
            return tuple(job for job in self._jobs.values() if job.state in ("queued", "running"))

    def active_run_id(self) -> Optional[str]:
        with self._lock:
            return None if self._running is None else self._running.run_id

    def run_side(self, fn: Callable[[], T]) -> "Future[T]":
        return self._side.submit(fn)

    @property
    def closed(self) -> threading.Event:
        """Set by `shutdown`; open job streams end at their next poll."""
        return self._closed

    def shutdown(self, wait: bool = False) -> None:
        """Stop taking work, end queued jobs with an error, and signal open streams to close.

        A running design is not interrupted (OpenVSP cannot be); with `wait` this blocks until it finishes.
        """
        # Cancelling first gives queued jobs their real terminal event before the streams are told to stop.
        self._design.shutdown(wait=False, cancel_futures=True)
        self._side.shutdown(wait=False, cancel_futures=True)
        self._closed.set()
        if wait:
            self._design.shutdown(wait=True)
            self._side.shutdown(wait=True)

    def _run(self, job: Job, work: DesignWork, steps: tuple[StepId, ...],
             on_run_folder: Callable[[str], None], describe_stage: StageDescriber) -> None:
        """The worker's body. It never raises, so the worker thread always goes on to the next job."""
        with self._lock:
            self._running = job
        kind: EventKind = "error"
        data: Mapping[str, Any] = {"error": "internal", "message": INTERNAL_MESSAGE}
        try:
            tracker = job.start(steps)  # the clock starts when the worker picks the job up, not at submit
            hooks = RunHooks(progress=partial(self._on_progress, job, tracker),
                             on_artifact=partial(self._on_artifact, job, on_run_folder, describe_stage))
            kind, data = "done", _done_data(work(hooks))
        except (pipeline.PipelineError, providers.LLMConfigError) as exc:
            kind, data = "error", {"error": "not_started", "message": str(exc)}
        except BaseException as exc:  # SystemExit / KeyboardInterrupt too: logged, and the job still ends
            logger.exception("Design job %s failed (%s)", job.job_id, type(exc).__name__)
        finally:
            self._finish(job, kind, data)

    def _finish(self, job: Job, kind: EventKind, data: Mapping[str, Any]) -> None:
        with self._lock:
            if self._running is job:
                self._running = None
            self._pending -= 1
            self._finished.append(job.job_id)
            while len(self._finished) > self._max_finished:
                self._jobs.pop(self._finished.popleft(), None)
        # Last, so a reader that sees the terminal event also sees the bookkeeping above.
        job.finish(kind, data)

    def _on_cancelled(self, job: Job, future: "Future[None]") -> None:
        """A queued job dropped by `shutdown` never ran: give it its terminal event."""
        if future.cancelled():
            self._finish(job, "error", {"error": "internal", "message": SERVER_STOPPED_MESSAGE})

    @staticmethod
    def _on_progress(job: Job, tracker: StepTracker, message: str) -> None:
        update = tracker.step_update(message)
        if update is None:
            job.append_log(message, tracker.elapsed_s())
            return
        job.append("step", {"step_id": update.step_id, "index": update.index, "total": update.total,
                             "label": update.label, "text": update.text, "elapsed_s": update.elapsed_s,
                             "raw": message})

    @staticmethod
    def _on_artifact(job: Job, on_run_folder: Callable[[str], None], describe_stage: StageDescriber,
                     run_id: str, name: str) -> None:
        if job._claim_run(run_id):
            try:
                on_run_folder(run_id)
            except Exception:
                logger.exception("Run folder callback failed for job %s (run %s)", job.job_id, run_id)
        try:
            card = describe_stage(run_id, name)
            json.dumps(card)  # the card goes out as SSE JSON, so one that cannot serialise is no card
        except Exception:
            logger.exception("Could not describe stage %s of run %s (job %s)", name, run_id, job.job_id)
            card = None
        job.append("stage", {"run_id": run_id, "name": name, "card": card})


def _done_data(view: AgentRunView) -> dict[str, Any]:
    message: Optional[str] = view.message or None
    return {"run_id": view.run_id, "status": view.status, "message": message, "status_label": _status_label(view)}


def _status_label(view: AgentRunView) -> str:
    """The verdict's words for a finished run; a question reads as needing information, an unknown status as itself."""
    if view.status == STATUS_CLARIFY:
        return NEEDS_INFO_LABEL
    label = STATUS_LABELS.get(view.status, view.status)
    is_blocked: bool = label == VERDICT_LABELS["works"] and kit_fault(view.cad) is not None
    return VERDICT_LABELS["kit_not_ready"] if is_blocked else label
