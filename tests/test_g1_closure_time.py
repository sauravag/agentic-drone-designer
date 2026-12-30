"""g1's default closure: the same design through the app's entry point and the closure's, in its stated number of passes
(Task 13p, brief item 11 and review item 2). Its wall time is a report, not a test (review 13p-b, I3: a time limit in
the suite fails by the machine's load, not by the code): `ISR_FORGE_BENCHMARK=1` runs the timed closure and prints its
time and load, asserting nothing about the time."""

import json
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
from tests.reference_designs import G1_ELECTRIC_FW

CLOSURE_TARGET_S: Final[float] = 200.0  # the ledger's target for g1's default closure (Tasks 13i-13n): reported only
BENCHMARK_ENV: Final[str] = "ISR_FORGE_BENCHMARK"
# g1's default closure passes (Task 13r, 7a898c7a on rebuilt tables: 3.9780 kg, Samsung 50E 6S3P, 10x10 propeller;
# its packs take turns and are pinned, then re-pinned). A design figure: the re-baseline restates it with the others.
G1_CLOSURE_PASSES: Final[int] = 4  # Task 17a (the one regeneration, 2026-12-30): 6 -> 4


def test_g1s_default_closure_is_the_same_through_both_entry_points(tmp_path: Path) -> None:
    """Deterministic: its passes, and the pack, the propeller and the mass to the bit through both entry points."""
    size_as_built.cache_clear()
    closed = size_as_built(G1_ELECTRIC_FW, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           seed_database(tmp_path / "a.db"))
    size_as_built.cache_clear()
    run = run_design(G1_ELECTRIC_FW, tmp_path / "o", tmp_path / "b.db", with_aero_cad=False, with_sitl=False).sizing
    assert closed.passes == G1_CLOSURE_PASSES
    assert (run.battery_pack_name, run.propulsion_match.cruise_propeller) == (
        closed.sizing.battery_pack_name, closed.sizing.propulsion_match.cruise_propeller)
    assert run.mtow_kg == closed.sizing.mtow_kg


@pytest.mark.benchmark
@pytest.mark.skipif(os.environ.get(BENCHMARK_ENV) != "1", reason=f"a timing report: set {BENCHMARK_ENV}=1 to run it")
def test_benchmark_g1s_default_closure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app's own worker count, a fresh closure cache: the time, the target and the load, reported."""
    monkeypatch.delenv(WORKERS_ENV, raising=False)
    size_as_built.cache_clear()
    load, start = os.getloadavg()[0], time.perf_counter()
    closed = size_as_built(G1_ELECTRIC_FW, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION,
                           seed_database(tmp_path / "a.db"))
    report = {"seconds": round(time.perf_counter() - start, 1), "target_s": CLOSURE_TARGET_S,
              "load_before": round(load, 1), "load_after": round(os.getloadavg()[0], 1), "passes": closed.passes,
              "mtow_kg": closed.sizing.mtow_kg}
    print(f"[benchmark] g1 default closure: {json.dumps(report)}")
