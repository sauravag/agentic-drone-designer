"""FPV tables get their own density axis, bounded by the FPV site limits (ruling FR-26): the thinnest air is the
highest take-off site on the hottest day, so the low-rpm floor (Re75 at the BEMT floor in the thinnest air) drops and
real FPV hover falls inside the table. Fixed-wing tables keep their grid, key and payload unchanged."""

from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

from src.schemas.requirements import ISA_OFFSET_MAX_C, MAX_TAKEOFF_ALTITUDE_M
from src.tools.propulsion import prop_tables
from src.tools.propulsion.prop_tables import (FIXED_WING_GRID, FIXED_WING_SPEC, FPV_GRID, GRID_SPEC, THIN_AXIS_MARGIN,
                                              TWO_BLADES,
                                              PropellerTable, _cache_path, equivalent_density, propeller_table)
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms

FIVE_INCH: Final[tuple[float, float]] = (0.127, 0.1092)
THREE_BLADES: Final[int] = 3


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv(prop_tables.CACHE_DIR_ENV, str(tmp_path))
    propeller_table.cache_clear()
    yield tmp_path
    propeller_table.cache_clear()


def test_fpv_axis_bottom_is_the_hottest_highest_fpv_site_with_the_margin() -> None:
    rho, mu = air_properties(MAX_TAKEOFF_ALTITUDE_M, ISA_OFFSET_MAX_C)
    sound: float = speed_of_sound_ms(MAX_TAKEOFF_ALTITUDE_M, ISA_OFFSET_MAX_C)
    expected: float = equivalent_density(rho, mu, sound) / THIN_AXIS_MARGIN
    assert FPV_GRID.thin_rho_eq == pytest.approx(expected, rel=1e-3)
    assert FPV_GRID.thin_rho_eq > FIXED_WING_GRID.thin_rho_eq


def test_fixed_wing_grid_keeps_its_key() -> None:
    # Rebaseline fixes 2 (s): the fixed-wing grid is keyed by its own spec (GRID_SPEC with its thin-air density
    # refinement); GRID_SPEC itself, and so the FPV grid's key, is unchanged
    assert FIXED_WING_GRID.spec == FIXED_WING_SPEC != GRID_SPEC
    assert FPV_GRID.spec not in (GRID_SPEC, FIXED_WING_SPEC)
    assert _cache_path(*FIVE_INCH) == _cache_path(*FIVE_INCH, TWO_BLADES, FIXED_WING_GRID)


def test_fpv_grid_has_its_own_cache_key() -> None:
    fpv: Path = _cache_path(*FIVE_INCH, THREE_BLADES, FPV_GRID)
    assert f"_g{FPV_GRID.spec}_" in fpv.name
    assert fpv != _cache_path(*FIVE_INCH, THREE_BLADES)


def test_fpv_table_reaches_lower_rpm_and_records_its_grid() -> None:
    # Act
    fixed: PropellerTable = propeller_table(*FIVE_INCH, THREE_BLADES)
    fpv: PropellerTable = propeller_table(*FIVE_INCH, THREE_BLADES, FPV_GRID)
    # Assert: the floor drops by the ratio of the axis bottoms; the top tip Mach is unchanged
    assert fpv.rho_eq[0] == pytest.approx(FPV_GRID.thin_rho_eq)
    assert fpv.tip_mach[0] / fixed.tip_mach[0] == pytest.approx(
        FIXED_WING_GRID.thin_rho_eq / FPV_GRID.thin_rho_eq, rel=1e-6)
    assert fpv.tip_mach[-1] == fixed.tip_mach[-1]
    assert fpv.grid == FPV_GRID.spec


def test_fpv_payload_is_stale_on_the_fixed_wing_grid() -> None:
    propeller_table(*FIVE_INCH, THREE_BLADES, FPV_GRID)
    payload = prop_tables.json.loads(_cache_path(*FIVE_INCH, THREE_BLADES, FPV_GRID).read_text(encoding="utf-8"))
    assert payload["grid"] == FPV_GRID.spec
    with pytest.raises(ValueError, match="grid"):
        prop_tables._from_payload(payload, *FIVE_INCH, THREE_BLADES)
    assert prop_tables._from_payload(payload, *FIVE_INCH, THREE_BLADES, FPV_GRID).rho_eq[0] == pytest.approx(
        FPV_GRID.thin_rho_eq)
