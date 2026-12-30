"""Task 6: the kit's purchase quantities (`kit/quantities.json`) from the saved g1 kit and its nesting."""

import dataclasses
import json
import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.kit_files import KIT_SUBDIR, QUANTITIES_FILE
from src.schemas.kit_quantities import KitQuantities
from src.tools.cost.kit_pricing import kit_lines, read_kit_quantities
from src.tools.cost.price_list import default_price_list
from src.tools.cost import CostEstimateError
from src.tools.fabrication.kit_export import export_kit, remove_kit_files
from src.tools.fabrication.kit_quantities import OVERWRAP_LAP_SIDES, kit_quantities
from src.tools.fabrication.nesting import nest
from tests.cad_helpers import _build

S = DEFAULT_FABRICATION


@pytest.fixture(scope="module")
def kit(kit_designs, g1_kit_inputs):
    return _build(kit_designs, g1_kit_inputs, "g1")


def test_g1_kit_quantities_match_its_nesting(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
    # Payload placement Phase A (Tasks 3-4) made it 3 sheets (the 1 kg internal payload grew the pod to 1.040 m);
    # Task 11c: saved g1 carries the external NextVision Raptor (3.06 kg), so two 3 mm sheets again
    assert {s.stock: s.nested_sheets for s in q.sheets}["Birch ply 3 mm"] == 2
    assert sum(t.length_m for t in q.tubes) == pytest.approx(sum(t.length_m for t in kit.tubes))
    assert (q.bed_width_m, q.bed_height_m) == (S.bed_width_m, S.bed_height_m)


def test_g1_areas_strips_and_overwrap(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
    wrap = kit.overwrap
    assert q.film_m2 == pytest.approx(kit.film_area_m2)
    assert q.overwrap_m2 == pytest.approx(wrap.layers * math.pi * wrap.od_m * OVERWRAP_LAP_SIDES * wrap.lap_m)
    assert q.overwrap_g_m2 == S.overwrap_cloth_g_m2
    assert sum(a.area_m2 for a in q.balsa_sheets) == pytest.approx(kit.fuselage_cover_area_m2 + kit.dbox_area_m2)
    assert sum(s.length_m for s in q.strips) == pytest.approx(sum(s.length_m for s in kit.linear))
    assert q.foam == ()  # a built-up kit has no foam


def test_equal_thickness_balsa_areas_are_one_stock(kit):
    # the kit's D-box sheet is the ladder thickness its spar was stiffened with, not a setting
    boxed = dataclasses.replace(kit, spar=dataclasses.replace(kit.spar, dbox_thickness_m=S.fuselage_cover_thickness_m))
    q = kit_quantities(boxed, S, nest(kit.parts, S))
    (merged,) = q.balsa_sheets
    assert merged.area_m2 == pytest.approx(kit.fuselage_cover_area_m2 + kit.dbox_area_m2)


def test_g1_sheet_use_carries_the_largest_part_sides(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
    assert all(s.part_long_m and s.part_short_m and s.part_short_m <= s.part_long_m for s in q.sheets)
    assert all(max(s.part_long_m, s.part_short_m) <= max(S.bed_width_m, S.bed_height_m) for s in q.sheets)


def test_g1_kit_lines_with_the_default_price_list(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
    lines = {ln.label: ln for ln in kit_lines(q, default_price_list())}
    # Task 11 (ruling C-21) priced the rod 3 mm, tube 40x36 and the LE/TE strips. Task 11c: the 2 mm fallback pin rod
    # (saved g1 on the Raptor) had no sourced price row. Task 16 re-pin (flat kit): the flat g1 takes the 3 mm stock pin
    # rod, and its 25x23 mm tail boom tube is the one line with no sourced price row ("no estimate")
    assert [ln.label for ln in lines.values() if not ln.is_priced] == ["Carbon tube 25x23 mm"]
    assert all(ln.group == "airframe" and ln.cost_basis in (None, "kit") for ln in lines.values())
    # Task 7: g1's anti-rotation pins moved to the 3 mm rod (K-42), so the 4 mm rod line shrank to its other uses
    # Task 17 re-pin: 0.264260 m x 4.31 USD/m -> 0.392588 m (1.13896 -> 1.69205 USD). Task 10's tail flutter moves
    # saved g1's htail spar from the 3 mm to the 4 mm rod and its fin from the 4 mm rod to a 6x4 tube (Task 6 moved
    # it 1.1390 -> 1.1169 first); measured, task17-logs/full2/shard_ar.log. Master merge: saved g1 on the Raptor (Task
    # 11c: the 4 mm rod its outboard spar step, 0.3288 m x 4.31 on master) at root x1.06 under the gust and the flutter
    # tails: 0.503541 m x 4.31 USD/m (measured, merge-logs/batch2.log). Task 16 re-pin (flat kit): the flat g1's 4 mm
    # rod (its tail spars, the fin's joint and its outboard spar step) 2.170262 -> 2.073735 USD (measured 2026-12-29)
    # Task 17a (the one regeneration, 2026-12-30; the tail's pin from the shared servo record): 2.073735 -> 2.061398
    assert lines["Carbon rod 4 mm"].cost_low_usd == pytest.approx(2.0613984886920225)
    assert lines["Carbon rod 3 mm"].is_priced
    assert lines["Glue allowance"].cost_low_usd == pytest.approx(27.78)


def test_epp_foam_is_grouped_by_kind():
    """Task 16: on g1_epp_hand's flat test pod with its foam blocks (`pod_fixtures`; was the round EPP pusher's kit, which
    no longer builds)."""
    kit = _flat_foam_kit()
    q = kit_quantities(kit, S, nest(kit.parts, S))
    assert {u.kind for u in q.foam} >= {"panel", "nose_block", "belly_pad"}  # the foam of wing, tail and pod blocks
    for use in q.foam:
        assert use.volume_m3 == pytest.approx(sum(f.volume_m3 for f in kit.foam if f.kind == use.kind))
    assert [u.kind for u in q.foam] == sorted({f.kind for f in kit.foam})


def _flat_foam_kit():
    """g1_epp_hand's foam kit on its flat test pod at its balanced station, with its motor and chin camera (to which the
    pod's foam blocks are fitted)."""
    from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: PLC0415
    from src.tools.aero_cad.components import cruise_motor  # noqa: PLC0415
    from src.tools.aero_cad.placed import chin_payload  # noqa: PLC0415
    from src.tools.fabrication.build_kit import build_kit  # noqa: PLC0415
    from tests.pod_fixtures import FLAT_CASES, closed_design, flat_design, flat_layout  # noqa: PLC0415

    closed, bom = closed_design("g1_epp_hand")
    flat = FLAT_CASES["g1_epp_hand"]
    sizing = flat_design(closed, bom, flat.pod, flat.balanced)
    layout = flat_layout(sizing, bom, flat.balanced)
    placed = (cruise_motor(bom, layout), chin_payload(bom, layout))
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, S)


def test_export_writes_and_removes_quantities_json(kit, tmp_path):
    files = export_kit(kit, S, tmp_path)
    path = tmp_path / KIT_SUBDIR / QUANTITIES_FILE
    assert files.quantities == path and path.is_file()
    assert read_kit_quantities(tmp_path / KIT_SUBDIR) == kit_quantities(kit, S, nest(kit.parts, S))
    remove_kit_files(tmp_path)
    assert not path.exists()


def test_absent_file_reads_as_none_and_garbage_is_an_error(tmp_path):
    assert read_kit_quantities(tmp_path) is None
    (tmp_path / QUANTITIES_FILE).write_text("{not json", encoding="utf-8")
    with pytest.raises(CostEstimateError, match=QUANTITIES_FILE):
        read_kit_quantities(tmp_path)


def test_quantities_round_trip_through_json(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
    assert KitQuantities.model_validate(json.loads(q.model_dump_json())) == q
