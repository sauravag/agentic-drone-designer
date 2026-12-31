"""The strength of a flat-sided pod's wing box (SI): the checks of `side_plate_tabs`, and the ones only a flat kit has.

The load path and the loads of one plate are those of `side_plate_tabs`. A flat kit is checked further:
- **Up and down apart.** The sleeve pushes the plate up in lift and down in a down gust or a hard landing. Each way
  counts against the wood on its own side, over or under the hole; so do the tabs against the wood of the formers.
- **The peak side.** The plate's fore tab carries far more than its aft one, so most of the sleeve's push goes through
  the wood just ahead of the hole. That wood is checked on one plane for what goes through it, not on two for half each.
- **Loads along the pod** (the lift's forward lean, yaw in a side gust, a wingtip or the belly touching). Each plate
  gets half of the push and its side of the yaw. The sleeve bears on the plate, and the plate pushes one of its two
  tabbed formers across its face with the shoulders beside its tab, and pulls the other by the glue of the tab in its
  slot. Both ways are checked on both. The forward former is checked for all of the load, the one behind the pin for its
  share by thickness (LONG_SHARE_BASIS). Of a slot's glue only the outer upright side counts, 2 mm from the cover: the
  other side's load has to go round the slot. A pushed former bends between the tab's inner side and the cover, in
  strips above and below the slot (STRIP_BASIS). The cleats are not counted on, but their glue is checked.
- **Loads across the pod.** One wing bolt alone holds what pulls a wing off its side, pulls its nut onto the root rib,
  and bends the plate between the two nearest formers. What pushes a wing inwards is not checked.

- **Into the cover.** The two tabbed formers hand the lift to 1.5 mm of balsa, with plywood doublers beside them
  (`cover_doublers`).

The formers a plate only passes through are left out: they get no load here (NOT_CHECKED). `flat_box_geometry` measures
the parts as cut.
"""

import math
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.bolt_stock import BoltSize
from src.tools.fabrication.load_case_basis import NYLON_BOLT_SHEAR_ALLOW_PA, PA66_COND_YIELD_PA, PLY_TENSILE_ALLOW_PA
from src.tools.fabrication import cover_joint
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.cover_joint import CoverJoint
from src.tools.fabrication.side_plate_tabs import FormerWood, SidePlate, TabCheck, TabGeometry
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA

UP: Final[int] = 1
DOWN: Final[int] = -1
SHEAR_PLANES: Final[int] = 2  # on which a rod pushes wood out
LONG_SHARE_BASIS: Final[str] = (
    "a former beside the pod's cover gives way by shear, in proportion to its thickness, or by bending, to its cube; "
    "the stiff plate shares the load out between its two formers by that. The thickness itself gives the thinner "
    "former behind the pin the larger share. A thin-plate finite-element model of the four Group 1 designs "
    "(2026-12-23) gave it 50 % where both are one sheet, 9 % and less where the forward one is two or three")
STRIP_BASIS: Final[str] = (
    "the load is taken to come on the former inboard of the slot, as from a soft plate, and to go to the cover "
    "through the wood above and below it: as high as the plate's shoulders and, spreading at 45 degrees, as its way "
    "to the cover is long on either side. The same finite-element model, with the load spread evenly over cleat and "
    "shoulders, gave 45, 25 and 7 MPa on the worst 2 x 2 mm where this gives 43, 27 and 10; pushed by a stiff plate "
    "the former has half of that")
CLEAT_LEAST_SHARE: Final[float] = 1.0 / 3.0
CLEAT_SHARE_BASIS: Final[str] = (
    "a cleat stands further from the cover than the plate, so it takes little of the push while the plate is stiff: 0"
    " to 9 % in the finite-element model, but 34 % on g1_hand's three sheets. So never less than a third is counted, "
    "and more where its end is large beside the plate's shoulders and the glue in the slot")
FORMER_OPTIONS: Final[tuple[tuple[int, int], ...]] = ((2, 1), (2, 2), (2, 3))  # (tab sheets, sheets in the fore former)


