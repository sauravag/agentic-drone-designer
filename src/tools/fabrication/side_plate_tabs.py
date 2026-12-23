"""The strength of the side plates that carry the wing in the pod, above all of their plywood tabs (SI).

The load path, from one wing to the pod: the spar's root sits in its sleeve, which crosses the pod. The sleeve bears on
the side plate `WM-L` / `WM-R` just inboard of the skin; the anti-rotation pin holds the wing's torque on that plate too.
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
kit's R32 rule does (`wing_box_bosses`). `round_geometry` reads the parts as cut, openings and holes included.
NOT_CHECKED lists what no check covers; `tab_note` puts the result and that list on the build sheet.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Callable, Final, Iterable, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.load_case_basis import PLY_ROLLING_SHEAR_ALLOW_PA, PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.rib_outline import Hole, common, shape_area
from src.tools.fabrication.tubes import FIT_EPS_M, RATIO_EPS, KitUnavailable, SparPlan
from src.tools.fabrication.wing_box_bosses import BOSS_LABELS
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase
from src.units import MM_PER_M

PEAK_SHEAR: Final[float] = 1.5  # a rectangle's greatest shear stress over its average, V Q / (I b)
BENDING_FACTOR: Final[float] = 6.0  # a rectangle's outer fibre: sigma = 6 M / (b h^2)
PLATE_LABELS: Final[dict[int, str]] = {1: "WM-R", -1: "WM-L"}
EDGE_STEP_M: Final[float] = 1e-6  # a line that measures wood starts this far off the edge it starts at
REACH_M: Final[float] = 2.0  # longer than any former or plate
# (sheets in the fore tab, sheets in the fore former), lightest first
TAB_OPTIONS: Final[tuple[tuple[int, int], ...]] = ((1, 1), (2, 1), (2, 2), (2, 3))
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
    lap_m2: float  # where a second tab sheet can be glued to the plate, between the fore former and the sleeve
    pin_from_pin_tab_m: float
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

    def __post_init__(self) -> None:
        sizes = (self.tab_height_m, self.gap_m, self.plate_span_m)
        if min(self.tab_sheets, self.former_sheets) < 1 or not all(math.isfinite(s) and s > 0.0 for s in sizes):
            raise ValueError(f"tabs need at least one sheet and positive distances: {self}")
        if not 0.0 <= self.socket_m <= self.gap_m:
            raise ValueError(f"the spar's axis must lie between the two tabbed formers: {self}")


@dataclass(frozen=True)
class TabCheck:
    """A check at its worst case: the stress over its allowable, the safety factor included, and the load behind it."""

    name: str
    ratio: float
    case: str
    load_n: float


class TabRefusal(KitUnavailable):
    """No number of sheets in the fore tab and the fore former carries the wing (`choose_tabs`)."""

    cause: Final[str] = "side_plate_tabs"


# ------------------------------------------------------------------------------------------------ the loads ---
def side_load_n(case: JointCase, geometry: TabGeometry) -> float:
    """What the heavier side's wing puts on its plate at the sleeve."""
    return abs(case.lift_n) / WINGS + abs(case.roll_nm) / geometry.plate_span_m


def fore_tab_load_n(case: JointCase, geometry: TabGeometry) -> float:
    lever_m: float = geometry.gap_m - geometry.socket_m
    return (side_load_n(case, geometry) * lever_m + abs(case.torque_nm) / WINGS) / geometry.gap_m


def pin_tab_load_n(case: JointCase, geometry: TabGeometry) -> float:
    return (side_load_n(case, geometry) * geometry.socket_m + abs(case.torque_nm) / WINGS) / geometry.gap_m


def _aft_moment_nm(case: JointCase, geometry: TabGeometry, plate: SidePlate, from_pin_tab_m: float) -> float:
    """The plate's bending moment `from_pin_tab_m` ahead of the pin tab, behind the sleeve. The torque is a pair of
    forces at the pin and at the sleeve; one way round it adds to the pin tab's load, the other to the pin's moment."""
    side_nm = side_load_n(case, geometry) * geometry.socket_m
    torque_nm = abs(case.torque_nm) / WINGS
    pin_n = torque_nm / (geometry.gap_m - geometry.socket_m - plate.pin_from_pin_tab_m)
    pin_lever_m = max(0.0, from_pin_tab_m - plate.pin_from_pin_tab_m)
    return max(abs((side_nm + sign * torque_nm) / geometry.gap_m * from_pin_tab_m - sign * pin_n * pin_lever_m)
               for sign in (1.0, -1.0))


