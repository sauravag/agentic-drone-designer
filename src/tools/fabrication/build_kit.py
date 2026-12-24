"""Assemble the laser-cut airframe kit: every ply part, stock tube, linear strip and covering (frame: see `kit.py`).

Tubes (`TubePart.start_m` + `length_m` along the unit `axis`):
- `SP-R1…`, `SP-L1…` spar members, one per `SparPlan` segment. The root member `SP-x1` runs from the centreline
  (inside its socket) to the first step; each inner member reaches min_insertion_diameters x its own OD inboard
  of its outer member's actual end (R18 bonded overlap; that end may be trimmed inboard of the step, see below).
- `SP-x<k>-I<j>` bonded flush inserts (wing root capacity addendum, Task 6d), role `spar_insert`, on member k's line
  from that member's own cut root end (the centreline for the root, through the socket; an outer member's R18 overlap
  start past the rib-trimmed inner end) to the insert's planned outboard end. An insert that would reach the next
  member's (trimmed) overlap is refused, never cut into a shared bore.
- An EPP root sleeve (`SparSegment.sleeved`, user decision 2026-12-17): `SP-x1` is the sleeve (role `spar_sleeve`),
  centreline to its end; `SP-x2` is the continuous next member, one piece from the centreline to its own end with no
  R18 overlap (it is the sleeve's first insert, so it is not cut again as one).
- `SK-R`, `SK-L` socket tubes on each wing's spar axis from the centreline to the skin joint (R14). They, and the
  spar roots inside them, meet the other side's pair in a mitre at the centreline (`MITRE_LABELS`).
- R36 wing retention (`Kit.wing_bolt`): one M5 bolt per side from the wing-box plate's inner face into the nut
  captive in `NP-R` / `NP-L`; the bolt is hardware (glue and hardware allowance), the nut plates are kit parts.
- `PN-R`, `PN-L` anti-rotation pins (`SparPlan.pin`: 4 mm, or larger per R31) on the 70 % chord line, from the
  wing-box plate's inner face to PIN_REACH_M outboard of the root doubler (R18).
- `TB-1`, `LB-R`, `LB-L` booms as `boom_parts` places them.
- One spar per tail panel, in the panel's own frame (`wing_parts.panel_point`): `TS-HR`, `TS-HL` horizontal-tail
  spars from the tail root (boom or fuselage skin, R20), `TS-V` fin spar from the fin start (top of `TM-1`, or the
  skin), `TS-VR`, `TS-VL` V-tail spars butting the root block `VR-1`'s faces, along each panel's dihedral; each the
  surface's strength-sized stock, stiffer where its gated flutter needs it (R35, `tail_spar_tubes`), out to the tip
  or to where the tail's depth stops admitting it, short of the first rib too thin for its hole (the tail ribs' own
  rule). A tube's end faces are square to its
  axis, which leans (taper), so a tail spar starts just far enough off its root surface for its rim to clear it.
Linear stock (balsa, `stringer_density_kg_m3`): `ST-1…` stringers in the former notches from the first former
after the firewall to the aft face of the last former; `LE-…` / `TE-…` strips per wing panel and tail panel.
Covering: film over both faces of the wing and of each tail surface outside the fuselage, boom or root block
(`film_<surface name>`, 2 x exposed planform), fuselage cover over the pod's lateral area.
Belly windows (`belly_window`, `Kit.windows`): under each payload that looks out of the pod, its tray `P-<name>` is the
window frame, a zero-mass view column below it joins the kit's components (so the lower half-formers are notched for
it, and an EPP belly pad cut), the fuselage cover's area loses the window, the stringers crossing it are split
(`ST-na`, `ST-nb`), and the build sheet gets a note.
Hatches (`hatch`, `Kit.hatches`): a flat pod's top opens over the battery and the wing bolts by the same means.
Boom-end pusher: the motor mount `MP-B` + `MC-B` replaces the nose `MP-C`, the tail boom check carries the motor's
weight at n_limit g at the boom end (`BoomTipMass`), and the build sheet notes the motor wiring along the boom.
Structural checks (R24-R35): the spar is sized against bending and torsion (`kit_spar_torsion`) and its pin for the
root torque, the tail boom is checked and the tail spars sized for each panel's load (R35), the plates get socket
bosses when bearing or the downward web load needs them (and pin bosses when the pin needs them), and the centreline
mitre gets its overwrap (`Kit.overwrap`), which must fit between the plates' (or bosses') inner faces. Part and tube
labels are unique. The side plates' tabs are checked and reported (`side_plate_tabs`: `Kit.side_plates` and the first
build note), not cured: a kit that fails is not ready to build, but no part changes. In a flat pod the wing box is
chosen to pass them (`flat_wing_box`: more sheets, `Kit.tabs`), or the kit is refused or not ready. The kit records the
built airframe's gust and flutter checks (`Kit.structure`, Task 10): a flutter shortfall is reported there for the
critic, never a refusal.
"""

import dataclasses
import functools
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Final, Mapping, Optional, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.requirements import LAYOUT_LABELS
from src.schemas.state import SizingOutput
from src.schemas.structure import StructureChecks
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import (
    TAIL_AIRFOIL_NAME,
    AircraftLayout,
    PlacedTailSurface,
    SurfacePlanform,
)
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication import belly_backing, epp_kit
from src.tools.fabrication.belly_window import (
    belly_windows,
    cover_with_windows,
    crossing_stringers,
    split_stringers,
    view_columns,
    window_note,
)
from src.tools.fabrication.boom_parts import lift_boom_keep_out, tail_root_blocks
from src.tools.fabrication.fittings import (
    CRUISE_MOTOR_NAME,
    boom_parts,
    component_plates,
    cruise_motor_plate,
    join_notes,
    split_to_bed,
)
from src.tools.fabrication.flat_box import WingBox, stopped_at_the_box
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report
from src.tools.fabrication.formers import STRINGER_COUNT, inner_section, seating_faces, stringer_points
from src.tools.fabrication.fuselage_parts import former_stations, fuselage_parts, socket_axis_m, wing_box_mount
from src.tools.fabrication.hatch import (cover_cuts, hatch_columns, hatch_notes, hatch_parts, hatches,
                                         stringer_cuts)
