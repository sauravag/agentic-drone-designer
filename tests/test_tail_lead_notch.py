"""A flat tail's servo lead reaches its servo through a notch in the root rib's lower edge (rb-tail, 2026-12-29).

The lead used to go through a 4 mm hole on the root rib's chord line, from the rib's inner face; but that face lies
against the boom, 0.005 to 0.24 mm off it round the hole on g1, so no lead could get there. Ruling of 2026-12-29: the
hole becomes a notch of its width, cut from the rib's lower edge up to where the hole was, round at the top. The lead
comes along the boom's lower flank, passes under the rib's lower edge, where the boom has curved away, and rises
into the notch. The lead is three 26 AWG wires side by side, a flat cable 3 x 1.3 mm by 1.3 mm
(`tail_lead_notch.LEAD_WIRE_BASIS`)."""

import math
from typing import Final

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME  # noqa: E402
from src.tools.fabrication import tail_clash, tail_joint  # noqa: E402
from src.tools.fabrication.kit import KitPart, TubePart, tube_solid  # noqa: E402
from src.tools.fabrication.rib_outline import Hole  # noqa: E402
from src.tools.fabrication.surface_holes import LEAD_HOLE_M  # noqa: E402
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from src.tools.fabrication.tubes import MIN_WEB_M, KitUnavailable, tail_boom_tube  # noqa: E402
from tests.pod_fixtures import closed_design, flat_kit  # noqa: E402
from tests.test_tail_spar_end_general import FAULT_M, PAIRS, _scaled, scaled_tail  # noqa: E402

WIRE_OD_M: Final[float] = 0.0013  # SDS Hobby's 26 AWG servo cable, each wire (`tail_lead_notch.LEAD_WIRE_BASIS`)
DEPTH_M: Final[float] = 1e-5  # the slice of the notch's opening the rod is measured in (`test_tail_lead_hole_clear`)
AREA_M2: Final[float] = 1e-10  # `tubes.AREA_EPS_M2`
EPS_M: Final[float] = 1e-6
STEP_M: Final[float] = 1e-5


def _up(part: KitPart) -> float:
    """+1 where the part's own +y points up in the aircraft, -1 where down."""
    way = (part.location * bd.Location((0.0, 1.0, 0.0))).position - part.location.position
    return 1.0 if way.Z > 0.0 else -1.0


def _tops(seats) -> dict[str, Hole]:
    """Where each root rib's notch ends at the top: the old lead hole's circle (`RibSeat.root_holes`)."""
    return {f"{s.name}-01": h for s in seats for h in s.ribs.root_holes if abs(h.diameter_m - LEAD_HOLE_M) <= EPS_M}


def _edge_y(rib: KitPart) -> float:
    """The rib's own y of its lowest point in the aircraft."""
    box = rib.outline.bounding_box()
    return box.min.Y if _up(rib) > 0.0 else box.max.Y


def _notch_face(rib: KitPart, top: Hole) -> bd.Face:
    """The notch as the ruling has it: the top's circle and a slot of its width down past the rib's lower edge."""
    r, low = 0.5 * top.diameter_m, _edge_y(rib) - _up(rib) * 0.002
    slot = bd.Face(bd.Wire.make_polygon([(top.x_m - r, top.y_m, 0.0), (top.x_m + r, top.y_m, 0.0),
                                         (top.x_m + r, low, 0.0), (top.x_m - r, low, 0.0)], close=True))
    return slot.fuse(bd.Face(bd.Wire.make_circle(r, bd.Plane(origin=(top.x_m, top.y_m, 0.0))))).clean().faces()[0]


def _is_wood(rib: KitPart, x: float, y: float) -> bool:
    return rib.outline.is_inside(bd.Vector(x, y, 0.0))


def _check_notch(rib: KitPart, top: Hole) -> None:
    """Cut from the lower edge up to the top's circle, round there, with wood beside it, above it and round every
    other hole of the rib, and no 4 mm hole left."""
    r, up, edge = 0.5 * top.diameter_m, _up(rib), _edge_y(rib)
    assert not any(abs(w.bounding_box().size.X - LEAD_HOLE_M) <= 1e-5 for w in rib.outline.inner_wires())
    for k in range(10):  # open all the way from the top's middle to the edge
        assert not _is_wood(rib, top.x_m, top.y_m + (edge - top.y_m) * k / 10.0), (rib.label, k)
    assert not _is_wood(rib, top.x_m, top.y_m + up * (r - EPS_M))  # round to the top of the circle
    assert _is_wood(rib, top.x_m, top.y_m + up * (r + MIN_WEB_M))  # MIN_WEB_M of wood above it
    for side in (-1.0, 1.0):
        assert _is_wood(rib, top.x_m + side * (r + 0.5 * MIN_WEB_M), top.y_m)
    notch = _notch_face(rib, top)
    for wire in rib.outline.inner_wires():
        assert notch.distance_to(wire) >= MIN_WEB_M - EPS_M, rib.label


def _covered_m2(rod: TubePart, rib: KitPart, top: Hole) -> float:
    """What of the notch's opening the rod stands over, from its side of the face (`test_tail_lead_hole_clear`)."""
    local = (rib.location.inverse() * bd.Location(rod.start_m)).position
    thickness = S.sheet_for(rib.family).thickness_m
    base = thickness if local.Z > 0.5 * thickness else -DEPTH_M
    past = 4.0 * rod.tube.od_m
    whole = TubePart(rod.label, rod.role, rod.tube, rod.length_m + past,
                     tuple(p - past * a for p, a in zip(rod.start_m, rod.axis)), rod.axis)
    prism = bd.Solid.extrude(_notch_face(rib, top).moved(bd.Location((0.0, 0.0, base))),
                             bd.Vector(0.0, 0.0, DEPTH_M)).moved(rib.location)
    common = tube_solid(whole).intersect(prism)
    pieces = common if isinstance(common, list) else ([] if common is None else [common])
    return sum(piece.volume for piece in pieces) / DEPTH_M


