"""Packs built from catalogue cells: parallel count, voltages, mass and box from the cells (Task 13j), legacy packs."""

import math
from pathlib import Path

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.components import Battery, Cell
from src.schemas.pack_draw import PackDraw
from src.tools.database.matcher import load_catalog
from src.tools.database.pack_rules import F_CUTOFF_3V0
from src.tools.database.packs import (LI_ION_LOADED_MIN_V_CELL, LIPO_LOADED_MIN_V_CELL, build_pack,
                                      bus_window_v, charged_voltage_v, class_cells, lightest_pack,
                                      loaded_min_voltage_v, voltage_class)
from src.tools.database.seed_data import catalog_rows, seed_database
from src.units import WH_TO_J

MIN_CELL_ROWS: int = 20
# A plain power cell: 5 Ah, 10 A (2C, under its class ceiling of 4C), 70 mm x 21 mm.
LI_ION_21700: Cell = Cell(name="Test 21700", chemistry="li_ion", cell_class="power", nominal_voltage_v=3.6,
                          max_voltage_v=4.2, capacity_wh=18.0, max_current_a=10.0, mass_kg=0.069, length_m=0.070,
                          width_m=0.021, height_m=0.021)
NO_RESERVE: float = 0.0


def _draw(energy_wh: float, peak_w: float, power_w: float | None = None) -> PackDraw:
    """One segment of `energy_wh` at `power_w` (the peak when not given), no reserve."""
    return PackDraw(segments=((power_w or peak_w, energy_wh * WH_TO_J),), reserve=NO_RESERVE, peak_power_w=peak_w)


def _cell(name: str) -> Cell:
    return next(c for c in catalog_rows("cells") if c.name == name)


def test_cells_catalogue_has_every_chemistry(tmp_path: Path) -> None:
    cells: list[Cell] = load_catalog(seed_database(tmp_path / "c.db"), "cells")
    assert len(cells) >= MIN_CELL_ROWS
    assert {c.chemistry for c in cells} == {"li_ion", "lipo", "lipo_hv", "semi_solid"}
    assert [c.model_copy(update={"id": None}) for c in cells] == catalog_rows("cells")  # bool and text columns too
    for cell in cells:
        assert cell.max_voltage_v > cell.nominal_voltage_v
        assert 120.0 <= cell.capacity_wh / cell.mass_kg <= 360.0, cell.name


def test_pack_parallel_count_meets_energy_and_current() -> None:
    # Energy-limited: 6S x 18 Wh = 108 Wh per string. 400 Wh at 100 W: 4 strings (432 Wh) are at 0.23C, where a power
    # cell delivers 0.96 x 0.97 = 0.931: 400 / 0.931 = 429.6 Wh rated <= 432.
    energy_pack = build_pack(LI_ION_21700, 6, _draw(400.0, 100.0), DEFAULT_ASSUMPTIONS)
    assert energy_pack.parallel == 4
    assert energy_pack.capacity_wh == pytest.approx(6 * 4 * 18.0)
    # Current-limited: 2000 W at 21.6 V = 92.6 A -> 10 strings of 10 A (9 give 90 A).
    current_pack = build_pack(LI_ION_21700, 6, _draw(100.0, 2000.0, 100.0), DEFAULT_ASSUMPTIONS)
    assert current_pack.parallel == math.ceil(2000.0 / 21.6 / 10.0) == 10
    assert current_pack.max_power_w >= 2000.0


def test_exact_fit_does_not_round_up_on_float_noise() -> None:
    # 3 strings = 324 Wh rated; at 10 W it is a 0.03C draw: 324 x 0.96 x 0.97 Wh delivered exactly.
    pack = build_pack(LI_ION_21700, 6, _draw(6 * 3 * 18.0 * 0.96 * F_CUTOFF_3V0, 10.0), DEFAULT_ASSUMPTIONS)
    assert pack.parallel == 3


def test_pack_voltage_is_series_times_nominal() -> None:
    pack = build_pack(LI_ION_21700, 12, _draw(400.0, 500.0, 50.0), DEFAULT_ASSUMPTIONS)
    assert pack.voltage_v == pytest.approx(12 * 3.6)
    assert (pack.cell_name, pack.series) == ("Test 21700", 12)
    assert pack.name == f"Test 21700 12S{pack.parallel}P"
    assert pack.chemistry == "li_ion"


def test_pack_mass_and_box_come_from_the_cells() -> None:
    pack = build_pack(LI_ION_21700, 6, _draw(400.0, 100.0), DEFAULT_ASSUMPTIONS)  # 24 cells: overhead 1.10
    assert pack.mass_kg == pytest.approx(math.ceil(24 * 69.0 * 1.10) / 1000.0)
    assert pack.length_m * pack.width_m * pack.height_m == pytest.approx(24 * 0.070 * 0.021 * 0.021 * 1.09, rel=1e-2)
    assert pack.length_m > pack.width_m > pack.height_m > 0


def test_pack_c_rate_comes_from_cell_current() -> None:
    pack = build_pack(LI_ION_21700, 6, _draw(400.0, 100.0), DEFAULT_ASSUMPTIONS)
    assert pack.max_c_rate == pytest.approx(10.0 / (18.0 / 3.6))  # 10 A from a 5 Ah cell = 2C
    assert pack.max_power_w == pytest.approx(pack.parallel * 10.0 * pack.voltage_v)


