"""Whether a flat pod's blunt nose holds its motor, its nose wheel and its camera (SI, aircraft frame), on the parts as
cut (`nose_mount`) and under the loads of `nose_loads`; and what the build sheet says of it.

**The way of the loads.** The firewall is a plate between the two cheeks. The cheeks are two beams on edge, held where
they end, at the first former, by their glue to the pod's cover. Up and down they bend on edge. A push across the pod
bends them flat, both together, and turns the nose about the pod's axis: one cheek then carries up what the other
carries down. The belly is open for the camera and the top is thin, so the cover ahead of the first former counts for
nothing but as what the cheeks are glued to; behind it, only the pod's two sides do. Pushes of either sign are added up
without looking at their signs, and nothing is taken off for the mass that a stopping nose carries itself. All of that
is on the safe side."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.camera_fit import low_camera_fault
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import BLOCK_WIDTH_M, NoseLeg, leg_clashes
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import nose_mount as nose
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import Kit, KitPart
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.nose_loads import NoseLoads, WheelLoad, nose_loads
from src.tools.fabrication.rib_outline import common, rect_face
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.wood_basis import (BALSA_CRUSH_PA, BALSA_ROLLING_SHEAR_PA, BIRCH_FLAT_CRUSH_PA,
                                              BIRCH_PLY_BENDING_PA, BIRCH_PLY_PLANAR_SHEAR_PA)
from src.tools.gear import NOSE_WHEEL_DIAMETER_M
from src.units import G0, MM_PER_M

CHEEKS: Final[int] = 2
# `BIRCH_PLY_BENDING_PA` is for two sheets glued, as the firewall is. The camera's plate is one 3 mm sheet: the same
# handbook has more, 65.9 MPa, for one board of 3 plies whose outer grain runs along the span, so the lower figure
# stands.
BIRCH_PLY_STIFFNESS_PA: Final[float] = 6.8e9
BIRCH_PLY_STIFFNESS_BASIS: Final[str] = (
    "the lower of the two directions of 4 mm birch plywood in tension and compression, Handbook of Finnish Plywood, "
    "table 3-2 (`wood_basis.BIRCH_PLY_OVER_BALSA_BASIS`), used for a 3 mm sheet that buckles")
SCREW_M: Final[float] = 0.003
SCREWS: Final[int] = 4  # in the motor's plate, in each block of the leg and in the camera
WASHER_M: Final[float] = 0.009
WASHER_HOLE_M: Final[float] = 0.0032
SCREW_BASIS: Final[str] = (
    "what the build sheet asks for: M3 screws, each with a washer 9 mm across and a 3.2 mm hole. The motor's stand on "
    "the smallest circle its plate has slots for")
MOTOR_CIRCLE_M: Final[float] = 0.016
LOOKS: Final[int] = 60  # stations along a cheek
LOOK_M: Final[float] = 1e-5
FLIGHT: Final[str] = "the limit load factor with full thrust and a turn"
SLAP: Final[str] = "the nose slapping down"
RUN_IN: Final[str] = "running in nose first at 2.1 m/s"
NOT_CHECKED: Final[tuple[str, ...]] = (
    "cooling of the motor and its speed controller, for which there are only two holes in the firewall and the gap "
    "round the motor",
    "the nose wheel, its wire and its steering, which are bought",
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
    walls = push.bending_nm(x1) / CHEEKS + couple_n * long
    crutch_m2 = (x1 - at.crutch_m - nose.STRIP_WIDTH_M) * (
        settings.sheet_for("crutch").thickness_m + 2.0 * at.sheet_m)
    ply_glue = min(tabs.ply_glue_pa(settings), BIRCH_PLY_PLANAR_SHEAR_PA)
    load = max(push.up_n, push.along_n, push.across_n)
    return [("glue of the cheeks to the pod's cover", glue / BALSA_ROLLING_SHEAR_PA, push.case, load),
            ("the pod's sides behind the first former", BENDING_FACTOR * walls / (cover * tall**2) / BALSA_CRUSH_PA,
             push.case, load),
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


def _firewall_rows(at: NoseGeometry, loads: NoseLoads, plate_m: Optional[float]) -> list[_Row]:
    """The firewall bent between the cheeks: by the motor, by the leg's blocks, which push at one height and pull at the
    other, and by a nose that runs in. Less the holes beside the motor's plate, over the whole height."""
    height, free, rows = at.firewall_m[2], at.firewall_m[1], []
    name, wall = "the firewall bent", at.parts[nose.FIREWALL_LABELS[0]]
    holes = max((w.bounding_box().size.Y for w in wall.outline.inner_wires()), default=0.0)
    if loads.motor is not None and plate_m is not None:
        m = loads.motor
        push = m.thrust_n + (m.gyro_nm + m.torque_nm) / (0.5 * plate_m)
        rows += [(name, _strip_pa(at, push, plate_m, height - holes), FLIGHT, m.thrust_n),
                 (name, _strip_pa(at, loads.run_in_n, plate_m, height - holes), RUN_IN, loads.run_in_n)]
    else:  # spread by the cowl over the whole firewall
        rows += [(name, BENDING_FACTOR * loads.run_in_n * free / 8.0 / (height * at.firewall_m[0] ** 2), RUN_IN,
                  loads.run_in_n)]
    if loads.leg is not None:
        room = 0.5 * height if len(loads.leg.blocks_z_m) > 1 else 0.5 * loads.leg.bearing_m + (
            0.5 * height + min(loads.leg.blocks_z_m))
        rows += [(name, _strip_pa(at, _bearing_n(loads, load), BLOCK_WIDTH_M, room), load.case, load.up_n)
                 for load in loads.wheel]
    return [(what, pa / BIRCH_PLY_BENDING_PA, case, n) for what, pa, case, n in rows]


