"""The battery's voltage is chosen with the wire that goes with it, on a flat pod (pod and boom plan, Task 13a, the
controller's ruling on g1_vtail). Fewer cells in series draw more current through heavier wire: g1_vtail's matching
took two cells for 54 g less battery and did not see 0.13 to 0.15 kg more wire, and its closure took turns between two
packs for ever. Round pods keep their results until the re-baseline (the plan's notes)."""

from dataclasses import replace
from typing import Any

import pytest

from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.matching import MatchContext, match_propulsion
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing import mission_solver
from tests.reference_designs import CASES
from tests.test_propulsion_matching import _context


def _by_series(context: MatchContext, series: int) -> PropulsionMatch:
    """The best set on `series` cells: every other count made far heavier."""
    return match_propulsion(replace(context, wiring_kg=lambda m: 0.0 if m.series == series else 100.0))


def test_a_heavy_wire_at_one_voltage_moves_the_choice_to_another() -> None:
    plain = match_propulsion(_context())
    moved = match_propulsion(_context(wiring_kg=lambda m: 1.0 if m.series == plain.series else 0.0))
    assert moved.series != plain.series


def test_the_same_wire_at_every_voltage_changes_nothing() -> None:
    plain = match_propulsion(_context())
    assert match_propulsion(_context(wiring_kg=lambda _m: 0.25)).set_key == plain.set_key


def _contexts(monkeypatch: pytest.MonkeyPatch, case: str) -> tuple[Any, list[MatchContext]]:
    seen: list[MatchContext] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    return mission_solver.size_aircraft(CASES[case], {}), seen


def test_a_flat_design_weighs_sizings_own_wire_lighter_at_more_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wire counted is sizing's estimate (`wiring_estimate`, the routed wiring's rule) of the set at this pass."""
    sizing, seen = _contexts(monkeypatch, "g1_vtail")
    assert not sized_pod(sizing).is_round and seen
    last = seen[-1]
    assert last.wiring_kg is not None
    assert last.wiring_kg(sizing.propulsion_match) == pytest.approx(sizing.estimated_wiring_kg, rel=1e-9)
    two, four = (last.wiring_kg(_by_series(last, series)) for series in (2, 4))
    assert two > four + 0.05
    assert sizing.propulsion_match.series > 2


def test_a_round_design_counts_no_wire_in_its_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, seen = _contexts(monkeypatch, "g1_hand")
    assert sized_pod(sizing).is_round
    assert seen and all(context.wiring_kg is None for context in seen)
