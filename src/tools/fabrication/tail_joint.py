"""How the tail of a flat pod's aircraft is joined to its boom: the parts, for ribs and spars of balsa and plywood (SI,
aircraft frame; `tail_hold` checks them).

- **Each panel's spar goes right through the boom**, in at one wall and out at the other, and is glued in both. So the
  walls take the panel's bending as a pair of pushes, and no part has to be bent or bought. All the spars want the same
  place on the boom, so they stand one behind the other, as near to their own lines as they fit (`_spread`), and far
  enough ahead of the pins for each panel's servo with SERVO_ROOM_M to spare.
- **A rod in the spar's bore** (`TJ-<panel>`), where the walls press it: a thin tube would crack along its length there.
- **A pin behind the spar** (`TP-<panel>`), through both walls too, keeps the panel from turning about the spar. The two
  halves of a flat horizontal tail lie in one line and share one pin right through, `TP-H`.
- **A plate on the root rib** (`<panel>-RP`), 3 mm plywood round both: it brings the panel's twist from the spar to the
  pin.
- **The tail's angle** is in the root ribs: the pin's hole lies off the chord line, so a panel pushed onto its spar and
  its pin has its leading edge as low as cruise asks for (`aero_cad.tail_trim`), with both rows of holes in the boom on
  its own middle line.
- **Ribs** no further apart than RIB_GAP_M (`tail_rib_rule`), those with the spar's hole to where it ends, then ribs
  without it, glued to the edge strips, to a tip rib. The film pulls at the panel's two edges, and
  only a rib brings that to the spar.

A round pod's tail, and a foam one, are as they were (`tail_parts.tail_ribs`, `boom_parts.tail_root_blocks`)."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Mapping, Optional, Sequence

import build123d as bd
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
from OCP.TopLoc import TopLoc_Location

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.fabrication.kit import KitPart, LinearStock, TubePart, Vec3
from src.tools.fabrication.rib_outline import (Hole, camber_point, common, contains, drill, keeps_web,
                                                notched_profile, rect_face)
from src.tools.fabrication.servo_fit import least_pin_m
from src.tools.fabrication.surface_holes import LEAD_HOLE_M, oblique_hole
from src.tools.fabrication.tail_measure import PIN_PREFIX, PLUG_PREFIX, ROOT_PLATE, ROOT_RIB, SPAR_PREFIX
from src.tools.fabrication.tail_lead_notch import check_room, cut_notch, room_m, wood_above_m
from src.tools.fabrication.tail_loads import OFF_LINE_M
from src.tools.fabrication.tail_rib_rule import PAST_M, RIB_GAP_M, check_ribbed, tip_allowance_m
from src.tools.fabrication.tubes import FIT_EPS_M, MIN_WEB_M, KitUnavailable, tail_boom_tube
from src.tools.fabrication.tail_parts import (RibSeat, TailSpars, mirrored_tail_part, panel_planform,
                                              panel_point, panel_rib_location, panel_start_m, surface_ribs,
                                              tail_panels, tail_spar_depth_end_m, tail_spar_hole)
from src.tools.fabrication.wing_parts import FLAT_ROTATION_DEG
from src.units import MM_PER_M

APART_M: Final[float] = 0.001  # between two rods that cross in the boom, at their closest
WALL_M: Final[float] = 0.004  # of the boom's wall between two holes that lie in one line along it
PIN_CHORD: Final[float] = 0.5  # of the root's chord: ahead of the hinge, far behind the spar
PIN_LAST_CHORD: Final[float] = 0.58  # no further back than this, for the hinge
PIN_OD_M: Final[float] = 0.003  # the thinnest rod in stock
PLATE_END_M: Final[float] = 0.005  # of the root plate beyond its holes
PLUG_PAST_M: Final[float] = 0.005  # of the rod in the spar beyond the root plate
STEP_M: Final[float] = 0.001
SERVO_ROOM_M: Final[float] = 0.001  # beyond what a servo needs (`servo_fit`): a servo a little longer still fits
SIZES_BASIS: Final[str] = (
    "chosen, 2026-12-24, and checked by `tail_hold` on every kit: the gaps, the pin's place and size, the ribs' "
    "distance. The wall between two holes is as wide as the wider hole of g1's horizontal tail, so that hand-drilled "
    "holes half a "
    "millimetre out still leave 3 mm")


@dataclass(frozen=True)
class PanelSeat:
    """One panel on the boom. Stations run along the panel from the boom's axis."""

    name: str
    side: float
    surface: PlacedTailSurface
    spar: TubeStock
    spar_x_m: float  # where the spar crosses the boom's axis
    lean: float  # of the spar: x for each metre out
    pin_x_m: float
    pitch_rad: float  # leading edge down, along the chord
    ribs: RibSeat

    @property
    def turn_rad(self) -> float:
        """The same as a turn about the spar, which does not lie square to the chord: a little more."""
        return math.asin(min(math.sin(self.pitch_rad) * math.hypot(1.0, self.lean), 1.0))

    def point(self, s_m: float, x_m: float) -> Vec3:
        return panel_point(self.surface, self.side, s_m, x_m, 0.0)

    def on_spar(self, s_m: float) -> Vec3:
        return self.point(s_m, self.spar_x_m + self.lean * s_m)


