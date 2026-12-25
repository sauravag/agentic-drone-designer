"""The end-of-mission energy reserve the critic gates (SRS gate 4), shared by the critic and the as-built limit check.

Kept apart from `src.agent.critic` so `src.tools.as_built` can re-check the reserve at an as-built mass without an
import cycle (the critic imports the as-built agreement).
"""

import math
from typing import Final

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.state import SizingOutput
from src.units import WH_TO_J

RESERVE_MIN: Final[float] = 0.15  # SRS gate 4


def reserve_fraction(params: dict[str, float], propulsion: str,
                     assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> float:
    """The reserve a design is sized with: the critic's override if given, else the assumption (default 20% SoC electric,
    10% fuel series-hybrid)."""
    return params.get("reserve_fraction", assumptions.reserve_for(propulsion))


def mission_energy_j(sizing: SizingOutput) -> float:
    """The energy the sized mission takes (the phases' electrical energy)."""
    return math.fsum(phase.energy_j for phase in sizing.phases)


def reserve_with_energy(sizing: SizingOutput, bom: SelectedBOM, energy_j: float) -> float:
    """The installed reserve when the mission takes `energy_j`. Electric: 1 - mission energy / installed COTS battery
    energy. Hybrid: the fuel load `sizing` carries (burned fuel x (1 + its reserve)) over the fuel the mission burns,
    minus 1, the fuel burned taken in proportion to the mission energy (at the sized energy: the fuel reserve fraction).
    """
    if sizing.propulsion_type == "series_hybrid":
        return (1.0 + sizing.energy_reserve_fraction) * mission_energy_j(sizing) / energy_j - 1.0
    return 1.0 - energy_j / (bom.battery.capacity_wh * WH_TO_J)


def installed_reserve(sizing: SizingOutput, bom: SelectedBOM) -> float:
    """Electric: 1 - mission energy / installed COTS battery energy. Hybrid: the fuel reserve fraction."""
    if sizing.propulsion_type == "series_hybrid":
        return sizing.energy_reserve_fraction
    return reserve_with_energy(sizing, bom, mission_energy_j(sizing))


__all__ = ["RESERVE_MIN", "installed_reserve", "mission_energy_j", "reserve_fraction", "reserve_with_energy"]
