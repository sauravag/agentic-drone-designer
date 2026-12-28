"""Kit-aware pod sizing (R23; SI, aircraft frame: x aft, y right, z up): `kit_pod`, the smallest pod whose kit builds.

**Round pods.** A laser-cut kit cuts every component an opening of its box + half the component gap in each former and
plate it crosses, and keeps a MIN_WEB_M web (plus room for the stringer notches) inside the former rim. The battery and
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

**Flat-sided pods.** The search starts from the pod the contents need (`pod_contents.pod_for`), the pack and the bay
arranged as sizing chose them. Four checks look at it, the cheap ones first: the sliders' openings; the wing's joint and
the width its wrap needs; the avionics bay under the wing box; the whole kit (`kit_gate`). A refusal names the side of
the pod that has to grow (`KitUnavailable.grows`). Only that side does, by as little as cures that one refusal: at once
to the size it needs when the check knows it, else in growing steps and back by halves. The other sides follow the
contents. While a refusal is being cured only the check that made it is asked again, so the whole kit is seldom built
more than once. The battery has no rule here: it stands beside the wing's tubes, never under them. A refusal that asks
for length is cured only when it says the length it needs (the nose's lap beside a wing box at the default station,
Task 13p; the contents end to end); one that does not say ends the search (the balance search tries longer pods). So does one that no pod up to MAX_POD_GROWTH cures,
and one that has nothing to do with the pod's size (a motor the nose cannot hold): no side is grown in vain. The pod
found then carries the reason (`KitPod.refusal`), and the closure books no kit.
"""

import functools
import math
import logging
import re
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import (
    DEFAULT_WING_STATION,
    WING_STATION_SCAN,
    AircraftLayout,
    layout_from_sizing,
)
from src.tools.fabrication.build_kit import kit_eligible, stiffened_spar_plan
from src.tools.fabrication import search_ahead
from src.tools.parallel import active_workers
from src.tools.fabrication.flat_wing_box import choose_box
from src.tools.fabrication.fuselage_parts import wing_box_floor_m
from src.tools.fabrication.kit_gate import (PodRefusal, default_station_layout, kit_refusal, pod_refusal, refusal_of,
                                            settled_on)
from src.tools.fabrication.kit_structure import STRUCTURE_CLEARANCE_M
from src.tools.fabrication.slider_fit import (  # noqa: F401  (re-exported: callers import these from here)
    crutch_rails_fit, fits_kit, fits_kit_formers, seat_low, side_too_small)
from src.tools.fabrication.spar_choice import kit_spar_plan, wing_spar_choice
from src.tools.fabrication.tubes import FIT_EPS_M, OTHER_ROOTS_REFUSED, KitUnavailable, SparPlan, plate_loads
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.pod_contents import pod_for
from src.tools.sizing.pod_record import on_contents_pod, sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint, least_pod_width_m
from src.units import MM_PER_M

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
POD_LENGTH_STEP_M: Final[float] = 1e-3  # a length a refusal needs is asked to the whole millimetre above (Task 13p:
# g1's nose lap cured to its last micrometre was refused 0.01 mm short by the next pass's sizing)
REACH_TOLERANCE_M: Final[float] = 2e-3  # the same for parts out of reach: every width asked about is a whole kit
SIZING_STATIONS: Final[tuple[float, ...]] = (DEFAULT_WING_STATION, *WING_STATION_SCAN)  # every station balancing tries


@dataclass(frozen=True)
class KitPod:
    """The pod the kit needs, and in a flat one the wing's joint as the kit settles it there (None without a kit) and
    why the kit cannot be built on it (None when it can). A round pod's search only logs its reason: its kit says it
    when it is built."""

    pod: PodShape
    joint: Optional[WingJoint] = None
    refusal: Optional[PodRefusal] = None


