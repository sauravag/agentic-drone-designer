"""later-queue Task 11: sizing books the genset from the catalogue's own genset rows (an interpolant over
seed_data.ICE_GENERATORS), not the unsourced 700 W/kg."""

import math
from pathlib import Path

import pytest

from src.schemas.components import IceGenerator
from src.tools.database.errors import GensetBookingMismatchError
from src.tools.database.matcher import SAFETY_MARGIN, pick_genset, select_bom
from src.tools.database.seed_data import (GENSET_MASS_ANCHORS, ICE_GENERATORS, SOURCED_ICE_GENERATORS, catalog_rows,
                                          seed_database)
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.sizing.genset_mass import (GENSET_MARGINAL_KG_PER_W, genset_mass_kg, is_estimate_genset,
                                         lightest_at_least, matched_genset)
from src.tools.database.packs import bus_window_v
from src.tools.propulsion.match_types import PropulsionMatchError
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, MATCH_MARGIN, MatchedHardware, PropulsionLoads
from src.tools.sizing.mass_model import _propulsion_mass as propulsion_mass
from src.tools.sizing.mission_profile import GENERATOR_MARGIN, hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.topology import select_airframe
from src.units import KWH_TO_J
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL, G3_HYBRID_VTOL

LARGEST_POWER_W: float = max(row[2] for row in ICE_GENERATORS)
LARGEST_MASS_KG: float = next(row[1] for row in ICE_GENERATORS if row[2] == LARGEST_POWER_W)


# Task 13c: the curve's small end rests on real gensets. LaunchPoint HPS015 (sourced row): 1250 W, 3.26 kg.
# Loweheiser HYBGEN 32 (anchor: mass and power sourced, output voltage not): 2400 W, 3.7 kg. EFI 4 kW: estimate row.
@pytest.mark.parametrize(("power_w", "mass_kg"), [(1250.0, 3.26), (2400.0, 3.7), (4000.0, 7.0)])
def test_genset_mass_is_the_lightest_genset_at_a_point_power(power_w: float, mass_kg: float) -> None:
    assert genset_mass_kg(power_w) == pytest.approx(mass_kg)


def test_genset_mass_interpolates_between_points() -> None:
    assert genset_mass_kg(1825.0) == pytest.approx(3.48)  # halfway from 1250 W (3.26 kg) to 2400 W (3.7 kg)


def test_genset_mass_is_floored_at_the_smallest_real_genset() -> None:
    """No real genset under 1250 W was found, so a smaller need books the smallest real one (HPS015, 3.26 kg)."""
    assert genset_mass_kg(100.0) == pytest.approx(3.26)
    assert genset_mass_kg(811.0) == pytest.approx(3.26)


def test_estimate_rows_of_3_kw_or_less_are_retired() -> None:
    assert min(row[2] for row in ICE_GENERATORS) > 3_000


def test_a_heavier_genset_with_no_more_power_is_not_a_curve_point() -> None:
    """The 1.8 kW NOVA-2000 (4.0 kg) and FD-2000W (4.5 kg) are heavier than the 2.4 kW HYBGEN 32 (3.7 kg): a 1.8 kW
    need is never cheaper in mass on them, so the curve passes them by."""
    assert genset_mass_kg(1800.0) < 4.0


def test_lightest_at_least_drops_dominated_points_and_rises() -> None:
    points = ((1800.0, 4.5), (1250.0, 3.26), (2400.0, 4.2), (1800.0, 4.0), (2400.0, 3.7), (4000.0, 7.0),
              (1250.0, 3.26))
    assert lightest_at_least(points) == ((1250.0, 3.26), (2400.0, 3.7), (4000.0, 7.0))


def test_genset_curve_never_falls_with_power() -> None:
    powers = [100.0 * k for k in range(1, 800)]
    masses = [genset_mass_kg(p) for p in powers]
    assert all(b >= a for a, b in zip(masses, masses[1:]))


def test_anchors_are_never_catalogue_rows() -> None:
    """An anchor misses a row field (the HYBGEN 32's output voltage is unstated), so it is never matched."""
    names = {g.name for g in catalog_rows("ice_generators")}
    assert not any(name.startswith(anchor) for anchor, _, _ in GENSET_MASS_ANCHORS for name in names)


