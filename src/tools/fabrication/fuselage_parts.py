"""Fuselage parts for the laser-cut kit: former stations, firewall, wing-box side plates and tail-boom mounts, and the
whole set (`fuselage_parts`; frame convention: see `kit.py`).

- Firewall `FW-1a`, `FW-1b`: two solid plates of the pod's section, laminated face to face. The cruise motor is a
  tractor ahead of the nose, so the firewall takes the first station (FIRST_FORMER_FRACTION of the length), moved
  forward when a component in the pod starts earlier (a chin payload): it then ends COMPONENT_GAP_M ahead of that
  component.
- Wing-box side plates `WM-L`, `WM-R`: vertical plates (xz plane) in the upper fuselage, from the forward socket
  former to a former just aft of the root pin, tabbed into both; formers in between get the plate's section cut
  out. Each carries its wing's socket tube (coaxial with that wing's spar, so following the dihedral; the two
  meet at the centreline) and the anti-rotation pin. They stop MIN_WEB_M under the socket hole, so components
  on the axis pass underneath. Local X -> x, local Y -> z; WM-R extrudes toward -y from its outer face, WM-L is
  its mirror. When the plain plate cannot bear its wing's shear on the socket (R27: sigma_b = F / (OD t) <=
  ply_bearing_allow_pa / FS) or its web under the socket shears out under the downward load (R32/R33:
  F / (2 w t) <= ply_shear_allow_pa / FS), a socket-boss doubler `WM-RD` / `WM-LD` (an annulus SOCKET_BOSS_WIDTH_M
  wide plus a skirt below the hole grown until the web passes, cut from plate stock) is glued round the socket hole
  on each plate's inner face; none is cut when the plate suffices. R31 pin bosses `WM-RPD` / `WM-LPD` likewise.
  Each plate also carries the R36 wing bolt's M5 clearance hole between the socket and the pin; the bolt's washer
  seats on the inner face clear of the bosses, and its head clear of every component (`wing_retention`).
  In a flat-sided pod the box has more parts, and the plates other edges: `flat_box`.
- Boom mounts `BM-1`, `BM-2` of a round pod (a flat pod's: `boom_mounts`): 3 mm bulkheads in the tail cone carrying
  the stock tail-boom tube, one just aft of the boom root, one as far aft as a MIN_WEB_M rim around the boom hole allows
  (at least 30 mm apart).

The half-formers are cut in `formers` (with the frame and the opening rules every part shares), the crutch in `crutch`.
"""

import dataclasses
import math
from typing import Callable, Final, Optional, Sequence

import build123d as bd

from src.units import MM_PER_M
from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import TAIL_BOOM_START_FRACTION, AircraftLayout
from src.tools.aero_cad.structure import SPAR_CHORD_STATION, STATION_EPS
from src.tools.fabrication.boom_mounts import STRIP_PREFIX, boom_mount_parts, boom_places
from src.tools.fabrication.cover_doublers import doublers, sheet_middle_m
from src.tools.fabrication.crutch import crutch_part
from src.tools.fabrication.flat_box import (WingBox, check_on_section, cleat_places, cleats, flat_mount, fore_sheets,
                                               plate_body)
from src.tools.fabrication.formers import (
    WEB_TEXT,
    Cut,
    Frame,
    Mount,
    PlateHoles,
    crossing,
    cut_openings,
    half_formers,
    overlaps,
    plane_location,
    station_location,
    yz_opening,
)
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.nose_mount import nose_former_m, nose_parts
from src.tools.fabrication.rib_outline import (
    Hole,
    common,
    drill,
    keeps_web,
    oblique_diameter_m,
    rect_face,
    shape_area,
    single_face,
)
from src.tools.fabrication.skin import section_face
from src.tools.fabrication.tubes import (
    AREA_EPS_M2,
    BISECTION_ITERATIONS,
    FIT_EPS_M,
    MIN_WEB_M,
    KitUnavailable,
    PlateLoads,
    PodSide,
    StationRefusal,
    SparPlan,
    tail_boom_tube,
)
from src.tools.fabrication.overwrap import overwrap_layers, size_overwrap
from src.tools.fabrication.pin_holes import hole_tab_bottom_m, hole_tabs, pin_boss_width_m
from src.tools.fabrication.surface_holes import line_lean
from src.tools.fabrication.wing_parts import (
    pin_hole_m,
    socket_axis_m,
)
from src.tools.fabrication.wing_box_bosses import (
    BOSS_LABELS,
    PIN_BOSS_LABELS,
    check_skirt_clears_crutch,
    pin_boss_blanks,
    socket_boss_depth_m,
    socket_boss_outline,
)
from src.tools.fabrication.wing_retention import (
    BOLT_HEAD_STACK_M,
    BOLT_THREAD_MARGIN_M,
    check_clear_of_holes,
    check_clear_of_outlines,
    check_head_clear,
)
from src.tools.sizing.pod_shape import EMPTY_SECTION, PodSection

