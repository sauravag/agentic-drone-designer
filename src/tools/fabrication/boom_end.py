"""How a flat-sided pod holds its tail boom (SI), on the parts as cut (`boom_mounts`) and under the loads of
`boom_loads`.

**The way of the loads.** The boom lies in two mounts and is loaded behind both, so each pushes back with several times
the tail's load, the less the further they stand apart. The one in the tail cone, `BM-1`, only guides it: the boom
slides in it. The one at the end of the pod's full section, `BM-2`, is glued to it through a collar and takes its twist
and a motor's pull besides. `BM-1` hands its push to the cone's cover, which leads it forward; `BM-2` hands on its own
to the cover round it and to the crutch. Which of the two takes more is not known, so each is checked with all of it.

**What is believed.** Only what the parts show: `hold_of` measures them, and says what is missing or loose: a ring that
does not touch, a bore that does not fit, a boom that does not reach through, a mount off the crutch or the cover. A
boom that is not known to be held fails, whatever the numbers say.

No other pod cures a boom end that fails: the mounts have to stand further apart. So the kit is not ready to build, and
the pod search hands that reason on."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import boom_stiffness as stiff
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.boom_loads import (SKID, BoomCase, TailStrike, boom_cases, skid_at, tail_servos,
                                                tail_strike)
from src.tools.fabrication.tail_skid import SKID_GIVE_M, holds, largest_give_m, searched_give_m, skid_note
from src.tools.fabrication.boom_mounts import CONE_MOUNT, FULL_MOUNT, RING_PREFIX, STRIP_PREFIX, WIRE_HOLE_M, labelled
from src.tools.fabrication.boom_stiffness import RootStiffness
from src.tools.fabrication.boom_words import boom_note
from src.tools.fabrication.formers import inner_section
from src.tools.fabrication.kit import Kit, KitPart, TubePart, part_solid
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_checks import BIRCH_PLY_STIFFNESS_PA
from src.tools.fabrication.rib_outline import common, rect_face, shape_area
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.tubes import tube_ratio
from src.tools.fabrication.wood_basis import (BALSA_CRUSH_PA, BALSA_ROLLING_SHEAR_PA, BALSA_SHEAR_PA,
                                              BIRCH_PLY_BENDING_WORST_PA, BIRCH_PLY_PLANAR_SHEAR_PA)
from src.tools.gear import ROTATION_ANGLE_DEG
from src.tools.sizing.aero_model import VNE_TO_CRUISE, air_properties
from src.tools.sizing.pod_shape import PodSection
from src.tools.structures.boom_flutter import BoomFlutter, boom_flutter, flexible_boom, tail_panels_of
from src.units import MM_PER_M

BOOM_LABEL: Final[str] = "TB-1"  # `boom_parts`
WALLS: Final[int] = 2  # the two sides of the cover carry a push up or down
TOUCH_M: Final[float] = 1e-5  # two faces this close are glued
COVER_GAP_M: Final[float] = 0.0005  # glue fills this much between a mount's edge and the cover
LEAST_RIM_SHARE: Final[float] = 0.6  # of the edge on the cover: a foam aircraft's belly boards pass `BM-2` in notches
LEAST_FINGER_M: Final[float] = 0.010  # of the crutch in each notch of `BM-2`
LEAST_APART_M: Final[float] = 0.030  # `fuselage_parts.BOOM_MOUNT_MIN_SPACING_M`
LOOK_M: Final[float] = 1e-5
LOOKS: Final[int] = 12  # circles round the collar
HOLE_FACTOR: Final[float] = 4.0
HOLE_BASIS: Final[str] = (
    "a small round hole in a thin sheet: the stress at its edge is three times the pull, four times a pure shear "
    "(the textbook result for an even sheet). Carbon tube is not even; the check has room for that")
FIT_STIFFNESS: Final[float] = 2.0
FIT_STIFFNESS_BASIS: Final[str] = (
    "stand-in, on the high side: `BM-2` round the collar taken as strips that run out to the cover and are hinged "
    "there, and doubled for what one strip gives the next. The stiffer it is, the harder the boom's slope there bends "
    "it")


@dataclass(frozen=True)
class BoomHold:
    """The boom's end as cut."""

    tube: TubeStock
    full_m: float  # the middle of `BM-2`
    cone_m: float  # the middle of `BM-1`
    sheet_m: float
    collar_m: float  # the depth of the rings that touch
    ring_od_m: float
    full: KitPart
    cone: KitPart
    full_rim_m: float  # the edge of `BM-2` that lies on the cover
    cone_glue_m2: float  # `BM-1`'s edge and its strips on the cover
    finger_m: float  # the crutch across both notches of `BM-2`, together
    finger_y_m: float  # their middles, from the pod's

    @property
    def apart_m(self) -> float:
        return self.cone_m - self.full_m


