"""What stands in a flat pod's blunt nose (SI; frame convention: see `kit.py`): the plywood that holds a motor, the nose
wheel's leg and the camera, and leads their loads into the pod past the camera, where no crutch and no former fits.

- `FW-1a`, `FW-1b`, `FW-1c`: the firewall, three sheets glued face to face (two bent 1.01 times their limit on g1,
  Task 13p), as large as the pod inside its cover, where the nose
  becomes full. It takes the motor's plate `MP-C` and the leg's blocks on its front face. A motor's wires and its
  cooling air pass through two holes beside the plate.
- `NC-R`, `NC-L` (and `NC-Rb`, `NC-Lb` glued on their inner faces): the cheeks, two plates on edge, flat against the pod's sides, from the firewall to the first former.
  Their tabs go through both sheets of the firewall. They stand in notches in the crutch's edges, which starts behind
  the camera, and are glued to it, to the former and in their whole length to the cover.
- `NS-R1`... `NS-L6`: strips in the corners between a cheek and the firewall (1, 2), the first former (3, 4) and the
  crutch (5, 6). The upright ones are three sheets thick (`NS-R1`, `NS-R1b`, `NS-R1c`): they hold the cheeks square to
  the firewall and the former when the nose is pushed sideways.
- `MB-F`, `MB-R`, `MB-L`: the box that holds a motor in the nose ahead of the firewall: a front plate, on which `MP-C`
  is glued, and two sides on edge, tabbed into it and through the firewall. The motor's screw heads and its
  wires are between them; the nose wheel's leg stands behind the firewall (Task 13f).
- `NV-1`: the shelf of the steering servo, tabbed through the firewall.
- `CM-1`: the camera's plate, flat above it, on four hangers `CM-R1`, `CM-R2`, `CM-L1`, `CM-L2` glued on the cheeks,
  whose tabs go up through it. The camera is screwed on from above through holes in the cover.

`nose_checks` checks them; `aero_cad.nose_gear` says where the leg stands."""

from dataclasses import dataclass
from typing import Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import CRUISE_MOTOR_NAME, SERVO_NAME, SERVO_SPARE_M
from src.tools.gear import blunt_firewall_back_m
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.clearances import BLUNT_FIREWALL_SHEETS, COMPONENT_GAP_M, MIN_WEB_M
from src.tools.fabrication.formers import Frame, overlaps, plane_location, station_location
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.rib_outline import Hole, drill, rect_face, single_face
from src.tools.fabrication.skin import section_face
from src.tools.fabrication.tubes import FIT_EPS_M, KitUnavailable, StationRefusal
from src.units import MM_PER_M

SIDES: Final[dict[int, str]] = {1: "R", -1: "L"}
CHEEK_PREFIX: Final[str] = "NC-"
STRIP_PREFIX: Final[str] = "NS-"
CAMERA_PLATE: Final[str] = "CM-1"
HANGER_PREFIXES: Final[tuple[str, str]] = ("CM-R", "CM-L")
FIREWALL_LABELS: Final[tuple[str, ...]] = ("FW-1a", "FW-1b", "FW-1c")[:BLUNT_FIREWALL_SHEETS]
FAMILY: Final[str] = "plate"
BOX_LABELS: Final[tuple[str, str, str]] = ("MB-F", "MB-R", "MB-L")
SHELF: Final[str] = "NV-1"
SHEET_LETTERS: Final[str] = " bc"

