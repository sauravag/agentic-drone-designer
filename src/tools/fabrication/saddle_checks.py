"""The loads on the saddle that bolts the wing to a flat pod's top, the layout that fits across the pod, and the
strength checks that size it (SI). A bolted saddle has no known example on a comparable aircraft, so every ratio must stay
within RATIO_LIMIT, and the build sheet asks for a load test.

The layout, from the wing down:
- The wing's side plates stand at the pod's sides, 3 mm sheets, each with its end tabs in an end frame fore and aft.
- An end frame is two 3 mm sheets across the whole pod, held apart by plywood spacers (FRAME_SLITS_M). The two bolts of
  the frame stand between the sheets, so no hole cuts them. A large steel washer under each head bears on the edges of
  both sheets, in a notch open at the top. The frame bends between side plate and bolt over the depth left under the
  washer.
- The frames stand on the deck: one to three 3 mm sheets glued, face grain along the pod. Each sheet of a frame has one
  shear tab in its middle, down through the deck, so the bolts carry tension only.
- Under the deck a second large steel washer spreads the nut's push; a plywood ring (`nut_ring_diameter_m`) holds washer
  and nut. The nut never bears on wood.
- Just outside each frame stands a pod former. A deck tab centred on each bolt goes through a closed slot in it. The
  wood above the slot (`former_head_m`) and beside it (`former_post_m`) holds the deck down.

One bolt's tension, for lift L, pitching moment M and rolling moment R about the middle of the saddle:

    T = (max(L, 0) / 2 + |M| / gap) / 2 + |R| / (2 span)

A download bears on the deck through the frames, so it pulls the bolts by its moments only. It loads the deck's tabs no
more than the lift does: a down gust's load factor is always smaller than the up gust's.

Fore-and-aft load goes through one shear tab alone, as the slots' clearance may leave the others idle, and only the
frame it pushes inboard has deck in front of it. Sideways load is put on one frame too, on both its sheets, which are
glued together; yaw is a pair of sideways forces a frame gap apart.

Load cases (`saddle_cases`), all of them limit loads:
- lift and download: both wings at the loads the wing-box plates take (`tubes.plate_loads`: manoeuvre, gust, hover),
  with both wings' root torque and the lift's offset from the middle of the saddle, added as magnitudes. At the angle of
  attack of the stall the lift leans forward along the pod; the wing's drag points the other way and is smaller;
- unsymmetrical lift: 100 % of one wing's lift and UNSYMMETRICAL_WING_LOAD_FRACTION of the other's, so a quarter of the
  wing's centre moment rolls the saddle, and its forward lean yaws it. The rule asks for this in the manoeuvre
  (condition A) alone; taking it on the gust's moment as well is deliberately conservative;
- lateral gust: the tail's side load, larger of its gust and its full deflection (`tail_boom`), in level flight. The
  saddle passes on the wing's share of the sideways and the yawing inertia (`yaw_inertia`);
- wingtip touching, a stand-in (WINGTIP_BASIS);
- belly landing, for EPP designs: the wing's inertia while the belly pad crushes (`foam_impact`), with friction;
- hover, with lift rotors: a rotor out while the other three give full thrust, and full roll and full pitch command (two
  rotors at full thrust, two at none), from the rotors' own positions. No kit design carries a cruise motor on its wing;
  one that does needs its thrust here.

`choose_saddle` finds the layout: the thinnest deck, then the smallest bolt, whose best bolt spacing passes every check
(`saddle_checks`) in every case. `design_saddle` does it for a design, of Group 1 only: heavier ones need metal
fasteners. `bolts_without_shear_tabs` says what is left when every shear tab is lost; it is reported and refuses
nothing.

Shear across a sheet's plies and in a beam is taken at its peak, 1.5 times the average of a rectangle, because the
allowables are material strengths. Loads across the plies use their rolling shear, not the panel shear of the settings.

NOT_CHECKED lists what no check covers.
"""

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Iterator, Literal, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.clearances import BOLT_THREAD_MARGIN_M
from src.tools.fabrication import epp_kit
from src.tools.fabrication.bolt_stock import LARGE_WASHERS, M4, M5, NUT_PLATE_RIM_M, BoltSize
from src.tools.fabrication.fuselage_parts import mount_stations
from src.tools.fabrication.load_case_basis import (GROUND_FRICTION_COEFFICIENT, LANDING_WING_LIFT_FRACTION,
                                                   NYLON_BOLT_SHEAR_ALLOW_PA, PA66_COND_YIELD_PA,
                                                   PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA,
                                                   PLY_BENDING_RUPTURE_ALONG_GRAIN_PA, PLY_COMPRESSION_ALLOW_PA,
                                                   PLY_FACE_CRUSH_ALLOW_PA, PLY_ROLLING_SHEAR_ALLOW_PA,
                                                   PLY_TENSILE_ALLOW_PA, UNSYMMETRICAL_WING_LOAD_FRACTION)
