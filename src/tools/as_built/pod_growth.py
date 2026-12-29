"""The pod growth the centreline overwrap drives, with its cost (Task 6f2, ruling 2026-12-18).

The kit pod search (`kit_pod.kit_pod`) widens the pod until the centreline overwrap fits between the
wing-box plates (R24), as it always has. This makes that growth visible: the growth is the built pod less the pod the
same search gives with the overwrap's fit unchecked (`kit_pod.overwrap_free_pod`), never below sizing's own pod
(what sizing gave is not the overwrap's growth); both pods are the default-station kit's (`kit_gate`). Its cost is
- pod mass: the kit pod model's areal density (`kit_structure.KIT_POD_AREAL_DENSITY_KG_M2`, 1.54 kg/m2, frozen
  2026-12-29 with the round kit) over the wetted area the growth adds (of round pods pi POD_WETTED_FACTOR D(D L)),
  each pod at its own required length (review I-1);
- drag: sizing's own fuselage term (`aero_model.fuselage_drag_ratio`, times MISC_DRAG_FACTOR) at the built pod less at
  the pod without the overwrap, at the cruise speed and the service ceiling sizing uses.
The closure books it on `SizingOutput.overwrap_pod_growth`; the pod rows (report and results panel) and the run
warnings show it; 6g's critic reads its `growth_m`. Reporting only: no pod, mass or drag figure moves.
"""

import math
from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import OverwrapPodGrowth, SizingOutput
from src.tools.aero_cad import components
from src.tools.sizing.aero_model import MISC_DRAG_FACTOR, air_properties, fuselage_drag_ratio, reynolds_number
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.kit_structure import KIT_POD_AREAL_DENSITY_KG_M2
from src.tools.sizing.pod_record import on_contents_pod, sized_pod
from src.tools.sizing.pod_shape import POD_WETTED_FACTOR, PodShape

OVERWRAP_GROWTH_LABEL: Final[str] = "Pod growth for the overwrap"
OVERWRAP_GROWTH_WARNING: Final[str] = "Pod widened for the centreline overwrap"
MM_PER_M: Final[float] = 1e3
G_PER_KG: Final[float] = 1e3
PERCENT: Final[float] = 100.0


def _at_required_length(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape) -> PodShape:
    """A round `pod` at the length its parts need; a flat one's length came from its contents already."""
    if not pod.is_round:
        return pod
    return PodShape.round_pod(pod.width_m, components.required_fuselage_length_m(sizing, bom, pod.width_m))


def _fuselage_cd0(sizing: SizingOutput, req: OperationalRequirements, pod: PodShape) -> float:
    """Sizing's fuselage drag term (misc factor included) for `pod`."""
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    reynolds = reynolds_number(rho, req.cruise_speed_ms, pod.length_m, mu)
    return MISC_DRAG_FACTOR * fuselage_drag_ratio(pod, reynolds, sizing.wing_area_m2)


def _added_area_m2(pod: PodShape, without: PodShape) -> float:
    """The wetted area `pod` has more than `without`."""
    if not pod.is_round:
        return pod.wetted_area_m2 - without.wetted_area_m2
    # one product over the difference: subtracting two wetted areas instead would move the last bit of saved records
    return math.pi * POD_WETTED_FACTOR * (pod.width_m * pod.length_m - without.width_m * without.length_m)


def overwrap_pod_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements,
                        settings: FabricationSettings, built: BuiltMass) -> Optional[OverwrapPodGrowth]:
    """The growth the overwrap drove in `built`'s pod, with its mass and CD0 cost (module docstring); None when the
    overwrap did not widen the pod."""
    from src.tools.fabrication.kit_pod import overwrap_free_pod  # noqa: PLC0415 (lazy: the texts need no CAD stack)

    free = overwrap_free_pod(sizing, bom, settings, built.pod, built.pod_anchor_m).grown_to(
        sized_pod(on_contents_pod(sizing)))
    if free.width_m >= built.pod.width_m:
        return None
    pod, without = (_at_required_length(sizing, bom, shape) for shape in (built.pod, free))
    cd0 = _fuselage_cd0(sizing, req, pod) - _fuselage_cd0(sizing, req, without)
    joint = built.wing_joint
    return OverwrapPodGrowth(pod_without_m=without.width_m, pod_m=pod.width_m,
                             mass_kg=KIT_POD_AREAL_DENSITY_KG_M2 * _added_area_m2(pod, without), cd0_delta=cd0,
                             wrap_bound_m=None if joint is None else joint.wrap_length_m,
                             wrap_cut_m=wrap_cut_m(sizing, bom, built.pod, settings))


def wrap_cut_m(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings) -> Optional[float]:
    """The centreline wrap the kit cuts on `pod`: both laps of its own spar's overwrap at the default wing station, as
    `kit_gate.default_station_kit` chooses that spar; None where the kit chooses none there."""
    from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: PLC0415 (the CAD stack, as above)
    from src.tools.fabrication.build_kit import stiffened_spar_plan  # noqa: PLC0415
    from src.tools.fabrication.kit_gate import default_station_layout  # noqa: PLC0415
    from src.tools.fabrication.spar_choice import wing_box_overwrap  # noqa: PLC0415
    from src.tools.fabrication.tubes import KitUnavailable, WRAP_SIDES, plate_loads  # noqa: PLC0415
    try:
        layout = default_station_layout(sizing, bom, pod, settings)
        spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), settings)
        return WRAP_SIDES * wing_box_overwrap(layout, spar, plate_loads(sizing, settings), settings, fit=False).lap_m
    except KitUnavailable:
        return None


