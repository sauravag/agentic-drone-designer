"""The loads on the saddle that bolts the wing to a flat pod's top, and the strength checks that size it (SI).

The saddle stands on the pod's deck on two end frames, across the pod, `frame_gap_m` apart. Four vertical nylon bolts,
two in each frame and `bolt_span_m` apart across the pod, pull the frames' ledges down on the deck through large steel
washers; their nuts are held under it. The deck, its face grain along the pod, hangs on tabs in two pod formers that
stand just outside the frames. Two shear tabs in each frame's foot go down through the base and the deck, so the bolts
carry tension only.

One bolt's tension, for lift L, pitching moment M and rolling moment R about the middle of the saddle:

    T = (max(L, 0) / 2 + |M| / gap) / 2 + |R| / (2 span)

A download bears on the deck through the base, so it pulls the bolts by its moments only. It loads the deck's tabs no
more than the lift does: a down gust's load factor is always smaller than the up gust's.

Fore-and-aft load goes through one frame's shear tabs alone: only the frame it pushes inboard has deck in front of it.
Sideways load is put on one frame too, as the slots' clearance may leave the other idle, and yaw is a pair of sideways
forces a frame gap apart.

Load cases (`saddle_cases`), all of them limit loads:
- lift and download: both wings at the loads the wing-box plates take (`tubes.plate_loads`: manoeuvre, gust, hover),
  with both wings' root torque and the lift's offset from the middle of the saddle, added as magnitudes. At the angle
  of attack of the stall the lift leans forward along the pod; the wing's drag points the other way and is smaller;
- unsymmetrical lift: 100 % of one wing's lift and UNSYMMETRICAL_WING_LOAD_FRACTION of the other's, so a quarter of the
  wing's centre moment rolls the saddle, and its forward lean yaws it. The rule asks for this in the manoeuvre
  (condition A) alone; taking it on the gust's moment as well is deliberately conservative;
- lateral gust: the tail's side load, larger of its gust and its full deflection (`tail_boom`), in level flight. The
  saddle passes on the wing's share of the sideways and the yawing inertia (`yaw_inertia`);
- wingtip touching, a stand-in (WINGTIP_BASIS);
- belly landing, for EPP designs: the wing's inertia while the belly pad crushes (`foam_impact`), with friction;
- hover, with lift rotors: a rotor out while the other three give full thrust, and full roll and full pitch command (two
  rotors at full thrust, two at none), from the rotors' own positions.
No kit design carries a cruise motor on its wing; one that does needs its thrust here.

Checks (`saddle_checks`), each at its allowable over the safety factor: the bolt's thread root in tension; bearing and
shear in the frame's ledge under the washer; in the deck the nut plate's punch-through, bending from the bolt to the
former, and the tabs; the shear tabs' bearing in the base and the deck, and their own shear. Loads across a sheet's
plies use the plies' rolling shear, not the panel shear of the settings. `bolts_without_shear_tabs` says what is left
when every shear tab is lost; it is reported and refuses nothing.

`design_saddle` picks the saddle for a design, of Group 1 only: heavier ones need metal fasteners.

Not checked: creep of the nylon, the bolts' preload, fatigue, the former's wood above the deck's slots (Task 8 cuts it),
and a nose-first crash: the EPP nose block stops the pod in about 20 mm, and the wing is expected to break away.
"""

import math
from dataclasses import dataclass
from itertools import product
from typing import Final, Iterator, Literal, Optional, Sequence

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import epp_kit
from src.tools.fabrication.bolt_stock import BOLT_SIZES, LARGE_WASHERS, BoltSize
from src.tools.fabrication.fuselage_parts import mount_stations
from src.tools.fabrication.load_case_basis import (GROUND_FRICTION_COEFFICIENT, LANDING_WING_LIFT_FRACTION,
                                                   NYLON_BOLT_SHEAR_ALLOW_PA, PA66_COND_YIELD_PA,
                                                   PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA,
                                                   PLY_BENDING_RUPTURE_ALONG_GRAIN_PA, PLY_ROLLING_SHEAR_ALLOW_PA,
                                                   PLY_TENSILE_ALLOW_PA, UNSYMMETRICAL_WING_LOAD_FRACTION)
