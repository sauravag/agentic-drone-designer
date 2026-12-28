"""The manoeuvre speed V_A and the flight pressure of the R30 torsion and the tail loads (Task 13k).

V_A = V_S sqrt(n_limit), but not above V_C: 14 CFR 23.335(c) and CS-VLA 335(c), "V_A may not be less than
V_S sqrt(n) ... The value of V_A need not exceed the value of V_C used in design" (the second clause was never applied
before: g1's V_A was 26.0 m/s, above its V_D of 25.2). The flight pressure is taken at V_A or the loiter speed,
whichever is faster, and never above V_D (`gust_basis.design_speeds`): the envelope ends there. A record without a
cruise speed has no V_C or V_D: V_A is then V_S sqrt(n_limit), unbounded, as before. All speeds EAS (m/s), at
sea-level density (SizingOutput.v_stall_ms is a sea-level speed).
"""

import math
from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.sizing.aero_model import air_properties
from src.tools.structures.gust_basis import design_speeds

DYNAMIC_PRESSURE_FACTOR: Final[float] = 0.5  # q = rho V^2 / 2
SEA_LEVEL_DENSITY_KG_M3: Final[float] = air_properties(0.0)[0]


def dynamic_pressure_pa(speed_ms: float) -> float:
    return DYNAMIC_PRESSURE_FACTOR * SEA_LEVEL_DENSITY_KG_M3 * speed_ms**2


def manoeuvre_speed_ms(v_stall_ms: float, v_cruise_ms: Optional[float], settings: FabricationSettings) -> float:
    """V_A = V_S sqrt(n_limit), not above V_C (module docstring); without V_C, V_S sqrt(n_limit)."""
    v_a: float = v_stall_ms * math.sqrt(settings.n_limit)
    return v_a if v_cruise_ms is None else min(v_a, v_cruise_ms)


def torsion_speed_ms(v_stall_ms: float, v_cruise_ms: Optional[float], v_loiter_ms: float,
                     settings: FabricationSettings) -> float:
    """The speed of the flight torsion and tail loads (R30): V_A or the loiter speed, whichever is faster, not above
    V_D (module docstring)."""
    speed: float = max(manoeuvre_speed_ms(v_stall_ms, v_cruise_ms, settings), v_loiter_ms)
    return speed if v_cruise_ms is None else min(speed, design_speeds(v_cruise_ms).v_d_ms)


def manoeuvre_dynamic_pressure_pa(v_stall_ms: float, settings: FabricationSettings,
                                  v_cruise_ms: Optional[float] = None) -> float:
    """q at the manoeuvre speed V_A (`manoeuvre_speed_ms`), the full-deflection-at-CL_max case (R30)."""
    return dynamic_pressure_pa(manoeuvre_speed_ms(v_stall_ms, v_cruise_ms, settings))


def flight_q_from_speeds(v_stall_ms: float, v_loiter_ms: float, settings: FabricationSettings,
                         v_cruise_ms: Optional[float] = None) -> float:
    """q_max for flight torsion and tail loads, at `torsion_speed_ms`."""
    return dynamic_pressure_pa(torsion_speed_ms(v_stall_ms, v_cruise_ms, v_loiter_ms, settings))


def flight_dynamic_pressure_pa(sizing: SizingOutput, settings: FabricationSettings) -> float:
    """q_max for flight torsion and tail loads of a sized design (`flight_q_from_speeds` on its speeds)."""
    return flight_q_from_speeds(sizing.v_stall_ms, sizing.v_loiter_ms, settings, sizing.v_cruise_ms)