def _room_m(rib: KitPart, top: Hole, boom_od_m: float, boom_z_m: float, start_m: float) -> float:
    """At the rib's lower edge beside the notch: from the boom's surface to the rib's outer face, across the rib."""
    up, y = _up(rib), _edge_y(rib)
    while not _is_wood(rib, top.x_m - 0.5 * top.diameter_m - EPS_M, y + up * EPS_M):  # up to the edge beside it
        y += up * STEP_M
    low = (rib.location * bd.Location((top.x_m, y, 0.0))).position
    radius, dz = 0.5 * boom_od_m, low.Z - boom_z_m
    surface = math.sqrt(radius**2 - dz**2) if abs(dz) < radius else 0.0
    return start_m + S.sheet_for(rib.family).thickness_m - surface


def _check_kit(parts, tubes, seats, layout) -> None:
    ribs, rods, tops = {p.label: p for p in parts}, {t.label: t for t in tubes}, _tops(seats)
    boom = layout.tail_boom
    od = tail_boom_tube(boom, S).od_m
    for rod_label, rib_label in PAIRS:
        rib, top = ribs[rib_label], tops[rib_label]
        _check_notch(rib, top)
        assert _covered_m2(rods[rod_label], rib, top) <= AREA_M2, (rod_label, rib_label)
        start = next(s for s in seats if f"{s.name}-01" == rib_label).ribs.stations[0]
        assert _room_m(rib, top, od, boom.z_m, start) >= WIRE_OD_M, rib_label
    assert tail_clash.covered_leads(layout, parts, tubes, S) == []


def _seats(sizing, layout):
    airfoil = load_airfoil(TAIL_AIRFOIL_NAME)
    return tail_joint.seats(sizing, layout, airfoil, tail_spar_tubes(sizing, layout, airfoil, S), S)


def test_fault_m_s_root_ribs_have_the_notch():
    tail = scaled_tail(*FAULT_M)
    _check_kit(tail.ribs, tail.rods, _seats(_scaled(*FAULT_M)[0], tail.layout), tail.layout)


def test_g1_s_root_ribs_have_the_notch(g1_kit, g1_kit_inputs):
    layout = g1_kit_inputs[0]
    _check_kit(g1_kit.parts, g1_kit.tubes, _seats(closed_design("g1")[0], layout), layout)


def test_g1_hand_s_root_ribs_have_the_notch():
    built = flat_kit("g1_hand")
    _check_kit(built.kit.parts, built.kit.tubes, _seats(built.sizing, built.layout), built.layout)


def test_the_lead_fits_the_notch():
    """The flat cable, three wires side by side, passes the notch's width."""
    from src.tools.fabrication import tail_lead_notch  # noqa: PLC0415

    assert tail_lead_notch.LEAD_WIRE_OD_M == WIRE_OD_M and tail_lead_notch.LEAD_WIRES == 3
    assert tail_lead_notch.LEAD_WIRES * WIRE_OD_M <= LEAD_HOLE_M
    assert "SDS Hobby" in tail_lead_notch.LEAD_WIRE_BASIS and "2019" in tail_lead_notch.LEAD_WIRE_BASIS


def test_the_lead_s_path_under_the_rib_is_open_by_construction():
    """Review A-M1: under the rib's lower edge the cable lies between the boom and the rib's outer face, the gap from
    the rib's inner face to the boom (0 or more) and the rib's own thickness: 1.5 mm at least, more than the cable's
    1.3 mm. A check of that room could never fail, so the kit has none."""
    from src.tools.fabrication import tail_lead_notch  # noqa: PLC0415

    assert S.sheet_for("rib").thickness_m >= tail_lead_notch.LEAD_WIRE_OD_M
    assert not hasattr(tail_lead_notch, "check_room") and not hasattr(tail_lead_notch, "room_m")


@pytest.mark.parametrize("rod_label, rib_label", PAIRS)
def test_a_spar_end_over_the_notch_is_refused(rod_label, rib_label):
    from src.tools.fabrication import tail_lead_notch  # noqa: PLC0415

    tail = scaled_tail(*FAULT_M)
    rib = next(p for p in tail.ribs if p.label == rib_label)
    rod = next(r for r in tail.rods if r.label == rod_label)
    top = tail_lead_notch.lead_notch(rib)
    assert top is not None
    local = (rib.location.inverse() * bd.Location(rod.start_m)).position
    there = (rib.location * bd.Location((top.x_m, top.y_m - _up(rib) * 0.002, local.Z))).position
    move = there - bd.Vector(*rod.start_m)
    moved = TubePart(rod.label, rod.role, rod.tube, rod.length_m,
                     tuple(p + d for p, d in zip(rod.start_m, (move.X, move.Y, move.Z))), rod.axis)
    rods = tuple(moved if r.label == rod_label else r for r in tail.rods)
    with pytest.raises(KitUnavailable, match=f"{rod_label}'s end stands over the notch for the servo lead in "
                                             f"{rib_label}"):
        tail_clash.check_tail_clear(tail.layout, tail.ribs, rods, S)


def test_the_sheet_runs_the_lead_under_the_rib_and_up_into_the_notch():
    note = next(n for n in flat_kit("g1_hand").kit.notes if n.startswith("The tail on the boom"))
    assert "through the 4 mm hole in the root rib to its servo" not in note
    assert "The leads of HR and HL run along the boom's lower flank, under the root rib's lower edge and up into the " \
           "notch in it, to their servos." in note
    assert "The lead of V goes through the 4 mm hole in its root rib to its servo." in note  # the fin stands clear