FORMER_PITCH_M: Final[float] = 0.12
FIRST_FORMER_FRACTION: Final[float] = 0.10  # of fuselage length
STATION_MERGE_M: Final[float] = 0.020  # a regular station this close to a mandatory one is dropped
SOCKET_FORMER_GAP_M: Final[float] = 0.010  # socket stations sit this far beyond the socket's outer surface
PIN_FORMER_GAP_M: Final[float] = 0.010  # the wing-box's aft former sits this far aft of the root pin
MOUNT_TAB_INSET_M: Final[float] = 0.004  # wing-box tabs are this much shorter than the plate, top and bottom
MOUNT_TAB_MIN_HEIGHT_M: Final[float] = 0.004
TRAY_FORMERS: Final[int] = 2  # a flat pod's trays stand on this many formers at least
TRAY_LOOK_M: Final[float] = 0.001
BOOM_MOUNT_MIN_SPACING_M: Final[float] = 0.030
TENTHS: Final[float] = 10.0  # a move is said to a tenth of a millimetre
CLEAR_HAIR: Final[float] = 1e-4  # of a tenth: past the float noise at the edge


def _clearing_mm(move_m: float) -> float:
    """A move in mm, rounded up to the tenth said, a hair past the edge so that the move said does clear it."""
    return math.ceil(move_m * MM_PER_M * TENTHS + CLEAR_HAIR) / TENTHS


def _assert_clear(frame: Frame, label: str, x_m: float, outline: bd.Face, grows: PodSide = "width") -> None:
    """Solid yz parts (firewall, boom mounts) take no openings: no component may cross them. The refusal says the
    overlap and how far the part must move to clear the check, which keeps half the component gap (`crossing`)."""
    x1_m = x_m + frame.bulkhead_t_m
    for c in crossing(frame, x_m, x1_m):
        if shape_area(common(outline, yz_opening(c))) > AREA_EPS_M2:
            over_mm = (min(c.x_max, x1_m) - max(c.x_min, x_m)) * MM_PER_M  # how far the part and the bulkhead overlap
            half_gap_m = 0.5 * COMPONENT_GAP_M
            raise KitUnavailable(f"{label}: the {c.name} crosses this bulkhead (x {x_m * MM_PER_M:.1f} to "
                                 f"{x1_m * MM_PER_M:.1f} mm) over {over_mm:.1f} mm: it clears it "
                                 f"{_clearing_mm(c.x_max + half_gap_m - x_m):.1f} mm further forward or "
                                 f"{_clearing_mm(x1_m + half_gap_m - c.x_min):.1f} mm further aft", grows=grows)


# ------------------------------------------------------------------------------------- stations ---
def mount_stations(layout: AircraftLayout, spar: SparPlan) -> tuple[float, float, float]:
    """(fore, aft, pin) former stations: either side of the socket tubes' x band (OD/2 + 10 mm clear), and where the
    plates end, PIN_FORMER_GAP_M aft of the root pin or wing bolt, whichever is aft (K-41; clears the washer)."""
    xs = [socket_axis_m(layout, y)[0] for y in (0.0, spar.joint_y_m)]
    offset = spar.socket.od_m / 2.0 + SOCKET_FORMER_GAP_M
    lines = (spar.pin.chord_fraction, spar.bolt.chord_fraction)
    pin = max(socket_axis_m(layout, 0.0, f)[0] for f in lines) + PIN_FORMER_GAP_M  # the root: the widest chord
    return min(xs) - offset, max(xs) + offset, pin


def _in_pod(layout: AircraftLayout, c: PlacedComponent) -> bool:
    """The component's box reaches inside the fuselage skin: within the pod's length, and its yz box overlaps the
    largest section of the pod over its x range."""
    x0, x1 = max(c.x_min, 0.0), min(c.x_max, layout.fuselage_length_m)
    if x0 >= x1:
        return False
    _, ly, lz = c.size_m
    box = rect_face(c.center_m[1] - ly / 2.0, c.center_m[2] - lz / 2.0, c.center_m[1] + ly / 2.0, c.center_m[2] + lz / 2.0)
    return shape_area(common(box, section_face(layout.pod.max_section(x0, x1)))) > AREA_EPS_M2