@dataclass(frozen=True)
class BoomReport:
    """What holds the tail boom: every check, each reason why the kit must not be flown, how stiff the root is, what the
    landing gear lets the tail do, and the push up on the boom's end that the mounts hold."""

    checks: tuple[TabCheck, ...]
    faults: tuple[str, ...] = ()
    stiffness: Optional[RootStiffness] = None
    strike: Optional[TailStrike] = None
    end_push_n: float = 0.0
    end_checks: tuple[TabCheck, ...] = ()  # of a push of 1 N there, which `end_push_n` comes from
    flutter: Optional[BoomFlutter] = None  # a rough estimate, no check
    has_motor_plate: bool = False  # on the boom's end
    skid_give_m: Optional[float] = None  # the searched give of the tail skid, when the default's does not hold

    @property
    def fault(self) -> Optional[str]:
        return ". ".join(self.faults) or None


# ------------------------------------------------------------------------------------------- the parts as cut ---
def _bore_m(part: KitPart, boom: TubePart) -> float:
    """The hole round the boom's axis; endless when there is none there or it is not on the axis."""
    for wire in part.outline.inner_wires():
        box = wire.bounding_box()
        middle = part.location.position + bd.Vector(0.0, box.center().X, box.center().Y)
        if math.hypot(middle.Y - boom.start_m[1], middle.Z - boom.start_m[2]) <= TOUCH_M:
            return max(box.size.X, box.size.Y)
    return math.inf


def _rim_m(part: KitPart, section: PodSection) -> float:
    """The length of the outline that lies on the inside of the cover, `section`, or no further than glue fills."""
    inside = section.inset(COVER_GAP_M)
    middles = [(edge @ 0.5, edge.length) for edge in part.outline.outer_wire().edges()]
    return sum(long for at, long in middles if not inside.holds_box(at.X, at.Y, 0.0, 0.0))


def _strips_m2(parts: Sequence[KitPart], cone: KitPart, layout: AircraftLayout, settings: FabricationSettings) -> float:
    """What the strips that touch `BM-1` and the cover add to its glue."""
    front, found = cone.location.position.X, 0.0
    for strip in labelled(parts, STRIP_PREFIX):
        box = part_solid(strip, settings).bounding_box()
        ahead = inner_section(layout, settings, box.min.X)  # the cone narrows, so the strip's front end is its widest
        off_m = min(ahead.half_width_m - max(box.max.Y, -box.min.Y), ahead.half_height_m - max(box.max.Z, -box.min.Z))
        if abs(box.max.X - front) <= COVER_GAP_M and abs(off_m) <= COVER_GAP_M:
            found += strip.area_m2
    return found


def _collar_m(parts: Sequence[KitPart], full: KitPart, boom: TubePart, settings: FabricationSettings) -> float:
    """How deep the rings are that stand on `BM-2` and on each other without a gap and fit the boom."""
    front, depth = full.location.position.X, 0.0
    fit_m = boom.tube.od_m + settings.fit_clearance_m + TOUCH_M
    for ring in sorted(labelled(parts, RING_PREFIX), key=lambda p: -p.location.position.X):
        t = settings.sheet_for(ring.family).thickness_m
        if abs(ring.location.position.X + t - front) > TOUCH_M or _bore_m(ring, boom) > fit_m:
            break
        front, depth = front - t, depth + t
    return depth


