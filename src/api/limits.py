"""A sliding-window rate limiter (one global bucket: the app has a single user)."""
import threading
import time
from collections import deque
from typing import Callable, Deque, Final

PARSE_CALLS_PER_MINUTE: Final[int] = 20
CHAT_CALLS_PER_MINUTE: Final[int] = 20
MINUTE_S: Final[float] = 60.0


class RateLimiter:
    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit: int = limit
        self._window_s: float = window_s
        self._clock: Callable[[], float] = clock
        self._calls: Deque[float] = deque()
        self._lock: threading.Lock = threading.Lock()

    def allow(self) -> bool:
        """True (and the call is counted) when fewer than `limit` calls were allowed in the last window."""
        now: float = self._clock()
        with self._lock:
            while self._calls and now - self._calls[0] >= self._window_s:
                self._calls.popleft()
            if len(self._calls) >= self._limit:
                return False
            self._calls.append(now)
            return True