CHEEK_HEIGHT_M: Final[float] = 0.070
CHEEK_SHEETS: Final[int] = 2  # glued face to face: one sheet buckled beside the camera on g1 at 3.87 kg (Task 13p)
CHEEK_TABS_Z_M: Final[tuple[tuple[float, float], ...]] = ((-0.027, -0.013), (0.013, 0.027))
RELIEF_M: Final[float] = 0.003  # at the first former the crutch keeps its edge: its slot for the former's tab is there
STRIP_WIDTH_M: Final[float] = 0.010
UPRIGHT_SHEETS: Final[int] = 3
LEAST_LAP_M: Final[float] = 0.040  # of the cheeks beside the crutch
HANGER_WIDTH_M: Final[float] = 0.026
HANGER_TAB_M: Final[float] = 0.010
HANGER_FROM_ENDS_M: Final[float] = 0.002  # from the camera's front and back
COOLING_HOLE_M: Final[float] = 0.022  # two let out as much as comes in round a 40 mm spinner, 710 mm2
COOLING_HOLE_YZ_M: Final[tuple[float, float]] = (0.0315, 0.032)  # above the speed controller and the servo
BOX_INNER_Y_M: Final[float] = 0.016  # of the motor's box: 1 mm beside the leg's blocks
BOX_SIDE_SHEETS: Final[int] = 2  # glued face to face: one sheet crushed the firewall 1.002 times on g1 (Task 13p)
BOX_DOUBLER_LABELS: Final[tuple[str, str]] = ("MB-Rb", "MB-Lb")  # the sides' outer sheets
BOX_HALF_HEIGHT_M: Final[float] = 0.026
BOX_TABS_Z_M: Final[tuple[tuple[float, float], ...]] = ((-0.020, -0.014), (0.014, 0.020))
FORMER_LAP_M: Final[float] = 0.056  # the first former stands so far behind the start of the crutch.
# 4 mm more and g1's cheeks reach the cover's doublers with the wing at DEFAULT_WING_STATION, where pods are searched.
SHELF_TABS_Y_M: Final[tuple[tuple[float, float], ...]] = ((0.0225, 0.0260), (0.0500, 0.0525))  # beside the box's
# outer face and round the servo (`nose_gear.SERVO_Y_M`), a sheet further out since the box's sides are two (Task 13p):
# the shelf's own width and its tabs as drawn; in the firewall they move MIN_WEB_M clear of the box's tab slots and of
# the firewall's edge (`shelf_tabs_y_m`, rb-faults (c): they left 0.71 and 1.0 mm on g1)
SHELF_AHEAD_M: Final[float] = 0.020  # at most: behind the motor's box (`components.SHELF_ROOM_M`)
SHELF_SPARE_M: Final[float] = SERVO_SPARE_M  # round the servo
SHELF_UP_M: Final[float] = 0.016  # the servo's ears over its foot, stand-in
SIZES_BASIS: Final[str] = (
    "design choices, 2026-12-24, held by the checks of `nose_checks`: the cheeks 70 mm high and 3 mm thick as in the "
    "study of the pod's ends (option B), the strips, tabs, hangers and holes as small as they can be cut and glued")
Span = tuple[float, float]


@dataclass(frozen=True)
class NosePlaces:
    """Stations (x) and heights (z) of the nose's parts, and the cheeks' faces across the pod."""

    firewall_m: Span  # front and back
    former_m: float  # the first former's front face
    crutch_m: float  # where the crutch starts
    y_m: Span  # a cheek's inner and outer face
    camera: Optional[PlacedComponent]


def camera_of(components: Sequence[PlacedComponent]) -> Optional[PlacedComponent]:
    return next((c for c in components if c.name == PAYLOAD_NAME and not c.is_internal), None)


def nose_places(frame: Frame) -> NosePlaces:
    # the first former, or the wing box's fore former's foremost sheet ahead of its station (`Mount.former_sheets`)
    front, former = frame.stations[0], min(frame.stations[1], frame.mount.x_min_m)
    sheet = frame.settings.sheet_for(FAMILY).thickness_m
    outer = frame.inner_section(front).half_width_m
    start = frame.crutch_x[0]
    if former - start < LEAST_LAP_M - FIT_EPS_M:
        lap_mm = (former - start) * MM_PER_M
        raise StationRefusal(f"the nose's side plates reach only {lap_mm:.0f} mm past the camera to the first former "
                             f"and need {LEAST_LAP_M * MM_PER_M:.0f} mm", grows="length",
                             needed_m=_lap_length_m(frame, LEAST_LAP_M - (former - start)))
    return NosePlaces((front, front + BLUNT_FIREWALL_SHEETS * frame.bulkhead_t_m), former, start,
                      (outer - CHEEK_SHEETS * sheet, outer),
                      camera_of(frame.components))


def _lap_length_m(frame: Frame, short_m: float) -> float:
    """The pod's length at which a lap `short_m` too short is long enough: the first former that ends it so soon is the
    wing box's (a regular one stands FORMER_LAP_M behind the crutch's start, `nose_former_m`), which stands with the
    wing at its share of the pod's length (`layout.wing_station`), while the camera and the crutch's start stay."""
    return frame.layout.pod.length_m + short_m / frame.layout.wing_station


