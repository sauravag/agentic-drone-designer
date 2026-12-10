"""later-queue Task 11: sizing books the genset from the catalogue's own genset rows (an interpolant over
seed_data.ICE_GENERATORS), not the unsourced 700 W/kg."""

import math
from pathlib import Path

import pytest

from src.schemas.components import IceGenerator
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import ICE_GENERATORS, seed_database
from src.tools.sizing.genset_mass import GENSET_MARGINAL_KG_PER_W, genset_mass_kg
from src.tools.sizing.mission_solver import component_needs, size_aircraft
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


def test_sized_genset_mass_tracks_the_matched_genset(tmp_path: Path) -> None:
    sizing = size_aircraft(G3_HYBRID_VTOL)
    bom = select_bom(seed_database(tmp_path / "c.db"), component_needs(sizing, G3_HYBRID_VTOL))
    genset: IceGenerator = bom.ice_generator
    lighter = [row[1] for row in ICE_GENERATORS if row[1] < genset.mass_kg]
    gap_kg = genset.mass_kg - max(lighter, default=0.0)  # to the next lighter base row
    assert abs(sizing.empty_mass_breakdown["generator"] - genset.mass_kg) <= gap_kg
