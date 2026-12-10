"""The kit-structure sizing model (later-queue item A): what an EPP (foam) kit's non-surface structure weighs, so the
closure's first pass sizes a kit-eligible EPP design on the kit it will build rather than on the generic estimate.
EPP only (user decision 2026-12-10, ruling L-13): a built-up kit keeps the generic model, whose wing and tail
estimates run above the kit's and so offset its under-booked pod (its closure already settles at 0 %); booking only
the pod side would leave it about 11 % heavy on the first pass.

Four items, all from the kit's own rules and stock:
- the pod is booked at the kit's pod-diameter floor (`kit_pod.kit_fuselage_diameter_m`) when that is wider than the
  sized pod (the drag sees it too; sizing's geometry diameter, the cruise-propeller limit and the gear stay sized);
- the pod's areal density is the kit's plywood crutch-and-former pod's (`KIT_POD_AREAL_DENSITY_KG_M2`, derived by
  `scripts/derive_kit_pod_density.py`), over sizing's wetted area at the kit pod;
- the tail boom is the stock tube rule R13 picks at the kit pod (`tubes.boom_tube` of `tail_boom_diameter_m`), at the
  run's carbon density;
- the glue is the kit's `glue_fraction` of the glued structure: the pod less its ironed-on cover, the tail boom, and
  the wing and tail spar tubes (the foam itself is bonded with thin glue lines, `kit_mass`).
Lift booms are untouched. All values SI.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from src.schemas.fabrication import FabricationSettings
from src.tools.sizing.aero_model import FUSELAGE_WETTED_FACTOR
from src.tools.sizing.layouts import BoomSet, tail_boom_diameter_m

if TYPE_CHECKING:  # mass_model imports this module
    from src.tools.sizing.mass_model import Geometry

# Mean over the kit-built references at their closed state of ledger `fuselage` / (pi D L FUSELAGE_WETTED_FACTOR):
# 3 mm birch formers, crutch, plates and bulkheads at BIRCH_DENSITY_KG_M3, balsa stringers, the 0.24 kg/m2 cover;
# per-reference values g1 1.3218, g1_vtail 1.4715, g1_hand 1.4913, g1_epp_hand 1.5073 kg/m2 (mean 1.4480); master
# 7cea206 (scripts/derive_kit_pod_density.py; on feat/later-queue 505f7d6, before this model: g1 1.3396, mean 1.4524,
# the same 1.45 to 3 s.f.; after this model and the NightHawk2-UZ swap, later-queue Tasks 12-13: g1_epp_hand 1.5042,
# mean 1.4517, still 1.45).
KIT_POD_AREAL_DENSITY_KG_M2: Final[float] = 1.45
TAIL_BOOM_KEY: Final[str] = "tail_boom"


@dataclass(frozen=True)
class KitStructure:
    """The run's fabrication settings and the kit's pod-diameter floor (`kit_pod.kit_fuselage_diameter_m`)."""

    settings: FabricationSettings
    pod_floor_m: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.pod_floor_m) and self.pod_floor_m > 0.0):
            raise ValueError(f"kit structure: the pod floor must be positive and finite, got {self.pod_floor_m!r}")


def kit_pod_diameter_m(sized_diameter_m: float, kit: KitStructure) -> float:
    """The pod the kit builds: the sized pod, widened to the kit's floor."""
    return max(sized_diameter_m, kit.pod_floor_m)


def _tail_boom_kg(booms: Sequence[BoomSet], pod_m: float, settings: FabricationSettings) -> dict[str, float]:
    """The centre tail boom at the R13 stock tube for the kit pod (none without a tail boom)."""
    from src.tools.fabrication.tubes import boom_tube  # noqa: PLC0415 (lazy: the CAD stack is optional for sizing)

    tail = [boom for boom in booms if boom.name == TAIL_BOOM_KEY]
    if not tail:
        return {}
    area_m2 = boom_tube(tail_boom_diameter_m(pod_m), settings).area_m2
    return {TAIL_BOOM_KEY: sum(b.count * b.length_m for b in tail) * area_m2 * settings.carbon_density_kg_m3}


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
    pod_m = kit_pod_diameter_m(geom.fuselage_diameter_m, kit)
    wetted_m2 = math.pi * pod_m * geom.fuselage_length_m * FUSELAGE_WETTED_FACTOR
    boom = _tail_boom_kg(booms, pod_m, settings)
    glued = ((KIT_POD_AREAL_DENSITY_KG_M2 - settings.fuselage_cover_kg_m2) * wetted_m2 + sum(boom.values())
             + glued_wing_kg + glued_tail_kg)
    return {"fuselage": KIT_POD_AREAL_DENSITY_KG_M2 * wetted_m2, **boom,
            "glue_hardware": settings.glue_fraction * glued}


__all__ = ["KIT_POD_AREAL_DENSITY_KG_M2", "KitStructure", "kit_pod_diameter_m", "kit_structure_items"]