from src.tools.fabrication.spar_choice import kit_spar_torsion
from src.tools.fabrication.tail_boom import tail_panel_count, tail_panel_load_n
from src.tools.fabrication.tubes import (MIN_WEB_M, RATIO_EPS, KitUnavailable, SparPlan, plate_loads,
                                         root_torque_nm)
from src.tools.fabrication.wing_parts import socket_axis_m
from src.tools.fabrication.yaw_inertia import wing_shares, yaw_gyration
from src.tools.sizing.aero_model import helmbold_lift_slope
from src.tools.sizing.pod_shape import PodSection
from src.tools.structures.foam_impact import BELLY_SINK_MS, PAD_STROKE_FRACTION
from src.units import G0, MM_PER_M

NYLON_BOLT_GROUP: Final[int] = 1  # coordinator's ruling, 2026-12-23: nylon bolts hold the wings of Group 1 only
BOLT_SPAN_M: Final[float] = 0.080
BOLT_SPAN_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the bolts start 80 mm apart across the pod, near the widest a G1's pod takes "
    "(`max_bolt_span_m`), and move apart in 1 mm steps when that is not enough")
BOLT_SPAN_STEP_M: Final[float] = 0.001
DeckGrain = Literal["along the pod", "any"]
BOLTS_PER_FRAME: Final[int] = 2
FRAMES: Final[int] = 2
WINGS: Final[int] = 2
SHEAR_PLANES: Final[int] = 2  # a ledge shears out on both sides of its bolt
FRAME_LAYERS: Final[tuple[int, ...]] = (1, 2)  # one sheet, then a doubled frame
LEDGE_DEPTH_DIAMETERS: Final[float] = 2.0
LEDGE_DEPTH_BASIS: Final[str] = (
    "stand-in (plan, Task 7): the frame's ledge under the washer is two bolt diameters deep. The saddle's parts must "
    "cut it at least that deep")
DECK_LAYERS_MAX: Final[int] = 2  # sheets glued into one deck, all with their face grain along the pod
DECK_TABS: Final[int] = 2  # in each former
DECK_TAB_WIDTH_M: Final[float] = 0.030
DECK_TAB_BASIS: Final[str] = (
    "stand-in, 2026-12-23: two 30 mm tabs hold each end of the deck, about half the width of a G1's pod. The saddle's "
    "parts must cut them at least that wide")
SHEAR_TABS: Final[int] = 2  # in each frame's foot
SHEAR_TAB_WIDTH_M: Final[float] = 0.020
SHEAR_TAB_BASIS: Final[str] = (
    "stand-in, 2026-12-23: two 20 mm tabs side by side in each end frame's foot, between its bolts, as thick as the "
    "frame. They go through closed slots in the base and through the full thickness of the deck; a slot in the deck "
    "may be open towards the former, since the other frame's tabs carry the load in that direction")
WINGTIP_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the app has no wingtip landing case and no source for one was found. With two thirds of the "
    "weight still on the wing (LANDING_WING_LIFT_FRACTION, 14 CFR 23.473(e)), the other third rests on one wingtip, "
    "which drags at GROUND_FRICTION_COEFFICIENT. Both figures are sourced; putting them together at the tip is ours")
BENDING_FACTOR: Final[float] = 6.0  # a rectangle's outer fibre: sigma = 6 M / (b t^2)


@dataclass(frozen=True)
class SaddleCase:
    """One limit load on the saddle: the lift (negative: down), the loads along and across the pod in the plane of the
    deck, and the moments about the middle of the saddle."""

    name: str
    lift_n: float
    pitch_nm: float
    roll_nm: float
    fore_aft_n: float = 0.0
    side_n: float = 0.0
    yaw_nm: float = 0.0

    def __post_init__(self) -> None:
        if not all(map(math.isfinite, (self.lift_n, self.pitch_nm, self.roll_nm, self.fore_aft_n, self.side_n,
                                       self.yaw_nm))):
            raise ValueError(f"the saddle's {self.name} case needs finite loads: {self}")