# ----------------------------------------------------------------------------------------------- round pods ---
def round_pod_for(sizing: SizingOutput, bom: SelectedBOM, diameter_m: float) -> PodShape:
    """The round pod of `diameter_m` with the length its parts need."""
    return PodShape.round_pod(diameter_m, components.required_fuselage_length_m(sizing, bom, diameter_m))


def _floor_spar(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                fit_overwrap: bool = True) -> SparPlan:
    """The spar a wing-box floor is taken from: the one the kit builds (`wing_spar_choice`, K-36; its strict root
    whenever one passes, ruling L-6), pin leniently placed. A legacy design with no cruise speed has no stiffness
    checks to choose by (the kit refuses it anyway), so it keeps the strength plan the pod search used before (M2)."""
    airfoil = load_airfoil(layout.airfoil)
    if sizing.v_cruise_ms is None:
        return kit_spar_plan(sizing, layout, airfoil, settings, strict_pin=False)
    return wing_spar_choice(sizing, layout, airfoil, settings, strict_pin=False, fit_overwrap=fit_overwrap)


def _wing_box_floor_m(sizing: SizingOutput, pod: PodShape, settings: FabricationSettings,
                      fit_overwrap: bool = True) -> Optional[float]:
    """Lowest wing-box floor over every wing station the balance search may pick (stations where no wing box can be
    built at all are skipped: no kit there anyway, nor where a boom-end pusher's boom would end ahead of its root on
    this pod, a station balancing books infeasible); None when there is none. Each station's spar is
    `_floor_spar`'s."""
    floors: list[float] = []
    for station in SIZING_STATIONS:
        try:
            layout = layout_from_sizing(sizing, station, pod)
            spar = _floor_spar(sizing, layout, settings, fit_overwrap)
            floors.append(wing_box_floor_m(layout, spar, settings, plate_loads(sizing, settings),
                                           fit_overwrap=fit_overwrap))
        except (KitUnavailable, PusherBoomClearanceError):
            continue
    return min(floors) if floors else None


def pod_fits_kit(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, settings: FabricationSettings, *,
                 fit_overwrap: bool = True) -> bool:
    """Every seated slider opens in the formers of the constant section with crutch rails to spare, and the seated
    battery passes under the wing box (its overwrap included) with STRUCTURE_CLEARANCE_M, at the worst wing station
    the balance search may choose (`fit_overwrap` False: the overwrap's fit between the plates unchecked). A pod on
    which a boom-end pusher's boom would end ahead of its root even at DEFAULT_WING_STATION does not fit (a station
    balancing books infeasible). On a flat pod: every check of its search but the whole kit."""
    if not pod.is_round:
        return _first_refusal(_FlatDesign(sizing, bom, settings, fit_overwrap), pod, _CHECKS[:-1]) is None
    try:
        layout = layout_from_sizing(sizing, DEFAULT_WING_STATION, pod)
    except PusherBoomClearanceError:
        return False
    seated = [seat_low(s, pod, settings) for s in components.sliders(sizing, bom)]
    middle = 0.5 * layout.fuselage_length_m
    if not all(fits_kit(s.at_x(middle), layout, settings) for s in seated):
        return False
    floor = _wing_box_floor_m(sizing, pod, settings, fit_overwrap)
    battery = seated[0]
    return floor is not None and battery.center_m[2] + battery.size_m[2] / 2.0 + STRUCTURE_CLEARANCE_M <= floor


def _fits_at(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings, fit_overwrap: bool,
             diameter_m: float) -> bool:
    """`pod_fits_kit` on the round pod of `diameter_m`."""
    return pod_fits_kit(sizing, bom, round_pod_for(sizing, bom, diameter_m), settings, fit_overwrap=fit_overwrap)


@functools.lru_cache(maxsize=8)
def _design_of(sizing_json: str, bom_json: str, settings_json: str) -> tuple[SizingOutput, SelectedBOM,
                                                                            FabricationSettings]:
    """The design a worker checks pods for, parsed once per worker (the models hold mapping proxies, which do not
    pickle; their JSON does, exactly, as `closure._fresh` relies on)."""
    return (SizingOutput.model_validate_json(sizing_json), SelectedBOM.model_validate_json(bom_json),
            FabricationSettings.model_validate_json(settings_json))