def _spread(wanted: Sequence[float], radii: Sequence[float], leans: Sequence[float], boom_m: float,
            ways: Sequence[float] = (), least: Sequence[float] = (), last: Sequence[float] = ()) -> list[float]:
    """Places along the boom for rods that would stand at `wanted`: in that order, clear of each other to the boom's far
    wall, `boom_m` from its axis, and moved as little as that allows. `ways`: each rod's angle round the boom; two in one
    line leave WALL_M of the wall between their holes. None stands behind its `last` place or ahead of its `least` one:
    the others make way, and where both can't be had, `least` counts."""
    def gap(a: int, b: int) -> float:
        """From middle to middle along the boom's axis."""
        turn = math.sin(ways[a] - ways[b]) if ways else 0.0
        need = radii[a] + radii[b]
        if math.isclose(turn, 0.0, abs_tol=1e-6):  # in one line: the holes in the wall count
            return need + (WALL_M if ways else APART_M) + boom_m * (abs(leans[a]) + abs(leans[b]))
        # Two lines that cross the axis at an angle: their own distance, for a metre of it.
        apart = leans[a] ** 2 + leans[b] ** 2 - 2.0 * leans[a] * leans[b] * math.cos(ways[a] - ways[b])
        return (need + APART_M) * math.sqrt(turn**2 + apart) / abs(turn)
    order = sorted(range(len(wanted)), key=lambda k: (wanted[k], k))
    offsets = [0.0]
    for a, b in zip(order, order[1:]):
        offsets += [offsets[-1] + gap(a, b)]
    # The nearest places that keep the order: neighbours that would overlap share what they move by.
    groups: list[tuple[float, int]] = []
    for k, off in zip(order, offsets):
        groups += [(wanted[k] - off, 1)]
        while len(groups) > 1 and groups[-2][0] > groups[-1][0]:
            (a, n), (b, m) = groups[-2:]
            groups = [*groups[:-2], ((a * n + b * m) / (n + m), n + m)]
    first = [value for value, n in groups for _ in range(n)]
    if last:
        ends = [last[k] - off for k, off in zip(order, offsets)]
        first = [min(value, *ends[k:]) for k, value in enumerate(first)]
    if least:
        starts = [least[k] - off for k, off in zip(order, offsets)]
        first = [max(value, *starts[:k + 1]) for k, value in enumerate(first)]
    placed = {k: value + off for k, value, off in zip(order, first, offsets)}
    return [placed[k] for k in range(len(wanted))]


def _spar_line(surface: PlacedTailSurface, airfoil: AirfoilShape) -> tuple[float, float]:
    """(where the panel's spar line crosses the boom's axis, its lean)."""
    plan = panel_planform(surface)
    root, tip = (plan.x_le_at(s) + camber_point(airfoil, plan.chord_at(s), SPAR_CHORD_STATION)[0]
                 for s in (0.0, plan.semi_span_m))
    return root, (tip - root) / plan.semi_span_m


