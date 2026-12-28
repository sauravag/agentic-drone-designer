"""Wing rib parts for the laser-cut kit (frame convention: see `kit.py`).

Wing ribs start at the spar joint on the fuselage skin and repeat every `RIB_PITCH_M` to the tip. Each rib
has the spar hole sized to the spar tube at its station, a wiring hole inboard of the aileron servo,
lightening holes, and is split at the hinge inside the aileron span. The root rib is a 3 mm doubler with
an anti-rotation pin hole (the R31 rod, at the sourced edge distance: `pin_holes`); when the pin needs one, a pin boss
doubler `WR-PD` / `WL-PD` (an annulus `pin_boss_width_m` wide round the pin hole, doubler stock) is glued to the root
rib's outboard face. The
root rib also carries the R36 wing bolt hole, and the captive-nut plate `NP-R` / `NP-L` is glued to its outboard face
(`wing_retention`).
The tail's are in `tail_parts`.
"""

import copy
import dataclasses
import functools
import logging
import math
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings, PartFamily, TubeStock
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import AILERON_CHORD_FRACTION, AILERON_ETA, AircraftLayout, SurfacePlanform
from src.tools.aero_cad.root_blend import check_root_scale, thickness_scale_at
from src.tools.aero_cad.structure import RIB_PITCH_M, SPAR_CHORD_STATION, STATION_EPS
from src.tools.fabrication.kit import KitPart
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
    lightening_holes,
    notched_profile,
    rect_face,
    split_at,
)
from src.tools.fabrication.surface_holes import (
    LEAD_HOLE_M,
    checked_hole,
    line_lean,
    oblique_hole,
    placed_hole,
)
from src.tools.fabrication.tubes import (
    AREA_EPS_M2,
    FALLBACK_PIN_RODS_M,
    FIT_EPS_M,
    KitUnavailable,
    SparPlan,
    spar_member_at,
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
# 50 % chord, forward if too thin (or, on the root rib, if the R36 wing bolt and its nut plate are in the way); then
# aft of the bolt, still ahead of the aileron hinge (75 %), when the root rib's pin keep-out (Task 7 C1) and the bolt
# fill the forward band (a pin at 35-45 % chord). A rib takes the first that fits, so ribs that fitted keep theirs.
WIRING_CHORD_FRACTIONS: Final[tuple[float, ...]] = (0.50, 0.45, 0.40, 0.35, 0.55, 0.60, 0.65)
WIRING_HOLE_DIAMETER_M: Final[float] = 0.008
ROOT_PIN_BOSS_LABEL: Final[str] = "WR-PD"
ROOT_BOSS_MID_SLABS: Final[float] = 1.5  # the root pin boss slab [y + t, y + 2t] has its mid-plane 1.5 t outboard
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
RIB_ROTATION_DEG: Final[tuple[float, float, float]] = (90.0, 0.0, 0.0)  # local y -> up, local z -> -y
FLAT_ROTATION_DEG: Final[tuple[float, float, float]] = (0.0, 0.0, 0.0)


def spar_depth_at(surface: SurfacePlanform, airfoil: AirfoilShape, settings: FabricationSettings, *,
                  root_doubler_m: Optional[float], root_scale: float = 1.0) -> Callable[[float], float]:
    """Usable tube depth at span station y, measured the way the rib's web check measures it.

    The local "thickness" is the diameter of the largest circle centred on the camber line at the spar
    station (twice its distance to the outline). That is slightly less than the vertical thickness, because
    the surfaces slope, so a tube sized to it always keeps the minimum web around its hole. The spar line leans
    (taper, dihedral), so the depth is also reduced to the tube whose R19 oblique rib hole still fits. At
    `root_doubler_m` (the wing's root station, None for tails) the rib is the thicker root doubler. A blended
    root (`root_scale`, the layout's) scales that thickness by the blend law at y (`root_blend.thickness_scale_at`;
    the section is scaled about its camber line, so the spar line's lean is unchanged). Scaling the base section's
    inscribed-circle ratio approximates the scaled section's own: on sd7037 the law reads +0.004 % at x1.06 and
    +0.009 % at x1.15 (measured, Task 6f review): unconservative, but negligible beside the 0.5 mm stock steps.
    """
    check_root_scale(root_scale)
    centre = bd.Vertex(*camber_point(airfoil, 1.0, SPAR_CHORD_STATION), 0.0)
    ratio = 2.0 * centre.distance_to(airfoil_face(airfoil, 1.0).outer_wire())  # unit chord; scales with chord
    lean = line_lean(surface, airfoil, SPAR_CHORD_STATION)
    t_rib, t_root = settings.sheet_for("rib").thickness_m, settings.sheet_for("doubler").thickness_m

    def local_ratio(y: float) -> float:
        if root_scale == 1.0:
            return ratio
        return ratio * thickness_scale_at(min(abs(y) / surface.semi_span_m, 1.0), root_scale)

    def depth(y: float) -> float:
        on_root = root_doubler_m is not None and abs(y - root_doubler_m) <= FIT_EPS_M
        walk = (t_root if on_root else t_rib) * lean  # R19: the rib hole grows to OD/cos + t tan
        return (usable_depth_m(local_ratio(y) * surface.chord_at(y), settings) - walk) / math.hypot(1.0, lean)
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
    predrilled: Optional[tuple[bd.Face, tuple[Hole, ...]]] = None,
) -> tuple[KitPart, ...]:
    """One notched rib profile (or its fore + aft pieces at the hinge), drilled and lightened. Lightening holes
    also keep MIN_WEB_M from each `keep_out` circle (a part glued to the rib, not drilled). `predrilled`: the unsplit
    profile already drilled with some of `holes` (the pin station search's root doubler, `_pin_free_root`); only the
    rest are cut from it.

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
        parts.append(KitPart(name, family, _drilled(face, own + light, name, predrilled), location))
    return tuple(parts)


def _drilled(face: bd.Face, holes: Sequence[Hole], label: str,
             predrilled: Optional[tuple[bd.Face, tuple[Hole, ...]]]) -> bd.Face:
    """`drill(face, holes)`; from `predrilled` (a face already drilled with some of `holes`), only the rest."""
    if predrilled is None:
        return drill(face, holes, label)
    base, done = predrilled
    return drill(base, tuple(h for h in holes if h not in done), label)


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


def clear_servo_y(stations: Sequence[float], wing: SurfacePlanform, settings: FabricationSettings) -> float:
    """`_servo_bay_y` moved off a rib that would stand in the servo's plate: to the rib's inner side, so that the
    servo's lead needs no hole through that rib, or to its outer side where the aileron starts too close."""
    y, half_plate = _servo_bay_y(stations, wing), SERVO_PLATE_SPAN_M / 2.0
    reach = half_plate + settings.sheet_for("rib").thickness_m / 2.0
    rib = next((station for station in stations if abs(station - y) < reach), None)
    if rib is None:
        return y
    return rib - reach if rib - reach - half_plate >= AILERON_ETA[0] * wing.semi_span_m else rib + reach


