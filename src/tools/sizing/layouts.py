"""Airframe layout specs: the structural choices that differ between layouts (tail, booms, propeller, wing)."""

import math
from dataclasses import dataclass
from typing import Final, Literal, Optional

from src.schemas.knobs import DEFAULT_TAIL_ARM_CHORDS
from src.tools.sizing.pod_shape import PodShape


BoomName = Literal["tail_boom", "lift_booms"]


@dataclass(frozen=True)
class BoomSet:
    """`count` identical round boom tubes; `name` is the empty-mass breakdown key they are booked under. Shared by the
    mass model (tube mass) and the aero model (boom drag)."""

    count: int
    length_m: float
    diameter_m: float
    name: BoomName
    bore_m: Optional[float] = None  # of the stock tube chosen for it; None: a wall by the mass model's own rule


@dataclass(frozen=True)
class StaticMarginBand:
    """Acceptable static margin (fraction of mean aerodynamic chord) and the value sizing aims for."""

    minimum: float
    maximum: float
    target: float


@dataclass(frozen=True)
class LayoutSpec:
    tail: Literal["conventional", "v", "inverted_v", "twin_fin_h", "none"]
    booms: Literal["centre", "twin", "none"]
    propeller: Literal["tractor_nose", "pusher_pod", "pusher_boom_end"]
    wing: Literal["straight", "swept_reflex"]
    static_margin_knob: Literal["tail_volume_h", "wing_sweep_deg"]
    static_margin: StaticMarginBand


class PusherBoomClearanceError(ValueError):
    """A boom-end pusher's tail plus propeller gap ends ahead of the tail-boom root (a pod floored longer than its
    sized length, at a forward wing station): a clearance failure of that arrangement, not a missing boom."""


TAILED_BAND: Final[StaticMarginBand] = StaticMarginBand(0.08, 0.14, 0.11)
TAIL_ARM_FRACTION: Final[float] = 0.6  # of fuselage length, centre boom
TAIL_ARM_CHORDS: Final[float] = DEFAULT_TAIL_ARM_CHORDS
TAIL_ARM_CHORDS_BASIS: Final[str] = (
    "controller's ruling, 2026-12-25, a stand-in until the user picks from Task 12's comparison, which recommends 4.0 for "
    "g1 and g1_vtail (+20 and +24 % damping, 1 to 3 minutes of flight; 4.5 costs g1_vtail a longer pod). Our own trial "
    "found 3 to 5 chords about equal in weight on g1. docs/research/2026-12-23-reference-aircraft-proportions.md: real "
    "single-boom aircraft have 2.7 to 4.7, gliders and solar aircraft 3.8 to 4.7, foam drones 2.5 to 2.7")
HTAIL_ASPECT_RATIO: Final[float] = 4.0  # span^2 / area of the horizontal tail
HTAIL_TAPER_RATIO: Final[float] = 0.6
VTAIL_ASPECT_RATIO: Final[float] = 1.5  # height^2 / area of the single fin
VTAIL_TAPER_RATIO: Final[float] = 0.6
VTAIL_PAIR_ASPECT_RATIO: Final[float] = 4.0  # V-tail: tip-to-tip span^2 / total area of both panels (spec band 3-6)
# Boom-end pusher: axial gap from the tail trailing edge to the boom end, and boom end to propeller hub (motor plus
# its mount), as fractions of the propeller diameter. A motor longer than the mount length allows (the QX-MOTOR
# QAA2814, 36 mm, is 0.142 of a 10 inch propeller) moves the hub back by what it needs (`pusher_mount_length_m`).
TRACTOR_PROPELLER: Final[str] = "tractor_nose"  # LayoutSpec.propeller of a nose tractor
PUSHER_TAIL_GAP_FRACTION: Final[float] = 0.10
PUSHER_MOTOR_MOUNT_FRACTION: Final[float] = 0.15