def _stations(surface: PlacedTailSurface, airfoil: AirfoilShape, tube: TubeStock, start_m: float, shift_m: float,
              settings: FabricationSettings) -> tuple[tuple[float, ...], int]:
    """(the ribs' stations, how many of them carry the spar): the spar's ribs to the last where it still fits its rib,
    then ribs without it (`_outboard`) on to the tip."""
    plan, half = panel_planform(surface), 0.5 * settings.sheet_for("rib").thickness_m

    def holds(s: float) -> bool:
        hole = tail_spar_hole(plan, airfoil, tube, 1, s, settings, shift_m)
        return keeps_web(notched_profile(airfoil, plan.chord_at(s), settings), hole, [])
    last = min(plan.semi_span_m - 2.0 * half - PAST_M, tail_spar_depth_end_m(plan, start_m, tube, airfoil, settings))
    while last > start_m and not holds(last):
        last -= STEP_M
    if last <= start_m:
        raise KitUnavailable(f"the tail spar of {surface.name} fits no rib outside the boom")
    bays = max(1, math.ceil((last - start_m) / RIB_GAP_M))
    spar = tuple(start_m + (last - start_m) * k / bays for k in range(bays + 1))
    return (*spar, *_outboard(last, plan.semi_span_m - 2.0 * half - PAST_M, 2.0 * half)), len(spar)


def _outboard(last_m: float, tip_m: float, rib_m: float) -> tuple[float, ...]:
    """Ribs without the spar from the spar's last rib at `last_m` to a tip rib at `tip_m` (as far in from the tip as a
    spar rib would stand there), no further apart than RIB_GAP_M; none where the spar's last rib is close enough to the
    tip to be the tip rib: within the tip allowance (`tail_rib_rule.tip_allowance_m`) less the half rib and PAST_M it
    leaves past its station, which is just the room a tip rib needs clear of the spar's end (a rib and PAST_M past its
    last rib)."""
    if tip_m - last_m <= tip_allowance_m(rib_m) - 0.5 * rib_m - PAST_M:
        return ()
    bays = math.ceil((tip_m - last_m) / RIB_GAP_M)
    return tuple(last_m + (tip_m - last_m) * k / bays for k in range(1, bays + 1))


def seats(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, spars: TailSpars,
          settings: FabricationSettings) -> tuple[PanelSeat, ...]:
    """Each panel's; none without a boom."""
    boom = layout.tail_boom
    if boom is None:
        return ()
    panels = [(surface, side, name) for surface in layout.tail_surfaces for side, name in tail_panels(surface)]
    lines = [_spar_line(surface, airfoil) for surface, _, _ in panels]
    reach = 0.5 * tail_boom_tube(boom, settings).od_m
    ways = [side * math.radians(s.dihedral_deg) + (math.pi if side < 0.0 else 0.0) for s, side, _ in panels]
    starts = [panel_start_m(layout, surface, settings) for surface, _, _ in panels]
    roots = [(s.planform.x_le_at(start), s.planform.chord_at(start)) for (s, _, _), start in zip(panels, starts)]
    sheets = settings.sheet_for("rib").thickness_m + settings.sheet_for("plate").thickness_m
    names, places = [name for _, _, name in panels], [x for x, _ in lines]
    needs = [least_pin_m(spars[s.name].od_m, lean, start + sheets, PIN_OD_M)
             for (_, lean), start, (s, _, _) in zip(lines, starts, panels)]
    rods = places, [0.5 * spars[s.name].od_m for s, _, _ in panels], [k for _, k in lines], reach, ways
    middles = [min(max(front + PIN_CHORD * chord, x + need), front + PIN_LAST_CHORD * chord)
               for (front, chord), x, need in zip(roots, _spread(*rods), needs)]
    pins = _pins(middles, names, reach)
    # The spars make way for the servos, but no further than their loads count on.
    at = _spread(*rods, least=[x - OFF_LINE_M for x in places],
                 last=[pin - need - SERVO_ROOM_M for pin, need in zip(pins, needs)])
    trim = tail_trim(sizing, layout)
    half, found = 0.5 * settings.sheet_for("rib").thickness_m, []
    for k, ((surface, side, name), (line_x, lean), x, pin_x, start) in enumerate(zip(panels, lines, at, pins, starts)):
        turn = 0.0 if trim is None or not surface.planform.is_symmetric else math.radians(
            trim.panel_deg(surface.planform.dihedral_deg))
        across = next((j for j, (s, o, _) in enumerate(panels) if s is surface and o == -side), None)
        other = None if across is None or not _is_flat_pair(surface) else _end_across(
            x + lean * start, at[across] - lines[across][1] * start, lines[across][1], spars[surface.name].od_m, turn)
        tube = spars[surface.name]
        stations, carried = _stations(surface, airfoil, tube, start, x - line_x, settings)
        plan = panel_planform(surface)
        check_ribbed(name, stations, plan.semi_span_m, 2.0 * half, is_centred=plan.is_symmetric)
        pin = _pin_hole(x + lean * (start + half), pin_x, surface.planform.x_le_at(start), turn, settings)
        _check_pin_room(name, pin, notched_profile(airfoil, surface.planform.chord_at(start), settings), turn)
        found += [PanelSeat(name, side, surface, tube, x, lean, pin_x, turn, RibSeat(
            stations, x - line_x,
            (pin,
             *_lead_hole(airfoil, surface.planform.chord_at(start), x + lean * start - surface.planform.x_le_at(start),
                         tube.od_m, settings, other)), carried))]
    return tuple(found)


