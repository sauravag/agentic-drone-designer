"""Why a mass spiral happened, in plain words (rebaseline fixes 2, item (i)).

The mass iteration stops at DIVERGENCE_MTOW_KG with a `MassSpiralError`. Alone, "MTOW exceeded 1797 kg" does not tell
the user whether the mission is beyond any take-off mass or a setting held it back. The reason names, at the last
mass evaluated, what the mission needs and its parts, and for an electric pack whether it is sized by the energy it
delivers or by its continuous-current ceiling (the cell, its class's ceiling and its maker's rating): a ceiling the user
set is then visibly binding, or visibly not.
"""

from typing import Final, Optional

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import Cell
from src.schemas.pack_draw import PackDraw
from src.tools.database.pack_rules import cell_current_a, class_max_c_rate
from src.tools.database.packs import chemistry_cells, class_cells, continuous_pack_mass_kg, current_limited_mass_kg

SAME_MASS_REL: Final[float] = 1e-9  # a continuous pack this close to its current-limited mass is sized by the current


def _pack_cells(cell_name: Optional[str], chemistry: str, assumptions: DesignAssumptions) -> tuple[Cell, ...]:
    """The cells the pass prices the pack over: the matched class, or before a match the chemistry's offered cells."""
    return class_cells(cell_name, assumptions) if cell_name is not None else chemistry_cells(chemistry, assumptions)


def _pack_bound(draw: PackDraw, cells: tuple[Cell, ...], assumptions: DesignAssumptions) -> str:
    """Whether the lightest continuous pack of `cells` is sized by its energy or by its current ceiling."""
    best: Cell = min(cells, key=lambda c: continuous_pack_mass_kg((c,), draw, assumptions))
    continuous: float = continuous_pack_mass_kg((best,), draw, assumptions)
    if continuous > current_limited_mass_kg((best,), draw.highest_power_w, assumptions) * (1.0 + SAME_MASS_REL):
        return (f"the battery is sized by the energy it delivers ({draw.delivered_wh / 1000.0:.1f} kWh, lightest on "
                f"{best.name}), not by its current ceiling, so no discharge ceiling would close it")
    ceiling_c: float = class_max_c_rate(best, assumptions)
    used_c: float = cell_current_a(best, assumptions) / best.rated_ah
    held: str = ("its class's ceiling" if used_c >= ceiling_c - SAME_MASS_REL
                 else f"its maker's rating, below its class's {ceiling_c:g} C ceiling")
    return (f"the battery is sized by its current: {draw.highest_power_w / 1000.0:.1f} kW peak on {best.name} cells "
            f"at {used_c:.2g} C ({held})")


def spiral_reason(mtow_kg: float, mtow_out_kg: float, parts_kg: tuple[float, float, float, float],
                  draw: Optional[PackDraw], cell_name: Optional[str], chemistry: str,
                  assumptions: DesignAssumptions) -> str:
    """The text after "MTOW exceeded N kg" (empty when the mass is not finite): what the refused evaluation itself
    showed. `parts_kg`: (battery, fuel, empty, payload) at `mtow_kg`, which add up to `mtow_out_kg` (fuel named only
    when there is some); `draw`: an electric pack's draw (None for a hybrid, whose buffer pack is not the cause)."""
    if not mtow_out_kg < float("inf"):
        return ""
    battery_kg, fuel_kg, empty_kg, payload_kg = parts_kg
    fuel: str = f"{fuel_kg:.0f} kg of fuel, " if fuel_kg > 0.0 else ""
    text: str = (f". At an assumed {mtow_kg:.0f} kg the mission needs {mtow_out_kg:.0f} kg ({battery_kg:.0f} kg of "
                 f"battery, {fuel}{empty_kg:.0f} kg empty, {payload_kg:g} kg payload)")
    if mtow_out_kg > mtow_kg:  # one evaluation: an observation, not a measured slope
        text += (": still more than it was assumed to weigh where the mass iteration stopped, so it found no "
                 "take-off mass that carries this mission")
    if draw is not None:
        text += f"; {_pack_bound(draw, _pack_cells(cell_name, chemistry, assumptions), assumptions)}"
    return text


__all__ = ["spiral_reason"]