def _fingers(parts: Sequence[KitPart], at: Sequence[float]) -> list[tuple[float, float]]:
    """(y0, y1) of the crutch's pieces that run right through the slab `at`."""
    found = []
    for piece in (p for p in parts if p.family == "crutch"):
        x0, box = piece.location.position.X, piece.outline.bounding_box()
        band = common(piece.outline, rect_face(at[0] - x0, box.min.Y, at[1] - x0, box.max.Y))
        for face in ([] if band is None else band.faces()):
            b = face.bounding_box()
            if b.min.X <= at[0] - x0 + TOUCH_M and b.max.X >= at[1] - x0 - TOUCH_M:
                found += [(b.min.Y, b.max.Y)]
    return found


def hold_of(kit: Kit, layout: AircraftLayout, settings: FabricationSettings) -> tuple[Optional[BoomHold], list[str]]:
    """(the boom's end as cut, what is missing or loose, in words); no hold when it could not be measured."""
    by_label = {p.label: p for p in kit.parts}
    boom = next((t for t in kit.tubes if t.label == BOOM_LABEL), None)
    missing = [label for label in (CONE_MOUNT, FULL_MOUNT) if label not in by_label]
    if missing or boom is None:
        gone = [*missing, *([BOOM_LABEL] if boom is None else [])]
        return None, [f"{' and '.join(gone)}, which the kit does not have"]
    cone, full = by_label[CONE_MOUNT], by_label[FULL_MOUNT]
    t = settings.sheet_for(full.family).thickness_m
    at = full.location.position.X, full.location.position.X + t
    fit_m, collar = boom.tube.od_m + settings.fit_clearance_m + TOUCH_M, _collar_m(kit.parts, full, boom, settings)
    section, aft = inner_section(layout, settings, at[0]), inner_section(layout, settings, cone.location.position.X + t)
    rim, cone_rim = _rim_m(full, section), _rim_m(cone, aft)
    fingers = _fingers(kit.parts, at)
    wide = sum(b - a for a, b in fingers)
    loose = []
    if collar <= 0.0:
        loose += [f"no collar stands on the front of {FULL_MOUNT}"]
    loose += [f"the hole of {part.label} does not fit the boom" for part in (full, cone) if _bore_m(part, boom) > fit_m]
    if boom.start_m[0] > at[0] - collar + TOUCH_M:
        loose += [f"the boom does not reach through the collar of {FULL_MOUNT}"]
    if boom.start_m[0] + boom.length_m < cone.location.position.X + t - TOUCH_M:
        loose += [f"the boom does not reach through {CONE_MOUNT}"]
    if len(fingers) != 2 or min(b - a for a, b in fingers) < LEAST_FINGER_M or fingers[0][0] * fingers[1][0] >= 0.0:
        loose += [f"{FULL_MOUNT} does not stand on the crutch on both sides of the boom"]
    edges = (FULL_MOUNT, rim, section.perimeter_m), (CONE_MOUNT, cone_rim, aft.perimeter_m)
    loose += [f"{label} does not reach the cover all round" for label, there, whole in edges
              if there < LEAST_RIM_SHARE * whole]
    if cone.location.position.X - at[0] < LEAST_APART_M:
        loose += [f"{FULL_MOUNT} and {CONE_MOUNT} stand less than {LEAST_APART_M * MM_PER_M:.0f} mm apart"]
    if loose:
        return None, loose
    ring = labelled(kit.parts, RING_PREFIX)[0].outline.bounding_box().size.X
    glue = cone_rim * t + _strips_m2(kit.parts, cone, layout, settings)
    y = sum(abs(a + b) for a, b in fingers) / 4.0
    return BoomHold(boom.tube, at[0] + 0.5 * t, cone.location.position.X + 0.5 * t, t, collar, ring, full, cone, rim,
                    glue, wide, y), []


