"""Whether a flat pod's tail ribs and plates share wood with the tail's rods (SI, aircraft frame), on the parts as cut.

Each panel's spar, the rod in its bore and the pins go right through the boom and through the root ribs and plates
(`tail_joint`); every rib they cross has a hole for them. A rod that runs into a rib or plate without a hole could not
be built as drawn: the kit is refused, naming both.

One overlap is no clash: a rod whose square-cut end rests on a face (the tailplane spar that ends on the other half's
root rib, `tail_joint.far_end_m`) and slants to it has half its end past its middle (`end_wedge_m3`), r sin(angle) proud
at most (0.12 mm on g1's 4 mm rod). The build sheet has the builder file that end flush before the root rib goes on
(`tail_words`), so the wedge is not in the aircraft as built.

Not checked here: rods against rods, which `tail_joint._spread` keeps apart in the boom by its own gaps (APART_M,
WALL_M); and rods against the boom, which they go right through by design, in holes drilled by hand as the build sheet
says (`tail_words.tail_note`), not cut in the kit's tube."""

import math
from typing import Final, Sequence

import build123d as bd

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.kit import KitPart, TubePart, part_solid, tube_solid
from src.tools.fabrication.tail_measure import PIN_PREFIX, PLUG_PREFIX, SPAR_PREFIX
from src.tools.fabrication.tail_parts import tail_panels
from src.tools.fabrication.tubes import KitUnavailable

CLASH_VOLUME_M3: Final[float] = 1e-12  # as `build_kit`'s: solids sharing more than this volume intersect
ON_FACE_M: Final[float] = 1e-6  # a rod's end this close to a face rests on it: `tail_joint` ends it on the rib's
# face as built (`_opposite_face_m`), so all that is left is round-off, far less
ROD_PREFIXES: Final[tuple[str, ...]] = (SPAR_PREFIX, PIN_PREFIX, PLUG_PREFIX)

Clash = tuple[str, str, float]  # (rod, part, volume shared, m^3)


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
    """Refuses the kit when a tail rod runs into a tail rib or plate (`tail_clashes`), naming both."""
    found = tail_clashes(layout, parts, tubes, settings)
    if found:
        said = "; ".join(f"{rod} runs into {part} ({volume * 1e9:.1f} mm^3), which has no hole for it"
                         for rod, part, volume in found)
        raise KitUnavailable(f"the tail's rods and ribs: {said}")
