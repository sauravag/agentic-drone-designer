"""Fields of a sizing's output that follow from its requirements and its mass alone: its DoD group, the as-built pod it
was sized on, the wing material with its foam densities and a hand launch's throw speed (moved from `mission_solver`,
pod and boom plan Task 13e, to keep that module under its line limit)."""

from typing import Literal, Optional

from src.schemas.assumptions import DesignAssumptions
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.errors import BeyondGroup3Error, SizingDivergenceError
from src.tools.sizing.pod_record import built_pod_fields
from src.tools.sizing.spar_failure import ceiling_excess_text
from src.tools.sizing.topology import (GroupClassificationError, HandLaunchLimits, LaunchMethod, classify_group,
                                       hand_launch_limits)


def built_fields(built: Optional[BuiltMass]) -> dict[str, object]:
    """The as-built pod and the structure source of a design sized on a built mass (none without one; the closure
    sets the passes and "model estimate")."""
    if built is None:
        return {}
    return {**built_pod_fields(built.pod), "kit_pod_anchor_m": built.pod_anchor_m, "structure_source": "kit"}


def dod_group(mtow_kg: float) -> Literal[1, 2, 3]:
    try:
        return classify_group(mtow_kg)
    except GroupClassificationError as exc:
        raise BeyondGroup3Error(str(exc)) from exc
    except ValueError as exc:  # a non-physical mass
        raise SizingDivergenceError(str(exc)) from exc


def material_and_launch_fields(req: OperationalRequirements, assumptions: DesignAssumptions, launch: LaunchMethod,
                                mtow_kg: float) -> dict[str, object]:
    """The wing material with the foam densities it was sized with (EPP only), and the hand-launch throw speed
    (hand launch only; a design over the hand-launch mass limit diverges)."""
    hand_limits: Optional[HandLaunchLimits] = hand_launch_limits(req) if launch == "hand" else None
    if hand_limits is not None and mtow_kg > hand_limits.max_mtow_kg:
        raise SizingDivergenceError(f"hand launch needs MTOW <= {hand_limits.max_mtow_kg:g} kg (the hand-launch "
                                    f"mass limit, at most the Group 1 ceiling); this design sizes to {mtow_kg:.3f} kg, "
                                    f"{ceiling_excess_text(mtow_kg, hand_limits.max_mtow_kg)}")
    return {"wing_material": req.wing_material,
            "hand_launch_throw_speed_ms": None if hand_limits is None else hand_limits.throw_speed_ms,
            **foam_densities(req, assumptions)}


def foam_densities(req: OperationalRequirements, assumptions: DesignAssumptions) -> dict[str, Optional[float]]:
    """The foam densities sizing used, carried on the output so the kit builds with the same ones (EPP only)."""
    if req.wing_material != EPP_WING:
        return {"epp_panel_density_kg_m3": None, "epp_block_density_kg_m3": None}
    return {"epp_panel_density_kg_m3": assumptions.epp_panel_density_kg_m3,
            "epp_block_density_kg_m3": assumptions.epp_block_density_kg_m3}