def _fits_at_json(sizing_json: str, bom_json: str, settings_json: str, fit_overwrap: bool, diameter_m: float) -> bool:
    """`_fits_at` from the design's JSON (module level: a worker process runs it, `search_ahead`)."""
    return _fits_at(*_design_of(sizing_json, bom_json, settings_json), fit_overwrap, diameter_m)


def _fits(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
          fit_overwrap: bool) -> Callable[[float], bool]:
    """The pod check `search_ahead` looks ahead with: from the JSON in workers, on the models here (one worker)."""
    if active_workers() < 2:
        return functools.partial(_fits_at, sizing, bom, settings, fit_overwrap)
    return functools.partial(_fits_at_json, sizing.model_dump_json(), bom.model_dump_json(),
                             settings.model_dump_json(), fit_overwrap)


def _first_feasible(sizing: SizingOutput, bom: SelectedBOM, start_m: float, settings: FabricationSettings,
                    fit_overwrap: bool = True) -> Optional[tuple[float, float]]:
    """(last infeasible, first feasible) diameter stepping up from `start_m`, or None up to MAX_POD_GROWTH; the steps
    looked ahead in a closure's workers (`search_ahead.first_passing`, the same answer)."""
    steps: list[float] = []
    d = start_m * (1.0 + POD_GROWTH_STEP)
    while d <= start_m * MAX_POD_GROWTH:
        steps.append(d)
        d = d * (1.0 + POD_GROWTH_STEP)
    found = search_ahead.first_passing(_fits(sizing, bom, settings, fit_overwrap), steps)
    if found is None:
        return None
    return (start_m if found == 0 else steps[found - 1]), steps[found]


def _slider_fit_diameter_m(sizing: SizingOutput, bom: SelectedBOM, base: float, start: float,
                           settings: FabricationSettings, fit_overwrap: bool = True) -> float:
    """The smallest pod whose seated sliders open in the formers and whose battery passes under the wing box
    (`pod_fits_kit`); `base` when `start` already does or no pod up to MAX_POD_GROWTH does. The bisection is looked
    ahead in a closure's workers (`search_ahead.bisect`: the same path, so the same pod)."""
    if _fits_at(sizing, bom, settings, fit_overwrap, start):
        return base
    bracket = _first_feasible(sizing, bom, start, settings, fit_overwrap)
    if bracket is None:
        logger.warning("no pod up to %.0f %% wider seats the battery under the wing box", 100 * (MAX_POD_GROWTH - 1))
        return base
    return search_ahead.bisect(_fits(sizing, bom, settings, fit_overwrap), *bracket, POD_DIAMETER_TOLERANCE_M)


def _bisect(passes: Callable[[float], bool], lo: float, hi: float,
            tolerance_m: float = POD_DIAMETER_TOLERANCE_M) -> float:
    """The smallest passing diameter to `tolerance_m`, `lo` failing and `hi` passing."""
    while hi - lo > tolerance_m:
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


class _NoPodCures(Exception):
    """A refusal no pod cures (`PodRefusal.grows` None), met in the round pod's search."""


