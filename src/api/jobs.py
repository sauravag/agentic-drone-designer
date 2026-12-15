"""Design jobs: one worker thread runs every design (quick ones too), so two OpenVSP/SITL runs never overlap.

Each job keeps an append-only event log (queued, started, step, stage, done | error) that any number of readers
replay from the start while the worker appends; parse, chat and explore calls use a small side pool instead.
Jobs live in memory only; the oldest finished jobs are dropped beyond `max_finished`.
"""
import logging
import threading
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
from src.agent.report import defang, inline
from src.api.errors import INTERNAL_MESSAGE
from src.ui.agent_service import AgentRunView
from src.ui.progress import StepId, StepTracker

logger = logging.getLogger(__name__)

T = TypeVar("T")
EventKind = Literal["queued", "started", "step", "stage", "done", "error"]
JobState = Literal["queued", "running", "done", "error"]
TERMINAL_KINDS: Final[frozenset[str]] = frozenset({"done", "error"})
SIDE_POOL_WORKERS: Final[int] = 2
MAX_FINISHED_JOBS: Final[int] = 20
_STATE_OF_KIND: Final[Mapping[str, JobState]] = MappingProxyType({
    "queued": "queued", "started": "running", "step": "running", "stage": "running", "done": "done",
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


def _noop(_: str) -> None:
    return None


class Job:
    """One design run's event log. Thread-safe: the worker appends while stream readers replay."""

    def __init__(self, job_id: str) -> None:
        self.job_id: str = job_id
        self._cond: threading.Condition = threading.Condition()
        self._events: list[JobEvent] = []
        self._run_id: Optional[str] = None

    @property
    def state(self) -> JobState:
        with self._cond:
            return _STATE_OF_KIND[self._events[-1].kind]  # never empty: `queued` is appended at submit

    @property
    def run_id(self) -> Optional[str]:
        with self._cond:
            return self._run_id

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

    def _append(self, kind: EventKind, data: Mapping[str, Any]) -> None:
        with self._cond:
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
        if max_finished < 0:
            raise ValueError(f"max_finished must be >= 0, got {max_finished}")
        self._design: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="design")
        self._side: ThreadPoolExecutor = ThreadPoolExecutor(max_workers=side_workers, thread_name_prefix="side")
        self._max_finished: int = max_finished
        # Lock order: the manager's lock may be held while taking a job's condition, never the reverse.
        self._lock: threading.Lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._finished: deque[str] = deque()
        self._pending: int = 0  # queued plus running
        self._running: Optional[Job] = None

    def submit(self, work: DesignWork, steps: tuple[StepId, ...],
               on_run_folder: Callable[[str], None] = _noop) -> str:
        job = Job(uuid.uuid4().hex)
        with self._lock:
            # `queued` goes in before the worker can see the job, so it is always seq 0
            job._append("queued", {"position": self._pending})
            self._design.submit(self._run, job, work, steps, on_run_folder)  # raises once shut down
            self._pending += 1
            self._jobs[job.job_id] = job
        return job.job_id

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def active_run_id(self) -> Optional[str]:
        with self._lock:
            return None if self._running is None else self._running.run_id

    def run_side(self, fn: Callable[[], T]) -> "Future[T]":
        return self._side.submit(fn)

    def shutdown(self, wait: bool = False) -> None:
        """Stop taking work and drop queued jobs. A running design is not interrupted (OpenVSP cannot be)."""
        self._design.shutdown(wait=wait, cancel_futures=True)
        self._side.shutdown(wait=wait, cancel_futures=True)

    def _run(self, job: Job, work: DesignWork, steps: tuple[StepId, ...],
             on_run_folder: Callable[[str], None]) -> None:
        """The worker's body. It never raises, so the worker thread always goes on to the next job."""
        with self._lock:
            self._running = job
        kind: EventKind = "error"
        data: Mapping[str, Any] = {"error": "internal", "message": INTERNAL_MESSAGE}
        try:
            job._append("started", {})
            tracker = StepTracker(steps)  # the clock starts when the worker picks the job up, not at submit
            hooks = RunHooks(progress=partial(self._on_progress, job, tracker),
                             on_artifact=partial(self._on_artifact, job, on_run_folder))
            kind, data = "done", _done_data(work(hooks))
        except (pipeline.PipelineError, providers.LLMConfigError) as exc:
            kind, data = "error", {"error": "not_started", "message": defang(str(exc))}
        except Exception:
            logger.exception("Design job %s failed", job.job_id)
        finally:
            self._finish(job, kind, data)

    def _finish(self, job: Job, kind: EventKind, data: Mapping[str, Any]) -> None:
        with self._lock:
            self._running = None
            self._pending -= 1
            self._finished.append(job.job_id)
            while len(self._finished) > self._max_finished:
                self._jobs.pop(self._finished.popleft(), None)
        # Last, so a reader that sees the terminal event also sees the bookkeeping above.
        job._append(kind, data)

    @staticmethod
    def _on_progress(job: Job, tracker: StepTracker, message: str) -> None:
        update = tracker.step_update(message)
        if update is None:
            return
        job._append("step", {"step_id": update.step_id, "index": update.index, "total": update.total,
                             "label": update.label, "text": update.text, "elapsed_s": update.elapsed_s,
                             "raw": inline(message)})

    @staticmethod
    def _on_artifact(job: Job, on_run_folder: Callable[[str], None], run_id: str, name: str) -> None:
        if job._claim_run(run_id):
            try:
                on_run_folder(run_id)
            except Exception:
                logger.exception("Run folder callback failed for job %s (run %s)", job.job_id, run_id)
        job._append("stage", {"run_id": run_id, "name": name})


def _done_data(view: AgentRunView) -> dict[str, Any]:
    message: Optional[str] = None if view.message is None else (inline(view.message) or None)
    return {"run_id": view.run_id, "status": view.status, "message": message}