def crutch_notches(frame: Frame) -> list[bd.Face]:
    """The crutch's edges cut back to the cheeks' inner faces (aircraft x, y); none without a blunt nose."""
    if not frame.layout.pod.has_blunt_nose:
        return []
    at = nose_places(frame)
    beyond = at.y_m[1] + STRIP_WIDTH_M
    return [rect_face(at.crutch_m - RELIEF_M, min(s * at.y_m[0], s * beyond), at.former_m - RELIEF_M,
                      max(s * at.y_m[0], s * beyond)) for s in SIDES]


# ------------------------------------------------------------------------------------------------- the parts ---
def _on_edge(outline: bd.Face, label: str, side: int, outer_y_m: float, sheet_m: float) -> KitPart:
    """A plate on edge along the pod (local X -> x, Y -> z), its outer face `outer_y_m` from the pod's middle."""
    origin = outer_y_m if side > 0 else sheet_m - outer_y_m  # both extrude toward -y
    return KitPart(label, FAMILY, outline, plane_location((0.0, origin, 0.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)))


def _flat(outline: bd.Face, label: str, foot_z_m: float) -> KitPart:
    """A plate lying flat (local X -> x, Y -> y)."""
    return KitPart(label, FAMILY, outline, bd.Location((0.0, 0.0, foot_z_m)))


def nose_former_m(layout: AircraftLayout, settings: FabricationSettings,
                  components: Sequence[PlacedComponent]) -> float:
    """Where the first former stands: a lap behind the camera, or behind the firewall without one."""
    back = blunt_firewall_back_m(layout.pod)
    camera = camera_of(components)
    return max([back, *([camera.x_max + 0.5 * COMPONENT_GAP_M] if camera is not None else [])]) + FORMER_LAP_M


def _held(frame: Frame, name: str) -> Optional[PlacedComponent]:
    return next((c for c in frame.components if c.name == name), None)


def _nose_motor(frame: Frame) -> Optional[PlacedComponent]:
    return None if frame.layout.propeller.is_pusher else _held(frame, CRUISE_MOTOR_NAME)


def _shelf_foot_m(servo: PlacedComponent) -> float:
    return servo.center_m[2] - 0.5 * servo.size_m[2] + SHELF_UP_M


def shelf_tabs_y_m(frame: Frame) -> tuple[Span, ...]:
    """The steering servo shelf's tabs across the pod (the right side's), as cut in the shelf and the firewall: as drawn
    (SHELF_TABS_Y_M) and as wide, but MIN_WEB_M clear of the motor box's tab slots in the firewall, whose sides end
    beside the inner tab, and of the firewall's edge beyond the outer tab. Refused where the pod has no room for
    both."""
    (in0, in1), (out0, out1) = SHELF_TABS_Y_M
    sheet = frame.settings.sheet_for(FAMILY).thickness_m
    inner = in0 if _nose_motor(frame) is None else max(in0, BOX_INNER_Y_M + BOX_SIDE_SHEETS * sheet + MIN_WEB_M)
    outer = min(out1, frame.inner_section(frame.stations[0]).half_width_m - MIN_WEB_M)
    tabs = ((inner, inner + in1 - in0), (outer - (out1 - out0), outer))
    servo = _held(frame, SERVO_NAME)
    # The shelf's body keeps its drawn width (SHELF_TABS_Y_M) round the servo, whose place does not move with the pod;
    # on a narrower pod only its tabs move in. Where the outer one would then stand wholly beside the servo's hole it
    # is refused here; where it joins the shelf through less than MIN_WEB_M, `shelf_neck` checks the neck as cut.
    if servo is not None and outer <= servo.center_m[1] + 0.5 * servo.size_m[1] + SHELF_SPARE_M + FIT_EPS_M:
        # the tab would stand wholly beside the servo's hole, which reaches the firewall: joined to the shelf nowhere
        raise KitUnavailable("the steering servo shelf's outer tab has no room in the firewall beside the servo: the "
                             f"firewall's edge keeps it {MIN_WEB_M * MM_PER_M:.0f} mm inside, beside the servo's hole",
                             grows="width")
    if tabs[0][1] + MIN_WEB_M > tabs[1][0] + FIT_EPS_M:
        raise KitUnavailable("the steering servo shelf's tabs have no room in the firewall beside the motor's box",
                             grows="width")
    return tabs


