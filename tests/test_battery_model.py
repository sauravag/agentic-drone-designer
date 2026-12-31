"""The battery model from datasheets (Task 13j): sourced cells, pack mass from the cells, energy under load and the
continuous-current ceiling per cell class. Hand-worked figures; every number below is derived in its comment."""

import math

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.components import Cell
from src.schemas.pack_draw import PackDraw
from src.tools.database.cells_catalog import CELLS
from src.tools.database import pack_rules
from src.tools.database.pack_rules import (F_CUTOFF_3V0, POWER_CELL_MIN_C, cell_current_a, delivered_fraction,
                                           f_rate, pack_mass_kg, rated_wh_needed)
from src.tools.database.packs import build_pack, class_cells, lightest_pack, offered_cells, planning_mass_kg
from src.units import WH_TO_J

RESERVE: float = 0.20


def _cell(name: str) -> Cell:
    return next(c for c in CELLS if c.name == name)


def _draw(power_w: float, energy_wh: float, peak_w: float | None = None) -> PackDraw:
    return PackDraw(segments=((power_w, energy_wh * WH_TO_J),), reserve=RESERVE, peak_power_w=peak_w or power_w)


# ------------------------------------------------------------------------------------- the cell table ---
def test_every_row_has_a_source_a_date_and_a_revision() -> None:
    for cell in CELLS:
        assert cell.source and cell.source.startswith("https://"), cell.name
        assert cell.source_date and cell.source_revision, cell.name
        assert cell.capacity_basis and cell.current_basis and cell.mass_basis, cell.name


def test_draft_and_tentative_sheets_are_flagged() -> None:
    tentative = {c.name for c in CELLS if c.tentative}
    assert tentative == {"Molicel INR-21700-M65A", "Molicel INR-21700-P45B", "Tenpower INR21700-60XG"}


def test_no_estimate_rows_are_left() -> None:
    names = " ".join(c.name for c in CELLS)
    assert "4680" not in names and "Li-ion pouch" not in names and "LiPo pouch" not in names


def test_li_ion_cell_class_follows_the_makers_rating() -> None:
    for cell in CELLS:
        if cell.cell_class == "pack":
            assert cell.chemistry != "li_ion", cell.name
            continue
        assert cell.chemistry == "li_ion"
        assert (cell.max_current_a / cell.rated_ah >= POWER_CELL_MIN_C) == (cell.cell_class == "power"), cell.name


# ----------------------------------------------------------------------------------------- pack mass ---
def test_pack_mass_by_hand_for_three_pack_sizes() -> None:
    # 6 cells: M35A 6S1P (75 Wh holds 1 Wh), 6 x 48 g x 1.15 = 331.2 g -> 332 g (rounded up to the gram)
    small = build_pack(_cell("Molicel INR-18650-M35A"), 6, _draw(10.0, 1.0), DEFAULT_ASSUMPTIONS)
    assert (small.series, small.parallel, small.mass_kg) == (6, 1, pytest.approx(0.332))
    # 12 cells: M65A 6S2P. 200 Wh delivered (160 Wh + reserve) > one string's 140.4 Wh; two strings (280.8 Wh) at
    # 100 W are at 0.36C, so 160 / (0.95 x 0.97) / 0.8 = 217 Wh rated <= 280.8. 12 x 76.5 g x 1.10 = 1009.8 g
    middle = build_pack(_cell("Molicel INR-21700-M65A"), 6, _draw(100.0, 160.0), DEFAULT_ASSUMPTIONS)
    assert (middle.parallel, middle.mass_kg) == (2, pytest.approx(1.010))
    # 48 cells: P50B 12S4P. 700 Wh delivered > three strings' 648 Wh; four (864 Wh) at 300 W (0.35C):
    # 560 / (0.96 x 0.97) / 0.8 = 751.7 Wh <= 864. 48 x 71 g x 1.07 = 3646.6 g -> 3647 g
    large = build_pack(_cell("Molicel INR-21700-P50B"), 12, _draw(300.0, 560.0), DEFAULT_ASSUMPTIONS)
    assert (large.parallel, large.mass_kg) == (4, pytest.approx(3.647))


