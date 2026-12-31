"""An upper bound on the cruise motor's driving shaft torque, for what holds the motor (SI; rb-faults, after the
builder's guard d04ec0bb, 2026-12-29; review-kit-r2 T1-T6, 2026-12-30).

On a fully charged pack the motor never turns faster than its no-load speed, kv (V - i0 R), kv as the catalogue gives it
(no tolerance on it is applied: no maker's figure for one has been read). So the most torque the propeller can take
from it is the greatest its table holds over every rpm up to that no-load speed and every airspeed from rest to the
design's dive speed V_D (`gust_basis.design_speeds`: VNE_TO_CRUISE times the cruise speed), in the densest air of the
matched points or of ISA sea level, at any throttle and any current (a hobby speed controller does not limit it). Not
the torque at the no-load speed: two catalogue tables step down as the rpm rises (review T2).

That greatest value is found exactly, not sampled. The table interpolates CT and CP trilinearly in J, tip Mach and
density. At a fixed rpm the tip Mach is fixed and J grows with the airspeed, so within a cell the torque is linear in
the airspeed: its greatest lies at rest, at V_D, or where J crosses one of the table's nodes. Along each of those paths
(fixed airspeed, or fixed J) the torque is a cubic in the rpm within a cell, which four samples fix (`_cell_most`). Only
the driving torque is bounded: where the table holds none, past zero thrust, the propeller windmills and the motor
brakes it, which this does not bound.

Where the no-load speed lies above the propeller's table (its tip Mach limit), the torque there is not known: there is
no bound, and the match's notes say why (the kit then says the torque is not checked). Airspeeds at which the no-load
speed lies below the table, where the propeller would windmill, are named in the notes.

Computed once on the set the match returns (`matching.match_propulsion`; the same set in a later pass is not computed
again, `_bound_of`) and saved on its record (`PropulsionMatch.cruise_torque_bound_nm`, with its speed
`cruise_no_load_rpm`)."""


import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Final, Optional

import numpy as np

from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.match_search import Option
from src.tools.propulsion.match_types import MatchContext
from src.tools.propulsion.prop_tables import PropellerTable, propeller_table
from src.tools.propulsion.propulsor import SECONDS_PER_MINUTE, rpm_window
from src.tools.structures.gust_basis import design_speeds

SEA_LEVEL_AIR: Final[tuple[float, float, float]] = (1.225, 1.789e-5, 340.3)  # ISA: density, viscosity, sound speed
INSET: Final[float] = 1e-9  # relative: keep each path strictly inside the table's axes
_SAMPLES: Final[np.ndarray] = np.linspace(0.0, 1.0, 4)  # a cubic's four samples across a cell
_TO_CUBIC: Final[np.ndarray] = np.linalg.inv(np.vander(_SAMPLES, 4, increasing=True))


@dataclass(frozen=True)
class TorqueBound:
    torque_nm: Optional[float]  # None where it is not known (`notes` say why)
    no_load_rpm: float
    notes: tuple[str, ...] = ()


def _driving_nm(table: PropellerTable, rpm: float, v: float, rho: float) -> Optional[float]:
    """The torque at `rpm` and airspeed `v`; None where the table holds none (past zero thrust: it windmills)."""
    _, mu, sound = SEA_LEVEL_AIR
    try:
        return table.torque_nm(rpm, v, rho, mu, sound)
    except ValueError:
        return None


def _cell_most(table: PropellerTable, r0: float, r1: float, v_of: Callable[[float], float],
               rho: float) -> Optional[float]:
    """The greatest torque between two adjacent nodes of a path: the cubic through four samples, at its ends or peak."""
    rpms = r0 + (r1 - r0) * _SAMPLES
    found = [_driving_nm(table, float(r), v_of(float(r)), rho) for r in rpms]
    if any(q is None for q in found):  # partly past zero thrust: the samples that drive
        return max((q for q in found if q is not None), default=None)
    c = _TO_CUBIC @ np.asarray(found)
    peaks = [t.real for t in np.roots([3.0 * c[3], 2.0 * c[2], c[1]]) if abs(t.imag) < 1e-12 and 0.0 < t.real < 1.0]
    return max([*found, *(float(c[0] + c[1] * t + c[2] * t**2 + c[3] * t**3) for t in peaks)])


def _path_most(table: PropellerTable, low: float, top: float, v_of: Callable[[float], float], rho: float,
               crossings: list[float]) -> Optional[float]:
    nodes = sorted({low, top, *(r for r in crossings if low < r < top)})
    cells = [_cell_most(table, a, b, v_of, rho) for a, b in zip(nodes, nodes[1:])]
    return max((q for q in cells if q is not None), default=None)


