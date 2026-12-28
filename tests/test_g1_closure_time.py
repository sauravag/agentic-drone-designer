"""g1's default closure: within its time target, and the same design through the app's entry point and the closure's
(Task 13p, brief item 11 and review item 2). One real closure each; serial (`-p no:xdist` or a worker of its own)."""

import os
import time
from pathlib import Path
from typing import Final

import pytest

from src.pipeline import run_design
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.as_built.closure import size_as_built
from src.tools.database.seed_data import seed_database
from src.tools.parallel import WORKERS_ENV
from src.ui.examples import G1_ELECTRIC_FW

CLOSURE_TARGET_S: Final[float] = 200.0  # the ledger's target for g1's default closure (Tasks 13i-13n), the picker's aim


def test_g1s_default_closure_meets_its_target_and_both_entry_points_agree(tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """The app's own worker count (`parallel.worker_count`, not the suite's 1), a fresh closure cache. The load is
    stated with the time: the target is the app's on a machine doing this alone."""
    monkeypatch.delenv(WORKERS_ENV, raising=False)
    size_as_built.cache_clear()
    load, start = os.getloadavg()[0], time.perf_counter()
    closed = size_as_built(G1_ELECTRIC_FW, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           seed_database(tmp_path / "a.db")).sizing
    took = time.perf_counter() - start
    assert took <= CLOSURE_TARGET_S, f"g1's default closure took {took:.0f} s at a load of {load:.1f}"
    size_as_built.cache_clear()
    run = run_design(G1_ELECTRIC_FW, tmp_path / "o", tmp_path / "b.db", with_aero_cad=False, with_sitl=False).sizing
    assert (run.battery_pack_name, run.propulsion_match.cruise_propeller) == (
        closed.battery_pack_name, closed.propulsion_match.cruise_propeller)
    assert run.mtow_kg == closed.mtow_kg