def _kit_gate_diameter_m(sizing: SizingOutput, bom: SelectedBOM, start_m: float, cap_m: float,
                         settings: FabricationSettings, fit_overwrap: bool = True) -> float:
    """The smallest pod from `start_m` (stepping by POD_GROWTH_STEP up to `cap_m`, then the cap itself when the last
    step falls short of it (ruling K-52), then bisecting) at which the kit builds around the fixed parts
    (`kit_gate.kit_refusal`). When none does, the smallest stepped pod already refused by the check that still
    refuses at the last step: pod growth cured the rest, so the kit's refusal is the honest, pod-independent one
    (logged); `start_m` when that check refuses from the start (e.g. a wing-pin overload)."""
    def refusal_at(m: float) -> Optional[str]:
        refused = pod_refusal(sizing, bom, round_pod_for(sizing, bom, m), settings, fit_overwrap=fit_overwrap)
        if refused is not None and refused.grows is None:
            raise _NoPodCures(refused.text)
        return None if refused is None else refused.text

    def builds(m: float) -> bool:
        return refusal_at(m) is None

    trail: list[tuple[float, str]] = []
    previous, d = start_m, start_m
    try:
        refusal_at(start_m)
    except _NoPodCures as exc:  # a fault of a part the pod does not change: the kit says it, the pod stays
        logger.warning("the kit is refused by what no pod cures: %s", exc)
        return start_m
    while d <= cap_m:
        refusal: Optional[str] = refusal_at(d)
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


def _round_diameter_m(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                      anchor_m: Optional[float], fit_overwrap: bool) -> float:
    """Pod diameter floor: the COTS-fit diameter, widened for Group 1-2 designs to the smallest pod whose seated
    battery passes under the wing box (module docstring), then on to the smallest pod at which the kit itself builds
    around the fixed parts (every check the kit build runs: spar insertion, plate webs, payload crutch rails,
    overwrap..., ruling T4-1), within the same MAX_POD_GROWTH cap over the COTS-fit/sized pod. Unchanged for
    Group 3+; when no pod within the cap builds the kit, the smallest pod refused only by the check that still refuses
    at the cap (the slider-fit pod when that check refuses from the start), and the kit refuses with that reason.
    `anchor_m` (the kit/mass closure's first-pass pod, kit-fix 5.2) replaces sizing's diameter in the start, so the
    MAX_POD_GROWTH cap cannot ratchet up across the closure's passes. `fit_overwrap` False runs the same search with
    the overwrap's fit between the wing-box plates unchecked (`overwrap_free_pod`)."""
    base = components.required_fuselage_diameter_m(sizing, bom)
    if not kit_eligible(sizing):
        return base
    start = pod_search_start_m(sizing, bom, anchor_m)
    fitted: float = _slider_fit_diameter_m(sizing, bom, base, start, settings, fit_overwrap=fit_overwrap)
    floor: float = max(fitted, start)
    gated: float = _kit_gate_diameter_m(sizing, bom, floor, start * MAX_POD_GROWTH, settings, fit_overwrap=fit_overwrap)
    return fitted if gated <= floor else gated


# ------------------------------------------------------------------------------------------------ flat pods ---
MAX_CURES: Final[int] = 8  # refusals cured one after the other in one search; the references need 2 at most


@dataclass(frozen=True)
class _FlatDesign:
    """What a flat pod's search is about."""

    sizing: SizingOutput
    bom: SelectedBOM
    settings: FabricationSettings
    fit_overwrap: bool

    def pod_at(self, width_m: float = 0.0, height_m: float = 0.0, length_m: float = 0.0) -> PodShape:
        """The smallest pod for the contents that is at least so wide, so high and so long, and never smaller than
        sizing's."""
        contents = components.pod_contents(self.sizing, self.bom)
        pod = pod_for(contents, kit_eligible(self.sizing), min_width_m=width_m).grown_to(sized_pod(self.sizing))
        if height_m <= pod.height_m and length_m <= pod.length_m:
            return pod
        return PodShape.flat(pod.width_m, max(height_m, pod.height_m), max(length_m, pod.length_m), pod.nose_length_m)


