"""The strength of the side plates that carry the wing in the pod, above all of their plywood tabs (SI).

The load path, from one wing to the pod: the spar's root sits in its sleeve, which crosses the pod. The sleeve bears
on the side plate `WM-L` / `WM-R` just inboard of the skin; the anti-rotation pin holds the wing's torque on it.
Each plate is a beam along the pod. Its fore tab goes through a slot in the former ahead of the sleeve, its aft tab
through one in the former behind the pin, and those two formers hand the load to the pod's shell. The plate also crosses
the former just behind the sleeve, but that one keeps as little as 2 mm of wood over the plate, so it is not counted.

One plate's load, for lift L, torque T and roll R of a `JointCase` (both wings, about the spar's axis):

    V = |L| / 2 + |R| / span,  fore tab F = (V (gap - socket) + |T| / 2) / gap,  pin tab P = (V socket + |T| / 2) / gap

The magnitudes are added, because each load can act either way.

- `tab_checks`: the tabs, the wood round their slots, and the plate from the fore tab to the sleeve. A second sheet on
  the fore tab and more sheets in the fore former cure these (`choose_tabs`). Sheets count only when the tab goes
  through every sheet of the former, and when the second tab sheet is as deep as the plate and reaches back to the
  sleeve, in one piece with the sleeve's boss (`WM-LD` / `WM-RD`) when there is one: without that lap its load has no
  way into the plate.
- `plate_checks`: the plate at the sleeve, the pin and the wing bolt, under the heavier wing of the unsymmetrical case.
  The kit sizes these for equal wings, and checks the wood under the sleeve but not the wood over it. More tab sheets do
  not cure them.

Every ratio is a stress over its allowable, the settings' safety factor included. A beam's shear is taken at its peak,
1.5 times the average of a rectangle; the wood that a sleeve pushes out is taken at the average on two planes, as the
kit's R32 rule does (`wing_box_bosses`). `side_plate_geometry` measures the parts as cut, openings and holes included.
NOT_CHECKED lists what no check covers; `tab_note` puts the result and that list on the build sheet.

A flat-sided pod's kit has more checks (`flat_box_checks`), built with the functions here, and its own report.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Final, Iterable, Literal, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.load_case_basis import PLY_ROLLING_SHEAR_ALLOW_PA, PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.tubes import RATIO_EPS, KitUnavailable
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase
from src.units import MM_PER_M

if TYPE_CHECKING:  # flat_box_checks imports this module
    from src.tools.fabrication.flat_box_checks import FlatBox

PEAK_SHEAR: Final[float] = 1.5  # a rectangle's greatest shear stress over its average, V Q / (I b)
BENDING_FACTOR: Final[float] = 6.0  # a rectangle's outer fibre: sigma = 6 M / (b h^2)
# (sheets in the fore tab, sheets in the fore former), lightest first
TAB_OPTIONS: Final[tuple[tuple[int, int], ...]] = ((1, 1), (2, 1), (2, 2), (2, 3))
BOLT_HOLE_NAME: Final[str] = "the wing bolt's hole"
SHEET_WORDS: Final[dict[int, str]] = {1: "one sheet", 2: "two sheets glued", 3: "three sheets glued"}
NOT_CHECKED: Final[tuple[str, ...]] = (
    "a built-up wing's ribs where they bear on the spar",
    "the glue of the sleeves in the side plates",
    "loads along and across the pod (the lift's forward lean, yaw, a side gust, a wingtip or the belly touching) on "
    "the tubes, the side plates, the formers and the nylon wing bolts",
    "the former just behind the sleeve, which gets no load here but may crack first",
    "bending of the formers, also of a strip beside an opening",
    "the glue between a former's own sheets",
    "the formers' glue to the pod's shell and to the crutch",
    "the pod's shell round a hatch",
    "fatigue",
    "the aileron case of 14 CFR 23.349(b)",
    "a nose-first crash")


@dataclass(frozen=True)
class FormerWood:
    """The wood of a former that holds a tab, as `TabGeometry` has it for the fore one."""

    wood_over_m: float
    posts_m: float


@dataclass(frozen=True)
class PlateHole:
    """A small hole in the plate between the sleeve and the pin tab, with the wood above and below it."""

    name: str
    from_pin_tab_m: float
    diameter_m: float
    over_m: float
    under_m: float


@dataclass(frozen=True)
class GluePatch:
    """Where two sheets are glued face to face, loaded across the plate's length by a force ahead of it."""

    area_m2: float
    polar_m4: float  # its second moment about its own middle, in the plane of the sheets
    reach_m: float  # from its middle to its farthest corner
    arm_m: float  # from the fore former's aft face to its middle


