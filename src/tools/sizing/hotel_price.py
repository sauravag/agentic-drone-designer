"""The price of a watt of whole-flight hotel draw that the avionics choice trades a link's draw at (ruling T3-9).

Sizing books whole pack strings, so a small extra draw costs nothing until a string is added and then a whole string
(g1: 10 W more takes its 4S4P pack to 4S5P, +0.312 kg). The expected cost of a draw, over where the design sits within
a string, is the growth of the pack without that rounding: in a matched electric pass, the matched voltage class's
continuous pack (`packs.continuous_pack_mass_kg`, the matcher's own price: cells at the delivered fraction of their
own currents and the overhead of their own count) per delivered joule, at the draw the set was matched on. Before a
match (pass 0), a hybrid, or with no draw, `mission_profile.hotel_energy_kg_per_w` as before (the chemistry's best
large-pack figure, 3.2 % under g1's matched class).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Optional

from src.schemas.assumptions import Chemistry, DesignAssumptions
from src.schemas.pack_draw import PackDraw
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import OperationalRequirements
from src.tools.database.packs import PACK_MASS_LIMIT_KG, class_cells, continuous_pack_mass_kg
from src.tools.propulsion.match_types import MatchContext
from src.tools.sizing.mission_profile import hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.topology import Airframe


@dataclass(frozen=True)
class MatchedDraws:
    """A matcher that remembers the draw each set it returns was matched on (`MatchContext.draw`). The record holds
    the sets themselves, so a set's identity stays its own while the sizing runs."""

    match: Callable[[MatchContext], PropulsionMatch]
    _seen: list[tuple[PropulsionMatch, Optional[PackDraw]]] = field(default_factory=list, repr=False, compare=False)

    def matcher(self, context: MatchContext) -> PropulsionMatch:
        found: PropulsionMatch = self.match(context)
        self._seen.append((found, context.draw))
        return found

    def draw_of(self, match: Optional[PropulsionMatch]) -> Optional[PackDraw]:
        """The draw `match` was matched on; None for no match, or one this matcher did not return."""
        return next((draw for seen, draw in reversed(self._seen) if seen is match), None)


def hotel_price_kg_per_w(req: OperationalRequirements, airframe: Airframe, propulsion: str, reserve: float,
                         assumptions: DesignAssumptions, chemistry: Chemistry, generator_power_w: Optional[float],
                         match: Optional[PropulsionMatch], draw: Optional[PackDraw]) -> float:
    """Mass per watt of whole-flight hotel draw (module docstring): the matched class's continuous pack per delivered
    joule x the mission's duration over the share of the delivered energy it may use (1 - `reserve`)."""
    planning: float = hotel_energy_kg_per_w(req, airframe, propulsion, reserve, assumptions, chemistry,
                                            generator_power_w)
    if propulsion == "series_hybrid" or match is None or draw is None:
        return planning
    mass: float = continuous_pack_mass_kg(class_cells(match.cell_name, assumptions), draw, assumptions)
    if mass > PACK_MASS_LIMIT_KG:  # no pack of the class holds the draw: the sizing refuses it on its own
        return planning
    return mission_duration_s(req, airframe) / (1.0 - reserve) * mass / draw.delivered_j


__all__ = ["MatchedDraws", "hotel_price_kg_per_w"]
