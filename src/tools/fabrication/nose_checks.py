"""Whether a flat pod's blunt nose holds its motor, its nose wheel and its camera (SI, aircraft frame), on the parts as
cut (`nose_mount`) and under the loads of `nose_loads`; and what the build sheet says of it.

**The way of the loads.** The firewall is a plate between the two cheeks. The cheeks are two beams on edge, held where
they end, at the first former, by their glue to the pod's cover. Up and down they bend on edge. A push across the pod
bends them flat, both together, and turns the nose about the pod's axis: one cheek then carries up what the other
carries down. The belly is open for the camera and the top is thin, so the cover ahead of the first former counts for
nothing but as what the cheeks are glued to; behind it the sides and the belly count, not the top, which the battery's
hatch opens. Pushes of either sign are added up without looking at their signs, and nothing is taken off for the mass
that a stopping nose carries itself. All of that is on the safe side."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.camera_fit import low_camera_fault
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME
from src.tools.aero_cad.nose_gear import (ARM_M, BLOCK_AFT_M, BLOCK_WIDTH_M, LOWER_BLOCK_M, LOWER_SEAT_M, SEAT_M,
                                          SERVO_TORQUE_NM, UPPER_SEAT_M, WORDS, NoseLeg, leg_clashes)
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication import nose_leg_parts, nose_leg_strength as strength
from src.tools.fabrication.boom_parts import MOTOR_BOLT_CIRCLES_M
from src.tools.fabrication.cowl_fit import cowl_fit
from src.tools.fabrication.motor_screws import Pocket, ScrewAccess, screw_access
from src.tools.fabrication import nose_mount as nose
from src.tools.fabrication import nose_plate
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import BoughtPart, Kit, KitPart, part_solid
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_loads import (LANDING_DRAG, NOSE_CRUSH_M, TORQUE_NOT_CHECKED, NoseLoads,
                                              WheelLoad, nose_loads)
from src.tools.fabrication.rib_outline import common, rect_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.wood_basis import (BALSA_CRUSH_PA, BALSA_ROLLING_SHEAR_PA, BIRCH_FLAT_CRUSH_PA,
                                              BIRCH_PLY_BENDING_9MM_PA, BIRCH_PLY_BENDING_PA,
                                              BIRCH_PLY_PLANAR_SHEAR_PA)
from src.tools.fabrication.nose_extras import COWL_KG_M3, extras
from src.tools.fabrication.nose_leg_words import leg_words
from src.tools.fabrication.steering_room import DRIVER_M, REACH_ROW, reach_rows, steering_faults
from src.tools.fabrication.steering_rows import load_torque_nm, rod_force_n, steering_rows
from src.tools.gear import NOSE_COLLAR_M, nose_leg_x_m
from src.units import G0, MM_PER_M

SEPARATE_CASES_BASIS: Final[str] = (
    "Task 13f fix round 1: the ground load conditions of 14 CFR 23 read (1-1-11 edition: 23.473, 23.481 to 23.497) "
    "combine no engine thrust with a landing; thrust and torque are flight conditions (23.361, not read here). No "
    "source read pairs a landing's peak with full thrust, so the firewall is checked under each alone")
CHEEKS: Final[int] = 2
WALLS: Final[int] = 2  # the pod's sides
# `BIRCH_PLY_BENDING_PA` is for two sheets glued (the firewall has three: `firewall_bending_pa`). The camera's plate is one 3 mm sheet: the same
# handbook has more, 65.9 MPa, for one board of 3 plies whose outer grain runs along the span, so the lower figure
# stands.
BIRCH_PLY_STIFFNESS_PA: Final[float] = 6.8e9
BIRCH_PLY_STIFFNESS_BASIS: Final[str] = (
    "the lower of the two directions of 4 mm birch plywood in tension and compression, Handbook of Finnish Plywood, "
    "table 3-2 (`wood_basis.BIRCH_PLY_OVER_BALSA_BASIS`), used for a 3 mm sheet that buckles")
SCREW_M: Final[float] = 0.003
SCREWS: Final[int] = 4  # in the motor's plate and in the camera
BLOCK_SCREWS: Final[int] = 2  # in each block of the leg
WASHER_M: Final[float] = 0.009
LEG_WASHER_M: Final[float] = 0.012  # behind the blocks of the nose wheel's leg
WASHER_HOLE_M: Final[float] = 0.0032
SCREW_BASIS: Final[str] = (
    "what the build sheet asks for: M3 screws, each with a washer 9 mm across and a 3.2 mm hole. The motor's stand on "
    "the smallest circle its plate has slots for")
MOTOR_CIRCLE_M: Final[float] = 0.016
WIDEST_CAMERA_M: Final[float] = 0.100  # by dealers' pages (pod-ends study of 2026-12-24, source 6)
TYRE_M: Final[float] = 0.010  # stand-in: half the patch the wheel turns on, standing
TYRE_FRICTION: Final[float] = 0.8  # `jsbsim_exporter.STATIC_FRICTION`
OFF_LINE_M: Final[float] = 0.001  # how far beside the wire's line the wheel may run, on the sheet
WEIGHINGS: Final[int] = 4  # at most, each with the leg that the one before asks for
WEIGHED_TO_KG: Final[float] = 0.0005
LOOKS: Final[int] = 60  # stations along a cheek
LOOK_M: Final[float] = 1e-5
FLIGHT: Final[str] = "the limit load factor with full thrust and a turn"
SLAP: Final[str] = "the nose slapping down"
RUN_IN: Final[str] = "running in nose first at 2.1 m/s"
STEERING_CLEAR: Final[str] = (
    " The steering servo with its ears, its horn and its rod over their whole travel stand clear of everything round "
    "them and inside the pod's skin (`steering_room`).")
NOT_CHECKED: Final[tuple[str, ...]] = (
    "whether the air through the cowl's front is enough for the motor and its speed controller",
    "the nose wheel's axle and the solder of the steering pin in the collar",
    nose_plate.NOT_CHECKED,
    "the hole in the belly the leg comes out of",
    "the steering servo's own arm and gears and the rod's clevis, which are bought",
    "the glue of NV-1 on the stop NV-2 across its face (in peel): no flatwise-tension allowable of birch plywood or "
    "its glue is read; the servo's couple on NV-1 is carried in bearing between the stop and the cap NV-3 instead",
    "the spring and the wire when they are used often",
    "the screws of the camera, whose pattern its maker gives",
    "vibration, and a propeller out of balance",
    "running in nose first at flying speed, which breaks this nose",
    "the foam cowl and its hold on the firewall",
    "whether the cowl's foam lip, 3 mm round its air at its front and round the motor's bore (a stand-in), holds its "
    "shape: look at it")


@dataclass(frozen=True)
class NoseGeometry:
    """The nose as cut, measured from its parts."""

    parts: Mapping[str, KitPart]
    sheet_m: float  # of plywood: the hangers', the box's, the corner blocks' sheets
    firewall_m: tuple[float, float, float]  # sheets together, free width between the cheeks, height
    x_m: tuple[float, float]  # the cheeks, from the firewall's back to the first former
    crutch_m: float  # where the crutch starts
    apart_m: float  # the middles of the cheeks
    pod_m: tuple[float, float]  # the cover's thickness and the pod's height
    tabs_m: tuple[tuple[float, float], ...] = nose.CHEEK_TABS_Z_M  # the cheeks' tabs in the firewall, as cut (z)
    cheek_t_m: float = 0.0  # a cheek's sheets together (`cheek_thickness_m`); 0: one sheet, `sheet_m`
    box_t_m: float = 0.0  # a side of the motor's box, its sheets together (`box_side_m`); 0: one sheet

    @property
    def cheek_m(self) -> float:
        return self.cheek_t_m or self.sheet_m

    @property
    def box_m(self) -> float:
        return self.box_t_m or self.sheet_m


GLUED_PLATES_BASIS: Final[str] = (
    "Task 13p: a cheek of two 3 mm sheets and a motor-box side of two are glued face to face over their whole area and "
    "checked as one plate of the two thicknesses together (bending, shear, crushing, and buckling with t^3): full "
    "bonding is assumed (epoxy over every face, no slip between the sheets); the plywood figures stay the thin "
    "sheet's")


def box_side_m(parts: Mapping[str, KitPart], settings: FabricationSettings) -> float:
    """A side of the motor's box, its sheets glued face to face (`nose_mount.BOX_SIDE_SHEETS`), as cut."""
    sheets = [label for label in parts if label.startswith(nose.BOX_LABELS[1])]
    return len(sheets) * settings.sheet_for(nose.FAMILY).thickness_m