def firewall_station(layout: AircraftLayout, settings: FabricationSettings,
                      components: Sequence[PlacedComponent]) -> float:
    """FIRST_FORMER_FRACTION of the length, or earlier so the firewall pair ends COMPONENT_GAP_M ahead of the
    foremost component in the pod (`_in_pod`: the tractor motor ahead of the nose and lift rotors out on the
    booms don't count). In a blunt nose where it becomes full: the camera is placed behind it
    (`placed.chin_payload`)."""
    if layout.pod.has_blunt_nose:
        return layout.pod.nose_length_m
    station = FIRST_FORMER_FRACTION * layout.fuselage_length_m
    in_pod = [c.x_min for c in components if _in_pod(layout, c)]
    if in_pod:
        station = min(station, min(in_pod) - COMPONENT_GAP_M - 2.0 * settings.sheet_for("bulkhead").thickness_m)
    if layout.pod.section_at(station).inset(settings.fuselage_cover_thickness_m) == EMPTY_SECTION:
        raise KitUnavailable(f"no room for a firewall ahead of the components (x = {station:.3f} m)", grows="height")
    return station


def _check_no_collision(mandatory: Sequence[float]) -> None:
    ordered = sorted(mandatory)
    for a, b in zip(ordered, ordered[1:]):
        if b - a < STATION_MERGE_M:
            raise StationRefusal(
                f"former stations collide: x = {a:.3f} m and {b:.3f} m (firewall / wing box) are closer than "
                f"{STATION_MERGE_M * 1e3:.0f} mm"
            )


def _check_layout_order(layout: AircraftLayout, firewall_m: float, fore_m: float, pin_aft_m: float) -> None:
    """D13: the firewall comes first, and the wing box (socket former to the pin former's aft face) lies inside the
    pod, ahead of the tail-boom root."""
    if fore_m <= firewall_m:
        raise KitUnavailable(f"the wing box (socket former at x = {fore_m:.3f} m) lies ahead of the firewall "
                             f"(x = {firewall_m:.3f} m)")
    end = layout.fuselage_length_m if layout.tail_boom is None else layout.tail_boom.x_start_m
    if pin_aft_m > end:
        raise StationRefusal(f"the wing box (pin former ending at x = {pin_aft_m:.3f} m) lies aft of the "
                             f"{'pod' if layout.tail_boom is None else 'tail-boom root'} (x = {end:.3f} m)")


def _bolt_band_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> tuple[float, float]:
    """R38: the x band no former may stand in: where the wing bolt line runs from the centreline out past its nut
    (it leans with taper), widened by the bolt's radius, the fit clearance and MIN_WEB_M."""
    bolt = spar.bolt
    reach = spar.joint_y_m + settings.sheet_for("doubler").thickness_m + bolt.size.nut_height_m + BOLT_THREAD_MARGIN_M
    xs = [socket_axis_m(layout, y, bolt.chord_fraction)[0] for y in (0.0, reach)]
    band = bolt.size.diameter_m / 2.0 + settings.fit_clearance_m + MIN_WEB_M
    return min(xs) - band, max(xs) + band


def under_trays(components: Sequence[PlacedComponent], stations: Sequence[float], is_free: Callable[[float], bool],
                former_t_m: float) -> list[float]:
    """The stations to add so that every tray in a flat pod stands on two formers: the free ones farthest from the
    former it has. A tray without room for them keeps what it has, and the kit says so (`slider_mounts`)."""
    added: list[float] = []
    for item in (c for c in components if c.is_internal and c.mass_kg > 0.0):
        x0, x1 = item.x_min - 0.5 * COMPONENT_GAP_M, item.x_max + 0.5 * COMPONENT_GAP_M - former_t_m
        steps = range(int((x1 - x0) / TRAY_LOOK_M) + 1) if x1 > x0 else range(0)
        for _ in range(TRAY_FORMERS):
            under = [x for x in (*stations, *added) if x0 - FIT_EPS_M <= x <= x1 + FIT_EPS_M]
            free = [x for x in (x0 + k * TRAY_LOOK_M for k in steps)
                    if is_free(x) and all(abs(x - other) >= STATION_MERGE_M for other in added)]
            if len(under) >= TRAY_FORMERS or not free:
                break
            added.append(max(free, key=lambda x: (min((abs(x - u) for u in under), default=0.0), -x)))
    return added


