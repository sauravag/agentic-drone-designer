"""Task 5: fittings (component trays, the cruise-motor plate, boom clamps and lift-motor plates) and splitting parts
longer than the bed (dovetail pieces and doublers)."""

import dataclasses
import logging
import math
import re

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.fabrication.fittings import (
    DOVETAIL_DEPTH_M,
    DOVETAIL_FLARE_M,
    DOVETAIL_NECK_M,
    SPLIT_SEARCH_M,
    boom_parts,
    component_plates,
    cruise_motor_plate,
    join_notes,
    split_to_bed,
)
from src.tools.fabrication.fuselage_parts import fuselage_parts
from src.tools.fabrication.kit import KitPart, KitUnavailable
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.fabrication.tubes import NO_PLATE_LOADS, boom_tube
from src.tools.fabrication.wing_parts import (MIN_RIB_SPACING_M, RIB_CLAMP_MARGIN_M, RibKeepOut, clear_servo_y,
                                              clear_rib_stations, panel_rib_stations, socket_axis_m,
                                              wing_rib_stations, wing_ribs)
from tests.cad_helpers import hole_centre, part_solid, real_components, ribs_by_label
from tests.test_fabrication_fuselage import (
    _assert_no_intersections,
    )

TOL_M = 1e-6
SPLIT_CLEAR_M = 0.003
USABLE_W_M, USABLE_H_M = DEFAULT_FABRICATION.usable_bed_m
MOTOR_SLOT_RADII_M = (0.008, 0.0125)  # 16 / 25 mm bolt circles bound the slots


def _plate(width_m: float, height_m: float, holes=(), label: str = "C-9", family: str = "crutch") -> KitPart:
    face = rect_face(0.0, 0.0, width_m, height_m)
    if holes:
        face = face.cut(*(circle_face(h) for h in holes)).faces()[0]
    return KitPart(label, family, face, bd.Location((0.1, 0.0, -0.0015)))


def _pieces(parts):
    return [p for p in parts if "-D" not in p.label]


def _doublers(parts):
    return [p for p in parts if "-D" in p.label]


def _fits_bed(face: bd.Face) -> bool:
    box = face.bounding_box()
    w, h = box.max.X - box.min.X, box.max.Y - box.min.Y
    return (w <= USABLE_W_M and h <= USABLE_H_M) or (h <= USABLE_W_M and w <= USABLE_H_M)


def test_dovetail_constants_are_the_brief_values():
    assert (SPLIT_SEARCH_M, DOVETAIL_NECK_M, DOVETAIL_FLARE_M, DOVETAIL_DEPTH_M) == (0.06, 0.010, 0.016, 0.012)


def test_part_that_fits_is_untouched():
    part = _plate(0.2, 0.1)
    assert split_to_bed(part, DEFAULT_FABRICATION) == (part,)


def test_long_crutch_splits_into_pieces_that_fit():
    parts = split_to_bed(_plate(1.4, 0.12), DEFAULT_FABRICATION)
    pieces = _pieces(parts)
    assert [p.label for p in pieces] == ["C-9a", "C-9b", "C-9c"]
    assert [p.label for p in _doublers(parts)] == ["C-9-D1", "C-9-D2"]
    assert all(_fits_bed(p.outline) for p in parts)
    assert all(p.family == "crutch" for p in parts)


def test_tall_part_splits_along_its_long_axis():
    pieces = _pieces(split_to_bed(_plate(0.12, 1.4), DEFAULT_FABRICATION))
    assert len(pieces) == 3 and all(_fits_bed(p.outline) for p in pieces)
    assert all(p.outline.bounding_box().max.Y - p.outline.bounding_box().min.Y < 0.6 for p in pieces)


def test_split_pieces_area_plus_dovetails_conserves_area():
    part = _plate(1.4, 0.12)
    pieces = _pieces(split_to_bed(part, DEFAULT_FABRICATION))
    assert sum(p.area_m2 for p in pieces) == pytest.approx(part.area_m2, abs=1e-9)
    assert all(p.location == part.location for p in pieces)  # pieces sit side by side as cut


def test_split_avoids_holes():
    holes = [Hole(1.4 / 3.0, 0.06, 0.01), Hole(2.8 / 3.0 + 0.012, 0.06, 0.01), Hole(0.7, 0.03, 0.008)]
    part = _plate(1.4, 0.12, holes)
    pieces = _pieces(split_to_bed(part, DEFAULT_FABRICATION))
    assert sum(len(p.outline.inner_wires()) for p in pieces) == len(holes)  # no hole was cut open
    for p in pieces:
        for hole in p.outline.inner_wires():
            assert hole.distance_to(p.outline.outer_wire()) >= SPLIT_CLEAR_M - TOL_M, p.label


