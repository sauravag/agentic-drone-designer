"""Wing and tail rib parts for the laser-cut kit (frame convention: see `kit.py`).

Wing ribs start at the spar joint on the fuselage skin and repeat every `RIB_PITCH_M` to the tip. Each rib
has the spar hole sized to the spar tube at its station, a wiring hole inboard of the aileron servo,
lightening holes, and is split at the hinge inside the aileron span. The root rib is a 3 mm doubler with
an anti-rotation pin hole (the R31 rod, at the sourced edge distance: `pin_holes`); when the pin needs one, a pin boss
doubler `WR-PD` / `WL-PD` (an annulus `pin_boss_width_m` wide round the pin hole, doubler stock) is glued to the root
rib's outboard face. The
root rib also carries the R36 wing bolt hole, and the captive-nut plate `NP-R` / `NP-L` is glued to its outboard face
(`wing_retention`).
Each tail surface's ribs carry its own stock spar, strength-sized at the root for the R35 tail load
(`tail_spar_tubes`), wherever it fits the local depth. Tail ribs are placed in each panel's own frame
(`panel_planform`, `panel_point`): a V-tail panel runs from the boom axis along its dihedral, its ribs square to it.
"""

import dataclasses
import functools
import logging
import math
from dataclasses import dataclass
from typing import Callable, Final, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings, PartFamily, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import (
    AILERON_CHORD_FRACTION,
    AILERON_ETA,
    TAIL_CONTROL_CHORD_FRACTION,
    TAIL_CONTROL_ETA,
    AircraftLayout,
    PlacedTailSurface,
    SurfacePlanform,
)
from src.tools.aero_cad.structure import RIB_PITCH_M, SPAR_CHORD_STATION, STATION_EPS
from src.tools.fabrication.kit import KitPart, Vec3
from src.tools.fabrication.pin_holes import (
    check_bolt_hole,
    check_bolt_shear,
    check_edge_distance,
    check_pin_hole,
    edge_distance_m,
    pin_boss_width_m,
    edge_keep_out,
    pin_stack_thickness_m,
)
from src.tools.fabrication.rib_outline import (
    Hole,
    airfoil_face,
    camber_point,
    circle_face,
    contains,
    drill,
    keeps_web,
    lightening_holes,
    notched_profile,
    oblique_diameter_m,
    rect_face,
    split_at,
)
from src.tools.fabrication.skin import max_skin_radius_m
from src.tools.fabrication.tubes import (
    FIT_EPS_M,
    MIN_WEB_M,
    KitUnavailable,
    SparPlan,
    boom_tube,
    depth_limit_m,
    elliptic_root_moment_nm,
    smallest_passing,
    spar_member_at,
    tail_panel_load_n,
    usable_depth_m,
)
from src.tools.fabrication.wing_retention import (
    NUT_PLATE_LABELS,
    check_clear_of_holes,
    nut_plate_outline,
)
from src.tools.fabrication.wing_stiffness import dbox_web_x_m

logger = logging.getLogger(__name__)

AILERON_HINGE_FRACTION: Final[float] = 1.0 - AILERON_CHORD_FRACTION
TAIL_HINGE_FRACTION: Final[float] = 1.0 - TAIL_CONTROL_CHORD_FRACTION
# 50 % chord, forward if too thin (or, on the root rib, if the R36 wing bolt and its nut plate are in the way); then
# aft of the bolt, still ahead of the aileron hinge (75 %), when the root rib's pin keep-out (Task 7 C1) and the bolt
# fill the forward band (a pin at 35-45 % chord). A rib takes the first that fits, so ribs that fitted keep theirs.
WIRING_CHORD_FRACTIONS: Final[tuple[float, ...]] = (0.50, 0.45, 0.40, 0.35, 0.55, 0.60, 0.65)
WIRING_HOLE_DIAMETER_M: Final[float] = 0.008
ROOT_PIN_BOSS_LABEL: Final[str] = "WR-PD"
ROOT_BOSS_MID_SLABS: Final[float] = 1.5  # the root pin boss slab [y + t, y + 2t] has its mid-plane 1.5 t outboard
AREA_EPS_M2: Final[float] = 1e-10
FIT_PROFILE_CACHE_SIZE: Final[int] = 64  # root profiles per session (one per pod joint)
LIGHTENING_CHORD_FRACTIONS: Final[tuple[float, ...]] = (0.38, 0.62)  # either side of the wiring hole
SERVO_PLATE_CHORD_M: Final[float] = 0.040
SERVO_PLATE_SPAN_M: Final[float] = 0.050
SERVO_CUTOUT_CHORD_M: Final[float] = 0.013  # 9 g micro servo body, lying spanwise
SERVO_CUTOUT_SPAN_M: Final[float] = 0.024
SERVO_CHORD_FRACTION: Final[float] = 0.45  # plate centre, ahead of the hinge
SERVO_PLATE_LABELS: Final[tuple[str, str]] = ("WR-SV", "WL-SV")  # right, left (`wing_ribs` mirrors the right)
# Label prefixes of the parts cut for each surface (`<panel name>-`: the wing panels `WR`, `WL`; the tail panels of
# `tail_panels`, `HR`, `HL`, `VR`, `VL` and the fin `V`); the as-built ledger books a part by them (`as_built.ledger`).
WING_LABEL_PREFIXES: Final[tuple[str, ...]] = ("WR-", "WL-")
TAIL_LABEL_PREFIXES: Final[tuple[str, ...]] = ("HR-", "HL-", "VR-", "VL-", "V-")
TAIL_MOUNT_LABEL: Final[str] = "TM-1"  # the fin mount on the boom (R20)
TAIL_MOUNT_MIN_WIDTH_M: Final[float] = 0.020
RIB_ROTATION_DEG: Final[tuple[float, float, float]] = (90.0, 0.0, 0.0)  # local y -> up, local z -> -y
FLAT_ROTATION_DEG: Final[tuple[float, float, float]] = (0.0, 0.0, 0.0)
ANGLE_EPS_DEG: Final[float] = 1e-9  # a dihedral this close to 0 is a flat horizontal tail


