"""later-queue Task 11: sizing books the genset from the catalogue's own genset rows (an interpolant over
seed_data.ICE_GENERATORS), not the unsourced 700 W/kg."""

import math
from pathlib import Path

import pytest

from src.schemas.components import IceGenerator
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import (GENSET_MASS_ANCHORS, ICE_GENERATORS, SOURCED_ICE_GENERATORS, catalog_rows,
                                          seed_database)
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.sizing.genset_mass import (GENSET_MARGINAL_KG_PER_W, genset_mass_kg, genset_slope_kg_per_w,
                                         lightest_at_least)
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, MATCH_MARGIN
from src.tools.sizing.mission_profile import GENERATOR_MARGIN, hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.topology import select_airframe
from src.units import KWH_TO_J
from tests.reference_designs import G3_HYBRID_VTOL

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
    assert all(genset_slope_kg_per_w(p) >= 0.0 for p in powers)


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


@pytest.mark.parametrize(("power_w", "slope"), [
    (100.0, 0.0),  # on the floor: more load costs no genset mass until the smallest real genset is outgrown
    (1250.0, (3.7 - 3.26) / (2400.0 - 1250.0)),  # at a point: the slope of the segment above (load only grows)
    (1825.0, (3.7 - 3.26) / (2400.0 - 1250.0)),
    (12_000.0, (19.0 - 15.5) / (15_000.0 - 10_000.0)),
])
def test_genset_slope_is_the_interpolants_local_slope(power_w: float, slope: float) -> None:
    assert genset_slope_kg_per_w(power_w) == pytest.approx(slope)


def test_genset_slope_above_the_rows_is_the_largest_rows_specific_power() -> None:
    assert genset_slope_kg_per_w(2.0 * LARGEST_POWER_W) == pytest.approx(LARGEST_MASS_KG / LARGEST_POWER_W)


@pytest.mark.parametrize("power_w", [-1.0, math.nan, math.inf])
def test_genset_slope_rejects_a_negative_or_non_finite_power(power_w: float) -> None:
    with pytest.raises(ValueError):
        genset_slope_kg_per_w(power_w)


def test_hybrid_hotel_cost_uses_the_local_genset_slope_at_the_operating_point() -> None:
    """Ruling L-11: a watt of hotel load grows the genset by the interpolant's slope where the genset is booked."""
    req, reserve, generator_w = G3_HYBRID_VTOL, 0.2, 11_888.0
    airframe = select_airframe(req)
    fuel_kg_per_w = mission_duration_s(req, airframe) * DEFAULT_ASSUMPTIONS.bsfc_kg_per_kwh / KWH_TO_J
    expected = (fuel_kg_per_w * (1.0 + reserve) * (1.0 + FUEL_SYSTEM_FRACTION)
                + MATCH_MARGIN * GENERATOR_MARGIN * genset_slope_kg_per_w(MATCH_MARGIN * generator_w))
    price = hotel_energy_kg_per_w(req, airframe, "series_hybrid", reserve, DEFAULT_ASSUMPTIONS, "lipo",
                                  generator_power_w=generator_w)
    assert price == pytest.approx(expected)


def test_sized_genset_mass_tracks_the_matched_genset(tmp_path: Path) -> None:
    """The sized genset is the interpolant at the BOM's own requirement, so it sits between the matched row and the
    next lighter base row, never above the matched row."""
    sizing = size_aircraft(G3_HYBRID_VTOL)
    bom = select_bom(seed_database(tmp_path / "c.db"), component_needs(sizing, G3_HYBRID_VTOL))
    genset: IceGenerator = bom.ice_generator
    sized = sizing.empty_mass_breakdown["generator"]
    assert sized == pytest.approx(genset_mass_kg(MATCH_MARGIN * sizing.generator_power_w))
    next_lighter = max((row[1] for row in ICE_GENERATORS if row[1] < genset.mass_kg), default=0.0)
    assert next_lighter < sized <= genset.mass_kg