def _per_mach(table: PropellerTable) -> float:
    return SEA_LEVEL_AIR[2] * SECONDS_PER_MINUTE / (math.pi * table.diameter_m)


def most_torque_nm(table: PropellerTable, top_rpm: float, v: float, rho: float) -> Optional[float]:
    """The greatest driving torque the table holds at airspeed `v` over the rpms from its bottom up to `top_rpm`."""
    window = rpm_window(table, v, rho, *SEA_LEVEL_AIR[1:])
    if window is None or top_rpm < window[0]:
        return None
    crossings = [m * _per_mach(table) for m in table.tip_mach]
    crossings += [v * SECONDS_PER_MINUTE / (table.diameter_m * j) for j in table.j if j > 0.0 and v > 0.0]
    return _path_most(table, window[0], min(top_rpm, window[1]), lambda _: v, rho, crossings)


def _ray_most(table: PropellerTable, j: float, no_load_rpm: float, v_dive_ms: float, rho: float) -> Optional[float]:
    """Along J = `j`: the airspeed grows with the rpm, up to V_D or the no-load speed."""
    j_in = j * (1.0 - INSET)
    low = table.tip_mach[0] * _per_mach(table) * (1.0 + INSET)
    top = min(no_load_rpm, v_dive_ms * SECONDS_PER_MINUTE / (table.diameter_m * j_in))
    if top <= low:
        return None
    return _path_most(table, low, top, lambda r: j_in * r * table.diameter_m / SECONDS_PER_MINUTE, rho,
                      [m * _per_mach(table) for m in table.tip_mach])


def torque_bound(table: PropellerTable, no_load_rpm: float, v_dive_ms: float, rho: float) -> TorqueBound:
    """The most driving torque at any rpm up to `no_load_rpm` and any airspeed up to `v_dive_ms` (module docstring)."""
    top = table.tip_mach[-1] * _per_mach(table)
    if no_load_rpm > top:
        return TorqueBound(None, no_load_rpm, (capped_note(no_load_rpm, top),))
    found = [most_torque_nm(table, no_load_rpm, 0.0, rho), most_torque_nm(table, no_load_rpm, v_dive_ms, rho),
             *(_ray_most(table, j, no_load_rpm, v_dive_ms, rho) for j in table.j if j > 0.0)]
    driving = [q for q in found if q is not None and q > 0.0]
    reach = no_load_rpm * table.diameter_m * table.j[-1] / SECONDS_PER_MINUTE  # past it the table starts above it
    notes = (unreached_note(reach, v_dive_ms),) if reach < v_dive_ms else ()
    return TorqueBound(max(driving) if driving else None, no_load_rpm, notes)


@lru_cache(maxsize=64)
def _bound_of(diameter_m: float, pitch_m: float, no_load_rpm: float, v_dive_ms: float, rho: float) -> TorqueBound:
    """One set's bound, kept: the sizing passes match the same set again."""
    return torque_bound(propeller_table(diameter_m, pitch_m), no_load_rpm, v_dive_ms, rho)


def unreached_note(from_ms: float, v_dive_ms: float) -> str:
    return (f"cruise torque bound: from {from_ms:.1f} to {v_dive_ms:.1f} m/s the motor's no-load speed lies below the "
            "propeller's table (it would windmill there); those speeds are not in the bound")


def capped_note(no_load_rpm: float, top_rpm: float) -> str:
    return (f"cruise torque bound: none, as the motor's no-load speed, {no_load_rpm:.0f} rpm, runs past the "
            f"propeller's table ({top_rpm:.0f} rpm, its tip Mach limit), where its torque is not known; what holds the "
            "motor is not checked for it")


def with_torque_bound(context: MatchContext, cruise: Option, match: PropulsionMatch) -> PropulsionMatch:
    """`match` with its cruise torque bound and the no-load speed it is taken to; unchanged where it cannot be computed
    (no cruise speed in the context, a motor without its winding's constants): the record says None, and the kit says
    the torque is not checked."""
    motor = cruise.drive.motor
    if context.v_cruise_ms is None or motor.rm_ohm is None or motor.i0_a is None:
        return match
    rho = max([SEA_LEVEL_AIR[0], *(p.rho for p in context.points)])
    no_load_rpm = motor.kv * (cruise.bus.charged_v - motor.i0_a * motor.rm_ohm)
    prop = cruise.drive.propeller
    found = _bound_of(prop.diameter_m, prop.pitch_m, no_load_rpm, design_speeds(context.v_cruise_ms).v_d_ms, rho)
    notes = match.notes + found.notes
    return match.model_copy(update={"cruise_torque_bound_nm": found.torque_nm, "cruise_no_load_rpm": no_load_rpm,
                                    "notes": notes})
