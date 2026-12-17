"""The pod growth the centreline overwrap drives, with its cost (Task 6f2, ruling 2026-12-18).

The kit pod search (`kit_pod.kit_fuselage_diameter_m`) widens the pod until the centreline overwrap fits between the
wing-box plates (R24), as it always has. This makes that growth visible: the growth is the built pod less the pod the
same search gives with the overwrap's fit unchecked (`kit_pod.overwrap_free_pod_m`); its cost is
- pod mass: the built pod's ledger mass (`fuselage`) per wetted area (pi D L, the kit-structure model's areal-density
  form) times the wetted area the growth adds, each pod at its own required length (an estimate: formers, crutch and
  plates do not all scale with the wetted area);
- drag: sizing's own fuselage term (`aero_model.fuselage_drag_ratio`, times MISC_DRAG_FACTOR) at the built pod less at
  the pod without the overwrap, at the cruise speed and the service ceiling sizing uses.
The closure books it on `SizingOutput.overwrap_pod_growth`; the pod rows (report and results panel) and the run
warnings show it; 6g's critic reads its `growth_m`. Reporting only: no pod, mass or drag figure moves.
"""

from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import OverwrapPodGrowth, SizingOutput
from src.tools.aero_cad import components
from src.tools.sizing.aero_model import MISC_DRAG_FACTOR, air_properties, fuselage_drag_ratio, reynolds_number
from src.tools.sizing.built_mass import BuiltMass

OVERWRAP_GROWTH_LABEL: Final[str] = "Pod growth for the overwrap"
OVERWRAP_GROWTH_WARNING: Final[str] = "Pod widened for the centreline overwrap"
POD_LEDGER_KEY: Final[str] = "fuselage"
MM_PER_M: Final[float] = 1e3
G_PER_KG: Final[float] = 1e3
PERCENT: Final[float] = 100.0


def _fuselage_cd0(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements, diameter_m: float) -> float:
    """Sizing's fuselage drag term (misc factor included) for a pod of `diameter_m` at its required length."""
    length = components.required_fuselage_length_m(sizing, bom, diameter_m)
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    reynolds = reynolds_number(rho, req.cruise_speed_ms, length, mu)
    return MISC_DRAG_FACTOR * fuselage_drag_ratio(length, diameter_m, reynolds, sizing.wing_area_m2)


def _wetted_dl(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float) -> float:
    return diameter_m * components.required_fuselage_length_m(sizing, bom, diameter_m)


def overwrap_pod_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements,
                        settings: FabricationSettings, built: BuiltMass) -> Optional[OverwrapPodGrowth]:
    """The growth the overwrap drove in `built`'s pod, with its mass and CD0 cost (module docstring); None when the
    overwrap did not widen the pod."""
    from src.tools.fabrication.kit_pod import overwrap_free_pod_m  # noqa: PLC0415 (lazy: the texts need no CAD stack)

    pod_m = built.pod_diameter_m
    without_m = overwrap_free_pod_m(sizing, bom, settings, pod_m, built.pod_anchor_m)
    if without_m >= pod_m:
        return None
    added = 1.0 - _wetted_dl(sizing, bom, without_m) / _wetted_dl(sizing, bom, pod_m)
    cd0 = _fuselage_cd0(sizing, bom, req, pod_m) - _fuselage_cd0(sizing, bom, req, without_m)
    return OverwrapPodGrowth(pod_without_m=without_m, pod_m=pod_m, mass_kg=built.items[POD_LEDGER_KEY] * added,
                             cd0_delta=cd0)


def overwrap_growth_text(growth: OverwrapPodGrowth, cd0: float) -> str:
    """Both pods, the growth and its cost; `cd0` is the design's, which the CD0 share is of."""
    return (f"{growth.pod_without_m * MM_PER_M:.1f} → {growth.pod_m * MM_PER_M:.1f} mm "
            f"(+{growth.growth_m * MM_PER_M:.1f} mm) so the centreline overwrap fits between the wing-box plates; "
            f"cost about +{growth.mass_kg * G_PER_KG:.0f} g of pod (estimate: the built pod's mass per wetted area) "
            f"and CD0 +{growth.cd0_delta:.5f} (+{PERCENT * growth.cd0_delta / cd0:.1f} %)")


def overwrap_growth_warning(sizing: SizingOutput) -> Optional[str]:
    """The run warning for a design whose pod the overwrap widened; None otherwise."""
    growth = sizing.overwrap_pod_growth
    if growth is None:
        return None
    return f"{OVERWRAP_GROWTH_WARNING}: {overwrap_growth_text(growth, sizing.cd0)}."