def _slider_refusal(design: _FlatDesign, pod: PodShape) -> Optional[PodRefusal]:
    """The battery's and the bay's openings in the crutch and the formers, and the length of all the contents end to
    end, in whatever order. The contents' pod has the default stock's margins; other stock may need more."""
    try:
        layout = layout_from_sizing(design.sizing, DEFAULT_WING_STATION, pod)
    except PusherBoomClearanceError as exc:
        return refusal_of(exc)
    for item in components.sliders(design.sizing, design.bom):
        side = side_too_small(seat_low(item, pod, design.settings), layout, design.settings)
        if side == "width":
            return PodRefusal(f"the crutch has no room for its rails beside the {item.name}", side)
        if side is not None:
            return PodRefusal(f"the formers have no room for the {item.name}'s opening", side)
    row_m = pod_for(components.pod_contents(design.sizing, design.bom), True, min_width_m=pod.width_m).length_m
    if layout.pod.length_m >= row_m - FIT_EPS_M:
        return None
    return PodRefusal(f"the battery, the avionics and what else rides in the pod need a pod {row_m * MM_PER_M:.0f} mm "
                      f"long to stand end to end, and it is {layout.pod.length_m * MM_PER_M:.0f} mm", "length", row_m)


def _joint_refusal(design: _FlatDesign, pod: PodShape) -> Optional[PodRefusal]:
    """The wing's joint settles on this pod, and its wrap fits between the side plates with a little to spare."""
    try:
        least_m = least_pod_width_m(settled_on(design.sizing, design.bom, pod, design.settings))
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return refusal_of(exc)
    if not design.fit_overwrap or pod.width_m >= least_m - FIT_EPS_M:
        return None
    return PodRefusal(f"the wrap round the wing's joint needs a pod {least_m * MM_PER_M:.1f} mm wide", "width", least_m)


def _bay_refusal(design: _FlatDesign, pod: PodShape) -> Optional[PodRefusal]:
    """The avionics bay passes under the wing box, as deep as the box is chosen, with STRUCTURE_CLEARANCE_M. One station
    stands for all: the tubes' height comes from the joint, not from where the wing is."""
    sizing, settings = design.sizing, design.settings
    try:
        layout = default_station_layout(sizing, design.bom, pod, settings)
        spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), settings,
                                   fit_overwrap=design.fit_overwrap)
        loads = plate_loads(sizing, settings)
        box = choose_box(sizing, layout, spar, (), settings, loads).box
        floor_m = wing_box_floor_m(layout, spar, settings, loads, fit_overwrap=design.fit_overwrap, box=box)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return refusal_of(exc)
    bay = seat_low(components.sliders(sizing, design.bom)[1], pod, settings)
    room_m = floor_m - bay.center_m[2] - 0.5 * bay.size_m[2]
    if room_m >= STRUCTURE_CLEARANCE_M - FIT_EPS_M:
        return None
    return PodRefusal(f"the avionics have {room_m * MM_PER_M:.1f} mm under the wing box and need "
                      f"{STRUCTURE_CLEARANCE_M * MM_PER_M:.0f} mm", "height")


def _kit_refusal(design: _FlatDesign, pod: PodShape) -> Optional[PodRefusal]:
    return pod_refusal(design.sizing, design.bom, pod, design.settings, fit_overwrap=design.fit_overwrap)


_Check = Callable[[_FlatDesign, PodShape], Optional[PodRefusal]]
_CHECKS: Final[tuple[_Check, ...]] = (_slider_refusal, _joint_refusal, _bay_refusal, _kit_refusal)  # cheapest first


def _first_refusal(design: _FlatDesign, pod: PodShape,
                   checks: Sequence[_Check]) -> Optional[tuple[_Check, PodRefusal]]:
    """The first of the checks that refuses `pod`, with what it says."""
    return next(((check, refusal) for check in checks if (refusal := check(design, pod)) is not None), None)


