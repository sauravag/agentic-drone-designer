"""The mission limits re-checked at an as-built mass above the sized MTOW (final review I1, ruling K-70).

A cycle-resolved kit (ruling K-57) is reported at its sizing; when its kit as built is heavier, the same aircraft flies
at the as-built mass. Its limits are re-checked there, on the sized wing and polar (derived from the sized figures,
no new figure):
- stall at the take-off site: the same wing and CLmax, so v_stall ~ sqrt(m), against `effective_max_stall_speed_ms`
  (the requirement's stall limit, or the hand-launch stall cap);
- the hand-launch mass ceiling (a thrown design);
- the kit cap: kits cover Group 1-2 only (`build_kit.MAX_DOD_GROUP`, the Group 2 line);
- the reserve gate, with the mission energy at the as-built mass (`energy_factor`).
"""

import math
from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import PhaseResult, SizingOutput
from src.tools.fabrication.build_kit import MAX_DOD_GROUP, kit_covers_group
from src.tools.sizing.reserve import RESERVE_MIN, mission_energy_j, reserve_with_energy
from src.tools.sizing.topology import (classify_group, effective_max_stall_speed_ms, hand_launch_limits,
                                       resolved_launch_method)

# Legs flown at the requested cruise speed (mission_profile.phase_plan): the parasite drag holds and the induced drag
# goes with the weight squared. Every other phase flies at a fixed lift coefficient (climb and loiter speeds scale
# with sqrt(m)) or hovers (momentum theory), so its propulsive power goes with m^1.5 (the climb's W x ROC term, ~ m,
# is covered by that bound).
FIXED_SPEED_PHASES: Final[frozenset[str]] = frozenset({"Ingress", "Egress"})
FIXED_CL_POWER_EXPONENT: Final[float] = 1.5
# Without the cruise CL (records that predate it) a fixed-speed leg is bounded by its all-induced case, m^2
ALL_INDUCED_POWER_EXPONENT: Final[float] = 2.0
# What a user can change when the as-built aircraft stalls above the hand-launch cap (Task 18, user ruling: no new
# lever). The gust rating is rule-only (knobs.py), so no user path sets it and it is not offered here.
HAND_STALL_FIXES: Final[str] = "to throw it, give it a bigger wing or a lighter payload (re-run with the change)"
STALL_FIXES: Final[str] = ("to meet it, give it a bigger wing or a lighter payload, or allow a higher stall speed (re-run "
                           "with the change)")


def _fixed_speed_factor(sizing: SizingOutput, ratio: float) -> float:
    """Propulsive power at fixed speed: (CD0 + k CL^2 r^2) / (CD0 + k CL^2), k = 1 / (pi e AR) as sizing used it."""
    if sizing.cl_cruise is None:
        return ratio**ALL_INDUCED_POWER_EXPONENT
    induced: float = sizing.cl_cruise**2 / (math.pi * sizing.oswald_e * sizing.aspect_ratio)
    return (sizing.cd0 + induced * ratio**2) / (sizing.cd0 + induced)


def _phase_energy_j(phase: PhaseResult, power_factor: float) -> float:
    """The phase's energy with its propulsive power scaled by `power_factor` (the payload and avionics draw held)."""
    hotel_w: float = phase.total_power_w - phase.propulsive_power_w
    return (phase.propulsive_power_w * power_factor + hotel_w) * phase.duration_s


def energy_factor(sizing: SizingOutput, ratio: float) -> float:
    """The mission energy at `ratio` x the sized MTOW over the sized mission energy (same wing, polar and drivetrain
    efficiencies)."""
    def factor(phase: PhaseResult) -> float:
        if phase.name in FIXED_SPEED_PHASES:
            return _fixed_speed_factor(sizing, ratio)
        return ratio**FIXED_CL_POWER_EXPONENT

    scaled: float = math.fsum(_phase_energy_j(p, factor(p)) for p in sizing.phases)
    return scaled / math.fsum(_phase_energy_j(p, 1.0) for p in sizing.phases)


def _stall(req: OperationalRequirements, sizing: SizingOutput, as_built_kg: float) -> Optional[str]:
    sized_stall: float = sizing.v_stall_takeoff_ms or sizing.v_stall_ms
    stall: float = sized_stall * math.sqrt(as_built_kg / sizing.mtow_kg)
    cap: float = effective_max_stall_speed_ms(req)
    if stall <= cap:
        return None
    is_hand_cap = resolved_launch_method(req) == "hand" and cap < req.max_stall_speed_ms  # N7: the lower one binds
    figures: str = (f"at {stall:.2f} m/s at the as-built {as_built_kg:.3f} kg (sized {sized_stall:.2f} m/s at "
                    f"{sizing.mtow_kg:.3f} kg)")
    if not is_hand_cap:  # user ruling 2026-12-21 (g1): the cause and what the user can change, as for a hand launch
        return (f"the as-built aircraft is heavier than sized: the wing stalls {figures}, above the {cap:.2f} m/s "
                f"stall-speed limit; {STALL_FIXES}")
    # Task 18 (user ruling): say plainly why (the as-built structure is sized for the gust cases; other ledger items
    # can add to the excess too) and what the user can change
    return (f"the as-built structure (sized for the gust cases) makes it heavier than sized: it stalls {figures}, "
            f"above the {cap:.2f} m/s hand-launch stall cap; {HAND_STALL_FIXES}")


def _launch_mass(req: OperationalRequirements, as_built_kg: float) -> Optional[str]:
    if resolved_launch_method(req) != "hand":
        return None
    ceiling: float = hand_launch_limits(req).max_mtow_kg
    if as_built_kg <= ceiling:
        return None
    return f"the as-built {as_built_kg:.3f} kg is above the {ceiling:g} kg hand-launch mass ceiling"


def _kit_cap(as_built_kg: float) -> Optional[str]:
    group = classify_group(as_built_kg)
    if kit_covers_group(group):
        return None
    return (f"the as-built {as_built_kg:.3f} kg is DoD Group {group}, past the Group 2 line the laser-cut kit covers "
            f"(Group 1–{MAX_DOD_GROUP} only)")


def _reserve(sizing: SizingOutput, bom: SelectedBOM, as_built_kg: float) -> Optional[str]:
    factor: float = energy_factor(sizing, as_built_kg / sizing.mtow_kg)
    reserve: float = reserve_with_energy(sizing, bom, factor * mission_energy_j(sizing))
    if reserve >= RESERVE_MIN:
        return None
    return (f"the energy reserve falls to {reserve:.0%} at the as-built mass (min {RESERVE_MIN:.0%}; mission energy "
            f"x{factor:.3f} on the sized wing and polar)")


def as_built_limit_failures(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM,
                            as_built_kg: float) -> tuple[str, ...]:
    """Each mission limit `sizing` breaks when flown at `as_built_kg` (module docstring), in words; () when none."""
    checks = (_stall(req, sizing, as_built_kg), _launch_mass(req, as_built_kg), _kit_cap(as_built_kg),
              _reserve(sizing, bom, as_built_kg))
    return tuple(failure for failure in checks if failure is not None)


__all__ = ["as_built_limit_failures", "energy_factor"]