def spar_depth_at(surface: SurfacePlanform, airfoil: AirfoilShape, settings: FabricationSettings, *,
                  root_doubler_m: Optional[float]) -> Callable[[float], float]:
    """Usable tube depth at span station y, measured the way the rib's web check measures it.

    The local "thickness" is the diameter of the largest circle centred on the camber line at the spar
    station (twice its distance to the outline). That is slightly less than the vertical thickness, because
    the surfaces slope, so a tube sized to it always keeps the minimum web around its hole. The spar line leans
    (taper, dihedral), so the depth is also reduced to the tube whose R19 oblique rib hole still fits. At
    `root_doubler_m` (the wing's root station, None for tails) the rib is the thicker root doubler.
    """
    centre = bd.Vertex(*camber_point(airfoil, 1.0, SPAR_CHORD_STATION), 0.0)
    ratio = 2.0 * centre.distance_to(airfoil_face(airfoil, 1.0).outer_wire())  # unit chord; scales with chord
    lean = line_lean(surface, airfoil, SPAR_CHORD_STATION)
    t_rib, t_root = settings.sheet_for("rib").thickness_m, settings.sheet_for("doubler").thickness_m

    def depth(y: float) -> float:
        on_root = root_doubler_m is not None and abs(y - root_doubler_m) <= FIT_EPS_M
        walk = (t_root if on_root else t_rib) * lean  # R19: the rib hole grows to OD/cos + t tan
        return (usable_depth_m(ratio * surface.chord_at(y), settings) - walk) / math.hypot(1.0, lean)
    return depth


def panel_rib_stations(start_m: float, semi_span_m: float) -> tuple[float, ...]:
    """Rib stations of one panel of any surface (wing, horizontal tail, fin): `start_m` and every RIB_PITCH_M
    outboard of it, up to the semi-span (fin: height)."""
    count = math.floor((semi_span_m - start_m) / RIB_PITCH_M + STATION_EPS) + 1
    return tuple(start_m + k * RIB_PITCH_M for k in range(count))


# A rib moved out of a lift-boom clamp zone sits this far clear of the zone edge (not on it, where the BC-R1 web
# would be exactly MIN_WEB_M), and keeps at least half the nominal rib pitch to its neighbours.
RIB_CLAMP_MARGIN_M: Final[float] = 0.0005
MIN_RIB_SPACING_M: Final[float] = RIB_PITCH_M / 2.0


@dataclass(frozen=True)
class RibKeepOut:
    """Span band |y - centre_m| < half_width_m that no wing rib centre may fall in (a lift-boom clamp). The test is
    strict with no tolerance, matching the BC-R1 web check: a rib on the edge leaves exactly MIN_WEB_M, which it
    accepts."""

    centre_m: float
    half_width_m: float

    def contains(self, y_m: float) -> bool:
        return abs(y_m - self.centre_m) < self.half_width_m


def _clear_station(y_m: float, lo_m: float, hi_m: Optional[float], semi_span_m: float,
                   keep_out: Sequence[RibKeepOut]) -> Optional[float]:
    """`y_m` moved RIB_CLAMP_MARGIN_M beyond the nearest edge of the zone it falls in, outboard first. The new
    station keeps MIN_RIB_SPACING_M to the previous rib `lo_m` and the next one `hi_m` (None for the last rib, which
    must stay within the semi-span) and lies outside every zone; None when neither side qualifies."""
    zone = next((z for z in keep_out if z.contains(y_m)), None)
    if zone is None:
        return y_m
    reach: float = zone.half_width_m + RIB_CLAMP_MARGIN_M
    for candidate in (zone.centre_m + reach, zone.centre_m - reach):
        spaced = candidate - lo_m >= MIN_RIB_SPACING_M and (
            candidate <= semi_span_m if hi_m is None else hi_m - candidate >= MIN_RIB_SPACING_M)
        if spaced and not any(z.contains(candidate) for z in keep_out):
            return candidate
    return None


def clear_rib_stations(stations: Sequence[float], keep_out: Sequence[RibKeepOut],
                       semi_span_m: float) -> tuple[float, ...]:
    """`stations` with every rib that falls in a keep-out zone moved just clear of the zone (outboard preferred; the
    last rib can only move inboard, the root rib on the fuselage joint never moves). A rib with no clear, spaced
    station is dropped with a warning; the ribs outboard of it are then renumbered (labels stay contiguous) and the
    servo bay is placed from the remaining stations."""
    if not stations:
        return ()
    moved: tuple[float, ...] = (stations[0],)
    for i, y in enumerate(stations[1:], start=1):
        hi = stations[i + 1] if i + 1 < len(stations) else None
        clear = _clear_station(y, moved[-1], hi, semi_span_m, keep_out)
        if clear is None:
            logger.warning("wing rib at y = %.3f m has no station clear of the lift-boom clamps; rib dropped", y)
            continue
        moved = (*moved, clear)
    return moved


def wing_rib_stations(spar: SparPlan, semi_span_m: float) -> tuple[float, ...]:
    """The wing rib stations of one panel: the plan's (moved clear of the lift-boom clamps) or the nominal pitch."""
    return spar.rib_stations_m or panel_rib_stations(spar.joint_y_m, semi_span_m)


def socket_axis_m(layout: AircraftLayout, y_m: float = 0.0,
                  fraction: float = SPAR_CHORD_STATION) -> tuple[float, float]:
    """(x, z) where a wing's spar axis (or, with `fraction`, its chord line at that fraction on the camber line)
    crosses span station y. Each socket tube is coaxial with its own wing's spar, so it follows the dihedral and
    meets the other at the centreline (y = 0)."""
    wing = layout.wing
    dx, dz = camber_point(load_airfoil(layout.airfoil), wing.chord_at(y_m), fraction)
    return wing.x_le_root_m + dx, wing.z_at(y_m) + dz


def _label(prefix: str, index: int) -> str:
    return f"{prefix}{index + 1:02d}"