@dataclass(frozen=True)
class SaddleGeometry:
    """The end frames' distance (centre to centre), the bolts' distance across the pod, the sheets in each frame, the
    bolt with its large washer (`bolt_stock.LARGE_WASHERS`), the width of each of a frame's SHEAR_TABS shear tabs
    (SHEAR_TAB_BASIS), and the deck's sheet and face grain, which the build sheet has to state."""

    frame_gap_m: float
    bolt_span_m: float
    frame_layers: int
    bolt: BoltSize
    shear_tab_width_m: float = SHEAR_TAB_WIDTH_M
    deck_thickness_m: float = DEFAULT_FABRICATION.sheet_for("plate").thickness_m
    deck_grain: DeckGrain = "along the pod"

    def __post_init__(self) -> None:
        distances = (self.frame_gap_m, self.bolt_span_m, self.shear_tab_width_m, self.deck_thickness_m)
        if not all(math.isfinite(d) and d > 0.0 for d in distances) or self.frame_layers < 1:
            raise ValueError(f"a saddle needs positive, finite distances and at least one frame layer: {self}")


@dataclass(frozen=True)
class SaddleCheck:
    """A check's stress over its allowable, the safety factor included (at most 1 passes), and the case it is in."""

    name: str
    ratio: float
    case: str


class SaddleRefusal(KitUnavailable):
    """No stock bolt and frame carries the wing on the saddle (`choose_saddle`)."""

    cause: Final[str] = "saddle"


# ---------------------------------------------------------------------------------------------- the loads ---
def saddle_frames_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> tuple[float, float]:
    """x of the middle of the fore and the aft end frame: where the wing box's own end formers stand
    (`mount_stations`), clear of the socket ahead and of the pin or the wing bolt behind."""
    fore, _, aft = mount_stations(layout, spar)
    half_sheet = 0.5 * settings.sheet_for("former").thickness_m
    return fore + half_sheet, aft + half_sheet


def _hover_cases(layout: AircraftLayout, thrust_n: float, middle_x_m: float) -> tuple[SaddleCase, ...]:
    """The hover cases from the rotors that give full thrust; none without lift rotors."""
    rotors = layout.rotor_positions
    if not rotors:
        return ()

    def case(name: str, running: Sequence[tuple[float, float, float]]) -> SaddleCase:
        return SaddleCase(f"hover, {name}", thrust_n * len(running),
                          thrust_n * abs(sum(x - middle_x_m for x, _, _ in running)),
                          thrust_n * abs(sum(y for _, y, _ in running)))
    centre_x = sum(x for x, _, _ in rotors) / len(rotors)
    fore, aft = [r for r in rotors if r[0] < centre_x], [r for r in rotors if r[0] >= centre_x]
    one_out = [case("one rotor out", [r for r in rotors if r is not lost]) for lost in rotors]
    pitching = [case("full pitch", pair) for pair in (fore, aft)]
    return (max(one_out, key=lambda c: c.pitch_nm), case("full roll", [r for r in rotors if r[1] > 0.0]),
            max(pitching, key=lambda c: c.pitch_nm))