def former_stations(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                    components: Sequence[PlacedComponent] = (), box: WingBox = WingBox()) -> tuple[float, ...]:
    """Firewall station first (`firewall_station`, taking the place of the first regular station), then every
    FORMER_PITCH_M from FIRST_FORMER_FRACTION up to TAIL_BOOM_START_FRACTION of the length (and clear of the boom
    root), plus the two socket stations and the pin station (`mount_stations`). Regular stations within
    STATION_MERGE_M of those, between the two socket stations, or whose slab meets the wing bolt's band
    (`_bolt_band_m`, R38) are dropped, so no former meets the socket or the bolt.
    Behind a blunt nose they start where its side plates end (`nose_mount.nose_former_m`).
    In a flat pod also those that a tray needs to stand on two formers (`slider_mounts`).
    The forward socket former's extra sheets (`box`, flat pods) stand ahead of its station and count as part of it.
    Mandatory stations closer than STATION_MERGE_M, a wing box ahead of the firewall or aft of the boom root (or the
    pod's end) raise `KitUnavailable`."""
    length, t = layout.fuselage_length_m, settings.sheet_for("former").thickness_m
    first, last = FIRST_FORMER_FRACTION * length, TAIL_BOOM_START_FRACTION * length
    if layout.pod.has_blunt_nose:  # the first one closes the nose's side plates, a lap behind the camera
        first = nose_former_m(layout, settings, components) - FORMER_PITCH_M
    if layout.tail_boom is not None:
        last = min(last, layout.tail_boom.x_start_m - t)  # a former slab never reaches the boom root
        if not layout.pod.is_round:  # the boom's mount takes the last one's place
            last = min(last, layout.tail_boom.x_start_m - STATION_MERGE_M)
    count = math.floor((last - first) / FORMER_PITCH_M + STATION_EPS) + 1
    firewall = firewall_station(layout, settings, components)
    fore, aft, pin = mount_stations(layout, spar)
    front = fore if layout.pod.is_round else fore - (box.former_sheets - 1) * t
    _check_layout_order(layout, firewall, front, pin + t)
    _check_no_collision((firewall, front, aft, pin))

    bolt_lo, bolt_hi = _bolt_band_m(layout, spar, settings)

    def is_kept(x: float) -> bool:
        near = any(abs(x - m) < STATION_MERGE_M for m in (firewall, front, aft, pin))
        on_bolt = x < bolt_hi and x + t > bolt_lo  # R38: the slab would stand in the wing bolt's path
        return not (near or fore < x < aft or on_bolt)

    regular = (first + k * FORMER_PITCH_M for k in range(1, count))
    stations = sorted((*(x for x in regular if is_kept(x)), fore, aft, pin))
    if not layout.pod.is_round:
        taken = (firewall, front, *stations)

        def is_free(x: float) -> bool:
            is_apart = all(abs(x - m) >= STATION_MERGE_M for m in taken)
            in_the_way = fore < x < aft or x < bolt_hi and x + t > bolt_lo
            return is_apart and layout.pod.constant_section_m[0] <= x < last and not in_the_way
        stations = sorted((*stations, *under_trays(components, stations, is_free, t)))
    return (firewall, *stations)


def _boom_mount_stations(layout: AircraftLayout, settings: FabricationSettings) -> tuple[float, ...]:
    """A round pod's: BM-1 at the boom root + t, BM-2 at the aft-most station whose aft face keeps a MIN_WEB_M rim round
    the stock boom tube hole (the tail cone narrows aft)."""
    boom = layout.tail_boom
    if boom is None or not layout.pod.is_round:
        return ()
    t, cover = settings.sheet_for("bulkhead").thickness_m, settings.fuselage_cover_thickness_m
    hole = tail_boom_tube(boom, settings).od_m + settings.fit_clearance_m

    def has_rim(x: float) -> bool:
        inner = layout.pod.section_at(x + t).inset(cover)
        return min(inner.half_width_m, inner.half_height_m) - hole / 2.0 - abs(boom.z_m) - abs(boom.y_m) >= MIN_WEB_M

    first = boom.x_start_m + t
    lower: PodSide = "height" if layout.pod.height_m <= layout.pod.width_m else "width"  # which side sets the rim
    if not has_rim(first):
        raise KitUnavailable(f"BM-1: the tail cone is too thin for the {hole * 1e3:.0f} mm boom hole", grows=lower)
    lo, hi = first, layout.fuselage_length_m - t
    for _ in range(BISECTION_ITERATIONS):
        lo, hi = ((lo + hi) / 2.0, hi) if has_rim((lo + hi) / 2.0) else (lo, (lo + hi) / 2.0)
    if lo - first < BOOM_MOUNT_MIN_SPACING_M:
        raise KitUnavailable(f"BM-1 and BM-2 would be only {(lo - first) * 1e3:.0f} mm apart "
                             f"(need {BOOM_MOUNT_MIN_SPACING_M * 1e3:.0f} mm)", grows=lower)
    return first, lo


# ------------------------------------------------------------------------------- wing-box plates ---
def _oblique_diameter_m(layout: AircraftLayout, fraction: float, od_m: float, thickness_m: float) -> float:
    """Round hole that clears a rod of `od_m` crossing a plate of `thickness_m` along that wing's line at
    `fraction` chord: the line leans off the plate normal (y) by dihedral and taper sweep (`line_lean`), so its
    section is a slightly longer ellipse (od / cos) that also walks across the thickness (t tan)."""
    lean = line_lean(layout.wing, load_airfoil(layout.airfoil), fraction)
    return oblique_diameter_m(od_m, thickness_m, lean)


