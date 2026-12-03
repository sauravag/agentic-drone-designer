"""Ruling K-22: the closure explorer's full search is counted by lever (and by evaluation), not by option. Without a
clock, REQ_FAILED's search evaluates every one of its 8 levers in 21 evaluations; the production budget
(`CLOSURE_BUDGET_S`) was set from that full search's measured idle wall time (33.4-33.8 s, three runs; at the old 30 s
budget it stopped after 20 evaluations and cut `liion_max_c_rate`). The wall time itself is measured, not asserted: a
loaded machine (the Docker suite) would make such a test flaky, which is why the correctness tests search without a
clock."""

import math
from pathlib import Path
from typing import Final

import pytest

from src.agent import explorer
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from tests.reference_designs import REQ_FAILED

NO_BUDGET: Final[float] = math.inf
REQ_FAILED_LEVERS: Final[frozenset[str]] = frozenset({
    "combat_radius", "cruise_speed", "endurance", "liion_max_c_rate", "liion_specific_energy", "payload_mass",
    "propulsion", "runway"})
REQ_FAILED_EVALUATIONS: Final[int] = 21  # the reference design plus every lever's scan and bisection
MEASURED_FULL_SEARCH_S: Final[float] = 33.8  # the slowest of three idle runs (kit-fix Task 4 fix round 2)
BUDGET_HEADROOM: Final[float] = 1.3  # ruling K-22: about a third over the measured full search


@pytest.fixture(scope="module")
def counted_search(tmp_path_factory: pytest.TempPathFactory) -> tuple[list, int]:
    from src.tools.database.seed_data import seed_database

    db: Path = seed_database(tmp_path_factory.mktemp("db") / "catalog.db")
    calls: list[int] = []
    real = explorer.evaluate

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    patch = pytest.MonkeyPatch()
    patch.setattr(explorer, "evaluate", counted)
    try:
        options = explorer.explore_closure(REQ_FAILED, DEFAULT_ASSUMPTIONS, db, time_budget_s=NO_BUDGET)
    finally:
        patch.undo()
    return options, len(calls)


def test_the_full_search_evaluates_every_lever(counted_search: tuple[list, int]) -> None:
    options, evaluations = counted_search
    levers = [o.lever for o in options]
    assert len(levers) == len(set(levers)) == len(REQ_FAILED_LEVERS)
    assert set(levers) == REQ_FAILED_LEVERS
    assert not [o.lever for o in options if o.result.reason == explorer.TIME_BUDGET_REASON]
    assert evaluations == REQ_FAILED_EVALUATIONS


def test_the_budget_leaves_headroom_over_the_measured_full_search() -> None:
    assert explorer.CLOSURE_BUDGET_S >= BUDGET_HEADROOM * MEASURED_FULL_SEARCH_S
