"""Whether a part that slides along the pod (the battery, the avionics bay) fits the kit's formers and crutch, and how
low it can sit in them (SI, aircraft frame; moved out of `kit_pod`, unchanged). The pod search, the kit gate's stand-in
battery and the packer share it."""

import dataclasses
from typing import Optional

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.clearances import former_reach_m
from src.tools.fabrication.formers import TAB_ROOM_M
from src.tools.fabrication.refusals import PodSide
from src.tools.fabrication.tubes import FIT_EPS_M, MIN_WEB_M
from src.tools.sizing.pod_shape import PodSection, PodShape


def _half_opening(item: PlacedComponent) -> tuple[float, float]:
    """(y, z) half sizes of the item's former opening: its box + half the component gap each side."""
    return (item.size_m[1] + COMPONENT_GAP_M) / 2.0, (item.size_m[2] + COMPONENT_GAP_M) / 2.0


def _opening_section(skin: PodSection, settings: FabricationSettings) -> PodSection:
    """What an opening may take up in a former of a pod whose section there is `skin`: inside its cover, a web and the
    stringers."""
    return skin.inset(settings.fuselage_cover_thickness_m).inset(MIN_WEB_M).inset(settings.stringer_side_m)


def seated_z_m(item: PlacedComponent, pod: PodShape, settings: FabricationSettings) -> float:
    """Centre z that puts the opening's lower corners on the edge of what an opening may take up in the constant
    section (never above the axis; 0 when the opening is too wide to drop at all)."""
    hy, hz = _half_opening(item)
    room = _opening_section(pod.full_section, settings)
    if hy >= room.half_width_m:
        return 0.0
    return min(0.0, hz - room.half_height_at(hy))


def seat_low(item: PlacedComponent, pod: PodShape, settings: FabricationSettings) -> PlacedComponent:
    x, y, _ = item.center_m
    return dataclasses.replace(item, center_m=(x, y, seated_z_m(item, pod, settings)))


def _smaller_end(item: PlacedComponent, pod: PodShape, settings: FabricationSettings, web_m: float = 0.0) -> PodSection:
    """The smaller of the pod's sections at the two ends of the item's opening. On a flat pod also where a former beside
    the opening, up to `web_m` clear of it, takes its outline (`clearances.former_reach_m`; the pod's length leaves room
    for that). A round pod keeps the opening's own ends, as its kits were sized."""
    gap = COMPONENT_GAP_M / 2.0
    ahead, behind = (gap, gap) if pod.is_round else former_reach_m(settings.sheet_for("former").thickness_m, web_m)
    ends = (pod.section_at(item.x_min - ahead), pod.section_at(item.x_max + behind))
    return min(ends, key=lambda s: s.half_width_m)


def fits_kit_formers(item: PlacedComponent, layout: AircraftLayout, settings: FabricationSettings) -> bool:
    """The item's former openings keep their web and stringer room at both ends of the opening (the pod profile is
    unimodal, so the ends bound every former in between)."""
    hy, hz = _half_opening(item)
    room = _opening_section(_smaller_end(item, layout.pod, settings), settings)
    return room.holds_box(item.center_m[1], item.center_m[2], hy, hz, FIT_EPS_M)


def crutch_rails_fit(item: PlacedComponent, layout: AircraftLayout, settings: FabricationSettings) -> bool:
    """The crutch opening of an internal item (its footprint + half the component gap each side) leaves side rails
    of at least crutch_rail_min_m to the crutch edge (the skin less the cover) at both ends of the opening (R28). On a
    flat pod they also leave room for a former's tab (`TAB_ROOM_M`), which is more, for every former that stands within
    a web of the opening; a round pod's formers narrow away from the axis, so there the former openings already ask
    for more."""
    end = _smaller_end(item, layout.pod, settings, web_m=MIN_WEB_M)
    edge = end.inset(settings.fuselage_cover_thickness_m).half_width_m
    half_width = (item.size_m[1] + COMPONENT_GAP_M) / 2.0
    least = settings.crutch_rail_min_m if layout.pod.is_round else max(settings.crutch_rail_min_m, TAB_ROOM_M)
    return edge - abs(item.center_m[1]) - half_width >= least - FIT_EPS_M


def fits_kit(item: PlacedComponent, layout: AircraftLayout, settings: FabricationSettings) -> bool:
    """Both kit rules for a slider: its former openings keep their webs and its crutch rails keep their width."""
    return fits_kit_formers(item, layout, settings) and crutch_rails_fit(item, layout, settings)


def side_too_small(item: PlacedComponent, layout: AircraftLayout, settings: FabricationSettings) -> Optional[PodSide]:
    """The side of the full section that is too small for the seated item, wherever it stands along the pod: the width
    when the crutch keeps no rail beside it, the height when the formers have no room for its opening; None when both
    hold it."""
    middle = item.at_x(0.5 * layout.pod.length_m)
    if not crutch_rails_fit(middle, layout, settings):
        return "width"
    return None if fits_kit_formers(middle, layout, settings) else "height"