def _servo_y(stations: Sequence[float], layout: AircraftLayout, settings: FabricationSettings) -> float:
    """Where the aileron servo sits. A round pod's kits keep it in the middle even with a rib through its plate, as they
    were cut (they are retired with the round pod)."""
    if layout.pod.is_round:
        return _servo_bay_y(stations, layout.wing)
    return clear_servo_y(stations, layout.wing, settings)


def _wing_rib_profile(airfoil: AirfoilShape, chord: float, member: TubeStock, spar: SparPlan,
                      settings: FabricationSettings) -> bd.Face:
    """Rib outline; with the D-box its skin is inset by the sheet thickness ahead of the D-box web (R45)."""
    return _rib_profile(airfoil, chord, spar.dbox_thickness_m, member.od_m, settings)


def _rib_profile(airfoil: AirfoilShape, chord: float, dbox_m: Optional[float], spar_od_m: float,
                 settings: FabricationSettings) -> bd.Face:
    if dbox_m is None:
        return notched_profile(airfoil, chord, settings)
    return notched_profile(airfoil, chord, settings, inset_m=dbox_m, inset_end_x_m=dbox_web_x_m(chord, spar_od_m,
                                                                                                settings))


# Task 13n fix round 1: the pin station search builds the root doubler for every candidate pin. Its spar and wing
# bolt holes do not move with the pin, so they are drilled once per rib (by value: the profile's inputs and the two
# holes) and each candidate cuts only its pin and the holes that move with it (the lead and the lightening holes).
# Exact: the order of the cuts does not change the face (tests/test_pin_free_root.py, and every reference's dump).
# The kit's own root doubler is still cut in one go. Only ever the left side of a `cut`, which leaves it untouched.
PIN_FREE_ROOT_CACHE_SIZE: Final[int] = 256


@functools.lru_cache(maxsize=PIN_FREE_ROOT_CACHE_SIZE)
def _pin_free_root(section: AirfoilShape, chord: float, dbox_m: Optional[float], spar_od_m: float,
                   settings: FabricationSettings, spar_hole: Hole, bolt_hole: Hole, label: str) -> bd.Face:
    """The root doubler's profile drilled with its spar and wing bolt holes only."""
    return drill(_rib_profile(section, chord, dbox_m, spar_od_m, settings), (spar_hole, bolt_hole), label)


PinFree = Callable[[Hole, Hole], bd.Face]  # (spar hole, bolt hole) -> the profile drilled with them


