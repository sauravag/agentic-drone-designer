"""Kit-aware pod sizing and slider seating (R23; SI, aircraft frame: x aft, y right, z up).

A laser-cut kit cuts every component an opening of its box + half the component gap in each former and plate it
crosses, and keeps a MIN_WEB_M web (plus room for the stringer notches) inside the former rim. The battery and
avionics tray therefore sit as low as their former openings allow (`seat_low`). The wing-box plates and socket
tubes fill the upper pod at the wing; for Group 1-2 designs (the ones that get a kit) the pod is widened until the
seated battery passes beneath them with STRUCTURE_CLEARANCE_M to spare, so it can sit at the CG under the wing.
Every slider also leaves crutch side rails of at least crutch_rail_min_m beside its crutch opening (R28,
`crutch_rails_fit`), and the wing box's floor includes the centreline overwrap at its wrapped OD (R24) and the
socket bosses when the plate loads need them (R32).
Group 3+ designs keep the COTS-fit diameter. One diameter flows through the whole pipeline (OpenVSP included).
The COTS-fit diameter (`components.required_fuselage_diameter_m`) includes an internal payload, so the search starts
from a pod that already houses it: growth for the payload is not capped by MAX_POD_GROWTH, which bounds only the kit's
widening beyond that start (Decision 4).
"""

import dataclasses
import logging
import re
from typing import Callable, Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import (
    DEFAULT_WING_STATION,
    WING_STATION_SCAN,
    AircraftLayout,
    layout_from_sizing,
)
from src.tools.fabrication.build_kit import kit_eligible
from src.tools.fabrication.spar_choice import kit_spar_plan, wing_spar_choice
from src.tools.fabrication.formers import TAB_ROOM_M
from src.tools.fabrication.fuselage_parts import wing_box_floor_m
from src.tools.fabrication.kit_gate import kit_refusal
from src.tools.fabrication.kit_structure import STRUCTURE_CLEARANCE_M
from src.tools.fabrication.tubes import (FIT_EPS_M, MIN_WEB_M, OTHER_ROOTS_REFUSED, KitUnavailable, SparPlan,
                                        plate_loads)
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_shape import PodSection, PodShape

logger = logging.getLogger(__name__)

POD_GROWTH_STEP: Final[float] = 0.02  # fractional diameter step while looking for a pod the battery fits under
MAX_POD_GROWTH: Final[float] = 1.5  # never widen a pod by more than half for the kit
# A standalone signed value in a kit refusal ("-0.012", "48", "1.5e-3", "47mm"), not part of an identifier: no
# letter, digit, "_" or "." right before it, nor a letter-hyphen ("BM-1", "F-03U" stay as they are).
NUMBER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?<![\w.])(?<![A-Za-z]-)"  # not inside an identifier
    r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"  # the signed value
    r"[A-Za-z%]*(?![\w.])")  # with an attached unit ("47mm"), if any
POD_DIAMETER_TOLERANCE_M: Final[float] = 0.5e-3  # bisection stops once the bracket is this narrow
SIZING_STATIONS: Final[tuple[float, ...]] = (DEFAULT_WING_STATION, *WING_STATION_SCAN)  # every station balancing tries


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
    the opening takes its outline (`formers.seating_faces`): up to its thickness ahead of the opening or behind it for
    one that meets only the opening's end, `web_m` farther for one that stands that far clear of it, and its aft face
    takes the outline another `web_m` behind (`Frame.tab_half_width`). A round pod keeps the opening's own ends, as its
    kits were sized."""
    gap = COMPONENT_GAP_M / 2.0
    beside = 0.0 if pod.is_round else settings.sheet_for("former").thickness_m + web_m
    behind = 0.0 if pod.is_round else beside + web_m
    ends = (pod.section_at(item.x_min - gap - beside), pod.section_at(item.x_max + gap + behind))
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


def _floor_spar(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                fit_overwrap: bool = True) -> SparPlan:
    """The spar a wing-box floor is taken from: the one the kit builds (`wing_spar_choice`, K-36; its strict root
    whenever one passes, ruling L-6), pin leniently placed. A legacy design with no cruise speed has no stiffness
    checks to choose by (the kit refuses it anyway), so it keeps the strength plan the pod search used before (M2)."""
    airfoil = load_airfoil(layout.airfoil)
    if sizing.v_cruise_ms is None:
        return kit_spar_plan(sizing, layout, airfoil, settings, strict_pin=False)
    return wing_spar_choice(sizing, layout, airfoil, settings, strict_pin=False, fit_overwrap=fit_overwrap)


def _wing_box_floor_m(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float,
                     settings: FabricationSettings, fit_overwrap: bool = True) -> Optional[float]:
    """Lowest wing-box floor over every wing station the balance search may pick (stations where no wing box can be
    built at all are skipped: no kit there anyway, nor where a boom-end pusher's boom would end ahead of its root on
    this pod, a station balancing books infeasible); None when there is none. Each station's spar is
    `_floor_spar`'s."""
    length = components.required_fuselage_length_m(sizing, bom, diameter_m)
    floors: list[float] = []
    for station in SIZING_STATIONS:
        try:
            layout = layout_from_sizing(sizing, station, PodShape.round_pod(diameter_m, length))
            spar = _floor_spar(sizing, layout, settings, fit_overwrap)
            floors.append(wing_box_floor_m(layout, spar, settings, plate_loads(sizing, settings),
                                           fit_overwrap=fit_overwrap))
        except (KitUnavailable, PusherBoomClearanceError):
            continue
    return min(floors) if floors else None