def _plate_holes(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings, y_m: float) -> PlateHoles:
    """Socket, pin and wing-bolt holes (x, z) where each wing's spar axis / pin line / bolt line crosses the plate
    slab whose mid-plane is at y, sized for the rod's oblique crossing plus the fit clearance (the bolt's
    clearance hole needs none)."""
    t, clearance = settings.sheet_for("plate").thickness_m, settings.fit_clearance_m
    socket_d = _oblique_diameter_m(layout, SPAR_CHORD_STATION, spar.socket.od_m, t) + clearance
    pin_nominal = pin_hole_m(spar.pin.rod_m, settings) - clearance
    pin_d = _oblique_diameter_m(layout, spar.pin.chord_fraction, pin_nominal, t) + clearance
    bolt_d = _oblique_diameter_m(layout, spar.bolt.chord_fraction, spar.bolt.size.clearance_hole_m, t)
    return PlateHoles(Hole(*socket_axis_m(layout, y_m), socket_d),
                      Hole(*socket_axis_m(layout, y_m, spar.pin.chord_fraction), pin_d),
                      Hole(*socket_axis_m(layout, y_m, spar.bolt.chord_fraction), bolt_d))


def _plate_outer_y(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings, rim: PodSection) -> float:
    """Outer face y: as far out as possible (never past the skin joint) while both holes keep MIN_WEB_M below the
    `rim`'s top at that y, which keeps a MIN_WEB_M web on every former the plate passes through."""
    t = settings.sheet_for("plate").thickness_m

    def fits(y: float) -> bool:
        top = max(h.y_m + h.diameter_m / 2.0 for h in _plate_holes(layout, spar, settings, y - t / 2.0)) + MIN_WEB_M
        return y < rim.half_width_m and rim.half_height_at(y) >= top

    lo, hi = t, spar.joint_y_m
    if fits(hi):
        return hi
    if not fits(lo):
        raise KitUnavailable("the wing-box plates do not fit under the skin at the socket "
                             f"({rim.half_height_m * 1e3:.0f} mm rim)", grows="height")
    for _ in range(BISECTION_ITERATIONS):
        lo, hi = ((lo + hi) / 2.0, hi) if fits((lo + hi) / 2.0) else (lo, (lo + hi) / 2.0)
    return lo


def wing_box_mount(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                   box: WingBox = WingBox()) -> Mount:
    """R12 wing-box plate: from the forward socket former to the pin former (tabbed into both), z from below the
    socket hole (MIN_WEB_M under it) up to the rim line, so components on the axis pass underneath. In a flat pod with
    `box`'s sheets and wood (`flat_box.flat_mount`); a round pod's does not depend on it."""
    fore, _, pin_station = mount_stations(layout, spar)
    t_former, t_plate = settings.sheet_for("former").thickness_m, settings.sheet_for("plate").thickness_m
    x_max = pin_station + t_former
    if not layout.pod.is_round:
        check_on_section(layout.pod, fore, x_max)  # before the taper's lower rim refuses the plates for another reason
    rim = layout.pod.min_section(fore, x_max).inset(settings.fuselage_cover_thickness_m).inset(MIN_WEB_M)
    y_outer = _plate_outer_y(layout, spar, settings, rim)
    holes = _plate_holes(layout, spar, settings, y_outer - t_plate / 2.0)
    z_bottom = holes.socket.y_m - holes.socket.diameter_m / 2.0 - MIN_WEB_M
    z_top = rim.half_height_at(y_outer)
    if z_bottom <= settings.sheet_for("crutch").thickness_m / 2.0:
        raise StationRefusal("the wing-box plates would reach down to the crutch", grows="height")
    tab_z = (z_bottom + MOUNT_TAB_INSET_M, z_top - MOUNT_TAB_INSET_M)
    if tab_z[1] - tab_z[0] < MOUNT_TAB_MIN_HEIGHT_M:
        raise StationRefusal(f"the wing-box plates are too shallow ({(z_top - z_bottom) * 1e3:.1f} mm) for their tabs",
                             grows="height")
    mount = Mount(fore, x_max, (fore + t_former, pin_station), (z_bottom, z_top), tab_z,
                  y_outer - t_plate, y_outer, holes)
    if layout.pod.is_round:
        return mount
    return flat_mount(mount, _inner_face_holes(layout, spar, settings, mount).socket, box, layout.pod, settings)


def _plate_gap_m(mount: Mount, depth_m: Optional[float], settings: FabricationSettings) -> float:
    """Clear width between the wing-box plates' inner faces, or the socket bosses' (plate stock) when fitted. A flat
    pod's plates always have them, in one piece with the fore tab's second sheet."""
    has_boss = depth_m is not None or mount.tab_sheets > 1
    boss_m = settings.sheet_for("plate").thickness_m if has_boss else 0.0
    return 2.0 * (mount.y_inner_m - boss_m)