class WingRibRefusal(KitUnavailable):
    """A rib out in the wing with no room for a hole: no pod cures it (`kit_pod` does not grow the pod for it)."""

    grows = None


def _lead_hole(profile: bd.Face, section: AirfoilShape, chord: float, others: Sequence[Hole], label: str) -> Hole:
    """The hole for the aileron servo's lead with its plug on; where a thin rib has no room for that, one for its bare
    wires (`control_servos` says so on the sheet), on any pod: the pod does not change a rib out in the wing. A rib with
    no room even for that is a fault of the wing, which no pod cures."""
    try:
        return placed_hole(profile, section, chord, WIRING_CHORD_FRACTIONS, WIRING_HOLE_DIAMETER_M, others, label)
    except KitUnavailable:
        pass
    try:
        return placed_hole(profile, section, chord, WIRING_CHORD_FRACTIONS, LEAD_HOLE_M, others, label)
    except KitUnavailable as exc:
        raise WingRibRefusal(f"{exc} (a wing rib: no pod cures it)") from exc


def _wing_rib(
    index: int, y: float, servo_y: float, layout: AircraftLayout, airfoil: AirfoilShape,
    spar: SparPlan, settings: FabricationSettings, pin_free: bool = False,
) -> tuple[KitPart, ...]:
    wing = layout.wing
    chord = wing.chord_at(y)
    label, is_root = _label("WR-", index), index == 0
    family: PartFamily = "doubler" if is_root else "rib"
    t = settings.sheet_for(family).thickness_m
    mid = y + t / 2.0 if is_root else y  # slab mid-plane (R8)
    member = spar_member_at(spar, y)
    section = layout.wing_section_at(airfoil, y)  # the blended root's section here; the lines stay on `airfoil`'s
    profile = _wing_rib_profile(section, chord, member, spar, settings)
    holes = [checked_hole(profile, oblique_hole(wing, airfoil, SPAR_CHORD_STATION, y, mid, member.od_m, t, settings), [], label)]

    def pin_free_face(spar_hole: Hole, bolt_hole: Hole) -> bd.Face:
        return _pin_free_root(section, chord, spar.dbox_thickness_m, member.od_m, settings, spar_hole, bolt_hole, label)
    drilled_first: Optional[PinFree] = pin_free_face if is_root and pin_free else None
    keep_out = _root_holes(profile, layout, airfoil, spar, settings, holes, label, drilled_first) if is_root else []
    if y < servo_y:  # aileron servo leads run inboard from the servo bay, clear of the nut plate
        holes.append(_lead_hole(profile, section, chord, [*holes, *keep_out], label))
    hinge = AILERON_HINGE_FRACTION * chord if _in_span(y / wing.semi_span_m, AILERON_ETA) else None
    location = _rib_location(wing.x_le_root_m, y, wing.z_at(y), t, is_root)
    done = (holes[0], holes[2]) if drilled_first is not None and hinge is None else None  # spar, bolt: `_root_holes`
    predrilled = None if done is None or drilled_first is None else (drilled_first(*done), done)
    pieces = _rib_pieces(label, family, profile, chord, holes, hinge, section, location, keep_out, predrilled)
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
                settings: FabricationSettings, holes: list[Hole], label: str,
                pin_free: Optional[PinFree] = None) -> list[Hole]:
    """Adds the root doubler's anti-rotation pin hole (R31) and wing bolt hole (R36) to `holes`, each with its web
    checked, then a first check of the pin hole on the doubler drilled with its spar and bolt holes (the finished part
    is checked again, `_check_finished_root`); returns what the wiring and lightening holes keep clear of: the nut
    plate's footprint and the pin's and the bolt's keep-out circles (C1/K-45, `edge_keep_out`)."""
    t = settings.sheet_for("doubler").thickness_m
    pin_hole_m(spar.pin.rod_m, settings)  # the pin rod must be in stock
    pin = checked_hole(profile, _root_hole(layout, airfoil, spar, settings, spar.pin.chord_fraction, spar.pin.rod_m),
                   holes, label)
    holes.append(pin)
    bolt = checked_hole(profile, _root_bolt_hole(layout, airfoil, spar, settings), holes, label)
    holes.append(bolt)
    drilled = drill(profile, holes, label) if pin_free is None else drill(pin_free(holes[0], bolt), (pin,), label)
    check_pin_hole(label, pin, drilled, spar.pin.load_n, pin_stack_thickness_m(t, spar.pin.root_boss), settings)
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
    profile = _wing_rib_profile(layout.wing_section_at(airfoil, y), layout.wing.chord_at(y), member, spar, settings)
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
        edge = edge_distance_m(pin, _root_rib(layout, airfoil, spar, settings, pin_free=True).outline)
        _root_pin_boss(layout, airfoil, spar, settings)
        _nut_plate(layout, airfoil, spar, settings)
    except KitUnavailable as exc:
        return edge / pin.diameter_m, str(exc)
    return edge / pin.diameter_m, None


