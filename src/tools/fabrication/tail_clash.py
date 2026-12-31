"""Whether a flat pod's tail ribs and plates share wood with the tail's rods (SI, aircraft frame), on the parts as cut.

Each panel's spar, the rod in its bore and the pins go right through the boom and through the root ribs and plates
(`tail_joint`); every rib they cross has a hole for them. A rod that runs into a rib or plate without a hole could not
be built as drawn: the kit is refused, naming both.

One overlap is no clash: a rod whose square-cut end rests on a face (the tailplane spar that ends on the other half's
root rib, `tail_joint.far_end_m`) and slants to it has half its end past its middle (`end_wedge_m3`), r sin(angle) proud
at most (0.12 mm on g1's 4 mm rod). The build sheet has the builder file that end flush before the root rib goes on
(`tail_words`), so the wedge is not in the aircraft as built.

Nor may a rod's end that rests on a rib stand over the opening for a servo's lead in it (`tail_joint._lead_hole`: a
flat tail's root rib has a notch up from its lower edge, `tail_lead_notch`): the lead comes from the side the rod comes
from, through that face. Nothing records a size for the lead's three 26 AWG
wires smaller than the hole cut for them (LEAD_HOLE_M), so the whole hole has to stay open (`covered_leads`).

Not checked here: rods against rods, which `tail_joint._spread` keeps apart in the boom by its own gaps (APART_M,
WALL_M); and rods against the boom, which they go right through by design, in holes drilled by hand as the build sheet
says (`tail_words.tail_note`), not cut in the kit's tube."""

import math
from typing import Final, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.kit import KitPart, TubePart, part_solid, tube_solid
from src.tools.fabrication.rib_outline import Hole, circle_face
from src.tools.fabrication.surface_holes import LEAD_HOLE_M
from src.tools.fabrication.tail_lead_notch import lead_notch, lead_notch_face
from src.tools.fabrication.tail_measure import PIN_PREFIX, PLUG_PREFIX, SPAR_PREFIX
from src.tools.fabrication.tail_parts import tail_panels
from src.tools.fabrication.tubes import AREA_EPS_M2, KitUnavailable

CLASH_VOLUME_M3: Final[float] = 1e-12  # as `build_kit`'s: solids sharing more than this volume intersect
ON_FACE_M: Final[float] = 1e-6  # a rod's end this close to a face rests on it: `tail_joint` ends it on the rib's
# face as built (`_opposite_face_m`), so all that is left is round-off, far less
ROD_PREFIXES: Final[tuple[str, ...]] = (SPAR_PREFIX, PIN_PREFIX, PLUG_PREFIX)

LEAD_SIZE_M: Final[float] = 1e-5  # a hole this close to LEAD_HOLE_M across is a lead's (`tail_measure.has_lead_hole`)

Clash = tuple[str, str, float]  # (rod, part, volume shared, m^3)
Cover = tuple[str, str, float]  # (rod, part, area of the lead's opening it stands over, m^2)


def _normal(part: KitPart) -> bd.Vector:
    """The part's own +Z, along which it is extruded (`kit.part_solid`), in the aircraft frame."""
    return (part.location * bd.Location((0.0, 0.0, 1.0))).position - part.location.position


def end_wedge_m3(od_m: float, id_m: float, cos_angle: float) -> float:
    """What a square-cut end of a rod or tube (`od_m`, bore `id_m`) resting on a face shares with it, at an angle to
    the face's normal (`cos_angle`): (2/3) (R^3 - r^3) tan(angle), half its end standing past its middle. Nothing for
    one along the face, which cannot rest an end on it."""
    if cos_angle <= 0.0:
        return 0.0
    cubes = (0.5 * od_m) ** 3 - (0.5 * id_m) ** 3
    return 2.0 / 3.0 * cubes * math.sqrt(max(1.0 - cos_angle**2, 0.0)) / cos_angle


def end_proud_m(rod: TubePart, part: KitPart) -> float:
    """How far past its middle the square-cut end of `rod` reaches along `part`'s normal: R sin(angle), the most an
    end that rests on the part's face stands into it."""
    cos = abs(sum(a * n for a, n in zip(rod.axis, _normal(part))))
    return 0.5 * rod.tube.od_m * math.sqrt(max(1.0 - cos**2, 0.0))


def _resting_ends(rod: TubePart, part: KitPart, settings: FabricationSettings) -> list[tuple[bd.Vector, float]]:
    """Each end of `rod` whose middle lies on one of `part`'s two faces: (its middle in the part's own frame, the
    face's height there)."""
    thickness, back = settings.sheet_for(part.family).thickness_m, part.location.inverse()
    ends = (rod.start_m, tuple(p + rod.length_m * a for p, a in zip(rod.start_m, rod.axis)))
    found = []
    for end in ends:
        local = (back * bd.Location(end)).position
        found += [(local, face) for face in (0.0, thickness) if abs(local.Z - face) <= ON_FACE_M]
    return found


def _lead_openings(part: KitPart) -> list[bd.Face]:
    """The part's openings for a servo's lead, in its own plane: a hole (a fin's), or the notch up from a flat tail's
    root rib's lower edge, past that edge (`tail_lead_notch`)."""
    boxes = [wire.bounding_box() for wire in part.outline.inner_wires()]
    found = [circle_face(Hole(box.center().X, box.center().Y, LEAD_HOLE_M)) for box in boxes
             if abs(box.size.X - LEAD_HOLE_M) <= LEAD_SIZE_M and abs(box.size.Y - LEAD_HOLE_M) <= LEAD_SIZE_M]
    notch = lead_notch_face(part)
    return found if notch is None else [*found, notch]


