"""The price of a watt of whole-flight hotel draw that the avionics choice trades a link's draw at (ruling T3-9).

Sizing books whole pack strings, so a small extra draw costs nothing until a string is added and then a whole string
(g1: 10 W more takes its 4S4P pack to 4S5P, +0.312 kg). The expected cost of a draw, over where the design sits within
a string, is the growth of the pack without that rounding: in a matched electric pass, the matched voltage class's
continuous pack (`packs.continuous_pack_mass_kg`, the matcher's own price: cells at the delivered fraction of their
own currents and the overhead of their own count) per delivered joule, at the draw the set was matched on
(`PropulsionMatch.matched_draw`, carried on the set's own record). Before a match (pass 0) and for a hybrid,
`mission_profile.hotel_energy_kg_per_w` as before (the chemistry's best large-pack figure, 3.2 % under g1's matched
class). A matched electric set that carries no draw is an error: it would otherwise be priced at the planning figure
without anyone knowing.
"""

from typing import Optional

from src.schemas.assumptions import Chemistry, DesignAssumptions
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import OperationalRequirements
from src.tools.database.packs import class_cells, continuous_pack_mass_kg
from src.tools.sizing.mission_profile import hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.topology import Airframe


def hotel_price_kg_per_w(req: OperationalRequirements, airframe: Airframe, propulsion: str, reserve: float,
                         assumptions: DesignAssumptions, chemistry: Chemistry, generator_power_w: Optional[float],
                         match: Optional[PropulsionMatch]) -> float:
    """Mass per watt of whole-flight hotel draw (module docstring): in a matched electric pass, the matched class's
    continuous pack per delivered joule x the mission's duration over the share of the delivered energy it may use
    (1 - the draw's own reserve). ValueError when that set carries no draw."""
    planning: float = hotel_energy_kg_per_w(req, airframe, propulsion, reserve, assumptions, chemistry,
                                            generator_power_w)
    if propulsion == "series_hybrid":  # the fuel side prices a hybrid's watt (`hotel_energy_kg_per_w`)
        return planning
    if match is None:  # pass 0: no set, so no class to price at
        return planning
    draw = match.matched_draw
    if draw is None:
        raise ValueError(f"internal: the matched set ({match.series}S {match.cell_name}) was matched on no draw, so "
                         "its hotel load cannot be priced at its class")
    # The class's mass per delivered joule, buildable or not: a price is a ratio, and an over-limit pack is refused by
    # the sizing itself (`PackLimitError`), so there is no fallback to the planning figure here (review M4). The share
    # of the delivered energy the mission may use is the draw's own reserve (review M5).
    mass: float = continuous_pack_mass_kg(class_cells(match.cell_name, assumptions), draw, assumptions)
    return mission_duration_s(req, airframe) / (1.0 - draw.reserve) * mass / draw.delivered_j


__all__ = ["hotel_price_kg_per_w"]
