"""The full kit gate for pod sizing (ruling T4-1): does the laser-cut / EPP kit build on a pod?

`kit_pod.kit_pod` first sizes the pod for the sliders (former openings, a round pod's battery under the wing box);
many kit checks depend on the pod as well (spar insertion, wing-box plate webs, the centreline overwrap between the
plates, the payload's crutch rails, foam blocks...). Rather than re-implement each, the gate builds the kit itself at
DEFAULT_WING_STATION around the fixed parts (cruise motor, payload, lift motors, a hybrid's tank and generator on the
wing's aerodynamic centre, the external avionics) and reports the refusal. An internal payload goes where that kit can
take it: clear of the hybrid stack and out of the wing box (`clear_payload`, a first kit built without it). The
sliders are left out: their own openings are pod_fits_kit's checks, and their place is the packer's.

A flat pod's kit also gets a battery, though only the packer knows where it goes: the hatch over it and the tray under
it have mass, and the closure should book them. The stand-in stands at the first place beside the wing's tubes that
holds it (`stand_in_battery`). The wing's joint is settled on the pod asked for, and a kit that comes out "not ready to
build" counts as refused. (A round pod's is delivered with the fault on its build sheet.)

Results are cached per design and pod.
"""

import functools
from dataclasses import dataclass, replace
from typing import Final, Optional, Sequence

from pydantic import BaseModel

from src.schemas.components import SelectedBOM
from src.schemas.payload_mount import is_internal_mount, mount_of
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.nose_gear import nose_fittings
from src.tools.aero_cad.placed import HAND_LAUNCH
from src.tools.aero_cad.layout import DEFAULT_WING_STATION, AircraftLayout, layout_from_sizing
from src.tools.electrical.placement import AvionicsPlacementError, external_avionics
from src.tools.fabrication.build_kit import build_kit, kit_eligible, stiffened_spar_plan  # kit_eligible: re-exported
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.kit_structure import (Box3, clear_of_structure, clear_payload_stations, component_box,
                                                 structure_boxes, wing_box_keepout)
from src.tools.fabrication.refusals import PodSide
from src.tools.fabrication.round_pod_kit import round_pod_refusal
from src.tools.fabrication.side_plate_tabs import passes
from src.tools.fabrication.slider_fit import fits_kit, seat_low, side_too_small
from src.tools.fabrication.spar_choice import wing_box_overwrap
from src.tools.fabrication.spar_insert_plan import CapacityRecord, refusal_capacity
from src.tools.fabrication.tubes import plate_loads
from src.tools.fabrication.wing_joint import seated_layout, settled_joint
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint
from src.units import MM_PER_M

GATE_CACHE_SIZE: Final[int] = 512
GPS_NAMES: Final[tuple[str, str]] = ("gps_mast", "gps")
REACH_GROWTH: Final[float] = 1.10
REACH_GROWTH_BASIS: Final[str] = (
    "stand-in, 2026-12-25: how much wider a flat pod may get so that a key turns or a part comes out. In the "
    "closures of g1 and g1_vtail 2 to 9 % cured such a fault, or no width up to the search's own cap did, and "
    "trying them all took 100 s a pass. The kit then reads not ready, with the reason")
POD_KEY_DECIMALS: Final[int] = 7  # 0.1 micrometre: well inside the pod bisection tolerance


def _structure_of(sizing: SizingOutput, layout: AircraftLayout, placed: Sequence[PlacedComponent],
                  settings: FabricationSettings) -> tuple[Box3, ...]:
    """The structure of the kit built around `placed` (none when no kit can be built: nothing to keep out of)."""
    try:
        kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, settings)
    except (KitUnavailable, PusherBoomClearanceError):
        return ()
    return structure_boxes(kit, settings)


def clear_payload(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout, others: Sequence[PlacedComponent],
                  keep_clear: Sequence[PlacedComponent], settings: FabricationSettings) -> PlacedComponent:
    """The payload where a kit built around `others` can take it, for callers that place no sliders (pod sizing, kit
    tests): an internal one at the first of `clear_payload_stations` (clear of `keep_clear` and of that kit's
    structure, nearest the constant section's centre) leaving the sliders' run free, else the first of them, else
    `internal_payload_x_m`'s station (the collision count reports it); an external one at the chin. A stand-in: the
    packer chooses among the same stations by balancing the sliders (`cad_packer`), so the packed station may
    differ."""
    if components.internal_payload_box(bom) is None:
        return components.payload(bom, layout, hand_launched=sizing.launch_method == HAND_LAUNCH)
    stations = clear_payload_stations(bom, layout, keep_clear, _structure_of(sizing, layout, others, settings))
    x: float = components.internal_payload_x_m(bom.built_payload.length_m, layout, keep_clear,
                                               components.slider_run_m(sizing, bom), stations or None)
    return components.payload(bom, layout, x_m=x)