from src.tools.fabrication.spar_choice import kit_spar_torsion
from src.tools.fabrication.tail_boom import tail_panel_count, tail_panel_load_n
from src.tools.fabrication.tubes import (FIT_EPS_M, MIN_WEB_M, RATIO_EPS, KitUnavailable, SparPlan,
                                         plate_loads, root_torque_nm)
from src.tools.fabrication.wing_parts import socket_axis_m
from src.tools.fabrication.yaw_inertia import wing_shares, yaw_gyration
from src.tools.sizing.aero_model import helmbold_lift_slope
from src.tools.sizing.pod_shape import PodSection, PodShape
from src.tools.structures.foam_impact import BELLY_SINK_MS, PAD_STROKE_FRACTION
from src.units import G0, MM_PER_M

NYLON_BOLT_GROUP: Final[int] = 1  # coordinator's ruling, 2026-12-23: nylon bolts hold the wings of Group 1 only
RATIO_LIMIT: Final[float] = 0.85
RATIO_LIMIT_BASIS: Final[str] = (
    "coordinator's ruling, 2026-12-23: every ratio stays at or under 0.85, the safety factor already in it, because "
    "the joint has no known example")
SADDLE_BOLTS: Final[tuple[BoltSize, ...]] = (M4, M5)
SADDLE_BOLTS_BASIS: Final[str] = (
    "coordinator's ruling, 2026-12-23: M4 is the smallest, since nylon weakens when hot and no figure for that is "
    "sourced")
DeckGrain = Literal["along the pod", "any"]
BOLTS_PER_FRAME: Final[int] = 2
FRAMES: Final[int] = 2
WINGS: Final[int] = 2
FRAME_SHEETS: Final[int] = 2  # in each end frame, the bolts between them
FRAME_SLITS_M: Final[Mapping[str, float]] = MappingProxyType({"M4": 0.0045, "M5": 0.006})
FRAME_SLITS_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the two sheets of an end frame are held apart by spacers from the kit's own plywood, just "
    "wide enough for the bolt's clearance hole: 3 + 1.5 mm for the M4's 4.5, 3 + 3 mm for the M5's 5.5")
FRAME_DEPTH_MIN_DIAMETERS: Final[float] = 2.0
FRAME_DEPTH_BASIS: Final[str] = (
    "stand-in (plan, Task 7): the frame is at least two bolt diameters deep under the washer; its bending usually "
    "asks for more")
CUT_STEP_M: Final[float] = 0.0005  # depths are rounded up and widths down to half a millimetre
BOLT_SPAN_STEP_M: Final[float] = 0.001
DECK_LAYERS_MAX: Final[int] = 3  # sheets glued into one deck, all with their face grain along the pod
SHEAR_TAB_WIDTH_M: Final[float] = 0.030
SHEAR_TAB_BASIS: Final[str] = (
    "stand-in, 2026-12-23: one 30 mm tab in the middle of each sheet's foot, between the two nut rings, as thick as "
    "the sheet. It goes through the full thickness of the deck in a closed slot")