@dataclass(frozen=True)
class SidePlate:
    """One side plate, a single sheet, and the sleeve's boss glued on it (zeros without one)."""

    depth_m: float  # between the fore tab and the sleeve
    hole_m: float  # the sleeve's hole
    sleeve_od_m: float
    over_m: float  # the plate's wood straight above the sleeve's hole
    under_m: float
    boss_over_m: float  # the boss's
    boss_under_m: float
    boss_glue_m2: float  # where the boss lies on the plate
    lap: GluePatch  # a second tab sheet's, as deep as the plate, reaching back to the sleeve and all over the boss
    pin_from_pin_tab_m: float
    bolt_from_pin_tab_m: float
    holes: tuple[PlateHole, ...]


@dataclass(frozen=True)
class TabGeometry:
    """The side plates' tabs and the wood that holds them; the same on both sides (the weaker one's figures)."""

    tab_sheets: int  # in the fore tab
    former_sheets: int  # in the fore former
    tab_height_m: float
    wood_over_m: float  # the fore former's wood straight above the tab's two upper corners, added (below, if less)
    posts_m: float  # its wood either side of the tab at the tab's height, added, less any opening
    gap_m: float  # between the two tabbed formers
    socket_m: float  # from the fore one to the spar's axis
    plate_span_m: float  # between the two side plates
    pin_former: Optional[FormerWood] = None  # None: as the fore former
    plate: Optional[SidePlate] = None  # None: the plate itself is left out
    fore_former: str = "the fore former"  # its label
    fore_wood: Optional[tuple[FormerWood, FormerWood]] = None  # the fore former's round a slot one and two sheets wide
    flat: Optional["FlatBox"] = None  # what only a flat pod's kit has measured

    def __post_init__(self) -> None:
        sizes = (self.tab_height_m, self.gap_m, self.plate_span_m)
        if min(self.tab_sheets, self.former_sheets) < 1 or not all(math.isfinite(s) and s > 0.0 for s in sizes):
            raise ValueError(f"tabs need at least one sheet and positive distances: {self}")
        if not 0.0 <= self.socket_m <= self.gap_m:
            raise ValueError(f"the spar's axis must lie between the two tabbed formers: {self}")


# How the tail boom's tube enters a check, for the choice of that tube (`boom_choice`): by the boom's slope, by the
# stress in the tube, by the pressure on its wall, or only a little, through the loads. None: another tube changes
# nothing.
ByTube = Literal["slope", "stress", "wall", "part"]


@dataclass(frozen=True)
class TabCheck:
    """A check at its worst case: the stress over its allowable, the safety factor included, and the load behind it."""

    name: str
    ratio: float
    case: str
    load_n: float
    by_tube: Optional[ByTube] = None


ChecksOf = Callable[[TabGeometry, Sequence[JointCase], FabricationSettings], tuple[TabCheck, ...]]


class TabRefusal(KitUnavailable):
    """No number of sheets in the fore tab and the fore former carries the wing (`choose_tabs`)."""

    cause: Final[str] = "side_plate_tabs"


# ------------------------------------------------------------------------------------------------ the loads ---
def _side_load_n(case: JointCase, plate_span_m: float) -> float:
    return abs(case.lift_n) / WINGS + abs(case.roll_nm) / plate_span_m


def side_load_n(case: JointCase, geometry: TabGeometry) -> float:
    """What the heavier side's wing puts on its plate at the sleeve."""
    return _side_load_n(case, geometry.plate_span_m)


def fore_tab_load_n(case: JointCase, geometry: TabGeometry) -> float:
    lever_m: float = geometry.gap_m - geometry.socket_m
    return (side_load_n(case, geometry) * lever_m + abs(case.torque_nm) / WINGS) / geometry.gap_m


def pin_tab_load_n(case: JointCase, geometry: TabGeometry) -> float:
    return (side_load_n(case, geometry) * geometry.socket_m + abs(case.torque_nm) / WINGS) / geometry.gap_m


def torque_pair_n(case: JointCase, lever_m: float) -> float:
    """The pair of forces, `lever_m` apart, that holds one side's torque."""
    torque_nm = abs(case.torque_nm) / WINGS
    return 0.0 if torque_nm == 0.0 else math.inf if lever_m == 0.0 else torque_nm / lever_m


