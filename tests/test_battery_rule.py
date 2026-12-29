"""The battery's series count on a flat pod: the user's rule (2026-12-25, pod and boom plan Task 13e).

"Your proposal is fine but when two packs are close the app should pick the lighter one." Offered by default by take-off
weight: up to 5 kg 4S and 6S, 5 to 10 kg 6S and 12S, over 10 kg 12S (basis: the battery survey of 2026-12-25). Other
counts stay available behind one rule-level setting. Among the offered packs the matcher keeps its rule: the lightest
hardware + pack as bought + wire. The weight class is the closure's own weight, held once it has changed."""

from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.knobs import ALL_SERIES_COUNTS_KEY, BATTERY_CLASS_KG_KEY, OVERRIDE_BOUNDS
from src.schemas.state import SizingOutput
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.propulsion.matching import MatchContext, match_propulsion
from src.tools.propulsion.series_offer import offered_series
from src.tools.sizing import mission_solver
from src.tools.sizing.battery_rule import offered_for
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT, ROOT
from tests.test_propulsion_matching import _context


@pytest.mark.parametrize(("kg", "series"), [(1.5, (4, 6)), (3.56, (4, 6)), (5.0, (4, 6)), (5.01, (6, 12)),
                                            (10.0, (6, 12)), (10.01, (12,)), (25.0, (12,))])
def test_the_counts_offered_follow_the_take_off_weight(kg: float, series: tuple[int, ...]) -> None:
    assert offered_series(kg) == series


def test_the_matcher_offers_only_the_counts_it_is_given() -> None:
    plain = match_propulsion(_context())
    others = tuple(s for s in range(2, 13) if s != plain.series)
    held = match_propulsion(_context(offered_series=others[:2]))
    assert held.series in others[:2]


def test_among_the_offered_counts_the_lightest_set_wins() -> None:
    """No bias towards a common count: of two offered counts the objective decides, as it does without the rule."""
    plain = match_propulsion(_context())
    both = match_propulsion(_context(offered_series=(plain.series, plain.series + 1)))
    assert both.set_key == plain.set_key


def test_no_offered_count_that_works_is_said_plainly() -> None:
    with pytest.raises(Exception, match="series counts offered: 40S"):
        match_propulsion(_context(offered_series=(40,)))


def test_the_rule_level_setting_switches_every_count_on() -> None:
    assert OVERRIDE_BOUNDS[ALL_SERIES_COUNTS_KEY] == (0.0, 1.0)
    params = {ALL_SERIES_COUNTS_KEY: 1.0, BATTERY_CLASS_KG_KEY: 0.0}
    assert offered_for(params, None, 3.5) is None
    assert offered_for({**params, ALL_SERIES_COUNTS_KEY: 0.0}, None, 3.5) == (4, 6)


def test_a_held_class_and_a_pin_come_before_the_designs_own_weight() -> None:
    params = {ALL_SERIES_COUNTS_KEY: 0.0, BATTERY_CLASS_KG_KEY: 6.0}
    assert offered_for(params, None, 3.5) == (6, 12)
    assert offered_for(params, ("cell", 4, 8), 3.5) == (4,)


def test_neither_setting_is_a_knob_the_agent_can_move() -> None:
    from src.agent.agent_schemas import Knob
    from src.schemas.changes import KnobChanges

    for key in (ALL_SERIES_COUNTS_KEY, BATTERY_CLASS_KG_KEY):
        assert key not in Knob.__args__ and key not in KnobChanges.model_fields


def _contexts(monkeypatch: pytest.MonkeyPatch, case: str, knobs: dict[str, float]) -> tuple[SizingOutput, list[Any]]:
    seen: list[MatchContext] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    return mission_solver.size_aircraft(CASES[case], knobs), seen