def cheek_thickness_m(parts: Mapping[str, KitPart], settings: FabricationSettings) -> float:
    """A cheek's sheets glued face to face (`nose_mount.CHEEK_SHEETS`), as cut: the right one's sheets."""
    sheets = [label for label in parts if label.startswith(f"{nose.CHEEK_PREFIX}R")]
    return len(sheets) * settings.sheet_for(nose.FAMILY).thickness_m


def tab_spans_m(cheek: KitPart, firewall_m: tuple[float, float]) -> list[tuple[float, float]]:
    """(bottom, top) of each of a cheek's tabs as cut, in the firewall from its front to its back face (aircraft x, z:
    a cheek is drawn so), lowest first."""
    box = cheek.outline.bounding_box()
    found = common(cheek.outline, rect_face(firewall_m[0], box.min.Y, firewall_m[1] - LOOK_M, box.max.Y))
    spans = [] if found is None else [(f.bounding_box().min.Y, f.bounding_box().max.Y) for f in found.faces()]
    return sorted(spans)


def geometry_of(parts: Sequence[KitPart], layout: AircraftLayout, settings: FabricationSettings) -> NoseGeometry:
    held = {p.label: p for p in parts if nose.nose_label(p.label)}
    sheet, walls = settings.sheet_for(nose.FAMILY).thickness_m, [held[label] for label in nose.FIREWALL_LABELS]
    front, thick = walls[0].location.position.X, settings.sheet_for("bulkhead").thickness_m * len(walls)
    cheek_t = cheek_thickness_m(held, settings)
    inner = held[f"{nose.CHEEK_PREFIX}R"].location.position.Y - cheek_t
    cheek = held[f"{nose.CHEEK_PREFIX}R"].outline.bounding_box()
    crutch = min(p.location.position.X + p.outline.bounding_box().min.X for p in parts if p.family == "crutch")
    tabs = tuple(tab_spans_m(held[f"{nose.CHEEK_PREFIX}R"], (front, front + thick)))
    return NoseGeometry(held, sheet, (thick, 2.0 * inner, walls[0].outline.bounding_box().size.Y),
                        (front + thick, cheek.max.X), crutch, 2.0 * inner + cheek_t,
                        (settings.fuselage_cover_thickness_m, layout.pod.height_m), tabs, cheek_t,
                        box_side_m(held, settings))


def _wood_at(part: KitPart, x_m: float) -> tuple[float, float]:
    """(height, section modulus over the thickness) of a plate on edge as cut at station `x_m`."""
    box = part.outline.bounding_box()
    faces = common(part.outline, rect_face(x_m, box.min.Y, x_m + LOOK_M, box.max.Y)).faces()
    spans = [(f.bounding_box().min.Y, f.bounding_box().max.Y) for f in faces]
    high = sum(b - a for a, b in spans)
    second = sum((b**3 - a**3) / 3.0 for a, b in spans)
    return high, second / max(abs(z) for span in spans for z in span)


@dataclass(frozen=True)
class _Push:
    """One load on the nose: forces up at stations, moments about the pitch axis, a push across the pod at a height, a
    twist about the pod's axis and a push along the pod."""

    case: str
    up: tuple[tuple[float, float], ...] = ()
    pitch_nm: float = 0.0
    across_n: float = 0.0
    across_z_m: float = 0.0
    twist_nm: float = 0.0
    along_n: float = 0.0

    def bending_nm(self, x_m: float) -> float:
        return sum(abs(n) * max(x_m - at, 0.0) for at, n in self.up) + abs(self.pitch_nm)

    @property
    def up_n(self) -> float:
        return sum(abs(n) for _, n in self.up)

    @property
    def turn_nm(self) -> float:
        return abs(self.twist_nm) + abs(self.across_n * self.across_z_m)


def _arm_m(load: WheelLoad, leg: NoseLeg) -> float:
    """How far below the pod's axis the wheel is pushed: at the axle, sideways at the ground (14 CFR 23.499)."""
    return abs(leg.ground_z_m if load.across_n else leg.axle_z_m)


def _wheel_push(load: WheelLoad, leg: NoseLeg) -> _Push:
    arm = _arm_m(load, leg)
    return _Push(load.case, ((leg.x_m, load.up_n),), load.along_n * arm, load.across_n, arm, along_n=load.along_n)


def _pushes(loads: NoseLoads, camera: Optional[PlacedComponent], settings: FabricationSettings) -> list[_Push]:
    n_ms2, motor = settings.n_limit * G0, loads.motor
    held = [] if camera is None else [(camera.center_m[0], camera.mass_kg * n_ms2)]
    held += [] if motor is None else [(motor.x_m, motor.mass_kg * n_ms2)]
    turning, thrust, torque = (0.0, 0.0, 0.0) if motor is None else (motor.gyro_nm, motor.thrust_n, motor.torque_nm)
    pushes = [_Push(FLIGHT, tuple(held), turning, twist_nm=torque, along_n=thrust)]
    if camera is not None:
        low = abs(camera.center_m[2])
        pushes += [_Push(FLIGHT, ((camera.center_m[0], camera.mass_kg * G0),), 0.0, held[0][1], low)]
    if loads.leg is not None:
        pushes += [_wheel_push(load, loads.leg) for load in loads.wheel]
    return [*pushes, _Push(RUN_IN, along_n=loads.run_in_n)]


# ------------------------------------------------------------------------------------------------ the checks ---
_Row = tuple[str, float, str, float]  # what, stress over allowable, case, load