def pin_label(name: str) -> str:
    """The panel's pin; the halves of a flat horizontal tail have one between them."""
    return f"{PIN_PREFIX}{'H' if name in ('HR', 'HL') else name}"


def _pins(wanted: Sequence[float], names: Sequence[str], boom_m: float) -> list[float]:
    """Where each panel's pin stands, one place for those that share one."""
    labels = list(dict.fromkeys(pin_label(name) for name in names))
    first = [max(x for x, name in zip(wanted, names) if pin_label(name) == label) for label in labels]
    placed = dict(zip(labels, _spread(first, [0.5 * PIN_OD_M] * len(labels), [0.0] * len(labels), boom_m)))
    return [placed[pin_label(name)] for name in names]


def _is_flat_pair(surface: PlacedTailSurface) -> bool:
    """A flat horizontal tail: its halves stand across the boom from each other, on one line."""
    plan = surface.planform
    return plan.is_symmetric and math.isclose(plan.dihedral_deg, 0.0, abs_tol=1e-9)


def _end_across(own_m: float, other_m: float, other_lean: float, other_od_m: float, turn_rad: float) -> Hole:
    """Where the other half's spar ends on this half's root rib (`_opposite_face_m`), in the rib's own plane from this
    spar (x along the chord, y off it), as a circle round its outline there: the spars cross the rib's face at `own_m`
    and `other_m` along the boom, and the rib is turned `turn_rad` about this spar (`_turn`). The other spar's outline
    on the face is an ellipse R across and R / cos(angle) along its slant; the angle to the turned rib's normal is no
    more than its lean's and the turn's together, so a circle of R / (cos(lean) cos(turn)) holds it."""
    apart = other_m - own_m
    reach = 0.5 * other_od_m * math.hypot(1.0, other_lean) / math.cos(turn_rad)
    return Hole(apart * math.cos(turn_rad), -apart * math.sin(turn_rad), 2.0 * reach)


def _lead_hole(airfoil: AirfoilShape, chord_m: float, spar_m: float, od_m: float,
               settings: FabricationSettings, end_across: Optional[Hole] = None) -> tuple[Hole, ...]:
    """The round top of the notch for the lead of the servo outside the root rib (`tail_lead_notch`; `joined_ribs`
    cuts the rest of it, down to the rib's lower edge): right ahead of the root plate, whose spar stands `spar_m`
    behind the leading edge, where the rib keeps MIN_WEB_M above it (a fin, `end_across` None, keeps a hole with
    MIN_WEB_M all round: its root rib stands clear of the boom). The lead rises into the notch past the rib's
    inner face, on which the other half's spar ends (`end_across`, from this spar): where that end would stand over
    any of the notch, from its top down to the edge, the notch moves ahead of it, just clear (the lead's three wires
    need all of it: `tail_clash.covered_leads`)."""
    plate_m = spar_m - 0.5 * od_m - settings.fit_clearance_m - PLATE_END_M
    x = plate_m - PAST_M - 0.5 * LEAD_HOLE_M
    if end_across is not None:
        end_x, reach = spar_m + end_across.x_m, 0.5 * (end_across.diameter_m + LEAD_HOLE_M)
        if abs(x - end_x) < reach:  # the end beside the slot at any height: the notch runs down past it
            x = min(x, end_x - reach)
    hole = Hole(x, 0.0, LEAD_HOLE_M)
    profile = notched_profile(airfoil, chord_m, settings)
    if end_across is None:  # a fin's: a hole, its rib clear of the boom
        return (hole,) if keeps_web(profile, hole, []) else ()
    is_room = contains(profile, hole) and wood_above_m(profile, hole, 1.0) >= MIN_WEB_M - FIT_EPS_M
    return (hole,) if is_room else ()


