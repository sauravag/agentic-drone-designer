"""Ruling K-22: the closure explorer's full search is counted by lever (and by evaluation), not by option. Without a
clock, REQ_FAILED's search evaluates every one of its 8 levers in 21 evaluations; the production budget
(`CLOSURE_BUDGET_S`) was set from that full search's measured idle wall time (33.4-33.8 s, three runs; at the old 30 s
budget it stopped after 20 evaluations and cut `liion_max_c_rate`). Ruling K-39 re-measured it after K-38: 41.4-41.9 s,
so the budget is 55 s. Kit-fix Task 17 (Step 3) re-measured it with the kit closure in `evaluate`: 40.5-40.6 s (REQ_FAILED
never closes, so no evaluation reaches a kit), and the budget stays 55 s. The improvement explorer ranks on the model
estimate (K-58): g1's ranking takes 7.1 s of its 10 s budget. The wall time itself is measured, not asserted: a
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
# The slowest of three idle runs: 33.8 s at kit-fix Task 4 fix round 2; 41.9 s after K-38 (K-39 fix round, runs
# 41.9 / 41.5 / 41.4 s); 40.6 s at the kit-fix Step 3 re-baseline (Task 17, runs 40.5 / 40.6 / 40.5 s, cold process,
# 21 evaluations each, no lever cut).
MEASURED_FULL_SEARCH_S: Final[float] = 40.6
# Task 17: g1's improvement ranking (the reference and six levers on the model estimate, K-58), up to the chosen
# option's kit closure, which runs outside the budget: slowest of three idle runs 7.1 / 7.1 / 7.1 s (total with the
# closure 10.6-10.7 s).
MEASURED_IMPROVEMENT_RANKING_S: Final[float] = 7.1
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


def test_the_improvement_budget_leaves_headroom_over_the_measured_ranking() -> None:
    """Task 17 (K-22/K-58): the ranking that the improvement budget covers keeps the same headroom."""
    assert explorer.IMPROVEMENT_BUDGET_S >= BUDGET_HEADROOM * MEASURED_IMPROVEMENT_RANKING_S
