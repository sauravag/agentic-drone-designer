"""The mass fixed point's root find when the damped iteration does not settle (Task 13j fix round 1).

A probe maps an assumed take-off mass to (residual, evaluation), the residual being computed mass - assumed mass.
- `bracket`: from a start point, step in the residual's direction, the first step the size of the residual and each
  next one doubled, until the residual changes sign. A trial mass the design cannot be evaluated at (a `walls`
  refusal, e.g. no stock spar) is a wall: the step is halved back toward the last mass that could be evaluated. A
  `fatal` refusal (the mass spiral) ends the search.
- `root_or_jump`: the root between a positive and a negative point. Where the residual jumps across zero (a discrete
  part choice), there is no root: the side whose computed mass is at or below its assumed mass is kept (the aircraft
  is sized for at least what it weighs), and a note gives both masses of both sides. A wall inside the bracket (fix
  round 2) is stepped back from toward the negative point, as `bracket` does; a sign change across the wall is kept
  like a jump, the negative side, with a note.
- `Walls` (fix round 2): the damped iteration's nearest refused masses on either side of the last mass it could
  evaluate. A trial past one is moved halfway to it instead of being refused again; a wall pinned down within the
  tolerance while the residual still points at it ends the sizing with its refusal.
"""

from dataclasses import dataclass, replace
from typing import Any, Callable, Final, Optional

from scipy.optimize import brentq

Probe = Callable[[float], tuple[float, Any]]
Point = tuple[float, float, Any]  # (assumed mass, residual, evaluation)

ROOT_ABS_TOL_KG: Final[float] = 1e-12  # brentq's absolute tolerance on the mass
MAX_STEPS: Final[int] = 60
MAX_ROOT_ITERATIONS: Final[int] = 1_000
JUMP_TOL_KG: Final[float] = 1e-9  # a jump is pinned down to this width
MIN_STEP_KG: Final[float] = 1e-9  # a wall no step this small gets past ends the search
JUMP_NOTE: Final[str] = (
    "no take-off mass closes exactly: a part choice changes at {at:.4f} kg (assumed {pos_in:.4f} kg -> computed "
    "{pos_out:.4f} kg; assumed {neg_in:.4f} kg -> computed {neg_out:.4f} kg). The side whose computed mass is not above "
    "its assumed mass is kept: sized at {neg_in:.4f} kg, it weighs {neg_out:.4f} kg")
WALL_NOTE: Final[str] = (
    "no take-off mass closes exactly: the masses between {pos_in:.4f} kg and {neg_in:.4f} kg cannot be evaluated "
    "({reason}), and the residual changes sign across them (assumed {pos_in:.4f} kg -> computed {pos_out:.4f} kg). The "
    "side whose computed mass is not above its assumed mass is kept: sized at {neg_in:.4f} kg, it weighs "
    "{neg_out:.4f} kg")


class NoBracketError(RuntimeError):
    """No sign change of the residual was found within the limits (the message says where it stopped). `upward`: the
    search was going up in mass (a spiral), else down (a collapse)."""

    def __init__(self, message: str, upward: bool) -> None:
        super().__init__(message)
        self.upward = upward


def _sign_changes(a: float, b: float) -> bool:
    return (a > 0.0) != (b > 0.0) or a == 0.0 or b == 0.0


def bracket(probe: Probe, start: float, low: float, high: float, walls: tuple[type[Exception], ...],
            fatal: tuple[type[Exception], ...] = ()) -> tuple[Point, Point]:
    """(positive point, negative point) around a sign change of the residual, searched from `start` within
    [low, high]. NoBracketError when none is found; a `fatal` exception passes through; a wall that no step gets past
    is raised as it came."""
    residual, evaluation = probe(start)
    last: Point = (start, residual, evaluation)
    step: float = max(abs(residual), MIN_STEP_KG)
    for _ in range(MAX_STEPS):
        direction: float = 1.0 if last[1] > 0.0 else -1.0
        trial: float = last[0] + direction * step
        if not low <= trial <= high:
            raise NoBracketError(f"no take-off mass root between {low:g} and {high:g} kg (stopped at {last[0]:.4f} kg)",
                                 direction > 0.0)
        try:
            r, ev = probe(trial)
        except fatal:
            raise
        except walls:
            step /= 2.0  # back toward the last mass that could be evaluated
            if step < MIN_STEP_KG:
                raise
            continue
        point: Point = (trial, r, ev)
        if _sign_changes(last[1], r):
            return (last, point) if last[1] > 0.0 else (point, last)
        last, step = point, step * 2.0
    raise NoBracketError(f"no take-off mass root bracketed in {MAX_STEPS} steps (stopped at {last[0]:.4f} kg)",
                         last[1] > 0.0)


