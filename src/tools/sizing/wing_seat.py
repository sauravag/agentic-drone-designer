"""Where the wing meets the pod: the height of the wing root, the span station of the spar's joint and the least width
the joint needs (SI, z up from the pod's axis). Sizing, the layout and both kits read it here, so they agree.

A round pod keeps the wing where it was: the root's chord line stands WING_Z_FRACTION of the diameter above the axis,
and the spar meets the skin where the round section is as wide as that.

In a flat-sided pod the wing's tubes pass through the sides, near the top. The spar's sleeve crosses the pod in two
plywood side plates, which stand as far out as the cover and a web of wood allow, so their top edges end where the
pod's rounded corner begins. Each may have a boss glued on its inner face, where the corner has come down less, so the
boss reaches higher. The tubes stand as high as they can with enough wood over the sleeve's hole, plate and boss
together: the wing pushes the sleeve up through it. How much is enough comes from the kit's own check of the plates
(`fabrication/flat_wing_box.wood_over_m`), in the design's `WingJoint`.

The cover and the sheets are the default fabrication settings', as in `pod_contents.KIT_MARGINS`. No CAD kernel is
loaded here.
"""

import math
from dataclasses import astuple, dataclass
from typing import Final

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.clearances import MIN_WEB_M
from src.tools.sizing.layouts import WING_Z_FRACTION
from src.tools.sizing.pod_shape import EMPTY_SECTION, PodSection, PodShape

HOLE_ALLOWANCE_M: Final[float] = 0.0005
HOLE_ALLOWANCE_BASIS: Final[str] = (
    "the sleeve's hole over its outside diameter: the kit's 0.2 mm fit clearance, and the tube's lean (dihedral and "
    "taper) through 3 mm of plywood; tests/test_wing_joint.py reads it from the plates. A run whose own fit drills "
    "more is refused (`fabrication/wing_joint`)")
SOCKET_OD_STEP_MAX_M: Final[float] = 0.004
SOCKET_OD_STEP_BASIS: Final[str] = (
    "the default tube stock: the largest step in outside diameter from a root tube to a tube that sleeves it (2 mm "
    "walls); tests/test_wing_seat.py reads it from the stock. For designs without a kit only: a kit's joint has its "
    "own sleeve")
WRAP_SPARE_M: Final[float] = 0.001
WRAP_SPARE_BASIS: Final[str] = (
    "controller's ruling, 2026-12-23: a carbon wrap laid by hand does not end on the tenth of a millimetre, so the pod "
    "leaves it 1 mm between the plates. No source; the kit itself is refused only when the wrap does not fit at all")
COVER_M: Final[float] = DEFAULT_FABRICATION.fuselage_cover_thickness_m
PLATE_M: Final[float] = DEFAULT_FABRICATION.sheet_for("plate").thickness_m


@dataclass(frozen=True)
class WingJoint:
    """What the wing's joint asks of a flat pod, as the kit settles it (`fabrication/wing_joint.settled_joint`)."""

    socket_od_m: float  # the spar's sleeve through the pod
    wrap_length_m: float  # the carbon wrap round the sleeve, which must fit between the side plates
    boss_m: float  # the thickness of the sleeve's boss on each plate, 0 without one
    wood_over_m: float  # the wood over the sleeve's hole, the plate's and the boss's added

    def __post_init__(self) -> None:
        if not (all(map(math.isfinite, astuple(self))) and min(self.socket_od_m, self.wrap_length_m) > 0.0
                and min(self.boss_m, self.wood_over_m) >= 0.0):
            raise ValueError(f"the wing joint needs a sleeve and a wrap, and finite sizes of 0 or more: {self}")


def _plate_room(pod: PodShape) -> PodSection:
    """What the side plates may take up of the pod's full section: inside its cover and a web of wood."""
    room = pod.full_section.inset(COVER_M + MIN_WEB_M)
    if room == EMPTY_SECTION:
        raise ValueError(f"the pod is too small for the wing's tubes: {pod}")
    return room


