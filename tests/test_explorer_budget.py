"""Ruling K-22: the closure explorer's full search is counted by lever (and by evaluation), not by option. Without a
clock, REQ_FAILED's search evaluates every one of its 8 levers in 21 evaluations; the production budget
(`CLOSURE_BUDGET_S`) was set from that full search's measured idle wall time (33.4-33.8 s, three runs; at the old 30 s
budget it stopped after 20 evaluations and cut `liion_max_c_rate`). Ruling K-39 re-measured it after K-38: 41.4-41.9 s,
so the budget is 55 s. Kit-fix Task 17 (Step 3) re-measured it with the kit closure in `evaluate`: 40.5-40.6 s (REQ_FAILED
never closes, so no evaluation reaches a kit), and the budget stays 55 s. Ruling K-67 then put the closure explorer's
levers on the model estimate too (the chosen option alone is closed on its kit): 40.5-40.9 s. The improvement explorer ranks on the model
estimate (K-58): g1's ranking takes 6.6 s and the EPP reference's 13.1 s of its 18 s budget (later-queue Task 15).
The wall time itself is measured, not asserted: a loaded machine (the Docker suite) would make such a test flaky,
which is why the correctness tests search without a clock."""

import math
from pathlib import Path
from typing import Final

import pytest

from src.agent import explorer
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from tests.reference_designs import G1_CUSTOM_PAYLOAD, REQ_FAILED

NO_BUDGET: Final[float] = math.inf
REQ_FAILED_LEVERS: Final[frozenset[str]] = frozenset({
    "combat_radius", "cruise_speed", "endurance", "liion_power_cell_max_c_rate", "payload_mass",
    "propulsion", "runway"})
REQ_FAILED_EVALUATIONS: Final[int] = 20  # the reference design plus every lever's scan and bisection (21 before Task 17a)
# Ruling K-67: plus the kit closure of the first-ranked closing option, outside the budget. Since payload placement's
# final review I1 the first, liion_specific_energy, no longer closes as built (no kit: sizing flies the pod its parts
# need, and at 45.95 kg its propulsion match does not settle in 12 passes), so the next, propulsion (series hybrid,
# 49.11 kg), was closed too: two closures. Task 17a: the first is now endurance (1.1 h), which closes as built: one.
REQ_FAILED_CHOSEN_CLOSURES: Final[int] = 1
# The slowest of three idle runs: 33.8 s at kit-fix Task 4 fix round 2; 41.9 s after K-38 (K-39 fix round, runs
# 41.9 / 41.5 / 41.4 s); 40.6 s at the kit-fix Step 3 re-baseline (Task 17, runs 40.5 / 40.6 / 40.5 s, cold process,
# 21 evaluations each, no lever cut). K-67 (levers on the model estimate): the budgeted search, up to the chosen
# option's kit closure, 40.9 / 40.5 / 40.8 s (that closure adds 9.5-9.6 s outside the budget). Later-queue Task 15
# (rulings L-8, L-14; cold process, idle host, 2026-12-11): 37.4 / 37.0 / 37.6 s, 8 levers, none cut (the chosen
# option's kit closure adds 8.8-8.9 s outside the budget).
MEASURED_FULL_SEARCH_S: Final[float] = 37.6
# Task 17: g1's improvement ranking (the reference and six levers on the model estimate, K-58), up to the chosen
# option's kit closure, which runs outside the budget: slowest of three idle runs 7.1 / 7.1 / 7.1 s (total with the
# closure 10.6-10.7 s). Later-queue Task 15: 6.6 / 6.6 / 6.6 s (total with the closure 16.7-16.9 s).
MEASURED_IMPROVEMENT_RANKING_S: Final[float] = 6.6
# Later-queue Task 15 (L-14): the EPP reference's improvement ranking (g1_epp_hand, six levers on the model estimate)
# with no budget, up to the chosen option's kit closure: 13.0 / 13.1 / 13.1 s. Under the old 10 s budget it stopped at
# 10.3 s and cut `liion_max_c_rate` (three runs). Its kit closures run outside the budget: two tried (the first
# closing option stops closing as built), about 140 s each, 291-294 s in all.
MEASURED_EPP_IMPROVEMENT_RANKING_S: Final[float] = 13.1
# Later-queue Task 15 (L-8): the kit-eligible failing design's closure search (G1 electric 5 h held to Group 1, below),
# with no budget, up to the chosen options' kit closures: 54.1 / 54.4 / 54.2 s on the idle host (59.0 s in Docker).
# Slower than REQ_FAILED: its levers are G1 designs whose model-estimate sizing now runs the K-36 pod search (L-8).
MEASURED_KIT_ELIGIBLE_SEARCH_S: Final[float] = 54.4
# Ruling L-21: the K-22 headroom is kept against the worst environment measured, Docker (the suite runs there, in
# loaded shards): the same search took 59.0 s in Docker, where the old 55 s budget cut a lever.
MEASURED_DOCKER_KIT_ELIGIBLE_SEARCH_S: Final[float] = 59.0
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
        options = explorer.explore_closure(REQ_FAILED, DEFAULT_ASSUMPTIONS, db, DEFAULT_FABRICATION,
                                           time_budget_s=NO_BUDGET)
    finally:
        patch.undo()
    return options, len(calls)