WIDER_POD_MAX_M: Final[float] = 0.080  # how much wider a refusal looks for a pod that would do
PEAK_SHEAR: Final[float] = 1.5  # a rectangle's greatest shear stress over its average, V Q / (I b)
NOT_CHECKED: Final[tuple[str, ...]] = (
    "nylon hotter than 23 °C, its creep and the bolts' preload", "fatigue",
    "glue lines, those of a laminated deck and of the frames' spacers included",
    "the side plates' tabs in the end frames", "the formers' joint to the pod's shell",
    "the steel washers' own bending across the frames' slit",
    "the aileron case of 14 CFR 23.349(b)",
    "a nose-first crash: the EPP nose block stops the pod in about 20 mm, and the wing is expected to break away")
WINGTIP_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the app has no wingtip landing case and no source for one was found. With two thirds of the "
    "weight still on the wing (LANDING_WING_LIFT_FRACTION, 14 CFR 23.473(e)), the other third rests on one wingtip, "
    "which drags at GROUND_FRICTION_COEFFICIENT. Both figures are sourced; putting them together at the tip is ours")
BENDING_FACTOR: Final[float] = 6.0  # a rectangle's outer fibre: sigma = 6 M / (b t^2)
UNIFORM_LOAD_FACTOR: Final[float] = 8.0  # the middle of a beam under an even load W: M = W L / 8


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
class SaddleSeat:
    """Where a saddle stands: the pod's section under both its frames, and the height from the deck to the spar's axis,
    which is all the depth the end frames and the formers' heads may take."""

    section: PodSection
    headroom_m: float


@dataclass(frozen=True)
class SaddleGeometry:
    """All that the kit needs to draw the saddle (module docstring). Distances are between centre lines."""

    frame_gap_m: float  # between the end frames, along the pod
    bolt_span_m: float  # between a frame's two bolts, across the pod
    bolt: BoltSize
    plate_span_m: float  # between the side plates' middles
    frame_depth_m: float  # of both sheets, from the deck to the washer
    deck_thickness_m: float
    deck_tab_width_m: float  # one tab centred on each bolt, in each former
    former_head_m: float  # wood over a former's slots
    former_post_m: float  # wood beside them, outside each and on both sides of the middle
    shear_tab_width_m: float = SHEAR_TAB_WIDTH_M
    deck_grain: DeckGrain = "along the pod"

    def __post_init__(self) -> None:
        distances = (self.frame_gap_m, self.bolt_span_m, self.plate_span_m, self.frame_depth_m, self.deck_thickness_m,
                     self.deck_tab_width_m, self.former_head_m, self.former_post_m, self.shear_tab_width_m)
        is_cut: bool = self.deck_tab_width_m <= self.bolt.clearance_hole_m  # the deck's tab, by its bolt's hole
        if is_cut or not all(math.isfinite(d) and d > 0.0 for d in distances):
            raise ValueError(f"a saddle needs positive, finite distances, and deck tabs wider than its holes: {self}")

    @property
    def depth_below_top_m(self) -> float:
        """From the pod's top to the end of a bolt: the deck, the washer, the nut and the thread past it."""
        return (self.deck_thickness_m + LARGE_WASHERS[self.bolt.name].thickness_m + self.bolt.nut_height_m
                + BOLT_THREAD_MARGIN_M)


@dataclass(frozen=True)
class SaddleCheck:
    """A check's stress over its allowable, the safety factor included, the case it is in and the load behind it."""

    name: str
    ratio: float
    case: str
    load_n: float
    load_on: str = "a bolt"


class SaddleRefusal(KitUnavailable):
    """No stock bolt and frame carries the wing on the saddle (`choose_saddle`)."""

    cause: Final[str] = "saddle"


# ---------------------------------------------------------------------------------------------- the loads ---
def pair_half_thickness_m(settings: FabricationSettings) -> float:
    """Half an end frame along the pod, with the widest slit: the bolts' lines do not move with the bolt's size."""
    return 0.5 * max(FRAME_SLITS_M.values()) + settings.sheet_for("former").thickness_m


def saddle_frames_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> tuple[float, float]:
    """x of the bolts' line in the fore and the aft end frame. Their inner faces stay where the round pod's wing box has
    them (`mount_stations`): clear of the socket, and behind the pin or the wing bolt."""
    fore, _, aft = mount_stations(layout, spar)
    half_pair = pair_half_thickness_m(settings)
    return fore + settings.sheet_for("former").thickness_m - half_pair, aft + half_pair