def test_a_pack_row_adds_no_overhead_and_takes_the_maximum_mass_printed() -> None:
    # Tattu Plus 22000 6S: its own 2650 g (no tolerance printed) over 6 cells: 6 of them weigh 2650 g
    assert pack_mass_kg(_cell("Tattu Plus 22000mAh 6S 25C cell"), 6) == pytest.approx(2.650)
    # Gens Ace 2200 3S: 169 ± 20 g printed, so the maximum, 189 g
    assert pack_mass_kg(_cell("Gens Ace G-Tech 2200mAh 3S 25C cell"), 3) == pytest.approx(0.189)


def test_no_smart_bms_is_booked_so_none_is_modelled() -> None:
    assert "has_smart_bms" not in pack_mass_kg.__code__.co_varnames
    assert "no design" in pack_rules.SMART_BMS_BASIS


def test_a_li_ion_pouch_pack_takes_the_pouch_overhead() -> None:
    # Amprius SA08 4S2P: 8 x 108.5 g x 1.14 (Dan-Tech TN6S2P-SA08: 1.49 kg over 12 x 108.5 g) = 989.5 g -> 990 g
    assert pack_mass_kg(_cell("Amprius SA08 pouch"), 8) == pytest.approx(0.990)


def test_a_pack_box_has_the_packing_allowance_and_is_never_shorter_than_its_cell() -> None:
    pouch = build_pack(_cell("Amprius SA08 pouch"), 4, _draw(10.0, 1.0), DEFAULT_ASSUMPTIONS)
    assert pouch.length_m >= 0.1455  # the cell's own length
    volume = pouch.length_m * pouch.width_m * pouch.height_m
    assert volume == pytest.approx(4 * 0.1455 * 0.0535 * 0.0065 * pack_rules.POUCH_VOLUME_ALLOWANCE, rel=0.01)
    round_cells = build_pack(_cell("Molicel INR-21700-P50B"), 6, _draw(10.0, 1.0), DEFAULT_ASSUMPTIONS)
    assert round_cells.length_m >= 0.07015
    assert (round_cells.length_m * round_cells.width_m * round_cells.height_m == pytest.approx(
        6 * 0.07015 * 0.02155 ** 2 * pack_rules.CYLINDER_VOLUME_ALLOWANCE, rel=0.01))
    assert pack_rules.CYLINDER_VOLUME_ALLOWANCE > 1.0 and pack_rules.POUCH_VOLUME_ALLOWANCE > 1.0


# -------------------------------------------------------------------------------- energy under load ---
@pytest.mark.parametrize(("cell_class", "c_rate", "expected"), [
    ("energy", 0.5, 0.95), ("energy", 1.0, 0.92), ("energy", 2.0, 0.87), ("energy", 1.5, 0.895),
    ("power", 0.5, 0.96), ("power", 3.0, 0.91), ("power", 5.0, 0.87), ("power", 2.5, 0.92), ("power", 4.0, 0.89),
    ("energy", 0.2, 0.95), ("power", 0.0, 0.96),  # below 0.5C: the 0.5C value, never more
])
def test_f_rate_at_and_between_the_tabulated_rates(cell_class: str, c_rate: float, expected: float) -> None:
    assert f_rate(cell_class, c_rate) == pytest.approx(expected)


@pytest.mark.parametrize(("cell_class", "c_rate"), [("energy", 2.01), ("power", 5.01), ("energy", 3.0)])
def test_f_rate_is_refused_beyond_the_table(cell_class: str, c_rate: float) -> None:
    with pytest.raises(ValueError, match="never extrapolated"):
        f_rate(cell_class, c_rate)


def test_delivered_fraction_takes_the_cut_off_and_leaves_pack_rows_alone() -> None:
    assert delivered_fraction(_cell("Molicel INR-21700-P42A"), 1.0) == pytest.approx(0.95 * F_CUTOFF_3V0)
    assert delivered_fraction(_cell("Tattu Plus 16000mAh 6S 15C cell"), 2.0) == 1.0