def forecast_overwrap_growth(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                             root_scale: float) -> tuple[float, float]:
    """(the growth now, the growth at `root_scale`): the kit pod search with and without the overwrap's fit checked, on
    `sizing` as it is and with only its root scale changed (Task 6g ruling on concern 1: the critic forecasts a root
    step's effect on the overwrap growth this cheaply, with no full pipeline, before it takes the step). Both from the
    same search, from the closure's anchor pod, so the comparison carries no bias of the method."""
    return _search_growth_m(sizing, bom, settings), _search_growth_m(
        sizing.model_copy(update={"root_thickness_scale": root_scale}), bom, settings)


def forecast_overwrap_gap(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                          root_scale: float) -> Optional[tuple[float, float]]:
    """(the overwrap gap now, the gap at `root_scale`), each on the pod the kit pod search gives from the closure's
    anchor (`_search_pod`), read from the kit's own refusal (`overwrap.OverwrapGap`: needed - available). A kit that
    builds has no gap (0.0). None when either kit is refused for another cause: the forecast then decides nothing and
    the step is tried (ruling B1, Task 6 fix round 1: the gap is forecast like the growth)."""
    now = _kit_gap_m(sizing, bom, settings)
    then = _kit_gap_m(sizing.model_copy(update={"root_thickness_scale": root_scale}), bom, settings)
    return None if now is None or then is None else (now, then)


def _kit_gap_m(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings) -> Optional[float]:
    from src.tools.fabrication.kit import KitUnavailable  # noqa: PLC0415 (the CAD stack, as `_search_growth_m`)
    from src.tools.fabrication.kit_gate import default_station_kit  # noqa: PLC0415
    from src.tools.fabrication.overwrap import OverwrapGap  # noqa: PLC0415

    sizing = on_contents_pod(sizing)
    try:
        default_station_kit(sizing, bom, _search_pod(sizing, bom, settings), settings)
    except OverwrapGap as gap:
        return gap.shortfall
    except KitUnavailable:
        return None
    return 0.0


def _search_pod(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings) -> PodShape:
    """The kit pod search's pod from the closure's anchor (`_search_growth_m`'s)."""
    from src.tools.fabrication.kit_pod import kit_pod  # noqa: PLC0415

    return kit_pod(sizing, bom, settings, anchor_m=_search_anchor_m(sizing, bom)).pod


def _search_anchor_m(sizing: SizingOutput, bom: SelectedBOM) -> float:
    """The closure's own search start (6g review I4): its first-pass pod, `kit_pod_anchor_m`, as the closure and the
    CAD build search; a sizing that carries none (no kit closure) starts where `kit_pod.pod_search_start_m` does. That
    start houses an internal payload (master merge: payload placement's COTS-fit pod includes it), so the overwrap's
    growth and its forecast are measured beyond the payload's, as MAX_POD_GROWTH caps only the kit's widening."""
    from src.tools.fabrication.kit_pod import pod_search_start_m  # noqa: PLC0415

    return sizing.kit_pod_anchor_m or pod_search_start_m(sizing, bom)


def _search_growth_m(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings) -> float:
    from src.tools.fabrication.kit_pod import overwrap_free_pod  # noqa: PLC0415

    sizing = on_contents_pod(sizing)
    pod = _search_pod(sizing, bom, settings)
    free = overwrap_free_pod(sizing, bom, settings, pod, _search_anchor_m(sizing, bom))
    return max(pod.width_m - max(free.width_m, sized_pod(sizing).width_m), 0.0)


def overwrap_growth_text(growth: OverwrapPodGrowth, cd0: float) -> str:
    """Both pods, the growth and its cost; `cd0` is the design's, which the CD0 share is of."""
    return (f"{growth.pod_without_m * MM_PER_M:.1f} → {growth.pod_m * MM_PER_M:.1f} mm "
            f"(+{growth.growth_m * MM_PER_M:.1f} mm) in the kit pod search at the default wing station, so the "
            f"centreline overwrap fits between the wing-box plates; cost about +{growth.mass_kg * G_PER_KG:.0f} g "
            f"of pod (at the kit pod's {KIT_POD_AREAL_DENSITY_KG_M2:.2f} kg/m² areal density, frozen 2026-12-29) "
            f"and CD0 +{growth.cd0_delta:.5f} (+{PERCENT * growth.cd0_delta / cd0:.1f} %)")


def overwrap_growth_warning(sizing: SizingOutput) -> Optional[str]:
    """The run warning for a design whose pod the overwrap widened; None otherwise."""
    growth = sizing.overwrap_pod_growth
    if growth is None:
        return None
    return f"{OVERWRAP_GROWTH_WARNING}: {overwrap_growth_text(growth, sizing.cd0)}."
