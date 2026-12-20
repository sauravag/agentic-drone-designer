"""The critic's measured rule: VSPAERO's parasite-drag gap, booked as a drag-area correction to sizing.

Sizing's zero-lift drag is a component build-up; VSPAERO measures the geometry. When the L/D gate fails because of
parasite drag, no knob closes the gap, so the critic books it as a drag area (m^2) that sizing adds to its CD0 as
`area / S_wing`. The figure is arithmetic on the two tools' outputs, never the LLM's (Zero-LLM-Math), and it is
bounded: a trust region caps each step, a refusal limit stops a gap that points at wrong geometry, and the
correction never goes below zero.
"""

from dataclasses import dataclass
from typing import Final, Mapping, Optional

from src.agent.critic import GateResult
from src.schemas.knobs import CD0_CORRECTION_KEY, cd0_buildup
from src.schemas.state import AeroStabilityOutput, SizingOutput

REFUSAL_FACTOR: Final[float] = 2.0  # a VSPAERO CD0 above this many build-ups is a geometry fault, not a correction
MOVE_TOLERANCE: Final[float] = 0.01  # an area change under this fraction of build-up x S_wing is noise, not a fix
TRUST_REGION: Final[float] = 1.0  # one iteration moves the drag area by at most this many build-ups x S_wing


@dataclass(frozen=True)
class DragCorrection:
    old_area_m2: float
    new_area_m2: float  # equals old_area_m2 when refused
    refused: bool
    reason: str  # "VSPAERO CD0 x.xxxx vs sizing y.yyyy" or the refusal sentence
    min_move_m2: float = 0.0  # a smaller area change is noise (MOVE_TOLERANCE x build-up x S_wing)

    @property
    def moves(self) -> bool:
        """Whether this correction is a fix: not refused, and the booked area changes by more than noise."""
        return not self.refused and abs(self.new_area_m2 - self.old_area_m2) > self.min_move_m2


def measure_drag_correction(gate: GateResult, sizing: SizingOutput, aero: Optional[AeroStabilityOutput],
                            overrides: Mapping[str, float], pod_m: Optional[float] = None) -> Optional[DragCorrection]:
    """The next correction for a failed L/D gate, or None when the rule does not apply: the gate passed, there is no
    VSPAERO result, or the correction would not act on the CD0 side of the gap. It acts only on a parasite-driven
    failure with VSPAERO's CD0 above sizing's (an increase), or on a high failure with VSPAERO's CD0 below sizing's
    while a correction is booked (a take-back); an induced gap is the aspect ratio's."""
    current: float = overrides.get(CD0_CORRECTION_KEY, 0.0)
    if gate.passed or aero is None or not _acts_on_cd0(gate, sizing, aero, current):
        return None
    wing_area: float = sizing.wing_area_m2
    buildup: float = cd0_buildup(sizing, overrides)
    if aero.cd0 > REFUSAL_FACTOR * buildup:
        return DragCorrection(current, current, True,
                              f"VSPAERO's zero-lift drag is {aero.cd0 / buildup:.1f}\u00d7 sizing's; check the geometry "
                              "before trusting either")
    target: float = max(0.0, current + (aero.cd0 - sizing.cd0) * wing_area)
    cap: float = TRUST_REGION * buildup * wing_area
    new: float = current + min(max(target - current, -cap), cap)
    # Task 18: the drag is the design this iteration built, so the reason names the pod it was packed on (`pod_m`)
    on_pod: str = "" if pod_m is None else f" on the {pod_m * 1e3:.1f} mm pod as packed"
    return DragCorrection(current, new, False, f"VSPAERO CD0 {aero.cd0:.4f} vs sizing {sizing.cd0:.4f}{on_pod}",
                          MOVE_TOLERANCE * buildup * wing_area)


def _acts_on_cd0(gate: GateResult, sizing: SizingOutput, aero: AeroStabilityOutput, current: float) -> bool:
    """Whether a measured correction answers this failure: VSPAERO's extra parasite drag (raise it), or VSPAERO's
    L/D above sizing's with a booked correction that overstates CD0 (take it back)."""
    if gate.driver == "parasite":
        return aero.cd0 > sizing.cd0
    return gate.side == "high" and current > 0.0 and aero.cd0 < sizing.cd0