# ------------------------------------------------------------------------------------------------ the checks ---
_Row = tuple[str, float, str, float]  # what, stress over allowable, case, load


def _glue_rows(at: BoomHold, case: BoomCase, twist_share: float, settings: FabricationSettings) -> list[_Row]:
    """Both mounts' glue. `twist_share`: what the cone would take of the twist if `BM-1` gripped the boom."""
    full_n = case.moment_nm / at.apart_m
    cone_n, pull_n = full_n + case.push_n, math.hypot(full_n, case.along_n)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)

    def arm_m(part: KitPart) -> float:
        size = part.outline.bounding_box().size
        return 0.25 * (size.X + size.Y)  # the edge's mean distance from the middle
    rim_m2, crutch_m2 = at.full_rim_m * at.sheet_m, 2.0 * at.finger_m * at.sheet_m
    cover = pull_n / rim_m2 + case.torque_nm / (rim_m2 * arm_m(at.full))
    crutch = pull_n / crutch_m2 + case.torque_nm / (crutch_m2 * at.finger_y_m)
    cone = cone_n / at.cone_glue_m2 + twist_share * case.torque_nm / (at.cone_glue_m2 * arm_m(at.cone))
    od, deep = at.tube.od_m, at.collar_m + at.sheet_m
    bond_m2, ring_m2 = math.pi * od * deep, 0.25 * math.pi * (at.ring_od_m**2 - od**2)
    bond = math.hypot(case.along_n / bond_m2, case.torque_nm / (bond_m2 * 0.5 * od))
    rings = case.along_n / ring_m2 + case.torque_nm / (ring_m2 * 0.25 * (at.ring_od_m + od))
    return [(f"glue of the boom's mount {FULL_MOUNT} to the cover, the crutch not helping",
             cover / BALSA_ROLLING_SHEAR_PA, case.name, full_n),
            (f"glue of {FULL_MOUNT} to the crutch, the cover not helping", crutch / ply_glue, case.name, full_n),
            (f"glue of the boom's mount {CONE_MOUNT} and its strips to the cover", cone / BALSA_ROLLING_SHEAR_PA,
             case.name, cone_n),
            ("glue of the boom in its collar", bond / ply_glue, case.name, case.along_n),
            (f"glue of the collar on {FULL_MOUNT}", rings / ply_glue, case.name, case.along_n)]


def _cover_rows(at: BoomHold, case: BoomCase, twist_share: float, layout: AircraftLayout,
                hatches: Sequence[stiff.Span], settings: FabricationSettings) -> list[_Row]:
    """The cone's cover right ahead of `BM-1`, and the pod's two sides beside an open hatch."""
    cover, full_n = settings.fuselage_cover_thickness_m, case.moment_nm / at.apart_m
    cone_n, size = full_n + case.push_n, at.cone.outline.bounding_box().size
    shear = (stiff.closed_shear_pa(layout.pod.section_at(at.cone_m), cover, cone_n)
             + twist_share * case.torque_nm / (2.0 * size.X * size.Y * cover))
    full = layout.pod.full_section
    bent = cone_n * at.apart_m / stiff.closed_shell(full, cover)[1]
    rows = [(f"cover of the tail cone beside {CONE_MOUNT}, sheared and twisted", shear / BALSA_SHEAR_PA, case.name,
             cone_n),
            ("cover of the tail cone, bent", bent / BALSA_CRUSH_PA, case.name, cone_n)]
    apart, tall = 2.0 * full.half_width_m - cover, 2.0 * full.half_height_m - cover
    for front, back in hatches:
        side_n = case.push_n / WALLS + case.torque_nm / apart
        shear = PEAK_SHEAR * side_n / (2.0 * (full.half_height_m - full.corner_radius_m) * cover)
        moment = case.moment_nm + case.push_n * (at.cone_m - front)
        past = case.torque_nm / apart * 0.5 * (back - front)  # each side bent by the twist, upright at both ends
        bent = moment / stiff.open_shell(full, cover)[1] + BENDING_FACTOR * past / (cover * tall**2)
        rows += [("the pod's sides beside the open hatch, sheared", shear / BALSA_SHEAR_PA, case.name, side_n),
                 ("the pod's sides beside the open hatch, bent", bent / BALSA_CRUSH_PA, case.name, side_n)]
    return rows