def _pin_hole(spar_x_m: float, pin_x_m: float, front_m: float, turn_rad: float,
              settings: FabricationSettings) -> Hole:
    """The pin's hole in a rib whose leading edge is at `front_m`, turned about its spar: the pin stays on the boom's
    middle line, the rib does not."""
    apart = pin_x_m - spar_x_m
    return Hole(spar_x_m - front_m + apart * math.cos(turn_rad), -apart * math.sin(turn_rad),
                PIN_OD_M + settings.fit_clearance_m)


def _check_pin_room(name: str, pin: Hole, profile: bd.Face, turn_rad: float) -> None:
    """Refuses a root rib whose pin hole would break out of its section, saying which and by how much. The tail's
    angle is in that hole (`_pin_hole`): it lies off the chord line by the pin's distance behind the spar times the
    angle's sine, and far enough off it leaves the rib (on g1's contents design with its wing x 1.2, 3.44 mm below
    it where the rib is thinner). A true limit of the tail, which no place of the pin in the kit cures: the servo
    sets how near the spar the pin may stand (`seats`)."""
    middle = bd.Vertex(pin.x_m, pin.y_m, 0.0)
    to_edge = middle.distance_to(profile.outer_wire())
    to_edge = to_edge if profile.is_inside(bd.Vector(pin.x_m, pin.y_m, 0.0)) else -to_edge
    past = 0.5 * pin.diameter_m - to_edge
    if past <= 0.0:
        return
    way = ("below", "lower") if pin.y_m < 0.0 else ("above", "upper")
    raise KitUnavailable(
        f"the tail's pin {pin_label(name)} does not fit in the root rib {name}{ROOT_RIB}: to set the tail's leading "
        f"edge {math.degrees(turn_rad):.1f} degrees down on the boom, its hole's middle lies "
        f"{abs(pin.y_m) * MM_PER_M:.2f} mm {way[0]} the rib's chord line, {pin.x_m * MM_PER_M:.1f} mm behind its "
        f"leading edge, and the {pin.diameter_m * MM_PER_M:.1f} mm hole would break out of the rib's {way[1]} edge by "
        f"{past * MM_PER_M:.2f} mm. A deeper tail section at the pin, a pin nearer the spar (a shorter servo in the "
        "tail, which sets how near it may stand) or a balance that asks less angle of the tail would cure it.")


def _turned(part: KitPart, seat: PanelSeat) -> KitPart:
    return part if seat.turn_rad == 0.0 else dataclasses.replace(part, location=_turn(seat) * part.location)


def _turn(seat: PanelSeat) -> bd.Location:
    """The panel's turn about its own spar, leading edge down."""
    here, ahead = seat.on_spar(0.0), seat.on_spar(1.0)
    move = gp_Trsf()
    move.SetRotation(gp_Ax1(gp_Pnt(*here), gp_Dir(*(b - a for a, b in zip(here, ahead)))), -seat.side * seat.turn_rad)
    return bd.Location(TopLoc_Location(move))


def _plate(seat: PanelSeat, airfoil: AirfoilShape, settings: FabricationSettings) -> KitPart:
    """The plate on the outer face of the right-hand panel's (or the fin's) root rib."""
    plan, start = panel_planform(seat.surface), seat.ribs.stations[0]
    t, inner = settings.sheet_for("plate").thickness_m, start + settings.sheet_for("rib").thickness_m
    chord, middle, front = plan.chord_at(inner + t), inner + 0.5 * t, plan.x_le_at(inner + t)
    bore = oblique_hole(plan, airfoil, SPAR_CHORD_STATION, middle, middle, seat.spar.od_m, t, settings)
    bore = dataclasses.replace(bore, x_m=bore.x_m + plan.x_le_at(middle) - front + seat.ribs.shift_m)
    pin = _pin_hole(seat.spar_x_m + seat.lean * middle, seat.pin_x_m, front, seat.pitch_rad, settings)
    fore, aft = bore.x_m - 0.5 * bore.diameter_m - PLATE_END_M, pin.x_m + 0.5 * pin.diameter_m + PLATE_END_M
    wide = rect_face(fore, -chord, aft, chord)
    label = f"{seat.name}{ROOT_PLATE}"
    outline = common(notched_profile(airfoil, chord, settings), wide)
    faces = [] if outline is None else outline.faces()
    if len(faces) != 1:
        raise KitUnavailable(f"{label}: no room for it in the panel's section")
    place = (panel_rib_location(seat.surface, 1.0, inner + t, t, front) if plan.is_symmetric else
             bd.Location((front, 0.0, plan.z_root_m + inner), FLAT_ROTATION_DEG))
    return KitPart(label, "plate", drill(faces[0], (bore, pin), label), place)


