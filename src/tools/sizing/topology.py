"""DoD group classification and airframe / powertrain selection rules (SRS §4.1.1)."""

import math
from dataclasses import dataclass
from typing import Final, Literal, Optional

from src.schemas.state import TrippedLimit
from src.schemas.requirements import (DEFAULT_HAND_LAUNCH_STALL_CAP_MS, HAND_LAUNCH_MTOW_CEILING_KG,
                                      HAND_LAUNCH_STALL_MARGIN, HAND_LAUNCH_THROW_SPEED_MS, VTAIL_PUSHER_LAYOUT,
                                      OperationalRequirements)

Airframe = Literal["fixed_wing", "quadplane_vtol"]
Propulsion = Literal["electric", "series_hybrid"]
LaunchMethod = Literal["runway", "hand", "vertical"]

GROUP1_UPPER_KG: Final[float] = 9.07  # 20 lb
GROUP2_UPPER_KG: Final[float] = 24.95  # 55 lb
GROUP3_UPPER_KG: Final[float] = 599.0  # 1,320 lb

# The documented public default for the hand-launch mass ceiling (a thrown aircraft is Group 1). Sizing reads the
# requirement's ceiling through `hand_launch_limits`, which defaults to `requirements.HAND_LAUNCH_MTOW_CEILING_KG`
# (the same value); this name stays for callers and tests.
HAND_LAUNCH_MAX_MTOW_KG: Final[float] = GROUP1_UPPER_KG
HAND_LAUNCH_SPEED_MS: Final[float] = HAND_LAUNCH_THROW_SPEED_MS  # throw speed along the body x axis
HAND_LAUNCH_HEIGHT_M: Final[float] = 2.0  # release height above the ground
HAND_LAUNCH_PITCH_DEG: Final[float] = 10.0  # nose-up attitude at release
# Laminar share of the wing and tail boundary layers a hand-launched design is drag-sized for (the user's ruling,
# 2026-11-24): sizing trips NeuralFoil at this chord fraction and VSPAERO's ParasiteDrag runs this laminar fraction,
# so both models describe the same aircraft. Runway and VTOL designs keep their models' defaults.
HAND_LAUNCH_LAMINAR_FRACTION: Final[float] = 0.30
VTOL_ROTOR_COUNT: Final[int] = 4  # a quadplane's lift rotors
ELECTRIC_MAX_MTOW_KG: Final[float] = 15.0
ELECTRIC_MAX_ENDURANCE_H: Final[float] = 3.0

# Support policy (user decision, 2026-12-01): Groups 1-2 are supported, Group 3 is experimental. Every surface
# (results page, reports, README, presets) reads this rule and note; none words its own.
FIRST_EXPERIMENTAL_GROUP: Final[int] = 3
EXPERIMENTAL_GROUP_NOTE: Final[str] = (
    "Experimental \u2014 Group 3 designs use models not yet validated for this size (structure, high-Reynolds "
    "aerodynamics, high-voltage power); treat results as preliminary.")



class GroupClassificationError(ValueError):
    """The converged design falls outside DoD Groups 1-3 (a mission-level infeasibility)."""

def classify_group(mtow_kg: float) -> Literal[1, 2, 3]:
    """Map MTOW to DoD UAS group. Raises ValueError outside Group 1-3 or for non-physical mass."""
    if not math.isfinite(mtow_kg) or mtow_kg <= 0:
        raise ValueError(f"MTOW must be finite and positive, got {mtow_kg!r}")
    if mtow_kg < GROUP1_UPPER_KG:
        return 1
    if mtow_kg < GROUP2_UPPER_KG:
        return 2
    if mtow_kg < GROUP3_UPPER_KG:
        return 3
    raise GroupClassificationError(f"MTOW {mtow_kg:.1f} kg exceeds the Group 3 limit of {GROUP3_UPPER_KG} kg")


def is_experimental_group(group: Optional[int]) -> bool:
    """True for a DoD group whose design models are not yet validated (Group 3 and above); None is not."""
    return group is not None and group >= FIRST_EXPERIMENTAL_GROUP


def select_airframe(req: OperationalRequirements) -> Airframe:
    if req.airframe_topology != "auto":
        return req.airframe_topology
    if req.launch_method == "hand":
        return "fixed_wing"
    return "fixed_wing" if req.runway_available else "quadplane_vtol"


