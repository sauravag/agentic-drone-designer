"""What sizing says when no stock spar gives an EPP foam wing that passes (moved out of `mission_solver`)."""

from typing import Final, Optional

from src.schemas.requirements import OperationalRequirements
from src.tools.sizing.errors import SizingDivergenceError, SparTubeError
from src.tools.sizing.topology import HandLaunchLimits, hand_launch_limits, resolved_launch_method

EXCESS_DECIMALS: Final[int] = 2  # a mass over a ceiling, in kg (K-74)


def ceiling_excess_text(mtow_kg: float, ceiling_kg: float) -> str:
    """How far `mtow_kg` is over a mass ceiling, to EXCESS_DECIMALS kg; "at the ceiling" when that rounds to zero (K-74:
    never "over by 0.00 kg")."""
    excess: float = mtow_kg - ceiling_kg
    return "at the ceiling" if round(excess, EXCESS_DECIMALS) == 0 else f"over by {excess:.{EXCESS_DECIMALS}f} kg"


def epp_spar_failure(req: OperationalRequirements, mtow: float, exc: SparTubeError) -> SizingDivergenceError:
    """No stock spar works at the MTOW the search reached. For a hand launch above its mass limit, say that the
    design does not close within the limit (the search only went past it looking for a root)."""
    limits: Optional[HandLaunchLimits] = hand_launch_limits(req) if resolved_launch_method(req) == "hand" else None
    if limits is not None and mtow > limits.max_mtow_kg:
        return SizingDivergenceError(
            f"EPP foam wing does not close within the {limits.max_mtow_kg:g} kg hand-launch limit: the foam wing, "
            f"tail and carbon spar grow faster with MTOW than the lift they add, and the mass search climbed to "
            f"{mtow:.3f} kg (the hand-launch mass limit is {limits.max_mtow_kg:g} kg, "
            f"{ceiling_excess_text(mtow, limits.max_mtow_kg)}), where no stock spar works either ({exc})")
    return SizingDivergenceError(f"EPP foam wing does not close: at {mtow:.1f} kg no stock spar works ({exc})")
