"""Task 6: kit pricing (bought sheets, per-metre and per-area materials, allowances, no-kit line)."""

import pytest

from src.schemas.kit_quantities import AreaUse, FoamUse, KitQuantities, SheetUse, StripUse, TubeUse
from src.schemas.price_list import MaterialPriceRow
from src.tools.cost.kit_pricing import (
    BED_LARGER_FLAG,
    KIT_ALLOWANCE_KEYS,
    NARROW_SHEET_FLAG,
    NO_LISTING_HOLDS_FLAG,
    NO_KIT_FLAG,
    PART_TOO_LARGE_FLAG,
    THICKNESS_FLAG,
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


def test_bought_sheets_bed_larger_than_retail_is_bought_by_area():
    assert bought_sheets(4, 0.6, 0.4, 0.3, 0.3) == (11, BED_LARGER_FLAG)  # ceil(4 x 0.24 / 0.09)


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
    assert (sheet.cost_low_usd, sheet.cost_high_usd) == (22.0, 66.0)  # 11 x 2 and 3 x 22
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


def _ply(nested: int = 2, **extra) -> KitQuantities:
    return quantities(sheets=(SheetUse(stock="Birch ply 3 mm", thickness_m=0.003, nested_sheets=nested, **extra),))


def test_real_price_list_drops_listings_that_cannot_hold_the_largest_part():
    """3 mm birch, 2 nested bed-sheets, largest part 0.55 x 0.35 m: the two Aloft listings (152x305, 305x610) cannot hold
    it and drop out (ruling C-13); only the 600x400 Kitronik listing is left: 2 sheets at $19.26."""
    (sheet,) = kit_lines(_ply(part_long_m=0.55, part_short_m=0.35), default_price_list())[:1]
    assert sheet.quantity == 2 and sheet.cost_low_usd == pytest.approx(2 * 19.26) == pytest.approx(sheet.cost_high_usd)
    assert BED_LARGER_FLAG not in sheet.cost_flags and PART_TOO_LARGE_FLAG not in sheet.cost_flags
    assert len(sheet.cost_sources) == 1 and THICKNESS_FLAG.format(listed="3.175", needed="3") not in sheet.cost_flags


def test_real_price_list_pins_the_area_fallback_when_part_sizes_are_unknown():
    """Without part sizes every 3 mm listing stays: Kitronik fits the bed (2 sheets), the small Aloft listings are
    bought by area (11 of 152x305, 3 of 305x610; ruling C-12)."""
    (sheet,) = kit_lines(_ply(), default_price_list())[:1]
    assert sheet.cost_low_usd == pytest.approx(11 * 2.37) and sheet.cost_high_usd == pytest.approx(3 * 22.0)
    assert sheet.quantity == 11 and BED_LARGER_FLAG in sheet.cost_flags


def test_when_no_listing_holds_the_part_all_are_kept_and_flagged():
    prices = PriceList(rows=(material("sheet:birch-ply-3-mm", 2.0, sheet_width_mm=150, sheet_length_mm=300),))
    sheet = kit_lines(_ply(part_long_m=0.5, part_short_m=0.1), prices)[0]
    assert sheet.is_priced and NO_LISTING_HOLDS_FLAG in sheet.cost_flags and PART_TOO_LARGE_FLAG in sheet.cost_flags


def test_a_listing_thinner_than_the_stock_is_never_matched():
    prices = PriceList(rows=(material("sheet:birch-ply-3-mm", 5.0, sheet_width_mm=600, sheet_length_mm=400,
                                      thickness_mm=2.5),))
    sheet = kit_lines(_ply(), prices)[0]
    assert not sheet.is_priced and NO_ESTIMATE_FLAG in sheet.cost_flags


def test_a_thicker_listing_is_flagged_and_an_equal_one_is_not():
    thick = PriceList(rows=(material("sheet:birch-ply-3-mm", 5.0, sheet_width_mm=600, sheet_length_mm=400,
                                     thickness_mm=3.175),))
    exact = PriceList(rows=(material("sheet:birch-ply-3-mm", 5.0, sheet_width_mm=600, sheet_length_mm=400,
                                     thickness_mm=3.0),))
    assert THICKNESS_FLAG.format(listed="3.175", needed="3") in kit_lines(_ply(), thick)[0].cost_flags
    assert not any("thickness" in f for f in kit_lines(_ply(), exact)[0].cost_flags)


def test_a_part_longer_than_the_retail_sheet_drops_that_listing_when_another_holds_it():
    prices = PriceList(rows=(
        material("sheet:birch-ply-3-mm", 2.0, sheet_width_mm=150, sheet_length_mm=300, line=1),
        material("sheet:birch-ply-3-mm", 9.0, vendor="Other", sheet_width_mm=400, sheet_length_mm=600, line=2)))
    kept = kit_lines(_ply(part_long_m=0.5, part_short_m=0.1), prices)[0]
    both = kit_lines(_ply(part_long_m=0.25, part_short_m=0.1), prices)[0]
    assert len(kept.cost_sources) == 1 and len(both.cost_sources) == 2


def test_real_balsa_line_uses_sheet_area_width_and_thickness_flags():
    q = quantities(balsa_sheets=(AreaUse(thickness_m=0.0015, area_m2=0.395),))
    balsa = kit_lines(q, default_price_list())[0]
    assert balsa.quantity == 5  # ceil(0.395 / (0.1016 x 0.9144))
    assert NARROW_SHEET_FLAG.format(width="101.6") in balsa.cost_flags
    assert THICKNESS_FLAG.format(listed="1.5875", needed="1.5") in balsa.cost_flags


def test_real_price_list_keeps_the_12x24_listing_for_a_part_it_holds():
    """A 0.45 x 0.30 m part fits the 305x610 Aloft sheet but not the 152x305 one: range = Kitronik 2 x 19.26 to 3 x 22."""
    (sheet,) = kit_lines(_ply(part_long_m=0.45, part_short_m=0.30), default_price_list())[:1]
    assert (sheet.cost_low_usd, sheet.cost_high_usd) == (pytest.approx(2 * 19.26), pytest.approx(3 * 22.0))


# K-33 (kit-fix Task 6): with no listing, an airframe line states what the kit needs in its true unit, never "1 sheet".
def test_unpriced_balsa_sheet_states_its_area():
    q = quantities(balsa_sheets=(AreaUse(thickness_m=0.003, area_m2=0.738),))
    (balsa,) = kit_lines(q, PriceList(rows=()))[:1]
    assert (balsa.label, balsa.quantity, balsa.unit) == ("Balsa sheet 3 mm", 0.738, "m2")
    assert NO_ESTIMATE_FLAG in balsa.cost_flags and not balsa.is_priced


def test_unpriced_laser_sheet_states_its_nested_bed_sheets():
    q = quantities(sheets=(SheetUse(stock="Birch ply 3 mm", thickness_m=0.003, nested_sheets=3),))
    (sheet,) = kit_lines(q, PriceList(rows=()))[:1]
    assert (sheet.quantity, sheet.unit) == (3, "bed sheets") and not sheet.is_priced


def test_unpriced_foam_states_its_volume():
    q = quantities(foam=(FoamUse(kind="panel", volume_m3=0.0042),))
    foam = next(ln for ln in kit_lines(q, PriceList(rows=())) if ln.label.startswith("EPP foam"))
    assert (foam.quantity, foam.unit) == (pytest.approx(4.2), "L") and not foam.is_priced


def test_unpriced_rod_states_its_length():
    q = quantities(tubes=(TubeUse(od_m=0.008, id_m=0.0, length_m=0.42),))
    (rod,) = kit_lines(q, PriceList(rows=()))[:1]
    assert (rod.label, rod.quantity, rod.unit) == ("Carbon rod 8 mm", 0.42, "m") and not rod.is_priced