def _cheek_rows(at: NoseGeometry, push: _Push, settings: FabricationSettings) -> list[_Row]:
    """One cheek at its worst station: bent on edge and flat, pressed, sheared; and buckled beside the camera."""
    cheek, (x0, x1), t = at.parts[f"{nose.CHEEK_PREFIX}R"], at.x_m, at.cheek_m
    couple_n = push.turn_nm / at.apart_m  # up on one cheek, down on the other
    bent, sheared = 0.0, 0.0
    for k in range(LOOKS):
        x = x0 + (x1 - x0) * (k + 0.5) / LOOKS
        high, modulus = _wood_at(cheek, x)
        on_edge = (push.bending_nm(x) / CHEEKS + couple_n * (x - x0)) / (modulus * t)
        flat = BENDING_FACTOR * push.across_n / CHEEKS * 0.5 * (x1 - x0) / (high * t**2)  # held upright at both ends
        bent = max(bent, on_edge + flat + push.along_n / CHEEKS / (high * t))
        sheared = max(sheared, PEAK_SHEAR * (push.up_n / CHEEKS + couple_n) / (high * t))
    load = max(push.up_n, push.along_n, push.across_n)
    rows = [("the cheeks NC-R and NC-L bent", bent / PLY_TENSILE_ALLOW_PA, push.case, load),
            ("the cheeks sheared", sheared / settings.ply_shear_allow_pa, push.case, load)]
    free = at.crutch_m - x0  # ahead of the crutch: beside a camera in the chin, or the nose leg's room (task 17d)
    if free <= LOOK_M:
        return rows
    limit_n = math.pi**2 * BIRCH_PLY_STIFFNESS_PA * nose.CHEEK_HEIGHT_M * t**3 / 12.0 / free**2
    beside = "the camera" if nose.CAMERA_PLATE in at.parts else "the leg's room"  # the crutch starts behind it
    return [*rows, (f"the cheeks buckled beside {beside}", push.along_n / CHEEKS / limit_n, push.case, push.along_n)]


def _open_shell_m3(cover_m: float, tall_m: float, wide_m: float) -> float:
    """The section modulus of the pod's cover without its top: two sides and the belly, which is closed behind the
    camera."""
    sides, belly = WALLS * tall_m, wide_m
    drop = belly * 0.5 * tall_m / (sides + belly)  # of the neutral line under the middle
    second = cover_m * (WALLS * tall_m**3 / 12.0 + sides * drop**2 + belly * (0.5 * tall_m - drop) ** 2)
    return second / (0.5 * tall_m + drop)


def _joint_rows(at: NoseGeometry, push: _Push, settings: FabricationSettings) -> list[_Row]:
    """The cheeks' glue to the cover, in their whole length, and to the crutch; and the pod's two sides behind them."""
    (x0, x1), high = at.x_m, nose.CHEEK_HEIGHT_M
    long, middle, (cover, tall) = x1 - x0, 0.5 * (x0 + x1), at.pod_m
    couple_n = push.turn_nm / at.apart_m
    each_n = push.up_n / CHEEKS + couple_n
    turned = push.bending_nm(middle) / CHEEKS + couple_n * 0.5 * long
    polar = long * high * (long**2 + high**2) / 12.0
    glue = (math.hypot(each_n, push.along_n / CHEEKS) / (long * high) + turned * 0.5 * math.hypot(long, high) / polar
            + push.across_n / CHEEKS / (long * high))
    walls = push.bending_nm(x1) + CHEEKS * couple_n * long
    shell_pa = walls / _open_shell_m3(cover, tall, at.apart_m)
    crutch_m2 = (x1 - at.crutch_m - nose.STRIP_WIDTH_M) * (
        settings.sheet_for("crutch").thickness_m + 2.0 * at.sheet_m)  # the lying strips, one sheet each
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    load = max(push.up_n, push.along_n, push.across_n)
    return [("glue of the cheeks to the pod's cover", glue / BALSA_ROLLING_SHEAR_PA, push.case, load),
            ("the pod's cover behind the first former", shell_pa / BALSA_CRUSH_PA, push.case, load),
            ("glue of the cheeks and their strips to the crutch",
             math.hypot(push.along_n, push.across_n) / CHEEKS / crutch_m2 / ply_glue, push.case, load)]


def _tab_rows(at: NoseGeometry, push: _Push, settings: FabricationSettings) -> list[_Row]:
    """The cheeks' tabs in the firewall: pressed from above or below, and pulled out of it, where only their glue holds.
    A firewall pushed back bears on the cheeks' ends."""
    deep, t, spans = at.firewall_m[0], at.cheek_m, at.tabs_m
    each_n = push.up_n / CHEEKS + push.turn_nm / at.apart_m
    high = min(b - a for a, b in spans)
    lever = sum(b + a for a, b in spans if a > 0.0) / sum(1 for a, _ in spans if a > 0.0)  # upper to lower tab
    pull = push.along_n / CHEEKS / len(spans) if push.case == FLIGHT else 0.0
    pull += push.pitch_nm / CHEEKS / lever
    glued = deep * (high + 2.0 * t)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    load = max(push.up_n, push.along_n, push.across_n)
    side = PEAK_SHEAR * (push.across_n / CHEEKS / len(spans)) / (high * t)
    crushed = each_n / len(spans) / (t * deep)
    return [("the cheeks' tabs crushed in the firewall", crushed / settings.ply_bearing_allow_pa, push.case, load),
            ("the cheeks' tabs sheared", math.hypot(PEAK_SHEAR * each_n / len(spans) / (high * t), side)
             / settings.ply_shear_allow_pa, push.case, load),
            ("glue of the cheeks' tabs in the firewall", pull / glued / ply_glue, push.case, load)]


def _strip_pa(at: NoseGeometry, push_n: float, patch_m: float, room_m: float) -> float:
    """Bending of the firewall between the cheeks under a push over `patch_m` of its middle. It spreads at 45 degrees up
    and down, over `room_m` of the firewall's height at most."""
    thick, free, _ = at.firewall_m
    wide = min(room_m, patch_m + free)
    return BENDING_FACTOR * push_n * (free / 4.0 - patch_m / 8.0) / (wide * thick**2)


def _box_pa(at: NoseGeometry, push_n: float, room_m: float) -> float:
    """The same under the two sides of the motor's box, each with half the push."""
    thick, free, _ = at.firewall_m
    aside = 0.5 * free - (nose.BOX_INNER_Y_M + 0.5 * at.box_m)
    wide = min(room_m, 2.0 * nose.BOX_HALF_HEIGHT_M + 2.0 * aside)
    return BENDING_FACTOR * 0.5 * push_n * aside / (wide * thick**2)


