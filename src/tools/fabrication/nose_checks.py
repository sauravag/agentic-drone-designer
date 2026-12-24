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

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.camera_fit import low_camera_fault
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import (BLOCK_WIDTH_M, SERVO_TORQUE_NM, Box, NoseLeg, leg_clashes,
                                          pitot_tube)
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication import nose_mount as nose
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.kit_mass import kit_mass_entries
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_loads import NoseLoads, WheelLoad, nose_loads
from src.tools.fabrication.rib_outline import common, rect_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.wood_basis import (BALSA_CRUSH_PA, BALSA_ROLLING_SHEAR_PA, BIRCH_FLAT_CRUSH_PA,
                                              BIRCH_PLY_BENDING_PA, BIRCH_PLY_PLANAR_SHEAR_PA)
from src.tools.fabrication.nose_extras import COWL_KG_M3, extras
from src.tools.fabrication.nose_leg_strength import SPRING_COIL_M
from src.units import G0, MM_PER_M

CHEEKS: Final[int] = 2
WALLS: Final[int] = 2  # the pod's sides
# `BIRCH_PLY_BENDING_PA` is for two sheets glued, as the firewall is. The camera's plate is one 3 mm sheet: the same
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
LOOKS: Final[int] = 60  # stations along a cheek
LOOK_M: Final[float] = 1e-5
FLIGHT: Final[str] = "the limit load factor with full thrust and a turn"
SLAP: Final[str] = "the nose slapping down"
RUN_IN: Final[str] = "running in nose first at 2.1 m/s"
NOT_CHECKED: Final[tuple[str, ...]] = (
    "whether the air through the cowl's front is enough for the motor and its speed controller",
    "the nose wheel's axle and its bend, the clamps on the wire, and the main wheels' legs",
    "the spring and the wire when they are used often",
    "the screws of the camera, whose pattern its maker gives",
    "vibration, and a propeller out of balance",
    "running in nose first at flying speed, which breaks this nose",
    "the foam cowl and its hold on the firewall")


@dataclass(frozen=True)
class NoseGeometry:
    """The nose as cut, measured from its parts."""

    parts: Mapping[str, KitPart]
    sheet_m: float  # of a cheek
    firewall_m: tuple[float, float, float]  # sheets together, free width between the cheeks, height
    x_m: tuple[float, float]  # the cheeks, from the firewall's back to the first former
    crutch_m: float  # where the crutch starts
    apart_m: float  # the middles of the cheeks
    pod_m: tuple[float, float]  # the cover's thickness and the pod's height