# Shared by the sizing boom estimate and the CAD layout (aero_cad.layout re-imports them).
WING_TAPER_RATIO: Final[float] = 0.5
QUARTER_CHORD: Final[float] = 0.25
SPAR_CHORD_STATION: Final[float] = QUARTER_CHORD  # the wing spar's axis, on the aerodynamic centre
WING_Z_FRACTION: Final[float] = 0.25  # wing root height above a ROUND pod's axis, fraction of diameter (`wing_seat`)
# The tail surfaces' section (OpenVSP's default WING section, NACA 0010: t/c 0.100); sizing's foam tail mass and the
# kit's tail ribs both use it.
TAIL_AIRFOIL_NAME: Final[str] = "naca0010"
DEFAULT_WING_STATION: Final[float] = 0.30  # wing-root LE position, fraction of fuselage length
TAIL_BOOM_START_FRACTION: Final[float] = 0.9  # boom root buried in the tail cone (`tail_cone_mount_m`)
# A flat pod's boom starts further in (`tail_boom_root_m`), where a mount as large as the full section holds it.
BOOM_MOUNT_SHEETS: Final[int] = 5  # four rings of collar and the bulkhead behind them, 3 mm each
BOOM_MOUNT_SHEET_M: Final[float] = 0.003
BOOM_ROOT_AHEAD_M: Final[float] = 0.002  # the boom's end sticks out of the collar, where its glue can be seen
BOOM_ROOT_BASIS: Final[str] = (
    "stand-in, 2026-12-24, checked by `fabrication.boom_end`: a 12 mm collar (the study of the pod's ends, section 3), "
    "its 3 mm bulkhead ending with the pod's full section, and 2 mm of boom ahead of it. On g1 and g1_vtail that is 90 "
    "and 101 mm further in than the tail cone's mount; the study asked for 80 to 105")
TAIL_BOOM_DIAMETER_FRACTION: Final[float] = 0.25  # of fuselage diameter
FLAT_POD_BOOM_FRACTION: Final[float] = 0.22
FLAT_POD_BOOM_BASIS: Final[str] = (
    "stand-in, 2026-12-24, for the closure's first pass, before `fabrication.boom_choice` has picked the lightest tube "
    "that passes, and for a design without a kit: on g1 and g1_vtail it makes the stock tube 25 x 23 mm instead of "
    "28 x 24, 0.12 kg a metre instead of 0.26. The boom now reaches 90 to 101 mm further into the pod, and all of it lies behind the balance point")
MIN_BOOM_DIAMETER_M: Final[float] = 0.02
ROTOR_CLEARANCE_FRACTION: Final[float] = 0.10  # gap to wing/fuselage, fraction of rotor diameter
VTOL_BOOM_DIAMETER_FRACTION: Final[float] = 0.08  # of rotor diameter
VTOL_BOOM_OVERHANG_FRACTION: Final[float] = 0.15  # boom extension past each rotor hub

_SPECS: Final[dict[str, LayoutSpec]] = {
    "pod_boom_tractor": LayoutSpec("conventional", "centre", "tractor_nose", "straight", "tail_volume_h",
                                   TAILED_BAND),
    "single_boom_vtail_pusher": LayoutSpec("v", "centre", "pusher_boom_end", "straight", "tail_volume_h",
                                           TAILED_BAND),
}


def layout_spec(layout: str) -> LayoutSpec:
    """The spec of a layout; ValueError for one that is not built yet."""
    spec = _SPECS.get(layout)
    if spec is None:
        raise ValueError(f"airframe layout {layout!r} is not built yet; available: {', '.join(sorted(_SPECS))}")
    return spec


def static_margin_band(layout: str) -> StaticMarginBand:
    """The static-margin band every reader (packer, critic, pipeline, flight-control cases) takes from the layout."""
    return layout_spec(layout).static_margin


def tail_arm_m(spec: LayoutSpec, fuselage_length_m: float) -> float:
    """Distance from the wing to the tail aerodynamic centre."""
    if spec.booms != "centre":
        raise ValueError(f"no tail-arm rule for {spec.booms!r} booms yet")
    return TAIL_ARM_FRACTION * fuselage_length_m


