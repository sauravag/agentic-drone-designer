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

REFUSAL_FACTOR: Final[float] = 2.0  # a corrected CD0 above this many build-ups is a geometry fault, not a correction
MOVE_TOLERANCE: Final[float] = 1e-9  # a smaller area change is no change
TRUST_REGION: Final[float] = 1.0  # one iteration moves the drag area by at most this many build-ups x S_wing


@dataclass(frozen=True)
class DragCorrection:
    old_area_m2: float
    new_area_m2: float  # equals old_area_m2 when refused
    refused: bool
    reason: str  # "VSPAERO CD0 x.xxxx vs sizing y.yyyy" or the refusal sentence

    @property
    def moves(self) -> bool:
        """Whether this correction is a fix: not refused, and the booked area actually changes."""
        return not self.refused and abs(self.new_area_m2 - self.old_area_m2) > MOVE_TOLERANCE


def measure_drag_correction(gate: GateResult, sizing: SizingOutput, aero: Optional[AeroStabilityOutput],
                            overrides: Mapping[str, float]) -> Optional[DragCorrection]:
    """The next correction for a failed L/D gate, or None when the rule does not apply: the gate passed, there is no
    VSPAERO result, or the gap is not a parasite one and nothing has been booked yet (an induced gap is the aspect
    ratio's, a booked correction may still need taking back)."""
    current: float = overrides.get(CD0_CORRECTION_KEY, 0.0)
    if gate.passed or aero is None or (gate.driver != "parasite" and current == 0.0):
        return None
    wing_area: float = sizing.wing_area_m2
    buildup: float = cd0_buildup(sizing, overrides)
    target: float = max(0.0, current + (aero.cd0 - sizing.cd0) * wing_area)
    if target / wing_area > REFUSAL_FACTOR * buildup:
        return DragCorrection(current, current, True,
                              f"VSPAERO's zero-lift drag is {aero.cd0 / buildup:.1f}\u00d7 sizing's; check the geometry "
                              "before trusting either")
    cap: float = TRUST_REGION * buildup * wing_area
    new: float = current + min(max(target - current, -cap), cap)
    return DragCorrection(current, new, False, f"VSPAERO CD0 {aero.cd0:.4f} vs sizing {sizing.cd0:.4f}")