def test_each_segment_is_taken_at_its_own_current() -> None:
    # A pack of 100 Wh on the maker's Ah x nominal V (the basis the fractions were measured on): 50 Wh at 300 W
    # (3C, f 0.91) and 30 Wh at 50 W (0.5C, f 0.96), each x 0.97, reserve 20 %
    cell = _cell("Molicel INR-21700-P42A")
    draw = PackDraw(segments=((300.0, 50.0 * WH_TO_J), (50.0, 30.0 * WH_TO_J)), reserve=RESERVE, peak_power_w=300.0)
    expected = (50.0 / (0.91 * 0.97) + 30.0 / (0.96 * 0.97)) / 0.8
    assert rated_wh_needed(cell, 100.0, draw) == pytest.approx(expected)


def test_energy_under_load_can_add_a_string() -> None:
    # M65A 6S1P holds 140.4 Wh rated; 130 Wh delivered (104 Wh + reserve) fits it on rated Wh alone, but at 140 W
    # (1.0C, f 0.92 x 0.97) it uses 104 / 0.8924 / 0.8 = 145.7 Wh rated: a second string
    pack = build_pack(_cell("Molicel INR-21700-M65A"), 6, _draw(140.0, 104.0), DEFAULT_ASSUMPTIONS)
    assert pack.parallel == 2


def test_the_reserve_is_taken_off_delivered_energy() -> None:
    draw = _draw(10.0, 80.0)
    assert draw.delivered_wh == pytest.approx(100.0)
    cell = _cell("Molicel INR-21700-P50B")  # 0.01C: f 0.96 x 0.97
    assert rated_wh_needed(cell, 1000.0, draw) == pytest.approx(80.0 / (0.96 * 0.97) / 0.8)


# --------------------------------------------------------------------------------- current ceilings ---
@pytest.mark.parametrize(("name", "amps"), [
    ("Molicel INR-21700-M65A", 2.0 * 6.5),  # energy: 2C x 6.5 Ah = 13 A below the maker's 26 A
    ("Molicel INR-18650-M35A", 2.0 * 3.45),  # energy: 2C x the maker's 3.45 Ah = 6.9 A below 10 A
    ("Molicel INR-21700-P42A", 4.0 * 4.2),  # power: 4C x the maker's 4.2 Ah = 16.8 A (not 15.5 Wh / 3.6 V)
    ("Molicel INR-21700-P50B", 4.0 * 5.0),  # power: 4C x 5 Ah = 20 A below the maker's 60 A
    ("Samsung INR21700-40T", 4.0 * 4.0),  # power: 16 A, below 35 A without a cut-off
    ("Gens Ace G-Tech 2200mAh 3S 25C cell", 55.0),  # small LiPo: label 25C x 2.2 Ah
    ("Tattu Plus 22000mAh 6S 25C cell", 80.0),  # the stated pack limit, 80 A
    ("Tattu G-Tech 30000mAh 6S 25C cell", 25.0 * 30.0),  # a plain pack: its label as printed, no limit invented
    ("Tattu HV 22000mAh 6S 25C cell", 60.0),  # high-voltage LiPo: the stated 60 A
    ("Tattu 380Wh/kg-series 12000mAh 6S cell", 2.0 * 12.0),  # semi-solid: 2C below the table's 36 A
])
def test_the_current_ceiling_per_class(name: str, amps: float) -> None:
    assert cell_current_a(_cell(name), DEFAULT_ASSUMPTIONS) == pytest.approx(amps, rel=1e-3)


def test_a_users_ceiling_is_never_silently_dead() -> None:
    lower = DEFAULT_ASSUMPTIONS.model_copy(update={"liion_energy_cell_max_c_rate": 1.0,
                                                   "liion_power_cell_max_c_rate": 2.0})
    assert cell_current_a(_cell("Molicel INR-21700-M65A"), lower) == pytest.approx(6.5)
    assert cell_current_a(_cell("Molicel INR-21700-P50B"), lower) == pytest.approx(10.0)


