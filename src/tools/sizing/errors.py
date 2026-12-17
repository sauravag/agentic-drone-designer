"""Sizing errors shared by the sizing loop and the propulsion matching (kept apart to avoid an import cycle)."""

from typing import Optional


class SizingDivergenceError(RuntimeError):
    """The mission cannot close with this powertrain/airframe (mass spiral or beyond Group 3)."""


class MassSpiralError(SizingDivergenceError):
    """The mass search diverged: no finite MTOW root (a mass spiral or collapse)."""


class NeitherPowertrainError(SizingDivergenceError):
    """Auto propulsion: neither the electric nor the series-hybrid powertrain closes the mission."""


class BeyondGroup3Error(SizingDivergenceError):
    """The converged design is heavier than the DoD Group 3 limit."""


class SparTubeError(Exception):
    """No stock tube gives a passing EPP spar; the message names the failing check (user-facing). Lives here so
    sizing can name it without importing the CAD-dependent spar selection (`structures.spar_tube`).
    `bending_multiplier` is the bending capacity the deepest fitting tube with its bonded inserts still needs, when the
    spar was refused for strength (`spar_insert_plan.WingCapacityRefusal`); None otherwise."""

    def __init__(self, message: str, *, bending_multiplier: Optional[float] = None) -> None:
        super().__init__(message)
        self.bending_multiplier = bending_multiplier

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attribute is not in `args`
        return _rebuilt_spar_tube_error, (str(self), self.bending_multiplier)


def _rebuilt_spar_tube_error(message: str, bending_multiplier: Optional[float]) -> SparTubeError:
    return SparTubeError(message, bending_multiplier=bending_multiplier)