def _lateral_gust(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> tuple[float, float]:
    """(sideways force, yawing moment) the saddle passes on to the wing's inertia when the tail takes its side load."""
    side_n, yaw_nm = 0.0, 0.0
    for surface in layout.tail_surfaces:
        lateral: float = abs(math.sin(math.radians(surface.dihedral_deg)))
        load_n: float = tail_panel_count(surface) * tail_panel_load_n(sizing, layout, surface, settings) * lateral
        gyration = yaw_gyration(sizing, layout, surface)
        arm_m: float = sizing.tail_arm_m if gyration is None else gyration.arm_m
        side_n, yaw_nm = side_n + load_n, yaw_nm + load_n * arm_m
    mass_share, inertia_share = wing_shares(sizing, layout)
    return side_n * mass_share, yaw_nm * inertia_share


def _belly_deceleration_ms2(sizing: SizingOutput) -> float:
    """The mean deceleration while the booked belly pad crushes by its stroke, gravity added."""
    stroke_m: float = PAD_STROKE_FRACTION * epp_kit.booked_block_sizes(sizing).pad_thickness_m
    return BELLY_SINK_MS**2 / (2.0 * stroke_m) + G0


def saddle_cases(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                 settings: FabricationSettings) -> tuple[SaddleCase, ...]:
    """The saddle's limit load cases (module docstring). The lift acts on the spar's axis: the root torque holds its
    offset from there. The loads along and across the pod act at the axis' height over the deck. In flight their moment
    from there is left out: the forward lean tips the nose down, against the lift's offset, which is much larger."""
    loads, weight_n = plate_loads(sizing, settings), sizing.mtow_kg * G0
    torque_nm: float = WINGS * root_torque_nm(  # in flight: no boom station, so no hover torque on top of a gust
        sizing.mtow_kg, layout.wing.semi_span_m, spar.joint_y_m, None, kit_spar_torsion(sizing, layout, settings),
        settings)
    axis_x_m, axis_z_m = socket_axis_m(layout, 0.0)
    middle_x_m: float = sum(saddle_frames_m(layout, spar, settings)) / FRAMES
    offset_m, height_m = abs(middle_x_m - axis_x_m), axis_z_m - 0.5 * layout.pod.height_m
    lean: float = math.sin(sizing.cl_max / helmbold_lift_slope(sizing.aspect_ratio))  # from the zero-lift angle

    def flight(name: str, lift_n: float, roll_nm: float = 0.0) -> SaddleCase:
        return SaddleCase(name, lift_n, torque_nm + abs(lift_n) * offset_m, roll_nm, fore_aft_n=abs(lift_n) * lean,
                          yaw_nm=roll_nm * lean)

    def lateral_gust() -> SaddleCase:
        side_n, yaw_nm = _lateral_gust(sizing, layout, settings)
        return SaddleCase("lateral gust", weight_n, torque_nm + weight_n * offset_m, side_n * height_m, side_n=side_n,
                          yaw_nm=yaw_nm)

    def wingtip() -> SaddleCase:
        on_tip_n: float = (1.0 - LANDING_WING_LIFT_FRACTION) * weight_n
        drag_n: float = GROUND_FRICTION_COEFFICIENT * on_tip_n
        return SaddleCase("wingtip touching", weight_n, torque_nm + weight_n * offset_m + drag_n * height_m,
                          on_tip_n * layout.wing.semi_span_m, fore_aft_n=drag_n,
                          yaw_nm=drag_n * layout.wing.semi_span_m)

    def belly_landing() -> tuple[SaddleCase, ...]:
        if not epp_kit.is_epp(sizing):
            return ()
        down_n: float = wing_shares(sizing, layout)[0] * sizing.mtow_kg * _belly_deceleration_ms2(sizing)
        drag_n: float = GROUND_FRICTION_COEFFICIENT * down_n
        return (SaddleCase("belly landing", -down_n, down_n * offset_m + drag_n * height_m, 0.0, fore_aft_n=drag_n),)
    return (flight("lift", WINGS * loads.shear_n), flight("download", -WINGS * loads.down_n),
            flight("unsymmetrical lift", (1.0 + UNSYMMETRICAL_WING_LOAD_FRACTION) * loads.shear_n,
                   (1.0 - UNSYMMETRICAL_WING_LOAD_FRACTION) * spar.centre_moment_nm),
            lateral_gust(), wingtip(), *belly_landing(),
            *_hover_cases(layout, sizing.vtol_thrust_per_motor_n, middle_x_m))


def bolt_tension_n(case: SaddleCase, geometry: SaddleGeometry) -> float:
    """The tension in the case's most loaded bolt (module docstring)."""
    frame_n: float = max(case.lift_n, 0.0) / FRAMES + abs(case.pitch_nm) / geometry.frame_gap_m
    return frame_n / BOLTS_PER_FRAME + abs(case.roll_nm) / (FRAMES * geometry.bolt_span_m)


# --------------------------------------------------------------------------------------------- the checks ---
def bolt_to_former_m(frame_layers: int, settings: FabricationSettings) -> float:
    """From the bolt's axis, in the middle of its frame, to the pod former that stands against the frame's outer face:
    the deck's bending arm. The saddle's parts must put the former there: a nut plate that has to clear it needs a notch
    in the former's lower half, below the deck."""
    return 0.5 * frame_layers * settings.sheet_for("former").thickness_m + settings.fit_clearance_m


def _deck_bending_limit_pa(grain: DeckGrain, settings: FabricationSettings) -> float:
    """What the deck may see at the limit load: with its face grain along the bending, the proportional limit or the
    rupture stress over the safety factor, whichever is lower; else the kit's strength for any grain angle."""
    if grain == "any":
        return PLY_TENSILE_ALLOW_PA / settings.safety_factor
    return min(PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA, PLY_BENDING_RUPTURE_ALONG_GRAIN_PA / settings.safety_factor)


def _tension_checks(geometry: SaddleGeometry, case: SaddleCase, settings: FabricationSettings,
                    across_plies_pa: float) -> tuple[SaddleCheck, ...]:
    """What the most loaded bolt's tension does to the bolt, the frame's ledge and the deck."""
    tension, bolt = bolt_tension_n(case, geometry), geometry.bolt
    frame_t: float = geometry.frame_layers * settings.sheet_for("former").thickness_m
    deck_t: float = geometry.deck_thickness_m
    plate_d: float = bolt.nut_plate_diameter_m
    washer_m: float = LARGE_WASHERS[bolt.name].least_diameter_m - bolt.clearance_hole_m
    ledge_m2: float = SHEAR_PLANES * LEDGE_DEPTH_DIAMETERS * bolt.diameter_m * frame_t
    bending_nm: float = tension * bolt_to_former_m(geometry.frame_layers, settings)

    def check(name: str, stress_pa: float, allowable_pa: float) -> SaddleCheck:
        return SaddleCheck(name, stress_pa * settings.safety_factor / allowable_pa, case.name)
    return (
        check("bolt tension", tension / bolt.thread_root_area_m2, PA66_COND_YIELD_PA),
        check("frame ledge bearing", tension / (washer_m * frame_t), settings.ply_bearing_allow_pa),
        check("frame ledge shear", tension / ledge_m2, settings.ply_shear_allow_pa),
        check("nut-plate punch-through", tension / (math.pi * plate_d * deck_t), across_plies_pa),
        SaddleCheck("deck bending", BENDING_FACTOR * bending_nm / (plate_d * deck_t**2)
                    / _deck_bending_limit_pa(geometry.deck_grain, settings), case.name),
        check("deck tabs in the formers", BOLTS_PER_FRAME * tension / (DECK_TABS * DECK_TAB_WIDTH_M * deck_t),
              across_plies_pa))


def _shear_tab_checks(geometry: SaddleGeometry, case: SaddleCase, settings: FabricationSettings,
                      across_plies_pa: float) -> tuple[SaddleCheck, ...]:
    """One frame's shear tabs with the whole fore-and-aft load, broadside to their sheet, and the whole sideways load
    with the yaw's, on their edges. The base is one sheet, so it bears no better than the deck."""
    tab_t: float = geometry.frame_layers * settings.sheet_for("former").thickness_m
    ply_t: float = min(settings.sheet_for("plate").thickness_m, geometry.deck_thickness_m)
    width: float = SHEAR_TABS * geometry.shear_tab_width_m
    along_n, across_n = abs(case.fore_aft_n), abs(case.side_n) + abs(case.yaw_nm) / geometry.frame_gap_m
    bearing_pa: float = max(along_n / width, across_n / (SHEAR_TABS * tab_t)) / ply_t
    shear: float = (along_n / across_plies_pa + across_n / settings.ply_shear_allow_pa) / (width * tab_t)
    return (SaddleCheck("shear-tab bearing", bearing_pa * settings.safety_factor / settings.ply_bearing_allow_pa,
                        case.name),
            SaddleCheck("shear-tab shear", shear * settings.safety_factor, case.name))


def saddle_checks(geometry: SaddleGeometry, cases: Sequence[SaddleCase],
                  settings: FabricationSettings) -> tuple[SaddleCheck, ...]:
    """Every check at its worst case."""
    if not cases:
        raise ValueError("no load case to check the saddle for")
    across_plies_pa: float = min(settings.ply_shear_allow_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    by_case = [(*_tension_checks(geometry, case, settings, across_plies_pa),
                *_shear_tab_checks(geometry, case, settings, across_plies_pa)) for case in cases]
    return tuple(max(same_check, key=lambda check: check.ratio) for same_check in zip(*by_case))


def bolts_without_shear_tabs(geometry: SaddleGeometry, cases: Sequence[SaddleCase],
                             settings: FabricationSettings) -> SaddleCheck:
    """The four bolts with every shear tab lost, in their worst case: tension and shear together at the thread root (von
    Mises), or the shank's bearing in the deck. Reported, not required. The safety factor is in the ratio: up to 1 the
    bolts alone still hold with it, and up to the factor itself they hold the limit load."""
    if not cases:
        raise ValueError("no load case to check the saddle for")
    bolt, count = geometry.bolt, FRAMES * BOLTS_PER_FRAME
    deck_t: float = geometry.deck_thickness_m

    def ratio(case: SaddleCase) -> float:
        shear_n: float = (math.hypot(case.fore_aft_n, case.side_n)
                          + abs(case.yaw_nm) / (0.5 * math.hypot(geometry.frame_gap_m, geometry.bolt_span_m))) / count
        root = math.hypot(bolt_tension_n(case, geometry) / PA66_COND_YIELD_PA,
                          shear_n / NYLON_BOLT_SHEAR_ALLOW_PA) / bolt.thread_root_area_m2
        bearing = shear_n / (bolt.diameter_m * deck_t * settings.ply_bearing_allow_pa)
        return settings.safety_factor * max(root, bearing)
    worst = max(cases, key=ratio)
    return SaddleCheck("bolts without shear tabs", ratio(worst), worst.name)


def _worst(geometry: SaddleGeometry, cases: Sequence[SaddleCase], settings: FabricationSettings) -> SaddleCheck:
    return max(saddle_checks(geometry, cases, settings), key=lambda check: check.ratio)


def max_bolt_span_m(section: PodSection, bolt: BoltSize, deck_thickness_m: float,
                    settings: FabricationSettings) -> float:
    """How far apart a pair of bolts may stand across a pod of this section (0: they do not fit). Under the deck the nut
    plates stay inside the cover, with the shear tabs between them; on top the large washer keeps a web of the frame,
    which is as wide as the pod."""
    inner = section.inset(settings.fuselage_cover_thickness_m)
    plate_top_m: float = section.half_height_m - deck_thickness_m
    plate_foot_m: float = plate_top_m - settings.sheet_for("doubler").thickness_m
    under: float = min(inner.half_width_at(z) for z in (plate_top_m, plate_foot_m)) - 0.5 * bolt.nut_plate_diameter_m
    above: float = section.half_width_m - MIN_WEB_M - 0.5 * LARGE_WASHERS[bolt.name].diameter_m
    widest: float = 2.0 * min(under, above)
    least: float = bolt.nut_plate_diameter_m + SHEAR_TABS * SHEAR_TAB_WIDTH_M + (SHEAR_TABS + 1) * MIN_WEB_M
    return widest if widest >= least else 0.0


def _ladder(frame_gap_m: float, bolt_span_m: float, settings: FabricationSettings,
            section: Optional[PodSection]) -> Iterator[SaddleGeometry]:
    """The saddles to try, in order: bolt sizes, then doubled frames, then the bolts further apart, then a thicker deck:
    a thicker sheet from stock, or two of the deck's own glued together, as the firewall's are. Each bolt size stands no
    further apart than its own nut plates have room for."""
    deck_m: float = settings.sheet_for("plate").thickness_m
    thicker = {sheet.thickness_m for sheet in settings.sheets if sheet.thickness_m > deck_m}
    for deck in sorted({deck_m, DECK_LAYERS_MAX * deck_m, *thicker}):
        widest = {bolt.name: bolt_span_m if section is None else max_bolt_span_m(section, bolt, deck, settings)
                  for bolt in BOLT_SIZES}
        steps = math.ceil(max(0.0, max(widest.values()) - bolt_span_m) / BOLT_SPAN_STEP_M)
        for step, layers, bolt in product(range(steps + 1), FRAME_LAYERS, BOLT_SIZES):
            span, room = bolt_span_m + step * BOLT_SPAN_STEP_M, widest[bolt.name]
            if room > 0.0 and (step == 0 or span - BOLT_SPAN_STEP_M < room):  # else tried at its widest already
                yield SaddleGeometry(frame_gap_m, min(span, room), layers, bolt, deck_thickness_m=deck)


def choose_saddle(frame_gap_m: float, bolt_span_m: float, cases: Sequence[SaddleCase], settings: FabricationSettings,
                  section: Optional[PodSection] = None) -> SaddleGeometry:
    """The first saddle of `_ladder` that passes every check in every case: the smallest bolt that does, with single
    frames, else doubled ones; then, within the pod's `section` when it is given, with the bolts further apart; then on
    a thicker deck. `SaddleRefusal` when none does: it names the check and the case that stop the nearest."""
    SaddleGeometry(frame_gap_m, bolt_span_m, 1, BOLT_SIZES[0])  # refuses distances that are no distances
    ladder = tuple(_ladder(frame_gap_m, bolt_span_m, settings, section))
    if not ladder:
        raise SaddleRefusal("wing saddle: no room for its bolts and their nut plates across the pod's top")
    for geometry in ladder:
        if _worst(geometry, cases, settings).ratio <= 1.0 + RATIO_EPS:
            return geometry
    nearest = min(ladder, key=lambda geometry: _worst(geometry, cases, settings).ratio)
    check = _worst(nearest, cases, settings)
    tension_n: float = bolt_tension_n(next(case for case in cases if case.name == check.case), nearest)
    raise SaddleRefusal(
        f"wing saddle: no nylon bolt up to {BOLT_SIZES[-1].name}, with single or doubled frames and the bolts up to "
        f"{max(g.bolt_span_m for g in ladder) * MM_PER_M:.0f} mm apart, carries the wing; the nearest, "
        f"{nearest.bolt.name} with {'single' if nearest.frame_layers == 1 else 'doubled'} frames on a "
        f"{nearest.deck_thickness_m * MM_PER_M:.0f} mm deck, reaches "
        f"{check.ratio:.2f} times its limit in {check.name} ({check.case}, {tension_n:.0f} N a bolt)")


def design_saddle(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                  settings: FabricationSettings) -> SaddleGeometry:
    """The saddle of a design (`choose_saddle` on its own loads, frames and pod). Refused above Group 1."""
    fore, aft = saddle_frames_m(layout, spar, settings)
    cases = saddle_cases(sizing, layout, spar, settings)
    if sizing.dod_group > NYLON_BOLT_GROUP:
        largest = BOLT_SIZES[-1]
        worst_n = max(bolt_tension_n(case, SaddleGeometry(aft - fore, BOLT_SPAN_M, 1, largest)) for case in cases)
        holds_n = largest.thread_root_area_m2 * PA66_COND_YIELD_PA / settings.safety_factor
        raise SaddleRefusal(
            f"wing saddle: its nylon bolts are for Group {NYLON_BOLT_GROUP} aircraft only, and this one is Group "
            f"{sizing.dod_group} ({sizing.mtow_kg:.1f} kg): a bolt would take about {worst_n:.0f} N and the largest, "
            f"{largest.name}, holds {holds_n:.0f} N. It needs metal fasteners, which the kit does not have")
    return choose_saddle(aft - fore, BOLT_SPAN_M, cases, settings, layout.pod.min_section(fore, aft))