def _firewall_rows(at: NoseGeometry, loads: NoseLoads, plate_m: Optional[float]) -> list[_Row]:
    """The firewall bent between the cheeks: by the motor, by the leg's blocks, which push at one height and pull at the
    other, and by a nose that runs in. Less the holes beside the motor's plate, over the whole height."""
    height, free, rows = at.firewall_m[2], at.firewall_m[1], []
    name, wall = "the firewall bent", at.parts[nose.FIREWALL_LABELS[0]]
    holes = max((w.bounding_box().size.Y for w in wall.outline.inner_wires()), default=0.0)
    if loads.motor is not None and plate_m is not None:
        m = loads.motor
        apart = 2.0 * nose.BOX_INNER_Y_M + at.box_m
        push = m.thrust_n + 2.0 * (m.gyro_nm + m.torque_nm) / apart
        rows += [(name, _box_pa(at, push, height - holes), FLIGHT, m.thrust_n),
                 (name, _box_pa(at, loads.run_in_n, height - holes), RUN_IN, loads.run_in_n)]
    else:  # spread by the cowl over the whole firewall
        wood = (height - holes) * at.firewall_m[0] ** 2
        rows += [(name, BENDING_FACTOR * loads.run_in_n * free / 8.0 / wood, RUN_IN, loads.run_in_n)]
    if loads.leg is not None:  # the block on its back face, over the lower half (Task 13f)
        leg_pa = [(_strip_pa(at, _bearing_n(loads, load), BLOCK_WIDTH_M, 0.5 * height - 0.5 * holes), load)
                  for load in loads.wheel]
        rows += [(name, pa, load.case, load.up_n) for pa, load in leg_pa]  # alone: SEPARATE_CASES_BASIS
    allowable = firewall_bending_pa(len(nose.FIREWALL_LABELS))
    return [(what, pa / allowable, case, n) for what, pa, case, n in rows]


def firewall_bending_pa(sheets: int) -> float:
    """The bending strength of the firewall's 3 mm sheets glued into one panel: the board of table 3-2 at its
    thickness or the next thicker one (`wood_basis`)."""
    return {2: BIRCH_PLY_BENDING_PA, 3: BIRCH_PLY_BENDING_9MM_PA}[sheets]


def _bearing_n(loads: NoseLoads, load: WheelLoad) -> float:
    """What the wire pushes with at the block's lower bushing and pulls with at its upper one (Task 13f: both in one
    block; the spring's push goes up into the plate, `_plate_rows`)."""
    leg = loads.leg
    assert leg is not None
    level = max(load.along_n, load.across_n)
    return level * (leg.bearings_z_m[0] + _arm_m(load, leg)) / leg.bearing_m + level


def _screw_rows(loads: NoseLoads) -> list[_Row]:
    """The screws' washers pressed into the plywood, and their shanks against it."""
    washer_m2, rows = 0.25 * math.pi * (WASHER_M**2 - WASHER_HOLE_M**2), []
    large_m2 = 0.25 * math.pi * (LEG_WASHER_M**2 - WASHER_HOLE_M**2)
    if loads.motor is not None:
        m = loads.motor
        pull = m.thrust_n / SCREWS + m.gyro_nm / MOTOR_CIRCLE_M / 2.0
        rows += [("washers of the motor's screws pressed into its box", pull / washer_m2 / BIRCH_FLAT_CRUSH_PA,
                  FLIGHT, m.thrust_n)]
    if loads.leg is not None:
        rows += [("washers of the nose leg's screws pressed into the firewall",
                  _bearing_n(loads, load) / BLOCK_SCREWS / large_m2 / BIRCH_FLAT_CRUSH_PA, load.case, load.up_n)
                 for load in loads.wheel]
    return rows


def _shank_rows(at: NoseGeometry, loads: NoseLoads, settings: FabricationSettings) -> list[_Row]:
    deep, rows = at.firewall_m[0] * SCREW_M * settings.ply_bearing_allow_pa, []
    if loads.motor is not None:
        across = math.hypot(loads.motor.mass_kg * settings.n_limit * G0 / SCREWS,
                            loads.motor.torque_nm / (0.5 * MOTOR_CIRCLE_M) / SCREWS)
        rows += [("the motor's screws against its box", across / deep, FLIGHT, loads.motor.thrust_n)]
    if loads.leg is not None:  # across the pod, and up by the bushings' friction (the spring pushes on the plate)
        count = BLOCK_SCREWS
        rows += [("the nose leg's screws against the firewall",
                  math.hypot(strength.FRICTION * 2.0 * _bearing_n(loads, w), w.across_n) / count / deep, w.case,
                  w.up_n) for w in loads.wheel]
    return rows


def _box_rows(at: NoseGeometry, loads: NoseLoads, settings: FabricationSettings) -> list[_Row]:
    """The box that holds the motor ahead of the firewall: its two sides carry everything, on edge, as beams held at the
    firewall; their tabs' glue alone holds the pull of the thrust."""
    m = loads.motor
    if m is None:
        return []
    if any(label not in at.parts for label in nose.BOX_LABELS):
        return [("the box ahead of the firewall, which the kit does not have", math.inf, FLIGHT, m.thrust_n)]
    t, high = at.box_m, 2.0 * nose.BOX_HALF_HEIGHT_M
    sides, apart = 2, 2.0 * nose.BOX_INNER_Y_M + t
    reach = at.x_m[0] - at.firewall_m[0] - m.x_m
    tab, tabs_n = nose.BOX_TABS_Z_M[0][1] - nose.BOX_TABS_Z_M[0][0], len(nose.BOX_TABS_Z_M)
    lever = sum(a + b for a, b in nose.BOX_TABS_Z_M if a > 0.0)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    glued = at.sheet_m * 2.0 * (tab + t)  # of one tab (a side's sheets) in the front plate, one sheet deep
    rows: list[_Row] = []
    for case, accel, turning, twist, along, is_pull in (
            (FLIGHT, settings.n_limit * G0, m.gyro_nm, m.torque_nm, m.thrust_n, True),
            (SLAP, loads.stop_ms2 + G0, 0.0, 0.0, 0.0, False),
            (RUN_IN, 0.0, 0.0, 0.0, loads.run_in_n, False)):
        weight = m.mass_kg * accel
        bent, couple = weight * reach + turning, twist / apart
        on_edge = (bent / sides + couple * reach) / (t * high**2 / BENDING_FACTOR)
        # a turn sideways, both ends held
        flat = turning / apart / sides * BENDING_FACTOR * 0.25 * reach / (high * t**2)
        load = max(weight, along)
        pull = (along / sides + turning / apart if is_pull else 0.0) / tabs_n + bent / sides / lever
        bent_pa = on_edge + flat + along / sides / (high * t)
        rows += [("the sides of the motor's box bent", bent_pa / PLY_TENSILE_ALLOW_PA, case, load),
                 ("the sides of the motor's box sheared", PEAK_SHEAR * (weight / sides + couple) / (high * t)
                  / settings.ply_shear_allow_pa, case, load),
                 ("glue of the motor's box in its tabs", pull / glued / ply_glue, case, load),
                 ("the firewall crushed under the motor's box", (0.0 if is_pull else along) / sides
                  / (t * (high - tabs_n * tab)) / BIRCH_FLAT_CRUSH_PA, case, load)]
    return rows