def _fixed_parts(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                 settings: FabricationSettings = DEFAULT_FABRICATION) -> list[PlacedComponent]:
    """The parts at fixed stations, as the packer places them (a hybrid's tank on the wing AC as the NP stand-in), the
    payload clear of the hybrid stack and of the kit's structure (`clear_payload`)."""
    hybrid = components.hybrid_parts(sizing, bom, layout, layout.wing.x_ac_m)
    motor, lift = components.cruise_motor(bom, layout), components.vtol_motors(bom, layout)
    item = clear_payload(sizing, bom, layout, [motor, *hybrid, *lift], hybrid, settings)
    parts = [motor, item, *hybrid, *lift, *nose_fittings(bom, layout)]
    try:
        return [*parts, *external_avionics(bom, layout, item)]
    except AvionicsPlacementError:
        return parts  # the packer reports that per station; the kit gate is about the pod


def _json(model: BaseModel) -> str:
    """A model as JSON without its computed fields (so it validates back under extra="forbid")."""
    return model.model_dump_json(exclude=set(type(model).model_computed_fields))


def _unseated_layout(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
                     settings: FabricationSettings) -> AircraftLayout:
    diameter_m, plate_m = bom.cruise_propeller.diameter_m, settings.sheet_for("plate").thickness_m
    return components.with_bom_propeller(layout_from_sizing(sizing, DEFAULT_WING_STATION, pod, diameter_m, plate_m),
                                         bom)


def settled_on(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings) -> WingJoint:
    """The wing's joint as the kit settles it on a flat `pod` (`wing_joint.settled_joint`; its refusals too)."""
    return settled_joint(sizing, _unseated_layout(sizing, bom, pod, settings), settings)


def default_station_layout(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
                           settings: FabricationSettings = DEFAULT_FABRICATION) -> AircraftLayout:
    """The layout the kit gate builds on: `pod` (never below sizing's own, `layout_from_sizing`) with the wing at
    DEFAULT_WING_STATION, in a flat pod at the height of the joint settled there (`settled_on`)."""
    layout = _unseated_layout(sizing, bom, pod, settings)
    if layout.pod.is_round:  # no kit on it (Task 16); the layout is still asked for (`closure._spar_refusal`)
        return layout
    return components.with_bom_propeller(seated_layout(sizing, layout, settled_joint(sizing, layout, settings)), bom)


def stand_in_battery(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout, settings: FabricationSettings,
                     others: Sequence[PlacedComponent] = (), *, fit_overwrap: bool = True) -> PlacedComponent:
    """The battery in a flat pod as low as the formers allow, at the first place beside the wing's tubes that holds it:
    just ahead of the fore former, else just behind the tubes and their wrap, clear of the `others`. When neither does
    the refusal names the side of the pod that fails: the section, when it is too small for the battery anywhere, else
    the length."""
    spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), settings, fit_overwrap=fit_overwrap)
    wrap = wing_box_overwrap(layout, spar, plate_loads(sizing, settings), settings, fit=fit_overwrap)
    wing_box = wing_box_keepout(layout, spar, wrap.od_m, settings)
    battery = seat_low(components.sliders(sizing, bom)[0], layout.pod, settings)
    half_m, boxes = 0.5 * battery.size_m[0], [component_box(other) for other in others]
    for x_m in (wing_box.x0_m - half_m, wing_box.x1_m + half_m):
        placed = battery.at_x(x_m)
        if fits_kit(placed, layout, settings) and clear_of_structure(placed, boxes):
            return placed
    side = side_too_small(battery, layout, settings) or "length"
    axis, word = {"length": (0, "long"), "width": (1, "wide"), "height": (2, "high")}[side]
    pod_m = (layout.pod.length_m, layout.pod.width_m, layout.pod.height_m)[axis]
    raise KitUnavailable(f"the battery, {battery.size_m[axis] * MM_PER_M:.0f} mm {word}, has no place beside the wing's "
                         f"tubes in a pod {pod_m * MM_PER_M:.0f} mm {word}", grows=side)


def default_station_parts(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                          settings: FabricationSettings, *, fit_overwrap: bool = True) -> list[PlacedComponent]:
    """What `default_station_kit` builds the kit around."""
    parts = _fixed_parts(sizing, bom, layout, settings)
    parts = [part for part in parts if part.name not in GPS_NAMES]
    return [*parts, stand_in_battery(sizing, bom, layout, settings, parts, fit_overwrap=fit_overwrap)]


def default_station_kit(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
                        settings: FabricationSettings, *, fit_overwrap: bool = True) -> Kit:
    """The kit built on `pod` at DEFAULT_WING_STATION around the fixed parts, in a flat pod with the stand-in battery;
    raises `KitUnavailable` or `PusherBoomClearanceError` when it cannot be built (`fit_overwrap` as `build_kit`). A
    flat pod's comes without the GPS: its mast goes between the lids, which the packer knows, and which checks it. A
    round pod gets no kit (Task 16): refused before its layout is worked out."""
    if pod.is_round:
        raise round_pod_refusal(sizing, is_internal_mount(mount_of(bom.built_payload)))
    layout = default_station_layout(sizing, bom, pod, settings)
    parts = default_station_parts(sizing, bom, layout, settings, fit_overwrap=fit_overwrap)
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), parts, settings, fit_overwrap=fit_overwrap)


