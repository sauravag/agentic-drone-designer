"""Independent work in worker processes, with results identical to the sequential run (Task 13n, step 4).

ONE warm, bounded pool per process (fix round 1, I2), shared by every closure in it: started lazily on the first job
that has two workers or more and two items or more, kept warm between closures (a closure after the first pays no
worker start-up), and shut down at the process's exit. Closures that run at once (the API's design and side pools,
several UI sessions) queue their jobs on it; they never start a second pool. `pool_scope` marks one closure's work:
at its end the jobs it queued that have not started are cancelled, and none is waited for.

`outcomes_in_order` runs a module-level function on each argument and hands back, in the arguments' order, each value
or the exception it raised, so the caller replays its sequential decision over them and raises a refusal exactly where
the sequential code would: results cannot depend on how jobs interleave. Workers receive and return plain
(picklable) data only.

The worker count is one setting, `ISR_FORGE_WORKERS` (1: fully sequential and nothing is spawned, which the test
suite uses unless a test asks otherwise); by default the CPUs this process may use (`usable_cpus`: its affinity and a
container's CPU quota where readable), capped at MAX_DEFAULT_WORKERS. The start method is "spawn" on every platform:
it is macOS's default, and on Linux a fork of a process that has loaded OpenCascade, casadi and numpy's thread pools
may copy a held lock into the child; spawn starts each worker clean (each opens its own SQLite connection and fills
its own module caches). Spawn imports the parent's main script in each worker, so a script that runs closures must
guard its entry point (`if __name__ == "__main__":`; the app's are). Where a pool breaks anyway (an unguarded script,
a worker killed), the work runs here, in order, with a warning: the same results, sequentially; the broken pool is
let go and the next closure starts a fresh one. Workers end with their parent however it ends (`end_with_parent`).
"""
import atexit
import contextlib
import contextvars
import math
import logging
import multiprocessing
import os
import pickle
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import CancelledError, Executor, Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Generic, Optional, TypeVar

from src.tools.pool_worker import Returned, end_with_parent, lowest_level, rebuilt, replay, run_job

logger: logging.Logger = logging.getLogger(__name__)

WORKERS_ENV: Final[str] = "ISR_FORGE_WORKERS"
MAX_DEFAULT_WORKERS: Final[int] = 8  # a shared machine: leave cores to the rest (and about 0.5 GB per worker)
CGROUP_ROOT: Final[Path] = Path("/sys/fs/cgroup")  # where a Linux container's CPU quota is readable
START_METHOD: Final[str] = "spawn"

A = TypeVar("A")
R = TypeVar("R")


def cgroup_cpu_limit(root: Path = CGROUP_ROOT) -> Optional[int]:
    """The CPUs a Linux control group's quota allows (`docker run --cpus`), rounded up; None when there is no quota
    or it cannot be read. cgroup v2: `cpu.max` ("quota period" or "max period"); v1: `cpu/cpu.cfs_quota_us` over
    `cpu/cpu.cfs_period_us` (-1: none)."""
    try:
        if (root / "cpu.max").is_file():
            quota, period = (root / "cpu.max").read_text().split()[:2]
        elif (root / "cpu" / "cpu.cfs_quota_us").is_file():
            quota = (root / "cpu" / "cpu.cfs_quota_us").read_text().strip()
            period = (root / "cpu" / "cpu.cfs_period_us").read_text().strip()
        else:
            return None
        if quota == "max" or int(quota) <= 0:
            return None
        return max(1, math.ceil(int(quota) / int(period)))
    except (OSError, ValueError, ZeroDivisionError):  # an unreadable or unexpected file: no quota known
        return None


def usable_cpus() -> int:
    """The CPUs this process may use: the fewest of the machine's, its affinity (`os.sched_getaffinity`, where it
    exists) and a container's quota (`cgroup_cpu_limit`)."""
    counts = [os.cpu_count() or 1]
    if hasattr(os, "sched_getaffinity"):
        counts.append(len(os.sched_getaffinity(0)))
    quota = cgroup_cpu_limit()
    if quota is not None:
        counts.append(quota)
    return max(1, min(counts))


def worker_count() -> int:
    """`ISR_FORGE_WORKERS` when set (a whole number of at least 1), else the usable CPUs up to MAX_DEFAULT_WORKERS."""
    text = os.environ.get(WORKERS_ENV)
    if text is None:
        return min(usable_cpus(), MAX_DEFAULT_WORKERS)
    try:
        count = int(text)
    except ValueError as exc:
        raise ValueError(f"{WORKERS_ENV} must be a whole number of at least 1, got {text!r}") from exc
    if count < 1:
        raise ValueError(f"{WORKERS_ENV} must be a whole number of at least 1, got {text!r}")
    return count