def test_doubler_is_glued_on_one_face_across_the_joint():
    part = _plate(1.4, 0.12)
    parts = split_to_bed(part, DEFAULT_FABRICATION)
    pieces, doublers = _pieces(parts), _doublers(parts)
    t = DEFAULT_FABRICATION.sheet_for("crutch").thickness_m
    for k, d in enumerate(doublers):
        assert d.family == part.family
        assert d.location.position.Z == pytest.approx(part.location.position.Z + t, abs=1e-12)  # on the +z face
        for p in pieces[k:k + 2]:  # it laps over both pieces it joins
            common = p.outline.intersect(d.outline)
            assert sum(f.area for f in common.faces()) > 0.0
    solids = [(p.label, part_solid(p, DEFAULT_FABRICATION)) for p in parts]
    _assert_no_intersections(solids)


def test_part_wider_than_the_bed_is_unavailable():
    with pytest.raises(KitUnavailable):
        split_to_bed(_plate(0.5, 0.5), DEFAULT_FABRICATION)


def test_join_notes_name_both_pieces_and_the_station():
    parts = split_to_bed(_plate(1.4, 0.12), DEFAULT_FABRICATION)
    notes = join_notes(parts)
    assert len(notes) == 2
    assert notes[0].startswith("C-9a + C-9b") and "C-9-D1" in notes[0] and "x = " in notes[0]
    assert join_notes((_plate(0.2, 0.1),)) == ()


def test_part_with_no_clear_joint_is_unavailable():
    holes = [Hole(0.01 + 0.02 * k, 0.06, 0.008) for k in range(70)]  # a hole every 20 mm along the whole part
    with pytest.raises(KitUnavailable, match="C-9 cannot be split"):
        split_to_bed(_plate(1.4, 0.12, holes), DEFAULT_FABRICATION)



