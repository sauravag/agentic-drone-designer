"""Integration: a settled design reaches the AS150 pack connector and the power-module notes (rebaseline fixes 2,
review round 2 N8: the re-pins of item (r) and item (i) left these branches without a test of their own).

- g2 (12S, a lift pack of about 130 A) books AS150 connectors, which are priced from their dated row.
- REQ_FAILED at 1 h closes (143 kg on 18S) over every module's voltage: the CSKY with the HV note, builder sensing.
- g2 at 0.5 h settles on 4S LiPo over every 60 A module's current: the PM06 with the over-current note, and the CSKY
  turned away by its maker's 10S, in its cells wording.
"""

import tempfile
from pathlib import Path

from src.schemas.state import SizingOutput
from src.tools.cost.estimate import estimate_cost
from src.tools.cost.price_list import default_price_list
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES, REQ_FAILED


def test_g2_books_and_prices_its_as150_pack_connectors() -> None:
    req = CASES["g2"]
    sizing: SizingOutput = size_aircraft(req)
    with tempfile.TemporaryDirectory() as tmp:
        bom = select_bom(seed_database(Path(tmp) / "c.db"), component_needs(sizing, req))
    line = next(ln for ln in estimate_cost(req, sizing, bom, None, default_price_list()).lines
                if ln.item == "connector:AS150")
    assert line.is_priced and line.cost_sources


def test_a_settled_set_past_every_module_s_voltage_carries_the_hv_note() -> None:
    sizing = size_aircraft(REQ_FAILED.model_copy(update={"endurance_hours": 1.0}))
    aset = sizing.avionics_set
    assert sizing.battery_series == 18 and aset.power_module.name.startswith("CSKY")
    assert aset.power_module_gap == "hv_bus" and aset.builder_supplied_sensing
    assert any(n.startswith("no COTS power module covers the ") for n in aset.notes)


def test_a_settled_4s_set_over_60_a_carries_the_over_current_and_cells_notes() -> None:
    sizing = size_aircraft(CASES["g2"].model_copy(update={"endurance_hours": 0.5}))
    aset = sizing.avionics_set
    assert sizing.battery_series == 4 and aset.power_module.name.startswith("Holybro PM06")
    assert aset.power_module_gap == "over_current"
    assert any(n.startswith("no catalogue power module carries ") for n in aset.notes)
    assert any(n.startswith("CSKY GaN DroneCAN PMU (10S-14S) is not used: its maker rates it for 10S and above")
               and "the pack is 4S at" in n for n in aset.notes)