from src.tools.fabrication.kit import (
    BOOM_MOTOR_WIRING_NOTE,
    TAIL_CONE_SLOT_NOTE,
    CoverSurface,
    Kit,
    KitPart,
    KitUnavailable,
    LinearKind,
    LinearStock,
    TubePart,
    TubeRole,
    Vec3,
    WingBolt,
    part_solid,
    tube_solid,
)
from src.tools.fabrication.spar_inserts import (CutLengths, insert_host_label, insert_label, insert_notes,
                                                spar_member_label)
from src.tools.fabrication.rib_outline import camber_point
from src.tools.fabrication.landing_checks import with_landing
from src.tools.fabrication.side_plate_geometry import check_side_plates
from src.tools.fabrication.side_plate_tabs import report_note
from src.tools.fabrication.skin import pod_skin
from src.tools.fabrication.slider_mounts import with_mounts
from src.tools.fabrication.structure_checks import flutter_altitude_m, structure_checks, tail_members_from_tubes
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_check
from src.tools.fabrication.tail_spars import tail_flutter_tried, tail_spar_tubes
from src.tools.fabrication.tubes import (
    FIT_EPS_M,
    ROOT_SPAN_M,
    SparPlan,
    SparSegment,
    boom_tube,
    plate_loads,
)
from src.tools.fabrication.wing_parts import (
    has_root_block,
    panel_planform,
    panel_point,
    panel_start_m,
    tail_panels,
    tail_ribs,
    TailSpars,
    first_rib_without_hole,
    tail_spar_depth_end_m,
    clear_rib_stations,
    fin_mounts,
    panel_rib_stations,
    wing_rib_stations,
    spar_member_at,
    wing_ribs,
)
from src.tools.fabrication.wing_retention import (
    BOLT_THREAD_MARGIN_M,
    bolt_length_m,
)
from src.tools.fabrication.wing_stiffness import (
    dbox_material_m2,
    dbox_web_x_m,
)
from src.tools.fabrication.spar_choice import (
    wing_box_overwrap,
    wing_spar_choice,
)
from src.tools.sizing.layouts import layout_spec
from src.tools.structures.foam_impact import belly_pad_cap_m
from src.units import MM_PER_M

MAX_DOD_GROUP: Final[int] = 2
KIT_GROUPS_REFUSAL: Final[str] = "laser-cut construction covers Group 1–2 designs only"
# (tail, propeller, booms) LayoutSpec combinations the kit has parts and checks for; any other is refused whole
BUILT_LAYOUT_PARTS: Final[frozenset[tuple[str, str, str]]] = frozenset({("conventional", "tractor_nose", "centre"),
                                                                       ("v", "pusher_boom_end", "centre")})
BOOM_END_PROPELLER: Final[str] = "pusher_boom_end"  # LayoutSpec.propeller of a motor at the tail boom's end
CLASH_VOLUME_M3: Final[float] = 1e-12  # solids sharing more than this volume intersect
PIN_REACH_M: Final[float] = 0.020  # R18: pin end this far outboard of the root doubler
MITRE_LABELS: Final[tuple[str, ...]] = ("SK-R", "SK-L", "SP-R1", "SP-L1")
# Tubes that may start on the centreline: each wing's spar root, its inserts, a sleeve's continuous tube and the socket.
CENTRELINE_ROLES: Final[frozenset[str]] = frozenset({"spar", "spar_insert", "spar_sleeve", "socket"})
INSERT_LABEL: Final[re.Pattern[str]] = re.compile(r"^SP-([LR])(\d+)-I(\d+)$")  # `spar_inserts.insert_label`
SIDES: Final[tuple[tuple[float, str], ...]] = ((1.0, "R"), (-1.0, "L"))
LE_FRACTION: Final[float] = 0.0
TE_FRACTION: Final[float] = 1.0

Line = Callable[[float], Vec3]  # a straight 3D line by its span (or fin height) parameter


# ------------------------------------------------------------------------------------------- lines ---
def _wing_line(layout: AircraftLayout, side: float, fraction: float) -> Line:
    """Wing line at `fraction` chord on the camber line, by span station y (straight: chord and z are linear)."""
    def point(y: float) -> Vec3:
        x, z = socket_axis_m(layout, y, fraction)
        return x, side * y, z
    return point


def _surface_line(surface: SurfacePlanform, airfoil: AirfoilShape, side: float, fraction: float) -> Line:
    """Line at `fraction` chord on the camber line of a mirrored surface (the wing) by span station y."""
    def point(s: float) -> Vec3:
        dx, dz = camber_point(airfoil, surface.chord_at(s), fraction)
        return surface.x_le_root_m + dx, side * s, surface.z_at(s) + dz
    return point


def _tube_on(label: str, role: TubeRole, tube: TubeStock, line: Line, s0: float, s1: float,
             extend_m: float = 0.0) -> TubePart:
    """Tube along `line` from s0 to s1, reaching `extend_m` further back past s0."""
    a, b = line(s0), line(s1)
    length = math.dist(a, b)
    axis = ((b[0] - a[0]) / length, (b[1] - a[1]) / length, (b[2] - a[2]) / length)
    start = (a[0] - extend_m * axis[0], a[1] - extend_m * axis[1], a[2] - extend_m * axis[2])
    return TubePart(label, role, tube, length + extend_m, start, axis)


def _rim_clearance(line: Line, s0: float, s1: float, radius_m: float) -> float:
    """Parameter offset that keeps a square-cut tube end off the plane s = s0: the end disk leans with the axis."""
    along = abs(s1 - s0) / math.dist(line(s0), line(s1))  # axis component along the parameter direction
    return radius_m * math.sqrt(max(1.0 - along**2, 0.0))