def _corner_rows(at: NoseGeometry, push: _Push, settings: FabricationSettings) -> list[_Row]:
    """A push across the pod bends the cheeks flat between two ends that hold them square: at each end their corner
    blocks, glued to the firewall and to the first former, and the cheek's own end."""
    (x0, x1), wide = at.x_m, at.sheet_m * (1.0 + nose.UPRIGHT_SHEETS)
    blocks = [p for label, p in at.parts.items() if label.startswith(f"{nose.STRIP_PREFIX}R1")
              or label.startswith(f"{nose.STRIP_PREFIX}R2")]
    if len(blocks) < 2 * nose.UPRIGHT_SHEETS:
        return [("the cheeks' corner blocks, which the kit does not have", math.inf, push.case, push.across_n)]
    high = sum(p.outline.bounding_box().size.Y for p in blocks) / nose.UPRIGHT_SHEETS
    held = push.across_n / CHEEKS * 0.5 * (x1 - x0)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    pulled = BENDING_FACTOR * held / (high * wide**2)
    return [("glue of the cheeks' corner blocks to firewall and former", pulled / ply_glue, push.case, push.across_n)]


def _leg_checks(loads: NoseLoads, settings: FabricationSettings) -> list[TabCheck]:
    """The leg's own steel and what its spring stands on, and the servo that turns it: the wheel turned on the spot, or
    held against the wheel's loads when it runs OFF_LINE_M beside the wire's line. The factor is in the ratios."""
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return []
    wheel_nm, how = max([(TYRE_FRICTION * loads.static_n * TYRE_M, "the wheel turned on the spot"),
                         *((OFF_LINE_M * max(w.along_n, w.across_n), w.case) for w in loads.wheel)])
    seats = (UPPER_SEAT_M, LOWER_SEAT_M)
    upper, lower = strength.seat_ratios(loads.spring, BLOCK_AFT_M, seats, settings)
    solder = strength.solder_ratio(loads.spring, loads.wire.wire_m, settings)
    free = loads.leg.travel_m + LOWER_BLOCK_M - ARM_M[1]
    pin = strength.pin_ratio(load_torque_nm(), free, settings)  # C1
    nose_bearing, nose_shear = strength.collar_nose_ratios(load_torque_nm(), free, nose_leg_parts.LUG_M[1], settings)
    peak = loads.spring.peak_n
    bushings = strength.bushing_ratio(loads.leg, loads.wire.wire_m, LANDING_DRAG * loads.wheel[-1].up_n, settings)
    fit, lip, glue, bearing = strength.ring_ratios(loads.spring, settings)
    return [TabCheck("the bushings of the nose leg pressed", bushings, SLAP, peak),
            *_block_wall_rows(loads, settings),
            TabCheck("the upper seat of the nose leg's spring bent", upper, SLAP, peak),
            TabCheck("the lower seat of the nose leg's spring bent", lower, SLAP, peak),
            TabCheck("the solder of the spring's collar", solder, SLAP, peak),
            TabCheck("the steering pin bent", pin, "the servo pushing with all it has",
                     load_torque_nm() / strength.PIN_AT_M),
            TabCheck("the collar's nose round the steering pin, in bearing", nose_bearing,
                     "the servo pushing with all it has", load_torque_nm() / strength.PIN_AT_M),
            TabCheck("the collar's nose sheared out beside the steering pin", nose_shear,
                     "the servo pushing with all it has", load_torque_nm() / strength.PIN_AT_M),
            TabCheck("the nose leg's spring", loads.spring.ratio, SLAP, loads.spring.peak_n),
            TabCheck("the nose spring's rings fit inside the coil", fit, SLAP, peak),
            TabCheck("the nose spring's rings hold the coil's end", lip, SLAP, peak),
            TabCheck("the glue of the nose spring's rings to their seats", glue, SLAP, peak),
            TabCheck("the nose spring's rings pressed by the coil", bearing, SLAP, peak),
            TabCheck("the nose leg's wire bent", loads.wire.bent, SLAP, loads.spring.peak_n),
            TabCheck("the nose leg's wire buckled", loads.wire.buckled, SLAP, loads.spring.peak_n),
            TabCheck("the steering servo", settings.safety_factor * wheel_nm / SERVO_TORQUE_NM,
                     how, loads.static_n)]


def _camera_rows(at: NoseGeometry, camera: PlacedComponent, loads: NoseLoads,
                 settings: FabricationSettings) -> list[_Row]:
    """The camera on its plate and four hangers: pushed every way at the limit load factor, down when the nose slaps
    down and forward when it runs in. It hangs below its plate, so a push sideways or along the pod also tips it."""
    t, ply_glue = at.sheet_m, min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    hangers = [part for label, part in at.parts.items() if label.startswith(nose.HANGER_PREFIXES)]
    if nose.CAMERA_PLATE not in at.parts or len(hangers) != 4:
        return [("the camera, which has no mount", math.inf, FLIGHT, camera.mass_kg * settings.n_limit * G0)]
    boxes = [h.outline.bounding_box() for h in hangers]
    along_m = max(b.center().X for b in boxes) - min(b.center().X for b in boxes)
    wide, tall = boxes[0].size.X, boxes[0].max.Y - t
    needed_m = 2.0 * (wide + nose.HANGER_FROM_ENDS_M)  # two hangers a side, each HANGER_FROM_ENDS_M in from an end
    if camera.size_m[0] < needed_m - LOOK_M:  # shorter: the hangers of a side are cut one into the other
        return [(f"the camera's hangers, which run into each other: the camera is {camera.size_m[0] * MM_PER_M:.0f} "
                 f"mm long and its mount needs {needed_m * MM_PER_M:.0f} mm", math.inf, FLIGHT,
                 camera.mass_kg * settings.n_limit * G0)]
    under_m = 0.5 * camera.size_m[2] + t  # from the middle of the plate to the camera's own, and a little more
    free_m, plate = at.apart_m - 2.0 * t, camera.size_m[0]
    n = camera.mass_kg * settings.n_limit * G0
    cases = [("up", n, FLIGHT), ("across", n, FLIGHT), ("along", n, FLIGHT)]
    cases += [("down", camera.mass_kg * (loads.stop_ms2 + G0), SLAP),
              ("along", camera.mass_kg * loads.stop_ms2, RUN_IN)]
    rows: list[_Row] = []
    for way, push, case in cases:
        level = push if way in ("across", "along") else 0.0
        tip = {"across": push * under_m / free_m / 2.0, "along": push * under_m / along_m / 2.0}.get(way, 0.0)
        each = (0.0 if level else push / 4.0) + tip
        middle = push * (free_m / 4.0 - camera.size_m[1] / 8.0) if not level else 0.5 * push * under_m
        hung = (tall - 0.5 * nose.CHEEK_HEIGHT_M) * level / 4.0
        flat = BENDING_FACTOR * hung / (wide * t**2 if way == "across" else t * wide**2)  # along the pod on edge
        glued = wide * (0.5 * nose.CHEEK_HEIGHT_M - 0.5 * settings.sheet_for("crutch").thickness_m)
        lap = math.hypot(each, level / 4.0) / glued + BENDING_FACTOR * hung / (glued * min(wide, glued / wide))
        tab = 2.0 * nose.HANGER_TAB_M * t + t * t
        rows += [("the camera's plate CM-1 bent", BENDING_FACTOR * middle / (plate * t**2) / BIRCH_PLY_BENDING_PA, case,
                  push),
                 ("the camera's hangers bent above the cheeks", flat / PLY_TENSILE_ALLOW_PA, case, push),
                 ("glue of the camera's hangers on the cheeks", lap / ply_glue, case, push),
                 ("glue of the camera's plate on the hangers' tabs", each / tab / ply_glue if way != "down" else 0.0,
                  case, push),
                 ("the camera's plate crushed on the hangers", each / ((wide - nose.HANGER_TAB_M) * t)
                  / BIRCH_FLAT_CRUSH_PA, case, push)]
    return rows