def root_or_jump(probe: Probe, positive: Point, negative: Point, rel_tol: float,
                 walls: tuple[type[Exception], ...] = (), fatal: tuple[type[Exception], ...] = ()
                 ) -> tuple[Any, Optional[str]]:
    """The evaluation at the root between the two points and None; at a jump with no root, the negative side's
    evaluation and JUMP_NOTE. A `walls` refusal inside the bracket: `_bisect_past_walls`."""
    try:
        root: float = brentq(lambda m: probe(m)[0], min(positive[0], negative[0]), max(positive[0], negative[0]),
                             xtol=ROOT_ABS_TOL_KG, rtol=rel_tol, maxiter=MAX_ROOT_ITERATIONS)
    except fatal:
        raise
    except walls:
        return _bisect_past_walls(probe, positive, negative, rel_tol, walls, fatal)
    residual, evaluation = probe(root)
    if abs(residual) <= rel_tol * root:
        return evaluation, None
    pos, neg = positive, negative
    for _ in range(MAX_ROOT_ITERATIONS):  # pin the jump down: the last points on either side
        if abs(pos[0] - neg[0]) <= JUMP_TOL_KG:
            break
        mid: float = 0.5 * (pos[0] + neg[0])
        r, ev = probe(mid)
        if abs(r) <= rel_tol * mid:
            return ev, None
        pos, neg = ((mid, r, ev), neg) if r > 0.0 else (pos, (mid, r, ev))
    return neg[2], _jump_note(pos, neg)


def _jump_note(pos: Point, neg: Point) -> str:
    return JUMP_NOTE.format(at=0.5 * (pos[0] + neg[0]), pos_in=pos[0], pos_out=pos[0] + pos[1], neg_in=neg[0],
                            neg_out=neg[0] + neg[1])


def _toward(probe: Probe, mass: float, target: Point, walls: tuple[type[Exception], ...],
            fatal: tuple[type[Exception], ...]) -> tuple[Optional[Point], Optional[Exception]]:
    """The first mass that can be evaluated, halving back from `mass` toward `target` (as `bracket` steps back), and
    the last refusal met; no point when none is found farther than JUMP_TOL_KG from the target."""
    refusal: Optional[Exception] = None
    while abs(mass - target[0]) > JUMP_TOL_KG:
        try:
            r, ev = probe(mass)
            return (mass, r, ev), refusal
        except fatal:
            raise
        except walls as exc:
            refusal = exc
            mass = 0.5 * (mass + target[0])
    return None, refusal


def _bisect_past_walls(probe: Probe, positive: Point, negative: Point, rel_tol: float,
                       walls: tuple[type[Exception], ...],
                       fatal: tuple[type[Exception], ...]) -> tuple[Any, Optional[str]]:
    """Bisection where a refused midpoint is stepped back from toward the negative point. When the wall reaches the
    negative point (no evaluable mass between them), the negative point is kept with WALL_NOTE."""
    pos, neg = positive, negative
    reason: str = ""
    for _ in range(MAX_ROOT_ITERATIONS):
        if abs(pos[0] - neg[0]) <= JUMP_TOL_KG:
            return neg[2], _jump_note(pos, neg)
        point, refusal = _toward(probe, 0.5 * (pos[0] + neg[0]), neg, walls, fatal)
        reason = str(refusal) if refusal is not None else reason
        if point is None:
            return neg[2], WALL_NOTE.format(pos_in=pos[0], pos_out=pos[0] + pos[1], neg_in=neg[0],
                                            neg_out=neg[0] + neg[1], reason=reason)
        if abs(point[1]) <= rel_tol * point[0]:
            return point[2], None
        pos, neg = (point, neg) if point[1] > 0.0 else (pos, point)
    return neg[2], _jump_note(pos, neg)


@dataclass(frozen=True)
class Walls:
    """The nearest refused mass above and below the last mass the damped iteration could evaluate (with the refusal)."""
    above: Optional[tuple[float, Exception]] = None
    below: Optional[tuple[float, Exception]] = None

    def refused(self, trial: float, feasible: float, refusal: Exception) -> "Walls":
        if trial > feasible:
            keep = self.above is None or trial < self.above[0]
            return replace(self, above=(trial, refusal)) if keep else self
        keep = self.below is None or trial > self.below[0]
        return replace(self, below=(trial, refusal)) if keep else self

    def evaluated(self, mass: float) -> "Walls":
        """A mass evaluated past a wall: that wall no longer bounds the iteration (walls need not be monotone)."""
        return Walls(self.above if self.above is not None and self.above[0] > mass else None,
                     self.below if self.below is not None and self.below[0] < mass else None)

    def next_trial(self, mass: float, trial: float, rel_tol: float) -> float:
        """`trial`, or halfway to the wall it would reach or pass. When that wall is within `rel_tol` of `mass`, its
        refusal is raised: the residual still points at a wall there is no room left before."""
        wall = self.above if trial > mass else self.below
        if wall is None or (trial < wall[0] if trial > mass else trial > wall[0]):
            return trial
        if abs(wall[0] - mass) <= rel_tol * mass:
            raise wall[1]
        return 0.5 * (mass + wall[0])