def tube_depth_m(pod: PodShape, socket_od_m: float, dihedral_deg: float, wood_over_m: float = MIN_WEB_M,
                 boss_m: float = 0.0) -> float:
    """How far the spar's axis lies below a flat pod's top, at the centreline. `wood_over_m` is the least wood over the
    sleeve's hole, the plate's and its boss's (`boss_m` thick, 0 without one) added; the plate alone always keeps a web.
    The dihedral lifts the tubes towards the pod's sides, so they start lower by that."""
    if pod.is_round:
        raise ValueError("a round pod's wing height does not follow from its tubes")
    sizes = (socket_od_m, dihedral_deg, wood_over_m, boss_m)
    if not all(map(math.isfinite, sizes)) or socket_od_m <= 0.0 or min(wood_over_m, boss_m) < 0.0:
        raise ValueError(f"the wing's tubes need a positive sleeve and finite sizes of 0 or more, got {sizes}")
    room = _plate_room(pod)
    top_m: float = 0.5 * pod.height_m
    plate_top_m: float = top_m - (room.half_height_m - room.corner_radius_m)  # at the room's side
    hole_top_m: float = plate_top_m + max(MIN_WEB_M, wood_over_m)
    if boss_m > 0.0:
        # the boss's outer face is the plate's inner one; the wood over the hole is what lies above it in both
        boss_top_m: float = top_m - room.half_height_at(room.half_width_m - PLATE_M)
        hole_top_m = max(plate_top_m + MIN_WEB_M, 0.5 * (wood_over_m + plate_top_m + boss_top_m))
    rise_m: float = math.tan(math.radians(dihedral_deg)) * 0.5 * pod.width_m
    return hole_top_m + 0.5 * (socket_od_m + HOLE_ALLOWANCE_M) + rise_m


def wing_z_root_m(pod: PodShape, socket_od_m: float, camber_z_m: float, dihedral_deg: float,
                  wood_over_m: float = MIN_WEB_M, boss_m: float = 0.0) -> float:
    """Height of the wing root's chord line. `camber_z_m` is the root's mean line over its chord line at the spar, the
    rest as in `tube_depth_m`. A round pod's wing height uses the pod alone."""
    if pod.is_round:
        return WING_Z_FRACTION * pod.equivalent_diameter_m
    if not math.isfinite(camber_z_m):
        raise ValueError(f"the wing's tubes need a finite camber, got {camber_z_m!r} m")
    return 0.5 * pod.height_m - tube_depth_m(pod, socket_od_m, dihedral_deg, wood_over_m, boss_m) - camber_z_m


def least_pod_width_m(joint: WingJoint) -> float:
    """The narrowest flat pod whose side plates, or their bosses, leave room for the joint's wrap between them,
    with WRAP_SPARE_M to spare. The joint's wrap is an upper bound over the spars its settling tried
    (`fabrication.wing_joint._next_joint`), so a pod this wide is always wide enough for the wrap the kit cuts, with
    at least WRAP_SPARE_M to spare, and never narrower than what builds; a narrower one may also build (on g1 the bound
    is 82.0 mm, the wrap cut 64.8 mm). Where this sets a pod's width, the report says by how much (`report_pod`)."""
    return joint.wrap_length_m + WRAP_SPARE_M + 2.0 * (PLATE_M + joint.boss_m + COVER_M + MIN_WEB_M)


def wing_joint_y_m(section: PodSection, pod: PodShape) -> float:
    """Span station where the wing's spar leaves the pod: on a round pod where it meets the skin at the wing's height
    (0 where the section is lower than that), on a flat one the pod's side. `section` is the pod's at the spar."""
    if not pod.is_round:
        return section.half_width_m
    wing_z_m: float = WING_Z_FRACTION * pod.equivalent_diameter_m
    return math.sqrt(max(section.half_width_m**2 - wing_z_m**2, 0.0))