def _cured_size_m(is_refused_at: Callable[[float], bool], size_m: float, cap_m: float) -> Optional[float]:
    """The smallest size up to `cap_m` at which a refusal at `size_m` is gone, to POD_DIAMETER_TOLERANCE_M: steps of
    POD_GROWTH_STEP, doubled each time, then halving. None when it still stands at the cap."""
    step, last_m = POD_GROWTH_STEP, size_m
    while last_m < cap_m:
        next_m = min(size_m * (1.0 + step), cap_m)
        if not is_refused_at(next_m):
            return _bisect(lambda m: not is_refused_at(m), last_m, next_m)
        step, last_m = 2.0 * step, next_m
    return None


Asked = tuple[float, float, float]  # the least (width, height, length) asked of the pod


def _cured(design: _FlatDesign, pod: PodShape, asked: Asked, check: _Check, refusal: PodRefusal,
           caps: Asked) -> Optional[Asked]:
    """The (width, height, length) to ask for next, so that `check` no longer refuses the pod for this reason; None when
    no pod within the `caps` cures it, or when no side has to do with it. A length is grown only to what the refusal
    says it needs (the nose's lap, the contents end to end); one that does not say ends the search (module docstring)."""
    if refusal.grows is None:
        return None
    if refusal.grows == "length":
        needed = refusal.needed_m
        if needed is None or needed > caps[2]:
            return None
        return asked[0], asked[1], max(math.ceil(needed / POD_LENGTH_STEP_M) * POD_LENGTH_STEP_M, asked[2])
    is_width = refusal.grows == "width"
    cap_m, now_m = (caps[0], pod.width_m) if is_width else (caps[1], pod.height_m)

    def sizes(size_m: float) -> Asked:
        return (size_m, asked[1], asked[2]) if is_width else (asked[0], size_m, asked[2])

    def is_refused_at(size_m: float) -> bool:
        found = check(design, design.pod_at(*sizes(size_m)))
        return found is not None and (refusal_kind(found.text) == refusal_kind(refusal.text)
                                      or None not in (found.most_growth, refusal.most_growth))

    if refusal.most_growth is not None:  # one part out of reach or another: all of them free within the limit, or none
        cap_m = min(cap_m, now_m * refusal.most_growth)
        return None if is_refused_at(cap_m) else sizes(_bisect(lambda m: not is_refused_at(m), now_m, cap_m,
                                                               REACH_TOLERANCE_M))
    if refusal.cap_first and is_refused_at(cap_m):  # a whole kit each: the cap first
        return None
    needed_m = _cured_size_m(is_refused_at, now_m, cap_m) if refusal.needed_m is None else refusal.needed_m
    return None if needed_m is None or needed_m > cap_m else sizes(needed_m)


def _width_cap_m(design: _FlatDesign, anchor_m: Optional[float], pod: PodShape) -> float:
    """The widest pod the search of `design` may reach from `pod`: MAX_POD_GROWTH x max(the contents' width, `anchor_m`
    or the pod's own width)."""
    contents_m = pod_for(components.pod_contents(design.sizing, design.bom), True).width_m
    return MAX_POD_GROWTH * max(contents_m, anchor_m or pod.width_m)


def flat_width_cap_m(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                     anchor_m: Optional[float]) -> float:
    """The width cap of a flat pod's search (`_smallest_flat_pod`) for this design: a pass whose cap is larger may cure
    a refusal that the last pass's search could not (`closure_kit.flat_closure_kit`)."""
    design = _FlatDesign(sizing, bom, settings, True)
    return _width_cap_m(design, anchor_m, design.pod_at())


def _smallest_flat_pod(design: _FlatDesign, anchor_m: Optional[float],
                       checks: Sequence[_Check]) -> tuple[PodShape, Optional[PodRefusal]]:
    """The search of a flat pod (module docstring), and what still refuses the pod it ends on."""
    asked, pod = (0.0, 0.0, 0.0), design.pod_at()
    caps = _width_cap_m(design, anchor_m, pod), MAX_POD_GROWTH * pod.height_m, MAX_POD_GROWTH * pod.length_m
    found, cures = _first_refusal(design, pod, checks), 0
    while found is not None:
        following = _cured(design, pod, asked, *found, caps) if cures < MAX_CURES else None
        if following is None:
            logger.warning("the pod search ends at %.1f x %.1f x %.1f mm, which is refused: %s",
                           *(MM_PER_M * side for side in (pod.width_m, pod.height_m, pod.length_m)), found[1].text)
            return pod, found[1]
        asked, pod, cures = following, design.pod_at(*following), cures + 1
        found = _first_refusal(design, pod, checks)
    return pod, None


