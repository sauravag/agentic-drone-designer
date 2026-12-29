"""A module its maker rates by cell count is held to that count (rebaseline fixes 2, review round 2: N1, N2).

The PM06 V2-14S ("2S-14S") and the CSKY GaN PMU ("10S - 14S LiPo", not below 10S) are rated by their makers in cells,
not volts. The tool reads each label as a voltage floor (n x the lowest loaded cell voltage it books), but the maker's
statement is about cells: a pack of fewer cells is turned away whatever its chemistry's voltage (a 9S LiPo pack sits at
31.5 V loaded, above the CSKY's 29.5 V reading). The note says which kind of rating it is: a maker's volts (the ARK
PAB, 5.8 V) are named as the maker's; a cell-count rating is named as the maker's cells and the tool's reading of them.
"""

from typing import Final

import pytest

from src.schemas import avionics_catalog
from src.schemas.components import PowerModule
from src.tools.database.packs import loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.avionics_set import OVER_CURRENT_NOTE, PowerModuleChoice, choose_power_module

CUBE: Final[tuple[str, ...]] = ("analog", "dronecan")
HEAVY_A: Final[float] = 63.0  # over every 60 A module, under the CSKY's 200 A
CHARGED_V_CELL: Final[dict[str, float]] = {"lipo": 4.2, "li_ion": 4.2, "semi_solid": 4.2}


def _module(name_start: str) -> PowerModule:
    return next(m for m in catalog_rows("power_modules") if m.name.startswith(name_start))


def _choose(series: int, chemistry: str, current_a: float = HEAVY_A) -> PowerModuleChoice:
    return choose_power_module(catalog_rows("power_modules"), series * CHARGED_V_CELL[chemistry], current_a, CUBE,
                               loaded_min_voltage_v(chemistry, series), series=series)


def test_the_rows_carry_their_maker_s_cell_count_or_none() -> None:
    assert avionics_catalog.label_cells(_module("ARK PAB")) is None  # the maker states volts
    assert avionics_catalog.label_cells(_module("Holybro PM06")) == 2
    assert avionics_catalog.label_cells(_module("CSKY")) == 10


def test_a_9s_lipo_pack_is_turned_away_from_the_csky_by_its_cell_count() -> None:
    choice = _choose(9, "lipo")  # 31.5 V loaded: above the CSKY's 29.5 V reading, below its 10S
    assert choice.module == _module("Holybro PM06")
    assert choice.notes == (OVER_CURRENT_NOTE.format(current=HEAVY_A),
                            f"{_module('CSKY').name} is not used: its maker rates it for 10S and above, read here as "
                            f"29.5 V; the pack is 9S at 31.5 V loaded")


@pytest.mark.parametrize("chemistry", ["lipo", "semi_solid"])
def test_a_10s_pack_takes_the_csky(chemistry: str) -> None:
    assert (_choose(10, chemistry).module, _choose(10, chemistry).notes) == (_module("CSKY"), ())


def test_a_maker_s_volts_are_named_as_the_maker_s() -> None:
    ark = _module("ARK PAB")
    heavier = _module("Holybro PM06").model_copy(update={"name": "FIXTURE i2c module", "interface": "i2c",
                                                         "min_voltage_v": None, "mass_kg": 0.1})
    choice = choose_power_module([ark, heavier], 4.2, 10.0, ("i2c",), 3.0, series=1)
    assert choice.module == heavier
    assert choice.notes == (f"{ark.name} is not used: its maker rates it from 5.8 V and the pack's end-of-reserve "
                            "loaded voltage is 3.0 V",)
