"""What a flat kit's build sheet says of its tail boom: how it goes in, how the tail is set square, how its wires run,
what was checked and what was not (`boom_end`)."""

import math
from typing import TYPE_CHECKING, Final

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.tail_trim import wing_stall_deg
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.boom_loads import HANDLING_PUSH_N, TailStrike
from src.tools.fabrication.boom_mounts import CONE_MOUNT, FULL_MOUNT, RING_PREFIX, RINGS, STRIP_PREFIX, WIRE_HOLE_M
from src.tools.fabrication.boom_stiffness import as_free_boom_m
from src.tools.fabrication.formers import inner_section
from src.tools.fabrication.load_case_basis import LANDING_LOAD_FACTOR_FLOOR, LANDING_SINK_RATE_FLOOR_MS
from src.tools.fabrication.nose_loads import TORQUE_NOT_CHECKED, torque_bound_nm
from src.tools.sizing.aero_model import VNE_TO_CRUISE
from src.tools.structures.boom_flutter import FASTEST_MS
from src.tools.structures.flutter import required_flutter_speed_ms
from src.units import G0, MM_PER_M

if TYPE_CHECKING:  # boom_end imports this module
    from src.tools.fabrication.boom_end import BoomHold, BoomReport

SQUARE_DEG: Final[float] = 0.5
SQUARE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: half a degree each way, what two spirit levels and a tape can show; no rule was found")
TOUCH_SPARE_DEG: Final[float] = 1.0
AIM_BELOW_DEG: Final[int] = 2
AIM_SPAN_DEG: Final[int] = 3
LANDING_BASIS: Final[str] = "a pilot's room, by the round's review of 2026-12-24: 5 to 8 degrees, never above 10"
SOUND_SHARE: Final[float] = 0.75
SPEED_STEP_MS: Final[float] = 2.0
FIRST_SPEED: Final[float] = 1.3  # times the stall's
TAP_BASIS: Final[str] = (
    "stand-in, 2026-12-25: the slowest swing of the flutter estimate (`structures.boom_flutter`) with the masses the "
    "kit knows. A sound tail may swing a quarter slower: about a tenth is what heavier contents make (g1 with a tail "
    "arm of 4 chords: 58 a second packed for 64 here), the rest is room for the estimate. A boom and root half as "
    "stiff swing at 0.71 of it and are still found")
NOT_CHECKED: Final[tuple[str, ...]] = (
    "whether the tail and the boom can flutter: the kit estimates the panels of the wing and the tail, not a tail that "
    "swings and twists on its boom",
    "the ends of the holes for the wires beyond a rule for thin sheet",
    "a tail strike beyond the push given here",
    "a harder landing on the main wheels, whose legs the kit does not know",
    "fatigue, and a propeller out of balance",
    "how much the glue lines and the bulkheads give, in the stiffness")


def _tail_words(layout: AircraftLayout) -> str:
    """The checks of the tail against the wing. Lengths off are what SQUARE_DEG makes over the parts' own size."""
    tail = max(layout.tail_surfaces, key=lambda t: t.planform.semi_span_m if t.planform.is_symmetric else 0.0)
    plan, wing = tail.planform, layout.wing
    turn = math.radians(SQUARE_DEG)
    arm = plan.x_ac_m - wing.x_ac_m
    lean_mm = 2.0 * plan.semi_span_m * math.cos(math.radians(tail.dihedral_deg)) * math.sin(turn) * MM_PER_M
    # A tail swung sideways by the angle makes one way from wing tip to tail longer and the other shorter.
    tip_m = math.hypot(wing.semi_span_m, arm)
    swing_mm = 2.0 * arm * math.sin(turn) * wing.semi_span_m / tip_m * MM_PER_M
    is_v = 0.0 < tail.dihedral_deg < 90.0
    across = "both tips of the V-tail" if is_v else "both tips of the horizontal tail"
    return (f"Set the tail before the glue sets. Put both wings on dry, with the pin. Lay the pod so that a straight "
            f"edge across both wing tips is level. Turn the boom in its collar until a straight edge over {across} is "
            f"level too: {lean_mm:.0f} mm from tip to tip is all it may be off, {SQUARE_DEG:g} degrees. Then measure "
            f"from each wing tip to the middle of the boom at the tail: the two ways may differ by {swing_mm:.0f} mm "
            f"at most; push {CONE_MOUNT} across until they do not")