def _firewall_cuts(frame: Frame) -> tuple[list[bd.Face], list[Hole]]:
    """(slots, holes) for what is fixed on the firewall's front."""
    slots, holes, sheet = [], [], frame.settings.sheet_for(FAMILY).thickness_m
    if _nose_motor(frame) is not None:
        inner, outer = BOX_INNER_Y_M, BOX_INNER_Y_M + BOX_SIDE_SHEETS * sheet
        slots += [rect_face(min(s * inner, s * outer), z0, max(s * inner, s * outer), z1)
                  for s in SIDES for z0, z1 in BOX_TABS_Z_M]
        y, z = COOLING_HOLE_YZ_M
        holes += [Hole(s * y, z, COOLING_HOLE_M) for s in SIDES]
    servo = _held(frame, SERVO_NAME)
    if servo is not None:
        foot = _shelf_foot_m(servo)
        slots += [rect_face(y0, foot, y1, foot + sheet) for y0, y1 in shelf_tabs_y_m(frame)]
    return slots, holes


def _motor_box(frame: Frame, motor: PlacedComponent) -> list[KitPart]:
    """`MP-C` stands on the motor's back (`fittings.cruise_motor_plate`), the box's front plate behind it."""
    sheet, wall, half = frame.settings.sheet_for(FAMILY).thickness_m, frame.stations[0], BOX_HALF_HEIGHT_M
    front, outer = motor.x_max + sheet, BOX_INNER_Y_M + BOX_SIDE_SHEETS * sheet
    # Across the pod MB-F keeps MIN_WEB_M of wood outside its slots for the sides' tabs, the least the kit leaves round
    # any opening, and no more: so it stays clear of the speed controller beside the box (`nose_gear.ESC_Y_M`).
    wide = outer + MIN_WEB_M
    plate = rect_face(-wide, -half, wide, half).cut(*(rect_face(min(s * BOX_INNER_Y_M, s * outer), z0,
                                                                max(s * BOX_INNER_Y_M, s * outer), z1)
                                                      for s in SIDES for z0, z1 in BOX_TABS_Z_M))
    body = rect_face(front + sheet, -half, wall, half)
    tabs = [rect_face(x0, z0, x1, z1) for z0, z1 in BOX_TABS_Z_M
            for x0, x1 in ((front, front + sheet), (wall, wall + BLUNT_FIREWALL_SHEETS * frame.bulkhead_t_m))]
    side = single_face(body.fuse(*tabs).clean(), "MB")
    return [KitPart(BOX_LABELS[0], FAMILY, single_face(plate, BOX_LABELS[0]), station_location(front)),
            *(_on_edge(side, f"MB-{name}{SHEET_LETTERS[k].strip()}", s, BOX_INNER_Y_M + (k + 1) * sheet, sheet)
              for s, name in SIDES.items() for k in range(BOX_SIDE_SHEETS))]


def _servo_shelf(frame: Frame, servo: PlacedComponent) -> KitPart:
    wall, spare = frame.stations[0], SHELF_SPARE_M
    (x, y, _), (deep, wide, _) = servo.center_m, servo.size_m
    motor, sheet = _nose_motor(frame), frame.settings.sheet_for(FAMILY).thickness_m
    front = wall - SHELF_AHEAD_M if motor is None else max(wall - SHELF_AHEAD_M, motor.x_max + 2.0 * sheet)
    if x - 0.5 * deep - spare - front < MIN_WEB_M - FIT_EPS_M:  # `components.nose_motor_most_back_m` keeps it
        raise KitUnavailable(f"the steering servo's shelf {SHELF} keeps less than {MIN_WEB_M * MM_PER_M:.0f} mm of wood "
                             "ahead of the servo: the motor's plate MP-C and the box's front MB-F, "
                             f"{2.0 * sheet * MM_PER_M:.0f} mm together, stand too far back for the room the servo "
                             "takes on the firewall")
    body = rect_face(front, SHELF_TABS_Y_M[0][0], wall, SHELF_TABS_Y_M[1][1])
    tabs = [rect_face(wall, y0, wall + BLUNT_FIREWALL_SHEETS * frame.bulkhead_t_m, y1)
            for y0, y1 in shelf_tabs_y_m(frame)]
    hole = rect_face(x - 0.5 * deep - spare, y - 0.5 * wide - spare, wall, y + 0.5 * wide + spare)
    return _flat(single_face(body.fuse(*tabs).clean().cut(hole), SHELF), SHELF, _shelf_foot_m(servo))