def wing_box_plate_gap_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                         loads: PlateLoads) -> float:
    """The clear width the centreline overwrap must fit in (R24), as the kit builds the plates and socket bosses."""
    return _plate_gap_m(wing_box_mount(layout, spar, settings), socket_boss_depth_m(spar, settings, loads), settings)


def wing_box_floor_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                     loads: PlateLoads, *, fit_overwrap: bool = True, box: WingBox = WingBox()) -> float:
    """Lowest z of the wing-box structure a component must pass beneath: the plates' bottom edge, the wing bolt's
    head and washer inside the plates (R38), the socket bosses' bottom when `loads` need them (R32), or the underside
    of the socket tubes' centreline overwrap (R24, at its wrapped OD), where they sit lowest (the dihedral lifts them
    outboard). Pin bosses stay within the plates. Raises `KitUnavailable` when no overwrap within the layer cap
    carries the centreline moment, the overwrap is longer than the plate gap (`OverwrapGap`; unchecked when
    `fit_overwrap` is False), no boss suffices, or the boss's skirt would reach the crutch (the kit's own checks, so
    pod sizing never accepts a pod the kit rejects). In a flat pod plates and bosses end at `box`'s keel."""
    wrap_m = overwrap_layers(spar.centre_moment_nm, spar.socket, settings) * settings.overwrap_layer_thickness_m
    mount = wing_box_mount(layout, spar, settings, box)
    depth = socket_boss_depth_m(spar, settings, loads) if layout.pod.is_round else None
    size_overwrap(spar.centre_moment_nm, spar.socket, _plate_gap_m(mount, depth, settings), settings,  # R24 fit
                  fit=fit_overwrap)
    bolt = _inner_face_holes(layout, spar, settings, mount).bolt  # R38: the head and washer stand inboard of it
    floors = [hole_tab_bottom_m(*mount.holes[1:], mount.z_m[0], settings.sheet_for("plate").thickness_m),  # K-45
              socket_axis_m(layout, 0.0)[1] - spar.socket.od_m / 2.0 - wrap_m,
              bolt.y_m - spar.bolt.size.washer_diameter_m / 2.0]
    if not layout.pod.is_round:
        floors.append(mount.lowest_z_m)
    if depth is not None:
        hole = _inner_face_holes(layout, spar, settings, mount).socket
        check_skirt_clears_crutch(hole, depth, settings.sheet_for("crutch").thickness_m)  # as the kit will (M7)
        floors.append(hole.y_m - hole.diameter_m / 2.0 - depth)
    return min(floors)


def _plate_component_cuts(frame: Frame, side: int) -> list[Cut]:
    """xz openings for components whose box (grown by half the gap) reaches into this side's plate slab."""
    m, gap = frame.mount, COMPONENT_GAP_M / 2.0
    y0, y1 = sorted((side * m.y_inner_m, side * m.y_outer_m))
    # K-45: down to any hole tab
    floor = min(m.lowest_z_m, hole_tab_bottom_m(*m.holes[1:], m.z_m[0], m.y_outer_m - m.y_inner_m))
    hits = [c for c in frame.components if overlaps(c, 0, m.x_min_m, m.x_max_m, gap)
            and overlaps(c, 1, y0, y1, gap) and overlaps(c, 2, floor, m.z_m[1], gap)]
    return [(c.name, rect_face(c.x_min - gap, c.center_m[2] - c.size_m[2] / 2.0 - gap,
                               c.x_max + gap, c.center_m[2] + c.size_m[2] / 2.0 + gap)) for c in hits]


def _mount_plate(frame: Frame, side: int) -> KitPart:
    m = frame.mount
    label = "WM-R" if side > 0 else "WM-L"
    body, (fore_low, fore_high, _) = plate_body(m), m.tab_at(is_fore=True)
    tabs = (rect_face(m.x_min_m, fore_low, m.body_x_m[0], fore_high),
            rect_face(m.body_x_m[1], m.tab_z_m[0], m.x_max_m, m.tab_z_m[1]))
    grown = hole_tabs(*m.holes[1:], m.body_x_m, m.z_m[0], m.y_outer_m - m.y_inner_m, frame.crutch_t_m, label)
    plain = single_face(body.fuse(*tabs, *grown).clean(), label)
    pieces = cut_openings(plain, plain, _plate_component_cuts(frame, side), None, tabs, label, "plate")
    outline = single_face(bd.Compound(pieces), label)
    socket, pin, bolt = m.holes
    for hole, others, name in ((socket, [], "socket"), (pin, [socket], "pin"), (bolt, [socket, pin], "wing bolt")):
        if not keeps_web(outline, hole, others):
            raise KitUnavailable(f"no room for the {name} hole with a {WEB_TEXT} web in {label}")
    outline = drill(outline, m.holes, label)
    origin_y = m.y_outer_m if side > 0 else -m.y_inner_m  # both extrude toward -y
    return KitPart(label, "plate", outline, plane_location((0.0, origin_y, 0.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)))