def _rib_pieces(
    label: str, family: PartFamily, profile: bd.Face, chord: float, holes: Sequence[Hole],
    hinge_x_m: Optional[float], airfoil: AirfoilShape, location: bd.Location, keep_out: Sequence[Hole] = (),
) -> tuple[KitPart, ...]:
    """One notched rib profile (or its fore + aft pieces at the hinge), drilled and lightened. Lightening holes
    also keep MIN_WEB_M from each `keep_out` circle (a part glued to the rib, not drilled).

    All pieces share `location`."""
    faces = (profile,) if hinge_x_m is None else split_at(profile, hinge_x_m)
    names = (label, label + "A")[: len(faces)]
    owned = [tuple(h for h in holes if contains(face, h)) for face in faces]
    if sum(len(o) for o in owned) != len(holes):
        raise KitUnavailable(f"a hole breaks out of rib {label}")
    centres = [camber_point(airfoil, chord, f) for f in LIGHTENING_CHORD_FRACTIONS]
    parts: list[KitPart] = []
    for name, face, own in zip(names, faces, owned):
        light = lightening_holes(face, (*own, *keep_out), centres)
        parts.append(KitPart(name, family, drill(face, own + light, name), location))
    return tuple(parts)


def _rib_location(x_m: float, y_station_m: float, z_m: float, thickness_m: float, is_root: bool) -> bd.Location:
    """Right-panel rib location: the slab (extruded toward -y) is centred on its station, except a panel's
    root rib, which lies just outboard of the root station so it stays outside the skin or boom."""
    top = y_station_m + (thickness_m if is_root else thickness_m / 2.0)
    return bd.Location((x_m, top, z_m), RIB_ROTATION_DEG)


def _mirrored(part: KitPart, side_from: str, side_to: str, settings: FabricationSettings) -> KitPart:
    """Left-panel copy: same outline, placed so the extruded solid is the exact y-mirror of the right one."""
    pos = part.location.position
    normal_y = (part.location * bd.Location((0.0, 0.0, 1.0))).position.Y - pos.Y  # extrusion direction in y
    mirrored_y = -pos.Y - normal_y * settings.sheet_for(part.family).thickness_m
    location = bd.Location((pos.X, mirrored_y, pos.Z), tuple(part.location.orientation))
    return dataclasses.replace(part, label=part.label.replace(side_from, side_to, 1), location=location)


def spar_hole_m(spar: SparPlan, y_m: float, settings: FabricationSettings) -> float:
    """Nominal (square-crossing) hole for the spar member at y."""
    return spar_member_at(spar, y_m).od_m + settings.fit_clearance_m


def _in_span(eta: float, span: tuple[float, float]) -> bool:
    return span[0] <= eta <= span[1]


def _servo_bay_y(stations: Sequence[float], wing: SurfacePlanform) -> float:
    """Middle of the first aileron bay (or of the aileron span if it holds fewer than two ribs)."""
    inside = [y for y in stations if _in_span(y / wing.semi_span_m, AILERON_ETA)]
    if len(inside) >= 2:
        return 0.5 * (inside[0] + inside[1])
    return 0.5 * sum(AILERON_ETA) * wing.semi_span_m


def _wing_rib_profile(airfoil: AirfoilShape, chord: float, member: TubeStock, spar: SparPlan,
                      settings: FabricationSettings) -> bd.Face:
    """Rib outline; with the D-box its skin is inset by the sheet thickness ahead of the D-box web (R45)."""
    if spar.dbox_thickness_m is None:
        return notched_profile(airfoil, chord, settings)
    return notched_profile(airfoil, chord, settings, inset_m=spar.dbox_thickness_m,
                           inset_end_x_m=dbox_web_x_m(chord, member.od_m, settings))


def _wing_rib(
    index: int, y: float, servo_y: float, layout: AircraftLayout, airfoil: AirfoilShape,
    spar: SparPlan, settings: FabricationSettings,
) -> tuple[KitPart, ...]:
    wing = layout.wing
    chord = wing.chord_at(y)
    label, is_root = _label("WR-", index), index == 0
    family: PartFamily = "doubler" if is_root else "rib"
    t = settings.sheet_for(family).thickness_m
    mid = y + t / 2.0 if is_root else y  # slab mid-plane (R8)
    member = spar_member_at(spar, y)
    profile = _wing_rib_profile(airfoil, chord, member, spar, settings)
    holes = [_checked(profile, oblique_hole(wing, airfoil, SPAR_CHORD_STATION, y, mid, member.od_m, t, settings), [], label)]
    keep_out = _root_holes(profile, layout, airfoil, spar, settings, holes, label) if is_root else []
    if y < servo_y:  # aileron servo leads run inboard from the servo bay, clear of the nut plate
        holes.append(_placed_hole(profile, airfoil, chord, WIRING_CHORD_FRACTIONS, WIRING_HOLE_DIAMETER_M,
                                  [*holes, *keep_out], label))
    hinge = AILERON_HINGE_FRACTION * chord if _in_span(y / wing.semi_span_m, AILERON_ETA) else None
    location = _rib_location(wing.x_le_root_m, y, wing.z_at(y), t, is_root)
    pieces = _rib_pieces(label, family, profile, chord, holes, hinge, airfoil, location, keep_out)
    if is_root:
        _check_finished_root(pieces[0], holes, spar, settings)
    return pieces


def _check_finished_root(root: KitPart, holes: Sequence[Hole], spar: SparPlan, settings: FabricationSettings) -> None:
    """C1/m3: the pin hole (edge distance, net section, tear-out) and the wing bolt hole (bearing, tear-out under the
    pin's couple load) checked on the FINISHED root doubler, its wiring and lightening holes drilled (holes are
    edges); the nylon bolt's own shear (K-47) first."""
    check_bolt_shear(root.label, spar.bolt.size, spar.pin.load_n, settings)
    t = settings.sheet_for("doubler").thickness_m
    pin, bolt = holes[1], holes[2]  # `_root_holes` order: spar, pin, bolt (then the wiring hole)
    check_pin_hole(root.label, pin, root.outline, spar.pin.load_n, pin_stack_thickness_m(t, spar.pin.root_boss),
                   settings)
    check_bolt_hole(root.label, bolt, root.outline, spar.pin.load_n, t, settings)