@dataclass(frozen=True)
class Cleat:
    """One cleat in the corner of a plate and a tabbed former, as cut."""

    place: str
    glue_m2: float  # on the plate, or on the sheet that lies on the plate
    length_m: float  # along the pod
    end_m2: float  # against the former's wood


@dataclass(frozen=True)
class HeldTab:
    """What one tab and its former carry along the pod."""

    height_m: float
    under_m: float  # the former's wood straight below the tab's two lower corners, added
    slot_glue_m2: float  # the outer upright side of the tab in its slot, through all of the former's sheets
    to_cover_m: float  # from the inner side of the slot to the pod's cover
    shoulder_m: float  # the height of the plate's edge that meets the former's wood, above and below the tab
    shoulder_m2: float


@dataclass(frozen=True)
class NutSeat:
    """Where a wing bolt's captive nut is pulled onto the root rib."""

    area_m2: float  # of the nut on the rib's wood
    edge_m2: float  # what it would punch out: its outline times the rib's thickness


@dataclass(frozen=True)
class FlatBox:
    """What only a flat kit's checks read (`TabGeometry` has the rest)."""

    fore: HeldTab
    pin: HeldTab
    cleats: tuple[Cleat, ...]
    beside_sleeve_m: float  # the plate's and the boss's wood ahead of the sleeve's hole or behind it, the smaller sum
    bolt_bay_m: tuple[float, float]  # from the wing bolt to the nearest former ahead and behind
    bolt: BoltSize
    pin_load_n: float  # the pin's couple, which shears the bolt
    cover: CoverJoint
    lift_lean: float  # the share of a wing's lift that acts along its bolt (its dihedral's sine)
    nut: Optional[NutSeat] = None  # None: the wing's parts are left out


@dataclass(frozen=True)
class SleevePlaces:
    """Where things stand along a plate: its two tabs `gap_m` apart, the sleeve from the fore one, and the pin from the
    sleeve (below 0: ahead of it)."""

    gap_m: float
    sleeve_m: float
    pin_lever_m: float


# ------------------------------------------------------------------------------------------------ the loads ---
def _pushed_n(case: JointCase, way: int, plate_span_m: float) -> float:
    """What the harder pushed plate gets from its wing upwards (UP) or downwards; below 0 when it is pushed the other
    way in this case."""
    return way * case.lift_n / WINGS + abs(case.roll_nm) / plate_span_m


def sleeve_planes_n(case: JointCase, way: int, plate_span_m: float, places: SleevePlaces) -> float:
    """What the harder loaded of the two planes takes on which the sleeve would push the wood out, up or down: the one
    just ahead of its hole or the one just behind. By statics of the plate on its two tabs: ahead stands the fore tab's
    reaction, behind the rest of the push. The torque's pair, at the sleeve and the pin, can act either way."""
    gap, ahead_share = places.gap_m, 1.0 - places.sleeve_m / places.gap_m
    lift_n, pair_n = _pushed_n(case, way, plate_span_m), tabs.torque_pair_n(case, abs(places.pin_lever_m))
    if math.isinf(pair_n):
        return math.inf
    turned = places.pin_lever_m / gap  # the share of the pair's force at the sleeve that the fore tab takes
    planes = (max(lift_n * ahead_share + turn * pair_n * turned,
                  lift_n * (1.0 - ahead_share) + turn * pair_n * (1.0 - turned)) for turn in (1.0, -1.0))
    return max(0.0, *planes)


def _tab_push_n(case: JointCase, way: int, geometry: TabGeometry, lever_m: float) -> float:
    """What a tab puts on its former, up or down; `lever_m` from the sleeve to the other tab."""
    lift_nm = _pushed_n(case, way, geometry.plate_span_m) * lever_m
    return max(0.0, (lift_nm + abs(case.torque_nm) / WINGS) / geometry.gap_m)


def along_n(case: JointCase, geometry: TabGeometry) -> float:
    """What one plate gets along the pod."""
    return abs(case.fore_aft_n) / WINGS + abs(case.yaw_nm) / geometry.plate_span_m


