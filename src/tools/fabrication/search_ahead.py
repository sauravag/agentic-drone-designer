"""The pod searches looked ahead in worker processes, on the SAME path as the sequential search (Task 13n, step 4).

A bisection evaluates the next few levels of its own tree at once (every midpoint the sequential loop could visit
from here, as many as the workers can take), then walks the tree exactly as the sequential loop does: the same
midpoints, computed by the same expression, taken in the same order, so its result is the sequential result. A
stepping search evaluates the next steps at once and takes the first that passes in order. A check that raised is
raised again when the walk reaches it, and only then: a node the sequential path never visits cannot fail the search.
Only the checks the walk reaches are waited for, and only their worker log records are replayed (fix round 1): the
rest are left to the pool. With one worker (or outside a closure's pool) both are the plain sequential loops. `passes` must be picklable (a
module-level function, or a partial of one, on picklable data).
"""

import math
from collections.abc import Callable, Sequence
from typing import Optional

from src.tools.parallel import Job, active_workers, outcomes_in_order


def _levels(workers: int) -> int:
    """How many levels of a bisection tree the workers take at once: 2^levels - 1 midpoints."""
    return max(1, int(math.log2(workers + 1)))


def _tree(lo: float, hi: float, tolerance: float, levels: int) -> list[float]:
    """Every midpoint the sequential loop could visit in its next `levels` steps from (lo, hi)."""
    nodes: list[float] = []
    frontier: list[tuple[float, float]] = [(lo, hi)]
    for _ in range(levels):
        deeper: list[tuple[float, float]] = []
        for a, b in frontier:
            if b - a > tolerance:
                mid = 0.5 * (a + b)
                nodes.append(mid)
                deeper += [(a, mid), (mid, b)]
        frontier = deeper
    return nodes


def bisect(passes: Callable[[float], bool], lo: float, hi: float, tolerance: float) -> float:
    """`kit_pod._bisect`: the smallest passing value to `tolerance`, `lo` failing and `hi` passing."""
    workers = active_workers()
    if workers < 2:
        while hi - lo > tolerance:
            mid = 0.5 * (lo + hi)
            lo, hi = (lo, mid) if passes(mid) else (mid, hi)
        return hi
    known: dict[float, Job[bool]] = {}
    while hi - lo > tolerance:
        mid = 0.5 * (lo + hi)
        if mid not in known:
            nodes = _tree(lo, hi, tolerance, _levels(workers))
            known.update(zip(nodes, outcomes_in_order(passes, nodes)))
        lo, hi = (lo, mid) if known[mid].result() else (mid, hi)
    return hi


def first_passing(passes: Callable[[float], bool], steps: Sequence[float]) -> Optional[int]:
    """The index of the first of `steps` that passes, in order (None when none does), evaluating as many at once as
    there are workers."""
    workers = active_workers()
    if workers < 2:
        return next((i for i, step in enumerate(steps) if passes(step)), None)
    for start in range(0, len(steps), workers):
        chunk = steps[start:start + workers]
        for offset, outcome in enumerate(outcomes_in_order(passes, chunk)):
            if outcome.result():
                return start + offset
    return None