def _root_holes(profile: bd.Face, layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                settings: FabricationSettings, holes: list[Hole], label: str) -> list[Hole]:
    """Adds the root doubler's anti-rotation pin hole (R31) and wing bolt hole (R36) to `holes`, each with its web
    checked, then a first check of the pin hole on the doubler drilled with its spar and bolt holes (the finished part
    is checked again, `_check_finished_root`); returns what the wiring and lightening holes keep clear of: the nut
    plate's footprint and the pin's and the bolt's keep-out circles (C1/K-45, `edge_keep_out`)."""
    t = settings.sheet_for("doubler").thickness_m
    pin_hole_m(spar.pin.rod_m, settings)  # the pin rod must be in stock
    pin = _checked(profile, _root_hole(layout, airfoil, spar, settings, spar.pin.chord_fraction, spar.pin.rod_m),
                   holes, label)
    holes.append(pin)
    bolt = _checked(profile, _root_bolt_hole(layout, airfoil, spar, settings), holes, label)
    holes.append(bolt)
    check_pin_hole(label, pin, drill(profile, holes, label), spar.pin.load_n,
                   pin_stack_thickness_m(t, spar.pin.root_boss), settings)
    centre = _nut_plate_centre(layout, airfoil, spar, settings)
    return [Hole(centre.x_m, centre.y_m, spar.bolt.size.nut_plate_diameter_m), edge_keep_out(pin), edge_keep_out(bolt)]


def _root_hole(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings,
               fraction: float, rod_m: float) -> Hole:
    """A rod's hole in the root doubler (slab [y, y + t]) on the wing's `fraction` line, with the fit clearance."""
    y, t = spar.joint_y_m, settings.sheet_for("doubler").thickness_m
    return oblique_hole(layout.wing, airfoil, fraction, y, y + t / 2.0, rod_m, t, settings)


def _root_bolt_hole(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                    settings: FabricationSettings) -> Hole:
    """The R36 wing bolt's clearance hole in the root doubler (its size and station: `spar.bolt`; no extra fit
    clearance)."""
    y, t, bolt = spar.joint_y_m, settings.sheet_for("doubler").thickness_m, spar.bolt
    return oblique_hole(layout.wing, airfoil, bolt.chord_fraction, y, y + t / 2.0, bolt.size.clearance_hole_m, t,
                        settings, clearance_m=0.0)


def root_spar_outlines(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                       settings: FabricationSettings) -> tuple[bd.Face, bd.Face]:
    """The root doubler's profile, and that profile drilled with its spar hole; neither depends on the wing bolt or
    the pin, so the station search builds them once."""
    y = spar.joint_y_m
    member = spar_member_at(spar, y)
    profile = _wing_rib_profile(airfoil, layout.wing.chord_at(y), member, spar, settings)
    spar_hole = _root_hole(layout, airfoil, spar, settings, SPAR_CHORD_STATION, member.od_m)
    return profile, drill(profile, (spar_hole,), _label("WR-", 0))


def root_bolt_check(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings,
                    spar_drilled: bd.Face) -> tuple[float, Optional[str]]:
    """K-45's quick first check of `spar.bolt` (size and station) in the root doubler drilled with its spar hole: the
    bolt hole's e/d and why it fails (None when it passes the sourced edge distance)."""
    label, bolt = _label("WR-", 0), _root_bolt_hole(layout, airfoil, spar, settings)
    edge = edge_distance_m(bolt, spar_drilled)
    try:
        check_edge_distance(label, bolt, edge, "wing bolt hole")
    except KitUnavailable as exc:
        return edge / bolt.diameter_m, str(exc)
    return edge / bolt.diameter_m, None


def root_pin_check(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings,
                   outlines: tuple[bd.Face, bd.Face]) -> tuple[float, Optional[str]]:
    """K-40/K-41: the root doubler's pin hole e/d with `spar.pin` at its chord station, and why the root doubler, the
    pin boss or the nut plate refuses that pin; None when they all take it. A quick first check runs on `outlines`
    (`root_spar_outlines`: the profile, and the profile drilled with the spar hole), the wing bolt's hole an edge at its
    centre distance less its radius (no boolean, K-46); when that passes, the root doubler is built as the kit cuts it
    (wiring and lightening holes kept out of the pin's and the bolt's circles, C1); the e/d is the finished part's."""
    _, spar_drilled = outlines
    label = _label("WR-", 0)
    pin = _root_hole(layout, airfoil, spar, settings, spar.pin.chord_fraction, spar.pin.rod_m)
    bolt = _root_bolt_hole(layout, airfoil, spar, settings)
    to_bolt = math.hypot(pin.x_m - bolt.x_m, pin.y_m - bolt.y_m) - bolt.diameter_m / 2.0
    edge = min(edge_distance_m(pin, spar_drilled), to_bolt)
    try:
        check_edge_distance(label, pin, edge)
        edge = edge_distance_m(pin, _root_rib(layout, airfoil, spar, settings).outline)
        _root_pin_boss(layout, airfoil, spar, settings)
        _nut_plate(layout, airfoil, spar, settings)
    except KitUnavailable as exc:
        return edge / pin.diameter_m, str(exc)
    return edge / pin.diameter_m, None


def _root_rib(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings) -> KitPart:
    """The root doubler `WR-01` exactly as `wing_ribs` cuts it (its finished checks run as it is built)."""
    stations = wing_rib_stations(spar, layout.wing.semi_span_m)
    return _wing_rib(0, stations[0], _servo_bay_y(stations, layout.wing), layout, airfoil, spar, settings)[0]


def root_doubler(layout: AircraftLayout, spar: SparPlan, airfoil: AirfoilShape,
                 settings: FabricationSettings) -> KitPart:
    """The root doubler `WR-01` as `wing_ribs` cuts it, its hole checks run (K-36, ruling L-7: part of the chain each
    wing root is tried through); raises `KitUnavailable` when a hole breaks out or fails its edge distance."""
    return _root_rib(layout, airfoil, spar, settings)


def line_lean(surface: SurfacePlanform, airfoil: AirfoilShape, fraction: float) -> float:
    """Off-normal travel per unit span (fin: per unit height) of the surface's line at `fraction` chord on the
    camber line; the line is straight because chord and dihedral height are linear in span."""
    span = surface.semi_span_m
    (x0, v0), (x1, v1) = (camber_point(airfoil, surface.chord_at(s), fraction) for s in (0.0, span))
    rise = surface.z_at(span) - surface.z_at(0.0) if surface.is_symmetric else 0.0
    return math.hypot(x1 - x0, v1 - v0 + rise) / span