# ------------------------------------------------------------------------------------------- tubes ---
def _member_end(line: Line, spar: SparPlan, k: int, settings: FabricationSettings) -> float:
    """Span station where member k ends: its step (or the tip), pulled inboard so its square-cut rim stays clear
    of the first rib outboard of the step, whose hole is cut for the next, smaller member."""
    seg = spar.segments[k]
    half_t = settings.sheet_for("rib").thickness_m / 2.0
    face = next((y - half_t for y in wing_rib_stations(spar, spar.segments[-1].y_end_m)
                 if y > seg.y_end_m + FIT_EPS_M), None)
    if face is None:  # the tip member, or no rib outboard of this step
        return seg.y_end_m
    rim = _rim_clearance(line, seg.y_start_m, seg.y_end_m, seg.tube.od_m / 2.0)
    return min(seg.y_end_m, face - rim)


def _member_tube(name: str, k: int, spar: SparPlan, line: Line, ends: Sequence[float],
                 settings: FabricationSettings) -> TubePart:
    """Member k as cut: the root from the centreline (a sleeve's as `spar_sleeve`); the continuous member through a
    sleeve from the centreline too, with no overlap; any other member with its R18 overlap past the inner member's
    actual (possibly trimmed) end."""
    seg, label = spar.segments[k], spar_member_label(name, k)
    if k == 0:
        return _tube_on(label, "spar_sleeve" if seg.sleeved else "spar", seg.tube, line, ROOT_SPAN_M, ends[0])
    inboard = spar.segments[k - 1]
    if inboard.sleeved:  # it is the sleeve's first insert: one piece from where that insert starts
        return _tube_on(label, "spar", seg.tube, line, inboard.inserts[0].y_start_m, ends[k])
    overlap = settings.min_insertion_diameters * seg.tube.od_m
    return _tube_on(label, "spar", seg.tube, line, ends[k - 1], ends[k], overlap)


def _along_m(tube: TubePart, point: Vec3) -> float:
    """Distance along `tube`'s axis from its start to `point`'s projection."""
    return sum((p - s0) * a for p, s0, a in zip(point, tube.start_m, tube.axis))


def _insert_tube(name: str, k: int, j: int, spar: SparPlan, line: Line, members: Sequence[TubePart]) -> TubePart:
    """Insert j of member k from its host member's cut root end to its planned outboard end; refused when that end
    reaches the next member's cut overlap (the rib trim can move it inboard of the plan's rule 7 limit)."""
    host, insert = members[k], spar.segments[k].inserts[j]
    label = insert_label(name, k, j)
    tube = TubePart(label, "spar_insert", insert.tube, _along_m(host, line(insert.y_end_m)), host.start_m, host.axis)
    nxt = members[k + 1] if k + 1 < len(members) and not spar.segments[k].sleeved else None
    if nxt is not None and tube.length_m > _along_m(host, nxt.start_m) + FIT_EPS_M:
        reach_mm = (tube.length_m - _along_m(host, nxt.start_m)) * MM_PER_M
        raise KitUnavailable(f"spar insert {label} reaches into {nxt.label}'s overlap by {reach_mm:.1f} mm "
                             f"(the rib at the step trims {host.label})")
    return tube


def _insert_tubes(name: str, spar: SparPlan, line: Line, members: Sequence[TubePart]) -> list[TubePart]:
    """Every bonded insert (`_insert_tube`); a sleeve's first insert is the continuous member, cut as that member
    (`_member_tube`)."""
    return [_insert_tube(name, k, j, spar, line, members)
            for k, seg in enumerate(spar.segments) for j in range(len(seg.inserts)) if not (seg.sleeved and j == 0)]