def pod_fits_kit(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float, settings: FabricationSettings, *,
                 fit_overwrap: bool = True) -> bool:
    """Every seated slider opens in the formers of the constant section with crutch rails to spare, and the seated
    battery passes under the wing box (its overwrap included) with STRUCTURE_CLEARANCE_M, at the worst wing station
    the balance search may choose (`fit_overwrap` False: the overwrap's fit between the plates unchecked). A pod on
    which a boom-end pusher's boom would end ahead of its root even at DEFAULT_WING_STATION does not fit (a station
    balancing books infeasible)."""
    pod = PodShape.round_pod(diameter_m, components.required_fuselage_length_m(sizing, bom, diameter_m))
    try:
        layout = layout_from_sizing(sizing, DEFAULT_WING_STATION, pod)
    except PusherBoomClearanceError:
        return False
    seated = [seat_low(s, pod, settings) for s in components.sliders(sizing, bom)]
    middle = 0.5 * layout.fuselage_length_m
    if not all(fits_kit(s.at_x(middle), layout, settings) for s in seated):
        return False
    floor = _wing_box_floor_m(sizing, bom, diameter_m, settings, fit_overwrap)
    battery = seated[0]
    return floor is not None and battery.center_m[2] + battery.size_m[2] / 2.0 + STRUCTURE_CLEARANCE_M <= floor


def _first_feasible(sizing: SizingOutput, bom: SelectedBOM, start_m: float, settings: FabricationSettings,
                    fit_overwrap: bool = True) -> Optional[tuple[float, float]]:
    """(last infeasible, first feasible) diameter stepping up from `start_m`, or None up to MAX_POD_GROWTH."""
    previous, d = start_m, start_m * (1.0 + POD_GROWTH_STEP)
    while d <= start_m * MAX_POD_GROWTH:
        if pod_fits_kit(sizing, bom, d, settings, fit_overwrap=fit_overwrap):
            return previous, d
        previous, d = d, d * (1.0 + POD_GROWTH_STEP)
    return None


def _slider_fit_diameter_m(sizing: SizingOutput, bom: SelectedBOM, base: float, start: float,
                           settings: FabricationSettings, fit_overwrap: bool = True) -> float:
    """The smallest pod whose seated sliders open in the formers and whose battery passes under the wing box
    (`pod_fits_kit`); `base` when `start` already does or no pod up to MAX_POD_GROWTH does."""
    def fits(d: float) -> bool:
        return pod_fits_kit(sizing, bom, d, settings, fit_overwrap=fit_overwrap)

    if fits(start):
        return base
    bracket = _first_feasible(sizing, bom, start, settings, fit_overwrap)
    if bracket is None:
        logger.warning("no pod up to %.0f %% wider seats the battery under the wing box", 100 * (MAX_POD_GROWTH - 1))
        return base
    return _bisect(fits, *bracket)


def _bisect(passes: Callable[[float], bool], lo: float, hi: float) -> float:
    """The smallest passing diameter to POD_DIAMETER_TOLERANCE_M, `lo` failing and `hi` passing."""
    while hi - lo > POD_DIAMETER_TOLERANCE_M:
        mid = 0.5 * (lo + hi)
        lo, hi = (lo, mid) if passes(mid) else (mid, hi)
    return hi


def refusal_kind(refusal: str) -> str:
    """The refusing check with its standalone values blanked ("spar insertion # mm ... the # mm needed ..."), so the
    same check refusing with other pod-dependent numbers (or signs) counts as the same refusal, whatever the message's
    shape; identifiers such as "BM-1" or "F-03U" are kept, so different parts stay different refusals. A refusal of
    every root (`tubes.all_refused`) is its lead check alone: the "(the <root> root; the other roots tried ...)" wrapper
    appears only where more than one root is tried, so it must not split one check in two (Task 18, pod rule)."""
    marker: int = refusal.find(OTHER_ROOTS_REFUSED)
    if marker < 0:
        lead: str = refusal
    else:
        wrapper: int = refusal.rfind(" (the ", 0, marker)
        lead = refusal[:wrapper if wrapper >= 0 else marker]  # no root wrapper: the text up to the marker, whole
    return NUMBER_PATTERN.sub("#", lead)


