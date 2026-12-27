"""The mass fixed point's root find when the damped iteration does not settle (Task 13j fix round 1).

A probe maps an assumed take-off mass to (residual, evaluation), the residual being computed mass - assumed mass.
- `bracket`: from a start point, step in the residual's direction, the first step the size of the residual and each
  next one doubled, until the residual changes sign. A trial mass the design cannot be evaluated at (a `walls`
  refusal, e.g. no stock spar) is a wall: the step is halved back toward the last mass that could be evaluated. A
  `fatal` refusal (the mass spiral) ends the search.
- `root_or_jump`: the root between a positive and a negative point. Where the residual jumps across zero (a discrete
  part choice), there is no root: the side whose computed mass is at or below its assumed mass is kept (the aircraft
  is sized for at least what it weighs), and a note gives both masses of both sides.
"""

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


def root_or_jump(probe: Probe, positive: Point, negative: Point, rel_tol: float) -> tuple[Any, Optional[str]]:
    """The evaluation at the root between the two points and None; at a jump with no root, the negative side's
    evaluation and JUMP_NOTE."""
    root: float = brentq(lambda m: probe(m)[0], min(positive[0], negative[0]), max(positive[0], negative[0]),
                         xtol=ROOT_ABS_TOL_KG, rtol=rel_tol, maxiter=MAX_ROOT_ITERATIONS)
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
    note: str = JUMP_NOTE.format(at=0.5 * (pos[0] + neg[0]), pos_in=pos[0], pos_out=pos[0] + pos[1], neg_in=neg[0],
                                 neg_out=neg[0] + neg[1])
    return neg[2], note