def saddle_band_m(frames_m: tuple[float, float], settings: FabricationSettings) -> tuple[float, float]:
    """What the saddle needs of the pod's length: both end frames and the formers outside them."""
    reach: float = pair_half_thickness_m(settings) + settings.fit_clearance_m + settings.sheet_for("former").thickness_m
    return frames_m[0] - reach, frames_m[1] + reach


def stands_on_full_section(pod: PodShape, frames_m: tuple[float, float], settings: FabricationSettings) -> bool:
    """Whether the saddle and its two formers stand where the pod has its full width and height."""
    (first, last), (start, end) = saddle_band_m(frames_m, settings), pod.constant_section_m
    return start - FIT_EPS_M <= first and last <= end + FIT_EPS_M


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


def _bolt_shares_n(case: SaddleCase, frame_gap_m: float, bolt_span_m: float) -> tuple[float, float]:
    """(from lift and pitch, from roll) of the tension in the case's most loaded bolt."""
    frame_n: float = max(case.lift_n, 0.0) / FRAMES + abs(case.pitch_nm) / frame_gap_m
    return frame_n / BOLTS_PER_FRAME, abs(case.roll_nm) / (FRAMES * bolt_span_m)


def bolt_tension_n(case: SaddleCase, geometry: SaddleGeometry) -> float:
    """The tension in the case's most loaded bolt (module docstring)."""
    return sum(_bolt_shares_n(case, geometry.frame_gap_m, geometry.bolt_span_m))


def _plate_pull_n(case: SaddleCase, frame_gap_m: float, bolt_span_m: float, plate_span_m: float) -> float:
    """What the more loaded side plate pulls up on its end of a frame; it stands further out than the bolts."""
    even, roll = _bolt_shares_n(case, frame_gap_m, bolt_span_m)
    return even + roll * bolt_span_m / plate_span_m


# --------------------------------------------------------------------------------------------- the checks ---
def nut_ring_diameter_m(bolt: BoltSize) -> float:
    """The plywood ring under the deck that holds the large washer and, in a hexagon, the nut."""
    return LARGE_WASHERS[bolt.name].diameter_m + 2.0 * NUT_PLATE_RIM_M


def bolt_to_former_m(bolt: BoltSize, settings: FabricationSettings) -> float:
    """From the bolt's axis to the near face of the pod former outside its frame. The parts must put it there."""
    return 0.5 * FRAME_SLITS_M[bolt.name] + settings.sheet_for("former").thickness_m + settings.fit_clearance_m


def _deck_arm_m(bolt: BoltSize, settings: FabricationSettings) -> float:
    """The deck's bending arm: from the bolt to the middle of the former that holds its tab."""
    return bolt_to_former_m(bolt, settings) + 0.5 * settings.sheet_for("former").thickness_m


def _washer_on_frame_m2(bolt: BoltSize, settings: FabricationSettings) -> float:
    """Where a large washer of the least size, over the slit, covers the edges of the frame's two sheets."""
    radius: float = 0.5 * LARGE_WASHERS[bolt.name].least_diameter_m

    def half_segment(x: float) -> float:  # the area of the half disc between its middle and x
        x = min(x, radius)
        return x * math.sqrt(radius**2 - x**2) + radius**2 * math.asin(x / radius)
    inner: float = 0.5 * FRAME_SLITS_M[bolt.name]
    outer: float = inner + settings.sheet_for("former").thickness_m
    return FRAME_SHEETS * (half_segment(outer) - half_segment(inner))


def _edgewise_bending_limit_pa(settings: FabricationSettings) -> float:
    """A sheet bent in its own plane, its grain at any angle: the lower of its tension and its compression strength."""
    return min(PLY_TENSILE_ALLOW_PA, PLY_COMPRESSION_ALLOW_PA) / settings.safety_factor


def _deck_bending_limit_pa(grain: DeckGrain, settings: FabricationSettings) -> float:
    """What the deck may see at the limit load: with its face grain along the bending, the proportional limit or the
    rupture stress over the safety factor, whichever is lower; else the kit's strength for any grain angle."""
    if grain == "any":
        return PLY_TENSILE_ALLOW_PA / settings.safety_factor
    return min(PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA, PLY_BENDING_RUPTURE_ALONG_GRAIN_PA / settings.safety_factor)