@pytest.mark.parametrize("case", ["g1"])
def test_a_flat_design_is_offered_four_and_six_cells(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    sizing, seen = _contexts(monkeypatch, case, {})
    assert seen and all(context.offered_series == (4, 6) for context in seen)
    assert sizing.propulsion_match.series in (4, 6)


def test_a_round_design_is_offered_every_count(monkeypatch: pytest.MonkeyPatch) -> None:
    _, seen = _contexts(monkeypatch, "g1_hand", {})
    assert seen and all(context.offered_series is None for context in seen)


def test_with_every_count_on_a_flat_design_is_offered_every_count(monkeypatch: pytest.MonkeyPatch) -> None:
    _, seen = _contexts(monkeypatch, "g1", {ALL_SERIES_COUNTS_KEY: 1.0})
    assert seen and all(context.offered_series is None for context in seen)


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    db = tmp_path_factory.mktemp("battery_rule") / "c.db"
    seed_database(db)
    return db


def _scripted(monkeypatch: pytest.MonkeyPatch, case: str, masses: list[float], db: Path) -> list[dict[str, float]]:
    """`closure._pass` replaced by states of `case`'s first sizing at the given MTOWs, each with a stand-in kit; what
    each pass was asked with is returned."""
    sizing = size_aircraft(CASES[case], ROOT if case == "g1" else {})
    bom = select_bom(db, component_needs(sizing, CASES[case]), A)
    pod = FLAT if case == "g1" else closure.sized_pod(sizing)
    asked: list[dict[str, float]] = []
    left = iter(masses)

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        asked.append(dict(inputs.overrides))
        built = BuiltMass({"fuselage": 0.6}, pod, 0.11)
        return ClosureState(sizing.model_copy(update={"mtow_kg": next(left)}), bom, sized_on, built, 0.11)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    return asked


def test_a_closure_whose_weight_crosses_a_class_holds_the_new_class(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """The class is the closure's own weight: a pass past 5 kg restarts the closure with the 5-10 kg class held, and a
    later pass under 5 kg keeps it (as a design past Group 1 stays round)."""
    asked = _scripted(monkeypatch, "g1", [4.8, 5.2, 4.9, 4.9], db)
    closed = closure._close(closure._Inputs(CASES["g1"], ROOT, A, S, db))
    assert BATTERY_CLASS_KG_KEY not in asked[0] and BATTERY_CLASS_KG_KEY not in asked[1]
    assert len(asked) == 4 and all(over.get(BATTERY_CLASS_KG_KEY) == pytest.approx(5.2) for over in asked[2:])
    assert closed.rule_overrides[BATTERY_CLASS_KG_KEY] == pytest.approx(5.2)
    assert any("6S and 12S" in note and "held" in note for note in closed.notes)


def test_the_class_rule_leaves_a_round_closure_alone(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    asked = _scripted(monkeypatch, "g1_hand", [4.8, 5.2, 5.2], db)
    closure._close(closure._Inputs(CASES["g1_hand"], {}, A, S, db))
    assert all(BATTERY_CLASS_KG_KEY not in over for over in asked)


def test_a_cad_rerun_sizes_on_the_closures_own_rule_settings() -> None:
    """What the closure decided by rule (a held class, a stepped root, a pinned pack) the CAD re-run sizes on too."""
    fields = closure.ClosedDesign.__dataclass_fields__
    assert "rule_overrides" in fields and "pack_pin" in fields


def test_a_match_context_offers_every_count_unless_told() -> None:
    context = _context()
    assert context.offered_series is None
    assert replace(context, offered_series=(4, 6)).offered_series == (4, 6)


def test_a_hybrid_is_offered_every_count() -> None:
    """Ruling R1 (2026-12-26): the user's rule came from battery aircraft; a hybrid's bus is set by its generator and its
    pack is a buffer, so a series hybrid is offered every count."""
    params = {ALL_SERIES_COUNTS_KEY: 0.0, BATTERY_CLASS_KG_KEY: 0.0}
    assert offered_for(params, None, 9.0, is_hybrid=True) is None
    assert offered_for(params, None, 9.0, is_hybrid=False) == (6, 12)


def test_the_four_hour_hybrid_g1_is_offered_every_count(monkeypatch: pytest.MonkeyPatch) -> None:
    # Task 17a: its genset now puts it on a round pod (it was flat); the rule under test does not depend on the pod
    hybrid = CASES["g1"].model_copy(update={"endurance_hours": 4.0, "propulsion_type": "series_hybrid"})
    seen: list[MatchContext] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    sizing = mission_solver.size_aircraft(hybrid)
    assert sizing.propulsion_type == "series_hybrid" and seen and all(c.offered_series is None for c in seen)


def test_a_class_change_drops_the_pin(monkeypatch: pytest.MonkeyPatch, db: Path) -> None:
    """Review I4: a pinned 4S whose closure crosses 5 kg starts again in the 6S-12S class without the pin, whose series
    the new class may not offer."""
    sizing = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(sizing, CASES["g1"]), A)
    left = iter([4.8, 5.2, 4.9, 4.9])
    pins: list[Any] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        pins.append(inputs.pack_pin)
        built = BuiltMass({"fuselage": 0.6}, FLAT, 0.11)
        return ClosureState(sizing.model_copy(update={"mtow_kg": next(left)}), bom, sized_on, built, 0.11)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    pin = ("Molicel INR-21700-P42A", 4, 4)
    closure._close(closure._Inputs(CASES["g1"], ROOT, A, S, db, pack_pin=pin))
    assert pins[:2] == [pin, pin] and pins[2:] == [None, None]