def spar_tubes(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> list[TubePart]:
    """Each side's spar members, then their bonded inserts (module docstring)."""
    tubes: list[TubePart] = []
    for side, name in SIDES:
        line = _wing_line(layout, side, SPAR_CHORD_STATION)
        ends = [_member_end(line, spar, k, settings) for k in range(len(spar.segments))]
        members = [_member_tube(name, k, spar, line, ends, settings) for k in range(len(spar.segments))]
        tubes += [*members, *_insert_tubes(name, spar, line, members)]
    return tubes


def insert_cut_lengths(spar: SparPlan, tubes: Sequence[TubePart]) -> CutLengths:
    """Each insert's cut length by (member, insert) index (the right side's; the left is its mirror); a sleeve's
    first is the sleeve itself. The build sheet quotes these (`spar_inserts.insert_notes`)."""
    by_label = {t.label: t for t in tubes}
    name = SIDES[0][1]

    def label(k: int, j: int) -> str:
        return spar_member_label(name, k) if spar.segments[k].sleeved and j == 0 else insert_label(name, k, j)

    return {(k, j): by_label[label(k, j)].length_m for k, seg in enumerate(spar.segments)
            for j in range(len(seg.inserts))}


def _meet_in_mitre(a: TubePart, b: TubePart) -> bool:
    """Two wing tubes from opposite sides that both start on the centreline (R14)."""
    on_line = all(t.role in CENTRELINE_ROLES and abs(t.start_m[1]) <= FIT_EPS_M for t in (a, b))
    return on_line and a.axis[1] * b.axis[1] < 0.0


def _insert_host(label: str, spar: SparPlan) -> Optional[str]:
    """The kit part an insert label sits in (`spar_inserts.insert_host_label`); None for any other label."""
    match = INSERT_LABEL.match(label)
    if match is None:
        return None
    side, k, j = match.group(1), int(match.group(2)) - 1, int(match.group(3)) - 1
    return insert_host_label(side, k, j, spar.segments[k].sleeved)


def clash_exempt(a: TubePart, b: TubePart, spar: SparPlan) -> bool:
    """Tube pairs that share volume by design, which a clash check skips: the two sides' centreline tubes meeting in
    the R14 mitre (sockets, spar roots, root inserts, continuous tubes), and an insert against the part it sits in.
    Same-side pairs (socket over root, sleeve over its continuous tube) are flush and never exempt, so an oversize
    is a clash."""
    return _meet_in_mitre(a, b) or _insert_host(a.label, spar) == b.label or _insert_host(b.label, spar) == a.label


def socket_end_m(layout: AircraftLayout, spar: SparPlan) -> float:
    """Span station where each socket tube ends: its square-cut rim just reaches the skin joint plane, so it stays
    out of the root doubler (the spar axis leans with taper and dihedral)."""
    line = _wing_line(layout, 1.0, SPAR_CHORD_STATION)
    return spar.joint_y_m - _rim_clearance(line, 0.0, spar.joint_y_m, spar.socket.od_m / 2.0)


def _socket_and_pins(layout: AircraftLayout, spar: SparPlan, fuselage: Sequence[KitPart],
                     settings: FabricationSettings) -> list[TubePart]:
    plate = next(p for p in fuselage if p.label == "WM-R")
    inner = plate.location.position.Y - settings.sheet_for("plate").thickness_m  # WM-R extrudes toward -y
    outer = spar.joint_y_m + settings.sheet_for("doubler").thickness_m + PIN_REACH_M
    pin = TubeStock(od_m=spar.pin.rod_m, id_m=0.0)  # R31: the rod the root torque needs
    end = socket_end_m(layout, spar)
    sockets = [_tube_on(f"SK-{name}", "socket", spar.socket, _wing_line(layout, side, SPAR_CHORD_STATION),
                        0.0, end) for side, name in SIDES]
    pins = [_tube_on(f"PN-{name}", "pin", pin, _wing_line(layout, side, spar.pin.chord_fraction), inner,
                    outer)
            for side, name in SIDES]
    return sockets + pins


def _tail_spar(label: str, surface: SurfacePlanform, line: Line, root: float, below_m: float, tube: TubeStock,
               airfoil: AirfoilShape, settings: FabricationSettings) -> TubePart:
    """From just off the root surface (rim clear) out to the tip or where the depth stops admitting the tube, and
    short of the first rib without a hole (rim clear of its inner face, `below_m` inboard of its station)."""
    radius = tube.od_m / 2.0
    end = tail_spar_depth_end_m(surface, root, tube, airfoil, settings)
    blocked = first_rib_without_hole(surface, root, airfoil, tube, settings)
    if blocked is not None:
        end = min(end, blocked - below_m - _rim_clearance(line, root, end, radius))
    return _tube_on(label, "tail_spar", tube, line, root + _rim_clearance(line, root, end, radius), end)


def _tail_line(surface: PlacedTailSurface, airfoil: AirfoilShape, side: float, fraction: float) -> Line:
    """Line at `fraction` chord on the camber line of one tail panel, by its panel station (`panel_point`)."""
    plan = panel_planform(surface)

    def point(s: float) -> Vec3:
        dx, dw = camber_point(airfoil, plan.chord_at(s), fraction)
        return panel_point(surface, side, s, plan.x_le_root_m + dx, dw)
    return point


def _tail_spars(layout: AircraftLayout, airfoil: AirfoilShape, tails: TailSpars,
                settings: FabricationSettings) -> list[TubePart]:
    """`TS-<panel>` per tail panel from its root station (`_tail_spar`); the first rib without a hole has its inner
    face half a rib sheet inboard of its station on a mirrored panel (ribs centred on it), at it on a fin (ribs
    extrude up)."""
    t_rib = settings.sheet_for("rib").thickness_m
    spars: list[TubePart] = []
    for surface in layout.tail_surfaces:
        plan, start = panel_planform(surface), panel_start_m(layout, surface, settings)
        below = t_rib / 2.0 if plan.is_symmetric else 0.0
        spars += [_tail_spar(f"TS-{name}", plan, _tail_line(surface, airfoil, side, SPAR_CHORD_STATION), start,
                             below, tails[surface.name], airfoil, settings) for side, name in tail_panels(surface)]
    return spars


def _epp_tail_members(label: str, line: Line, root: float, members: Sequence[SparSegment],
                      settings: FabricationSettings) -> list[TubePart]:
    """One EPP tail panel's spar members as sizing booked them (`epp_kit.epp_tail_spars`, stations from the panel's
    root line), from just off its root surface (rim clear) to the tip: `TS-<panel>`, then each next member
    `TS-<panel><k>` reaching its R18 overlap into the member inboard."""
    reaching = [m for m in members if m.y_end_m > root + FIT_EPS_M]
    first = reaching[0]
    start = root + _rim_clearance(line, root, first.y_end_m, first.tube.od_m / 2.0)
    tubes = [_tube_on(label, "tail_spar", first.tube, line, start, first.y_end_m)]
    tubes += [_tube_on(f"{label}{k + 1}", "tail_spar", m.tube, line, m.y_start_m, m.y_end_m,
                       settings.min_insertion_diameters * m.tube.od_m) for k, m in enumerate(reaching) if k > 0]
    return tubes


def _epp_tail_spars(layout: AircraftLayout, airfoil: AirfoilShape, members: Mapping[str, Sequence[SparSegment]],
                    settings: FabricationSettings) -> list[TubePart]:
    """`TS-<panel>…` per EPP tail panel (`_epp_tail_members`): no ribs, so nothing stops a member short of its end."""
    return [tube for surface in layout.tail_surfaces for side, name in tail_panels(surface)
            for tube in _epp_tail_members(f"TS-{name}", _tail_line(surface, airfoil, side, SPAR_CHORD_STATION),
                                          panel_start_m(layout, surface, settings), members[surface.name], settings)]


# ------------------------------------------------------------------------------------------ linear ---
def _strip(label: str, kind: LinearKind, section_m2: float, line: Line, s0: float, s1: float,
           settings: FabricationSettings) -> LinearStock:
    a, b = line(s0), line(s1)
    return LinearStock(label, kind, section_m2, settings.stringer_density_kg_m3, math.dist(a, b), a, b)


def _stringer_line(layout: AircraftLayout, settings: FabricationSettings, index: int) -> Line:
    """Centre of the notch of stringer `index` (`stringer_points` inside the cover), by station x."""
    def point(x: float) -> Vec3:
        y, z, _ = stringer_points(inner_section(layout, settings, x), settings.stringer_side_m)[index]
        return x, y, z
    return point


def _bends(knots: Sequence[Vec3]) -> list[Vec3]:
    """The ends of a line through `knots` (fore to aft) and the knots it turns at."""
    kept = [knots[0]]
    for before, knot, after in zip(knots, knots[1:], knots[2:]):
        share = (knot[0] - before[0]) / (after[0] - before[0])
        straight = [a + share * (b - a) for a, b in zip(before, after)]
        if math.dist(straight, knot) > FIT_EPS_M:
            kept.append(knot)
    return [*kept, knots[-1]]


def _flat_stringers(layout: AircraftLayout, stations: Sequence[float], settings: FabricationSettings,
                    has_backing: bool) -> list[LinearStock]:
    """A flat pod's stringers: each runs from notch to notch, in straight pieces (`ST-<k>.<n>` when there are several)
    that meet where it turns, at the formers and at the ends of the full section: one straight strip from a former on
    the nose taper would cut through the formers behind it, and one into the tail cone through the last tray. (A foam
    aircraft's lower ones end at the backing of its belly there, `has_backing`.)"""
    side = settings.stringer_side_m
    faces = [face for x in stations[1:] for face in seating_faces(layout, settings, x)]
    faces += [(x, inner_section(layout, settings, x)) for x in layout.pod.constant_section_m
              if faces[0][0] < x < faces[-1][0] and not has_backing]
    seats = [(x, stringer_points(section, side)) for x, section in sorted(faces, key=lambda face: face[0])]
    strips: list[LinearStock] = []
    for k in range(STRINGER_COUNT):
        bends = _bends([(x, *points[k][:2]) for x, points in seats])
        pieces = list(zip(bends, bends[1:]))
        labels = [f"ST-{k + 1}"] if len(pieces) == 1 else [f"ST-{k + 1}.{n}" for n in range(1, len(pieces) + 1)]
        strips += [LinearStock(label, "stringer", side**2, settings.stringer_density_kg_m3, math.dist(a, b), a, b)
                   for label, (a, b) in zip(labels, pieces)]
    return strips


def _stringers(layout: AircraftLayout, stations: Sequence[float], settings: FabricationSettings,
               has_backing: bool = False) -> list[LinearStock]:
    """In the former notches, from the first former after the firewall to the last former's aft face."""
    if not layout.pod.is_round:
        return _flat_stringers(layout, stations, settings, has_backing)
    x0, x1 = stations[1], stations[-1] + settings.sheet_for("former").thickness_m
    return [_strip(f"ST-{k + 1}", "stringer", settings.stringer_side_m**2, _stringer_line(layout, settings, k), x0, x1,
                   settings) for k in range(STRINGER_COUNT)]


def _edge_strips(layout: AircraftLayout, spar: SparPlan, airfoil: AirfoilShape, tail: AirfoilShape,
                 settings: FabricationSettings) -> list[LinearStock]:
    """LE and TE strips per wing panel and tail panel, root rib to tip."""
    edges = (("le", LE_FRACTION, settings.le_side_m**2),
             ("te", TE_FRACTION, settings.te_height_m * settings.te_chord_m))
    strips: list[LinearStock] = []
    for kind, fraction, section in edges:
        strips += [_strip(f"{kind.upper()}-W{name}", kind, section, _surface_line(layout.wing, airfoil, side, fraction),
                          spar.joint_y_m, layout.wing.semi_span_m, settings) for side, name in SIDES]
        for surface in layout.tail_surfaces:
            start = panel_start_m(layout, surface, settings)
            strips += [_strip(f"{kind.upper()}-{name}", kind, section, _tail_line(surface, tail, side, fraction),
                              start, surface.planform.semi_span_m, settings) for side, name in tail_panels(surface)]
    return strips


# ---------------------------------------------------------------------------------------- covering ---
def _planform_face(surface: SurfacePlanform, side: float, start_m: float, fore: float = LE_FRACTION,
                   aft: float = TE_FRACTION) -> bd.Face:
    """One wing panel's exposed planform between the chord fractions `fore` and `aft`, from span station `start_m`
    to the tip, in its dihedral plane."""
    def at(s: float, fraction: float) -> Vec3:
        return surface.x_le_root_m + fraction * surface.chord_at(s), side * s, surface.z_at(s)
    span = surface.semi_span_m
    corners = [at(start_m, fore), at(start_m, aft), at(span, aft), at(span, fore)]
    return bd.Face(bd.Wire.make_polygon(corners, close=True))


def _panel_face(surface: PlacedTailSurface, side: float, start_m: float) -> bd.Face:
    """One tail panel's exposed planform from `start_m` (its panel station) to the tip, in the panel's plane."""
    plan = surface.planform

    def at(s: float, fraction: float) -> Vec3:
        return panel_point(surface, side, s, plan.x_le_root_m + fraction * plan.chord_at(s), 0.0)
    span = plan.semi_span_m
    corners = [at(start_m, LE_FRACTION), at(start_m, TE_FRACTION), at(span, TE_FRACTION), at(span, LE_FRACTION)]
    return bd.Face(bd.Wire.make_polygon(corners, close=True))


def _film(label: str, faces: bd.Compound) -> CoverSurface:
    """Film over both faces of an exposed planform (M3: none inside the fuselage or over the boom)."""
    return CoverSurface(label, "film", faces, 2.0 * faces.area)  # film on both faces


def _tail_film(layout: AircraftLayout, surface: PlacedTailSurface, settings: FabricationSettings) -> CoverSurface:
    start = panel_start_m(layout, surface, settings)
    faces = bd.Compound([_panel_face(surface, side, start) for side, _ in tail_panels(surface)])
    return _film(f"film_{surface.name}", faces)


def _fuselage_cover(layout: AircraftLayout) -> CoverSurface:
    """The pod's skin (`skin.pod_skin`, lateral area only)."""
    shell = pod_skin(layout.pod)
    return CoverSurface("fuselage_cover", "fuselage", shell, shell.area)


def _dbox(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
          ) -> CoverSurface:
    """The leading-edge D-box (R45): the planform strip from the leading edge back to the web, on both panels."""
    wing, root = layout.wing, spar.joint_y_m
    chord = wing.chord_at(root)
    web_fraction = dbox_web_x_m(chord, spar_member_at(spar, root).od_m, settings) / chord
    faces = bd.Compound([_planform_face(wing, side, root, LE_FRACTION, web_fraction) for side in (1.0, -1.0)])
    area_m2 = dbox_material_m2(spar, airfoil, wing.semi_span_m, wing.chord_at, settings,
                               section_of=functools.partial(layout.wing_section_at, airfoil))
    return CoverSurface("dbox_wing", "dbox", faces, area_m2)


def _covering(layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan, settings: FabricationSettings
              ) -> tuple[CoverSurface, ...]:
    """Film over the exposed wing (from the skin joint) and each tail surface (from its panels' root station: the
    tail root, R20, the fin start, or the V-tail root block), the fuselage cover, and the balsa D-box when the spar
    has one."""
    wing = bd.Compound([_planform_face(layout.wing, side, spar.joint_y_m) for side in (1.0, -1.0)])
    covering = (_film("film_wing", wing), *(_tail_film(layout, t, settings) for t in layout.tail_surfaces),
                _fuselage_cover(layout))
    return (*covering, _dbox(layout, airfoil, spar, settings)) if spar.dbox else covering


# ----------------------------------------------------------------------------------- surfaces ---
@dataclass(frozen=True)
class KitSurfaces:
    """The lifting surfaces' structure: their ply parts, each tail surface's root spar tube (the V-tail root block's
    holes), the tail spar tubes, the LE/TE strips and the covering."""

    parts: tuple[KitPart, ...]
    tail_roots: TailSpars
    tail_tubes: tuple[TubePart, ...]
    edges: tuple[LinearStock, ...]
    covering: tuple[CoverSurface, ...]
    tail_members: Mapping[str, tuple[SparSegment, ...]] = dataclasses.field(default_factory=dict)  # EPP tail spars


def _built_up_surfaces(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, tail: AirfoilShape,
                       spar: SparPlan, settings: FabricationSettings) -> KitSurfaces:
    tails = tail_spar_tubes(sizing, layout, tail, settings)
    ribs = (*wing_ribs(layout, airfoil, spar, settings), *tail_ribs(layout, tail, tails, settings))
    return KitSurfaces(ribs, tails, tuple(_tail_spars(layout, tail, tails, settings)),
                     tuple(_edge_strips(layout, spar, airfoil, tail, settings)),
                     _covering(layout, airfoil, spar, settings))


def _root_member(members: Sequence[SparSegment], start_m: float, surface: str) -> TubeStock:
    """The first tail spar member reaching past the panel's root station (the one the root block is drilled for)."""
    member = next((m.tube for m in members if m.y_end_m > start_m + FIT_EPS_M), None)
    if member is None:
        raise KitUnavailable(f"EPP tail ({surface}): its spar ends inboard of the panel root at {start_m:.3f} m")
    return member


def _foam_surfaces(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, tail: AirfoilShape,
                   spar: SparPlan, settings: FabricationSettings) -> KitSurfaces:
    """EPP (spec 6.5): the root rib and the fin mount only, sizing's tail spars, no LE/TE stock, film or D-box (the
    foam itself is added once the kit's tubes and parts are known, `epp_kit.epp_foam`)."""
    members = epp_kit.epp_tail_spars(sizing, settings)
    roots = {t.name: _root_member(members[t.name], panel_start_m(layout, t, settings), t.name)
             for t in layout.tail_surfaces}
    parts = (*epp_kit.root_rib_parts(wing_ribs(layout, airfoil, spar, settings)), *fin_mounts(layout))
    return KitSurfaces(parts, roots, tuple(_epp_tail_spars(layout, tail, members, settings)), (),
                     (_fuselage_cover(layout),), members)


def kit_surfaces(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, tail: AirfoilShape,
                 spar: SparPlan, settings: FabricationSettings) -> KitSurfaces:
    """The lifting surfaces' structure `build_kit` plans on `spar`: foam surfaces for an EPP wing, else built-up."""
    surfaces = _foam_surfaces if epp_kit.is_epp(sizing) else _built_up_surfaces
    return surfaces(sizing, layout, airfoil, tail, spar, settings)


# -------------------------------------------------------------------------------------------- API ---
def stiffened_spar_plan(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                        settings: FabricationSettings, *, strict_pin: bool = True,
                        fit_overwrap: bool = True) -> SparPlan:
    """The spar as `build_kit` plans it: `wing_spar_choice` (the lightest root that passes the whole chain, with
    the wing stiffness checks R43-R45), with the rib stations moved clear of the lift-boom clamps. Refused when the
    design has no cruise speed. `kit_spar_plan` stays strength-only. `strict_pin` as `kit_spar_plan` (False: a pin
    no station takes sits at its best station; the kit build itself stays strict); `fit_overwrap` as
    `wing_spar_choice`."""
    spar = wing_spar_choice(sizing, layout, airfoil, settings, strict_pin=strict_pin, fit_overwrap=fit_overwrap)
    if epp_kit.is_epp(sizing):
        return spar
    keep_out = lift_boom_keep_out(layout, settings, sizing.vtol_thrust_per_motor_n if layout.vtol_booms else None,
                                  spar)
    nominal = panel_rib_stations(spar.joint_y_m, layout.wing.semi_span_m)
    return dataclasses.replace(spar, rib_stations_m=clear_rib_stations(nominal, keep_out, layout.wing.semi_span_m))


def _wing_bolt(layout: AircraftLayout, spar: SparPlan, fuselage: Sequence[KitPart],
               settings: FabricationSettings) -> WingBolt:
    """R36: the bolt (`spar.bolt`: size and station, K-45) grips from the right plate's inner face (washer under the
    head) through the root doubler and the captive nut (seated in `NP-R`, its height outboard of the doubler), plus a
    thread margin."""
    plate, bolt = next(p for p in fuselage if p.label == "WM-R"), spar.bolt
    t_plate, t_root = settings.sheet_for("plate").thickness_m, settings.sheet_for("doubler").thickness_m
    outer = plate.location.position.Y
    grip = (spar.joint_y_m + t_root + bolt.size.nut_height_m - (outer - t_plate) + bolt.size.washer_thickness_m
            + BOLT_THREAD_MARGIN_M)
    x, z = socket_axis_m(layout, outer - t_plate / 2.0, bolt.chord_fraction)
    aft = (bolt.chord_fraction - SPAR_CHORD_STATION) * layout.wing.chord_at(spar.joint_y_m)
    return WingBolt(size_name=bolt.size.name, length_m=bolt_length_m(grip), grip_m=grip, plate_x_m=x, plate_z_m=z,
                    aft_of_spar_m=aft, chord_fraction=bolt.chord_fraction)


def assert_unique_labels(parts: Sequence[KitPart], tubes: Sequence[TubePart]) -> None:
    """Labels identify parts on the sheets, in the build sheet and in the DXF kerf cache: never two alike."""
    counts = Counter([*(p.label for p in parts), *(t.label for t in tubes)])
    duplicates = sorted(label for label, n in counts.items() if n > 1)
    if duplicates:
        raise KitUnavailable(f"duplicate kit labels: {', '.join(duplicates)}")


def _boom_tip_mass(components: Sequence[PlacedComponent], boom_end: bool) -> Optional[BoomTipMass]:
    """A boom-end cruise motor (and propeller), which the tail boom carries (none for a nose or pod motor)."""
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    if motor is None or not boom_end:
        return None
    return BoomTipMass(mass_kg=motor.mass_kg, x_m=motor.center_m[0])


def _check_tail_boom(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                     boom_end: bool, settings: FabricationSettings) -> None:
    if layout.tail_boom is not None:
        tail_boom_check(boom_tube(layout.tail_boom.diameter_m, settings), sizing, layout, settings,
                        _boom_tip_mass(components, boom_end))


def _root_block_in_pod(layout: AircraftLayout, blocks: Sequence[KitPart]) -> bool:
    """A V-tail root block whose plate starts ahead of the pod's tail lies inside the tail cone (a blended root)."""
    return any(b.location.position.X < layout.fuselage_length_m for b in blocks)


def _boxes_overlap(a: bd.Shape, b: bd.Shape) -> bool:
    ba, bb = a.bounding_box(), b.bounding_box()
    return all(lo_a < hi_b and lo_b < hi_a for lo_a, hi_a, lo_b, hi_b in zip(ba.min, ba.max, bb.min, bb.max))


def _common_volume_m3(a: bd.Shape, b: bd.Shape) -> float:
    """Volume two solids share (`intersect` may give one shape, a list of them, or nothing)."""
    common = a.intersect(b)
    pieces = common if isinstance(common, list) else ([] if common is None else [common])
    return sum(piece.volume for piece in pieces)


def _tail_root_items(layout: AircraftLayout, parts: Sequence[KitPart], tubes: Sequence[TubePart],
                     settings: FabricationSettings) -> list[tuple[str, bd.Shape]]:
    """(label, solid) of the V-tail root that reaches ahead of the pod's tail: its root block, panel ribs and panel
    spars (`tail_panels` names of each surface with a root block)."""
    names = [name for t in layout.tail_surfaces if has_root_block(t) for _, name in tail_panels(t)]
    rib_prefixes = tuple(f"{name}-" for name in names)
    spars = {f"TS-{name}" for name in names}
    items = [(p.label, part_solid(p, settings)) for p in parts if p.label.startswith(rib_prefixes)]
    items += [(t.label, tube_solid(t)) for t in tubes if t.label in spars]
    return [(label, solid) for label, solid in items if solid.bounding_box().min.X < layout.fuselage_length_m]


def _check_tail_root_clear(items: Sequence[tuple[str, bd.Shape]], fuselage: Sequence[KitPart],
                           settings: FabricationSettings) -> None:
    """The V-tail root (block, panel ribs, spars) must clear every fuselage part (formers, crutch, bulkheads, plates)
    where it reaches into the pod: the kit has no relief for it, so a clash refuses the kit, naming both parts."""
    if not items:
        return
    others = [(part.label, part_solid(part, settings)) for part in fuselage]
    for label, solid in items:
        for other_label, other in others:
            if _boxes_overlap(solid, other) and _common_volume_m3(solid, other) > CLASH_VOLUME_M3:
                raise KitUnavailable(f"{label}: the V-tail root inside the tail cone runs into {other_label}")


def _split_all(parts: Sequence[KitPart], settings: FabricationSettings, is_flat: bool = False) -> tuple[KitPart, ...]:
    """Every part in pieces that fit the bed; a flat pod's crutch is doubled from below, clear of the wing box."""
    return tuple(piece for part in parts
                 for piece in split_to_bed(part, settings, doublers_below=is_flat and part.family == "crutch"))


def kit_covers_group(group: int) -> bool:
    """The one kit-cap test (final review M8): the laser-cut / EPP kit covers DoD Groups 1 to MAX_DOD_GROUP (K-54 keeps
    the cap at the Group 2 line). Every site that asks whether a design gets a kit calls this or `kit_eligible`."""
    return group <= MAX_DOD_GROUP


def kit_eligible(sizing: SizingOutput) -> bool:
    """A design the laser-cut / EPP kit covers at all (`kit_covers_group` of its DoD group)."""
    return kit_covers_group(sizing.dod_group)


def build_kit(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
              components: Sequence[PlacedComponent], settings: FabricationSettings, *,
              fit_overwrap: bool = True) -> Kit:
    """The whole kit for a Group 1-2 design; raises `KitUnavailable` when any part cannot be made from stock.
    `fit_overwrap` False leaves the overwrap's fit between the wing-box plates unchecked: only the pod search's
    overwrap-free counterfactual asks for that (`kit_pod.overwrap_free_pod`), never a kit that is exported."""
    if not kit_eligible(sizing):
        raise KitUnavailable(KIT_GROUPS_REFUSAL)
    spec = layout_spec(sizing.airframe_layout)
    if (spec.tail, spec.propeller, spec.booms) not in BUILT_LAYOUT_PARTS:
        label: str = LAYOUT_LABELS.get(sizing.airframe_layout, sizing.airframe_layout)
        raise KitUnavailable(f"the laser-cut kit has no parts for the {label} layout yet ({spec.tail} tail, "
                             f"{spec.propeller} propeller, {spec.booms} booms)")
    pad_cap = belly_pad_cap_m(settings.epp_belly_pad_thickness_m)
    columns = view_columns(components, layout, pad_cap)  # the belly windows' views: the formers and the pad open
    kit_components = (*components, *columns)
    windows = belly_windows(components)
    boom_end = spec.propeller == BOOM_END_PROPELLER
    spar = stiffened_spar_plan(sizing, layout, airfoil, settings, fit_overwrap=fit_overwrap)
    _check_tail_boom(sizing, layout, kit_components, boom_end, settings)
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    surfaces = kit_surfaces(sizing, layout, airfoil, tail, spar, settings)
    ribs = surfaces.parts
    kit_components = (*kit_components, *hatch_columns(layout, spar, components, settings))  # the formers open upwards
    top = hatches(layout, spar, components, settings)
    loads = plate_loads(sizing, settings)
    flat_box = None if layout.pod.is_round else choose_box(sizing, layout, spar, kit_components, settings, loads)
    box = WingBox() if flat_box is None else flat_box.box
    fuselage = fuselage_parts(layout, spar, kit_components, settings, loads=loads, box=box)
    overwrap = wing_box_overwrap(layout, spar, loads, settings, fit=fit_overwrap)
    trays = component_plates(kit_components, layout, settings, spar=spar)
    booms, boom_tubes = boom_parts(layout, spar, settings, components=kit_components,
                                   lift_thrust_n=sizing.vtol_thrust_per_motor_n)
    blocks = tail_root_blocks(layout, surfaces.tail_roots, settings)
    in_pod = _root_block_in_pod(layout, blocks)
    tail_tubes = surfaces.tail_tubes
    if blocks:
        _check_tail_root_clear(_tail_root_items(layout, (*ribs, *blocks), tail_tubes, settings), fuselage, settings)
    booms = (*booms, *blocks)
    motor = cruise_motor_plate(kit_components, layout, settings, at_boom_end=boom_end)
    parts = _split_all((*ribs, *fuselage, *trays, *booms, *motor, *hatch_parts(top, layout.pod, settings)), settings,
                       is_flat=flat_box is not None)
    tubes = (*spar_tubes(layout, spar, settings), *_socket_and_pins(layout, spar, fuselage, settings),
             *boom_tubes, *tail_tubes)
    stations = former_stations(layout, spar, settings, kit_components, box)
    stringers = _stringers(layout, stations, settings, has_backing=epp_kit.is_epp(sizing))
    if flat_box is not None:
        mount = wing_box_mount(layout, spar, settings, box)
        next_former = min(x for x in stations if x > mount.body_x_m[0] - FIT_EPS_M)
        stringers = split_stringers(stopped_at_the_box(stringers, mount, next_former), stringer_cuts(top),
                                    settings.stringer_side_m, is_top=True)
    linear = (*split_stringers(stringers, windows, settings.stringer_side_m), *surfaces.edges)
    assert_unique_labels(parts, tubes)
    side_plates = None if flat_box else check_side_plates(sizing, layout, spar, settings, fuselage)
    notes = (*((report_note(side_plates),) if side_plates else ()), *((BOOM_MOTOR_WIRING_NOTE,) if boom_end else ()),
             *((TAIL_CONE_SLOT_NOTE,) if in_pod else ()),
             *hatch_notes(top, parts, layout.pod, settings, layout.propeller.is_pusher),
             *(window_note(w, crossing_stringers(stringers, w, settings.stringer_side_m)) for w in windows))
    backed = None
    if epp_kit.is_epp(sizing) and flat_box is not None:
        backed = belly_backing.backed(layout, parts, linear, mount, kit_components,
                                      epp_kit.runners_x_m(sizing, layout, settings), settings)
        parts, linear = backed.parts, backed.linear
    if epp_kit.is_epp(sizing):  # the foam needs the final parts and tubes; a moved spar joint gets a note
        notes = (*notes, *epp_kit.spar_note(sizing, spar, settings))
        foam, foam_notes = epp_kit.epp_foam(sizing, layout, (airfoil, tail), spar, surfaces.tail_members, parts,
                                            tubes, kit_components, settings)
        notes = (*notes, *foam_notes)
        bonding = epp_kit.insert_notes(spar, settings, insert_cut_lengths(spar, tubes))
    else:
        foam, bonding = (), insert_notes(spar, cut_lengths=insert_cut_lengths(spar, tubes))
    covering = cover_with_windows(surfaces.covering, (*windows, *cover_cuts(top)))
    kit = Kit(parts=parts, tubes=tubes, linear=linear, covering=covering,
              spar=spar, joins=join_notes(parts), overwrap=overwrap,
              wing_bolt=_wing_bolt(layout, spar, fuselage, settings), notes=(*notes, *bonding), foam=foam,
              spar_insert_notes=bonding, windows=windows, hatches=top, side_plates=side_plates,
              structure=_structure(sizing, layout, airfoil, tail, spar, surfaces, settings))
    if flat_box is None:
        return kit
    kit = with_mounts(kit, sizing, components, settings)
    if foam and backed is not None:  # a kit without its foam is only looked at for its wing box
        kit = with_landing(kit, sizing, layout, components, backed, settings)
    return with_box_report(kit, layout, flat_box, kit_components, loads, settings)


def _structure(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, tail: AirfoilShape,
               spar: SparPlan, surfaces: KitSurfaces, settings: FabricationSettings) -> StructureChecks:
    """Task 10: the gust and flutter checks of what the kit built: its spar and tail members (sizing's EPP members,
    else each surface's stock tube as the kit runs it, `tail_members_from_tubes`), at the flutter altitude; a gated
    tail left short asks the spar choice that picked its members what it tried (Task 11 fix round 1)."""
    if surfaces.tail_members:
        members = surfaces.tail_members
        tried = functools.partial(epp_kit.epp_tail_flutter_tried, sizing, settings, members)
    else:
        members = tail_members_from_tubes(layout, surfaces.tail_roots, tail, settings)
        tried = functools.partial(tail_flutter_tried, sizing, layout, tail, settings)
    return structure_checks(sizing, layout, airfoil, spar, members, settings, flutter_altitude_m(sizing),
                            tail_fix_tried=tried)