def _tension_checks(geometry: SaddleGeometry, case: SaddleCase, settings: FabricationSettings,
                    across_plies_pa: float) -> tuple[SaddleCheck, ...]:
    """What the most loaded bolt does to itself, to the deck and to the former over the deck's tab."""
    tension, bolt, factor = bolt_tension_n(case, geometry), geometry.bolt, settings.safety_factor
    washer_m, deck_t = LARGE_WASHERS[bolt.name].least_diameter_m, geometry.deck_thickness_m
    former_t, tab_m = settings.sheet_for("former").thickness_m, geometry.deck_tab_width_m
    # the tab holds over its own width, or over what the washer's load spreads to on the way, at 45 degrees
    holding_m: float = min(tab_m, washer_m + 2.0 * _deck_arm_m(bolt, settings))
    bending_pa: float = (BENDING_FACTOR * tension * _deck_arm_m(bolt, settings)
                         / ((holding_m - bolt.clearance_hole_m) * deck_t**2))
    head_pa: float = (BENDING_FACTOR * tension * tab_m / UNIFORM_LOAD_FACTOR / (former_t * geometry.former_head_m**2))
    washer_m2: float = 0.25 * math.pi * (washer_m**2 - bolt.clearance_hole_m**2)

    def check(name: str, ratio: float) -> SaddleCheck:
        return SaddleCheck(name, ratio, case.name, tension)
    return (
        check("bolt tension", tension / bolt.thread_root_area_m2 * factor / PA66_COND_YIELD_PA),
        check("frame bearing under the washer",
              tension / _washer_on_frame_m2(bolt, settings) * factor / settings.ply_bearing_allow_pa),
        check("deck crushing under the nut's washer", tension / washer_m2 * factor / PLY_FACE_CRUSH_ALLOW_PA),
        check("nut-washer punch-through",
              PEAK_SHEAR * tension / (math.pi * washer_m * deck_t) * factor / across_plies_pa),
        check("deck bending", bending_pa / _deck_bending_limit_pa(geometry.deck_grain, settings)),
        check("deck tabs in the formers", PEAK_SHEAR * tension / (holding_m * deck_t) * factor / across_plies_pa),
        check("former over the deck's tabs", head_pa / _edgewise_bending_limit_pa(settings)),
        check("former beside the deck's tabs",
              0.5 * tension / (former_t * geometry.former_post_m) * factor / PLY_TENSILE_ALLOW_PA))


def _frame_checks(geometry: SaddleGeometry, case: SaddleCase, settings: FabricationSettings) -> tuple[SaddleCheck, ...]:
    """An end frame as a beam: the side plate pulls its end up, the bolt further in holds it down."""
    pull_n: float = _plate_pull_n(case, geometry.frame_gap_m, geometry.bolt_span_m, geometry.plate_span_m)
    sheets_t: float = FRAME_SHEETS * settings.sheet_for("former").thickness_m
    bending_nm: float = pull_n * 0.5 * abs(geometry.plate_span_m - geometry.bolt_span_m)
    bending_pa: float = BENDING_FACTOR * bending_nm / (sheets_t * geometry.frame_depth_m**2)
    shear_pa: float = PEAK_SHEAR * pull_n / (sheets_t * geometry.frame_depth_m)
    return (SaddleCheck("frame bending", bending_pa / _edgewise_bending_limit_pa(settings), case.name, pull_n,
                        "a side plate's end"),
            SaddleCheck("frame shear", shear_pa * settings.safety_factor / settings.ply_shear_allow_pa, case.name,
                        pull_n, "a side plate's end"))


