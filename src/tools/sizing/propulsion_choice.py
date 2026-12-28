"""The record of how "auto" chose a powertrain, and the error when neither closes (moved out of `mission_solver`,
Task 13r, which needed its lines)."""

from typing import Optional

from src.schemas.state import ChoiceReason, PropulsionChoice, SizingOutput, TrippedLimit
from src.tools.propulsion.match_types import NeitherPowertrainMatchError, PropulsionMatchError
from src.tools.sizing import topology
from src.tools.sizing.errors import NeitherPowertrainError, SizingDivergenceError
from src.tools.sizing.topology import Propulsion


def choice_record(chosen: Propulsion, reason: Optional[ChoiceReason], electric_mtow_kg: Optional[float],
                  limit_tripped: Optional[TrippedLimit]) -> PropulsionChoice:
    """The record of an auto choice, with the electric limits as they stand at sizing time. Read through `topology`
    as `select_propulsion` reads them, so the record holds the limits the decision used (final review M5)."""
    return PropulsionChoice(chosen=chosen, reason=reason, electric_mtow_kg=electric_mtow_kg,
                            limit_tripped=limit_tripped, max_mtow_kg=topology.ELECTRIC_MAX_MTOW_KG,
                            max_endurance_h=topology.ELECTRIC_MAX_ENDURANCE_H)


def with_choice(sizing: SizingOutput, choice: PropulsionChoice) -> SizingOutput:
    """`sizing` carrying the record of why auto picked its powertrain."""
    return sizing.model_copy(update={"propulsion_choice": choice})


def neither_closes(electric: Optional[SizingDivergenceError],
                   hybrid: SizingDivergenceError) -> SizingDivergenceError:
    """The auto-propulsion failure, carrying both powertrains' reasons when electric failed too (later-queue Task 15:
    since small hybrids match real gensets, the hybrid can fail on a mass limit, and the message must still name the
    electric design's own mass). When the hybrid fallback failed on propulsion matching it stays a
    PropulsionMatchError (so the critic can point at the propulsion stage)."""
    reasons: str = f"electric: {electric}; series hybrid: {hybrid}" if electric is not None else str(hybrid)
    kind = NeitherPowertrainMatchError if isinstance(hybrid, PropulsionMatchError) else NeitherPowertrainError
    return kind(f"Neither powertrain closes the mission: {reasons}")
