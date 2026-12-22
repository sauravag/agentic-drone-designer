"""The full kit gate for pod sizing (ruling T4-1): does the laser-cut / EPP kit build at a pod diameter?

`kit_pod.kit_fuselage_diameter_m` first sizes the pod for the sliders (former openings, battery under the wing box);
many kit checks depend on the pod as well (spar insertion, wing-box plate webs, the centreline overwrap between the
plates, the payload's crutch rails, foam blocks...). Rather than re-implement each, the gate builds the kit itself at
DEFAULT_WING_STATION around the fixed parts (cruise motor, payload, lift motors, a hybrid's tank and generator on the
wing's aerodynamic centre, the external avionics) and reports the refusal. An internal payload goes where that kit can
take it: clear of the hybrid stack and out of the wing box (`clear_payload`, a first kit built without it). The
sliders are left out: their own openings are pod_fits_kit's checks, and their place is the packer's. Results are
cached per design and diameter.
"""

import functools
from typing import Final, Optional, Sequence

from pydantic import BaseModel

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import DEFAULT_WING_STATION, AircraftLayout, layout_from_sizing
from src.tools.electrical.placement import AvionicsPlacementError, external_avionics
from src.tools.fabrication.build_kit import build_kit, kit_eligible  # kit_eligible: re-exported (closure, tests)
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.kit_structure import Box3, clear_payload_stations, structure_boxes
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_shape import PodShape

GATE_CACHE_SIZE: Final[int] = 512
DIAMETER_KEY_DECIMALS: Final[int] = 7  # 0.1 micrometre: well inside the pod bisection tolerance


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
        return components.payload(bom, layout)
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
    parts = [motor, item, *hybrid, *lift]
    try:
        return [*parts, *external_avionics(bom, layout, item)]
    except AvionicsPlacementError:
        return parts  # the packer reports that per station; the kit gate is about the pod


def _json(model: BaseModel) -> str:
    """A model as JSON without its computed fields (so it validates back under extra="forbid")."""
    return model.model_dump_json(exclude=set(type(model).model_computed_fields))


def default_station_layout(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float) -> AircraftLayout:
    """The layout the kit gate builds on: a pod of `diameter_m` (never below sizing's own, `layout_from_sizing`) and
    the length its parts need, with the wing at DEFAULT_WING_STATION."""
    length: float = components.required_fuselage_length_m(sizing, bom, diameter_m)
    return layout_from_sizing(sizing, DEFAULT_WING_STATION, PodShape.round_pod(diameter_m, length),
                              propeller_diameter_m=bom.cruise_propeller.diameter_m)


def default_station_kit(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float,
                        settings: FabricationSettings, *, fit_overwrap: bool = True) -> Kit:
    """The kit built on a pod of `diameter_m` at DEFAULT_WING_STATION around the fixed parts; raises `KitUnavailable`
    or `PusherBoomClearanceError` when it cannot be built (`fit_overwrap` as `build_kit`)."""
    layout = default_station_layout(sizing, bom, diameter_m)
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), _fixed_parts(sizing, bom, layout, settings),
                     settings, fit_overwrap=fit_overwrap)


@functools.lru_cache(maxsize=GATE_CACHE_SIZE)
def _refusal(sizing_json: str, bom_json: str, diameter_m: float, settings_json: str,
             fit_overwrap: bool) -> Optional[tuple[str, Optional[str]]]:
    """The kit's refusal on a pod of `diameter_m` and its cause (a refusal's `cause` attribute, e.g. `overwrap_gap`;
    None for a plain one), or None when it builds (a pure function of hashable inputs, so it can be cached)."""
    sizing = SizingOutput.model_validate_json(sizing_json)
    bom = SelectedBOM.model_validate_json(bom_json)
    settings = FabricationSettings.model_validate_json(settings_json)
    try:
        default_station_kit(sizing, bom, diameter_m, settings, fit_overwrap=fit_overwrap)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return str(exc), getattr(exc, "cause", None)
    return None


def _cached_refusal(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float, settings: FabricationSettings,
                    fit_overwrap: bool = True) -> Optional[tuple[str, Optional[str]]]:
    return _refusal(_json(sizing), _json(bom), round(diameter_m, DIAMETER_KEY_DECIMALS), _json(settings),
                    fit_overwrap)


def kit_refusal(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float,
                settings: FabricationSettings, *, fit_overwrap: bool = True) -> Optional[str]:
    """None when the kit builds on a pod of `diameter_m` at DEFAULT_WING_STATION around the fixed parts, else why
    not (the kit's own readable refusal). Cached (the pod search asks the same pods over and over). `fit_overwrap`
    False: the overwrap's fit between the wing-box plates unchecked (`build_kit`)."""
    refused = _cached_refusal(sizing, bom, diameter_m, settings, fit_overwrap)
    return None if refused is None else refused[0]


def kit_refusal_cause(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float,
                      settings: FabricationSettings) -> Optional[str]:
    """The cause of `kit_refusal` (`overwrap.OVERWRAP_GAP_CAUSE` when the overwrap does not fit between the plates);
    None when the kit builds or its refusal names no cause."""
    refused = _cached_refusal(sizing, bom, diameter_m, settings)
    return None if refused is None else refused[1]
