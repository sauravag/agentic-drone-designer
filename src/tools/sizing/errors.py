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
    spar was refused for strength (`spar_insert_plan.WingCapacityRefusal`); None otherwise. For the wing spar's refusal
    (Task 6g's critic) `cause` is that refusal's cause (`spar_insert_plan.CAPACITY_CAUSES`), `shortfall` the needed /
    available ratio of a geometric one, `joint_y_m` the joint the spar was selected at, `pod_width_m` the width of the
    pod that joint is on (sizing failed, so nothing else knows it) and `mtow_kg` the mass it was selected for; all None
    otherwise (a tail spar, a wing that does not reach past the joint)."""

    def __init__(self, message: str, *, bending_multiplier: Optional[float] = None, cause: Optional[str] = None,
                 shortfall: Optional[float] = None, joint_y_m: Optional[float] = None,
                 mtow_kg: Optional[float] = None, pod_width_m: Optional[float] = None) -> None:
        super().__init__(message)
        self.bending_multiplier = bending_multiplier
        self.cause, self.shortfall, self.joint_y_m, self.mtow_kg = cause, shortfall, joint_y_m, mtow_kg
        self.pod_width_m = pod_width_m

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attributes are not in `args`
        return _rebuilt_spar_tube_error, (str(self), self.bending_multiplier, self.cause, self.shortfall,
                                          self.joint_y_m, self.mtow_kg, self.pod_width_m)


def _rebuilt_spar_tube_error(message: str, bending_multiplier: Optional[float], cause: Optional[str] = None,
                             shortfall: Optional[float] = None, joint_y_m: Optional[float] = None,
                             mtow_kg: Optional[float] = None,
                             pod_width_m: Optional[float] = None) -> SparTubeError:
    return SparTubeError(message, bending_multiplier=bending_multiplier, cause=cause, shortfall=shortfall,
                         joint_y_m=joint_y_m, mtow_kg=mtow_kg, pod_width_m=pod_width_m)