def oblique_hole(surface: SurfacePlanform, airfoil: AirfoilShape, fraction: float, station_m: float, mid_m: float,
                 rod_od_m: float, thickness_m: float, settings: FabricationSettings,
                 clearance_m: Optional[float] = None) -> Hole:
    """R19: rib-local hole for a rod on the surface's `fraction` line through a rib at `station_m` whose slab
    mid-plane is at `mid_m`: centred where the line crosses the mid-plane, OD/cos + t tan + clearance across (the
    settings' fit clearance unless `clearance_m` is given, e.g. 0 for a bolt's own clearance hole)."""
    dx, dv = camber_point(airfoil, surface.chord_at(mid_m), fraction)
    if surface.is_symmetric:  # the rib is placed at its station's dihedral height
        dv += surface.z_at(mid_m) - surface.z_at(station_m)
    lean = line_lean(surface, airfoil, fraction)
    clearance = settings.fit_clearance_m if clearance_m is None else clearance_m
    return Hole(dx, dv, oblique_diameter_m(rod_od_m, thickness_m, lean) + clearance)


def _checked(profile: bd.Face, hole: Hole, others: Sequence[Hole], label: str) -> Hole:
    if not keeps_web(profile, hole, others):
        raise KitUnavailable(
            f"no room for a {hole.diameter_m * 1e3:.1f} mm hole with a {MIN_WEB_M * 1e3:.0f} mm web in rib {label}"
        )
    return hole


def _placed_hole(
    profile: bd.Face, airfoil: AirfoilShape, chord: float, fractions: Sequence[float], diameter_m: float,
    others: Sequence[Hole], label: str,
) -> Hole:
    """First camber-line station in `fractions` where the hole keeps the minimum web."""
    for fraction in fractions:
        hole = Hole(*camber_point(airfoil, chord, fraction), diameter_m)
        if keeps_web(profile, hole, others):
            return hole
    raise KitUnavailable(
        f"no room for a {diameter_m * 1e3:.1f} mm hole with a {MIN_WEB_M * 1e3:.0f} mm web in rib {label}"
    )


def pin_hole_m(rod_m: float, settings: FabricationSettings) -> float:
    """Nominal hole for the anti-rotation pin rod, which must be in stock."""
    if not any(abs(r - rod_m) <= FIT_EPS_M for r in settings.rods_m):
        raise KitUnavailable(f"no {rod_m * 1e3:.0f} mm rod in stock for the wing pin")
    return rod_m + settings.fit_clearance_m


def _root_pin_boss(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                   settings: FabricationSettings) -> tuple[KitPart, ...]:
    """R31: when the root doubler alone cannot bear the pin load, a pin boss of doubler stock on its outboard face
    (the next slab outboard), an annulus `pin_boss_width_m` wide round the pin hole (so a boss that fits meets the
    sourced edge distance), inside the root profile."""
    if not spar.pin.root_boss:
        return ()
    wing, y, label = layout.wing, spar.joint_y_m, ROOT_PIN_BOSS_LABEL
    t = settings.sheet_for("doubler").thickness_m
    hole = oblique_hole(wing, airfoil, spar.pin.chord_fraction, y, y + ROOT_BOSS_MID_SLABS * t, spar.pin.rod_m, t,
                        settings)
    ring = _boss_ring(hole)
    if circle_face(ring).cut(_fit_profile(airfoil, wing.chord_at(y), settings)).area > AREA_EPS_M2:
        raise KitUnavailable(f"anti-rotation pin: the pin boss {label} ({ring.diameter_m * 1e3:.1f} mm across) does "
                             f"not fit inside the root rib")
    location = _rib_location(wing.x_le_root_m, y + t, wing.z_at(y), t, True)  # slab [y + t, y + 2t]
    return (KitPart(label, "doubler", drill(circle_face(ring), (hole,), label), location),)


@functools.lru_cache(maxsize=FIT_PROFILE_CACHE_SIZE)
def _fit_profile(airfoil: AirfoilShape, chord_m: float, settings: FabricationSettings) -> bd.Face:
    """The root profile the pin boss and the nut plate must fit inside, memoised: the station search asks it for every
    candidate (K-46). Only ever the right-hand side of a `cut`, which leaves it untouched, so it is safe to share."""
    return notched_profile(airfoil, chord_m, settings)


def _boss_ring(hole: Hole) -> Hole:
    """A pin boss's outer circle: `pin_boss_width_m` round `hole`."""
    return Hole(hole.x_m, hole.y_m, hole.diameter_m + 2.0 * pin_boss_width_m(hole.diameter_m))


def _nut_plate_centre(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
                      settings: FabricationSettings) -> Hole:
    """Where the bolt line crosses the nut plate's slab [y + t, y + 2t] (outboard of the root doubler), rib-local."""
    y, t, bolt = spar.joint_y_m, settings.sheet_for("doubler").thickness_m, spar.bolt
    return oblique_hole(layout.wing, airfoil, bolt.chord_fraction, y, y + ROOT_BOSS_MID_SLABS * t,
                        bolt.size.clearance_hole_m, t, settings, clearance_m=0.0)


def _nut_plate(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
               settings: FabricationSettings) -> KitPart:
    """R36 `NP-R`: the captive-nut plate on the root doubler's outboard face (slab [y + t, y + 2t], beside any pin
    boss), inside the root profile and MIN_WEB_M clear of the spar, the pin and the pin boss."""
    wing, y, label = layout.wing, spar.joint_y_m, NUT_PLATE_LABELS[1]
    t = settings.sheet_for("doubler").thickness_m
    mid, centre = y + ROOT_BOSS_MID_SLABS * t, _nut_plate_centre(layout, airfoil, spar, settings)
    outline = nut_plate_outline(centre.x_m, centre.y_m, spar.bolt.size, settings, label)
    if outline.cut(_fit_profile(airfoil, wing.chord_at(y), settings)).area > AREA_EPS_M2:
        raise KitUnavailable(f"wing bolt: the nut plate {label} does not fit inside the root rib")
    spar_rod = oblique_hole(wing, airfoil, SPAR_CHORD_STATION, y, mid, spar_member_at(spar, y).od_m, t, settings)
    pin = oblique_hole(wing, airfoil, spar.pin.chord_fraction, y, mid, spar.pin.rod_m, t, settings)
    ring = _boss_ring(pin) if spar.pin.root_boss else pin
    disc = Hole(centre.x_m, centre.y_m, spar.bolt.size.nut_plate_diameter_m)
    check_clear_of_holes(disc, (spar_rod, ring), label, "the spar, the pin or its boss")
    location = _rib_location(wing.x_le_root_m, y + t, wing.z_at(y), t, True)  # slab [y + t, y + 2t]
    return KitPart(label, "doubler", outline, location)