def cheek_tabs_z_m(frame: Frame, at: NosePlaces) -> tuple[Span, ...]:
    """The cheeks' tabs in the firewall (CHEEK_TABS_Z_M), each kept MIN_WEB_M clear of the steering servo shelf's tab
    where the shelf's outer tab (SHELF_TABS_Y_M) comes within MIN_WEB_M of a cheek's inner face across the pod (Task
    13p: on g1's 104 mm pod they met by 0.5 mm in the firewall). Both cheeks keep the same tabs."""
    servo = _held(frame, SERVO_NAME)
    if servo is None or shelf_tabs_y_m(frame)[-1][1] + MIN_WEB_M <= at.y_m[0] + FIT_EPS_M:
        return CHEEK_TABS_Z_M
    sheet = frame.settings.sheet_for(FAMILY).thickness_m
    foot = _shelf_foot_m(servo)
    low, high = foot - MIN_WEB_M, foot + sheet + MIN_WEB_M
    kept = tuple((z0, min(z1, low)) if z0 < low else (max(z0, high), z1) for z0, z1 in CHEEK_TABS_Z_M)
    if any(z1 - z0 < MIN_WEB_M for z0, z1 in kept):
        raise KitUnavailable("the cheeks' tabs in the firewall have no room beside the steering servo's shelf",
                             grows="width")
    return kept


def firewall(frame: Frame) -> tuple[KitPart, ...]:
    at, t, name = nose_places(frame), frame.bulkhead_t_m, FIREWALL_LABELS
    slots = [rect_face(min(s * at.y_m[0], s * (at.y_m[1] + t)), z0, max(s * at.y_m[0], s * (at.y_m[1] + t)), z1)
             for s in SIDES for z0, z1 in cheek_tabs_z_m(frame, at)]
    more, holes = _firewall_cuts(frame)
    sheet = single_face(section_face(frame.inner_section(at.firewall_m[0])).cut(*slots, *more), name[0])
    sheet = drill(sheet, holes, name[0]) if holes else sheet
    return tuple(KitPart(label, "bulkhead", sheet, station_location(at.firewall_m[0] + k * t))
                 for k, label in enumerate(name))


def _cheek(frame: Frame, at: NosePlaces, side: int, k: int = 0) -> KitPart:
    """Sheet `k` of a cheek counted from the pod's side (CHEEK_SHEETS: `NC-R`, then `NC-Rb`), all of one outline."""
    label, half = f"{CHEEK_PREFIX}{SIDES[side]}{SHEET_LETTERS[k].strip()}", 0.5 * CHEEK_HEIGHT_M
    body = rect_face(at.firewall_m[1], -half, at.former_m, half)
    tabs = [rect_face(at.firewall_m[0], z0, at.firewall_m[1], z1) for z0, z1 in cheek_tabs_z_m(frame, at)]
    half_t = 0.5 * frame.crutch_t_m
    relief = rect_face(at.former_m - RELIEF_M, -half_t, at.former_m + RELIEF_M, half_t)
    sheet = frame.settings.sheet_for(FAMILY).thickness_m
    return _on_edge(single_face(body.fuse(*tabs).clean().cut(relief), label), label, side, at.y_m[1] - k * sheet,
                    sheet)


