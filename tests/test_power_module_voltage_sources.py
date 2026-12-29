"""A power module's minimum input voltage is its maker's figure (rebaseline fixes 2, item (n); ruling K-21).

Read 2026-12-29: the ARK PAB page states "5.8V Minimum Input Voltage at 6A Out" (volts: booked as stated); the
Holybro PM06 V2-14S manual states "Input voltage: 2S-14S" and CSKY's own GaN PMU page and wiki "10S - 14S LiPo" ("do
not use with batteries below 10S"; ArduPilot's page for the same product says 4S-14S, but the maker's figure rules).
A cell-count rating is the tool's reading of the label: n x the Li-ion end-of-reserve loaded cell voltage
(`cell_voltages.LI_ION_LOADED_MIN_V_CELL`, by reference), so any pack of n or more cells passes. A pack whose loaded
floor is below a module's minimum does not get that module, and when that changes the choice the note says so with
both voltages.
"""

from typing import Final

import pytest

from src.schemas import avionics_catalog
from src.schemas.components import PowerModule
from src.tools.database.cell_voltages import LI_ION_LOADED_MIN_V_CELL
from src.tools.database.packs import loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical import avionics_set
from src.tools.electrical.avionics_set import OVER_CURRENT_NOTE, choose_power_module

CUBE: Final[tuple[str, ...]] = ("analog", "dronecan")
LIGHT_A: Final[float] = 40.0
HEAVY_A: Final[float] = 63.0  # over every 60 A module, under the CSKY's 200 A


def _module(name_start: str) -> PowerModule:
    return next(m for m in catalog_rows("power_modules") if m.name.startswith(name_start))


def _choose(series: int, current_a: float):
    return choose_power_module(catalog_rows("power_modules"), series * 4.2, current_a, CUBE,
                               loaded_min_voltage_v("li_ion", series))


def test_each_minimum_is_the_maker_s_figure_or_its_labelled_reading() -> None:
    assert _module("ARK PAB").min_voltage_v == 5.8
    assert _module("Holybro PM06").min_voltage_v == 2 * LI_ION_LOADED_MIN_V_CELL
    assert _module("CSKY").min_voltage_v == 10 * LI_ION_LOADED_MIN_V_CELL
    basis: dict[str, str] = getattr(avionics_catalog, "POWER_MODULE_MIN_VOLTAGE_BASIS", {})
    assert set(basis) == {m.name for m in catalog_rows("power_modules")}
    assert "5.8V Minimum Input Voltage" in basis[_module("ARK PAB").name]
    assert all("2026-12-29" in text for text in basis.values())
    assert all("the tool's reading of the label" in basis[_module(n).name] for n in ("Holybro PM06", "CSKY"))


def test_a_2s_li_ion_pack_gets_the_pm06() -> None:
    choice = _choose(2, LIGHT_A)
    assert (choice.module, choice.notes) == (_module("Holybro PM06"), ())


def test_a_4s_pack_over_60_a_is_not_given_the_csky_and_is_told_why() -> None:
    choice = _choose(4, HEAVY_A)
    assert choice.module == _module("Holybro PM06")
    assert choice.notes[0] == OVER_CURRENT_NOTE.format(current=HEAVY_A)
    assert any(n.startswith(_module("CSKY").name) and "30.0 V" in n and "12.0 V" in n for n in choice.notes)


def test_a_12s_pack_over_60_a_takes_the_csky() -> None:
    choice = _choose(12, HEAVY_A)
    assert (choice.module, choice.notes) == (_module("CSKY"), ())


def test_pass_zero_reads_its_6s_pack_at_the_loaded_floor() -> None:
    assert avionics_set.PASS0_LOADED_BUS_V == pytest.approx(6 * LI_ION_LOADED_MIN_V_CELL)


def test_the_csky_row_is_named_by_its_maker_s_range() -> None:
    assert _module("CSKY").name == "CSKY GaN DroneCAN PMU (10S-14S)"
    assert "4S-14S" in avionics_catalog.POWER_MODULE_MIN_VOLTAGE_BASIS[_module("CSKY").name]  # ArduPilot's, noted
