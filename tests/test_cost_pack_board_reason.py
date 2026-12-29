"""An unpriced pack board line says why (rebaseline fixes 2, after item (r)), as an unpriced ESC line does.

The pack board is priced from the pack-assembly comparables of its chemistry, rated for S to S + 4 cells and at least
the pack's peak current. When none matches, the line is "no estimate" and carries the reason: no sourced BMS for that
series count, chemistry and current (or, with no ESC recorded, that the pack's current is not known).
"""

import tempfile
from pathlib import Path

import pytest

from src.tools.cost.estimate import PACK_BOARD_LABEL, estimate_cost, pack_peak_current_a
from src.tools.cost.price_list import default_price_list
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import G1_CUSTOM_PAYLOAD


@pytest.fixture(scope="module")
def g1_custom() -> tuple[object, object]:
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    with tempfile.TemporaryDirectory() as tmp:
        bom = select_bom(seed_database(Path(tmp) / "c.db"), component_needs(sizing, G1_CUSTOM_PAYLOAD))
    return sizing, bom


def _board(sizing: object, bom: object) -> object:
    est = estimate_cost(G1_CUSTOM_PAYLOAD, sizing, bom, None, default_price_list())
    return next(ln for ln in est.lines if ln.label == PACK_BOARD_LABEL)


def test_an_unsourced_board_names_its_series_chemistry_and_current(g1_custom) -> None:
    sizing, bom = g1_custom
    eight = bom.model_copy(update={"battery": bom.battery.model_copy(update={"series": 8})})  # 4S and 12S rows only
    board = _board(sizing, eight)
    current = pack_peak_current_a(eight)
    assert not board.is_priced and "no estimate" in board.cost_flags
    assert board.no_estimate_reason == f"no sourced BMS for a 8S li_ion pack at {current:.0f} A"


def test_a_priced_board_has_no_reason(g1_custom) -> None:
    board = _board(*g1_custom)
    assert board.is_priced and board.no_estimate_reason is None