def _block_words(at: "BoomHold", layout: AircraftLayout, settings: FabricationSettings) -> str:
    """Nothing of the kit holds `BM-1` before the cover does."""
    inside = inner_section(layout, settings, at.full_m)
    high_mm = (inside.half_height_m - 0.5 * at.tube.od_m) * MM_PER_M
    long = (layout.tail_boom.x_end_m - at.cone_m) if layout.tail_boom is not None else 0.0
    off_mm = long * math.sin(math.radians(SQUARE_DEG)) * MM_PER_M
    return (f" Nothing holds {CONE_MOUNT} and the boom behind it until the cover is on: the stringers and the crutch "
            f"end at {FULL_MOUNT}. So stand the frame with its flat belly on a straight board and put a block "
            f"{high_mm:.1f} mm high under the boom right behind {CONE_MOUNT}, and another as high under its rear end. "
            f"That makes the boom lie along the pod, which the tail's angle counts on; the rear end may be "
            f"{off_mm:.0f} mm off. Weight both down and leave the blocks there until the glue is hard and the cover "
            "of the cone is on and dry.")


def landing_deg(strike: TailStrike, stall_deg: float) -> tuple[int, int, int]:
    """(from, to, never above): nose-up angles to touch down at, in whole degrees. The limit is where the wing stalls or,
    a degree sooner, where something at the back touches with the main legs bent."""
    never = math.floor(min(strike.bent_deg - TOUCH_SPARE_DEG, stall_deg))
    best = max(never - AIM_BELOW_DEG, 1)
    return max(best - AIM_SPAN_DEG, 0), best, never


def _strike_words(report: "BoomReport", sizing: SizingOutput) -> str:
    strike = report.strike
    if strike is None:
        return ""
    short = ("" if report.end_push_n >= HANDLING_PUSH_N else
             f". That is less than the {HANDLING_PUSH_N:.0f} N asked for knocks in the hand and in transport, so take "
             "more care than usual")
    later = ("" if strike.angle_deg == strike.boom_angle_deg else
             f". It is the first to touch and breaks first; the boom itself would touch only at "
             f"{strike.boom_angle_deg:.0f}")
    stall = wing_stall_deg(sizing)
    low, best, never = landing_deg(strike, stall)
    return (f" Landing: touch down {low} to {best} degrees nose-up, never above {never}. Do not hold the nose up after "
            f"touchdown. If it bounces, go around. The wing stalls at about {stall:.0f} degrees. Standing on its main "
            f"wheels, {strike.what} touches the ground at {strike.angle_deg:.1f} degrees nose-up, and at "
            f"{strike.bent_deg:.1f} when the legs of the main wheels bend up by {strike.give_m * MM_PER_M:.0f} mm in a "
            f"firm landing{later}. The mounts hold a push of {report.end_push_n:.0f} N at the boom's end and no more, "
            f"about {report.end_push_n / G0:.1f} kg hung on it{short}: never lift, hold or push the aircraft by its "
            "tail, and pack it so that nothing leans on the boom. "
            "After a tail strike look at both mounts and at the cone's cover from inside before the next flight.")


def slowest_sound_hz(estimated_hz: float) -> float:
    """Below so many swings a second a tapped boom is taken for loose or cracked (TAP_BASIS)."""
    return SOUND_SHARE * estimated_hz


def _flutter_words(report: "BoomReport", sizing: SizingOutput) -> str:
    """Flutter of the tail on its boom: no tool of the kit can judge it, only guess, so the builder has to feel for
    it."""
    first = FIRST_SPEED * sizing.v_stall_ms
    top = VNE_TO_CRUISE * (sizing.v_cruise_ms or sizing.v_loiter_ms)
    guess, asked = report.flutter, required_flutter_speed_ms(sizing.v_cruise_ms or sizing.v_loiter_ms, 0.0)
    if guess is None:
        return " Flutter of the tail on its boom has not been checked, not even roughly: do not fly this kit."
    taps_hz = guess.still_hz[0]
    said = (
        f" A rough estimate finds {'no flutter up to' if guess.speed_ms is None else 'flutter at'} "
        f"{guess.speed_ms or FASTEST_MS:.0f} m/s where {asked:.0f} m/s are asked for. It is an order of magnitude, "
        "not a margin, and it cannot see the commonest flutter of a small tail, a control surface that flaps because "
        "its hinge or its linkage is loose or its balance point lies behind the hinge.")
    return (f" Flutter of the tail on its boom has not been checked.{said} Before the first flight hold the pod down, "
            "tap the boom's end up and down and from the side, and read the pitch with a sound meter on a phone held "
            f"beside it: it should swing about {taps_hz:.0f} times a second and die away. Below "
            f"{slowest_sound_hz(taps_hz):.0f} something is loose or cracked: do not fly. Tap it again after every "
            f"hard landing. Raise the speed in steps: start at {first:.0f} m/s, go up by {SPEED_STEP_MS:g} m/s at a "
            f"time in calm air, tap the elevator and the rudder at each step and watch the tail in a camera on the "
            f"wing. If it goes on shaking, slow down and land. Never fly above {top:.0f} m/s.")