@dataclass(frozen=True)
class PodRefusal:
    """Why no kit builds on a pod: the kit's own text, the side of the pod that has to grow (`KitUnavailable.grows`;
    None when no pod cures it), the size it needs when that is known, and the refusal's `cause`
    (e.g. `overwrap_gap`; None for a plain one). `of_whole_kit`: the kit built at the default wing station says so, and
    another station or another tail boom may cure it; else a check of the pod's own sizes does. `most_growth`: how many
    times as large the side may get for it (None: as the search allows). `cap_first`: ask the largest pod first, for a
    whole kit is built for each pod asked (a wing box too weak at any height cost g1_vtail 190 s a pass)."""

    text: str
    grows: Optional[PodSide] = "width"
    needed_m: Optional[float] = None
    cause: Optional[str] = None
    of_whole_kit: bool = False
    most_growth: Optional[float] = None
    cap_first: bool = False
    capacity: Optional[CapacityRecord] = None  # a wing spar refusal's record (`refusal_capacity`; the root step's)


def refusal_of(exc: Exception) -> PodRefusal:
    """What `exc`, a `KitUnavailable` or a `PusherBoomClearanceError`, says. The latter's boom ends ahead of its root:
    no wider or taller pod cures that."""
    return PodRefusal(str(exc), getattr(exc, "grows", "length"), getattr(exc, "needed_m", None),
                      cause=getattr(exc, "cause", None), capacity=refusal_capacity(exc))


def not_ready(kit: Kit) -> Optional[PodRefusal]:
    """A flat pod's kit that is not ready to build. A deeper wing box carries more; what is stuck needs a little room
    beside it (REACH_GROWTH); no pod gives a motor in the nose or a tail boom the mount it lacks
    (`TabReport.mount_fault`), nor an opening over a wing bolt (`TabReport.cured_by`)."""
    report = kit.side_plates
    if report is None or report.is_ready:
        return None
    if report.fault is not None and report.fault == report.mount_fault:
        return PodRefusal(report.fault, None)
    is_weak = report.worst is not None and not passes((report.worst,))
    text = report.fault or "the kit is not ready to build"
    if report.cured_by is None and not is_weak:  # e.g. no opening over a wing bolt: no pod cures it (review I2)
        return PodRefusal(text, None)
    if is_weak:
        return PodRefusal(text, "height", cap_first=True)
    return PodRefusal(text, "width", most_growth=REACH_GROWTH)


@functools.lru_cache(maxsize=GATE_CACHE_SIZE)
def _refusal(sizing_json: str, bom_json: str, pod: PodShape, settings_json: str,
             fit_overwrap: bool) -> Optional[PodRefusal]:
    """The kit's refusal on `pod`, or None when it builds (a pure function of hashable inputs, so it can be cached)."""
    sizing = SizingOutput.model_validate_json(sizing_json)
    bom = SelectedBOM.model_validate_json(bom_json)
    settings = FabricationSettings.model_validate_json(settings_json)
    try:
        kit = default_station_kit(sizing, bom, pod, settings, fit_overwrap=fit_overwrap)
        refused = not_ready(kit)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        refused = refusal_of(exc)
    return None if refused is None else replace(refused, of_whole_kit=True)


def _asked_pod(pod: PodShape) -> PodShape:
    """The pod the kit is built on. A flat one as it is: rounded, it could be smaller than the battery it was sized for.
    A round one's diameter is rounded to POD_KEY_DECIMALS, as its kits always were."""
    return PodShape.round_pod(round(pod.width_m, POD_KEY_DECIMALS), pod.length_m) if pod.is_round else pod


def pod_refusal(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings, *,
                fit_overwrap: bool = True) -> Optional[PodRefusal]:
    """None when the kit builds on `pod` at DEFAULT_WING_STATION around the fixed parts, else why not. Cached (the pod
    search asks the same pods over and over). `fit_overwrap` False: the overwrap's fit between the wing-box plates
    unchecked (`build_kit`)."""
    return _refusal(_json(sizing), _json(bom), _asked_pod(pod), _json(settings), fit_overwrap)


def kit_refusal(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
                settings: FabricationSettings, *, fit_overwrap: bool = True) -> Optional[str]:
    """`pod_refusal`'s text: the kit's own readable refusal; None when it builds."""
    refused = pod_refusal(sizing, bom, pod, settings, fit_overwrap=fit_overwrap)
    return None if refused is None else refused.text


def kit_refusal_cause(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape,
                      settings: FabricationSettings) -> Optional[str]:
    """The cause of `kit_refusal` (`overwrap.OVERWRAP_GAP_CAUSE` when the overwrap does not fit between the plates);
    None when the kit builds or its refusal names no cause."""
    refused = pod_refusal(sizing, bom, pod, settings)
    return None if refused is None else refused.cause