def _kit_gate_diameter_m(sizing: SizingOutput, bom: SelectedBOM, start_m: float, cap_m: float,
                         settings: FabricationSettings, fit_overwrap: bool = True) -> float:
    """The smallest pod from `start_m` (stepping by POD_GROWTH_STEP up to `cap_m`, then the cap itself when the last
    step falls short of it (ruling K-52), then bisecting) at which the kit builds around the fixed parts
    (`kit_gate.kit_refusal`). When none does, the smallest stepped pod already refused by the check that still
    refuses at the last step: pod growth cured the rest, so the kit's refusal is the honest, pod-independent one
    (logged); `start_m` when that check refuses from the start (e.g. a wing-pin overload)."""
    def builds(m: float) -> bool:
        return kit_refusal(sizing, bom, m, settings, fit_overwrap=fit_overwrap) is None

    trail: list[tuple[float, str]] = []
    previous, d = start_m, start_m
    while d <= cap_m:
        refusal: Optional[str] = kit_refusal(sizing, bom, d, settings, fit_overwrap=fit_overwrap)
        if refusal is None:
            return d if d == start_m else _bisect(builds, previous, d)
        trail.append((d, refusal))
        previous, d = d, d * (1.0 + POD_GROWTH_STEP)
    if trail and trail[-1][0] < cap_m - POD_DIAMETER_TOLERANCE_M and builds(cap_m):
        return _bisect(builds, trail[-1][0], cap_m)  # K-52: the cap pod, between the last step and the next
    last = refusal_kind(trail[-1][1])
    first = next((m for m, r in trail if all(refusal_kind(rr) == last for mm, rr in trail if mm >= m)), start_m)
    logger.warning("no pod up to %.3f m builds the kit; from %.3f m it is refused only by: %s", cap_m, first,
                   trail[-1][1])
    return first


def pod_search_start_m(sizing: SizingOutput, bom: SelectedBOM, anchor_m: Optional[float] = None) -> float:
    """Where the kit pod search starts: max(COTS-fit base, `anchor_m` or sizing's diameter); its cap is this x
    MAX_POD_GROWTH (the effective cap: a later pass's base above the anchor moves it)."""
    return max(components.required_fuselage_diameter_m(sizing, bom), anchor_m or sizing.fuselage_diameter_m)


def kit_fuselage_diameter_m(sizing: SizingOutput, bom: SelectedBOM,
                            settings: FabricationSettings = DEFAULT_FABRICATION,
                            anchor_m: Optional[float] = None, *, fit_overwrap: bool = True) -> float:
    """Pod diameter floor: the COTS-fit diameter, widened for Group 1-2 designs to the smallest pod whose seated
    battery passes under the wing box (module docstring), then on to the smallest pod at which the kit itself builds
    around the fixed parts (every check the kit build runs: spar insertion, plate webs, payload crutch rails,
    overwrap..., ruling T4-1), within the same MAX_POD_GROWTH cap over the COTS-fit/sized pod. Unchanged for
    Group 3+; when no pod within the cap builds the kit, the smallest pod refused only by the check that still refuses
    at the cap (the slider-fit pod when that check refuses from the start), and the kit refuses with that reason.
    `anchor_m` (the kit/mass closure's first-pass pod, kit-fix 5.2) replaces sizing's diameter in the start, so the
    MAX_POD_GROWTH cap cannot ratchet up across the closure's passes. `fit_overwrap` False runs the same search with
    the overwrap's fit between the wing-box plates unchecked (`overwrap_free_pod_m`)."""
    base = components.required_fuselage_diameter_m(sizing, bom)
    if not kit_eligible(sizing):
        return base
    start = pod_search_start_m(sizing, bom, anchor_m)
    fitted: float = _slider_fit_diameter_m(sizing, bom, base, start, settings, fit_overwrap=fit_overwrap)
    floor: float = max(fitted, start)
    gated: float = _kit_gate_diameter_m(sizing, bom, floor, start * MAX_POD_GROWTH, settings, fit_overwrap=fit_overwrap)
    return fitted if gated <= floor else gated


def overwrap_free_pod_m(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings, built_m: float,
                        anchor_m: Optional[float] = None) -> float:
    """The pod the search gives with the centreline overwrap's fit between the wing-box plates unchecked (Task 6f2:
    `built_m` less this is the growth the overwrap drives). `built_m` itself when the overwrap does not drive it: no
    growth from the search's start, or a pod a tolerance narrower still refused with the fit unchecked (another
    check binds there), so a design the overwrap does not widen runs no second search."""
    start = pod_search_start_m(sizing, bom, anchor_m)
    narrower = built_m - POD_DIAMETER_TOLERANCE_M
    if not kit_eligible(sizing) or narrower < start:
        return built_m
    if not (pod_fits_kit(sizing, bom, narrower, settings, fit_overwrap=False)
            and kit_refusal(sizing, bom, narrower, settings, fit_overwrap=False) is None):
        return built_m
    return kit_fuselage_diameter_m(sizing, bom, settings, anchor_m, fit_overwrap=False)