def _servo_plate(wing: SurfacePlanform, y: float) -> KitPart:
    """Flat plate in the chord plane of the first aileron bay, with a cut-out for the servo body."""
    half_c, half_s = SERVO_PLATE_CHORD_M / 2.0, SERVO_PLATE_SPAN_M / 2.0
    cut_c, cut_s = SERVO_CUTOUT_CHORD_M / 2.0, SERVO_CUTOUT_SPAN_M / 2.0
    outline = rect_face(-half_c, -half_s, half_c, half_s).cut(rect_face(-cut_c, -cut_s, cut_c, cut_s)).faces()[0]
    x = wing.x_le_root_m + SERVO_CHORD_FRACTION * wing.chord_at(y)
    return KitPart(SERVO_PLATE_LABELS[0], "plate", outline, bd.Location((x, y, wing.z_at(y)), FLAT_ROTATION_DEG))


def wing_ribs(
    layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
) -> tuple[KitPart, ...]:
    """Right-panel ribs `WR-01…` (+ aileron pieces `WR-kA`, servo plate `WR-SV`, pin boss `WR-PD` when needed),
    then the left panel `WL-…`, then the R36 captive-nut plates `NP-R`, `NP-L`."""
    stations = wing_rib_stations(spar, layout.wing.semi_span_m)
    servo_y = _servo_bay_y(stations, layout.wing)
    right = [p for i, y in enumerate(stations) for p in _wing_rib(i, y, servo_y, layout, airfoil, spar, settings)]
    right.append(_servo_plate(layout.wing, servo_y))
    right.extend(_root_pin_boss(layout, airfoil, spar, settings))
    nut = _nut_plate(layout, airfoil, spar, settings)
    nuts = (nut, _mirrored(nut, NUT_PLATE_LABELS[1], NUT_PLATE_LABELS[-1], settings))
    return tuple(right) + tuple(_mirrored(p, "WR-", "WL-", settings) for p in right) + nuts


def _over_root_chord(layout: AircraftLayout, surface: SurfacePlanform) -> float:
    return max_skin_radius_m(layout, surface.x_le_root_m, surface.x_le_root_m + surface.root_chord_m)


# ---------------------------------------------------------------------------------------- tail panels ---
def has_root_block(surface: PlacedTailSurface) -> bool:
    """A mirrored surface with dihedral (the V-tail) meets on the ply root block `VR-1` clamped on the boom; a flat
    horizontal tail and a fin start from the boom or the fuselage skin (R20)."""
    return surface.planform.is_symmetric and not math.isclose(surface.planform.dihedral_deg, 0.0, abs_tol=ANGLE_EPS_DEG)


def panel_planform(surface: PlacedTailSurface) -> SurfacePlanform:
    """The surface in its own panel frame, the parameter s running along the panel: a V-tail panel's dihedral is
    taken out (its frame turns with it); a horizontal tail and a fin are their own frames."""
    return dataclasses.replace(surface.planform, dihedral_deg=0.0) if has_root_block(surface) else surface.planform


def tail_panels(surface: PlacedTailSurface) -> tuple[tuple[float, str], ...]:
    """(side, name) of each panel: the fin `V`; a horizontal tail `HR`, `HL`; a V-tail `VR`, `VL` (rib prefixes
    `<name>-`, spars `TS-<name>`, edge strips `LE-<name>` / `TE-<name>`)."""
    if not surface.planform.is_symmetric:
        return ((1.0, "V"),)
    letter = "V" if has_root_block(surface) else "H"
    return ((1.0, f"{letter}R"), (-1.0, f"{letter}L"))


def panel_point(surface: PlacedTailSurface, side: float, s_m: float, x_m: float, w_m: float) -> Vec3:
    """Aircraft point at chordwise x, panel station s and thickness offset w (up from the chord plane) of one panel.
    A fin's s is its height; a horizontal tail's s is y (the planform's dihedral height, `z_at`); a V-tail panel
    runs from the boom axis along (0, side cos G, sin G), its thickness direction (0, -side sin G, cos G)."""
    plan = surface.planform
    if not plan.is_symmetric:
        return x_m, w_m, plan.z_root_m + s_m
    if not has_root_block(surface):
        return x_m, side * s_m, plan.z_at(s_m) + w_m
    g = math.radians(plan.dihedral_deg)
    return x_m, side * (s_m * math.cos(g) - w_m * math.sin(g)), plan.z_root_m + s_m * math.sin(g) + w_m * math.cos(g)


def root_block_face_m(layout: AircraftLayout, settings: FabricationSettings) -> float:
    """Distance from the boom axis to each face of the V-tail root block: the boom hole's radius plus a MIN_WEB_M
    web (the block rings the boom)."""
    boom = layout.tail_boom
    if boom is None:
        raise KitUnavailable("the V-tail root block needs a tail boom to clamp on")
    return (boom_tube(boom.diameter_m, settings).od_m + settings.fit_clearance_m) / 2.0 + MIN_WEB_M


def _root_radius_m(layout: AircraftLayout, surface: SurfacePlanform) -> float:
    boom = layout.tail_boom.diameter_m / 2.0 if layout.tail_boom is not None else 0.0
    return max(boom, _over_root_chord(layout, surface))


def tail_root_radius_m(layout: AircraftLayout) -> float:
    """R20: the horizontal-tail root ribs start outside both the boom and the fuselage skin over the whole root
    chord (as the wing starts at the skin joint)."""
    return _root_radius_m(layout, layout.htail)


def _boom_top_m(layout: AircraftLayout) -> Optional[float]:
    boom = layout.tail_boom
    return None if boom is None else boom.z_m + boom.diameter_m / 2.0


def _fin_has_mount(layout: AircraftLayout, fin: SurfacePlanform) -> bool:
    top = _boom_top_m(layout)
    return top is not None and top >= _over_root_chord(layout, fin)