def _inner_face_holes(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings,
                      mount: Mount) -> PlateHoles:
    """Socket, pin and bolt holes where the lines cross a slab on the plate's inner face (a boss, or the bolt's
    washer)."""
    t = settings.sheet_for("plate").thickness_m
    return _plate_holes(layout, spar, settings, mount.y_inner_m - t / 2.0)


def _bosses(frame: Frame, hole: Hole, blanks: dict[int, bd.Face], labels: dict[int, str]) -> list[KitPart]:
    """A boss doubler of plate stock on each plate's inner face: that side's blank drilled with `hole`."""
    t, m = frame.settings.sheet_for("plate").thickness_m, frame.mount
    origins = {1: m.y_inner_m, -1: -m.y_inner_m + t}  # both extrude toward -y, onto the plate's inner face
    return [KitPart(label, "plate", drill(blanks[side], (hole,), label),
                    plane_location((0.0, origins[side], 0.0), (1.0, 0.0, 0.0), (0.0, -1.0, 0.0)))
            for side, label in sorted(labels.items())]


def _wing_box_bosses(frame: Frame, spar: SparPlan, loads: PlateLoads,
                     plates: dict[int, KitPart]) -> list[KitPart]:
    """R27/R32/R33 socket bosses (annulus + skirt below) and R31 pin bosses (an annulus clipped to each plate's real
    material, so it adds no height), each only when needed."""
    socket, pin, _ = _inner_face_holes(frame.layout, spar, frame.settings, frame.mount)
    depth = socket_boss_depth_m(spar, frame.settings, loads)
    parts: list[KitPart] = []
    if depth is not None:
        check_skirt_clears_crutch(socket, depth, frame.crutch_t_m)
        blank = socket_boss_outline(socket, depth)
        parts += _bosses(frame, socket, {1: blank, -1: blank}, BOSS_LABELS)
    m = frame.mount  # + the plates' pin and wing bolt hole checks
    blanks = pin_boss_blanks(plates, m.holes.pin, pin, m.holes.bolt, spar.pin, frame.settings)
    if blanks:
        parts += _bosses(frame, pin, blanks, dict(zip((1, -1), PIN_BOSS_LABELS)))
    return parts


def _flat_box_parts(frame: Frame, spar: SparPlan, plates: dict[int, KitPart]) -> list[KitPart]:
    """What a flat pod's side plates carry on their inner faces (`flat_box`): the fore tab's second sheets with the
    sleeve's bosses, R31 pin bosses when the pin needs them, and the cleats; and the cover's doublers
    (`cover_doublers`)."""
    m, settings = frame.mount, frame.settings
    inner = _inner_face_holes(frame.layout, spar, settings, m)
    blanks = pin_boss_blanks(plates, m.holes.pin, inner.pin, m.holes.bolt, spar.pin, settings)
    pin_bosses = _bosses(frame, inner.pin, blanks, dict(zip((1, -1), PIN_BOSS_LABELS))) if blanks else []
    layers = overwrap_layers(spar.centre_moment_nm, spar.socket, settings)
    wrap_od = spar.socket.od_m + 2.0 * layers * settings.overwrap_layer_thickness_m
    places = cleat_places(frame, spar, wrap_od, inner, pin_boss_width_m(inner.pin.diameter_m) if blanks else 0.0)
    at_cover = _plate_holes(frame.layout, spar, settings, sheet_middle_m(frame)).socket
    loose = dataclasses.replace(at_cover, diameter_m=at_cover.diameter_m + 2.0 * settings.fit_clearance_m)
    return [*fore_sheets(frame, inner.socket), *pin_bosses, *cleats(frame, places), *doublers(frame, loose)]


def _check_bolt_seats(frame: Frame, spar: SparPlan, bosses: Sequence[KitPart]) -> None:
    """R36: the bolt's washer seats on each plate's inner face MIN_WEB_M clear of the socket, the pin and every boss,
    and its head (BOLT_HEAD_STACK_M proud of that face) is clear of every component."""
    m = frame.mount
    socket, pin, bolt = _inner_face_holes(frame.layout, spar, frame.settings, m)
    washer = Hole(bolt.x_m, bolt.y_m, spar.bolt.size.washer_diameter_m)
    half = washer.diameter_m / 2.0
    for side, label in ((1, "WM-R"), (-1, "WM-L")):
        check_clear_of_holes(washer, (socket, pin), label, "the socket or the pin")
        check_clear_of_outlines(washer, [b.outline for b in bosses], label, "a boss")
        y0, y1 = sorted((side * m.y_inner_m, side * (m.y_inner_m - BOLT_HEAD_STACK_M)))
        head = ((bolt.x_m - half, y0, bolt.y_m - half), (bolt.x_m + half, y1, bolt.y_m + half))
        check_head_clear(frame.components, head, label)


