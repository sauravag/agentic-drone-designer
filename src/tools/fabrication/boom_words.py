"""What a flat kit's build sheet says of its tail boom: how it goes in, how the tail is set square, how its wires run,
what was checked and what was not (`boom_end`)."""

import math
from typing import TYPE_CHECKING, Final

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.boom_mounts import CONE_MOUNT, FULL_MOUNT, RING_PREFIX, RINGS, STRIP_PREFIX
from src.tools.fabrication.boom_stiffness import as_free_boom_m
from src.tools.fabrication.load_case_basis import LANDING_LOAD_FACTOR_FLOOR, LANDING_SINK_RATE_FLOOR_MS
from src.units import MM_PER_M

if TYPE_CHECKING:  # boom_end imports this module
    from src.tools.fabrication.boom_end import BoomHold, BoomReport

SQUARE_DEG: Final[float] = 0.5
SQUARE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: half a degree each way, what two spirit levels and a tape can show; no rule was found")
WIRE_HOLE_WORDS: Final[str] = "8 mm across at most"
NOT_CHECKED: Final[tuple[str, ...]] = (
    "the tail's own hold on the boom",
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
            f"from each wing tip to the middle of the boom at the tail: the two ways may differ by {swing_mm:.0f} mm at "
            f"most; push {CONE_MOUNT} across until they do not. Look along the pod from the side: the boom has to lie "
            "along the crutch")


def _strike_words(report: "BoomReport") -> str:
    strike = report.strike
    if strike is None:
        return ""
    later = ("" if strike.angle_deg == strike.boom_angle_deg else
             f" and breaks first; the boom itself would touch only at {strike.boom_angle_deg:.0f}")
    return (f" On the ground {strike.what} touches when the nose is {strike.angle_deg:.1f} degrees up on the main "
            f"wheels{later}. Land and take off flatter than that: the mounts hold a push of {report.end_push_n:.0f} N "
            "at the boom's end and no more. After a tail strike look at both mounts and at the cone's cover from inside "
            "before the next flight.")


def boom_note(report: "BoomReport", at: "BoomHold", layout: AircraftLayout, settings: FabricationSettings) -> str:
    worst, passes = max(report.checks, key=lambda c: c.ratio), tabs.passes(report.checks)
    assert report.stiffness is not None and layout.tail_boom is not None
    bend_m, twist_m = as_free_boom_m(report.stiffness, at.tube, settings)
    deeper = (layout.pod.length_m - layout.tail_boom.x_start_m) * MM_PER_M
    apart = (at.cone_m - at.full_m) * MM_PER_M - at.sheet_m * MM_PER_M
    unchecked = [*(["the motor's plate MP-B and its clamp on the boom's end"] if layout.propeller.is_pusher else []),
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
            f"at all. {_tail_words(layout)}. Once glued the boom does not come out again: the aircraft is carried with "
            f"its wings off and its tail on.{motor}. Pull them in before the boom goes in, with a thread left beside "
            f"them. Where they leave the boom at the tail, drill holes {WIRE_HOLE_WORDS}, on its side, and round their "
            "edges. Leave the cover 1 mm clear of the boom where it ends, and tape the gap. Checked with the tail's "
            "greatest load in pitch and yaw at once and its full twist, "
            f"{'the motor at full thrust, ' if layout.propeller.is_pusher else ''}{settings.n_limit:g} g, a landing at "
            f"{LANDING_SINK_RATE_FLOOR_MS:.1f} m/s on the nose wheel and one at {LANDING_LOAD_FACTOR_FLOOR:g} g on the "
            "main wheels: "
            f"{'every check passes' if passes else 'not every check passes'}, the worst at {worst.ratio:.2f} of its "
            f"limit ({worst.name}, {worst.case}).{_strike_words(report)} The root's stiffness, for a flutter estimate, "
            f"at {CONE_MOUNT}, with the hatch open: {report.stiffness.bending_nm_rad:.0f} N·m a radian bent and "
            f"{report.stiffness.twist_nm_rad:.0f} twisted, as much as {bend_m * MM_PER_M:.0f} and "
            f"{twist_m * MM_PER_M:.0f} mm more of free boom. Not checked: {'; '.join(unchecked)}")