def test_sourced_gensets_keep_their_one_stated_voltage() -> None:
    rows = catalog_rows("ice_generators")
    for name, mass, power, bsfc, fuel, length, width, height, volts in SOURCED_ICE_GENERATORS:
        matches = [g for g in rows if g.name.startswith(name)]
        assert len(matches) == 1, name  # no regulated variants invented for a real part
        genset = matches[0]
        assert (genset.mass_kg, genset.continuous_power_w, genset.bsfc_kg_kwh, genset.output_voltage_v) == (
            mass, power, bsfc, volts)
        assert (genset.fuel_type, genset.length_m, genset.width_m, genset.height_m) == (fuel, length, width, height)


def test_genset_mass_is_zero_without_a_generator() -> None:
    assert genset_mass_kg(0.0) == 0.0


def test_genset_mass_extrapolates_at_the_largest_rows_specific_power() -> None:
    power_w = 2.0 * LARGEST_POWER_W
    assert genset_mass_kg(power_w) == pytest.approx(power_w * LARGEST_MASS_KG / LARGEST_POWER_W)


@pytest.mark.parametrize("power_w", [-1.0, math.nan, math.inf])
def test_genset_mass_rejects_a_negative_power(power_w: float) -> None:
    with pytest.raises(ValueError):
        genset_mass_kg(power_w)


def test_marginal_mass_is_the_least_squares_slope_of_the_curve_points() -> None:
    points = lightest_at_least(tuple((float(r[2]), float(r[1])) for r in [*ICE_GENERATORS, *SOURCED_ICE_GENERATORS])
                               + tuple((float(p), float(m)) for _, p, m in GENSET_MASS_ANCHORS))
    powers = [p for p, _ in points]
    masses = [m for _, m in points]
    mean_p, mean_m = sum(powers) / len(powers), sum(masses) / len(masses)
    slope = (sum((p - mean_p) * (m - mean_m) for p, m in zip(powers, masses))
             / sum((p - mean_p) ** 2 for p in powers))
    assert GENSET_MARGINAL_KG_PER_W == pytest.approx(slope)


def _fuel_kg_per_w(reserve: float) -> float:
    airframe = select_airframe(G3_HYBRID_VTOL)
    fuel = mission_duration_s(G3_HYBRID_VTOL, airframe) * DEFAULT_ASSUMPTIONS.bsfc_kg_per_kwh / KWH_TO_J
    return fuel * (1.0 + reserve) * (1.0 + FUEL_SYSTEM_FRACTION)


def test_matched_pass_prices_hotel_load_as_fuel_only() -> None:
    """Ruling L-17 (supersedes L-11 in matched passes): a matched pass books the BOM's catalogue genset, whose mass does
    not grow with one more watt (the next pass re-picks it if the load outgrows it), so a watt of hotel load costs its
    fuel, fuel reserve and fuel system only."""
    reserve = 0.2
    price = hotel_energy_kg_per_w(G3_HYBRID_VTOL, select_airframe(G3_HYBRID_VTOL), "series_hybrid", reserve,
                                  DEFAULT_ASSUMPTIONS, "lipo", generator_power_w=11_888.0)
    assert price == pytest.approx(_fuel_kg_per_w(reserve))


def test_pass_0_prices_hotel_load_with_the_curves_marginal_genset_mass() -> None:
    reserve = 0.2
    price = hotel_energy_kg_per_w(G3_HYBRID_VTOL, select_airframe(G3_HYBRID_VTOL), "series_hybrid", reserve,
                                  DEFAULT_ASSUMPTIONS, "lipo")
    assert price == pytest.approx(_fuel_kg_per_w(reserve)
                                  + MATCH_MARGIN * GENERATOR_MARGIN * GENSET_MARGINAL_KG_PER_W)


# ------------------------------------------------------------- ruling L-17: matched passes book the BOM's genset

def _window(cell_name: str, series: int) -> tuple[float, float]:
    cell = next(c for c in catalog_rows("cells") if c.name == cell_name)
    return bus_window_v(cell, series)


def test_matched_genset_is_the_lightest_in_window_row_the_bom_would_pick() -> None:
    # a 12S LiPo bus holds the HPS015 50V
    genset = matched_genset(500.0, _window("Gens Ace G-Tech 2200mAh 3S 25C cell", 12))
    assert (genset.name, genset.mass_kg) == ("LaunchPoint HPS015 50V", 3.26)


def test_a_6s_bus_only_finds_an_estimate_genset_and_says_so() -> None:
    genset = matched_genset(150.0, _window("Gens Ace G-Tech 2200mAh 3S 25C cell", 6))
    assert (genset.name, genset.mass_kg) == ("EFI genset 4 kW 6S", 7.0)
    assert is_estimate_genset(genset.name)