def boom_note(report: "BoomReport", at: "BoomHold", sizing: SizingOutput, layout: AircraftLayout,
              settings: FabricationSettings) -> str:
    worst, passes = max(report.checks, key=lambda c: c.ratio), tabs.passes(report.checks)
    assert report.stiffness is not None and layout.tail_boom is not None
    bend_m, twist_m = as_free_boom_m(report.stiffness, at.tube, settings)
    deeper = (layout.pod.length_m - layout.tail_boom.x_start_m) * MM_PER_M
    apart = (at.cone_m - at.full_m) * MM_PER_M - at.sheet_m * MM_PER_M
    unchecked = [*(["the motor's plate MP-B and its clamp on the boom's end"] if report.has_motor_plate else []),
                 *([TORQUE_NOT_CHECKED] if layout.propeller.is_pusher and torque_bound_nm(sizing) is None else []),
                 *NOT_CHECKED]
    motor = (" The wires of the motor and of the tail's servos run inside the boom and come out of its open end, over "
             "and under the crutch, in the slot ahead of the collar" if layout.propeller.is_pusher else
             " The leads of the tail's servos run inside the boom and come out of its open end, over and under the "
             "crutch, in the slot ahead of the collar")
    return (f"The tail boom: it reaches {deeper:.0f} mm into the pod and is glued only in the collar {RING_PREFIX}1 to "
            f"{RING_PREFIX}{RINGS} and in {FULL_MOUNT}, with epoxy on both, all round. It slides through {CONE_MOUNT}: "
            f"keep glue out of there. {CONE_MOUNT} stands {apart:.0f} mm behind {FULL_MOUNT}; {STRIP_PREFIX}1 to "
            f"{STRIP_PREFIX}4 go on its front face, bevelled to lie flat on the cover. Do all of this before the cover "
            "goes on: later the collar can be seen and reached only through the battery's hatch, and nothing behind it "
            f"at all. {_tail_words(layout)}.{_block_words(at, layout, settings)} Once glued the boom does not come "
            f"out again: the aircraft is carried with its wings off and its tail on.{motor}. Pull them in before the "
            f"boom goes in, with a thread left beside them. Where they leave the boom at the tail, drill holes "
            f"{WIRE_HOLE_M * MM_PER_M:.0f} mm across at most, on its side and at least 30 mm from any other hole, and "
            "round their edges. Leave the cover 1 mm clear of the boom where it ends, and tape the gap. Checked with "
            "the tail's greatest load "
            f"in pitch and yaw at once and its full twist, "
            f"{'the motor at full thrust, ' if layout.propeller.is_pusher else ''}{settings.n_limit:g} g, a landing "
            f"at {LANDING_SINK_RATE_FLOOR_MS:.1f} m/s on the nose wheel and one at {LANDING_LOAD_FACTOR_FLOOR:g} g on "
            f"the main wheels: {'every check passes' if passes else 'not every check passes'}, the worst at "
            f"{worst.ratio:.2f} of its limit ({worst.name}, "
            f"{worst.case}).{_strike_words(report, sizing)}{_flutter_words(report, sizing)} The root's stiffness, "
            f"kept for whoever estimates that, at {CONE_MOUNT}, with the hatch open: "
            f"{report.stiffness.bending_nm_rad:.0f} N·m a radian bent and {report.stiffness.twist_nm_rad:.0f} "
            f"twisted, as much as {bend_m * MM_PER_M:.0f} and {twist_m * MM_PER_M:.0f} mm more of free boom. Not "
            f"checked: {'; '.join(unchecked)}")