def _modulus_m3(outline: bd.Face, is_across: bool, off_m: float, sheet_m: float) -> float:
    """Section modulus of a sheet bent in its own plane, of the wood as cut on the line `off_m` from the boom's axis."""
    box = outline.bounding_box()
    line = (rect_face(off_m, box.min.Y, off_m + LOOK_M, box.max.Y) if is_across else
            rect_face(box.min.X, off_m, box.max.X, off_m + LOOK_M))
    band = common(outline, line)
    boxes = [f.bounding_box() for f in ([] if band is None else band.faces())]
    spans = [(b.min.Y, b.max.Y) if is_across else (b.min.X, b.max.X) for b in boxes]
    if not spans:
        return 0.0
    return sheet_m * sum((b**3 - a**3) / 3.0 for a, b in spans) / max(abs(v) for span in spans for v in span)


def _tilt_nm(at: BoomHold, case: BoomCase, reach_m: float, settings: FabricationSettings) -> float:
    """What the boom's slope in `BM-2` bends that sheet with, out of its plane (FIT_STIFFNESS_BASIS)."""
    slope = case.moment_nm * at.apart_m / (6.0 * settings.carbon_modulus_pa * at.tube.second_moment_m4)
    plate = BIRCH_PLY_STIFFNESS_PA * at.sheet_m**3 / 12.0
    strips = 3.0 * math.pi * plate * reach_m**3 / (reach_m - 0.5 * at.ring_od_m) ** 3
    return FIT_STIFFNESS * strips * slope


def _wood_rows(at: BoomHold, case: BoomCase, settings: FabricationSettings) -> list[_Row]:
    """The plywood round the boom, and both mounts bent in their own plane between the pod's walls. A motor's pull does
    not bend them: the crutch's fingers stand right beside the collar (`_glue_rows` has their glue)."""
    t, od, full_n = at.sheet_m, at.tube.od_m, case.moment_nm / at.apart_m
    cone_n, rows = full_n + case.push_n, []
    size = at.full.outline.bounding_box().size
    reach = 0.5 * max(size.X, size.Y)
    tilt, deep = _tilt_nm(at, case, reach, settings), at.collar_m + t
    pressed = {CONE_MOUNT: cone_n / (od * t), FULL_MOUNT: full_n / (od * deep) + BENDING_FACTOR * tilt / (od * deep**2)}
    rows += [(f"plywood round the boom in {label}", pa / settings.ply_bearing_allow_pa, case.name, cone_n)
             for label, pa in pressed.items()]
    beside_m = 0.5 * t + LOOK_M  # `BM-2` over its notches
    for part, push, off in ((at.cone, cone_n, 0.0), (at.full, full_n, beside_m)):
        wide = part.outline.bounding_box().size
        worst = max(push * free / 4.0 / max(_modulus_m3(part.outline, way, o, t), 1e-15)
                    for way, free, o in ((True, wide.X, 0.0), (False, wide.Y, off)))
        rows += [(f"{part.label} bent in its own plane", worst / PLY_TENSILE_ALLOW_PA, case.name, push)]
    return rows


