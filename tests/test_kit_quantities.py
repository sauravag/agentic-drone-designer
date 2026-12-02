"""Task 6: the kit's purchase quantities (`kit/quantities.json`) from the saved g1 kit and its nesting."""

import dataclasses
import json
import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.kit_files import KIT_SUBDIR, QUANTITIES_FILE
from src.schemas.kit_quantities import KitQuantities
from src.tools.cost.kit_pricing import read_kit_quantities
from src.tools.cost import CostEstimateError
from src.tools.fabrication.kit_export import export_kit, remove_kit_files
from src.tools.fabrication.kit_quantities import OVERWRAP_LAP_SIDES, kit_quantities
from src.tools.fabrication.nesting import nest
from tests.test_fabrication_kit import _build

S = DEFAULT_FABRICATION


@pytest.fixture(scope="module")
def kit(kit_designs, g1_kit_inputs):
    return _build(kit_designs, g1_kit_inputs, "g1")


def test_g1_kit_quantities_match_its_nesting(kit):
    q = kit_quantities(kit, S, nest(kit.parts, S))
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
    settings = S.model_copy(update={"dbox_sheet_thickness_m": S.fuselage_cover_thickness_m})
    with_dbox = dataclasses.replace(kit, covering=kit.covering)
    q = kit_quantities(with_dbox, settings, nest(kit.parts, settings))
    assert len({a.thickness_m for a in q.balsa_sheets}) == len(q.balsa_sheets)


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