def _strips(frame: Frame, at: NosePlaces, side: int) -> list[KitPart]:
    """In the cheek's corners: upright at the firewall and the first former, lying on and under the crutch."""
    sheet, half_t, half = frame.settings.sheet_for(FAMILY).thickness_m, 0.5 * frame.crutch_t_m, 0.5 * CHEEK_HEIGHT_M
    low = half_t + sheet
    upright = [(at.firewall_m[1], z) for z in ((low, half), (-half, -low))]
    upright += [(at.former_m - STRIP_WIDTH_M, z) for z in ((low, half), (-half, -low))]
    prefix = f"{STRIP_PREFIX}{SIDES[side]}"
    parts = [_on_edge(rect_face(x, z0, x + STRIP_WIDTH_M, z1), f"{prefix}{n}{SHEET_LETTERS[k].strip()}", side,
                      at.y_m[0] - k * sheet, sheet)
             for n, (x, (z0, z1)) in enumerate(upright, start=1) for k in range(UPRIGHT_SHEETS)]
    y0, y1 = sorted((side * (at.y_m[0] - STRIP_WIDTH_M), side * at.y_m[0]))
    lying = rect_face(at.crutch_m, y0, at.former_m - STRIP_WIDTH_M, y1)
    return [*parts, _flat(lying, f"{prefix}5", half_t), _flat(lying, f"{prefix}6", -half_t - sheet)]


def _hangers_x_m(camera: PlacedComponent) -> tuple[Span, Span]:
    front, back = camera.x_min + HANGER_FROM_ENDS_M, camera.x_max - HANGER_FROM_ENDS_M
    return (front, front + HANGER_WIDTH_M), (back - HANGER_WIDTH_M, back)


def _camera_mount(frame: Frame, at: NosePlaces, camera: PlacedComponent) -> list[KitPart]:
    sheet, top = frame.settings.sheet_for(FAMILY).thickness_m, camera.center_m[2] + 0.5 * camera.size_m[2]
    inner, outer = at.y_m[0] - sheet, at.y_m[0]
    short_m = abs(camera.center_m[1]) + 0.5 * camera.size_m[1] + MIN_WEB_M - inner
    if short_m > FIT_EPS_M:  # the hangers stand on the cheeks, which move out with the pod's sides
        raise StationRefusal("the camera has no room between the hangers of its plate", grows="width",
                             needed_m=frame.layout.pod.width_m + 2.0 * short_m)
    aside = 0.5 * (HANGER_WIDTH_M - HANGER_TAB_M)
    found, slots = [], []
    for side, name in SIDES.items():
        for n, (x0, x1) in enumerate(_hangers_x_m(camera), start=1):
            label = f"CM-{name}{n}"
            tab = rect_face(x0 + aside, top, x1 - aside, top + sheet)
            low = 0.5 * frame.crutch_t_m
            found += [_on_edge(single_face(rect_face(x0, low, x1, top).fuse(tab).clean(), label), label, side, outer,
                               sheet)]
            y0, y1 = sorted((side * inner, side * (outer + sheet)))
            slots += [rect_face(x0 + aside, y0, x1 - aside, y1)]
    plate = rect_face(camera.x_min, -outer, camera.x_max, outer)
    return [_flat(single_face(plate.cut(*slots), CAMERA_PLATE), CAMERA_PLATE, top), *found]


def _check_room(at: NosePlaces, components: Sequence[PlacedComponent]) -> None:
    """Nothing in the pod stands where the cheeks and their strips are, half a gap round it."""
    room = at.y_m[0] - STRIP_WIDTH_M - 0.5 * COMPONENT_GAP_M
    for c in (c for c in components if c.is_internal):
        if overlaps(c, 0, at.firewall_m[0], at.former_m) and abs(c.center_m[1]) + 0.5 * c.size_m[1] > room + FIT_EPS_M:
            raise StationRefusal(f"the {c.name} is too wide to stand between the nose's side plates")


def nose_parts(frame: Frame) -> list[KitPart]:
    """Every part of a blunt nose; the plain firewall is `fuselage_parts`'."""
    at = nose_places(frame)
    _check_room(at, frame.components)
    parts = [*firewall(frame), *(_cheek(frame, at, side, k) for side in SIDES for k in range(CHEEK_SHEETS)),
             *(strip for side in SIDES for strip in _strips(frame, at, side))]
    motor, servo = _nose_motor(frame), _held(frame, SERVO_NAME)
    parts += [] if motor is None else _motor_box(frame, motor)
    parts += [] if servo is None else [_servo_shelf(frame, servo)]
    return parts if at.camera is None else [*parts, *_camera_mount(frame, at, at.camera)]


def nose_label(label: str) -> bool:
    """A part that this module cuts."""
    return label.startswith((CHEEK_PREFIX, STRIP_PREFIX, "CM-", "MB-", SHELF)) or label in FIREWALL_LABELS