def _section(rod: TubePart, part: KitPart, middle: bd.Vector) -> bd.Face:
    """The rod's outline where its axis crosses the part's face at `middle` (in the part's own frame): an ellipse,
    R across and R / cos(angle) along its slant. A lead that comes through the face from the rod's side meets all of
    it, for the rod is whole a little off the face (its end is cut square to its axis)."""
    axis = (part.location.inverse() * bd.Location(rod.axis)).position - (part.location.inverse()
                                                                         * bd.Location((0.0, 0.0, 0.0))).position
    radius, slant = 0.5 * rod.tube.od_m, math.hypot(axis.X, axis.Y)
    along = (axis.X / slant, axis.Y / slant, 0.0) if slant > 1e-12 else (1.0, 0.0, 0.0)
    plane = bd.Plane(origin=(middle.X, middle.Y, 0.0), x_dir=along, z_dir=(0.0, 0.0, 1.0))
    return bd.Face(bd.Wire([bd.Edge.make_ellipse(radius / abs(axis.Z), radius, plane)]))


def _area_m2(shapes: object) -> float:
    pieces = shapes if isinstance(shapes, list) else ([] if shapes is None else [shapes])
    return sum(piece.area for piece in pieces)


def covered_leads(layout: AircraftLayout, parts: Sequence[KitPart], tubes: Sequence[TubePart],
                  settings: FabricationSettings) -> list[Cover]:
    """Every tail rod whose end rests on a tail rib over the opening for its servo's lead (more of it than AREA_EPS_M2,
    a boolean's noise), with the area of it the rod stands over."""
    prefixes = tuple(f"{name}-" for surface in layout.tail_surfaces for _, name in tail_panels(surface))
    ribs = [(p, _lead_openings(p)) for p in parts if p.label.startswith(prefixes)]
    found: list[Cover] = []
    for rod in (t for t in tubes if t.label.startswith(ROD_PREFIXES)):
        for part, openings in ((p, o) for p, o in ribs if o):
            for middle, _ in _resting_ends(rod, part, settings):
                end = _section(rod, part, middle)
                for opening in openings:
                    covered = _area_m2(opening.intersect(end))
                    if covered > AREA_EPS_M2:
                        found += [(rod.label, part.label, covered)]
    return found


def _end_allowance_m3(rod: TubePart, part: KitPart, settings: FabricationSettings) -> float:
    """The wedge of an end of `rod` whose middle lies on one of `part`'s two faces, and the slab of its end as far as
    that middle may lie past the face (ON_FACE_M); nothing when neither end rests on one."""
    normal, origin = _normal(part), part.location.position
    thickness = settings.sheet_for(part.family).thickness_m
    ends = (rod.start_m, tuple(p + rod.length_m * a for p, a in zip(rod.start_m, rod.axis)))
    heights = [sum((p - o) * n for p, o, n in zip(end, origin, normal)) for end in ends]
    if not any(abs(h) <= ON_FACE_M or abs(h - thickness) <= ON_FACE_M for h in heights):
        return 0.0
    cos = abs(sum(a * n for a, n in zip(rod.axis, normal)))
    section = 0.25 * math.pi * (rod.tube.od_m**2 - rod.tube.id_m**2)
    return end_wedge_m3(rod.tube.od_m, rod.tube.id_m, cos) + section * ON_FACE_M / max(cos, 1e-9)


def _shared_m3(a: bd.Shape, b: bd.Shape) -> float:
    box_a, box_b = a.bounding_box(), b.bounding_box()
    sides = zip(box_a.min, box_a.max, box_b.min, box_b.max)
    if not all(lo_a < hi_b and lo_b < hi_a for lo_a, hi_a, lo_b, hi_b in sides):
        return 0.0
    common = a.intersect(b)
    pieces = common if isinstance(common, list) else ([] if common is None else [common])
    return sum(piece.volume for piece in pieces)


def tail_clashes(layout: AircraftLayout, parts: Sequence[KitPart], tubes: Sequence[TubePart],
                 settings: FabricationSettings) -> list[Clash]:
    """Every tail rod and tail rib or plate (`<panel>-...`) that share more wood than a resting end's wedge."""
    prefixes = tuple(f"{name}-" for surface in layout.tail_surfaces for _, name in tail_panels(surface))
    wood = [(p, part_solid(p, settings)) for p in parts if p.label.startswith(prefixes)]
    found: list[Clash] = []
    for rod in (t for t in tubes if t.label.startswith(ROD_PREFIXES)):
        solid = tube_solid(rod)
        for part, piece in wood:
            shared = _shared_m3(solid, piece)
            if shared > _end_allowance_m3(rod, part, settings) + CLASH_VOLUME_M3:
                found += [(rod.label, part.label, shared)]
    return found


def check_tail_clear(layout: AircraftLayout, parts: Sequence[KitPart], tubes: Sequence[TubePart],
                     settings: FabricationSettings) -> None:
    """Refuses the kit when a tail rod runs into a tail rib or plate (`tail_clashes`), naming both, or when its end
    stands over the hole for a servo's lead (`covered_leads`), naming both and the opening it leaves."""
    said = [f"{rod} runs into {part} ({volume * 1e9:.1f} mm^3), which has no hole for it"
            for rod, part, volume in tail_clashes(layout, parts, tubes, settings)]
    by_label = {part.label: part for part in parts}
    for rod, part, area in covered_leads(layout, parts, tubes, settings):
        kind = "notch" if lead_notch(by_label[part]) is not None else "hole"
        said += [f"{rod}'s end stands over the {kind} for the servo lead in {part}, {area * 1e6:.1f} mm^2 of it; "
                 f"the lead's three wires need all of its {LEAD_HOLE_M * 1e3:.0f} mm width, as nothing smaller is "
                 "recorded for them"]
    if said:
        raise KitUnavailable(f"the tail's rods and ribs: {'; '.join(said)}")
