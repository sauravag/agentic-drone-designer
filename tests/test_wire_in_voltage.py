"""The battery's voltage is chosen with the wire that goes with it, on a flat pod (pod and boom plan, Task 13a, the
controller's ruling on g1_vtail). Fewer cells in series draw more current through heavier wire: g1_vtail's matching
took two cells for 54 g less battery and did not see 0.13 to 0.15 kg more wire, and its closure took turns between two
packs for ever. Round pods keep their results until the re-baseline (the plan's notes)."""

import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY
from src.tools.as_built import closure
from src.tools.as_built.closure import size_as_built
from src.schemas.propulsion import PropulsionMatch
from src.tools.propulsion.matching import MatchContext, match_propulsion
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing import mission_solver
from tests.reference_designs import CASES
from tests.test_propulsion_matching import _context


def _by_series(context: MatchContext, series: int) -> PropulsionMatch:
    """The best set on `series` cells: every other count made far heavier (every count offered, the battery rule's
    too: this weighs the wire of each)."""
    return match_propulsion(replace(context, offered_series=None,
                                    wiring_kg=lambda m: 0.0 if m.series == series else 100.0))


def test_a_heavy_wire_at_one_voltage_moves_the_choice_to_another() -> None:
    plain = match_propulsion(_context())
    moved = match_propulsion(_context(wiring_kg=lambda m: 1.0 if m.series == plain.series else 0.0))
    assert moved.series != plain.series


def test_the_same_wire_at_every_voltage_changes_nothing() -> None:
    plain = match_propulsion(_context())
    assert match_propulsion(_context(wiring_kg=lambda _m: 0.25)).set_key == plain.set_key


def _contexts(monkeypatch: pytest.MonkeyPatch, case: str,
              knobs: Optional[dict[str, float]] = None) -> tuple[Any, list[MatchContext]]:
    seen: list[MatchContext] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    return mission_solver.size_aircraft(CASES[case], knobs or {}), seen


@pytest.mark.xfail(strict=True, reason=(
    "Task 13g finding: on g1 (for the retired g1_vtail) the 2-cell set's wire is 0.172 kg against the 4-cell's "
    "0.162 kg, not more than 50 g heavier as on g1_vtail"))
def test_a_flat_design_weighs_sizings_own_wire_lighter_at_more_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wire counted is sizing's estimate (`wiring_estimate`, the routed wiring's rule) of the set at this pass."""
    sizing, seen = _contexts(monkeypatch, "g1")  # Task 13g: g1, for the retired g1_vtail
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


def _bought_pack_kg(match: PropulsionMatch) -> float:
    """The rounded pack the match's own notes book (`match_result.pack_estimate`: whole strings of the class's cells)."""
    return float(next(re.search(r"rounded pack ([\d.]+) kg", n)[1] for n in match.notes if "rounded pack" in n))


def test_a_flat_design_ranks_its_voltages_on_the_pack_it_will_buy(monkeypatch: pytest.MonkeyPatch,
                                                                  kit_closure_db: Path) -> None:
    """With the wire counted, g1 took six cells for 5 g less storage, then bought a 6S4P pack 88 g heavier than the
    4S4P it would have flown on four. Each voltage is ranked on hardware, the pack as bought and the wire; here on
    g1's own kit, where the two packs part (the plain sizing is lighter, and there six cells win anyway)."""
    knobs = {ROOT_THICKNESS_SCALE_KEY: 1.06}
    closed = size_as_built(CASES["g1"], knobs, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, kit_closure_db)
    seen: list[MatchContext] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    sizing = mission_solver.size_aircraft(CASES["g1"], knobs, DEFAULT_ASSUMPTIONS, closure._sizing_input(closed.built))
    last = seen[-1]
    assert last.wiring_kg is not None

    def bought_kg(match: PropulsionMatch) -> float:
        return match.propulsion_mass_kg + _bought_pack_kg(match) + last.wiring_kg(match)
    totals = {series: bought_kg(_by_series(last, series)) for series in last.offered_series}  # the user's rule's
    assert bought_kg(sizing.propulsion_match) == pytest.approx(min(totals.values()), abs=1e-9), totals
    assert getattr(last, "storage_as_bought", False)


def test_a_round_design_ranks_on_storage_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    _, seen = _contexts(monkeypatch, "g1_hand")
    assert seen and not any(getattr(context, "storage_as_bought", False) for context in seen)