def _bearing_n(loads: NoseLoads, load: WheelLoad) -> float:
    """What the wire pushes with at one height and pulls with at the other."""
    leg = loads.leg
    assert leg is not None
    lowest = min(leg.blocks_z_m) - (0.0 if len(leg.blocks_z_m) > 1 else 0.5 * leg.bearing_m)
    turn = max(load.along_n, load.across_n) * (lowest + _arm_m(load, leg)) + load.up_n * (leg.front_m - leg.x_m)
    return turn / leg.bearing_m + max(load.along_n, load.across_n)


def _screw_rows(loads: NoseLoads) -> list[_Row]:
    """The screws' washers pressed into the plywood, and their shanks against it."""
    washer_m2, rows = 0.25 * math.pi * (WASHER_M**2 - WASHER_HOLE_M**2), []
    if loads.motor is not None:
        m = loads.motor
        pull = m.thrust_n / SCREWS + m.gyro_nm / MOTOR_CIRCLE_M / 2.0
        rows += [("washers of the motor's screws pressed into the firewall", pull / washer_m2 / BIRCH_FLAT_CRUSH_PA,
                  FLIGHT, m.thrust_n)]
    if loads.leg is not None:
        in_pull = SCREWS / 2.0 if len(loads.leg.blocks_z_m) == 1 else float(SCREWS)
        rows += [("washers of the nose leg's screws pressed into the firewall",
                  _bearing_n(loads, load) / in_pull / washer_m2 / BIRCH_FLAT_CRUSH_PA, load.case, load.up_n)
                 for load in loads.wheel]
    return rows


def _shank_rows(at: NoseGeometry, loads: NoseLoads, settings: FabricationSettings) -> list[_Row]:
    deep, rows = at.firewall_m[0] * SCREW_M * settings.ply_bearing_allow_pa, []
    if loads.motor is not None:
        across = math.hypot(loads.motor.mass_kg * settings.n_limit * G0 / SCREWS,
                            loads.motor.torque_nm / (0.5 * MOTOR_CIRCLE_M) / SCREWS)
        rows += [("the motor's screws against the firewall", across / deep, FLIGHT, loads.motor.thrust_n)]
    if loads.leg is not None:
        count = SCREWS * len(loads.leg.blocks_z_m)
        rows += [("the nose leg's screws against the firewall", math.hypot(w.up_n, w.across_n) / count / deep, w.case,
                  w.up_n) for w in loads.wheel]
    return rows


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
        glued = wide * (0.5 * nose.CHEEK_HEIGHT_M - 0.5 * settings.sheet_for("crutch").thickness_m)
        lap = math.hypot(each, level / 4.0) / glued + BENDING_FACTOR * hung / (glued * min(wide, glued / wide))
        tab = 2.0 * nose.HANGER_TAB_M * t + t * t
        rows += [("the camera's plate CM-1 bent", BENDING_FACTOR * middle / (plate * t**2) / BIRCH_PLY_BENDING_PA, case,
                  push),
                 ("the camera's hangers bent above the cheeks", BENDING_FACTOR * hung / (wide * t**2)
                  / PLY_TENSILE_ALLOW_PA, case, push),
                 ("glue of the camera's hangers on the cheeks", lap / ply_glue, case, push),
                 ("glue of the camera's plate on the hangers' tabs", each / tab / ply_glue if way != "down" else 0.0,
                  case, push),
                 ("the camera's plate crushed on the hangers", each / ((wide - nose.HANGER_TAB_M) * t)
                  / BIRCH_FLAT_CRUSH_PA, case, push)]
    return rows


