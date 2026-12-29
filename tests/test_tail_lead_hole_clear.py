"""No flat tail spar's end may stand over the other half's servo-lead hole (rb-tail, 2026-12-29).

Each root rib has a 4 mm hole for its servo's lead, right ahead of its root plate (`tail_joint._lead_hole`); the lead
comes along the boom and goes through it from the rib's inner face, the face that lies against the boom. The other
half's spar ends on that face (`tail_joint._opposite_face_m`), at its own place along the boom (`_spread`), which can
be where the hole is: on g1's kit TS-HR's 4 mm end stood 2.2 mm from the middle of HL-01's lead hole and covered a
third of it; on g1_hand TS-HR's 10 mm end covered all of it. Nothing records a size for the lead's three 26 AWG wires
smaller than the hole cut for them (`surface_holes.LEAD_HOLE_M`), so the whole hole has to stay open."""

import dataclasses
from typing import Final, Sequence

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.fabrication import tail_clash  # noqa: E402
from src.tools.fabrication.kit import KitPart, TubePart, tube_solid  # noqa: E402
from src.tools.fabrication.surface_holes import LEAD_HOLE_M  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402
from tests.pod_fixtures import flat_kit  # noqa: E402
from tests.test_tail_spar_end_general import FAULT_M, PAIRS, scaled_tail  # noqa: E402

SIZE_M: Final[float] = 1e-5  # a hole this close to LEAD_HOLE_M across is the lead's (`tail_measure.has_lead_hole`)
DEPTH_M: Final[float] = 1e-5  # the slice of the hole's opening the rod is measured in, on the rod's side of the face
AREA_M2: Final[float] = 1e-10  # `tubes.AREA_EPS_M2`: a boolean's noise
def _lead_holes(rib: KitPart) -> list[tuple[float, float]]:
    """(x, y) of each lead hole's middle in the rib's own plane."""
    found = []
    for wire in rib.outline.inner_wires():
        box = wire.bounding_box()
        if abs(box.size.X - LEAD_HOLE_M) <= SIZE_M and abs(box.size.Y - LEAD_HOLE_M) <= SIZE_M:
            found += [(box.center().X, box.center().Y)]
    return found


def _covered_m2(rod: TubePart, rib: KitPart) -> float:
    """How much of the opening of the rib's lead hole the rod stands over where its axis crosses the face it ends on
    (a solid boolean, not `tail_clash`'s own figure): the rod carried on through the face, so that its whole outline
    is there and not the half its square end leaves at the face, against the hole's circle carried DEPTH_M out of the
    face on the rod's side; the volume over that depth."""
    local = (rib.location.inverse() * bd.Location(rod.start_m)).position
    thickness = S.sheet_for(rib.family).thickness_m
    is_far = local.Z > 0.5 * thickness  # the rod rests on the face at the slab's far side
    base = thickness if is_far else -DEPTH_M
    past = 4.0 * rod.tube.od_m
    whole = dataclasses.replace(rod, start_m=tuple(p - past * a for p, a in zip(rod.start_m, rod.axis)),
                                length_m=rod.length_m + past)
    total = 0.0
    for x, y in _lead_holes(rib):
        disk = bd.Face(bd.Wire.make_circle(0.5 * LEAD_HOLE_M, bd.Plane(origin=(x, y, base))))
        prism = bd.Solid.extrude(disk, bd.Vector(0.0, 0.0, DEPTH_M)).moved(rib.location)
        common = tube_solid(whole).intersect(prism)
        pieces = common if isinstance(common, list) else ([] if common is None else [common])
        total += sum(piece.volume for piece in pieces) / DEPTH_M
    return total


def _check(parts: Sequence[KitPart], rods: Sequence[TubePart]) -> None:
    parts = {p.label: p for p in parts}
    rods = {r.label: r for r in rods}
    for rod_label, rib_label in PAIRS:
        rib = parts[rib_label]
        assert len(_lead_holes(rib)) == 1, rib_label  # each root rib keeps its lead's hole
        assert _covered_m2(rods[rod_label], rib) <= AREA_M2, (rod_label, rib_label)


def test_fault_m_s_spars_leave_the_lead_holes_open():
    tail = scaled_tail(*FAULT_M)
    _check(tail.ribs, tail.rods)
    assert tail_clash.covered_leads(tail.layout, tail.ribs, tail.rods, S) == []


def test_g1_s_spars_leave_the_lead_holes_open(g1_kit, g1_kit_inputs):
    _check(g1_kit.parts, g1_kit.tubes)
    assert tail_clash.covered_leads(g1_kit_inputs[0], g1_kit.parts, g1_kit.tubes, S) == []


def test_g1_hand_s_spars_leave_the_lead_holes_open():
    built = flat_kit("g1_hand")
    _check(built.kit.parts, built.kit.tubes)
    assert tail_clash.covered_leads(built.layout, built.kit.parts, built.kit.tubes, S) == []


def _over_the_hole(tail, rod_label: str, rib_label: str) -> tuple[TubePart, ...]:
    """The tail's rods with `rod_label`'s far end moved, along the rib's face, to the middle of the rib's lead hole."""
    rib = next(p for p in tail.ribs if p.label == rib_label)
    rod = next(r for r in tail.rods if r.label == rod_label)
    local = (rib.location.inverse() * bd.Location(rod.start_m)).position
    (x, y), = _lead_holes(rib)
    there = (rib.location * bd.Location((x, y, local.Z))).position
    move = there - bd.Vector(*rod.start_m)
    moved = dataclasses.replace(rod, start_m=tuple(p + d for p, d in zip(rod.start_m, (move.X, move.Y, move.Z))))
    return tuple(moved if r.label == rod_label else r for r in tail.rods)


@pytest.mark.parametrize("rod_label, rib_label", PAIRS)
def test_a_spar_end_over_a_lead_hole_is_refused_naming_both_and_the_opening_left(rod_label, rib_label):
    tail = scaled_tail(*FAULT_M)
    rods = _over_the_hole(tail, rod_label, rib_label)
    rib = next(p for p in tail.ribs if p.label == rib_label)
    assert _covered_m2(next(r for r in rods if r.label == rod_label), rib) > AREA_M2
    found = tail_clash.covered_leads(tail.layout, tail.ribs, rods, S)
    assert [(rod, part) for rod, part, _ in found] == [(rod_label, rib_label)]
    assert 0.0 <= found[0][2] < 1e-9  # a 4 mm rod's end on the 4 mm hole's middle: nothing of it left open
    with pytest.raises(KitUnavailable, match=f"{rod_label}'s end stands over the hole for the servo lead in "
                                             f"{rib_label}"):
        tail_clash.check_tail_clear(tail.layout, tail.ribs, rods, S)
