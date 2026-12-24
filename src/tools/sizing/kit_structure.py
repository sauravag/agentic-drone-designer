"""The kit-structure sizing model (later-queue item A): what an EPP (foam) kit's non-surface structure weighs, so the
closure's first pass sizes a kit-eligible EPP design on the kit it will build rather than on the generic estimate.
EPP only (user decision 2026-12-10, ruling L-13): a built-up kit keeps the generic model, whose wing and tail
estimates run above the kit's and so offset its under-booked pod (its closure already settles at 0 %); booking only
the pod side would leave it about 11 % heavy on the first pass.

Four items, all from the kit's own rules and stock:
- the pod is booked at the kit's pod-width floor (`fabrication.kit_pod.kit_pod`) when that is wider than the
  sized pod (the drag sees it too; sizing's own pod, the cruise-propeller limit and the gear stay sized);
- the pod's areal density is the kit's plywood crutch-and-former pod's (`KIT_POD_AREAL_DENSITY_KG_M2`, derived by
  `scripts/derive_kit_pod_density.py`), over sizing's wetted area at the kit pod;
- the tail boom is the tube the design chose, else the stock tube rule R13 picks at the kit pod (`tubes.boom_tube` of
  `pod_boom_diameter_m`), at the run's carbon density;
- the glue is the kit's `glue_fraction` of the glued structure: the pod less its 1.5 mm balsa sheet cover, the tail
  boom, and the wing and tail spar tubes (the foam itself is bonded with thin glue lines, `kit_mass`).
Lift booms are untouched. All values SI.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.sizing.layouts import BoomSet, pod_boom_diameter_m
from src.tools.sizing.pod_shape import PodShape

if TYPE_CHECKING:  # mass_model imports this module
    from src.tools.sizing.mass_model import Geometry

# The EPP kit pod's ledger `fuselage` / (pi D L POD_WETTED_FACTOR) at its closed state, on round pods (a flat pod uses
# it as it is until the pod shape plan's Task 17 re-derives it): 3 mm birch formers, crutch,
# plates and bulkheads at BIRCH_DENSITY_KG_M3, balsa stringers and the 1.5 mm balsa sheet cover (0.24 kg/m2).
# Ruling L-16 (Tasks 12-13 review M1): derived from the EPP pod(s) the model books (ruling L-13: EPP only), i.e.
# g1_epp_hand, by scripts/derive_kit_pod_density.py: 1.5042 kg/m2 at 1.45, and 1.5042 again at 1.50 (self-consistent).
# Before L-16 it was 1.45, the mean over g1 1.3218, g1_vtail 1.4715, g1_hand 1.4913 and g1_epp_hand 1.5073 (master
# 7cea206), three of them built-up pods this model no longer books.
# Gust-flutter Task 17 (coordinator ruling, the script's fixed-point rule): g1_epp_hand closes at its gust rating
# (decision A). At 1.50 its rating is 9.1 m/s and the derivation 1.5458 (1.55); at 1.55 the rating is 9.0 m/s and the
# derivation 1.5427 (1.54); at 1.54 the rating is 9.0 m/s and the derivation 1.5433 (1.54): the fixed point.
KIT_POD_AREAL_DENSITY_KG_M2: Final[float] = 1.54
TAIL_BOOM_KEY: Final[str] = "tail_boom"


@dataclass(frozen=True)
class KitStructure:
    """The run's fabrication settings and the kit's pod-width floor (`fabrication.kit_pod.kit_pod`)."""

    settings: FabricationSettings
    pod_floor_m: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.pod_floor_m) and self.pod_floor_m > 0.0):
            raise ValueError(f"kit structure: the pod floor must be positive and finite, got {self.pod_floor_m!r}")


def kit_pod(sized: PodShape, kit: KitStructure) -> PodShape:
    """The pod the kit builds: the sized pod, widened to the kit's floor."""
    return sized.widened_to(kit.pod_floor_m)


def _tail_boom_kg(booms: Sequence[BoomSet], pod: PodShape, settings: FabricationSettings) -> dict[str, float]:
    """The centre tail boom at the design's own tube, else at the R13 stock tube for the kit pod (none without one)."""
    from src.tools.fabrication.tubes import boom_tube  # noqa: PLC0415 (lazy: the CAD stack is optional for sizing)

    tail = [boom for boom in booms if boom.name == TAIL_BOOM_KEY]
    if not tail:
        return {}
    section = boom_tube(pod_boom_diameter_m(pod), settings) if tail[0].bore_m is None else TubeStock(
        od_m=tail[0].diameter_m, id_m=tail[0].bore_m)
    return {TAIL_BOOM_KEY: sum(b.count * b.length_m for b in tail) * section.area_m2 * settings.carbon_density_kg_m3}


def _check_glued(name: str, glued_kg: float, item_kg: float) -> None:
    if not (math.isfinite(glued_kg) and 0.0 <= glued_kg <= item_kg):
        raise ValueError(f"kit structure: the glued {name} ({glued_kg!r} kg) must lie within its item ({item_kg} kg)")


def kit_structure_items(geom: "Geometry", booms: Sequence[BoomSet], wing_kg: float, tail_kg: float,
                        glued_wing_kg: float, glued_tail_kg: float, kit: KitStructure) -> dict[str, float]:
    """The kit's `fuselage`, `tail_boom` (absent without a tail boom) and `glue_hardware` items [kg] (module
    docstring). `glued_wing_kg` / `glued_tail_kg` are the glued shares (the spar tubes) of the `wing_kg` / `tail_kg`
    items."""
    _check_glued("wing", glued_wing_kg, wing_kg)
    _check_glued("tail", glued_tail_kg, tail_kg)
    settings = kit.settings
    pod = kit_pod(geom.pod, kit)
    wetted_m2 = pod.wetted_area_m2
    boom = _tail_boom_kg(booms, pod, settings)
    glued = ((KIT_POD_AREAL_DENSITY_KG_M2 - settings.fuselage_cover_kg_m2) * wetted_m2 + sum(boom.values())
             + glued_wing_kg + glued_tail_kg)
    return {"fuselage": KIT_POD_AREAL_DENSITY_KG_M2 * wetted_m2, **boom,
            "glue_hardware": settings.glue_fraction * glued}


__all__ = ["KIT_POD_AREAL_DENSITY_KG_M2", "KitStructure", "kit_pod", "kit_structure_items"]
