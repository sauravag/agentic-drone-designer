"""The 6S Li-ion pack board is priced from a dated maker listing (rebaseline fixes 2, item (r)).

The G1 mission with its 1.0 kg Custom payload flies a 6S3P Molicel P50B pack (30 A peak) since the battery model's
rebuild. The pack board line takes the comparables of its chemistry rated for S to S + 4 cells and at least its peak
current (`comparables.pack_assembly_matches`); the price list had 4S and 12S boards only, so the line was "no
estimate". Batteryspace's 6S 70 A PCM (#12227, PCM-LI21.6V70A, $58.65, read 2026-12-29) now prices it. Its pack
connector (an XT60 at 30 A) is priced as before.
"""

import tempfile
from pathlib import Path

import pytest

from src.tools.cost.estimate import PACK_BOARD_LABEL, estimate_cost
from src.tools.cost.price_list import default_price_list
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import G1_CUSTOM_PAYLOAD


@pytest.fixture(scope="module")
def estimate() -> tuple[object, object]:
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    with tempfile.TemporaryDirectory() as tmp:
        bom = select_bom(seed_database(Path(tmp) / "c.db"), component_needs(sizing, G1_CUSTOM_PAYLOAD))
    return bom, estimate_cost(G1_CUSTOM_PAYLOAD, sizing, bom, None, default_price_list())


def test_the_6s_pack_board_is_priced_from_its_dated_listing(estimate) -> None:
    bom, est = estimate
    assert bom.battery.series == 6 and bom.battery.chemistry == "li_ion"
    board = next(ln for ln in est.lines if ln.label == PACK_BOARD_LABEL)
    assert board.is_priced and "no estimate" not in board.cost_flags
    products = {source.ref: source.product for source in est.sources}
    assert any("PCM-LI21.6V70A" in products[ref] for ref in board.cost_sources)


def test_the_pack_connector_is_priced(estimate) -> None:
    _, est = estimate
    connector = next(ln for ln in est.lines if ln.item == "connector:XT60")
    assert connector.is_priced and connector.cost_sources
