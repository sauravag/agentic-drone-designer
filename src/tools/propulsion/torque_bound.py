"""An upper bound on the cruise motor's shaft torque, for what holds the motor (SI; rb-faults, after the builder's guard
d04ec0bb, 2026-12-29).

On a fully charged pack the motor never turns faster than its no-load speed, kv (V - i0 R). At a given airspeed a
propeller's torque rises with its speed of rotation, so the propeller's torque at that no-load speed bounds the torque
of every loaded point, at any throttle and any current (a hobby speed controller does not limit the current). The bound
is taken at each airspeed from rest to the design's dive speed V_D (`gust_basis.design_speeds`: VNE_TO_CRUISE times the
cruise speed), in the densest air of the matched points or of ISA sea level. Where the no-load speed lies above the
propeller's table (its tip Mach limit), the table's top is taken, as the set's own model holds it there
(`propulsor.Propulsor.thrust_n`). An airspeed at which the no-load speed lies below the table, where the propeller would
windmill, is named in the match's notes, never skipped silently.

Computed once on the set the match returns (`matching.match_propulsion`) and saved on its record
(`PropulsionMatch.cruise_torque_bound_nm`)."""

from dataclasses import dataclass
from typing import Final

import numpy as np

from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.match_search import Option
from src.tools.propulsion.match_types import MatchContext
from src.tools.propulsion.prop_tables import PropellerTable, propeller_table
from src.tools.propulsion.propulsor import rpm_window
from src.tools.structures.gust_basis import design_speeds

SEA_LEVEL_AIR: Final[tuple[float, float, float]] = (1.225, 1.789e-5, 340.3)  # ISA: density, viscosity, sound speed
SPEEDS: Final[int] = 64  # airspeeds from rest to V_D at which the bound is taken


@dataclass(frozen=True)
class TorqueBound:
    torque_nm: float
    unreached_ms: tuple[float, ...]  # airspeeds at which the no-load speed lies below the propeller's table


def torque_bound(table: PropellerTable, no_load_rpm: float, v_dive_ms: float, rho: float) -> TorqueBound:
    """The propeller's largest torque at `no_load_rpm` (capped at its table's top) from rest to `v_dive_ms`."""
    _, mu, sound = SEA_LEVEL_AIR
    found: list[float] = []
    unreached: list[float] = []
    for v in (float(x) for x in np.linspace(0.0, v_dive_ms, SPEEDS)):
        window = rpm_window(table, v, rho, mu, sound)
        if window is None or no_load_rpm < window[0]:
            unreached.append(v)
            continue
        found.append(table.torque_nm(min(no_load_rpm, window[1]), v, rho, mu, sound))
    return TorqueBound(max(found, default=0.0), tuple(unreached))


def unreached_note(unreached_ms: tuple[float, ...]) -> str:
    return (f"cruise torque bound: at {len(unreached_ms)} of its {SPEEDS} airspeeds, from {min(unreached_ms):.1f} to "
            f"{max(unreached_ms):.1f} m/s, the motor's no-load speed lies below the propeller's table (it would "
            f"windmill there); those speeds are not in the bound")


def with_torque_bound(context: MatchContext, cruise: Option, match: PropulsionMatch) -> PropulsionMatch:
    """`match` with its cruise torque bound; unchanged where it cannot be computed (no cruise speed in the context, a
    motor without its winding's constants), so the record says None and the kit says the torque is not checked."""
    motor = cruise.drive.motor
    if context.v_cruise_ms is None or motor.rm_ohm is None or motor.i0_a is None:
        return match
    rho = max([SEA_LEVEL_AIR[0], *(p.rho for p in context.points)])
    no_load_rpm = motor.kv * (cruise.bus.charged_v - motor.i0_a * motor.rm_ohm)
    prop = cruise.drive.propeller
    found = torque_bound(propeller_table(prop.diameter_m, prop.pitch_m), no_load_rpm,
                         design_speeds(context.v_cruise_ms).v_d_ms, rho)
    notes = match.notes + ((unreached_note(found.unreached_ms),) if found.unreached_ms else ())
    bound = found.torque_nm if found.torque_nm > 0.0 else None  # no speed reached: said in the notes, not checked
    return match.model_copy(update={"cruise_torque_bound_nm": bound, "notes": notes})