def checks(at: NoseGeometry, loads: NoseLoads, camera: Optional[PlacedComponent], plate_m: Optional[float],
           settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Each check at its worst case, the safety factor in it. `plate_m`: how wide the motor's plate is."""
    rows = [row for push in _pushes(loads, camera, settings) for rows_of in (_cheek_rows, _joint_rows, _tab_rows)
            for row in rows_of(at, push, settings)]
    rows += [*_firewall_rows(at, loads, plate_m), *_screw_rows(loads), *_shank_rows(at, loads, settings)]
    rows += [] if camera is None else _camera_rows(at, camera, loads, settings)
    worst = [max((row for row in rows if row[0] == name), key=lambda row: row[1])
             for name in dict.fromkeys(row[0] for row in rows)]
    return tuple(TabCheck(name, settings.safety_factor * ratio, case, load) for name, ratio, case, load in worst)


# ------------------------------------------------------------------------------------------------ the report ---
def _fault(failing: Sequence[TabCheck]) -> list[str]:
    said = "; ".join(
        f"{c.name}, {c.ratio:.2f} times its limit in {c.case}" if math.isfinite(c.ratio) else c.name
        for c in sorted(failing, key=lambda c: -c.ratio))
    return [f"Do not build or fly this kit: its nose is too weak: {said}"] if failing else []


def _leg_words(loads: NoseLoads) -> str:
    leg = loads.leg
    if leg is None:
        return ""
    heights = " and ".join(f"{abs(z) * MM_PER_M:.0f} mm {'below' if z < 0 else 'above'}" for z in leg.blocks_z_m)
    how_many = "one nose gear block" if len(leg.blocks_z_m) == 1 else "two nose gear blocks, the wire through both"
    wheel_mm, ground_mm = NOSE_WHEEL_DIAMETER_M * MM_PER_M, abs(leg.ground_z_m) * MM_PER_M
    return (f" The nose wheel: screw {how_many}, its middle {heights} the pod's axis, on the front of the firewall "
            "with four M3 screws each and 9 mm washers. The 4 mm wire stands "
            f"{leg.x_m * MM_PER_M:.0f} mm behind the front of the pod and reaches about {ground_mm:.0f} mm below its "
            f"axis to the ground; the wheel is {wheel_mm:.0f} mm. The steering's rod goes back beside the camera.")


def _camera_words(camera: Optional[PlacedComponent]) -> str:
    if camera is None:
        return ""
    x0, x1, y = camera.x_min - 0.005, camera.x_max + 0.005, 0.5 * camera.size_m[1] + 0.005
    return (" The camera goes in last, from below. Leave the belly's cover open from "
            f"{x0 * MM_PER_M:.0f} to {x1 * MM_PER_M:.0f} mm behind the front, {2e3 * y:.0f} mm wide. Drill its own "
            f"pattern of holes in {nose.CAMERA_PLATE}, and an 8 mm hole over each in the top cover: the screws go in "
            "through those. Tape them shut.")


def note(found: Sequence[TabCheck], layout: AircraftLayout, loads: NoseLoads,
         camera: Optional[PlacedComponent]) -> str:
    worst, r_mm = max(found, key=lambda c: c.ratio), layout.pod.nose_radius_m * MM_PER_M
    motor = "" if loads.motor is None else (
        " The motor: glue MP-C on the firewall, drill through its slots and screw the motor on with four M3 screws and "
        "9 mm washers behind the firewall. Leave 8 mm of cowl open round it: the cooling air goes in there and on "
        "through the two holes, and the motor's wires with it.")
    thrust = "full thrust, " if loads.motor else ""
    result = "every check passes" if tabs.passes(found) else "not every check passes"
    return (f"The nose: ahead of the firewall it is a cowl of soft foam, {r_mm:.0f} mm deep, its edges rounded to a "
            f"radius of {r_mm:.0f} mm all round. Do not leave them sharp: square edges can cost a third of the flight "
            "time. Lay the grain of the outer plies of the firewall and of CM-1 across the pod and that of the cheeks "
            f"along it.{motor}{_leg_words(loads)}{_camera_words(camera)} Checked at {thrust}the limit load factor, the "
            "nose wheel's loads, the nose slapping down and running in nose first, both at 2.1 m/s: "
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
    loads, camera = nose_loads(sizing, layout, components, settings), nose.camera_of(components)
    found = checks(geometry_of(kit.parts, layout, settings), loads, camera, _plate_width_m(kit), settings)
    faults = _fault([c for c in found if not tabs.passes((c,))])
    clashes = () if loads.leg is None else leg_clashes(loads.leg, layout, components)
    faults += [f"Do not build or fly this kit: {'; '.join(clashes)}"] if clashes else []
    low = None if camera is None or loads.leg is None else low_camera_fault(camera, -loads.leg.ground_z_m)
    faults += [low] if low is not None else []
    return dataclasses.replace(kit, nose=MountReport(found, tuple(faults)),
                               notes=(note(found, layout, loads, camera), *kit.notes))