def test_hybrid_buffer_pack_is_lipo() -> None:
    # A hybrid buffer: little energy (the generator carries cruise) but the full hover power.
    draw, series = _draw(150.0, 6_000.0), 12
    packs: list[Battery] = [build_pack(c, series, draw, DEFAULT_ASSUMPTIONS) for c in catalog_rows("cells")
                            if c.chemistry in ("li_ion", "lipo")]
    lightest = min(packs, key=lambda b: b.mass_kg)
    assert lightest.chemistry == "lipo"
    assert lightest.max_power_w >= 6_000.0


def test_loaded_min_and_charged_voltages() -> None:
    assert LI_ION_LOADED_MIN_V_CELL == 3.0 and LIPO_LOADED_MIN_V_CELL == 3.5
    assert loaded_min_voltage_v("li_ion", 12) == pytest.approx(36.0)
    assert loaded_min_voltage_v("lipo", 6) == pytest.approx(21.0)
    assert charged_voltage_v(LI_ION_21700, 12) == pytest.approx(50.4)
    assert bus_window_v(LI_ION_21700, 12) == pytest.approx((36.0, 50.4))


@pytest.mark.parametrize("series", [0, -1])
def test_build_pack_rejects_bad_series(series: int) -> None:
    with pytest.raises(ValueError):
        build_pack(LI_ION_21700, series, _draw(100.0, 100.0), DEFAULT_ASSUMPTIONS)


@pytest.mark.parametrize("segments, peak_w", [(((100.0, 0.0),), 100.0), (((100.0, 1e5),), -1.0),
                                              (((100.0, math.nan),), 100.0), ((), 100.0)])
def test_a_draw_rejects_bad_inputs(segments: tuple, peak_w: float) -> None:
    with pytest.raises(ValueError):
        PackDraw(segments=segments, reserve=0.2, peak_power_w=peak_w)


def test_voltage_helpers_reject_bad_series() -> None:
    with pytest.raises(ValueError):
        loaded_min_voltage_v("li_ion", 0)
    with pytest.raises(ValueError):
        charged_voltage_v(LI_ION_21700, -2)


def test_legacy_battery_without_cells_loads(tmp_path: Path) -> None:
    legacy = Battery.model_validate({"name": "LiPo 6S 10000mAh", "chemistry": "lipo", "capacity_wh": 222.0,
                                     "max_c_rate": 25.0, "voltage_v": 22.2, "mass_kg": 1.48, "length_m": 0.2,
                                     "width_m": 0.1, "height_m": 0.066})
    assert (legacy.cell_name, legacy.series, legacy.parallel) == (None, None, None)
    with pytest.raises(ValueError, match="Unknown catalog table"):  # the fixed packs are gone (Task 6)
        load_catalog(seed_database(tmp_path / "c.db"), "batteries")


def test_a_pack_over_the_battery_part_limit_is_a_readable_refusal(tmp_path: Path) -> None:
    from src.tools.database.matcher import ComponentNotFoundError, match_battery
    from src.tools.database.packs import PACK_MASS_LIMIT_KG, PackLimitError

    cell = catalog_rows("cells")[0]
    huge = _draw(100_000.0, 1000.0)  # 100 kWh: far above the part limit for any cell
    with pytest.raises(PackLimitError, match=f"over the {PACK_MASS_LIMIT_KG:g} kg part limit"):
        build_pack(cell, 12, huge, DEFAULT_ASSUMPTIONS)
    db = seed_database(tmp_path / "c.db")
    with pytest.raises(ComponentNotFoundError, match="part limit"):
        match_battery(db, cell.name, 12, huge)


def test_lightest_pack_picks_across_the_voltage_class() -> None:
    cells = class_cells("Molicel INR-21700-M65A")
    cell, pack = lightest_pack(cells, 12, _draw(2382.0, 1.0), DEFAULT_ASSUMPTIONS)
    assert all(pack.mass_kg <= build_pack(c, 12, _draw(2382.0, 1.0), DEFAULT_ASSUMPTIONS).mass_kg for c in cells)
    assert pack.name == f"{cell.name} 12S{pack.parallel}P"


def test_lightest_pack_breaks_a_mass_tie_by_cell_name() -> None:
    twin = LI_ION_21700.model_copy(update={"name": "A twin"})
    cell, _ = lightest_pack((LI_ION_21700, twin), 12, _draw(500.0, 100.0), DEFAULT_ASSUMPTIONS)
    assert cell.name == "A twin"


def test_lightest_pack_raises_the_first_limit_error_when_every_cell_is_refused() -> None:
    from src.tools.database.packs import PackLimitError

    with pytest.raises(PackLimitError, match="part limit"):
        lightest_pack(class_cells("Molicel INR-21700-M65A"), 12, _draw(100_000.0, 1000.0), DEFAULT_ASSUMPTIONS)


def test_class_cells_stay_in_the_voltage_class() -> None:
    cells = class_cells("Tattu Plus 22000mAh 6S 25C cell")
    assert {voltage_class(c) for c in cells} == {("lipo", 3.7, 4.2)}
    assert any(c.name == "Tattu Plus 22000mAh 6S 25C cell" for c in cells)
    assert {c.chemistry for c in class_cells("Tattu HV 22000mAh 6S 25C cell")} == {"lipo_hv"}