@dataclass(frozen=True)
class Outcome(Generic[R]):
    """What one candidate came to: its value, or the exception it raised (`result` raises it again)."""

    value: Optional[R] = None
    error: Optional[BaseException] = None
    records: tuple[logging.LogRecord, ...] = ()  # a worker's log records, replayed when the walk reaches the job

    def result(self) -> R:
        if self.error is not None:
            raise self.error
        return self.value  # type: ignore[return-value]


@dataclass
class _Pool:
    """The process's one pool, and what it was started with."""

    executor: ProcessPoolExecutor
    workers: int
    pid: int  # the process that started it (a forked child must not use its parent's pool)
    holders: int = 0  # the closures (`PoolScope`) that have queued jobs on it and not ended


_POOL_LOCK: Final[threading.Lock] = threading.Lock()
_POOL: Optional[_Pool] = None


def _held_pool(workers: int) -> ProcessPoolExecutor:
    """The shared pool, held by one more closure: started now if there is none. A count asked for that differs from
    the running pool's (tests only) replaces it only when no closure holds it (review of fix round 1, N1: replacing a
    held pool made its closure's next job fail); until then the running pool serves the new closure too."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None and _POOL.pid != os.getpid():
            _POOL = None
        if _POOL is not None and _POOL.workers != workers and _POOL.holders == 0:
            _POOL.executor.shutdown(wait=False)  # it finishes what it was given, then ends
            _POOL = None
        if _POOL is None:
            executor = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context(START_METHOD),
                                           initializer=end_with_parent)
            _POOL = _Pool(executor, workers, os.getpid())
        _POOL.holders += 1
        return _POOL.executor


def _unheld(executor: Executor) -> None:
    """A closure that held `executor` has ended."""
    with _POOL_LOCK:
        if _POOL is not None and _POOL.executor is executor:
            _POOL.holders = max(0, _POOL.holders - 1)


def shared_pool() -> Optional[Executor]:
    """The process's pool when one is running (None before the first job that needs one)."""
    pool = _POOL
    return None if pool is None or pool.pid != os.getpid() else pool.executor


def _let_go(executor: Executor) -> None:
    """Forget a broken pool (the next closure starts a fresh one)."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None and _POOL.executor is executor:
            _POOL = None
    executor.shutdown(wait=False, cancel_futures=True)


def shut_down_pool() -> None:
    """Stop the shared pool: its queued jobs are cancelled, the running ones finish. Run at the process's exit."""
    global _POOL
    with _POOL_LOCK:
        pool, _POOL = _POOL, None
    if pool is not None and pool.pid == os.getpid():
        pool.executor.shutdown(wait=True, cancel_futures=True)


atexit.register(shut_down_pool)


@dataclass
class PoolScope:
    """One closure's use of the shared pool: the jobs it queued, cancelled at its end if they have not started."""

    workers: int
    executor: Optional[Executor] = None  # the shared pool, once this closure has queued a job on it
    futures: list[Future] = field(default_factory=list)
    is_broken: bool = False  # a worker died: the rest of the scope runs here

    def submit(self, fn: Callable[..., object], *args: object) -> Future:
        """Queue a job; RuntimeError when the pool no longer takes jobs (shut down from outside), and the next job
        asks for the shared pool afresh."""
        if self.executor is None:
            self.executor = _held_pool(self.workers)
        try:
            future = self.executor.submit(fn, *args)
        except RuntimeError:
            self._let_pool_go()
            raise
        self.futures = [*(f for f in self.futures if not f.done()), future]
        return future

    def _let_pool_go(self) -> None:
        if self.executor is not None:
            _unheld(self.executor)
            self.executor = None

    def release(self) -> None:
        """Cancel this closure's jobs that have not started; running ones are left to finish, not waited for."""
        for future in self.futures:
            future.cancel()
        self.futures = []
        self._let_pool_go()

    def broke(self, exc: BaseException) -> None:
        """A worker died: the rest of this closure runs here, and the pool is let go (the next closure starts one)."""
        if not self.is_broken:
            logger.warning("the worker pool broke (%s); this closure's work runs in this process", exc)
        self.is_broken = True
        if self.executor is not None:
            _let_go(self.executor)