def _root_rib(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings,
              pin_free: bool = False) -> KitPart:
    """The root doubler `WR-01` exactly as `wing_ribs` cuts it (its finished checks run as it is built); `pin_free`:
    from its spar and bolt holes drilled once per rib (`_pin_free_root`: the pin station search)."""
    stations = wing_rib_stations(spar, layout.wing.semi_span_m)
    return _wing_rib(0, stations[0], _servo_y(stations, layout, settings), layout, airfoil, spar, settings,
                     pin_free)[0]


def root_doubler(layout: AircraftLayout, spar: SparPlan, airfoil: AirfoilShape,
                 settings: FabricationSettings) -> KitPart:
    """The root doubler `WR-01` as `wing_ribs` cuts it, its hole checks run (K-36, ruling L-7: part of the chain each
    wing root is tried through); raises `KitUnavailable` when a hole breaks out or fails its edge distance."""
    return _root_rib(layout, airfoil, spar, settings)


def pin_hole_m(rod_m: float, settings: FabricationSettings) -> float:
    """Nominal hole for the anti-rotation pin rod, which must be in stock (or the fallback pin rod, Task 11c)."""
    if not any(abs(r - rod_m) <= FIT_EPS_M for r in (*settings.rods_m, *FALLBACK_PIN_RODS_M)):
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
    if circle_face(ring).cut(_fit_profile(layout.wing_section_at(airfoil, y), wing.chord_at(y), settings)).area \
            > AREA_EPS_M2:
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
    if outline.cut(_fit_profile(layout.wing_section_at(airfoil, y), wing.chord_at(y), settings)).area > AREA_EPS_M2:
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


def _wing_ribs(
    layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
) -> tuple[KitPart, ...]:
    """Right-panel ribs `WR-01…` (+ aileron pieces `WR-kA`, servo plate `WR-SV`, pin boss `WR-PD` when needed),
    then the left panel `WL-…`, then the R36 captive-nut plates `NP-R`, `NP-L`."""
    stations = wing_rib_stations(spar, layout.wing.semi_span_m)
    servo_y = _servo_y(stations, layout, settings)
    right = [p for i, y in enumerate(stations) for p in _wing_rib(i, y, servo_y, layout, airfoil, spar, settings)]
    right.append(_servo_plate(layout.wing, servo_y))
    right.extend(_root_pin_boss(layout, airfoil, spar, settings))
    nut = _nut_plate(layout, airfoil, spar, settings)
    nuts = (nut, _mirrored(nut, NUT_PLATE_LABELS[1], NUT_PLATE_LABELS[-1], settings))
    return tuple(right) + tuple(_mirrored(p, "WR-", "WL-", settings) for p in right) + nuts


# Task 13n: the tail-boom tube choice builds a kit per stock tube on layouts that differ only in `tail_booms`
# (`boom_choice.on_tube`), and every one of them cut the same wing ribs. In this module the layout is read only
# through `layout.wing`, `layout.pod`, `layout.airfoil` and `layout.wing_section_at` (the wing and the root thickness
# scale); `layout` is passed to no other module. So the ribs are reused on the layout with its tail booms blanked,
# with the airfoil, the spar plan and the settings (all frozen and hashed by value). Each caller gets a deep copy.
# The key leaves out this module's constants and the internals a test may patch (`_wing_rib`, the rib outline's): a
# patch after a cached build would read the stale ribs, so conftest clears the memo before and after each test.
WING_RIB_CACHE_SIZE: Final[int] = 64
_wing_ribs_of = functools.lru_cache(maxsize=WING_RIB_CACHE_SIZE)(_wing_ribs)


def wing_ribs(
    layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
) -> tuple[KitPart, ...]:
    """`_wing_ribs`, reused across tail-boom tubes and passes (WING_RIB_CACHE_SIZE); a copy of its own."""
    return copy.deepcopy(_wing_ribs_of(dataclasses.replace(layout, tail_booms=()), airfoil, spar, settings))


wing_ribs.__wrapped__ = _wing_ribs  # type: ignore[attr-defined]  # the uncached ribs (tests)


def clear_wing_rib_cache() -> None:
    """Empty the wing-rib memos (conftest, before and after each test)."""
    _wing_ribs_of.cache_clear()
    _pin_free_root.cache_clear()
    _fit_profile.cache_clear()


def pin_free_root_cache_info() -> "functools._CacheInfo":
    return _pin_free_root.cache_info()


def wing_rib_cache_info() -> "functools._CacheInfo":
    return _wing_ribs_of.cache_info()