def test_the_full_search_evaluates_every_lever(counted_search: tuple[list, int]) -> None:
    options, evaluations = counted_search
    levers = [o.lever for o in options]
    assert len(levers) == len(set(levers)) == len(REQ_FAILED_LEVERS)
    assert set(levers) == REQ_FAILED_LEVERS
    assert not [o.lever for o in options if o.result.reason == explorer.TIME_BUDGET_REASON]
    assert evaluations == REQ_FAILED_EVALUATIONS + REQ_FAILED_CHOSEN_CLOSURES


def test_the_budget_leaves_headroom_over_the_measured_full_search() -> None:
    assert explorer.CLOSURE_BUDGET_S >= BUDGET_HEADROOM * MEASURED_FULL_SEARCH_S


def test_the_closure_budget_leaves_headroom_over_the_kit_eligible_search() -> None:
    """Later-queue Task 15 (L-8): the slowest measured closure search keeps the K-22 headroom too."""
    assert explorer.CLOSURE_BUDGET_S >= BUDGET_HEADROOM * MEASURED_KIT_ELIGIBLE_SEARCH_S


def test_the_closure_budget_leaves_headroom_over_the_docker_search() -> None:
    """Ruling L-21: the >= 1.3x rule holds against the Docker measurement too."""
    assert explorer.CLOSURE_BUDGET_S >= BUDGET_HEADROOM * MEASURED_DOCKER_KIT_ELIGIBLE_SEARCH_S


def test_the_improvement_budget_leaves_headroom_over_the_measured_ranking() -> None:
    """Task 17 (K-22/K-58): the ranking that the improvement budget covers keeps the same headroom."""
    assert explorer.IMPROVEMENT_BUDGET_S >= BUDGET_HEADROOM * MEASURED_IMPROVEMENT_RANKING_S


def test_the_improvement_budget_leaves_headroom_over_the_epp_ranking() -> None:
    """Later-queue Task 15 (L-14): the EPP reference's ranking, the slowest measured, keeps the same headroom."""
    assert explorer.IMPROVEMENT_BUDGET_S >= BUDGET_HEADROOM * MEASURED_EPP_IMPROVEMENT_RANKING_S


# Ruling K-67: a failing design (G1 at 4 h until later-queue Task 15) whose levers' options are Group 1 designs a
# kit covers. Each would be a 14-54 s kit closure; on the model estimate (K-58 applied to the closure explorer) every
# lever is evaluated inside the production budget, and only the returned closing option is closed on its kit.
# Later-queue Task 15: since the QAA2814 rows (4b4aa69) G1 at 4 h closes, on electric too (7.93 kg), so the failing
# input is G1 electric at 5 h held to Group 1: it sizes to 10.76 kg (Group 2) and its levers' closing options are
# Group 1 kit designs (measured: 9 options, none cut, 161 s with the chosen options' kit closures). Task 11c: that
# mission keeps its 1.0 kg Custom payload (G1_CUSTOM_PAYLOAD); the G1 reference's lighter Raptor yields no failing input
# at 5 h.
KIT_ELIGIBLE_FAILED_ENDURANCE_H: Final[float] = 5.0
KIT_ELIGIBLE_FAILED_GROUP: Final[int] = 1


def test_a_kit_eligible_failing_design_evaluates_every_lever_within_the_budget(tmp_path: Path) -> None:
    from src.tools.database.seed_data import seed_database

    db = seed_database(tmp_path / "catalog.db")
    req = G1_CUSTOM_PAYLOAD.model_copy(update={"endurance_hours": KIT_ELIGIBLE_FAILED_ENDURANCE_H,
                                               "propulsion_type": "electric",
                                               "group_constraint": KIT_ELIGIBLE_FAILED_GROUP})

    options = explorer.explore_closure(req, DEFAULT_ASSUMPTIONS, db, DEFAULT_FABRICATION)  # the production budget

    assert options and not [o.lever for o in options if o.result.reason == explorer.TIME_BUDGET_REASON]
    assert all(o.basis == explorer.MODEL_ESTIMATE_BASIS_NOTE for o in options)
    kit_closed = [o for o in options if o.kit_closed]
    assert len(kit_closed) <= explorer.MAX_KIT_CLOSURE_TRIES and options[0].kit_closed
