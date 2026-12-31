"""What one as-built closure does not repeat (Task 13n, step 3).

The root step probes the start root by sizing exactly what the closure's first pass sized, and the full pass at the
root it finds sizes exactly what that root's probe sized (closure-profile.md: 2 repeats per closure). Within one
closure (`closure_scope`), a sizing on no built mass and no kit model is therefore kept by its inputs' key and handed
out again as a fresh copy; the price folder is looked at once (`price_list.frozen_file_state`). Outside a closure
nothing is kept. Context variables, so concurrent closures each have their own.
"""

import contextlib
import contextvars
from collections.abc import Callable, Iterator
from typing import Any, Optional, TypeVar

from src.tools.cost.price_list import frozen_file_state

A = TypeVar("A")
B = TypeVar("B")

_SIZED: contextvars.ContextVar[Optional[dict[str, tuple[Any, Any]]]] = contextvars.ContextVar(
    "closure_sized_memo", default=None)


@contextlib.contextmanager
def closure_scope() -> Iterator[None]:
    """One closure: first-pass sizings are reused by key, the price folder is read once."""
    token = _SIZED.set({})
    try:
        with frozen_file_state():
            yield
    finally:
        _SIZED.reset(token)


def sized_once(key: str, compute: Callable[[], tuple[A, B]], fresh: Callable[[Any], Any]) -> tuple[A, B]:
    """`compute()` once per `key` within a closure, every later call a fresh copy of it (`fresh`); outside one,
    `compute()`. A refusal is not kept (it is raised again on the next call, by the same deterministic sizing)."""
    memo = _SIZED.get()
    if memo is None:
        return compute()
    if key in memo:
        first, second = memo[key]
        return fresh(first), fresh(second)
    first, second = compute()
    memo[key] = (fresh(first), fresh(second))
    return first, second