def checks(at: NoseGeometry, loads: NoseLoads, camera: Optional[PlacedComponent], plate_m: Optional[float],
           settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Each check at its worst case, the safety factor in it. `plate_m`: how wide the motor's plate is."""
    parts_of = (_cheek_rows, _joint_rows, _tab_rows, _corner_rows)
    rows = [row for push in _pushes(loads, camera, settings) for rows_of in parts_of
            for row in rows_of(at, push, settings)]
    rows += [*_firewall_rows(at, loads, plate_m), *_screw_rows(loads), *_shank_rows(at, loads, settings),
             *_box_rows(at, loads, settings)]
    rows += [] if camera is None else _camera_rows(at, camera, loads, settings)
    if loads.leg is not None and loads.spring is not None:  # the spring's push on its plate (Task 13f)
        rows += nose_plate.plate_rows(loads.leg, loads.spring, _half_inside_m(at), SLAP, settings)
    worst = [max((row for row in rows if row[0] == name), key=lambda row: row[1])
             for name in dict.fromkeys(row[0] for row in rows)]
    return (*(TabCheck(name, settings.safety_factor * ratio, case, load) for name, ratio, case, load in worst),
            *_leg_checks(loads, settings))


def _half_inside_m(at: NoseGeometry) -> float:
    """Half the pod's width inside its sides, where the cheeks lie flat on them."""
    return 0.5 * (at.apart_m + at.cheek_m)


# ------------------------------------------------------------------------------------------------ the report ---
WALL_AT_NOTCH: Final[str] = "the nose leg's block's wall at the pin's notch"
WALL_CURE: Final[str] = (  # the controller's ruling of 2026-12-31: a wider block would not help
    "a sleeved bushing or a notch cut only at the pin's height would cure it, which this kit does not yet make: a "
    "lighter aircraft keeps its nose leg on the 5 or 6 mm wire")


def _block_wall_rows(loads: NoseLoads, settings: FabricationSettings) -> list[TabCheck]:
    """The nylon block beside each bushing, where the pin's notch thins it (`strength.block_wall_ratios`)."""
    wire_m, notch_m = loads.wire.wire_m, nose_leg_parts.NOTCH_M[0]
    across = strength.BUSHINGS[wire_m].across_m
    arm_z = loads.leg.foot_m + 0.5 * sum(ARM_M)
    pushes = strength.bushing_reactions_n(loads.leg, LANDING_DRAG * loads.wheel[-1].up_n, rod_force_n(), arm_z)
    wall = (f"{WALL_AT_NOTCH} ({(notch_m - 0.5 * across) * 1e3:.2f} mm; the notch "
            f"{notch_m / across:.2f} of the bushing's width from the wire's middle)")
    rows = []
    for name, push in zip(("lower", "upper"), pushes):
        bearing, bent, sheared = strength.block_wall_ratios(push, wire_m, notch_m, settings)
        rows += [TabCheck(f"the nose leg's block beside its {name} bushing, in bearing", bearing, SLAP, push),
                 TabCheck(f"{wall} beside its {name} bushing, bent", bent, SLAP, push),
                 TabCheck(f"{wall} beside its {name} bushing, sheared", sheared, SLAP, push)]
    return rows


def _fault(failing: Sequence[TabCheck]) -> list[str]:
    said = "; ".join(
        f"{c.name}, {c.ratio:.2f} times its limit in {c.case}" if math.isfinite(c.ratio) else c.name
        for c in sorted(failing, key=lambda c: -c.ratio))
    if any(WALL_AT_NOTCH in c.name for c in failing):
        said += f"; {WALL_CURE}"
    return [f"Do not build or fly this kit: its nose is too weak: {said}"] if failing else []


def _leg_words(loads: NoseLoads) -> str:
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return ""
    return leg_words(loads.leg, loads.spring, loads.wire.wire_m, LANDING_DRAG)


def _camera_words(camera: Optional[PlacedComponent], free_m: float) -> str:
    if camera is None:
        return ""
    x0, x1, y = camera.x_min - 0.005, camera.x_max + 0.005, 0.5 * camera.size_m[1] + 0.005
    narrow = ": one so wide does not fit this pod" if free_m < WIDEST_CAMERA_M + 2.0 * MIN_WEB_M else ""
    return (" The camera goes in last, from below. Leave the belly's cover open from "
            f"{x0 * MM_PER_M:.0f} to {x1 * MM_PER_M:.0f} mm behind the front, {2e3 * y:.0f} mm wide. Drill its own "
            f"pattern of holes in {nose.CAMERA_PLATE}, and an 8 mm hole over each in the top cover: the screws go in "
            "through those. Tape them shut. Measure the camera first: "
            f"there are {free_m * MM_PER_M:.0f} mm between the hangers and it was taken as "
            f"{camera.size_m[1] * MM_PER_M:.0f} mm wide, but dealers give up to 100{narrow}.")


def _motor_words(loads: NoseLoads) -> str:
    if loads.motor is None:
        return ""
    return (" The motor: glue MP-C on the front of the box MB-F, drill through its slots and screw the motor on from "
            "behind MB-F with four M3 x 10 hexagon head screws (ISO 4017) and 9 mm washers (ISO 7093-1): they go 3.2 "
            "mm into the motor; check with the motor's own screws that its holes take that much and no more (not "
            "checked). Fit a hollow plastic spinner 40 mm across and at least 40 mm "
            "long: it goes on with the cowl's outline, and it is what is crushed first. Open the cowl's front to 5 "
            "mm all round the spinner and 5 mm round the motor behind it: the cooling air goes in there, past the "
            "motor and its speed controller, which stands on the firewall left of the box, and out through the two "
            "holes in the firewall, 22 mm across, and round the camera. The motor's wires go out through the open "
            "bottom of the box. Screw the motor on before the cowl goes on, and hold the cowl on the firewall's edge "
            "with tape (the sheet's choice: its hold is not checked), so that it comes off. To change the motor: take "
            "the propeller and the spinner off, then the cowl; the screws' heads stand behind MB-F inside the box, "
            "which is open above and below; turn them with a 5.5 mm open-ended spanner, from above for the upper pair "
            "and from below for the lower pair (lift the nose or turn the aircraft over), turning the spanner over at "
            "each bite, if the motor's screws allow it (see the note on its mounting pattern); the nose wheel and its "
            "leg stand behind the firewall, out of its way")


def _crush_words(found: Sequence[TabCheck], loads: NoseLoads) -> str:
    """How much has to be crushed for the parts to hold when the nose runs into something: their push goes with one over
    it."""
    worst = max((c.ratio for c in found if c.case == RUN_IN), default=0.0)
    if not math.isfinite(worst):  # a part the check counts on is missing: said as a fault already
        return (f" Running in nose first: a part the check counts on is missing, so no crush is enough "
                f"({next(c.name for c in found if c.case == RUN_IN and not math.isfinite(c.ratio))}).")
    return (f" Running in nose first counts on {NOSE_CRUSH_M * MM_PER_M:.0f} mm of the "
            f"{'spinner' if loads.motor else 'cowl'} being crushed, which nobody has tested: under "
            f"{math.ceil(NOSE_CRUSH_M * MM_PER_M * worst)} mm something behind it breaks.")


def note(found: Sequence[TabCheck], layout: AircraftLayout, loads: NoseLoads, camera: Optional[PlacedComponent],
         free_m: float, unchecked: Sequence[str] = (), steering_clear: bool = False) -> str:
    worst, long_mm = max(found, key=lambda c: c.ratio), layout.pod.nose_length_m * MM_PER_M
    thrust = "full thrust, " if loads.motor else ""
    result = "every check passes" if tabs.passes(found) else "not every check passes"
    said = [_motor_words(loads), _leg_words(loads)]
    return (f"The nose: ahead of the firewall it is a cowl of soft foam, about {COWL_KG_M3:.0f} kg/m³, {long_mm:.0f} "
            "mm long, its outline an ellipse seen from the side and from above: at 2, 11, 26, 46 and 71 % of its "
            "length it is 21, 45, 67, 84 and 96 % as wide and high as the pod. A blunter one with an edge costs up "
            "to a fifth of the flight time. Lay the grain of the outer plies of the firewall and of CM-1 across the "
            f"pod and that of the cheeks and the box along it.{'.'.join(words for words in said if words)}."
            f"{_camera_words(camera, free_m)}{STEERING_CLEAR if steering_clear else ''} Checked at {thrust}the "
            "limit load factor, the nose wheel's loads, the "
            "nose slapping down and running in nose first, both at 2.1 m/s: "
            f"{result}, the worst at {worst.ratio:.2f} of its limit ({worst.name}, "
            f"{worst.case}).{_crush_words(found, loads)} "
            f"Not checked: {'; '.join(_not_checked(loads, unchecked))}")


def _steering_faults(kit: Kit, layout: AircraftLayout, loads: NoseLoads,
                     settings: FabricationSettings) -> list[str]:
    """The steering servo, its horn and its rod against everything round them over the turn (`steering_room`)."""
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return []
    return steering_faults(kit, layout, loads.leg, loads.spring, loads.wire.wire_m, settings)


def _steering_mount(loads: NoseLoads, settings: FabricationSettings, packing_m: float = 0.0) -> list[TabCheck]:
    """The steering servo's tray, stop and ears' screws, and the leg's block beside the rod's slot (`steering_rows`)."""
    if loads.leg is None or loads.spring is None or loads.wire is None or not loads.wheel:
        return []
    push, worst = max((_bearing_n(loads, w), w.case) for w in loads.wheel)
    return steering_rows(loads.leg, loads.spring, loads.wire.wire_m, push, worst, settings, packing_m)


def _packing_words(packing_m: float) -> str:
    """The stop's packing to the steering servo's body, where the pod is wider than the stop (review-17d I3)."""
    if packing_m <= nose.TRAY_SPARE_M:
        return ""
    return (f" The steering servo's stop: glue a packing strip {packing_m * 1e3:.1f} mm thick (veneer or card) on "
            f"{nose.STOP_LABELS[-1]}'s inner face, so that the servo's body bears on the stop.")


def _reach_words(found: Sequence[TabCheck]) -> str:
    """How the aft ear screw is reached, and by how much (review-17d I2, the controller's ruling (a)): a scallop in
    the nut strip cannot keep its web from the nuts, so the builder is told the figure and the driver it assumes."""
    aft = next((c for c in found if c.name == REACH_ROW.format("aft")), None)
    if aft is None:
        return ""
    return (" The steering servo's ears: the aft ear screw is reached through the hatch's aft end with a driver no "
            f"thicker than {DRIVER_M * 1e3:.0f} mm (what the kit assumes), aimed forward: it clears the nut strip by "
            f"{aft.load_n:.1f} mm.")


def _not_checked(loads: NoseLoads, unchecked: Sequence[str] = ()) -> tuple[str, ...]:
    """NOT_CHECKED, and first, where the motor's moments are not known, they and the rows they load (`unchecked`)."""
    if loads.motor is None or loads.motor.has_torque:
        return NOT_CHECKED
    rows = f": {', '.join(unchecked)}" if unchecked else ""
    return (f"{TORQUE_NOT_CHECKED}{rows}",) + NOT_CHECKED


def moment_rows(at: NoseGeometry, loads: NoseLoads, camera: Optional[PlacedComponent], plate_m: Optional[float],
                settings: FabricationSettings) -> tuple[str, ...]:
    """The rows the motor's torque or gyroscopic moment loads: those whose figure moves when the moments do."""
    if loads.motor is None:
        return ()
    probe = dataclasses.replace(loads, motor=dataclasses.replace(loads.motor, torque_nm=1.0, gyro_nm=1.0))
    still = {c.name: c.ratio for c in checks(at, loads, camera, plate_m, settings)}
    moved = {c.name: c.ratio for c in checks(at, probe, camera, plate_m, settings)}
    return tuple(name for name, ratio in moved.items() if ratio != still.get(name))


def _plate_width_m(kit: Kit) -> Optional[float]:
    plate = next((p for p in kit.parts if p.label == "MP-C"), None)
    return None if plate is None else plate.outline.bounding_box().size.X


def _bought(layout: AircraftLayout, components: Sequence[PlacedComponent], loads: NoseLoads) -> tuple[BoughtPart, ...]:
    return extras(layout, components, loads.leg, loads.spring, None if loads.wire is None else loads.wire.wire_m)


def _around(kit: Kit, layout: AircraftLayout, components: Sequence[PlacedComponent],
            settings: FabricationSettings) -> list[tuple[str, bd.Shape]]:
    """What stands near the leg: the firewall, the motor's box, the steering servo's tray, the pod's belly and what is
    packed in the nose."""
    front, pod, cover = layout.pod.nose_length_m, layout.pod, settings.fuselage_cover_thickness_m
    around = [(p.label, part_solid(p, settings)) for p in kit.parts
              if p.label in (*nose.FIREWALL_LABELS, *nose.BOX_LABELS, nose.SHELF, nose.DOUBLER, *nose.STOP_LABELS,
                             *nose.CAP_LABELS, *nose_plate.LABELS)
              or p.family == "crutch"]  # task 17d: a crutch in the leg's room is a clash, said by name
    belly = bd.Location((0.5 * (front + pod.length_m), 0.0, 0.5 * (cover - pod.height_m))) * bd.Box(
        pod.length_m - front, pod.width_m, cover)
    hole = bd.Location((nose_leg_x_m(pod), 0.0, -0.5 * pod.height_m)) * bd.Cylinder(0.5 * strength.BELLY_HOLE_M, 0.02)
    around += [("the pod's cover", belly - hole)]  # the wire and the steering pin come out of its hole
    around += [(f"the {WORDS.get(c.name, c.name)}", bd.Location(c.center_m) * bd.Box(*c.size_m)) for c in components
               if c.x_min < nose_leg_x_m(pod) + SEAT_M]
    return around


def _drawn_faults(kit: Kit, layout: AircraftLayout, components: Sequence[PlacedComponent], loads: NoseLoads,
                  settings: FabricationSettings) -> list[str]:
    """The leg as drawn against what stands near it (`nose_leg_parts.leg_faults`)."""
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return []
    around = _around(kit, layout, components, settings)
    return nose_leg_parts.leg_faults(loads.leg, loads.spring, loads.wire.wire_m, LANDING_DRAG, around)


def _loads_with_its_own_mass(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                             settings: FabricationSettings, masses: Sequence[mp.MassItem]) -> NoseLoads:
    """The leg and the cowl ride on the nose wheel too, and a heavier nose asks for a heavier spring: weighed again
    until no part bought is heavier than it was counted. Each part is counted at the most it was ever bought at, so the
    count only grows: the spring is chosen with its coil (Task 13d), and a heavier nose may take a lighter spring with
    heavier seats."""
    loads = nose_loads(sizing, layout, components, settings, masses)
    bought, counted = _bought(layout, components, loads), {}
    for _ in range(WEIGHINGS):
        counted = {**counted, **{e.label: e for e in bought
                                 if e.label not in counted or e.mass_kg > counted[e.label].mass_kg}}
        own = [mp.box_item(e.label, e.mass_kg, e.center_m, e.size_m) for e in counted.values() if e.mass_kg]
        loads = nose_loads(sizing, layout, components, settings, [*masses, *own])
        bought = _bought(layout, components, loads)
        if all(e.label in counted and e.mass_kg <= counted[e.label].mass_kg + WEIGHED_TO_KG for e in bought):
            break
    return loads


def _screw_access(kit: Kit, components: Sequence[PlacedComponent], settings: FabricationSettings) -> ScrewAccess:
    """Whether the motor's screws are put in and turned behind MB-F (`motor_screws`); nothing without a nose motor's
    box. The motor's record carries no bolt pattern: its swing is said, not checked."""
    if not any(c.name == CRUISE_MOTOR_NAME for c in components):
        return ScrewAccess((), None)
    wanted = (nose.BOX_LABELS[0], nose.FIREWALL_LABELS[0])
    held = {p.label: p for p in kit.parts if p.label in wanted}
    missing = [label for label in wanted if label not in held]
    if missing:  # nothing computed is skipped in silence
        said = " and no ".join(missing)
        return ScrewAccess((), f"The motor's screws were not checked: the kit has no {said} to find the pocket their "
                               "heads stand in")
    back = part_solid(held[nose.BOX_LABELS[0]], settings).bounding_box().max.X
    front = part_solid(held[nose.FIREWALL_LABELS[0]], settings).bounding_box().min.X
    return screw_access(Pocket(back, front, nose.BOX_INNER_Y_M, nose.BOX_HALF_HEIGHT_M), MOTOR_BOLT_CIRCLES_M, None)


def ring_parts(leg: NoseLeg, spring: strength.LegSpring) -> tuple[KitPart, KitPart]:
    """The spring's two centring rings, cut from the kit's plywood: on the upper seat's underside and on the lower
    seat, with the leg out (`nose_leg_parts.leg_solids`)."""
    across, bore, high = spring.ring_m
    face = bd.Face(bd.Wire([bd.Edge.make_circle(0.5 * across)]), [bd.Wire([bd.Edge.make_circle(0.5 * bore)])])
    upper = leg.plate_m(spring.free_m, strength.PRELOAD_M) - UPPER_SEAT_M - high
    lower = leg.collar_m + NOSE_COLLAR_M + LOWER_SEAT_M
    return tuple(KitPart(f"{strength.RING_PREFIX}{k}", nose.FAMILY, face, bd.Location((leg.x_m, 0.0, z)))
                 for k, z in ((1, upper), (2, lower)))  # type: ignore[return-value]


def with_nose(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with the report on its blunt nose; any other kit as it is."""
    if not layout.pod.has_blunt_nose:
        return kit
    own = (*nose_plate.LABELS, f"{strength.RING_PREFIX}1", f"{strength.RING_PREFIX}2")  # made here: made again
    kit = dataclasses.replace(kit, parts=tuple(p for p in kit.parts if p.label not in own))
    bare = dataclasses.replace(kit, extras=())
    masses = [*(e.item for e in kit_mass_entries(bare, settings)), *(c.mass_item() for c in components)]
    camera = nose.camera_of(components)
    loads = _loads_with_its_own_mass(sizing, layout, components, settings, masses)
    at = geometry_of(kit.parts, layout, settings)
    plate = () if loads.leg is None or loads.spring is None else nose_plate.plate_parts(
        loads.leg, loads.spring, _half_inside_m(at), settings)
    kit = dataclasses.replace(kit, parts=(*kit.parts, *plate))
    access = _screw_access(kit, components, settings)
    found = (*checks(at, loads, camera, _plate_width_m(kit), settings), *access.checks)
    unknown = () if loads.motor is None or loads.motor.has_torque else moment_rows(
        at, loads, camera, _plate_width_m(kit), settings)
    found = tuple(c for c in found if c.name not in unknown)  # not checked: never passed at no moment (review T5)
    packing = (nose.stop_packing_m(layout.pod, 0.5 * (at.apart_m - at.cheek_m), at.sheet_m)
               if loads.leg is not None else 0.0)
    found = (*found, *_steering_mount(loads, settings, packing),
             *(reach_rows(kit, layout, settings) if loads.leg is not None else ()))
    faults = _fault([c for c in found if not tabs.passes((c,))])
    clashes = () if loads.leg is None else leg_clashes(loads.leg, layout, components)
    clashes = (*clashes, *_drawn_faults(kit, layout, components, loads, settings))
    steer = _steering_faults(kit, layout, loads, settings)
    clashes = (*clashes, *steer)
    faults += [f"Do not build or fly this kit: {'; '.join(clashes)}"] if clashes else []
    cowl = cowl_fit(layout, components, kit.parts, settings)
    faults += [f"Do not build or fly this kit: {'; '.join(cowl.faults)}"] if cowl.faults else []
    low = None if camera is None or loads.leg is None else low_camera_fault(camera, -loads.leg.ground_z_m)
    faults += [low] if low is not None else []
    bought = _bought(layout, components, loads)
    said = note(found, layout, loads, camera, at.apart_m - 3.0 * at.sheet_m, unknown,
                steering_clear=loads.leg is not None and not steer) + _packing_words(packing) + _reach_words(found)
    rings = () if loads.leg is None or loads.spring is None else ring_parts(loads.leg, loads.spring)
    return dataclasses.replace(kit, parts=(*kit.parts, *rings), nose=MountReport(found, tuple(faults)), extras=bought,
                               notes=(said, *(n for n in (cowl.note, access.note) if n), *kit.notes))