# ----------------------------------------------------------------------------------------------- the checks ---
def _ratio(load_n: float, area_m2: float, allowable_pa: float, settings: FabricationSettings) -> float:
    """The stress `load_n / area_m2` over the allowable, with the safety factor; without any wood there, infinite."""
    return math.inf if area_m2 <= 0.0 else load_n / area_m2 * settings.safety_factor / allowable_pa


def _ply_glue_pa(settings: FabricationSettings) -> float:
    """Plywood glued face to face: the epoxy, or the face plies when they give way first (they do)."""
    return min(settings.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)


def _worst(name: str, cases: Sequence[JointCase], load_of: Callable[[JointCase], float],
           ratio_of: Callable[[float], float]) -> TabCheck:
    """The check in the case with the greatest load (every ratio grows with its load)."""
    case = max(cases, key=load_of)
    load = load_of(case)
    return TabCheck(name, ratio_of(load), case.name, load)


def _one_tab(place: str, wood: FormerWood, sheets: tuple[int, int], height_m: float, cases: Sequence[JointCase],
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
        return _worst(name, cases, load_of, lambda load: _ratio(factor * load, area_m2, allowable_pa, settings))
    return tuple(check(*row) for row in rows)


def _ahead_of_the_sleeve(geometry: TabGeometry, plate: SidePlate, cases: Sequence[JointCase],
                         settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The plate from the fore tab to the sleeve's hole, and the second tab sheet's glue on it."""
    t, n = settings.sheet_for("plate").thickness_m, geometry.tab_sheets

    def load(case: JointCase) -> float:
        return fore_tab_load_n(case, geometry)
    wood_m2 = min(plate.over_m + plate.boss_over_m, plate.under_m + plate.boss_under_m) * t
    lever_m = plate.hole_m + 0.5 * (plate.over_m + plate.under_m)
    checks = (
        _worst("plate ahead of the sleeve", cases, load,
               lambda f: _ratio(PEAK_SHEAR * f, plate.depth_m * n * t, settings.ply_shear_allow_pa, settings)),
        _worst("plate across the sleeve's hole", cases, load,
               lambda f: _ratio(f * geometry.socket_m / lever_m, wood_m2, PLY_TENSILE_ALLOW_PA, settings)))
    if n == 1:
        return checks
    return (*checks, _worst("second tab sheet's glue", cases, load,
                            lambda f: _ratio(f * (n - 1) / n, plate.lap_m2, _ply_glue_pa(settings), settings)))


def tab_checks(geometry: TabGeometry, cases: Sequence[JointCase],
               settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Every check that sheets on the fore tab and in the fore former can cure, each at its worst case."""
    fore = _one_tab("fore", FormerWood(geometry.wood_over_m, geometry.posts_m),
                    (geometry.tab_sheets, geometry.former_sheets), geometry.tab_height_m, cases,
                    lambda case: fore_tab_load_n(case, geometry), settings)
    pin = _one_tab("pin", geometry.pin_former or FormerWood(geometry.wood_over_m, geometry.posts_m), (1, 1),
                   geometry.tab_height_m, cases, lambda case: pin_tab_load_n(case, geometry), settings)
    plate = () if geometry.plate is None else _ahead_of_the_sleeve(geometry, geometry.plate, cases, settings)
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


def plate_checks(geometry: TabGeometry, cases: Sequence[JointCase],
                 settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The side plate at the sleeve and behind it (module docstring); none for a geometry without its plate. More tab
    sheets change none of these."""
    plate = geometry.plate
    if plate is None:
        return ()
    t = settings.sheet_for("plate").thickness_m

    def load(case: JointCase) -> float:
        return side_load_n(case, geometry)

    def pin_load(case: JointCase) -> float:
        return pin_tab_load_n(case, geometry)
    over_m = min(plate.over_m + plate.boss_over_m, plate.under_m + plate.boss_under_m)
    has_boss: bool = plate.boss_glue_m2 > 0.0
    boss_share = max(0.5, plate.boss_over_m / (plate.boss_over_m + plate.over_m)) if has_boss else 0.0
    checks = [
        _worst("plate bearing under the sleeve", cases, load,
               lambda v: _ratio(v, plate.sleeve_od_m * (2.0 if has_boss else 1.0) * t, settings.ply_bearing_allow_pa,
                                settings)),
        _worst("plate over the sleeve", cases, load,
               lambda v: _ratio(v, 2.0 * over_m * t, settings.ply_shear_allow_pa, settings))]
    if has_boss:
        checks += [_worst("sleeve boss's glue", cases, load,
                          lambda v: _ratio(boss_share * v, plate.boss_glue_m2, _ply_glue_pa(settings), settings))]
    for hole in plate.holes:
        modulus = _section_modulus_m3(hole, t)

        def moment(case: JointCase, hole: PlateHole = hole) -> float:
            return _aft_moment_nm(case, geometry, plate, hole.from_pin_tab_m)
        worst = max(cases, key=moment)
        checks += [TabCheck(f"plate across {hole.name}", _ratio(moment(worst), modulus, PLY_TENSILE_ALLOW_PA, settings),
                            worst.name, pin_load(worst))]
    return tuple(checks)


# ------------------------------------------------------------------------------------------------- the cure ---
def worst_check(checks: Iterable[TabCheck]) -> TabCheck:
    return max(checks, key=lambda check: check.ratio)


def _passes(checks: Iterable[TabCheck]) -> bool:
    return all(check.ratio <= 1.0 + RATIO_EPS for check in checks)


def choose_tabs(geometry_of: Callable[[int, int], TabGeometry], cases: Sequence[JointCase],
                settings: FabricationSettings) -> TabGeometry:
    """The first of TAB_OPTIONS whose `tab_checks` all pass. It does not look at `plate_checks`, which no number of tab
    sheets cures: whoever builds the plate has to pass those as well."""
    for tab_sheets, former_sheets in TAB_OPTIONS:
        geometry = geometry_of(tab_sheets, former_sheets)
        checks = tab_checks(geometry, cases, settings)
        if _passes(checks):
            return geometry
    worst = worst_check(checks)
    raise TabRefusal(f"the side plates' tabs: {worst.name} is {worst.ratio:.2f} times its limit in {worst.case} "
                     f"({worst.load_n:.0f} N on one tab) even with a fore tab of {SHEET_WORDS[tab_sheets]} and a former "
                     f"of {SHEET_WORDS[former_sheets]}")


def with_sheets(geometry: TabGeometry, tab_sheets: int, former_sheets: int,
                settings: FabricationSettings) -> TabGeometry:
    """The same joint with other sheets. A former's extra sheets go on its front face, away from the sleeve, which moves
    the middle of the fore tab's load forward by half of each. The corner of a second tab sheet, further inboard, stands
    under a little more wood on a round pod; that is not counted."""
    shift_m = 0.5 * (former_sheets - geometry.former_sheets) * settings.sheet_for("former").thickness_m
    return dataclasses.replace(geometry, tab_sheets=tab_sheets, former_sheets=former_sheets,
                               gap_m=geometry.gap_m + shift_m, socket_m=geometry.socket_m + shift_m)


# -------------------------------------------------------------------------------- the parts, as they are cut ---
Point = tuple[float, float]


def _run_m(faces: Sequence[bd.Face], start: Point, direction: Point) -> float:
    """How far the wood goes on unbroken from `start` (an edge, in a part's local plane) along `direction`: 0 where it
    does not begin there."""
    end = (start[0] + REACH_M * direction[0], start[1] + REACH_M * direction[1])
    line = bd.Edge.make_line((*start, 0.0), (*end, 0.0))
    runs = [0.0]
    for face in faces:
        found = line.intersect(face)
        pieces = found if isinstance(found, list) else ([] if found is None else [found])
        for edge in (e for piece in pieces for e in piece.edges()):
            near, far = sorted(math.dist(start, (p.X, p.Y)) for p in (edge @ 0.0, edge @ 1.0))
            runs += [far] if near <= FIT_EPS_M else []
    return max(runs)


def _former_wood(formers: Sequence[bd.Face], mount: Mount, side: int) -> FormerWood:
    """The wood round one plate's slot in a former (local X -> y, local Y -> z), on the right (1) or the left (-1)."""
    low, high = mount.tab_z_m
    inner, outer = side * (mount.y_inner_m - EDGE_STEP_M), side * (mount.y_outer_m + EDGE_STEP_M)
    over = sum(_run_m(formers, (y, high), (0.0, 1.0)) for y in (inner, outer))
    under = sum(_run_m(formers, (y, low), (0.0, -1.0)) for y in (inner, outer))
    levels = (low + EDGE_STEP_M, 0.5 * (low + high), high - EDGE_STEP_M)
    posts = min(_run_m(formers, (side * mount.y_outer_m, z), (side, 0.0))
                + min(_run_m(formers, (side * mount.y_inner_m, z), (-side, 0.0)), mount.y_inner_m)  # to the middle
                for z in levels)
    return FormerWood(min(over, under), posts)


def _weaker(woods: Sequence[FormerWood]) -> FormerWood:
    return FormerWood(min(w.wood_over_m for w in woods), min(w.posts_m for w in woods))


def _above_and_below(outline: bd.Face, hole: Hole) -> tuple[float, float]:
    radius = 0.5 * hole.diameter_m + EDGE_STEP_M
    return (_run_m([outline], (hole.x_m, hole.y_m + radius), (0.0, 1.0)),
            _run_m([outline], (hole.x_m, hole.y_m - radius), (0.0, -1.0)))


def _side_plate(plate: KitPart, boss: Optional[KitPart], mount: Mount, spar: SparPlan, pin_tab_x_m: float) -> SidePlate:
    """One side plate as cut (local X -> x, local Y -> z), with the sleeve's boss."""
    outline, sleeve = plate.outline, mount.holes.socket
    hole_edge_m, tab_middle_m = sleeve.x_m - 0.5 * sleeve.diameter_m, 0.5 * sum(mount.tab_z_m)
    middle = (0.5 * (mount.body_x_m[0] + hole_edge_m), tab_middle_m)
    depth = _run_m([outline], middle, (0.0, 1.0)) + _run_m([outline], middle, (0.0, -1.0))
    over, under = _above_and_below(outline, sleeve)
    boss_over, boss_under = (0.0, 0.0) if boss is None else _above_and_below(boss.outline, _boss_hole(boss))

    def small(name: str, hole: Hole) -> PlateHole:
        above, below = _above_and_below(outline, hole)
        return PlateHole(name, pin_tab_x_m - hole.x_m, hole.diameter_m, above, below)
    return SidePlate(
        depth_m=depth, hole_m=sleeve.diameter_m, sleeve_od_m=spar.socket.od_m, over_m=over, under_m=under,
        boss_over_m=boss_over, boss_under_m=boss_under,
        boss_glue_m2=0.0 if boss is None else shape_area(common(boss.outline, outline)),
        lap_m2=max(0.0, hole_edge_m - mount.body_x_m[0]) * (mount.tab_z_m[1] - mount.tab_z_m[0]),
        pin_from_pin_tab_m=pin_tab_x_m - mount.holes.pin.x_m,
        holes=(small("the pin's hole", mount.holes.pin), small("the wing bolt's hole", mount.holes.bolt)))


def _boss_hole(boss: KitPart) -> Hole:
    """The sleeve's hole as the boss has it: its only round cut."""
    box = boss.outline.inner_wires()[0].bounding_box()
    return Hole(0.5 * (box.min.X + box.max.X), 0.5 * (box.min.Y + box.max.Y), box.max.Y - box.min.Y)


def _weaker_plate(a: SidePlate, b: SidePlate) -> SidePlate:
    """The smaller figure of the two sides wherever an opening may have cut one of them."""
    holes = tuple(dataclasses.replace(p, over_m=min(p.over_m, q.over_m), under_m=min(p.under_m, q.under_m))
                  for p, q in zip(a.holes, b.holes))
    least = {name: min(getattr(a, name), getattr(b, name))
             for name in ("depth_m", "over_m", "under_m", "boss_over_m", "boss_under_m", "boss_glue_m2", "lap_m2")}
    return dataclasses.replace(a, **least, holes=holes)


def round_geometry(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                   parts: Sequence[KitPart]) -> TabGeometry:
    """The side plates and their two formers as the kit cuts them today: one sheet each. `parts` are the kit's fuselage
    parts with every opening cut; the smaller figure of the left and the right side counts."""
    mount = wing_box_mount(layout, spar, settings)
    half_t = 0.5 * settings.sheet_for("former").thickness_m
    fore_x, pin_x = mount.x_min_m + half_t, mount.x_max_m - half_t  # the middles of the two formers
    by_label: Mapping[str, KitPart] = {part.label: part for part in parts}

    def uppers(station_m: float) -> list[KitPart]:
        found = [p for p in parts if p.family == "former" and abs(p.location.position.X - station_m) <= FIT_EPS_M
                 and p.label.rstrip("abcdefgh").endswith("U")]
        if not found:
            raise KitUnavailable(f"the side plates' tabs have no former at x = {station_m:.3f} m")
        return found

    def wood(formers: Sequence[KitPart]) -> FormerWood:
        faces = [p.outline for p in formers]
        return _weaker([_former_wood(faces, mount, side) for side in PLATE_LABELS])
    fore, pin = uppers(mount.x_min_m), uppers(mount.x_max_m - 2.0 * half_t)
    plates = [_side_plate(by_label[label], by_label.get(BOSS_LABELS[side]), mount, spar, pin_x)
              for side, label in PLATE_LABELS.items()]
    held = wood(fore)
    return TabGeometry(tab_sheets=1, former_sheets=1, tab_height_m=mount.tab_z_m[1] - mount.tab_z_m[0],
                       wood_over_m=held.wood_over_m, posts_m=held.posts_m, gap_m=pin_x - fore_x,
                       socket_m=mount.holes.socket.x_m - fore_x, plate_span_m=mount.y_inner_m + mount.y_outer_m,
                       pin_former=wood(pin), plate=_weaker_plate(*plates),
                       fore_former=" and ".join(p.label for p in fore))


# ------------------------------------------------------------------------------------------ the build sheet ---
@dataclass(frozen=True)
class TabReport:
    """What the kit says of its side plates: the worst ratio, and the reason not to build it when that is over 1."""

    worst: TabCheck
    fault: Optional[str]  # None when every check passes

    @property
    def is_ready(self) -> bool:
        return self.fault is None


def _cure_text(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> Optional[str]:
    """What would carry the tabs' load, in words the builder can follow; None when nothing in the kit's plywood does."""
    try:
        cure = choose_tabs(lambda tab, former: with_sheets(geometry, tab, former, settings), cases, settings)
    except TabRefusal:
        return None
    plate_mm = settings.sheet_for("plate").thickness_m * MM_PER_M
    former_mm = settings.sheet_for("former").thickness_m * MM_PER_M
    return (f"To carry that, cut both plates again with fore tabs of {SHEET_WORDS[cure.tab_sheets]}, the second one as "
            f"deep as the plate and reaching back to the sleeve in one piece with its boss; cut {geometry.fore_former} "
            f"as {SHEET_WORDS[cure.former_sheets]}, its slots {cure.tab_sheets * plate_mm:g} mm wide; and make the fore "
            f"tabs {cure.former_sheets * former_mm:g} mm long, so that they go right through it")


def _over_text(check: TabCheck, load_on: str, settings: FabricationSettings) -> str:
    times = f"{check.ratio:.1f}" if check.ratio >= 1.1 else f"{check.ratio:.3f}"  # never "1.0 times the limit"
    return (f"In {check.case} {load_on} carries {check.load_n:.0f} N, {times} times the limit ({check.name}, safety "
            f"factor {settings.safety_factor:g} included)")


def tab_report(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> TabReport:
    """The joint's worst check and, when it is over the limit, why the kit is not ready to build and what cures it."""
    tabs, plate = tab_checks(geometry, cases, settings), plate_checks(geometry, cases, settings)
    worst = worst_check((*tabs, *plate))
    if _passes((*tabs, *plate)):
        return TabReport(worst, None)
    sentences, has_cure = [], _passes(plate)
    if not _passes(tabs):
        cure = _cure_text(geometry, cases, settings)
        has_cure = has_cure and cure is not None
        sentences += [_over_text(worst_check(tabs), "one tab", settings),
                      cure or "No number of sheets in the tabs and the former cures it"]
    if not _passes(plate):
        sentences += [_over_text(worst_check(plate), "one plate", settings), "More sheets in the tabs do not cure that"]
    if not has_cure:
        sentences += ["Do not fly this kit"]
    return TabReport(worst, "Do not build this kit as drawn: the side plates WM-L and WM-R, which carry the wing, are "
                            f"too weak. {'. '.join(sentences)}")


def tab_note(geometry: TabGeometry, cases: Sequence[JointCase], settings: FabricationSettings) -> str:
    """The build sheet's note on the side plates: the result, and everything on this load path that is not checked."""
    report = tab_report(geometry, cases, settings)
    result = report.fault or (f"Side plates WM-L and WM-R: every check passes, the tightest at "
                              f"{report.worst.ratio:.2f} of its limit ({report.worst.name}, {report.worst.case})")
    return f"{result}. Not checked where the wing joins the pod: {'; '.join(NOT_CHECKED)}"