# ------------------------------------------------------------------------------- solid bulkheads ---
def _firewall(frame: Frame) -> tuple[KitPart, KitPart]:
    x, t = frame.stations[0], frame.bulkhead_t_m
    plate = section_face(frame.inner_section(x))  # the nose widens aft, so the front face bounds the pair
    for k in range(2):
        _assert_clear(frame, "FW-1", x + k * t, plate)
    return (KitPart("FW-1a", "bulkhead", plate, station_location(x)),
            KitPart("FW-1b", "bulkhead", plate, station_location(x + t)))


def _boom_mount_parts(frame: Frame) -> list[KitPart]:
    boom = frame.layout.tail_boom
    if boom is None:
        return []
    if not frame.layout.pod.is_round:
        parts = boom_mount_parts(frame)
        for part in (p for p in parts if not p.label.startswith(STRIP_PREFIX)):
            _assert_clear(frame, part.label, part.location.position.X, part.outline, grows="length")
        return parts
    hole = Hole(boom.y_m, boom.z_m, tail_boom_tube(boom, frame.settings).od_m + frame.settings.fit_clearance_m)
    parts = []
    for k, x in enumerate(frame.boom_mounts, start=1):
        label = f"BM-{k}"
        # the tail cone narrows aft: the aft face bounds the plate
        plate = section_face(frame.inner_section(x + frame.bulkhead_t_m))
        _assert_clear(frame, label, x, plate)
        parts.append(KitPart(label, "bulkhead", drill(plate, (hole,), label), station_location(x)))
    return parts


# ------------------------------------------------------------------------------------------ API ---
def fuselage_parts(
    layout: AircraftLayout, spar: SparPlan, components: Sequence[PlacedComponent], settings: FabricationSettings,
    *, loads: PlateLoads, plates_only: bool = False, box: WingBox = WingBox(), box_only: bool = False,
) -> tuple[KitPart, ...]:
    """Crutch `C-1`, half-formers `F-nnU`/`F-nnL`, firewall `FW-1a`/`FW-1b`, wing-box plates `WM-L`/`WM-R` (plus
    socket bosses `WM-LD`/`WM-RD` when the plates alone cannot bear `loads`, R27/R32, and pin bosses `WM-LPD`/`WM-RPD`
    when the pin needs them, R31) and boom mounts `BM-1`/`BM-2` (a flat pod's with their collar and strips,
    `boom_mounts`); only the plates and their bosses with `plates_only` (the pin station search, K-46). Every component
    crossing a former, the crutch or a plate gets an opening there; with no components the formers carry only lightening
    holes (plus stringer notches and the wing-box slots).
    On a flat pod with the wing box `box` says, whose bosses are `WM-LT`/`WM-RT` instead; `box_only` then leaves out all
    but the plates, what is glued on them, and the upper halves of the two formers that hold their tabs.
    """
    boom_at = boom_places(layout, settings)
    frame = Frame(
        layout=layout, settings=settings, components=tuple(components),
        stations=former_stations(layout, spar, settings, components, box),
        boom_mounts=_boom_mount_stations(layout, settings), mount=wing_box_mount(layout, spar, settings, box),
        crutch_t_m=settings.sheet_for("crutch").thickness_m, former_t_m=settings.sheet_for("former").thickness_m,
        bulkhead_t_m=settings.sheet_for("bulkhead").thickness_m,
        boom_crutch_end_m=None if boom_at is None else boom_at.crutch_end_m,
    )
    holders = (frame.mount.body_x_m[0] - frame.former_t_m, frame.mount.body_x_m[1]) if box_only else None
    # first: a too-big component names the former it breaks
    formers = () if plates_only else half_formers(frame, holders)
    plates = {side: _mount_plate(frame, side) for side in (-1, 1)}
    bosses = (_wing_box_bosses(frame, spar, loads, plates) if layout.pod.is_round else
              _flat_box_parts(frame, spar, plates))
    _check_bolt_seats(frame, spar, bosses)
    if plates_only or box_only:
        return *formers, plates[-1], plates[1], *bosses
    nose = nose_parts(frame) if layout.pod.has_blunt_nose else _firewall(frame)
    return (crutch_part(frame), *formers, *nose, plates[-1], plates[1], *bosses, *_boom_mount_parts(frame))
