"""One piece of slow side work at a time per key (a run's chat, or the server's one explore). Kept free of Streamlit."""
import threading
from concurrent.futures import Future
from typing import Callable, TypeVar

from src.api.jobs import JobManager

T = TypeVar("T")


class RunGate:
    """The keys with work in flight: `claim` is False when the key already has some."""

    def __init__(self) -> None:
        self._lock: threading.Lock = threading.Lock()
        self._claimed: set[str] = set()

    def claim(self, key: str) -> bool:
        with self._lock:
            if key in self._claimed:
                return False
            self._claimed.add(key)
            return True

    def release(self, key: str) -> None:
        with self._lock:
            self._claimed.discard(key)


def submit_gated(jobs: JobManager, gate: RunGate, key: str, fn: Callable[[], T]) -> "Future[T]":
    """Queue `fn` on the side pool for a `key` the caller has claimed. The claim is released when the pool's work ends
    (done, failed or cancelled), not when the request does, so a dropped connection cannot let a second piece of work
    overlap the first."""
    try:
        future: Future[T] = jobs.run_side(fn)
    except BaseException:
        gate.release(key)
        raise
    future.add_done_callback(lambda _done: gate.release(key))
    return future