def has_fin_mount(layout: AircraftLayout) -> bool:
    """R20: `TM-1` exists only where the boom, not the fuselage skin, limits the fin root."""
    return _fin_has_mount(layout, layout.vtail)


def _fin_start_m(layout: AircraftLayout, fin: SurfacePlanform, settings: FabricationSettings) -> float:
    skin, boom = _over_root_chord(layout, fin), _boom_top_m(layout)
    if boom is None:
        return skin - fin.z_root_m
    if boom >= skin:  # the boom limits the fin root, which sits on TM-1
        return boom + settings.sheet_for("plate").thickness_m - fin.z_root_m
    return skin - fin.z_root_m


def fin_start_m(layout: AircraftLayout, settings: FabricationSettings) -> float:
    """Height of the first fin rib above the fin root: on the fin mount `TM-1` on the boom (R9) where the boom is
    the limit, else on the fuselage skin over the root chord, bonded to the covering (R20)."""
    return _fin_start_m(layout, layout.vtail, settings)


def panel_start_m(layout: AircraftLayout, surface: PlacedTailSurface, settings: FabricationSettings) -> float:
    """Station of a tail panel's root rib: the fin start (height), the horizontal tail's root radius (y), or, along a
    V-tail panel, the root block's face or the fuselage skin over the root chord, whichever is farther out."""
    plan = surface.planform
    if not plan.is_symmetric:
        return _fin_start_m(layout, plan, settings)
    if not has_root_block(surface):
        return _root_radius_m(layout, plan)
    return max(root_block_face_m(layout, settings), _over_root_chord(layout, plan))


TailSpars = Mapping[str, TubeStock]  # R35: each tail surface's stock spar (one for all its panels), by surface name
TailSparLoads = Mapping[str, float]  # bending moment at each surface's panel spar root (N m), by surface name