def geometry_of(parts: Sequence[KitPart], layout: AircraftLayout, settings: FabricationSettings) -> NoseGeometry:
    held = {p.label: p for p in parts if nose.nose_label(p.label)}
    sheet, walls = settings.sheet_for(nose.FAMILY).thickness_m, [held[label] for label in nose.FIREWALL_LABELS]
    front, thick = walls[0].location.position.X, settings.sheet_for("bulkhead").thickness_m * len(walls)
    inner = held[f"{nose.CHEEK_PREFIX}R"].location.position.Y - sheet
    cheek = held[f"{nose.CHEEK_PREFIX}R"].outline.bounding_box()
    crutch = min(p.location.position.X + p.outline.bounding_box().min.X for p in parts if p.family == "crutch")
    return NoseGeometry(held, sheet, (thick, 2.0 * inner, walls[0].outline.bounding_box().size.Y),
                        (front + thick, cheek.max.X), crutch, 2.0 * inner + sheet,
                        (settings.fuselage_cover_thickness_m, layout.pod.height_m))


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
    cheek, (x0, x1), t = at.parts[f"{nose.CHEEK_PREFIX}R"], at.x_m, at.sheet_m
    couple_n = push.turn_nm / at.apart_m  # up on one cheek, down on the other
    bent, sheared = 0.0, 0.0
    for k in range(LOOKS):
        x = x0 + (x1 - x0) * (k + 0.5) / LOOKS
        high, modulus = _wood_at(cheek, x)
        on_edge = (push.bending_nm(x) / CHEEKS + couple_n * (x - x0)) / (modulus * t)
        flat = BENDING_FACTOR * push.across_n / CHEEKS * 0.5 * (x1 - x0) / (high * t**2)  # held upright at both ends
        bent = max(bent, on_edge + flat + push.along_n / CHEEKS / (high * t))
        sheared = max(sheared, PEAK_SHEAR * (push.up_n / CHEEKS + couple_n) / (high * t))
    free, second = at.crutch_m - x0, nose.CHEEK_HEIGHT_M * t**3 / 12.0
    limit_n = math.pi**2 * BIRCH_PLY_STIFFNESS_PA * second / free**2
    load = max(push.up_n, push.along_n, push.across_n)
    return [("the cheeks NC-R and NC-L bent", bent / PLY_TENSILE_ALLOW_PA, push.case, load),
            ("the cheeks sheared", sheared / settings.ply_shear_allow_pa, push.case, load),
            ("the cheeks buckled beside the camera", push.along_n / CHEEKS / limit_n, push.case, push.along_n)]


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
        settings.sheet_for("crutch").thickness_m + 2.0 * at.sheet_m)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    load = max(push.up_n, push.along_n, push.across_n)
    return [("glue of the cheeks to the pod's cover", glue / BALSA_ROLLING_SHEAR_PA, push.case, load),
            ("the pod's cover behind the first former", shell_pa / BALSA_CRUSH_PA, push.case, load),
            ("glue of the cheeks and their strips to the crutch",
             math.hypot(push.along_n, push.across_n) / CHEEKS / crutch_m2 / ply_glue, push.case, load)]


def _tab_rows(at: NoseGeometry, push: _Push, settings: FabricationSettings) -> list[_Row]:
    """The cheeks' tabs in the firewall: pressed from above or below, and pulled out of it, where only their glue holds.
    A firewall pushed back bears on the cheeks' ends."""
    deep, t, spans = at.firewall_m[0], at.sheet_m, nose.CHEEK_TABS_Z_M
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
    aside = 0.5 * free - (nose.BOX_INNER_Y_M + 0.5 * at.sheet_m)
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
        apart = 2.0 * nose.BOX_INNER_Y_M + at.sheet_m
        push = m.thrust_n + 2.0 * (m.gyro_nm + m.torque_nm) / apart
        rows += [(name, _box_pa(at, push, height - holes), FLIGHT, m.thrust_n),
                 (name, _box_pa(at, loads.run_in_n, height - holes), RUN_IN, loads.run_in_n)]
    else:  # spread by the cowl over the whole firewall
        wood = (height - holes) * at.firewall_m[0] ** 2
        rows += [(name, BENDING_FACTOR * loads.run_in_n * free / 8.0 / wood, RUN_IN, loads.run_in_n)]
    if loads.leg is not None:  # each block has half the height
        rows += [(name, _strip_pa(at, _bearing_n(loads, load), BLOCK_WIDTH_M, 0.5 * height - 0.5 * holes), load.case,
                  load.up_n) for load in loads.wheel]
    return [(what, pa / BIRCH_PLY_BENDING_PA, case, n) for what, pa, case, n in rows]