def _slope_row(at: BoomHold, case: BoomCase, settings: FabricationSettings) -> _Row:
    """`BM-2` bent out of its plane by the boom's slope in it: the softer the boom, the more."""
    size = at.full.outline.bounding_box().size
    reach = 0.5 * max(size.X, size.Y)
    tilt, t = _tilt_nm(at, case, reach, settings), at.sheet_m
    inner, worst = 0.5 * at.ring_od_m, 0.0
    for k in range(LOOKS):
        r = inner + (reach - inner) * (k + 0.5) / LOOKS
        hoop = bd.Face(bd.Wire([bd.Edge.make_circle(r + LOOK_M)])).cut(bd.Face(bd.Wire([bd.Edge.make_circle(r)])))
        wood = shape_area(common(at.full.outline, hoop)) / LOOK_M
        whole = 2.0 * math.pi * min(r, 0.5 * min(size.X, size.Y))
        turned = tilt / (math.pi * reach) * (reach - r)  # N m a radian of the plate
        if wood > 0.25 * whole:  # further out only the corners are left, and the cover holds the edge
            worst = max(worst, BENDING_FACTOR * turned * 2.0 * math.pi / (wood * t**2))
    return (f"{FULL_MOUNT} bent by the boom's slope in it", worst / BIRCH_PLY_BENDING_WORST_PA, case.name,
            case.moment_nm / at.apart_m)


def _tube_checks(at: BoomHold, case: BoomCase, settings: FabricationSettings) -> list[TabCheck]:
    """The tube where it is bent most, at `BM-1`; and with a wire's hole in it, wherever that is. The factor is in it."""
    plain = tube_ratio(at.tube, ((case.moment_nm, case.torque_nm),), settings)
    holed = tube_ratio(at.tube, ((HOLE_FACTOR * case.moment_nm, HOLE_FACTOR * case.torque_nm),), settings)
    hole = f"the tail boom at a {WIRE_HOLE_M * MM_PER_M:.0f} mm hole for its wires"
    return [TabCheck(f"the tail boom bent and twisted at {CONE_MOUNT}", plain, case.name, case.push_n, "stress"),
            TabCheck(hole, holed, case.name, case.push_n, "stress")]