def _shear_tab_checks(geometry: SaddleGeometry, case: SaddleCase, settings: FabricationSettings,
                      across_plies_pa: float) -> tuple[SaddleCheck, ...]:
    """One shear tab with the whole fore-and-aft load, broadside to its sheet, and one frame's two tabs with the whole
    sideways load and the yaw's, on their edges."""
    tab_t: float = settings.sheet_for("former").thickness_m
    width: float = geometry.shear_tab_width_m
    along_n, across_n = abs(case.fore_aft_n), abs(case.side_n) + abs(case.yaw_nm) / geometry.frame_gap_m
    broadside, edgewise = along_n / width, across_n / (FRAME_SHEETS * tab_t)
    load_n, load_on = (along_n, "one shear tab") if broadside > edgewise else (across_n, "one frame's shear tabs")
    bearing: float = max(broadside, edgewise) / geometry.deck_thickness_m / settings.ply_bearing_allow_pa
    shear: float = PEAK_SHEAR * (along_n / across_plies_pa + across_n / (FRAME_SHEETS * settings.ply_shear_allow_pa)
                                 ) / (width * tab_t)
    return tuple(SaddleCheck(name, ratio * settings.safety_factor, case.name, load_n, load_on)
                 for name, ratio in (("shear-tab bearing", bearing), ("shear-tab shear", shear)))