def test_the_li_ion_ceilings_cannot_pass_the_top_of_the_table() -> None:
    with pytest.raises(ValueError):
        DEFAULT_ASSUMPTIONS.model_validate({"liion_energy_cell_max_c_rate": 2.5})
    with pytest.raises(ValueError):
        DEFAULT_ASSUMPTIONS.model_validate({"liion_power_cell_max_c_rate": 5.5})


def test_a_pack_carries_its_peak_on_the_ceiling() -> None:
    # P50B 6S at 20 A per cell: 1000 W at 21.6 V = 46.3 A -> 3 strings, though the energy needs one
    pack = build_pack(_cell("Molicel INR-21700-P50B"), 6, _draw(50.0, 10.0, peak_w=1000.0), DEFAULT_ASSUMPTIONS)
    assert pack.parallel == math.ceil(1000.0 / 21.6 / 20.0) == 3
    assert pack.max_c_rate == pytest.approx(4.0)


# ------------------------------------------------------------------------------------------- the notes ---
def test_a_tentative_cell_says_so_with_its_revision_and_date() -> None:
    from src.tools.database.battery_notes import battery_notes

    notes = " ".join(battery_notes("Molicel INR-21700-M65A", 3600.0))
    assert "tentative" in notes and "Rev 0.1" in notes and "2026-02-26" in notes
    assert "tentative" not in " ".join(battery_notes("Molicel INR-21700-P50B", 3600.0))


def test_every_report_gives_the_cold_as_flight_time() -> None:
    from src.tools.database.battery_notes import battery_notes

    energy = " ".join(battery_notes("Molicel INR-21700-M65A", 7200.0))  # 2 h: x 0.90 at 0 °C, x 0.70 at -10 °C
    assert "0 °C" in energy and "108 min" in energy and "-10 °C" in energy and "84 min" in energy
    power = " ".join(battery_notes("Molicel INR-21700-P50B", 3600.0))  # 1 h: x 0.85 at -20 °C
    assert "-20 °C" in power and "51 min" in power and "54 min" in power
    assert "not estimated" in " ".join(battery_notes("Tattu Plus 22000mAh 6S 25C cell", 3600.0))


def test_a_class_that_is_only_asked_for_says_no_independent_test_was_found() -> None:
    from src.tools.database.battery_notes import battery_notes

    for name in ("Tattu HV 22000mAh 6S 25C cell", "Tattu 350Wh/kg 33000mAh 12S cell"):
        assert "no independent test" in " ".join(battery_notes(name, 3600.0))
    assert "no independent test" not in " ".join(battery_notes("Molicel INR-21700-P50B", 3600.0))


def test_the_new_classes_are_never_chosen_automatically_and_are_when_asked() -> None:
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES

    auto = size_aircraft(CASES["g1"])
    assert _cell(auto.battery_cell_name).chemistry in ("li_ion", "lipo")
    asked = size_aircraft(CASES["g1"].model_copy(update={"battery_chemistry": "lipo_hv"}))
    assert _cell(asked.battery_cell_name).chemistry == "lipo_hv"


# ------------------------------------------------------------------------- what the automatic choice uses ---
def test_every_row_says_whether_a_small_builder_can_buy_it() -> None:
    for cell in CELLS:
        assert cell.availability in ("confirmed", "unconfirmed") and cell.availability_source, cell.name
    assert {c.name for c in CELLS if c.maker == "Amprius" and c.availability == "confirmed"} == set()


def test_the_automatic_choice_uses_final_sheets_of_cells_that_can_be_bought() -> None:
    strict = {c.name for c in offered_cells(DEFAULT_ASSUMPTIONS)}
    assert all(not c.tentative and c.availability == "confirmed" for c in CELLS if c.name in strict)
    assert "Molicel INR-21700-M65A" not in strict and "Amprius SA08 pouch" not in strict
    assert "Molicel INR-21700-P50B" in strict
    every = DEFAULT_ASSUMPTIONS.model_copy(update={"allow_tentative_or_unconfirmed_cells": 1.0})
    assert {c.name for c in offered_cells(every)} == {c.name for c in CELLS}