def tail_arm_by_chord_m(spec: LayoutSpec, mean_chord_m: float, chords: float) -> float:
    """The tail's arm as so many mean wing chords (TAIL_ARM_CHORDS_BASIS)."""
    if spec.booms != "centre":
        raise ValueError(f"no tail-arm rule for {spec.booms!r} booms yet")
    if not all(math.isfinite(value) and value > 0.0 for value in (mean_chord_m, chords)):
        raise ValueError(f"a tail arm needs a positive chord and number of chords, got {mean_chord_m!r} and {chords!r}")
    return chords * mean_chord_m


def pusher_tail_gap_m(propeller_diameter_m: float) -> float:
    """Tail trailing edge to tail-boom end for a boom-end pusher (read at call time, so tests can patch it)."""
    return PUSHER_TAIL_GAP_FRACTION * propeller_diameter_m


def pusher_mount_length_m(propeller_diameter_m: float, motor_length_m: float = 0.0, plate_m: float = 0.0) -> float:
    """Tail-boom end to propeller hub for a boom-end pusher: the motor and its mount, PUSHER_MOTOR_MOUNT_FRACTION of
    the propeller, or the motor's own length and its mount plate (`plate_m`) when they are longer (the kit's MP-B)."""
    return max(PUSHER_MOTOR_MOUNT_FRACTION * propeller_diameter_m, motor_length_m + plate_m)


def has_tail_boom(spec: LayoutSpec, boom_start_m: float, boom_end_m: float, fuselage_length_m: float) -> bool:
    """Whether the centre tail boom is built (sizing books it, the CAD layout places it): a boom-end pusher's always,
    since it carries the motor (one ending ahead of its root raises PusherBoomClearanceError), otherwise only when the
    tail reaches past the pod."""
    if spec.propeller != "pusher_boom_end":
        return boom_end_m > fuselage_length_m
    if boom_end_m <= boom_start_m:
        raise PusherBoomClearanceError(f"the boom-end pusher's boom would end at {boom_end_m:.3f} m, "
                                       f"ahead of its root at {boom_start_m:.3f} m")
    return True


def trapezoid_root_chord_m(area_m2: float, span_m: float, taper_ratio: float) -> float:
    """Root chord of a straight trapezoid of `area_m2` over `span_m` (tip-to-tip, or the fin height)."""
    return 2.0 * area_m2 / (span_m * (1.0 + taper_ratio))


def trapezoid_mac_m(root_chord_m: float, taper_ratio: float) -> float:
    """Mean aerodynamic chord of a straight trapezoid."""
    lam: float = taper_ratio
    return 2.0 / 3.0 * root_chord_m * (1.0 + lam + lam**2) / (1.0 + lam)


def trapezoid_mac_station_m(length_m: float, taper_ratio: float) -> float:
    """How far out along a straight trapezoid of `length_m` its mean aerodynamic chord lies."""
    lam: float = taper_ratio
    return length_m / 3.0 * (1 + 2 * lam) / (1 + lam)


UPRIGHT_TAIL_BASIS: Final[str] = (
    "the user, 2026-12-24: 'The rudder should be vertical on the back end and slanting on the front end.' For the "
    "fin and the V-tail's panels on flat pods; the horizontal tail, the wing and every round pod keep a straight "
    "leading edge")


def tail_sweep_deg(pod: PodShape, dihedral_deg: float, root_chord_m: float, tip_chord_m: float,
                   length_m: float) -> float:
    """The sweep of a tail panel's leading edge, the one owner of which way round it stands (UPRIGHT_TAIL_BASIS): so
    much that the trailing edge is square to the boom, or none. `dihedral_deg`: the true one, 90 for a fin."""
    if pod.is_round or not dihedral_deg:
        return 0.0
    return math.degrees(math.atan((root_chord_m - tip_chord_m) / length_m))


