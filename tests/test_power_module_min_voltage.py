"""Ruling K-21: a power module is used only down to its sourced minimum input voltage. The pack's end-of-reserve
loaded voltage must reach the module's minimum (and its charged voltage stay within the maximum) in every selection
branch; when no module covers the loaded bus, the builder supplies the sensing (the T3-8 pattern)."""

from typing import Final

import pytest

from src.schemas.avionics_catalog import RATED_MIN_CELL_V
from src.schemas.components import PowerModule
from src.tools.database.packs import LI_ION_LOADED_MIN_V_CELL, loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.avionics_set import HV_BUS_NOTE, LOW_BUS_NOTE, OVER_CURRENT_NOTE, choose_power_module
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import CASES

CUBE: Final[tuple[str, ...]] = ("analog", "dronecan")
LIGHT_A: Final[float] = 40.0
HEAVY_A: Final[float] = 63.0  # over every 60 A module, under the CSKY's 200 A


def _module(name_start: str) -> PowerModule:
    return next(m for m in catalog_rows("power_modules") if m.name.startswith(name_start))


def _pack_v(series: int) -> tuple[float, float]:
    """(charged, loaded) volts of a Li-ion pack of `series` cells."""
    return series * 4.2, loaded_min_voltage_v("li_ion", series)


def test_every_module_carries_its_sourced_minimum() -> None:
    minima = {m.name: m.min_voltage_v for m in catalog_rows("power_modules")}
    assert minima == {"ARK PAB power module": 5.8,
                      "Holybro PM06 V2-14S power module": pytest.approx(2 * RATED_MIN_CELL_V),
                      "CSKY GaN DroneCAN PMU (4S-14S)": pytest.approx(4 * RATED_MIN_CELL_V)}
    assert RATED_MIN_CELL_V == LI_ION_LOADED_MIN_V_CELL  # an nS rating admits any pack of n or more cells


def test_a_3s_pack_over_60_a_is_not_given_the_4s_module() -> None:
    charged, loaded = _pack_v(3)
    choice = choose_power_module(catalog_rows("power_modules"), charged, HEAVY_A, CUBE, loaded)
    module, notes = choice.module, choice.notes
    assert module == _module("Holybro PM06")
    assert notes == (OVER_CURRENT_NOTE.format(current=HEAVY_A),)


def test_a_4s_pack_over_60_a_still_takes_the_csky() -> None:
    charged, loaded = _pack_v(4)
    choice = choose_power_module(catalog_rows("power_modules"), charged, HEAVY_A, CUBE, loaded)
    module, notes = choice.module, choice.notes
    assert module == _module("CSKY") and notes == ()


def test_a_2s_pack_is_within_the_pm06_rating() -> None:
    charged, loaded = _pack_v(2)
    choice = choose_power_module(catalog_rows("power_modules"), charged, LIGHT_A, CUBE, loaded)
    assert (choice.module, choice.notes) == (
        _module("Holybro PM06"), ())


def test_below_every_minimum_the_builder_supplies_the_sensing() -> None:
    choice = choose_power_module(catalog_rows("power_modules"), 4.2, LIGHT_A, CUBE, 3.3)
    module, notes = choice.module, choice.notes
    assert module.interface in CUBE and notes == (LOW_BUS_NOTE.format(voltage=3.3),)


def test_the_hv_branch_only_offers_modules_rated_down_to_the_loaded_bus() -> None:
    rows = [_module("Holybro PM06"), _module("CSKY").model_copy(update={"max_voltage_v": 70.0})]
    choice = choose_power_module(rows, 210.0, LIGHT_A, CUBE, 9.9)  # loaded 9.9 V: below the CSKY's 13.2 V
    module, notes = choice.module, choice.notes
    assert module == _module("Holybro PM06") and notes == (HV_BUS_NOTE.format(voltage=210.0),)


def test_an_unsourced_minimum_applies_no_lower_bound() -> None:
    unsourced = _module("CSKY").model_copy(update={"min_voltage_v": None})
    choice = choose_power_module([unsourced], 12.6, HEAVY_A, CUBE, 9.9)
    assert (choice.module, choice.notes) == (unsourced, ())


def test_g1_hand_3s_pack_books_a_module_rated_for_it() -> None:
    """g1_hand's 3S set took the 4S-14S CSKY before K-21; it now books the 2S-14S PM06, inside its range."""
    sizing = size_aircraft(CASES["g1_hand"])
    module = sizing.avionics_set.power_module
    assert sizing.battery_series == 3 and module.name.startswith("Holybro PM06")
    assert loaded_min_voltage_v("li_ion", sizing.battery_series) >= module.min_voltage_v