def far_end_m(boom_m: float, opposite_root_m: Optional[float]) -> float:
    """How far behind the boom's axis a rod through the boom ends: PAST_M out of its far wall, `boom_m` from the axis,
    but no further than the inner face of a root rib that stands there (`opposite_root_m`, `_opposite_face_m`: the
    other half of a flat horizontal tail), which has no hole for it. There the rod's middle ends on the rib's face,
    still right through the wall (`tail_measure.goes_through`); a rod that slants to the face has its square-cut end
    R sin(angle) proud on one side (0.12 mm on g1), which the builder files flush before the rib goes on, as the build
    sheet says (`tail_words`, `tail_clash`)."""
    out = boom_m + PAST_M
    return out if opposite_root_m is None else min(out, opposite_root_m)


def _opposite_face_m(seat: PanelSeat, found: Sequence[PanelSeat]) -> Optional[float]:
    """How far behind the boom's axis, in `seat`'s stations along its spar, the spar's axis meets the inner face of the
    root rib across the boom as it is built: the other half's of a flat horizontal tail (its root rib lies outboard of
    its first station), turned with its panel about its own spar (`_turn`). That spar leans, so the turned face leaves
    the plane of its station away from that spar's axis, and this spar stands ahead of it or behind it (`_spread`):
    where it meets the face, the face stands off that plane by up to a micrometre or so (1.13 on g1's contents design
    with its wing x 1.10, 0.44 on g1's own TS-HL), too far for the end to rest on it (`tail_clash.ON_FACE_M`). None
    for a fin or a V-tail panel, whose other panel does not stand across the boom on its line."""
    if not _is_flat_pair(seat.surface):
        return None
    other = next((o for o in found if o.surface is seat.surface and o.side == -seat.side), None)
    if other is None:
        return None
    root, turn = other.ribs.stations[0], _turn(other)
    corner, ahead, up = ((turn * bd.Location(panel_point(other.surface, other.side, root, x, w))).position
                         for x, w in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
    normal = (ahead - corner).cross(up - corner)

    def height(s_m: float) -> float:
        return (bd.Vector(*seat.on_spar(s_m)) - corner).dot(normal)
    # `on_spar` is straight in its station: the face is where the height, straight in it too, comes to nothing.
    at_axis, behind = height(0.0), height(-1.0)
    return at_axis / (at_axis - behind)


def _rods(seat: PanelSeat, far_m: float, settings: FabricationSettings) -> list[TubePart]:
    """The spar, the rod in its bore and the pin, each from `far_m` behind the boom's axis (`far_end_m`)."""
    start = seat.ribs.stations[0]
    outer = start + settings.sheet_for("rib").thickness_m + settings.sheet_for("plate").thickness_m
    end = seat.ribs.stations[seat.ribs.carried - 1] + settings.sheet_for("rib").thickness_m + PAST_M
    back = -far_m
    pin = TubeStock(od_m=PIN_OD_M, id_m=0.0)
    found = [_rod(f"{SPAR_PREFIX}{seat.name}", seat.spar, seat.on_spar(back), seat.on_spar(end)),
             _rod(pin_label(seat.name), pin, seat.point(back if pin_label(seat.name).endswith(seat.name) else
                                                       -outer - PAST_M, seat.pin_x_m),
                  seat.point(outer + PAST_M, seat.pin_x_m))]
    fill = next((r for r in settings.rods_m if abs(r - seat.spar.id_m) <= 1e-9), None)
    if fill is not None:
        found += [_rod(f"{PLUG_PREFIX}{seat.name}", TubeStock(od_m=fill, id_m=0.0), seat.on_spar(back),
                       seat.on_spar(outer + PLUG_PAST_M))]
    return found


def _rod(label: str, tube: TubeStock, start: Vec3, end: Vec3) -> TubePart:
    long = math.dist(start, end)
    return TubePart(label, "tail_spar", tube, long, start, tuple((b - a) / long for a, b in zip(start, end)))


def joined_ribs(layout: AircraftLayout, airfoil: AirfoilShape, found: Sequence[PanelSeat],
                settings: FabricationSettings) -> tuple[KitPart, ...]:
    """Every rib and root plate of the tail, each panel turned as it is built."""
    by_name = {seat.name: seat for seat in found}
    ribs = {name: seat.ribs for name, seat in by_name.items()}
    parts: list[KitPart] = []
    for surface in layout.tail_surfaces:
        mine = [by_name[name] for _, name in tail_panels(surface)]
        cut = surface_ribs(layout, surface, airfoil, mine[0].spar, settings, ribs)
        first = mine[0].name
        for seat in mine:
            plate = _plate(dataclasses.replace(seat, name=first), airfoil, settings)
            plate = plate if seat.side > 0.0 else mirrored_tail_part(plate, surface, settings)
            own = [_notched(r, seat) for r in cut if r.label.startswith(f"{seat.name}-")]
            parts += [_turned(p, seat) for p in (*own, plate)]
            _check_lead_room(layout, seat, parts, settings)
    return tuple(parts)


def _lead_top(seat: PanelSeat) -> Optional[Hole]:
    """The round top of the panel's notch for its servo's lead (`_lead_hole`); None without one."""
    return next((h for h in seat.ribs.root_holes[1:] if abs(h.diameter_m - LEAD_HOLE_M) <= FIT_EPS_M), None)


def _notched(rib: KitPart, seat: PanelSeat) -> KitPart:
    """The panel's root rib with the notch for its servo's lead cut up from its lower edge; any other rib as it is."""
    top = _lead_top(seat)
    is_root = rib.label == f"{seat.name}{ROOT_RIB}"
    return cut_notch(rib, top) if is_root and top is not None and _is_flat_pair(seat.surface) else rib


def _check_lead_room(layout: AircraftLayout, seat: PanelSeat, parts: Sequence[KitPart],
                     settings: FabricationSettings) -> None:
    """Refuses a panel whose lead has too little room under its root rib to rise into the notch (`check_room`)."""
    top, boom = _lead_top(seat), layout.tail_boom
    rib = next((p for p in parts if p.label == f"{seat.name}{ROOT_RIB}"), None)
    if top is None or boom is None or rib is None or not _is_flat_pair(seat.surface):
        return
    room = room_m(rib, top, (boom.y_m, boom.z_m), tail_boom_tube(boom, settings).od_m, seat.ribs.stations[0],
                  settings.sheet_for(rib.family).thickness_m)
    check_room(seat.name, room)


def joined_rods(layout: AircraftLayout, found: Sequence[PanelSeat],
                settings: FabricationSettings) -> tuple[TubePart, ...]:
    boom = layout.tail_boom
    assert boom is not None
    reach = 0.5 * tail_boom_tube(boom, settings).od_m
    rods = {rod.label: rod for seat in reversed(found)
            for rod in reversed(_rods(seat, far_end_m(reach, _opposite_face_m(seat, found)), settings))}
    return tuple(reversed(rods.values()))  # a shared pin once


def turned_edges(edges: Sequence[LinearStock], found: Sequence[PanelSeat]) -> tuple[LinearStock, ...]:
    """The tail's leading and trailing edge strips, turned with their panels."""
    by_name: Mapping[str, PanelSeat] = {seat.name: seat for seat in found}

    def moved(point: Vec3, seat: PanelSeat) -> Vec3:
        at = (_turn(seat) * bd.Location(point)).position
        return at.X, at.Y, at.Z

    def strip(edge: LinearStock) -> LinearStock:
        seat: Optional[PanelSeat] = by_name.get(edge.label.split("-", 1)[-1])
        if seat is None or seat.turn_rad == 0.0:
            return edge
        return dataclasses.replace(edge, start_m=moved(edge.start_m, seat), end_m=moved(edge.end_m, seat))
    return tuple(strip(edge) for edge in edges)