@pytest.mark.parametrize("name", ["LaunchPoint HPS015 28V", "Foxtech NOVA-2000", "Gimbaluav FD-2000W"])
def test_sourced_gensets_are_not_estimates(name: str) -> None:
    assert not is_estimate_genset(name)


def test_no_genset_in_the_window_is_a_propulsion_match_error() -> None:
    with pytest.raises(PropulsionMatchError, match="genset"):
        matched_genset(500.0, (1.0, 2.0))


def test_matched_pass_books_the_matched_genset_not_the_curve() -> None:
    window = _window("Gens Ace G-Tech 2200mAh 3S 25C cell", 6)
    matched = MatchedHardware(0.2, 0.0, 0.3, cell_chemistry="lipo", bus_window_v=window)
    loads = PropulsionLoads(cruise_motor_power_w=150.0, generator_power_w=150.0, matched=matched)
    assert propulsion_mass(loads)["generator"] == 7.0  # the 4 kW 6S estimate the BOM picks; the curve says 3.26
    pass0 = PropulsionLoads(cruise_motor_power_w=150.0, generator_power_w=150.0)
    assert propulsion_mass(pass0)["generator"] == pytest.approx(genset_mass_kg(MATCH_MARGIN * 150.0))



def test_a_pass_past_the_matched_windows_largest_genset_books_the_curve_not_a_refusal() -> None:
    """Final review M3: the bus is ranked at the previous pass's generator power, the pass books at its own. When a
    pass's power grows past the largest genset in the matched bus's window, the pass books the curve (as pass 0) and
    the next re-match moves to a bus that carries it; it must not refuse while another genset exists."""
    window = _window("Gens Ace G-Tech 2200mAh 3S 25C cell", 12)
    in_window = [g for g in catalog_rows("ice_generators")
                 if g.output_voltage_v is not None and window[0] <= g.output_voltage_v <= window[1]]
    over = 1.01 * max(g.continuous_power_w for g in in_window) / SAFETY_MARGIN
    with pytest.raises(PropulsionMatchError):  # the matched window really holds no genset at this power
        matched_genset(over, window)
    assert pick_genset(catalog_rows("ice_generators"), over, None) is not None  # but a genset exists
    matched = MatchedHardware(0.2, 0.0, 0.3, cell_chemistry="lipo", bus_window_v=window)
    loads = PropulsionLoads(cruise_motor_power_w=over, generator_power_w=over, matched=matched)
    assert propulsion_mass(loads)["generator"] == pytest.approx(genset_mass_kg(MATCH_MARGIN * over))


HYBRID_CASES = {
    "g3": G3_HYBRID_VTOL,
    "g1 4 h auto": G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 4.0, "propulsion_type": "auto"}),
    "g2 8 h auto": G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0}),
}


@pytest.mark.parametrize("case", sorted(HYBRID_CASES))
def test_a_closed_hybrid_books_exactly_the_bom_genset(case: str, tmp_path: Path) -> None:
    """L-17: never close with a BOM genset heavier than the sized one: the sized genset IS the BOM's."""
    req = HYBRID_CASES[case]
    sizing = size_aircraft(req)  # all three close today; re-pin with a reason if one ever stops (review M9)
    assert sizing.propulsion_type == "series_hybrid"
    bom = select_bom(seed_database(tmp_path / "c.db"), component_needs(sizing, req))
    genset: IceGenerator = bom.ice_generator
    assert sizing.empty_mass_breakdown["generator"] == genset.mass_kg


def test_an_estimate_genset_in_the_bom_is_flagged(tmp_path: Path) -> None:
    """L-17: a design whose genset is a catalogue estimate row says so in its warnings (g3's 15 kW genset is one)."""
    from src import pipeline

    sizing = size_aircraft(G3_HYBRID_VTOL)
    bom = select_bom(seed_database(tmp_path / "c.db"), component_needs(sizing, G3_HYBRID_VTOL))
    assert is_estimate_genset(bom.ice_generator.name)
    notes = pipeline.design_warnings(sizing, None, None, req=G3_HYBRID_VTOL, bom=bom)
    assert any(bom.ice_generator.name in note and "estimate" in note for note in notes)


ESTIMATE_GENSET_RULE: str = "the lightest genset in the catalogue for this power and bus window"