def test_the_other_cells_the_research_read_are_entered() -> None:
    names = {c.name for c in CELLS}
    for name in ("Amprius SA110", "Amprius SA112", "Amprius SA117", "EVE INR21700/50E", "Samsung INR21700-50E",
                 "Ampace 21700A (JP40)"):
        assert name in names


def test_a_cell_whose_sheet_gives_no_continuous_rating_is_left_out() -> None:
    """Fix round 2: a 'Max. Discharge Current' the sheet does not call continuous is no continuous rating, the same
    reason as the P28A's 'Discharge Current Maximum' and the 53G's: LG MJ1 and LG M58T are left out with it."""
    from src.tools.database.cells_catalog import EXCLUDED_CELLS

    names = {c.name for c in CELLS}
    for name in ("LG INR18650 MJ1", "LG INR21700M58T", "Molicel INR-18650-P28A"):
        assert name not in names and "not stated as continuous" in EXCLUDED_CELLS[name]
    for cell in CELLS:
        if cell.chemistry == "li_ion":
            assert "continuous" in cell.current_basis.lower(), cell.name


def test_silicon_anode_cells_say_which_rules_are_borrowed() -> None:
    for cell in CELLS:
        if cell.maker == "Amprius":
            assert cell.rule_stand_ins and "stand-in" in cell.rule_stand_ins, cell.name
        else:
            assert cell.rule_stand_ins is None, cell.name


@pytest.mark.parametrize("case", ["g1", "g1_epp_hand", "g2"])
def test_the_matched_planning_mass_is_never_below_the_lightest_real_pack(case: str) -> None:
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES, DESIGN_KNOBS

    sizing = size_aircraft(CASES[case], DESIGN_KNOBS.get(case, {}))
    cells = class_cells(sizing.battery_cell_name, DEFAULT_ASSUMPTIONS)
    real = lightest_pack(cells, sizing.battery_series, sizing.battery_draw, DEFAULT_ASSUMPTIONS)[1].mass_kg
    planned = planning_mass_kg(sizing.battery_draw, DEFAULT_ASSUMPTIONS, _cell(sizing.battery_cell_name).chemistry,
                               cells, sizing.battery_series)
    assert planned >= real - 1e-9


def test_the_unmatched_estimate_uses_only_cells_the_automatic_choice_may_pick() -> None:
    draw = _draw(100.0, 100.0)
    strict = planning_mass_kg(draw, DEFAULT_ASSUMPTIONS, "li_ion")
    every = DEFAULT_ASSUMPTIONS.model_copy(update={"allow_tentative_or_unconfirmed_cells": 1.0})
    assert strict > planning_mass_kg(draw, every, "li_ion")  # the SA08 is not the strict choice's to price on


def test_a_needs_record_without_a_draw_is_refused() -> None:
    from src.schemas.components import ComponentNeeds

    needs = ComponentNeeds(cruise_power_w=100.0, battery_energy_j=3.6e5, battery_peak_power_w=200.0,
                           payload_mass_kg=1.0)
    with pytest.raises(ValueError, match="draw"):
        needs.pack_draw  # noqa: B018 (the property raises)


def test_a_silicon_or_unconfirmed_cell_says_so_in_the_report() -> None:
    from src.tools.database.battery_notes import battery_notes

    notes = " ".join(battery_notes("Amprius SA08 pouch", 3600.0))
    assert "silicon" in notes and "stand-in" in notes and "unconfirmed" in notes


def test_the_tattu_30000_row_takes_the_heaviest_printed_mass() -> None:
    """Fix round 3: the maximum-mass rule the other rows follow. Printed: the maker's page 3494 +- 30 g, the seller's
    page 3673 +- 20 g and 3505 +- 100 g: the row takes 3693 g and names the page."""
    row = next(c for c in CELLS if c.name == "Tattu G-Tech 30000mAh 6S 25C cell")
    assert row.mass_kg * 6 == pytest.approx(3.693, abs=1e-6)
    assert "genstattu.com" in row.mass_basis and "3673" in row.mass_basis and "3494" in row.mass_basis