def pin_lever_m(geometry: TabGeometry, plate: SidePlate) -> float:
    """From the sleeve to the pin."""
    return abs(geometry.gap_m - geometry.socket_m - plate.pin_from_pin_tab_m)


def sleeve_load_n(case: JointCase, geometry: TabGeometry, plate: SidePlate) -> float:
    """What the sleeve puts on the heavier side's plate at most: its lift, and the torque's force when sleeve and pin
    hold the torque between them."""
    return _side_load_n(case, geometry.plate_span_m) + torque_pair_n(case, pin_lever_m(geometry, plate))


def _aft_moment_nm(case: JointCase, geometry: TabGeometry, plate: SidePlate, at_m: float) -> float:
    """The plate's bending moment `at_m` ahead of the pin tab, behind the sleeve. The pin holds the torque against the
    sleeve or, as the kit's own rule has it when that is nearer (`pin_station`), against the wing bolt. Nobody knows
    how the two share it, so the worse of the two pairs counts, each both ways round."""
    lift_nm = side_load_n(case, geometry) * geometry.socket_m
    torque_nm = abs(case.torque_nm) / WINGS
    pin_m = plate.pin_from_pin_tab_m

    def moment(partner_m: float, way: float) -> float:
        """With the pair's other force `partner_m` ahead of the pin tab."""
        pair_n = torque_pair_n(case, partner_m - pin_m)
        if math.isinf(pair_n):
            return math.inf
        behind_nm = pair_n * (max(0.0, at_m - pin_m) - max(0.0, at_m - partner_m))
        return abs((lift_nm + way * torque_nm) / geometry.gap_m * at_m - way * behind_nm)
    partners = (geometry.gap_m - geometry.socket_m, plate.bolt_from_pin_tab_m)
    return max(moment(partner, way) for partner in partners for way in (1.0, -1.0))


# ----------------------------------------------------------------------------------------------- the checks ---
def ratio(load_n: float, area_m2: float, allowable_pa: float, settings: FabricationSettings) -> float:
    """The stress `load_n / area_m2` over the allowable, with the safety factor; without any wood there, infinite."""
    return math.inf if area_m2 <= 0.0 else load_n / area_m2 * settings.safety_factor / allowable_pa


def ply_glue_pa(settings: FabricationSettings) -> float:
    """Plywood glued face to face: the epoxy, or the face plies when they give way first (they do)."""
    return min(settings.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)


def _lap_ratio(load_n: float, lap: GluePatch, ahead_m: float, settings: FabricationSettings) -> float:
    """A glued lap under a force `ahead_m` in front of the fore former's aft face: straight shear, and the shear of
    turning about the lap's middle at its farthest corner, added as if they pointed the same way there."""
    if min(lap.area_m2, lap.polar_m4) <= 0.0:
        return math.inf
    stress_pa = load_n * (1.0 / lap.area_m2 + (ahead_m + lap.arm_m) * lap.reach_m / lap.polar_m4)
    return stress_pa * settings.safety_factor / ply_glue_pa(settings)


def worst_case(name: str, cases: Sequence[JointCase], load_of: Callable[[JointCase], float],
           ratio_of: Callable[[float], float]) -> TabCheck:
    """The check in the case with the greatest load (every ratio grows with its load)."""
    case = max(cases, key=load_of)
    load = load_of(case)
    return TabCheck(name, ratio_of(load), case.name, load)