_SCOPE: contextvars.ContextVar[Optional[PoolScope]] = contextvars.ContextVar("worker_pool_scope", default=None)


@contextlib.contextmanager
def pool_scope() -> Iterator[PoolScope]:
    """The work inside this block (one closure) may use the shared pool; its jobs not yet started are cancelled at the
    end, also on error."""
    scope = PoolScope(worker_count())
    token = _SCOPE.set(scope)
    try:
        yield scope
    finally:
        _SCOPE.reset(token)
        scope.release()


def _call(fn: Callable[[A], R], arg: A) -> Outcome[R]:
    try:
        return Outcome(value=fn(arg))
    except Exception as exc:  # noqa: BLE001 - handed back to the caller's replay, which raises it where it belongs
        return Outcome(error=exc)


class Job(Generic[R]):
    """One candidate in the pool. Nothing waits for it until it is read: `result` is the walk reaching it (its worker's
    log records are replayed then, once); `returned` peeks at what the worker sent back without running anything
    here or replaying. A job that did not come back whole (it did not pickle, was cancelled, or the pool broke) runs
    here when read, in the walk's order."""

    def __init__(self, scope: "PoolScope", fn: Callable[[A], R], item: A, future: Optional[Future]) -> None:
        self._scope, self._fn, self._item, self._future = scope, fn, item, future
        self._outcome: Optional[Outcome[R]] = None
        self._is_replayed = False

    def returned(self) -> Optional[Outcome[R]]:
        if self._future is None:
            return None
        try:
            answer: Optional[Returned[R]] = self._future.result()
        except BrokenProcessPool as exc:
            self._scope.broke(exc)
            return None
        except (CancelledError, Exception) as exc:  # noqa: BLE001 - a transport failure, not the job's own
            logger.warning("a worker's job did not come back (%s); it runs in this process", exc)
            return None
        if answer is None:
            return None
        error = None if answer.error is None else rebuilt(answer.error)
        return Outcome(value=answer.value, error=error, records=answer.records)

    def outcome(self) -> Outcome[R]:
        if self._outcome is None:
            self._outcome = self.returned() or _call(self._fn, self._item)
        return self._outcome

    @property
    def value(self) -> Optional[R]:
        return self.outcome().value

    @property
    def error(self) -> Optional[BaseException]:
        return self.outcome().error

    def result(self) -> R:
        outcome = self.outcome()
        if not self._is_replayed:
            self._is_replayed = True
            replay(outcome.records)
        return outcome.result()


class _Here(Job[R]):
    """A job that runs here, when read (one worker, a broken pool): only the jobs the walk reaches run."""

    def __init__(self, fn: Callable[[A], R], item: A) -> None:
        self._fn, self._item, self._future = fn, item, None
        self._outcome, self._is_replayed = None, False

    def returned(self) -> Optional[Outcome[R]]:
        return None


def outcomes_in_order(fn: Callable[[A], R], args: Iterable[A]) -> list[Job[R]]:
    """`fn` (a module-level function) on each argument, each value or exception in the arguments' order: queued on
    the shared pool when the scope has two workers or more and there are two arguments or more, else run here when
    read. Read them in the sequential walk's order and stop when it stops: nothing waits for the rest."""
    items = list(args)
    scope = _SCOPE.get()
    if scope is None or scope.workers < 2 or len(items) < 2 or scope.is_broken:
        return [_Here(fn, item) for item in items]
    level = lowest_level()
    try:
        return [Job(scope, fn, item, scope.submit(run_job, fn, item, level)) if _travels(fn, item)
                else _Here(fn, item) for item in items]
    except BrokenProcessPool as exc:
        scope.broke(exc)
        return [_Here(fn, item) for item in items]
    except RuntimeError as exc:  # the pool was shut down under this closure: these jobs run here (N1)
        logger.warning("the worker pool takes no more jobs (%s); these run in this process", exc)
        return [_Here(fn, item) for item in items]


def _travels(fn: Callable[[A], R], item: A) -> bool:
    """Whether the job pickles (checked here: a job that does not would fail in the pool's feeder thread)."""
    try:
        pickle.dumps((fn, item))
    except Exception:  # noqa: BLE001 - any failure to pickle: the job runs here
        return False
    return True


def active_workers() -> int:
    """The current scope's worker count; 1 outside a scope (the work then runs here, in order)."""
    scope = _SCOPE.get()
    return 1 if scope is None else scope.workers
