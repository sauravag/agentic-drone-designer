"""Independent work in worker processes, with results identical to the sequential run (Task 13n, step 4).

One pool per closure (`pool_scope`), started only when there is work for two workers or more and always shut down,
also on error. `outcomes_in_order` runs a module-level function on each argument and hands back, in the arguments'
order, each value or the exception it raised, so the caller replays its sequential decision over them and raises a
refusal exactly where the sequential code would. Workers receive and return plain (picklable) data only.

The worker count is one setting, `ISR_FORGE_WORKERS` (1: fully sequential, which the test suite uses unless a test
asks otherwise); by default the machine's cores, capped at MAX_DEFAULT_WORKERS. The start method is "spawn" on every
platform: it is macOS's default, and on Linux a fork of a process that has loaded OpenCascade, casadi and numpy's
thread pools may copy a held lock into the child; spawn starts each worker clean (each opens its own SQLite
connection and fills its own module caches). Spawn imports the parent's main script in each worker, so a script that
runs closures must guard its entry point (`if __name__ == "__main__":`; the app's are). Where a pool breaks anyway
(an unguarded script, a worker killed), the work runs here, in order, with a warning: the same results, sequentially.
"""

import contextlib
import contextvars
import logging
import multiprocessing
import os
import pickle
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Executor, Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing.connection import wait as wait_for
from dataclasses import dataclass
from typing import Final, Generic, Optional, TypeVar

logger: logging.Logger = logging.getLogger(__name__)

WORKERS_ENV: Final[str] = "ISR_FORGE_WORKERS"
MAX_DEFAULT_WORKERS: Final[int] = 8  # a shared machine: leave cores to the rest
START_METHOD: Final[str] = "spawn"
PARENT_POLL_S: Final[float] = 1.0  # how often a worker also checks that its parent's process id has not changed
PARENT_GONE_EXIT_CODE: Final[int] = 70  # a worker that ends because its parent is gone (EX_SOFTWARE)

A = TypeVar("A")
R = TypeVar("R")


def worker_count() -> int:
    """`ISR_FORGE_WORKERS` when set (a whole number of at least 1), else the machine's cores up to
    MAX_DEFAULT_WORKERS."""
    text = os.environ.get(WORKERS_ENV)
    if text is None:
        return max(1, min(os.cpu_count() or 1, MAX_DEFAULT_WORKERS))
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

    def result(self) -> R:
        if self.error is not None:
            raise self.error
        return self.value  # type: ignore[return-value]


@dataclass
class PoolScope:
    """One closure's pool: none until first needed; shut down when the scope ends."""

    workers: int
    executor: Optional[Executor] = None
    is_shut_down: bool = False
    is_broken: bool = False  # a worker died: the rest of the scope runs here

    def pool(self) -> Executor:
        if self.executor is None:
            self.executor = ProcessPoolExecutor(max_workers=self.workers,
                                                mp_context=multiprocessing.get_context(START_METHOD),
                                                initializer=end_with_parent)
        return self.executor

    def shut_down(self) -> None:
        if self.executor is not None:
            self.executor.shutdown(wait=True, cancel_futures=True)
        self.is_shut_down = True


def end_with_parent() -> None:
    """Each worker's initializer (fix round 1, I1): a daemon thread that ends the worker as soon as its parent is gone,
    however the parent ended (SIGKILL included, which no handler in the parent can catch).

    The worker waits on its parent sentinel (`multiprocessing.parent_process().sentinel`): with spawn, on macOS and
    Linux alike, that is the read end of the pipe the parent sent the worker's start-up data down, whose write end
    only the parent holds, so it reads end-of-file the moment the parent's process ends. The pool's own queues do not
    serve: every worker holds their write ends too, so a worker blocked on them never sees its parent go. As a
    second guard the thread also checks, every PARENT_POLL_S, that the worker's parent process id has not changed
    (an orphan is adopted by PID 1 or by a container's subreaper). Once the workers are gone, multiprocessing's
    resource tracker reads end-of-file on its own pipe and ends too."""
    parent = multiprocessing.parent_process()
    if parent is None:  # not a spawned worker (a test calling it directly): nothing to watch
        return
    threading.Thread(target=_watch_parent, args=(parent.sentinel, os.getppid()), name="parent-watch",
                     daemon=True).start()


def _watch_parent(sentinel: int, parent_pid: int) -> None:
    while not wait_for([sentinel], timeout=PARENT_POLL_S) and os.getppid() == parent_pid:
        pass
    os._exit(PARENT_GONE_EXIT_CODE)  # no clean-up: the parent that would collect this worker's results is gone


_SCOPE: contextvars.ContextVar[Optional[PoolScope]] = contextvars.ContextVar("worker_pool_scope", default=None)


@contextlib.contextmanager
def pool_scope() -> Iterator[PoolScope]:
    """A pool for the work inside this block (one closure), started lazily and always shut down."""
    scope = PoolScope(worker_count())
    token = _SCOPE.set(scope)
    try:
        yield scope
    finally:
        _SCOPE.reset(token)
        scope.shut_down()


def _call(fn: Callable[[A], R], arg: A) -> Outcome[R]:
    try:
        return Outcome(value=fn(arg))
    except Exception as exc:  # noqa: BLE001 - handed back to the caller's replay, which raises it where it belongs
        return Outcome(error=exc)


def _call_in_worker(fn: Callable[[A], R], arg: A) -> Optional[Outcome[R]]:
    """`_call` in a worker; None when its outcome does not pickle (the parent then runs that item itself, so the
    exception it meets is the real one)."""
    outcome = _call(fn, arg)
    try:
        pickle.dumps(outcome)
    except Exception:  # noqa: BLE001 - any failure to pickle: run it in the parent instead
        return None
    return outcome


def outcomes_in_order(fn: Callable[[A], R], args: Iterable[A]) -> list[Outcome[R]]:
    """`fn` (a module-level function) on each argument, each value or exception in the arguments' order: in the
    scope's pool when there is one with two workers or more and two arguments or more, else here, one after the
    other."""
    items = list(args)
    scope = _SCOPE.get()
    if scope is None or scope.workers < 2 or len(items) < 2 or scope.is_broken:
        return [_call(fn, item) for item in items]
    try:
        futures = [scope.pool().submit(_call_in_worker, fn, item) if _travels(fn, item) else None for item in items]
        return [_received(future) or _call(fn, item) for future, item in zip(futures, items)]
    except BrokenProcessPool as exc:
        logger.warning("the worker pool broke (%s); this closure's work runs in this process", exc)
        scope.is_broken = True
        return [_call(fn, item) for item in items]


def _travels(fn: Callable[[A], R], item: A) -> bool:
    """Whether the job pickles (checked here: a job that does not would fail in the pool's feeder thread)."""
    try:
        pickle.dumps((fn, item))
    except Exception:  # noqa: BLE001 - any failure to pickle: the job runs here
        return False
    return True


def _received(future: Optional[Future]) -> Optional[Outcome[R]]:
    """The worker's outcome; None (the job then runs here) when it never went, or did not come back whole."""
    if future is None:
        return None
    try:
        return future.result()
    except BrokenProcessPool:
        raise
    except Exception as exc:  # noqa: BLE001 - a transport failure, not the job's own: it runs here
        logger.warning("a worker's job did not come back (%s); it runs in this process", exc)
        return None


def active_workers() -> int:
    """The current scope's worker count; 1 outside a scope (the work then runs here, in order)."""
    scope = _SCOPE.get()
    return 1 if scope is None else scope.workers