def checks(at: BoomHold, cases: Sequence[BoomCase], layout: AircraftLayout, hatches: Sequence[stiff.Span],
           settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Each check at its worst case, the safety factor in it."""
    cone = stiff.cone_twist_nm_rad(layout, (at.full_m, at.cone_m), settings)
    share = cone / (cone + stiff.boom_twist_nm_rad(at.tube, at.apart_m, settings))
    rows = [row for case in cases for row in (*_glue_rows(at, case, share, settings),
                                             *_cover_rows(at, case, share, layout, hatches, settings),
                                             *_wood_rows(at, case, settings))]
    found = [TabCheck(name, settings.safety_factor * ratio, case, load, "part") for name, ratio, case, load in rows]
    slopes = [_slope_row(at, case, settings) for case in cases]
    found += [TabCheck(name, settings.safety_factor * ratio, case, load, "slope") for name, ratio, case, load in slopes]
    found += [check for case in cases for check in _tube_checks(at, case, settings)]
    names = dict.fromkeys(check.name for check in found)
    return tuple(max((c for c in found if c.name == name), key=lambda c: c.ratio) for name in names)


def end_checks(at: BoomHold, layout: AircraftLayout, hatches: Sequence[stiff.Span],
               settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Every check under a push of 1 N on the boom's end with nothing else on it: the greatest push that passes them all
    is one over the worst."""
    boom = layout.tail_boom
    assert boom is not None
    one = BoomCase("", 1.0, boom.x_end_m - at.cone_m)
    return checks(at, (one,), layout, hatches, settings)


def strike_check(strike: TailStrike) -> TabCheck:
    """The take-off rotation the gear is made for over the nose-up angle at which the tail touches standing, the legs
    at their sag (Task 13f fix round 1: a touch in a landing, with the legs at their give, is the tail skid's,
    `boom_loads.SKID_BASIS`); endless when it touches level."""
    ratio = math.inf if strike.angle_deg <= 0.0 else ROTATION_ANGLE_DEG / strike.angle_deg
    return TabCheck(f"the way of {strike.what} to the ground", ratio,
                    f"{ROTATION_ANGLE_DEG:.0f} degrees nose-up on the main wheels, standing", 0.0)


def _settled_skid(found: tuple[TabCheck, ...], layout: AircraftLayout, masses: Sequence[mp.MassItem],
                  strike: Optional[TailStrike]) -> tuple[tuple[TabCheck, ...], Optional[float], Optional[str]]:
    """The skid's case at the least give that clears it (`tail_skid.searched_give_m`), with that give; where none
    fits, its checks leave the faults for a note to the user (`tail_skid.SKID_NOTE_BASIS`), its figures at the largest
    give that fits (SKID_GIVE_M where none does). The checks go as the push, so as 1 / give."""
    rows = [check for check in found if check.case == SKID]
    worst = max((check.ratio for check in rows), default=0.0)
    if worst <= 1.0:
        return found, None, None

    def fits(give_m: float) -> bool:
        return holds(skid_at(layout, masses, give_m))
    give = searched_give_m(worst, fits)
    rest = tuple(check for check in found if check.case != SKID)
    if give is not None:
        scale = SKID_GIVE_M / give
        return (*rest, *(dataclasses.replace(c, ratio=c.ratio * scale, load_n=c.load_n * scale) for c in rows)), \
            give, None
    most = largest_give_m(fits) or SKID_GIVE_M
    scale = SKID_GIVE_M / most
    over = [(check.name, check.ratio * scale) for check in rows if check.ratio * scale > 1.0]
    angle = math.nan if strike is None else strike.bent_deg
    return rest, None, skid_note(angle, skid_at(layout, masses, most).push_n, over, most)


# ------------------------------------------------------------------------------------------------ the report ---
def fault(found: Sequence[TabCheck], loose: Sequence[str] = ()) -> Optional[str]:
    """Why the kit does not hold its tail boom, in words for its build sheet; None when it does."""
    failing = sorted((check for check in found if not tabs.passes((check,))), key=lambda check: -check.ratio)
    said = [*loose, *(f"{check.name}, {check.ratio:.2f} times its limit in {check.case}"
                      if math.isfinite(check.ratio) else f"{check.name}: there is none" for check in failing)]
    if not said:
        return None
    return f"Do not build or fly this kit: what holds its tail boom is too weak or loose: {'; '.join(said)}"


def with_boom(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with the report on its tail boom's mounts and their note; any other kit as it is."""
    if layout.pod.is_round or layout.tail_boom is None:
        return kit
    at, loose = hold_of(kit, layout, settings)
    if at is None:
        said = fault((), loose)
        assert said is not None
        return dataclasses.replace(kit, boom=BoomReport((), (said,)))
    masses = [*(e.item for e in kit_mass_entries(kit, settings)), *(c.mass_item() for c in components)]
    masses = [item for item in masses if item.mass_kg > 0.0]
    openings = [(h.x0_m, h.x1_m) for h in kit.hatches]
    found = checks(at, boom_cases(sizing, layout, components, masses, at.cone_m, settings), layout, openings, settings)
    strike = tail_strike(sizing, layout, masses, at.tube.od_m)
    found, skid_give, skid_words = _settled_skid(found, layout, masses, strike)
    if strike is not None:
        found = (*found, strike_check(strike))
    said = fault(found)
    root = stiff.root_stiffness(layout, at.tube, (at.full_m, at.cone_m), openings, settings)
    pushed = end_checks(at, layout, openings, settings)
    swung = [*masses, *(mp.point_item("servo", kg, (x, 0.0, layout.tail_boom.z_m)) for kg, x in tail_servos(layout))]
    flutter = boom_flutter(flexible_boom(layout, at.tube, root, settings), swung,
                           tail_panels_of(layout.tail_surfaces, layout.tail_boom.z_m), air_properties(0.0)[0],
                           VNE_TO_CRUISE * (sizing.v_cruise_ms or sizing.v_loiter_ms))
    report = BoomReport(found, (said,) if said is not None else (), root, strike,
                        1.0 / max(check.ratio for check in pushed), pushed,
                        flutter,
                        any(part.label == "MP-B" for part in kit.parts), skid_give)
    notes = (boom_note(report, at, sizing, layout, settings), *([] if skid_words is None else [skid_words]))
    return dataclasses.replace(kit, boom=report, notes=(*notes, *kit.notes))