def one_tab(place: str, wood: FormerWood, sheets: tuple[int, int], height_m: float, cases: Sequence[JointCase],
             load_of: Callable[[JointCase], float], settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The checks of one tab, `sheets` = (its own, its former's), and of the former's wood round it."""
    tab_t = sheets[0] * settings.sheet_for("plate").thickness_m
    former_t = sheets[1] * settings.sheet_for("former").thickness_m
    former = "former" if place == "fore" else "pin former"
    bearing, shear = settings.ply_bearing_allow_pa, settings.ply_shear_allow_pa
    # the tab is a short cantilever: the former loads it over its own thickness, so in the middle of that
    rows = ((f"{place} tab bearing", 1.0, tab_t * former_t, bearing),
            (f"{place} tab shear", PEAK_SHEAR, height_m * tab_t, shear),
            (f"{place} tab bending", BENDING_FACTOR * 0.5 * former_t, tab_t * height_m**2, PLY_TENSILE_ALLOW_PA),
            (f"{former} over the tab", PEAK_SHEAR, wood.wood_over_m * former_t, shear),
            (f"{former} beside the tab", 1.0, wood.posts_m * former_t, PLY_TENSILE_ALLOW_PA))

    def check(name: str, factor: float, area_m2: float, allowable_pa: float) -> TabCheck:
        return worst_case(name, cases, load_of, lambda load: ratio(factor * load, area_m2, allowable_pa, settings))
    return tuple(check(*row) for row in rows)


def ahead_of_the_sleeve(geometry: TabGeometry, plate: SidePlate, cases: Sequence[JointCase],
                         settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The plate from the fore tab to the sleeve's hole, and the second tab sheet's glue on it."""
    t, n = settings.sheet_for("plate").thickness_m, geometry.tab_sheets
    former_t = geometry.former_sheets * settings.sheet_for("former").thickness_m

    def load(case: JointCase) -> float:
        return fore_tab_load_n(case, geometry)
    wood_m2 = min(plate.over_m + plate.boss_over_m, plate.under_m + plate.boss_under_m) * t
    lever_m = plate.hole_m + 0.5 * (plate.over_m + plate.under_m)
    checks = (
        worst_case("plate ahead of the sleeve", cases, load,
               lambda f: ratio(PEAK_SHEAR * f, plate.depth_m * n * t, settings.ply_shear_allow_pa, settings)),
        worst_case("plate across the sleeve's hole", cases, load,
               lambda f: ratio(f * geometry.socket_m / lever_m, wood_m2, PLY_TENSILE_ALLOW_PA, settings)))
    if n == 1:
        return checks
    return (*checks, worst_case("second tab sheet's glue", cases, load,
                            lambda f: _lap_ratio(f * (n - 1) / n, plate.lap, 0.5 * former_t, settings)))


def tab_checks(geometry: TabGeometry, cases: Sequence[JointCase],
               settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Every check that sheets on the fore tab and in the fore former can cure, each at its worst case."""
    fore = one_tab("fore", FormerWood(geometry.wood_over_m, geometry.posts_m),
                    (geometry.tab_sheets, geometry.former_sheets), geometry.tab_height_m, cases,
                    lambda case: fore_tab_load_n(case, geometry), settings)
    pin = one_tab("pin", geometry.pin_former or FormerWood(geometry.wood_over_m, geometry.posts_m), (1, 1),
                   geometry.tab_height_m, cases, lambda case: pin_tab_load_n(case, geometry), settings)
    plate = () if geometry.plate is None else ahead_of_the_sleeve(geometry, geometry.plate, cases, settings)
    return (*fore, *plate, *pin)


def _section_modulus_m3(hole: PlateHole, thickness_m: float) -> float:
    """The plate's section through a hole, two rectangles bending together; 0 without wood on both sides."""
    if min(hole.over_m, hole.under_m) <= 0.0:
        return 0.0
    height_m = hole.under_m + hole.diameter_m + hole.over_m
    middles = ((hole.under_m, 0.5 * hole.under_m), (hole.over_m, height_m - 0.5 * hole.over_m))
    centre_m = sum(h * z for h, z in middles) / sum(h for h, _ in middles)
    inertia_m4 = thickness_m * sum(h**3 / 12.0 + h * (z - centre_m) ** 2 for h, z in middles)
    return inertia_m4 / max(centre_m, height_m - centre_m)


def _over_the_sleeve_ratio(load_n: float, wood_m: float, settings: FabricationSettings) -> float:
    """The sleeve pushing `wood_m` of wood, the plate's and the boss's added, out over its hole along two planes."""
    return ratio(load_n, 2.0 * wood_m * settings.sheet_for("plate").thickness_m, settings.ply_shear_allow_pa, settings)


def hole_checks(geometry: TabGeometry, plate: SidePlate, cases: Sequence[JointCase],
                settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The plate bent across its small holes, the pin's and the wing bolt's."""
    checks = []
    for hole in plate.holes:
        modulus = _section_modulus_m3(hole, settings.sheet_for("plate").thickness_m)

        def moment(case: JointCase, hole: PlateHole = hole) -> float:
            return _aft_moment_nm(case, geometry, plate, hole.from_pin_tab_m)
        worst = max(cases, key=moment)
        checks += [TabCheck(f"plate across {hole.name}", ratio(moment(worst), modulus, PLY_TENSILE_ALLOW_PA, settings),
                            worst.name, pin_tab_load_n(worst, geometry))]
    return tuple(checks)


def plate_checks(geometry: TabGeometry, cases: Sequence[JointCase],
                 settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The side plate at the sleeve and behind it (module docstring); none for a geometry without its plate. More tab
    sheets change none of these."""
    plate = geometry.plate
    if plate is None:
        return ()
    t = settings.sheet_for("plate").thickness_m

    def load(case: JointCase) -> float:
        return sleeve_load_n(case, geometry, plate)
    over_m = min(plate.over_m + plate.boss_over_m, plate.under_m + plate.boss_under_m)
    has_boss: bool = plate.boss_glue_m2 > 0.0
    boss_share = max(0.5, plate.boss_over_m / (plate.boss_over_m + plate.over_m)) if has_boss else 0.0
    checks = [
        worst_case("plate bearing under the sleeve", cases, load,
               lambda v: ratio(v, plate.sleeve_od_m * (2.0 if has_boss else 1.0) * t, settings.ply_bearing_allow_pa,
                                settings)),
        worst_case("plate over the sleeve", cases, load,
               lambda v: _over_the_sleeve_ratio(v, over_m, settings))]
    if has_boss:
        checks += [worst_case("sleeve boss's glue", cases, load,
                          lambda v: ratio(boss_share * v, plate.boss_glue_m2, ply_glue_pa(settings), settings))]
    return (*checks, *hole_checks(geometry, plate, cases, settings))


# ------------------------------------------------------------------------------------------------- the cure ---
def worst_check(checks: Iterable[TabCheck]) -> TabCheck:
    return max(checks, key=lambda check: check.ratio)


def passes(checks: Iterable[TabCheck]) -> bool:
    return all(check.ratio <= 1.0 + RATIO_EPS for check in checks)


def choose_tabs(geometry_of: Callable[[int, int], TabGeometry], cases: Sequence[JointCase],
                settings: FabricationSettings, options: Sequence[tuple[int, int]] = TAB_OPTIONS,
                checks_of: ChecksOf = tab_checks) -> TabGeometry:
    """The first of `options` whose `checks_of` all pass. It does not look at `plate_checks`, which no number of tab
    sheets cures: whoever builds the plate has to pass those as well."""
    for tab_sheets, former_sheets in options:
        geometry = geometry_of(tab_sheets, former_sheets)
        checks = checks_of(geometry, cases, settings)
        if passes(checks):
            return geometry
    worst = worst_check(checks)
    raise TabRefusal(f"the side plates' tabs: {worst.name} is {worst.ratio:.2f} times its limit in {worst.case} "
                     f"({worst.load_n:.0f} N on one tab) even with a fore tab of {SHEET_WORDS[tab_sheets]} and a "
                     f"former of {SHEET_WORDS[former_sheets]}", grows="height")


def with_sheets(geometry: TabGeometry, tab_sheets: int, former_sheets: int,
                settings: FabricationSettings) -> TabGeometry:
    """The same joint with other sheets. A former's extra sheets go on its front face, away from the sleeve, which moves
    the middle of the fore tab's load forward by half of each. A second tab sheet widens the slot inboard: the former's
    wood is what was measured round that slot (`fore_wood`); unmeasured, its post loses the sheet's thickness."""
    shift_m = 0.5 * (former_sheets - geometry.former_sheets) * settings.sheet_for("former").thickness_m
    wider_m = (tab_sheets - geometry.tab_sheets) * settings.sheet_for("plate").thickness_m
    wood = FormerWood(geometry.wood_over_m, max(0.0, geometry.posts_m - wider_m))
    if geometry.fore_wood is not None:
        wood = geometry.fore_wood[tab_sheets - 1]
    return dataclasses.replace(geometry, tab_sheets=tab_sheets, former_sheets=former_sheets,
                               wood_over_m=wood.wood_over_m, posts_m=wood.posts_m,
                               gap_m=geometry.gap_m + shift_m, socket_m=geometry.socket_m + shift_m)


# ------------------------------------------------------------------------------------------ the build sheet ---
@dataclass(frozen=True)
class TabReport:
    """What the kit says of its side plates: the worst ratio, and the reason not to build it when that is over 1 or
    when the check could not run (`worst` is None then). A flat pod's also says whether the nose holds its motor,
    whether the tail boom's mounts hold, and whether a foam aircraft lands safely."""

    worst: Optional[TabCheck]
    fault: Optional[str]  # None when every check passes
    # the share of `fault` that no other pod cures: `motor_mount`, `boom_end`, `slider_mounts`, `landing_checks`
    mount_fault: Optional[str] = None
    # the side of the pod that may cure the rest of `fault` (`joint_access.AccessFault`); None: no pod does
    cured_by: Optional[str] = "width"

    @property
    def is_ready(self) -> bool:
        return self.fault is None


def _cure_steps(cure: TabGeometry, settings: FabricationSettings) -> list[str]:
    """How to make the parts of `cure`, for someone with a laser cutter and glue."""
    plate_mm = settings.sheet_for("plate").thickness_m * MM_PER_M
    former_mm = settings.sheet_for("former").thickness_m * MM_PER_M
    tab_mm, former, extra = cure.former_sheets * former_mm, cure.fore_former, cure.former_sheets - 1
    boss = ("Cut it in one piece with the boss WM-LD or WM-RD and fit it in place of the boss"
            if cure.plate is not None and cure.plate.boss_glue_m2 > 0.0 else "End it at the sleeve's hole")
    steps = []
    if extra:
        steps += [f"cut WM-L and WM-R again with the fore tab {tab_mm:g} mm long instead of {former_mm:g} mm, just as "
                  "high"]
    if cure.tab_sheets > 1:
        copy = f" and in what step {len(steps) + 3} adds" if extra else ""
        steps += [f"for each plate cut a second {plate_mm:g} mm sheet for its inner face, as deep as the plate, from "
                  f"the plate's front edge back to the sleeve, with the same {tab_mm:g} mm long tab in front. {boss}. "
                  "Glue it on all over",
                  f"in {former}{copy}, widen both slots of the plates from {plate_mm:g} to "
                  f"{cure.tab_sheets * plate_mm:g} mm, towards the middle of the pod, and leave their outer edges "
                  "where they are"]
    if extra:
        copies, them, their = ((f"a second {former}", "it", "its") if extra == 1 else
                               (f"{extra} more copies of {former}", "them", "their"))
        steps += [f"cut {copies} and leave off {their} two bottom tabs, so that the crutch C-1 stays as it is. Glue "
                  f"{them} to the front face of {former}, the slots in line"]
    return steps


def _cure_text(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> Optional[str]:
    """What would carry the tabs' load, step by step; None when nothing in the kit's plywood does."""
    try:
        cure = choose_tabs(lambda tab, former: with_sheets(geometry, tab, former, settings), cases, settings)
    except TabRefusal:
        return None
    steps = _cure_steps(cure, settings)
    return "To carry that: " + "; ".join(f"({n}) {step}" for n, step in enumerate(steps, 1))


def _over_text(check: TabCheck, load_on: str, settings: FabricationSettings) -> str:
    times = f"{check.ratio:.1f}" if check.ratio >= 1.1 else f"{check.ratio:.3f}"  # never "1.0 times the limit"
    return (f"In {check.case} {load_on} carries {check.load_n:.0f} N, {times} times the limit ({check.name}, safety "
            f"factor {settings.safety_factor:g} included)")


def tab_report(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> TabReport:
    """The joint's worst check and, when it is over the limit, why the kit is not ready to build and what cures it."""
    tabs, plate = tab_checks(geometry, cases, settings), plate_checks(geometry, cases, settings)
    worst = worst_check((*tabs, *plate))
    if passes((*tabs, *plate)):
        return TabReport(worst, None)
    sentences, has_cure = [], passes(plate)
    if not passes(tabs):
        cure = _cure_text(geometry, cases, settings)
        has_cure = has_cure and cure is not None
        sentences += [_over_text(worst_check(tabs), "one tab", settings),
                      cure or "No number of sheets in the tabs and the former cures it"]
    if not passes(plate):
        sentences += [_over_text(worst_check(plate), "one plate", settings), "More sheets in the tabs do not cure that"]
    if not has_cure:
        sentences += ["Do not fly this kit"]
    return TabReport(worst, "Do not build this kit as drawn: the side plates WM-L and WM-R, which carry the wing, are "
                            f"too weak. {'. '.join(sentences)}")


def report_note(report: TabReport) -> str:
    """The build sheet's note on the side plates: the result, and everything on this load path that is not checked."""
    result = report.fault
    if result is None and report.worst is not None:
        result = (f"Side plates WM-L and WM-R: every check passes, the tightest at {report.worst.ratio:.2f} of its "
                  f"limit ({report.worst.name}, {report.worst.case})")
    return f"{result}. Not checked where the wing joins the pod: {'; '.join(NOT_CHECKED)}"


def tab_note(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> str:
    return report_note(tab_report(geometry, cases, settings))