# Task 13g fix round 1 (the ruling): `auto` throws a fixed-wing V-tail pusher, even beside a runway, and the run
# says so.
VTAIL_AUTO_HAND_NOTE: Final[str] = (
    "Launch auto on a single-boom V-tail pusher: planned as a hand launch, since a V-tail pusher never takes off from "
    "a runway; if it is too heavy to throw, choose VTOL or the tractor layout.")


def throws_a_vtail_pusher(airframe_layout: str, launch_method: str) -> bool:
    """`auto` on a V-tail pusher: a fixed-wing one is thrown (the form reads it as well as sizing)."""
    return airframe_layout == VTAIL_PUSHER_LAYOUT and launch_method == "auto"


def _throws_a_vtail_pusher(req: OperationalRequirements) -> bool:
    return throws_a_vtail_pusher(req.airframe_layout, req.launch_method)


def resolved_launch_method(req: OperationalRequirements) -> LaunchMethod:
    """How the resolved aircraft launches: a quadplane vertically, a fixed-wing by hand or off a runway. On `auto` a
    fixed-wing V-tail pusher is thrown (VTAIL_AUTO_HAND_NOTE); a stated runway launch is the requirements' to refuse."""
    if select_airframe(req) == "quadplane_vtol":
        return "vertical"
    return "hand" if req.launch_method == "hand" or _throws_a_vtail_pusher(req) else "runway"


def launch_note(req: OperationalRequirements) -> Optional[str]:
    """What the run says about how `auto` resolved the launch; None when it needs no word."""
    is_thrown: bool = _throws_a_vtail_pusher(req) and select_airframe(req) == "fixed_wing"
    return VTAIL_AUTO_HAND_NOTE if is_thrown else None


def tripped_electric_limit(req: OperationalRequirements, estimated_mtow_kg: float) -> Optional[TrippedLimit]:
    """Which electric-envelope limit (MTOW, endurance, or both) `req` at `estimated_mtow_kg` breaks; None if neither."""
    is_heavy: bool = estimated_mtow_kg >= ELECTRIC_MAX_MTOW_KG
    is_long: bool = req.endurance_hours > ELECTRIC_MAX_ENDURANCE_H
    if is_heavy and is_long:
        return "both"
    return "mtow" if is_heavy else "endurance" if is_long else None


def select_propulsion(req: OperationalRequirements, estimated_mtow_kg: float) -> Propulsion:
    if req.propulsion_type != "auto":
        return req.propulsion_type
    return "electric" if tripped_electric_limit(req, estimated_mtow_kg) is None else "series_hybrid"


@dataclass(frozen=True)
class HandLaunchLimits:
    """The limits a hand-launched design is sized and flown to."""

    max_mtow_kg: float  # Group 1 ceiling by default; the designer may lower it
    max_stall_speed_ms: float  # the stall-speed cap a thrown aircraft must meet
    throw_speed_ms: float  # the simulated throw: HAND_LAUNCH_STALL_MARGIN x the stall cap


def hand_launch_limits(req: OperationalRequirements) -> HandLaunchLimits:
    """The hand-launch limits for `req`: its edited values, else the defaults (the Group 1 mass ceiling and the
    stall cap that keeps the 10 m/s throw HAND_LAUNCH_STALL_MARGIN above the stall speed)."""
    cap: float = (DEFAULT_HAND_LAUNCH_STALL_CAP_MS if req.hand_launch_max_stall_speed_ms is None
                  else req.hand_launch_max_stall_speed_ms)
    ceiling: float = (HAND_LAUNCH_MTOW_CEILING_KG if req.hand_launch_max_mtow_kg is None
                      else req.hand_launch_max_mtow_kg)
    return HandLaunchLimits(max_mtow_kg=ceiling, max_stall_speed_ms=cap, throw_speed_ms=HAND_LAUNCH_STALL_MARGIN * cap)


def effective_max_stall_speed_ms(req: OperationalRequirements) -> float:
    """The stall-speed limit sizing designs to at the take-off site: the requirement, or for a hand launch no more
    than the hand-launch stall cap (a thrown aircraft must fly away from its release speed)."""
    if resolved_launch_method(req) == "hand":
        return min(req.max_stall_speed_ms, hand_launch_limits(req).max_stall_speed_ms)
    return req.max_stall_speed_ms


def surface_laminar_fraction(launch: str) -> Optional[float]:
    """Laminar boundary-layer fraction (of chord) assumed on the lifting surfaces for a resolved launch method:
    HAND_LAUNCH_LAMINAR_FRACTION for a hand launch, None (each model's own transition) otherwise."""
    return HAND_LAUNCH_LAMINAR_FRACTION if launch == "hand" else None