def _flat_kit_pod(design: _FlatDesign, anchor_m: Optional[float], checks: Sequence[_Check]) -> KitPod:
    if not kit_eligible(design.sizing):
        return KitPod(design.pod_at())
    pod, refusal = _smallest_flat_pod(design, anchor_m, checks)
    try:
        return KitPod(pod, settled_on(design.sizing, design.bom, pod, design.settings), refusal)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        logger.warning("the wing's joint does not settle on the pod found: %s", exc)
        return KitPod(pod, None, refusal or refusal_of(exc))


# ----------------------------------------------------------------------------------------------- either pod ---
def kit_pod(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings = DEFAULT_FABRICATION,
            anchor_m: Optional[float] = None, *, fit_overwrap: bool = True) -> KitPod:
    """The smallest pod that holds a design's parts and whose kit builds (Groups 1-2; the parts alone set a Group 3
    design's), round for a design sized with a round pod. `anchor_m`: the closure's first-pass pod, which the growth cap
    is a multiple of. `fit_overwrap` False leaves the fit of the wrap round the wing's joint unchecked
    (`overwrap_free_pod`)."""
    if not sized_pod(sizing).is_round:
        return _flat_kit_pod(_FlatDesign(sizing, bom, settings, fit_overwrap), anchor_m, _CHECKS)
    return KitPod(round_pod_for(sizing, bom, _round_diameter_m(sizing, bom, settings, anchor_m, fit_overwrap)))


def pod_before_kit(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings,
                   anchor_m: Optional[float]) -> KitPod:
    """`kit_pod` of a flat pod without its last check, for a caller that builds the whole kit itself: when that kit is
    ready, this is the pod `kit_pod` gives, for half the time."""
    return _flat_kit_pod(_FlatDesign(sizing, bom, settings, True), anchor_m, _CHECKS[:-1])


def overwrap_free_pod(sizing: SizingOutput, bom: SelectedBOM, settings: FabricationSettings, built: PodShape,
                      anchor_m: Optional[float] = None) -> PodShape:
    """The pod the search gives with the centreline overwrap's fit between the wing-box plates unchecked (Task 6f2:
    `built` less this is the growth the overwrap drives). `built` itself when the overwrap does not drive it: no
    growth from the search's start, or a pod a tolerance narrower still refused with the fit unchecked (another
    check binds there), so a design the overwrap does not widen runs no second search. In a flat pod the wrap sets
    the width alone."""
    if not built.is_round:
        sizing = on_contents_pod(sizing)
        if built.width_m <= _FlatDesign(sizing, bom, settings, False).pod_at().width_m + POD_DIAMETER_TOLERANCE_M:
            return built
        free = kit_pod(sizing, bom, settings, anchor_m, fit_overwrap=False).pod
        return PodShape.flat(min(free.width_m, built.width_m), built.height_m, built.length_m,
                             built.nose_length_m)
    start = pod_search_start_m(sizing, bom, anchor_m)
    narrower_m = built.width_m - POD_DIAMETER_TOLERANCE_M
    if not kit_eligible(sizing) or narrower_m < start:
        return built
    narrower = round_pod_for(sizing, bom, narrower_m)
    if not (pod_fits_kit(sizing, bom, narrower, settings, fit_overwrap=False)
            and kit_refusal(sizing, bom, narrower, settings, fit_overwrap=False) is None):
        return built
    return kit_pod(sizing, bom, settings, anchor_m, fit_overwrap=False).pod
