"""later-queue Task 11: sizing books the genset from the catalogue's own genset rows (an interpolant over
seed_data.ICE_GENERATORS), not the unsourced 700 W/kg."""

import math
from pathlib import Path

import pytest

from src.schemas.components import IceGenerator
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import ICE_GENERATORS, seed_database
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.sizing.genset_mass import GENSET_MARGINAL_KG_PER_W, genset_mass_kg, genset_slope_kg_per_w
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, MATCH_MARGIN
from src.tools.sizing.mission_profile import GENERATOR_MARGIN, hotel_energy_kg_per_w, mission_duration_s
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.topology import select_airframe
from src.units import KWH_TO_J
from tests.reference_designs import G3_HYBRID_VTOL

LARGEST_POWER_W: float = max(row[2] for row in ICE_GENERATORS)
LARGEST_MASS_KG: float = next(row[1] for row in ICE_GENERATORS if row[2] == LARGEST_POWER_W)


@pytest.mark.parametrize(("power_w", "mass_kg"), [(350.0, 1.6), (1000.0, 3.0)])
def test_genset_mass_is_the_catalogue_row_at_a_row_power(power_w: float, mass_kg: float) -> None:
    assert genset_mass_kg(power_w) == pytest.approx(mass_kg)


def test_genset_mass_interpolates_between_rows() -> None:
    assert genset_mass_kg(475.0) == pytest.approx(2.0)  # halfway from 0.35 kW (1.6 kg) to 0.6 kW (2.4 kg)


def test_genset_mass_is_floored_at_the_smallest_row() -> None:
    assert genset_mass_kg(100.0) == pytest.approx(1.6)


def test_genset_mass_is_zero_without_a_generator() -> None:
    assert genset_mass_kg(0.0) == 0.0


def test_genset_mass_extrapolates_at_the_largest_rows_specific_power() -> None:
    power_w = 2.0 * LARGEST_POWER_W
    assert genset_mass_kg(power_w) == pytest.approx(power_w * LARGEST_MASS_KG / LARGEST_POWER_W)


@pytest.mark.parametrize("power_w", [-1.0, math.nan, math.inf])
def test_genset_mass_rejects_a_negative_power(power_w: float) -> None:
    with pytest.raises(ValueError):
        genset_mass_kg(power_w)


def test_marginal_mass_is_the_least_squares_slope_of_the_rows() -> None:
    powers = [row[2] for row in ICE_GENERATORS]
    masses = [row[1] for row in ICE_GENERATORS]
    mean_p, mean_m = sum(powers) / len(powers), sum(masses) / len(masses)
    slope = (sum((p - mean_p) * (m - mean_m) for p, m in zip(powers, masses))
             / sum((p - mean_p) ** 2 for p in powers))
    assert GENSET_MARGINAL_KG_PER_W == pytest.approx(slope)


@pytest.mark.parametrize(("power_w", "slope"), [
    (100.0, 0.0),  # on the floor: more load costs no genset mass until the smallest row is outgrown
    (350.0, (2.4 - 1.6) / (600.0 - 350.0)),  # at a row: the slope of the segment above (load only grows)
    (475.0, (2.4 - 1.6) / (600.0 - 350.0)),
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