def _bolt_pull_n(case: JointCase, box: FlatBox) -> float:
    """What pulls a wing off the pod's side: all of the side load on one bolt, and the lean of a wing pushed down."""
    return abs(case.side_n) + max(0.0, -case.lift_n) / WINGS * box.lift_lean


def least_wood_m(cases: Sequence[JointCase], way: int, plate_span_m: float, places: SleevePlaces,
                 settings: FabricationSettings) -> float:
    """The wood over (UP) or under the sleeve's hole, the plate's and the boss's added, at which its check is just at
    the limit."""
    return max(tabs.ratio(sleeve_planes_n(case, way, plate_span_m, places), settings.sheet_for("plate").thickness_m,
                          settings.ply_shear_allow_pa, settings) for case in cases)


# ------------------------------------------------------------------------------------------------- the tabs ---
def _worst(name: str, cases: Sequence[JointCase], load_of: Callable[[JointCase], float], factor: float, area_m2: float,
           allowable_pa: float, settings: FabricationSettings) -> TabCheck:
    return tabs.worst_case(name, cases, load_of,
                           lambda load: tabs.ratio(factor * load, area_m2, allowable_pa, settings))


def _tab_rows(place: str, tab: HeldTab, wood: FormerWood, sheets: tuple[int, int], lever_m: float,
              geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> list[TabCheck]:
    """The checks of one tab and of its former's wood over it, under it and beside it."""
    former = "former" if place == "fore" else "pin former"
    former_t = sheets[1] * settings.sheet_for("former").thickness_m

    def load(way: int) -> Callable[[JointCase], float]:
        return lambda case: _tab_push_n(case, way, geometry, lever_m)

    def either(case: JointCase) -> float:
        return max(load(UP)(case), load(DOWN)(case))
    rows = tabs.one_tab(place, wood, sheets, tab.height_m, cases, either, settings)
    shear = settings.ply_shear_allow_pa
    return [*(row for row in rows if row.name != f"{former} over the tab"),
            _worst(f"{former} over the tab", cases, load(UP), tabs.PEAK_SHEAR, wood.wood_over_m * former_t, shear,
                   settings),
            _worst(f"{former} under the tab", cases, load(DOWN), tabs.PEAK_SHEAR, tab.under_m * former_t, shear,
                   settings)]


def _along_rows(place: str, tab: HeldTab, sheets: int, share: float, geometry: TabGeometry,
                cases: Sequence[JointCase], settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """One tabbed former and its tab under `share` of the load along the pod: pulled by the glue in the slot, pushed by
    the plate's shoulders, and bent by that."""
    thickness = sheets * settings.sheet_for("former").thickness_m

    def load(case: JointCase) -> float:
        return share * along_n(case, geometry)
    return (_worst(f"{place} tab's glue in its slot, along the pod", cases, load, 1.0, tab.slot_glue_m2,
                   tabs.ply_glue_pa(settings), settings),
            _worst(f"{place} tab's shoulders, along the pod", cases, load, 1.0, tab.shoulder_m2,
                   settings.ply_bearing_allow_pa, settings),
            _worst(f"{place} former bent along the pod", cases, load, tabs.BENDING_FACTOR * tab.to_cover_m,
                   (tab.shoulder_m + 2.0 * tab.to_cover_m) * thickness**2, PLY_TENSILE_ALLOW_PA, settings))


def _beside_an_opening(geometry: TabGeometry, tab: HeldTab, wood: FormerWood, cases: Sequence[JointCase],
                       settings: FabricationSettings) -> TabCheck:
    """What is left of the pin former on one side of the battery or a hatch, bent in its own plane. The tab pushes it
    up or down no further from the cover than its slot reaches, and the cover's glue holds it; what an opening leaves
    over the battery is not counted on."""
    def push(case: JointCase) -> float:
        return max(_tab_push_n(case, way, geometry, geometry.socket_m) for way in (UP, DOWN))
    return _worst("pin former bent beside an opening", cases, push, tabs.BENDING_FACTOR * tab.to_cover_m,
                  settings.sheet_for("former").thickness_m * wood.posts_m**2, PLY_TENSILE_ALLOW_PA, settings)


def _pin_share(geometry: TabGeometry) -> float:
    """What the former behind the pin, one sheet, takes of the load along the pod (LONG_SHARE_BASIS)."""
    return 1.0 / (1.0 + geometry.former_sheets)


def _flat(geometry: TabGeometry) -> tuple[SidePlate, FlatBox]:
    if geometry.plate is None or geometry.flat is None:
        raise ValueError(f"a flat pod's wing box needs its plate and its own measures: {geometry}")
    return geometry.plate, geometry.flat


def flat_tab_checks(geometry: TabGeometry, cases: Sequence[JointCase],
                    settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Every check that more sheets in the forward former can cure, and the other tab's."""
    plate, box = _flat(geometry)
    pin_wood = geometry.pin_former or FormerWood(geometry.wood_over_m, geometry.posts_m)
    fore_sheets = geometry.former_sheets
    return (*_tab_rows("fore", box.fore, FormerWood(geometry.wood_over_m, geometry.posts_m),
                       (geometry.tab_sheets, fore_sheets), geometry.gap_m - geometry.socket_m, geometry, cases,
                       settings),
            *tabs.ahead_of_the_sleeve(geometry, plate, cases, settings),
            *_along_rows("fore", box.fore, fore_sheets, 1.0, geometry, cases, settings),
            *_tab_rows("pin", box.pin, pin_wood, (1, 1), geometry.socket_m, geometry, cases, settings),
            _beside_an_opening(geometry, box.pin, pin_wood, cases, settings))


# ----------------------------------------------------------------------------------------------- the plate ---
def _at_the_sleeve(geometry: TabGeometry, plate: SidePlate, box: FlatBox, cases: Sequence[JointCase],
                   settings: FabricationSettings) -> list[TabCheck]:
    t = settings.sheet_for("plate").thickness_m
    stack = (2.0 if plate.boss_glue_m2 > 0.0 else 1.0) * t
    places = SleevePlaces(geometry.gap_m, geometry.socket_m,
                          geometry.gap_m - geometry.socket_m - plate.pin_from_pin_tab_m)
    over, under = plate.over_m + plate.boss_over_m, plate.under_m + plate.boss_under_m

    def push(way: int) -> Callable[[JointCase], float]:
        return lambda case: sleeve_planes_n(case, way, geometry.plate_span_m, places)

    def bearing(case: JointCase) -> float:
        return math.hypot(tabs.sleeve_load_n(case, geometry, plate), along_n(case, geometry))
    shear = settings.ply_shear_allow_pa
    rows = [_worst("plate bearing on the sleeve", cases, bearing, 1.0, plate.sleeve_od_m * stack,
                   settings.ply_bearing_allow_pa, settings),
            _worst("plate over the sleeve", cases, push(UP), 1.0, over * t, shear, settings),
            _worst("plate under the sleeve", cases, push(DOWN), 1.0, under * t, shear, settings),
            _worst("plate beside the sleeve, along the pod", cases, lambda case: along_n(case, geometry), 1.0,
                   SHEAR_PLANES * box.beside_sleeve_m * t, shear, settings)]
    if plate.boss_glue_m2 <= 0.0:
        return rows
    boss_share = max(0.5, plate.boss_over_m / over, plate.boss_under_m / under)
    return [*rows, _worst("sleeve boss's glue", cases, bearing, boss_share, plate.boss_glue_m2,
                          tabs.ply_glue_pa(settings), settings)]


def _cleat_rows(geometry: TabGeometry, box: FlatBox, cases: Sequence[JointCase],
                settings: FabricationSettings) -> list[TabCheck]:
    """Each cleat's glue, for the part of the push it takes (CLEAT_SHARE_BASIS). The former pushes on its end, half its
    thickness off the glue, which also turns it: that stress is added as if it pointed the same way."""
    rows = []
    for cleat in box.cleats:
        tab, former = (box.fore, 1.0) if cleat.place == "fore" else (box.pin, _pin_share(geometry))
        by_area = cleat.end_m2 / (cleat.end_m2 + tab.shoulder_m2 + tab.slot_glue_m2)
        share = former * max(CLEAT_LEAST_SHARE, by_area)
        turning = 1.0 + tabs.BENDING_FACTOR * 0.5 * settings.sheet_for("plate").thickness_m / cleat.length_m
        rows += [_worst(f"{cleat.place} cleat's glue", cases, lambda case: along_n(case, geometry), share * turning,
                        cleat.glue_m2, tabs.ply_glue_pa(settings), settings)]
    return rows


def _bolt_rows(geometry: TabGeometry, plate: SidePlate, box: FlatBox, cases: Sequence[JointCase],
               settings: FabricationSettings) -> list[TabCheck]:
    """The nylon wing bolt pulled along its axis while the pin's couple shears it, and the plate bent sideways by it."""
    area, factor = box.bolt.thread_root_area_m2, settings.safety_factor
    sheared = box.pin_load_n / area * factor / NYLON_BOLT_SHEAR_ALLOW_PA

    def pull(case: JointCase) -> float:
        return _bolt_pull_n(case, box)
    bolt = tabs.worst_case("wing bolt, pulled and sheared", cases, pull,
                           lambda load: math.hypot(load / area * factor / PA66_COND_YIELD_PA, sheared))
    ahead, behind = box.bolt_bay_m
    hole = next(hole for hole in plate.holes if hole.name == tabs.BOLT_HOLE_NAME)
    wood_m = hole.over_m + hole.under_m if min(hole.over_m, hole.under_m) > 0.0 else 0.0
    t = settings.sheet_for("plate").thickness_m
    nut = [] if box.nut is None else [
        _worst("root rib crushed by the bolt's nut", cases, pull, 1.0, box.nut.area_m2, BIRCH_FLAT_CRUSH_PA, settings),
        _worst("root rib punched by the bolt's nut", cases, pull, 1.0, box.nut.edge_m2, settings.ply_shear_allow_pa,
               settings)]
    return [bolt, *nut, _worst("plate bent sideways at the wing bolt", cases, pull,
                         tabs.BENDING_FACTOR * ahead * behind / (ahead + behind), wood_m * t**2, PLY_TENSILE_ALLOW_PA,
                         settings)]


def _cover_rows(geometry: TabGeometry, box: FlatBox, cases: Sequence[JointCase],
                settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Where the two tabbed formers hand the lift to the balsa cover (`cover_joint`)."""
    def fore(case: JointCase) -> float:
        return max(_tab_push_n(case, way, geometry, geometry.gap_m - geometry.socket_m) for way in (UP, DOWN))

    def pin(case: JointCase) -> float:
        return max(_tab_push_n(case, way, geometry, geometry.socket_m) for way in (UP, DOWN))
    return cover_joint.checks(box.cover, fore, pin, cases, settings)


def flat_plate_checks(geometry: TabGeometry, cases: Sequence[JointCase],
                      settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The checks that more sheets in the forward former do not cure."""
    plate, box = _flat(geometry)
    holes = tabs.hole_checks(geometry, plate, cases, settings)
    return (*_at_the_sleeve(geometry, plate, box, cases, settings), *holes,
            *_along_rows("pin", box.pin, 1, _pin_share(geometry), geometry, cases, settings),
            *_cleat_rows(geometry, box, cases, settings), *_bolt_rows(geometry, plate, box, cases, settings),
            *_cover_rows(geometry, box, cases, settings))


def flat_checks(geometry: TabGeometry, cases: Sequence[JointCase],
                settings: FabricationSettings) -> tuple[TabCheck, ...]:
    return (*flat_tab_checks(geometry, cases, settings), *flat_plate_checks(geometry, cases, settings))