def _no_whole_piece_search(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("the K-50 whole-piece joint search ran for a reference crutch the equal-pitch window splits")


def test_g1_crutch_fits_the_bed_whole(kit_designs, g1_kit_inputs):
    """Task 16 (rewritten): on g1's flat kit the crutch fits the bed whole, and splitting leaves it whole. (On the round
    pod it was split; the split itself is tested on plain plates above, `test_long_crutch_splits_into_pieces_that_fit`.)"""
    layout, _, spar, settings = g1_kit_inputs
    parts = fuselage_parts(layout, spar, real_components(kit_designs, "g1", layout), settings,
                           loads=NO_PLATE_LOADS)
    crutch = ribs_by_label(parts)["C-1"]
    assert _fits_bed(crutch.outline)
    assert len(_pieces(split_to_bed(crutch, settings))) == 1


def _tail_vertices(face: bd.Face, tip_x: float, cut_x: float) -> list[tuple[float, float]]:
    return sorted((round(v.X, 9), round(v.Y, 9)) for v in face.outer_wire().vertices()
                  if abs(v.X - tip_x) < 1e-9 or (abs(v.X - cut_x) < 1e-9 and 0.0 < v.Y < 0.12))


def test_pieces_interlock_with_the_brief_dovetail():
    part = _plate(1.4, 0.12)
    a, b, *_ = _pieces(split_to_bed(part, DEFAULT_FABRICATION))
    tip = a.outline.bounding_box().max.X
    cut = tip - DOVETAIL_DEPTH_M
    assert abs(cut - 1.4 / 3.0) <= SPLIT_SEARCH_M + 1e-9
    tail = _tail_vertices(a.outline, tip, cut)
    neck = [y for x, y in tail if abs(x - cut) < 1e-9]
    flare = [y for x, y in tail if abs(x - tip) < 1e-9]
    assert len(neck) == 2 and len(flare) == 2
    assert neck[1] - neck[0] == pytest.approx(0.010, abs=1e-9)
    assert flare[1] - flare[0] == pytest.approx(0.016, abs=1e-9)
    assert sum(neck) / 2 == pytest.approx(sum(flare) / 2, abs=1e-9)  # symmetric tail
    socket = _tail_vertices(b.outline, tip, cut)
    flat = [c for v in tail for c in v]
    assert [c for v in socket for c in v] == pytest.approx(flat, abs=1e-9)  # b carries the same tail (no straight cut)


# ------------------------------------------------------------------------------------- component trays ---
def _avionics(layout) -> PlacedComponent:
    """An avionics box on the axis, just aft of the test battery."""
    x = socket_axis_m(layout, 0.0)[0] + 0.12
    return PlacedComponent("avionics_tray", "box", 0.3, (0.08, 0.06, 0.03), (x, 0.0, -0.01))


def test_one_tray_per_internal_component_directly_under_it(g1_kit_inputs, kit_designs):
    layout, _, _, settings = g1_kit_inputs
    avionics = _avionics(layout)
    placed = (*real_components(kit_designs, "g1", layout, (avionics,)), avionics)
    trays = ribs_by_label(component_plates(placed, layout, settings))
    internal = [c for c in placed if c.is_internal]
    assert sorted(trays) == sorted(f"P-{c.name}" for c in internal)
    t = settings.sheet_for("plate").thickness_m
    for c in internal:
        tray = trays[f"P-{c.name}"]
        box = part_solid(tray, settings).bounding_box()
        lx, ly, lz = c.size_m
        assert tray.family == "plate"
        assert box.max.Z == pytest.approx(c.center_m[2] - lz / 2, abs=1e-9)
        assert box.min.Z == pytest.approx(c.center_m[2] - lz / 2 - t, abs=1e-9)
        assert box.max.X - box.min.X == pytest.approx(lx + COMPONENT_GAP_M, abs=1e-9)
        assert box.max.Y - box.min.Y <= ly + COMPONENT_GAP_M + 1e-9


# Task 7: saved g1_hand replaces saved g2, whose kit refuses at WR-01 (its pin sits on its socket at 20 % chord)
def test_tray_thicker_than_half_the_gap_is_unavailable(g1_kit_inputs, kit_designs):
    layout, _, _, settings = g1_kit_inputs
    thick = [s.model_copy(update={"thickness_m": 0.006}) for s in settings.sheets]
    # the battery's tray is checked first (Task 11c: saved g1 carries the external Raptor, so no payload tray inside).
    # Task 16 (flat kit): the flat kit's parts as the closure places them carry the battery group, tray P-battery_group
    with pytest.raises(KitUnavailable, match=r"P-battery_group: a 6\.0 mm tray does not fit"):
        component_plates(real_components(kit_designs, "g1", layout), layout,
                         settings.model_copy(update={"sheets": tuple(thick)}))


def test_tray_hitting_another_component_is_unavailable(g1_kit_inputs, kit_designs):
    layout, _, _, settings = g1_kit_inputs
    # Task 16 (flat kit): the battery group of the flat kit's parts as the closure places them (was the third part)
    battery = next(c for c in real_components(kit_designs, "g1", layout) if c.name == "battery_group")
    below = PlacedComponent("gps", "box", 0.05, (0.03, 0.03, 0.02),
                            (battery.center_m[0], 0.0, battery.center_m[2] - battery.size_m[2] / 2 - 0.011))
    with pytest.raises(KitUnavailable, match="P-battery_group.*gps"):
        component_plates((battery, below), layout, settings)


# ------------------------------------------------------------------------------------------ motor plates ---
def _slot_and_hole_counts(face: bd.Face) -> tuple[int, int]:
    wires = face.inner_wires()
    holes = [w for w in wires if len(w.edges()) == 1]
    return len(wires) - len(holes), len(holes)


def _assert_motor_pattern(plate: KitPart) -> None:
    slots, holes = _slot_and_hole_counts(plate.outline)
    assert (slots, holes) == (4, 1), plate.label
    centre = [w for w in plate.outline.inner_wires() if len(w.edges()) == 1][0]
    assert 2.0 * centre.edges()[0].radius == pytest.approx(0.003, abs=TOL_M)
    for w in plate.outline.inner_wires():
        if len(w.edges()) == 1:
            continue
        origin = hole_centre(centre)
        ends = [e.arc_center for e in w.edges() if e.geom_type == bd.GeomType.CIRCLE]  # bolt positions
        reach = sorted(round(math.hypot(p.X - origin.X, p.Y - origin.Y), 9) for p in ends)
        assert reach == pytest.approx(list(MOTOR_SLOT_RADII_M), abs=TOL_M)


def test_no_cruise_motor_gives_no_motor_plate(g1_kit_inputs):
    layout, _, _, settings = g1_kit_inputs
    assert cruise_motor_plate((), layout, settings) == ()


# ------------------------------------------------- booms (Task 16: the lift-boom kit tests on round g2 retired) ---
def test_fixed_wing_has_no_boom_clamps(g1_kit_inputs):
    layout, _, spar, settings = g1_kit_inputs
    parts, tubes = boom_parts(layout, spar, settings)
    assert not [p for p in parts if p.label.startswith(("BC-", "MP-"))]
    assert not [t for t in tubes if t.role == "lift_boom"]
    (tail,) = [t for t in tubes if t.role == "tail_boom"]
    assert tail.tube == boom_tube(layout.tail_boom.diameter_m, settings)
    assert tail.start_m == pytest.approx((layout.tail_boom.x_start_m, 0.0, layout.tail_boom.z_m))
    assert tail.length_m == pytest.approx(layout.tail_boom.length_m)


def test_join_notes_ignore_labels_that_merely_contain_d():
    part = _plate(1.4, 0.12, label="X-Dummy")
    notes = join_notes(split_to_bed(part, DEFAULT_FABRICATION))
    assert len(notes) == 2 and notes[0].startswith("X-Dummya + X-Dummyb")


def test_narrow_neck_far_from_the_joint_still_splits():
    """A 3 mm neck near one end must not stop the doubler at the joint (only the band region is inset)."""
    face = rect_face(0.0, 0.0, 1.4, 0.12).cut(rect_face(0.05, 0.003, 0.07, 0.2)).faces()[0]
    part = KitPart("C-9", "crutch", face, bd.Location((0.1, 0.0, -0.0015)))
    parts = split_to_bed(part, DEFAULT_FABRICATION)
    assert len(_pieces(parts)) == 3 and len(_doublers(parts)) == 2


# ------------------------------------------------------------------- wing ribs clear the lift-boom clamps ---
def test_rib_inside_a_clamp_zone_moves_to_the_outboard_edge():
    moved = clear_rib_stations((0.1, 0.3, 0.5, 0.7), (RibKeepOut(0.49, 0.03),), semi_span_m=0.8)
    assert moved == pytest.approx((0.1, 0.3, 0.52 + RIB_CLAMP_MARGIN_M, 0.7))


def test_tip_rib_inside_a_clamp_zone_moves_inboard():
    moved = clear_rib_stations((0.2, 0.4, 0.6, 0.8), (RibKeepOut(0.79, 0.03),), semi_span_m=0.8)
    assert moved == pytest.approx((0.2, 0.4, 0.6, 0.76 - RIB_CLAMP_MARGIN_M))


def test_rib_moves_inboard_when_the_outboard_edge_is_in_another_zone():
    zones = (RibKeepOut(0.49, 0.03), RibKeepOut(0.56, 0.05))
    moved = clear_rib_stations((0.1, 0.3, 0.5, 0.7), zones, semi_span_m=0.8)
    assert moved == pytest.approx((0.1, 0.3, 0.46 - RIB_CLAMP_MARGIN_M, 0.7))


def test_rib_moves_inboard_when_outboard_would_crowd_the_next_rib():
    moved = clear_rib_stations((0.1, 0.3, 0.5, 0.7), (RibKeepOut(0.56, 0.065),), semi_span_m=0.8)
    assert moved == pytest.approx((0.1, 0.3, 0.4945, 0.7))
    assert min(b - a for a, b in zip(moved, moved[1:])) >= MIN_RIB_SPACING_M


def test_rib_with_no_clear_spaced_station_is_dropped_with_a_warning(caplog):
    with caplog.at_level(logging.WARNING):
        moved = clear_rib_stations((0.1, 0.3, 0.5, 0.7), (RibKeepOut(0.5, 0.15),), semi_span_m=0.8)
    assert moved == (0.1, 0.3, 0.7)
    assert "rib dropped" in caplog.text


def test_a_dropped_rib_renumbers_the_ribs_and_places_the_servo_bay_from_the_rest(g1_kit_inputs):
    """Documented behaviour: labels stay contiguous (WR-01..WR-n-1) and the servo bay follows the remaining ribs (clear
    of them, `clear_servo_y`). Task 16: on g1's flat kit (it was saved g1_hand's round kit)."""
    layout, airfoil, spar, settings = g1_kit_inputs
    nominal = wing_rib_stations(spar, layout.wing.semi_span_m)
    reduced = (*nominal[:3], *nominal[4:])
    ribs = wing_ribs(layout, airfoil, dataclasses.replace(spar, rib_stations_m=reduced), settings)
    by = ribs_by_label(ribs)
    labels = sorted(label for label in by if re.fullmatch(r"WR-\d\d", label))
    assert labels == [f"WR-{i:02d}" for i in range(1, len(reduced) + 1)]
    offset = by["WR-02"].location.position.Y - reduced[1]
    assert by["WR-04"].location.position.Y - offset == pytest.approx(reduced[3], abs=1e-9)
    assert by["WR-SV"].location.position.Y == pytest.approx(clear_servo_y(reduced, layout.wing, settings), abs=1e-9)


def test_root_rib_never_moves():
    moved = clear_rib_stations((0.1, 0.3), (RibKeepOut(0.1, 0.03),), semi_span_m=0.8)
    assert moved[0] == 0.1


def test_fixed_wing_rib_stations_are_the_nominal_pitch(g1_kit_inputs):
    layout, _, spar, _ = g1_kit_inputs
    assert wing_rib_stations(spar, layout.wing.semi_span_m) == panel_rib_stations(spar.joint_y_m,
                                                                                  layout.wing.semi_span_m)