def tail_root_leading_edge_m(x_ac_m: float, root_chord_m: float, taper_ratio: float, length_m: float,
                             sweep_deg: float) -> float:
    """Where a panel's root begins whose aerodynamic centre, a quarter of its mean aerodynamic chord, lies at
    `x_ac_m`."""
    back: float = trapezoid_mac_station_m(length_m, taper_ratio) * math.tan(math.radians(sweep_deg))
    return x_ac_m - QUARTER_CHORD * trapezoid_mac_m(root_chord_m, taper_ratio) - back


BOOM_PAST_TAIL_M: Final[float] = 0.003
BOOM_PAST_TAIL_BASIS: Final[str] = (
    "chosen, 2026-12-24: a boom that ends exactly at an upright trailing edge has its flat end in the plane of that "
    "edge, and OpenVSP then loses the whole tail when it trims the hull (stations 0.37 to 0.42 of g1). 1, 3 and 5 mm "
    "more all cure it. It also keeps the fin's root whole on the boom")


def boom_past_tail_m(pod: PodShape, propeller: str) -> float:
    """How far the centre boom goes on behind the tail's trailing edge when no motor sits there (a pusher's gap is far
    more)."""
    return 0.0 if pod.is_round or propeller == "pusher_boom_end" else BOOM_PAST_TAIL_M


def tail_cone_mount_m(pod: PodShape) -> float:
    """Where the tail cone first holds the boom: the front of its mount there. A round pod's boom starts there."""
    return TAIL_BOOM_START_FRACTION * pod.length_m


def tail_boom_root_m(pod: PodShape) -> float:
    """Where the centre tail boom starts, the one owner of that station (sizing's booms and the CAD layout read it).
    It has nothing to do with where the pod ends. In a flat pod it is the front end of the mount in the full section
    (`fabrication.boom_mounts`)."""
    if pod.is_round:
        return tail_cone_mount_m(pod)
    return pod.constant_section_m[1] - BOOM_MOUNT_SHEETS * BOOM_MOUNT_SHEET_M - BOOM_ROOT_AHEAD_M


def pod_boom_diameter_m(pod: PodShape) -> float:
    """The centre tail boom's diameter on this pod."""
    if pod.is_round:
        return tail_boom_diameter_m(pod.equivalent_diameter_m)
    return max(MIN_BOOM_DIAMETER_M, FLAT_POD_BOOM_FRACTION * pod.equivalent_diameter_m)


def tail_boom_diameter_m(fuselage_diameter_m: float) -> float:
    """Centre tail-boom tube diameter behind a round pod (any pod: `pod_boom_diameter_m`)."""
    return max(MIN_BOOM_DIAMETER_M, TAIL_BOOM_DIAMETER_FRACTION * fuselage_diameter_m)


def lift_rotor_half_spacing_m(rotor_diameter_m: float, wing_root_chord_m: float, wing_x_le_m: float,
                              wing_x_ac_m: float) -> float:
    """Distance from the wing AC to each lift-rotor hub along a boom: the fore and aft discs clear the wing root
    by the rotor clearance."""
    radius: float = rotor_diameter_m / 2
    gap: float = ROTOR_CLEARANCE_FRACTION * rotor_diameter_m
    return max(wing_x_ac_m - (wing_x_le_m - radius - gap),
               wing_x_le_m + wing_root_chord_m + radius + gap - wing_x_ac_m)


def lift_boom_geometry(rotor_diameter_m: float, wing_root_chord_m: float, wing_x_le_m: float,
                       wing_x_ac_m: float) -> tuple[float, float]:
    """(length, diameter) of each of the two lift booms: centred on the wing AC, carrying a rotor at each end of the
    hub spacing, plus an overhang past each hub."""
    half: float = lift_rotor_half_spacing_m(rotor_diameter_m, wing_root_chord_m, wing_x_le_m, wing_x_ac_m)
    overhang: float = VTOL_BOOM_OVERHANG_FRACTION * rotor_diameter_m
    diameter: float = max(MIN_BOOM_DIAMETER_M, VTOL_BOOM_DIAMETER_FRACTION * rotor_diameter_m)
    return 2 * (half + overhang), diameter
