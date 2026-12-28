"""The manoeuvre speed V_A and the flight pressure of the R30 torsion and the tail loads (Task 13k).

V_A = V_S sqrt(n_limit), but not above V_C: 14 CFR 23.335(c) and CS-VLA 335(c), "V_A may not be less than
V_S sqrt(n) ... The value of V_A need not exceed the value of V_C used in design" (the second clause was never applied
before: g1's V_A was 26.0 m/s, above its V_D of 25.2). The flight pressure is taken at V_A or the loiter speed,
whichever is faster, and never above V_D (`gust_basis.design_speeds`): the envelope ends there. A record without a
cruise speed has no V_C or V_D: V_A is then V_S sqrt(n_limit), unbounded, as before. All speeds EAS (m/s), at
sea-level density (SizingOutput.v_stall_ms is a sea-level speed).

The tail's manoeuvre load (R35) and the aileron's pitching-moment increment (`aileron_load`, fix round 2) also take one
third of the full deflection at V_D (V_D_DEFLECTION_FRACTION_BASIS): with V_A at or below V_C it is no longer covered by
the full deflection at V_A (`control_q_pa`).
"""

import math
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.sizing.aero_model import air_properties
from src.tools.structures.gust_basis import design_speeds

DYNAMIC_PRESSURE_FACTOR: Final[float] = 0.5  # q = rho V^2 / 2
SEA_LEVEL_DENSITY_KG_M3: Final[float] = air_properties(0.0)[0]
V_D_DEFLECTION_FRACTION: Final[float] = 1.0 / 3.0
V_D_DEFLECTION_FRACTION_BASIS: Final[str] = (
    "EASA CS-VLA Amdt 1 (Nov 2018), read from the gust investigation's download on 2026-12-28: 423(c) (horizontal "
    "tail, manoeuvring loads), 'A sudden deflection of the elevator, the following cases must be considered: (i) "
    "Speed VA, maximum upward deflection; (ii) Speed VA, maximum downward deflection; (iii) Speed VD, one-third "
    "maximum upward deflection; (iv) Speed VD, one-third maximum downward deflection' (pp. 49-50); 455(a)(2)(iii) "
    "(ailerons), 'Sufficient deflection at VD to produce a rate of roll not less than one-third of that obtained in "
    "subparagraph (a)(2)(i)' (p. 57). R35 takes the full deflection at V_A as the tail lifting to its CL_max "
    "(`tail_boom.TAIL_CL_MAX`); the lift is taken as linear in the deflection, so one third of the deflection at V_D "
    "gives one third of CL_max at q_D. A flagged estimate: the review of 13k's thin-airfoil figure for one third of "
    "20-25 degrees is about 0.3-0.4 in 3D. Applied to every tail panel (CS-VLA 441 asks a fin only up to V_A: "
    "conservative there). On g1 (V_A = V_C = 18.0, V_D = 25.2 m/s) it is 0.65 of R35, which still governs. The "
    "aileron's pitching-moment increment takes the same rule (`fabrication.aileron_load`, 455(a)(2)(i) and (iii))."
)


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


def control_q_from_flight(flight_q_pa: float, v_cruise_ms: Optional[float]) -> float:
    """`control_q_pa` from the flight pressure already known: the larger of it and V_D_DEFLECTION_FRACTION x q_D."""
    if v_cruise_ms is None:
        return flight_q_pa
    return max(flight_q_pa, V_D_DEFLECTION_FRACTION * dynamic_pressure_pa(design_speeds(v_cruise_ms).v_d_ms))


def control_q_pa(v_stall_ms: float, v_loiter_ms: float, settings: FabricationSettings,
                 v_cruise_ms: Optional[float] = None) -> float:
    """The pressure a control's full throw is taken at: the full deflection at the flight pressure
    (`flight_q_from_speeds`), or one third of it at V_D (V_D_DEFLECTION_FRACTION x q_D), the larger: R35 multiplies it
    by the tail's CL_max, the aileron by its pitching-moment increment coefficient. Without a cruise speed there is no
    V_D: the flight pressure alone."""
    return control_q_from_flight(flight_q_from_speeds(v_stall_ms, v_loiter_ms, settings, v_cruise_ms), v_cruise_ms)


@dataclass(frozen=True)
class AileronLoad:
    """The aileron's pitching-moment increment on the wing (about the quarter chord, where the spar sits): q c^2
    `coefficient` per unit span between `start_m` and `end_m` (`fabrication.aileron_load`)."""

    q_pa: float
    start_m: float
    end_m: float
    coefficient: float