def tail_spar_loads(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> TailSparLoads:
    """R35: each panel lifts q_max S_panel CL_max (`tail_panel_load_n`: half of a mirrored surface, all of a fin),
    elliptically along it; the spar's moment is taken where it starts (`panel_start_m`)."""
    return {t.name: elliptic_root_moment_nm(tail_panel_load_n(sizing, t, settings), t.planform.semi_span_m,
                                            panel_start_m(layout, t, settings))
            for t in layout.tail_surfaces}


def _surface_wording(surface: PlacedTailSurface) -> tuple[str, str]:
    """(surface, station) names for messages."""
    if not surface.planform.is_symmetric:
        return "fin", "height"
    return ("V-tail", "s") if has_root_block(surface) else ("horizontal tail", "y")


def _tail_spar_tube(surface: PlacedTailSurface, root_m: float, moment_nm: float, airfoil: AirfoilShape,
                    settings: FabricationSettings) -> TubeStock:
    """The smallest stock tube or rod that carries `moment_nm` at the root and fits the root's usable depth."""
    depth = spar_depth_at(panel_planform(surface), airfoil, settings, root_doubler_m=None)(root_m)
    tube = smallest_passing(((moment_nm, 0.0),), depth, settings)
    if tube is None:
        name, station = _surface_wording(surface)
        raise KitUnavailable(
            f"tail spar: no stock tube or rod carries the {name} load ({moment_nm:.1f} N·m) within its "
            f"{depth * 1e3:.1f} mm root depth at {station} = {root_m:.3f} m"
        )
    return tube


def tail_spar_tubes(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                    settings: FabricationSettings) -> TailSpars:
    """R35: each tail surface's panel spar, strength-sized at its root (`tail_spar_loads`). A spar runs out to where
    the depth stops admitting it (`_tail_surface_ribs`); the moment falls outboard, so the root check covers it."""
    loads = tail_spar_loads(sizing, layout, settings)
    return {t.name: _tail_spar_tube(t, panel_start_m(layout, t, settings), loads[t.name], airfoil, settings)
            for t in layout.tail_surfaces}


def _tail_surface_ribs(
    prefix: str, surface: SurfacePlanform, place: Callable[[int, float], bd.Location], start_m: float,
    airfoil: AirfoilShape, tube: TubeStock, settings: FabricationSettings,
) -> list[KitPart]:
    """Ribs of one tail surface; the spar hole appears only where it keeps the minimum web (the spar ends
    inboard of thinner ribs), and the root rib must carry it."""
    parts: list[KitPart] = []
    for index, span in enumerate(panel_rib_stations(start_m, surface.semi_span_m)):
        label, chord = _label(prefix, index), surface.chord_at(span)
        profile = notched_profile(airfoil, chord, settings)
        hole = tail_spar_hole(surface, airfoil, tube, index, span, settings)
        holes = [hole] if keeps_web(profile, hole, []) else []
        if index == 0 and not holes:
            raise KitUnavailable(f"the tail spar does not fit rib {label} with a {MIN_WEB_M * 1e3:.0f} mm web")
        hinge = TAIL_HINGE_FRACTION * chord if _in_span(span / surface.semi_span_m, TAIL_CONTROL_ETA) else None
        parts += _rib_pieces(label, "rib", profile, chord, holes, hinge, airfoil, place(index, span))
    return parts


def tail_rib_mid_m(surface: SurfacePlanform, index: int, span_m: float, thickness_m: float) -> float:
    """Slab mid-plane of a tail rib: fin ribs extrude up from their station, a horizontal-tail root rib lies
    outboard of its station, the other horizontal-tail ribs are centred on it (R8)."""
    if not surface.is_symmetric or index == 0:
        return span_m + thickness_m / 2.0
    return span_m


def tail_spar_hole(surface: SurfacePlanform, airfoil: AirfoilShape, tube: TubeStock, index: int, span_m: float,
                   settings: FabricationSettings) -> Hole:
    """R19 spar hole in tail rib `index` at `span_m`."""
    t = settings.sheet_for("rib").thickness_m
    mid = tail_rib_mid_m(surface, index, span_m, t)
    return oblique_hole(surface, airfoil, SPAR_CHORD_STATION, span_m, mid, tube.od_m, t, settings)


def first_rib_without_hole(surface: SurfacePlanform, start_m: float, airfoil: AirfoilShape, tube: TubeStock,
                           settings: FabricationSettings) -> Optional[float]:
    """Station of the first tail rib too thin to carry the spar hole with the minimum web (the rule
    `_tail_surface_ribs` drills by), or None when every rib carries it."""
    for index, s in enumerate(panel_rib_stations(start_m, surface.semi_span_m)):
        hole = tail_spar_hole(surface, airfoil, tube, index, s, settings)
        if not keeps_web(notched_profile(airfoil, surface.chord_at(s), settings), hole, []):
            return s
    return None


def tail_spar_depth_end_m(surface: SurfacePlanform, start_m: float, tube: TubeStock, airfoil: AirfoilShape,
                          settings: FabricationSettings) -> float:
    """Outermost station where the tail's spar depth still admits `tube`: the tip, or the depth limit inboard of it."""
    depth = spar_depth_at(surface, airfoil, settings, root_doubler_m=None)
    tip = surface.semi_span_m
    return tip if depth(tip) >= tube.od_m - FIT_EPS_M else depth_limit_m(depth, tube.od_m, start_m, tip)


def _fin_mount(layout: AircraftLayout, fin: SurfacePlanform) -> tuple[KitPart, ...]:
    """Ply saddle on top of the tail boom under the fin root (only where the boom is the limit, R20)."""
    boom = layout.tail_boom
    if boom is None or not _fin_has_mount(layout, fin):
        return ()
    width = max(boom.diameter_m, TAIL_MOUNT_MIN_WIDTH_M)
    outline = rect_face(0.0, -width / 2.0, fin.root_chord_m, width / 2.0)
    location = bd.Location((fin.x_le_root_m, 0.0, boom.z_m + boom.diameter_m / 2.0), FLAT_ROTATION_DEG)
    return (KitPart(TAIL_MOUNT_LABEL, "plate", outline, location),)


def _rib_top_m(index: int, span_m: float, thickness_m: float) -> float:
    """Station of a right-panel rib's +y-most face: the root rib lies outboard of its station, the others centred."""
    return span_m + (thickness_m if index == 0 else thickness_m / 2.0)


def _panel_rib_location(surface: PlacedTailSurface, side: float, top_m: float, thickness_m: float) -> bd.Location:
    """A mirrored panel's rib slab ending at station `top_m`, square to the panel: the right one extrudes inboard
    from `top_m` (turned 90 + G about x), the left one, its mirror, outboard to `top_m` (turned 90 - G)."""
    plan = surface.planform
    dihedral = plan.dihedral_deg if has_root_block(surface) else 0.0
    origin = top_m if side > 0 else top_m - thickness_m
    return bd.Location(panel_point(surface, side, origin, plan.x_le_root_m, 0.0),
                       (RIB_ROTATION_DEG[0] + side * dihedral, RIB_ROTATION_DEG[1], RIB_ROTATION_DEG[2]))


def _mirrored_panel(part: KitPart, surface: PlacedTailSurface, side_from: str, side_to: str,
                    settings: FabricationSettings) -> KitPart:
    """Left-panel copy of a right V-tail panel part: same outline, placed so its solid is the exact y-mirror."""
    pos, g = part.location.position, math.radians(surface.planform.dihedral_deg)
    top = pos.Y * math.cos(g) + (pos.Z - surface.planform.z_root_m) * math.sin(g)  # the origin's panel station
    location = _panel_rib_location(surface, -1.0, top, settings.sheet_for(part.family).thickness_m)
    return dataclasses.replace(part, label=part.label.replace(side_from, side_to, 1), location=location)


def _surface_ribs(layout: AircraftLayout, surface: PlacedTailSurface, airfoil: AirfoilShape, tube: TubeStock,
                  settings: FabricationSettings) -> list[KitPart]:
    """One tail surface's ribs: the fin's `V-…` extrude up from their station; a mirrored surface's right panel
    (`HR-…` / `VR-…`) then its left mirror (`HL-…` / `VL-…`)."""
    plan, start = panel_planform(surface), panel_start_m(layout, surface, settings)
    t_rib = settings.sheet_for("rib").thickness_m
    panels = tail_panels(surface)
    if not plan.is_symmetric:
        def fin_at(index: int, h: float) -> bd.Location:
            return bd.Location((plan.x_le_root_m, 0.0, plan.z_root_m + h), FLAT_ROTATION_DEG)
        return _tail_surface_ribs(f"{panels[0][1]}-", plan, fin_at, start, airfoil, tube, settings)

    def right_at(index: int, s: float) -> bd.Location:
        return _panel_rib_location(surface, 1.0, _rib_top_m(index, s, t_rib), t_rib)

    (_, right_name), (_, left_name) = panels
    right = _tail_surface_ribs(f"{right_name}-", plan, right_at, start, airfoil, tube, settings)
    if has_root_block(surface):
        left = [_mirrored_panel(p, surface, f"{right_name}-", f"{left_name}-", settings) for p in right]
    else:
        left = [_mirrored(p, f"{right_name}-", f"{left_name}-", settings) for p in right]
    return [*right, *left]


def fin_mounts(layout: AircraftLayout) -> tuple[KitPart, ...]:
    """The fin mount `TM-1` of each fin whose root the boom limits (R20); an EPP fin is bonded to it too."""
    fins = (t.planform for t in layout.tail_surfaces if not t.planform.is_symmetric)
    return tuple(m for fin in fins for m in _fin_mount(layout, fin))


def tail_ribs(layout: AircraftLayout, airfoil: AirfoilShape, spars: TailSpars,
              settings: FabricationSettings) -> tuple[KitPart, ...]:
    """Each tail surface's ribs in layout order (horizontal tail `HR-…`/`HL-…`, fin `V-…`, V-tail `VR-…`/`VL-…`,
    split at the hinge), each carrying its surface's spar from `spars` (`tail_spar_tubes`), then, where the boom
    limits a fin root, the fin mount `TM-1` (R20).

    `airfoil` is the tail section (`layout.TAIL_AIRFOIL_NAME` for OpenVSP-built tails). Fin ribs start on top of
    the mount plate, or on the fuselage skin; V-tail panels start at the root block's faces (or the skin).
    """
    ribs = [p for t in layout.tail_surfaces for p in _surface_ribs(layout, t, airfoil, spars[t.name], settings)]
    return (*ribs, *fin_mounts(layout))
