"""Task 6: kit pricing (bought sheets, per-metre and per-area materials, allowances, no-kit line)."""

import pytest

from src.schemas.kit_quantities import AreaUse, FoamUse, KitQuantities, SheetUse, StripUse, TubeUse
from src.schemas.price_list import MaterialPriceRow
from src.tools.cost.kit_pricing import (
    BED_LARGER_FLAG,
    KIT_ALLOWANCE_KEYS,
    NO_KIT_FLAG,
    bought_sheets,
    kit_lines,
    no_kit_line,
)
from src.tools.cost.price_list import PriceList, default_price_list
from src.tools.cost.rules import NO_ESTIMATE_FLAG
from tests.test_cost_rules import price_row

BED = {"bed_width_m": 0.6, "bed_height_m": 0.4, "overwrap_g_m2": 200.0}


def material(key: str, price: float, **extra) -> MaterialPriceRow:
    return price_row(MaterialPriceRow, key, price, **extra)


def quantities(**fields) -> KitQuantities:
    return KitQuantities(**{**BED, **fields})


def test_bought_sheets_several_beds_per_retail_sheet():
    assert bought_sheets(4, 0.6, 0.4, 1.22, 0.61) == (2, None)


def test_bought_sheets_bed_larger_than_retail():
    assert bought_sheets(4, 0.6, 0.4, 0.3, 0.3) == (4, BED_LARGER_FLAG)


def test_bought_sheets_exact_multiple_keeps_every_bed():
    assert bought_sheets(2, 0.6, 0.4, 1.2, 0.4) == (1, None)  # 1.2 / 0.6 is not 2.0 in floats everywhere


def test_sheet_line_is_priced_by_bought_sheets():
    prices = PriceList(rows=(material("sheet:birch-ply-3-mm", 20.0, sheet_width_mm=1220, sheet_length_mm=610),))
    (sheet,) = kit_lines(quantities(sheets=(SheetUse(stock="Birch ply 3 mm", thickness_m=0.003, nested_sheets=4),)),
                         prices)[:1]
    assert (sheet.quantity, sheet.unit, sheet.cost_low_usd, sheet.cost_high_usd) == (2, "sheets", 40.0, 40.0)
    assert sheet.cost_basis == "kit" and BED_LARGER_FLAG not in sheet.cost_flags


def test_listings_of_different_size_give_a_range_and_the_bed_flag():
    prices = PriceList(rows=(
        material("sheet:birch-ply-3-mm", 2.0, sheet_width_mm=150, sheet_length_mm=300, line=1),
        material("sheet:birch-ply-3-mm", 22.0, vendor="Other", sheet_width_mm=300, sheet_length_mm=600, line=2)))
    sheet = kit_lines(quantities(sheets=(SheetUse(stock="Birch ply 3 mm", thickness_m=0.003, nested_sheets=2),)),
                      prices)[0]
    assert (sheet.cost_low_usd, sheet.cost_high_usd) == (4.0, 44.0)
    assert BED_LARGER_FLAG in sheet.cost_flags


def test_balsa_sheet_rounds_up_by_area():
    prices = PriceList(rows=(material("balsa-sheet:1.5mm", 6.0, sheet_width_mm=100, sheet_length_mm=900),))
    (line,) = kit_lines(quantities(balsa_sheets=(AreaUse(thickness_m=0.0015, area_m2=0.12),)), prices)[:1]
    assert (line.quantity, line.cost_low_usd) == (2, 12.0)  # 0.09 m2 per sheet


def test_tube_priced_per_metre():
    prices = PriceList(rows=(material("tube:carbon:8x6", 10.0, length_m=1.0),))
    (tube,) = kit_lines(quantities(tubes=(TubeUse(od_m=0.008, id_m=0.006, length_m=2.35),)), prices)[:1]
    assert (tube.quantity, tube.unit) == (2.35, "m")
    assert (tube.cost_low_usd, tube.cost_high_usd) == (pytest.approx(23.5), pytest.approx(23.5))


def test_rod_strip_film_cloth_keys():
    prices = PriceList(rows=(
        material("rod:carbon:4", 4.0, length_m=1.0), material("strip:balsa:3x3", 0.5, length_m=0.5, section_w_mm=3.175,
                                                              section_h_mm=3.175),
        material("film:covering", 8.0, area_m2=2.0), material("cloth:carbon:200gsm", 40.0, area_m2=1.25)))
    q = quantities(tubes=(TubeUse(od_m=0.004, id_m=0.0, length_m=0.5),),
                   strips=(StripUse(kind="stringer", width_m=0.003, height_m=0.003, length_m=2.0),),
                   film_m2=1.0, overwrap_m2=0.5)
    rod, strip, film, cloth = kit_lines(q, prices)[:4]
    assert rod.cost_low_usd == pytest.approx(2.0)
    assert strip.cost_low_usd == pytest.approx(2.0) and any("listed section" in f for f in strip.cost_flags)
    assert film.cost_low_usd == pytest.approx(4.0)
    assert cloth.cost_low_usd == pytest.approx(16.0)


def test_foam_blocks_round_up_by_volume():
    prices = PriceList(rows=(material("foam:epp-panel", 30.0, volume_l=10.0),))
    (foam,) = kit_lines(quantities(foam=(FoamUse(kind="panel", volume_m3=0.025),)), prices)[:1]
    assert (foam.quantity, foam.cost_low_usd) == (3, 90.0)


def test_missing_material_row_is_no_estimate():
    (line,) = kit_lines(quantities(tubes=(TubeUse(od_m=0.03, id_m=0.026, length_m=1.0),)), PriceList(rows=()))[:1]
    assert line.cost_low_usd is None and NO_ESTIMATE_FLAG in line.cost_flags and line.group == "airframe"


def test_foam_has_no_estimate_in_the_real_price_list():
    foam = kit_lines(quantities(foam=(FoamUse(kind="panel", volume_m3=0.01),)), default_price_list())[0]
    assert not foam.is_priced and NO_ESTIMATE_FLAG in foam.cost_flags


def test_allowance_bundle_one_each_per_kit():
    prices = PriceList(rows=(material("allowance:glue", 27.78), material("allowance:fasteners", 8.25)))
    lines = kit_lines(quantities(), prices)
    assert [ln.item for ln in lines] == list(KIT_ALLOWANCE_KEYS)
    assert [ln.quantity for ln in lines] == [1, 1]
    assert sum(ln.cost_low_usd for ln in lines) == pytest.approx(36.03)


def test_no_kit_line_carries_the_reason():
    line = no_kit_line("CAD stage not run")
    assert line.label == "Airframe materials" and line.item == "no kit — not priced (CAD stage not run)"
    assert NO_KIT_FLAG in line.cost_flags and not line.is_priced
