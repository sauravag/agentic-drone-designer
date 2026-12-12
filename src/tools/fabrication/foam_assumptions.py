"""The EPP foam wing's flagged estimates and the hand-launch limits, as plain sentences (spec 6.7, anti-goal 4: every
estimate is listed as an assumption). One source for the build sheet and the design report, each number read from the
constant the design uses, so the text cannot drift from the model."""

from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import HAND_LAUNCH_STALL_MARGIN
from src.tools.aero_cad.belly_landing import BELLY_ATTITUDE_DEG
from src.tools.fabrication.tubes import FOAM_CHANNEL_WALL_M
from src.tools.sizing.aero_model import EPP_SURFACE_DRAG_FACTOR
from src.tools.sizing.topology import HandLaunchLimits
from src.tools.structures.foam_impact import (BELLY_SINK_MS, EPP_STROKE_SOURCE, NOSE_STROKE_FRACTION,
                                              PAD_STROKE_FRACTION)
from src.units import MM_PER_M

__all__ = ["epp_estimates", "hand_launch_estimates"]

PA_PER_MPA: Final[float] = 1e6
PERCENT: Final[float] = 100.0


def _density_line(panel: Optional[float], block: Optional[float]) -> tuple[str, ...]:
    uses = ((panel, "wing and tail panels"), (block, "the nose and belly blocks"))
    parts = [f"{density:g} kg/m³ for {what}" for density, what in uses if density is not None]
    if not parts:
        return ()
    return (f"Foam density: {', '.join(parts)}. These are typical EPP values, not a supplier's datasheet.",)


def epp_estimates(panel_density_kg_m3: Optional[float], block_density_kg_m3: Optional[float],
                  settings: FabricationSettings) -> tuple[str, ...]:
    """Every estimate behind an EPP foam wing, one sentence each (a density with no part of its kind is left out)."""
    panel_crush = settings.epp_panel_crush_allow_pa / PA_PER_MPA
    block_crush = settings.epp_block_crush_allow_pa / PA_PER_MPA
    bond = settings.epp_bond_shear_allow_pa / PA_PER_MPA
    return (
        *_density_line(panel_density_kg_m3, block_density_kg_m3),
        f"Foam crush allowables: {panel_crush:g} MPa for panels, {block_crush:g} MPa for the blocks. The spar "
        "channel and the glued length are checked against them with a safety factor of 1.5.",
        f"Foam bond (shear) allowable: {bond:g} MPa for the glue line between foam and spar.",
        f"Bare-foam drag factor {EPP_SURFACE_DRAG_FACTOR:g} on the wing and tail profile drag (unverified: foam "
        "surface finish and seams are not measured).",
        f"Belly landing: sink speed {BELLY_SINK_MS:.2f} m/s at take-off mass (the 7 ft/s floor of 14 CFR 23.473(d)), "
        f"{BELLY_ATTITUDE_DEG:g}° nose-up, belly pad crushing {PAD_STROKE_FRACTION * PERCENT:.0f} % of its thickness "
        f"(conservative: below the 0.60–0.66 densification strain measured for 45–60 kg/m³ EPP, {EPP_STROKE_SOURCE}).",
        f"Nose-in landing: at the stall speed (true airspeed at the launch site), nose block crushing "
        f"{NOSE_STROKE_FRACTION * PERCENT:.0f} % of its length (conservative: below the 0.60–0.66 densification "
        f"strain measured for 45–60 kg/m³ EPP, {EPP_STROKE_SOURCE}).",
        f"Foam wall around the spar channel: {FOAM_CHANNEL_WALL_M * MM_PER_M:g} mm (an estimate, and a sensitive one: "
        "a thicker wall leaves less foam depth for the spar, so a stiff enough tube may no longer fit).",
        "The foam gives no bending or torsion stiffness: the carbon spar carries all of it.",
    )


def hand_launch_estimates(limits: HandLaunchLimits) -> tuple[str, ...]:
    """The hand-launch limits the design is sized and flown to (spec 6.2)."""
    return (
        f"Hand-launch mass limit: at most {limits.max_mtow_kg:g} kg take-off mass.",
        f"Hand-launch stall cap: stall speed at most {limits.max_stall_speed_ms:.2f} m/s (true airspeed at the launch "
        "site).",
        f"Simulated throw: {limits.throw_speed_ms:.2f} m/s, {HAND_LAUNCH_STALL_MARGIN:g} times the stall cap.",
    )