def _bearing_n(loads: NoseLoads, load: WheelLoad) -> float:
    """What the wire pushes with at one block and pulls with at the other."""
    leg = loads.leg
    assert leg is not None
    level = max(load.along_n, load.across_n)
    turn = level * (leg.bearings_z_m[0] + _arm_m(load, leg)) + load.up_n * (leg.front_m - leg.x_m)
    return turn / leg.bearing_m + level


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
    if loads.leg is not None:  # the spring stands under the lower block alone
        count = BLOCK_SCREWS
        rows += [("the nose leg's screws against the firewall", math.hypot(w.up_n, w.across_n) / count / deep, w.case,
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
    t, high = at.sheet_m, 2.0 * nose.BOX_HALF_HEIGHT_M
    sides, apart = 2, 2.0 * nose.BOX_INNER_Y_M + t
    reach = at.x_m[0] - at.firewall_m[0] - m.x_m
    tab, tabs_n = nose.BOX_TABS_Z_M[0][1] - nose.BOX_TABS_Z_M[0][0], len(nose.BOX_TABS_Z_M)
    lever = sum(a + b for a, b in nose.BOX_TABS_Z_M if a > 0.0)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    glued = t * 2.0 * (tab + t)  # of one tab in the front plate, one sheet deep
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
    """The leg's own steel, and the servo that turns it: the wheel turned on the spot. The factor is in the ratios."""
    if loads.leg is None or loads.spring is None or loads.wire is None:
        return []
    wheel_nm = TYRE_FRICTION * loads.static_n * TYRE_M
    return [TabCheck("the nose leg's spring", loads.spring.ratio, SLAP, loads.spring.peak_n),
            TabCheck("the nose leg's wire bent", loads.wire.bent, SLAP, loads.spring.peak_n),
            TabCheck("the nose leg's wire buckled", loads.wire.buckled, SLAP, loads.spring.peak_n),
            TabCheck("the steering servo", settings.safety_factor * wheel_nm / SERVO_TORQUE_NM,
                     "the wheel turned on the spot", loads.static_n)]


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
    worst = [max((row for row in rows if row[0] == name), key=lambda row: row[1])
             for name in dict.fromkeys(row[0] for row in rows)]
    return (*(TabCheck(name, settings.safety_factor * ratio, case, load) for name, ratio, case, load in worst),
            *_leg_checks(loads, settings))


# ------------------------------------------------------------------------------------------------ the report ---
def _fault(failing: Sequence[TabCheck]) -> list[str]:
    said = "; ".join(
        f"{c.name}, {c.ratio:.2f} times its limit in {c.case}" if math.isfinite(c.ratio) else c.name
        for c in sorted(failing, key=lambda c: -c.ratio))
    return [f"Do not build or fly this kit: its nose is too weak: {said}"] if failing else []


def _leg_words(loads: NoseLoads) -> str:
    leg, spring, wire = loads.leg, loads.spring, loads.wire
    if leg is None or spring is None or wire is None:
        return ""
    low, high = (z * MM_PER_M for z in leg.bearings_z_m)
    return (f" The nose wheel's leg: a straight {wire.wire_m * MM_PER_M:.0f} mm music wire (ASTM A228), "
            f"{leg.x_m * MM_PER_M:.0f} mm behind the front of the cowl, slides up and turns in two nylon blocks on the "
            f"front of the firewall, their middles {abs(low):.0f} mm below and {high:.0f} mm above the pod's axis, "
            "two M3 screws with 12 mm washers in each. Leave it a slot in the cowl and "
            f"{leg.travel_m * MM_PER_M:.0f} mm of free way above its end. Below the lower block stands its spring: "
            f"wire {spring.wire_m * MM_PER_M:.1f} mm, coil {SPRING_COIL_M * MM_PER_M:.0f} mm from wire middle to wire "
            f"middle, {spring.turns:.1f} turns that give, {spring.free_m * MM_PER_M:.0f} mm long, "
            f"{spring.rate_n_m / 1e3:.1f} N/mm, {leg.travel_m * MM_PER_M:.0f} mm of travel, {spring.peak_n:.0f} N at "
            f"the end of it. It stands on a collar clamped on the wire {spring.free_m * MM_PER_M:.0f} mm below the "
            "lower block with the leg all the way out: the spring then just touches both. A stiffer or shorter spring, "
            "or a loose one, breaks the camera's mount. Grease the wire. Steering: the 12 mm arm lies in the slot of "
            "the lower block. A clamp on the wire rests on that block and keeps the leg from falling out; a 2 mm pin "
            "on it goes down through a hole in the arm, and a rod joins the arm to the servo on "
            "NV-1. Set the servo to 20 degrees each way")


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
    return (" The motor: glue MP-C on the front of the box MB-F, drill through its slots and screw the motor on with "
            "four M3 screws and 9 mm washers behind MB-F. Fit a hollow plastic spinner 40 mm across and at least 40 mm "
            "long: it goes on with the cowl's outline, and it is what is crushed first. Open the cowl's front to 5 "
            "mm all round the spinner and 5 mm round the motor behind it: the cooling air goes in there, past the "
            "motor and its speed controller, which stands on the firewall left of the box, and out through the two "
            "holes in the firewall and round the camera. The motor's wires go out through the open bottom of the box")


def _pitot_words(tube: Optional[Box]) -> str:
    if tube is None:
        return ""
    (_, y, z), (_, y1, z1) = tube
    return (f" The pitot: its tube goes through the cowl and its own hole in the firewall, {abs(y + y1) * 500:.0f} "
            f"mm left of the middle and {(z + z1) * 500:.0f} mm above the axis, clear of the leg, and is glued in "
            "both. Lead the hose behind the firewall to the left and back over the cheek NC-L, beside the camera")


def note(found: Sequence[TabCheck], layout: AircraftLayout, loads: NoseLoads, camera: Optional[PlacedComponent],
         free_m: float, tube: Optional[Box]) -> str:
    worst, long_mm = max(found, key=lambda c: c.ratio), layout.pod.nose_length_m * MM_PER_M
    thrust = "full thrust, " if loads.motor else ""
    result = "every check passes" if tabs.passes(found) else "not every check passes"
    said = [_motor_words(loads), _leg_words(loads), _pitot_words(tube)]
    return (f"The nose: ahead of the firewall it is a cowl of soft foam, about {COWL_KG_M3:.0f} kg/m³, {long_mm:.0f} "
            "mm long, its outline an ellipse seen from the side and from above: at 2, 11, 26, 46 and 71 % of its "
            "length it is 21, 45, 67, 84 and 96 % as wide and high as the pod. A blunter one with an edge costs up "
            "to a fifth of the flight time. Lay the grain of the outer plies of the firewall and of CM-1 across the "
            f"pod and that of the cheeks and the box along it.{'.'.join(words for words in said if words)}."
            f"{_camera_words(camera, free_m)} Checked at {thrust}the limit load factor, the nose wheel's loads, the "
            "nose slapping down and running in nose first, both at 2.1 m/s: "
            f"{result}, the worst at {worst.ratio:.2f} of its limit ({worst.name}, {worst.case}). Not checked: "
            f"{'; '.join(NOT_CHECKED)}")


def _plate_width_m(kit: Kit) -> Optional[float]:
    plate = next((p for p in kit.parts if p.label == "MP-C"), None)
    return None if plate is None else plate.outline.bounding_box().size.X


def with_nose(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with the report on its blunt nose; any other kit as it is."""
    if not layout.pod.has_blunt_nose:
        return kit
    masses = [*(e.item for e in kit_mass_entries(kit, settings)), *(c.mass_item() for c in components)]
    loads, camera = nose_loads(sizing, layout, components, settings, masses), nose.camera_of(components)
    at = geometry_of(kit.parts, layout, settings)
    found = checks(at, loads, camera, _plate_width_m(kit), settings)
    faults = _fault([c for c in found if not tabs.passes((c,))])
    clashes = () if loads.leg is None else leg_clashes(loads.leg, layout, components)
    faults += [f"Do not build or fly this kit: {'; '.join(clashes)}"] if clashes else []
    low = None if camera is None or loads.leg is None else low_camera_fault(camera, -loads.leg.ground_z_m)
    faults += [low] if low is not None else []
    bought = extras(layout, components, loads.leg, loads.spring, None if loads.wire is None else loads.wire.wire_m)
    said = note(found, layout, loads, camera, at.apart_m - 3.0 * at.sheet_m, pitot_tube(components, layout))
    return dataclasses.replace(kit, nose=MountReport(found, tuple(faults)), extras=bought, notes=(said, *kit.notes))