def test_the_estimate_genset_warning_states_the_rule_the_pick_applies(tmp_path: Path) -> None:
    """Final review M4: the pick is the lightest in-window genset (`genset_preference`), so the warning says that. It
    does not claim that no real genset fits, which holds only while every sourced row is lighter than every
    estimate."""
    from src import pipeline

    sizing = size_aircraft(G3_HYBRID_VTOL)
    bom = select_bom(seed_database(tmp_path / "c.db"), component_needs(sizing, G3_HYBRID_VTOL))
    (note,) = [n for n in pipeline.design_warnings(sizing, None, None, req=G3_HYBRID_VTOL, bom=bom)
               if bom.ice_generator.name in n]
    assert ESTIMATE_GENSET_RULE in note and "no real genset" not in note


def test_at_equal_mass_the_bom_and_sizing_prefer_the_sourced_genset(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """L-19: a sourced row beats an estimate row of the same mass, in the BOM's pick and in sizing's (same rule)."""
    from src.tools.database import matcher as matcher_module
    from src.tools.database.matcher import match_ice_generator

    hps = next(g for g in catalog_rows("ice_generators") if g.name == "LaunchPoint HPS015 50V")
    twin = hps.model_copy(update={"name": "2-stroke genset twin 1.25 kW 12S"})  # an estimate of the same mass
    rows = [twin, *catalog_rows("ice_generators")]  # listed FIRST, so a plain first-at-a-tie rule would keep it
    window = _window("Gens Ace G-Tech 2200mAh 3S 25C cell", 12)
    assert matched_genset(500.0, window, rows).name == "LaunchPoint HPS015 50V"
    db = seed_database(tmp_path / "c.db")
    real_load = matcher_module.load_catalog
    monkeypatch.setattr(matcher_module, "load_catalog",
                        lambda path, table: rows if table == "ice_generators" else real_load(path, table))
    assert match_ice_generator(db, 500.0, window).name == "LaunchPoint HPS015 50V"


def test_the_6_h_srs_mission_honestly_sizes_as_group_3(tmp_path: Path) -> None:
    """Review M5: since Task 11 (catalogue genset mass) and Task 13c (real gensets, none under 1.25 kW) the 6 h SRS
    VTOL hybrid sizes past the 24.95 kg Group 2 line. This pins the honest outcome; the agent tests run the 2 h
    `SRS_CLOSING_DRAFT` instead."""
    from src.agent.parsing import to_requirements
    from src.pipeline import DEFAULT_FABRICATION
    from src.tools.as_built.closure import size_as_built
    from tests.agent_fakes import SRS_DRAFT

    db = seed_database(tmp_path / "c.db")
    req = to_requirements(SRS_DRAFT, db).requirements
    closed = size_as_built(req, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, db)
    # 26.537 kg until payload placement's final review I1: its kit is refused, so sizing now flies the 326 mm pod its
    # genset needs (its sized pod is 229 mm across)
    # Task 17a: 29.498 kg on the cell-built packs (Task 13j battery model) and Task 16's one model-estimate pass for a
    # round pod (no kit)
    assert closed.sizing.mtow_kg == pytest.approx(29.498, abs=1e-3)
    assert closed.sizing.dod_group == 3


def test_a_bom_genset_other_than_the_sized_one_is_a_clear_error(tmp_path: Path) -> None:
    """Review M6: sizing books from the in-memory catalogue and the BOM picks from the run's database. A database
    that is not the seeded catalogue would break L-17 silently, so select_bom refuses when the two disagree."""
    sizing = size_aircraft(G3_HYBRID_VTOL)
    needs = component_needs(sizing, G3_HYBRID_VTOL)
    assert needs.generator_booked_kg == sizing.empty_mass_breakdown["generator"]
    with pytest.raises(GensetBookingMismatchError, match="booked 1.000 kg"):
        select_bom(seed_database(tmp_path / "c.db"), needs.model_copy(update={"generator_booked_kg": 1.0}))


# The anchors whose source states the power as continuous (HYBGEN 32: "Max. electric output (continuous) 2400 W";
# NOVA-2400: "2.4kW(3.3hp) Continuous"). Final review M8: the Halo-2000's manual gives only "Rated Power KW 1.8".
CONTINUOUS_POWER_ANCHORS: frozenset[str] = frozenset({"Loweheiser HYBGEN 32", "Foxtech NOVA-2400"})


def test_every_mass_anchor_books_a_power_its_source_states_as_continuous() -> None:
    assert {name for name, _, _ in GENSET_MASS_ANCHORS} == CONTINUOUS_POWER_ANCHORS