def saddle_checks(geometry: SaddleGeometry, cases: Sequence[SaddleCase],
                  settings: FabricationSettings) -> tuple[SaddleCheck, ...]:
    """Every check at its worst case."""
    if not cases:
        raise ValueError("no load case to check the saddle for")
    across_plies_pa: float = min(settings.ply_shear_allow_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    by_case = [(*_tension_checks(geometry, case, settings, across_plies_pa), *_frame_checks(geometry, case, settings),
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
    return SaddleCheck("bolts without shear tabs", ratio(worst), worst.name, bolt_tension_n(worst, geometry))


def _worst(geometry: SaddleGeometry, cases: Sequence[SaddleCase], settings: FabricationSettings) -> SaddleCheck:
    return max(saddle_checks(geometry, cases, settings), key=lambda check: check.ratio)


# --------------------------------------------------------------------------------------------- the layout ---
def _up(length_m: float) -> float:
    """Rounded up to CUT_STEP_M."""
    return math.ceil(length_m / CUT_STEP_M - FIT_EPS_M) * CUT_STEP_M


def _laid_out(frame_gap_m: float, bolt_span_m: float, bolt: BoltSize, deck_m: float, section: PodSection,
              cases: Sequence[SaddleCase], settings: FabricationSettings) -> Optional[SaddleGeometry]:
    """The saddle with its bolts here, its depths and widths cut for RATIO_LIMIT; None where the parts do not fit side
    by side across the pod with MIN_WEB_M of wood between them."""
    former_t, plate_t = settings.sheet_for("former").thickness_m, settings.sheet_for("plate").thickness_m
    plate_span: float = 2.0 * section.half_width_m - plate_t
    tension: float = max(sum(_bolt_shares_n(case, frame_gap_m, bolt_span_m)) for case in cases)
    pull: float = max(_plate_pull_n(case, frame_gap_m, bolt_span_m, plate_span) for case in cases)
    bent_pa: float = RATIO_LIMIT * _edgewise_bending_limit_pa(settings)
    post: float = max(MIN_WEB_M, _up(0.5 * tension * settings.safety_factor
                                     / (former_t * RATIO_LIMIT * PLY_TENSILE_ALLOW_PA)))
    inside: float = section.inset(settings.fuselage_cover_thickness_m).half_width_at(section.half_height_m - deck_m)
    at, washer_m, ring = 0.5 * bolt_span_m, LARGE_WASHERS[bolt.name].diameter_m, 0.5 * nut_ring_diameter_m(bolt)
    if (at + ring > inside - post + FIT_EPS_M or at - ring < 0.5 * SHEAR_TAB_WIDTH_M + MIN_WEB_M - FIT_EPS_M
            or at + 0.5 * washer_m + MIN_WEB_M > section.half_width_m - 2.0 * plate_t + FIT_EPS_M):
        return None  # the nut's ring in the cover or on a shear tab, or the head's washer on the side plate's boss
    spread: float = LARGE_WASHERS[bolt.name].least_diameter_m + 2.0 * _deck_arm_m(bolt, settings)
    tab: float = math.floor(min(_up(spread), 2.0 * (inside - post - at), 2.0 * (at - post)) / CUT_STEP_M) * CUT_STEP_M
    if tab < bolt.clearance_hole_m + 2.0 * MIN_WEB_M:
        return None
    sheets_t: float = FRAME_SHEETS * former_t
    depth: float = max(
        FRAME_DEPTH_MIN_DIAMETERS * bolt.diameter_m,
        math.sqrt(BENDING_FACTOR * pull * 0.5 * abs(plate_span - bolt_span_m) / (sheets_t * bent_pa)),
        PEAK_SHEAR * pull * settings.safety_factor / (sheets_t * RATIO_LIMIT * settings.ply_shear_allow_pa))
    head: float = max(2.0 * MIN_WEB_M, math.sqrt(BENDING_FACTOR * tension * tab / UNIFORM_LOAD_FACTOR
                                                 / (former_t * bent_pa)))
    return SaddleGeometry(frame_gap_m, bolt_span_m, bolt, plate_span, _up(depth), deck_m, tab, _up(head), post)


def _candidates(frame_gap_m: float, section: PodSection, cases: Sequence[SaddleCase],
                settings: FabricationSettings) -> Iterator[tuple[SaddleGeometry, ...]]:
    """The layouts that fit, in groups to try in turn: the thinnest deck first (one to DECK_LAYERS_MAX of its own sheet
    glued, or a thicker sheet from stock), then the smallest bolt; in a group every bolt spacing."""
    sheet_m: float = settings.sheet_for("plate").thickness_m
    thicker = {stock.thickness_m for stock in settings.sheets if stock.thickness_m > sheet_m}
    steps: int = math.floor(2.0 * section.half_width_m / BOLT_SPAN_STEP_M)
    for deck in sorted({*(layers * sheet_m for layers in range(1, DECK_LAYERS_MAX + 1)), *thicker}):
        for bolt in SADDLE_BOLTS:
            laid = (_laid_out(frame_gap_m, step * BOLT_SPAN_STEP_M, bolt, deck, section, cases, settings)
                    for step in range(steps, 0, -1))
            yield tuple(geometry for geometry in laid if geometry is not None)


def _first_that_passes(frame_gap_m: float, seat: SaddleSeat, cases: Sequence[SaddleCase],
                       settings: FabricationSettings) -> tuple[Optional[SaddleGeometry], tuple[SaddleGeometry, ...]]:
    """(the first group's best layout that passes, or None; every layout that fits across the pod)."""
    seen: list[SaddleGeometry] = []
    for group in _candidates(frame_gap_m, seat.section, cases, settings):
        seen.extend(group)
        low = [g for g in group if max(g.frame_depth_m, g.former_head_m) <= seat.headroom_m + FIT_EPS_M]
        if low:
            best = min(low, key=lambda g: _worst(g, cases, settings).ratio)
            if _worst(best, cases, settings).ratio <= RATIO_LIMIT + RATIO_EPS:
                return best, tuple(seen)
    return None, tuple(seen)


def _wider_pod_text(frame_gap_m: float, seat: SaddleSeat, cases: Sequence[SaddleCase],
                    settings: FabricationSettings) -> str:
    """The narrowest wider pod, to the millimetre, that takes a saddle for the same loads."""
    width_m, height_m = 2.0 * seat.section.half_width_m, 2.0 * seat.section.half_height_m
    first: int = math.floor(width_m * MM_PER_M + FIT_EPS_M) + 1
    for width_mm in range(first, first + round(WIDER_POD_MAX_M * MM_PER_M)):
        section = PodShape.flat(width_mm / MM_PER_M, height_m, height_m).full_section
        if _first_that_passes(frame_gap_m, SaddleSeat(section, seat.headroom_m), cases, settings)[0] is not None:
            return f"a pod {width_mm} mm wide takes one"
    return f"nor does a pod up to {first - 1 + WIDER_POD_MAX_M * MM_PER_M:.0f} mm wide take one"


def choose_saddle(frame_gap_m: float, seat: SaddleSeat, cases: Sequence[SaddleCase],
                  settings: FabricationSettings) -> SaddleGeometry:
    """The saddle for these loads on this pod: of the first group of `_candidates` that has one within RATIO_LIMIT, the
    layout with the most to spare. `SaddleRefusal` when there is none: it names the check, the case and its load, or the
    depth the frames lack under the wing, and the width of pod that would do."""
    distances = (frame_gap_m, seat.section.half_width_m, seat.headroom_m)
    if not all(math.isfinite(d) and d > 0.0 for d in distances):
        raise ValueError(f"a saddle needs a positive, finite frame gap, pod and headroom, got {distances}")
    if not cases:
        raise ValueError("no load case to size the saddle for")
    found, seen = _first_that_passes(frame_gap_m, seat, cases, settings)
    if found is not None:
        return found
    head = f"wing saddle: no bolted layout fits a {2.0 * seat.section.half_width_m * MM_PER_M:.0f} mm wide pod"
    wider = _wider_pod_text(frame_gap_m, seat, cases, settings)
    if not seen:
        raise SaddleRefusal(f"{head}: two bolts, their nuts and the shear tabs do not go side by side; {wider}")
    strong = [g for g in seen if _worst(g, cases, settings).ratio <= RATIO_LIMIT + RATIO_EPS]
    if strong:
        needed_m: float = min(max(g.frame_depth_m, g.former_head_m) for g in strong)
        raise SaddleRefusal(f"{head} under this wing: its end frames would be {needed_m * MM_PER_M:.1f} mm deep, and "
                            f"the spar's axis is only {seat.headroom_m * MM_PER_M:.1f} mm above the deck; {wider}")
    nearest = min(seen, key=lambda g: _worst(g, cases, settings).ratio)
    check = _worst(nearest, cases, settings)
    raise SaddleRefusal(
        f"{head}: the nearest, four {nearest.bolt.name} bolts on a {nearest.deck_thickness_m * MM_PER_M:.0f} mm deck, "
        f"reaches {check.ratio:.2f} of its strength in {check.name}, over the {RATIO_LIMIT:.2f} allowed ({check.case}, "
        f"{check.load_n:.0f} N on {check.load_on}); {wider}")


def _group_refusal(sizing: SizingOutput, frame_gap_m: float, plate_span_m: float, cases: Sequence[SaddleCase],
                   settings: FabricationSettings) -> SaddleRefusal:
    largest = SADDLE_BOLTS[-1]
    worst_n: float = max(sum(_bolt_shares_n(case, frame_gap_m, plate_span_m)) for case in cases)  # as wide as can be
    holds_n: float = largest.thread_root_area_m2 * PA66_COND_YIELD_PA / settings.safety_factor
    return SaddleRefusal(
        f"wing saddle: its nylon bolts are for Group {NYLON_BOLT_GROUP} aircraft only, and this one is Group "
        f"{sizing.dod_group} ({sizing.mtow_kg:.1f} kg): a bolt would take at least {worst_n:.0f} N and the largest, "
        f"{largest.name}, holds {holds_n:.0f} N. It needs metal fasteners, which the kit does not have")


def design_saddle(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                  settings: FabricationSettings) -> SaddleGeometry:
    """The saddle of a design: `choose_saddle` on its own loads, frames, pod and wing height. Refused above Group 1, and
    where the frames leave the pod's full section; so one section serves both frames."""
    frames = saddle_frames_m(layout, spar, settings)
    gap_m: float = frames[1] - frames[0]
    cases = saddle_cases(sizing, layout, spar, settings)
    if sizing.dod_group > NYLON_BOLT_GROUP:
        raise _group_refusal(sizing, gap_m, layout.pod.width_m, cases, settings)
    if not stands_on_full_section(layout.pod, frames, settings):
        (first, last), (start, end) = saddle_band_m(frames, settings), layout.pod.constant_section_m
        raise SaddleRefusal(
            f"wing saddle: at {first * MM_PER_M:.0f}-{last * MM_PER_M:.0f} mm from the nose it does not stand on the "
            f"pod's full section, which runs from {start * MM_PER_M:.0f} to {end * MM_PER_M:.0f} mm; move the wing or "
            f"lengthen the pod")
    headroom_m: float = socket_axis_m(layout, 0.0)[1] - 0.5 * layout.pod.height_m
    return choose_saddle(gap_m, SaddleSeat(layout.pod.full_section, headroom_m), cases, settings)
