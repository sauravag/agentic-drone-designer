"""What runs inside a closure's worker processes (`parallel`), and what the parent needs to read their answers back.

A worker ends with its parent (`end_with_parent`, fix round 1 I1). A job's log records are kept with its answer, not
printed by the worker (`run_job`); the parent replays them only when its sequential walk reaches that job
(`replay`), so a speculative job the walk never visits logs nothing, as in the sequential run (M1). A job's exception
comes back with its cause chain and the worker's traceback as a note, as far as they pickle (`Link`, M2).
"""

import copy
import logging
import multiprocessing
import os
import pickle
import threading
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from multiprocessing.connection import wait as wait_for
from typing import Final, Generic, Optional, TypeVar

PARENT_POLL_S: Final[float] = 1.0  # how often a worker also checks that its parent's process id has not changed
PARENT_GONE_EXIT_CODE: Final[int] = 70  # a worker that ends because its parent is gone (EX_SOFTWARE)
MAX_CHAIN_LINKS: Final[int] = 32  # causes and contexts carried back with one exception
WORKER_TRACEBACK_NOTE: Final[str] = "raised in worker process {pid}:\n{text}"

A = TypeVar("A")
R = TypeVar("R")


# ------------------------------------------------------------------ the worker ends with its parent (I1)
def end_with_parent() -> None:
    """Each worker's initializer: a daemon thread that ends the worker as soon as its parent is gone, however the
    parent ended (SIGKILL included, which no handler in the parent can catch).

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


# ------------------------------------------------------------------ the cause chain (M2)
@dataclass(frozen=True)
class Link:
    """One exception of a chain with its cause and context, which pickling an exception alone drops."""

    error: BaseException
    cause: Optional["Link"] = None
    context: Optional["Link"] = None
    suppress_context: bool = False


def _pickles(value: object) -> bool:
    try:
        pickle.dumps(value)
    except Exception:  # noqa: BLE001 - any failure to pickle
        return False
    return True


def chain_of(error: Optional[BaseException]) -> Optional[Link]:
    """`error` with its causes and contexts, each kept only if it pickles (a link that does not ends that branch).
    An exception met twice (a context that is also the cause) is one link, so one pickling keeps it shared."""
    return _chain(error, {}, 0)


def _chain(error: Optional[BaseException], seen: dict[int, Optional[Link]], links: int) -> Optional[Link]:
    if error is None or links >= MAX_CHAIN_LINKS:
        return None
    if id(error) not in seen:
        seen[id(error)] = None  # a cycle ends here
        seen[id(error)] = None if not _pickles(error) else Link(
            error, _chain(error.__cause__, seen, links + 1), _chain(error.__context__, seen, links + 1),
            error.__suppress_context__)
    return seen[id(error)]


def rebuilt(link: Link) -> BaseException:
    """The exception of `link` with its cause and context set again (in the parent, after unpickling)."""
    error = link.error
    error.__cause__ = None if link.cause is None else rebuilt(link.cause)
    error.__context__ = None if link.context is None else rebuilt(link.context)
    error.__suppress_context__ = link.suppress_context
    return error


def _note_traceback(error: Optional[BaseException], links: int = 0) -> None:
    """Add the worker's traceback of `error` and its chain as a note (a traceback object does not pickle)."""
    if error is None or links >= MAX_CHAIN_LINKS or error.__traceback__ is None:
        return
    text = "".join(traceback.format_exception(type(error), error, error.__traceback__, chain=False))
    error.add_note(WORKER_TRACEBACK_NOTE.format(pid=os.getpid(), text=text))
    error.__traceback__ = None
    _note_traceback(error.__cause__, links + 1)
    _note_traceback(error.__context__, links + 1)


# ------------------------------------------------------------------ log records carried back (M1)
class _Kept(logging.Handler):
    """Keeps a job's log records, made picklable (their message formatted, as `QueueHandler.prepare` does)."""

    def __init__(self) -> None:
        super().__init__(logging.NOTSET)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        kept = copy.copy(record)
        kept.msg, kept.args = record.getMessage(), None
        if record.exc_info:
            kept.exc_text = logging.Formatter().formatException(record.exc_info)
        kept.exc_info = None
        self.records.append(kept)


def lowest_level() -> int:
    """The lowest level any logger in this (the parent) process lets through: what a worker keeps."""
    levels = [logging.getLogger().getEffectiveLevel()]
    levels += [found.level for found in list(logging.Logger.manager.loggerDict.values())
               if isinstance(found, logging.Logger) and found.level != logging.NOTSET]
    return min(levels)


def replay(records: Iterable[logging.LogRecord]) -> None:
    """A worker's records, handled here by their own loggers as if logged here."""
    for record in records:
        owner = logging.getLogger(record.name)
        if owner.isEnabledFor(record.levelno):
            owner.handle(record)


# ------------------------------------------------------------------ one job
@dataclass(frozen=True)
class Returned(Generic[R]):
    """A worker's answer to one job: its value, or its exception with the cause chain; and its log records."""

    value: Optional[R]
    error: Optional[Link]
    records: tuple[logging.LogRecord, ...]


def run_job(fn: Callable[[A], R], arg: A, level: int) -> Optional[Returned[R]]:
    """`fn(arg)` in a worker, its records at `level` and above kept; None when the answer does not pickle (the parent
    then runs that item itself, so the exception it meets is the real one)."""
    kept, root = _Kept(), logging.getLogger()
    before = root.level
    root.addHandler(kept)
    root.setLevel(level)
    try:
        try:
            value, error = fn(arg), None
        except Exception as exc:  # noqa: BLE001 - handed back to the parent's walk, which raises it where it belongs
            value, error = None, exc
    finally:
        root.removeHandler(kept)
        root.setLevel(before)
    _note_traceback(error)
    link = chain_of(error)
    if error is not None and link is None:
        return None
    returned = Returned(value, link, tuple(kept.records))
    return returned if _pickles(returned) else None
