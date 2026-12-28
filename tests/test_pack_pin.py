"""A cycle-breaker that holds (pod and boom plan Task 13e, part 2).

Task 13a's pin was dropped when the matcher changed the series under it: g1_vtail pinned 6S5P, then the matcher chose
4S8P and the pin no longer applied. When a closure alternates between packs, the whole pack is pinned now: its cell,
its series and its strings. Under the pin the matcher is offered that series count and that cell's voltage class
alone, and the pack may only gain a string when it no longer holds the energy or the peak power. A pinned run settles,
or says plainly what still alternates."""

import re
from pathlib import Path
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.pack_draw import PackDraw
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.database.matcher import select_bom
from src.tools.database.packs import build_pack, class_cells, held_pack
from src.tools.database.seed_data import seed_database
from src.tools.sizing import mission_solver
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT, ROOT

CELL = "Molicel INR-18650-P30B"


def _d(energy_wh: float, peak_w: float) -> PackDraw:
    """`energy_wh` drawn at `peak_w`, no reserve."""
    return PackDraw.single(peak_w, energy_wh * 3600.0, 0.0)


def _cell() -> Any:
    return next(c for c in class_cells(CELL) if c.name == CELL)


def test_a_pinned_pack_keeps_its_strings_while_it_holds() -> None:
    small = build_pack(_cell(), 6, _d(400.0, 300.0), A)
    pin = (CELL, 6, small.parallel + 2)
    held = held_pack(pin, 6, _d(400.0, 300.0), A)
    assert (held.cell_name, held.series, held.parallel) == pin and held.mass_kg > small.mass_kg


@pytest.mark.parametrize("more", ["energy", "power"])
def test_a_pinned_pack_gains_strings_only_when_it_no_longer_holds(more: str) -> None:
    pin = (CELL, 6, 3)
    draw = _d(1600.0, 300.0) if more == "energy" else _d(400.0, 6000.0)
    needed = build_pack(_cell(), 6, draw, A)
    held = held_pack(pin, 6, draw, A)
    assert needed.parallel > 3 and held.parallel == needed.parallel and held.cell_name == CELL


def test_a_pin_at_another_series_is_said_plainly() -> None:
    with pytest.raises(ValueError, match="pinned at 4S"):
        held_pack((CELL, 4, 8), 6, _d(400.0, 300.0), A)


def test_sizing_on_a_pin_keeps_its_series_and_its_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    """g1_vtail's matcher took 4S8P under a 6S5P pin; held, it is offered six cells of the pinned cell's class (Task 13g:
    on g1, for the retired g1_vtail)."""
    seen: list[Any] = []
    real = mission_solver._match_context
    monkeypatch.setattr(mission_solver, "_match_context", lambda ev: seen.append(real(ev)) or seen[-1])
    sizing = size_aircraft(CASES["g1"], ROOT, pack_pin=(CELL, 6, 5))
    assert seen and all(c.offered_series == (6,) and c.pinned_cell == CELL for c in seen)
    assert sizing.battery_cell_name == CELL and sizing.battery_series == 6 and sizing.battery_parallel >= 5


@pytest.fixture(scope="module")
def g1_first(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Any, Path]:
    db = tmp_path_factory.mktemp("pack_pin") / "c.db"
    seed_database(db)
    sizing = size_aircraft(CASES["g1"], ROOT)
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A), db


def _pack(base: Any, series: int, parallel: int, mass_kg: float, wh: float) -> Any:
    return base.model_copy(update={"name": f"{CELL} {series}S{parallel}P", "cell_name": CELL, "series": series,
                                   "parallel": parallel, "mass_kg": mass_kg, "capacity_wh": wh})


def _script(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path], turns: list[Any], pinned: Any,
            kit_turns: bool = False) -> list[Any]:
    """`closure._pass` scripted: packs take turns until a pin reaches the pass, then `pinned`; with `kit_turns` the
    pinned passes take turns between a kit and none. Returns what each pass was asked with (inputs, sized_on)."""
    s, bom, _ = g1_first
    asked: list[Any] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        asked.append((inputs, sized_on))
        pin = inputs.pack_pin
        pack = turns[(len(asked) - 1) % len(turns)] if pin is None else pinned
        no_kit = pin is not None and kit_turns and len(asked) % 2 == 1
        built = None if no_kit else BuiltMass({"fuselage": 0.6}, FLAT, 0.11)
        sizing = s.model_copy(update={"battery_pack_name": pack.name, "battery_energy_j": 250.0 * 3600.0,
                                      "battery_peak_power_w": 100.0})  # only the 288 Wh pack holds 250 Wh
        return ClosureState(sizing, bom.model_copy(update={"battery": pack}), sized_on, built, 0.11,
                            "a refusal" if no_kit else None)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    return asked


def _packs(g1_first: tuple[Any, Any, Path]) -> tuple[Any, Any]:
    base = g1_first[1].battery
    return _pack(base, 6, 4, 1.30, 216.0), _pack(base, 4, 8, 1.40, 288.0)


def test_packs_of_two_series_taking_turns_pin_the_whole_pack_and_settle(monkeypatch: pytest.MonkeyPatch,
                                                                       g1_first: tuple[Any, Any, Path]) -> None:
    """The made-up case: 6S4P and 4S8P take turns (the series changes under the old pin); the pin holds the lightest
    pack that holds the energy at the cycle's heaviest mass, with its series, and the run settles on it."""
    six, four = _packs(g1_first)
    asked = _script(monkeypatch, g1_first, [six, four], four)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert closed.sizing.structure_source == "kit" and closed.bom.battery.name == four.name
    assert closed.pack_pin == (CELL, 4, 8)
    pinned = [inputs for inputs, _ in asked if inputs.pack_pin is not None]
    assert pinned and all(inputs.pack_pin == (CELL, 4, 8) for inputs in pinned)
    assert any("pinned" in note and four.name in note for note in closed.notes)
    assert closed.passes == len(asked)


def test_a_pinned_run_that_still_alternates_says_what_alternates_and_holds_the_pin(
        monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path]) -> None:
    """Under the pin a pass without a kit keeps the pin (nothing is sized on a kit there); a run whose kit still comes
    and goes is resolved as any cycle (K-57) and says plainly what still alternates under the pin."""
    six, four = _packs(g1_first)
    asked = _script(monkeypatch, g1_first, [six, four], four, kit_turns=True)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert closed.sizing.structure_source == closure.CYCLE_RESOLVED_KIT_SOURCE
    assert any(re.search(r"pinned .*4S8P.* did not settle.*kit yes/no", note) for note in closed.notes)
    after = asked[next(i for i, (inputs, _) in enumerate(asked) if inputs.pack_pin is not None):]
    assert any(sized_on is None for _, sized_on in after)
    assert all(inputs.pack_pin == (CELL, 4, 8) for inputs, _ in after)


def test_a_round_closure_keeps_task_13as_pin(g1_first: tuple[Any, Any, Path]) -> None:
    """Round designs keep their results until the re-baseline: g1_epp_hand's passes took turns between two cells at
    4S, a kit cycle Task 13a's pin never caught; the whole-pack pin left it at 7.1 kg with no spar."""
    from src.tools.as_built.pack_pin import _pack_pin

    s, bom, _ = g1_first
    six, four = _packs(g1_first)
    round_sizing = s.model_copy(update={"pod": None})
    other = _pack(bom.battery, 6, 5, 1.35, 270.0).model_copy(update={"cell_name": "Molicel INR-21700-P45B"})

    def state(pack: Any, kit: bool, sizing: Any = round_sizing) -> ClosureState:
        built = BuiltMass({"fuselage": 0.6}, FLAT, 0.11) if kit else None
        return ClosureState(sizing.model_copy(update={"battery_pack_name": pack.name}),
                            bom.model_copy(update={"battery": pack}), None, built, 0.11, None if kit else "no")
    assert _pack_pin([state(six, True), state(other, False)]) is None  # a kit/no-kit cycle
    assert _pack_pin([state(six, True), state(four, True)]) is None  # two series counts
    assert _pack_pin([state(six, True), state(other, True)]) is not None  # Task 13a's own case
    assert _pack_pin([state(six, True, s), state(four, False, s)]) is not None  # a flat closure: the whole pack


def test_the_pin_is_the_lightest_pack_that_holds_at_the_heaviest_mass(g1_first: tuple[Any, Any, Path]) -> None:
    """Review M1: under "pick the lighter" the pin is the lightest pack of the cycle that holds the energy and peak
    power the cycle's heaviest pass needs; when none holds, the one with the most energy (it gains strings)."""
    from src.tools.as_built.pack_pin import _pick

    base = g1_first[1].battery
    small = _pack(base, 6, 3, 1.00, 160.0)
    light = _pack(base, 6, 4, 1.20, 220.0)
    heavy = _pack(base, 4, 8, 1.40, 300.0)
    weak = light.model_copy(update={"name": "weak", "max_c_rate": 0.5})
    # 200 Wh delivered at 50 W (under 0.25C): a 220 Wh pack uses at most 200 / (0.95 x 0.97) = 217 Wh of it
    assert _pick([small, light, heavy], _d(200.0, 50.0)) == (light, True)
    assert _pick([small, weak, heavy], _d(200.0, 50.0)) == (weak, True)  # weak: 110 W at 0.5 C, enough
    assert _pick([small, weak, heavy], _d(200.0, 500.0)) == (heavy, True)
    assert _pick([small, light], _d(400.0, 50.0)) == (light, False)


def test_a_pin_whose_pass_gains_a_string_is_raised_and_never_comes_back_down(
        monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path]) -> None:
    """Task 13e fix round 2: under the pin the pack may only gain a string. g1_vtail at root 1.06 took turns between
    6S5P and 6S6P under its pin; once a pinned pass needs a string more, the pin is raised to it."""
    # Arrange: 6S4P and 4S8P take turns (the pin goes to 4S8P); under the pin every other pass needs 4S9P
    six, four = _packs(g1_first)
    nine = _pack(g1_first[1].battery, 4, 9, 1.55, 324.0)
    s, bom, _ = g1_first
    asked: list[Any] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        asked.append(inputs)
        pin = inputs.pack_pin
        if pin is None:
            pack = (six, four)[(len(asked) - 1) % 2]
        else:  # what `packs.held_pack` gives: the pin's strings, or more where the mass needs them
            pack = nine if pin[2] == 9 or len(asked) % 2 == 0 else four
        sizing = s.model_copy(update={"battery_pack_name": pack.name, "battery_energy_j": 250.0 * 3600.0,
                                      "battery_peak_power_w": 100.0})
        built = BuiltMass({"fuselage": 0.6}, FLAT, 0.11)
        return ClosureState(sizing, bom.model_copy(update={"battery": pack}), sized_on, built, 0.11, None)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    # Act
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    # Assert: raised at the first pinned pass that gained a string, and held there
    pins = [inputs.pack_pin for inputs in asked if inputs.pack_pin is not None]
    assert (CELL, 4, 9) in pins, pins
    raised = pins.index((CELL, 4, 9))
    assert pins[:raised] and all(pin == (CELL, 4, 8) for pin in pins[:raised])
    assert all(pin == (CELL, 4, 9) for pin in pins[raised:])
    assert closed.pack_pin == (CELL, 4, 9) and closed.bom.battery.name == nine.name
    assert closed.sizing.structure_source == "kit"


# ------------------------------------------------------------------ Task 13r: a raised pin re-pins a lighter pack


def _pinned_pack(cell_name: str, series: int, parallel: int):  # type: ignore[no-untyped-def]
    from src.tools.database.packs import pack_of
    cell = next(c for c in class_cells(cell_name, A) if c.name == cell_name)
    return pack_of(cell, series, parallel, A)


# g1 at Task 13r (item 1's CG): its closure's packs took turns between Molicel M35A 6S4P (1.268 kg) and Samsung 50E
# 6S3P (1.377 kg); M35A 6S4P was pinned, and its pinned pass drew about 280 Wh, where M35A needs a fifth string
# (6S5P, 1.584 kg) and Samsung 6S3P still holds.
G1_RAISED_DRAW = PackDraw(segments=((95.0, 224.0 * 3600.0),), reserve=0.2, peak_power_w=264.0)
M35A, SAMSUNG = "Molicel INR-18650-M35A", "Samsung INR21700-50E"


def test_g1s_raised_pin_goes_to_the_lighter_pack_of_its_cycle_that_holds() -> None:
    from src.tools.as_built.pack_pin import repin
    # Arrange
    cycle = (_pinned_pack(M35A, 6, 4), _pinned_pack(SAMSUNG, 6, 3))
    raised = (M35A, 6, 5)
    # Act
    found = repin(raised, G1_RAISED_DRAW, cycle, frozenset({cycle[0].name}))
    # Assert
    assert found is not None and found.name == f"{SAMSUNG} 6S3P"


def test_no_re_pin_when_no_other_pack_holds_or_is_lighter() -> None:
    from src.tools.as_built.pack_pin import repin
    cycle = (_pinned_pack(M35A, 6, 4), _pinned_pack(SAMSUNG, 6, 3))
    assert repin((M35A, 6, 5), G1_RAISED_DRAW, cycle, frozenset({p.name for p in cycle})) is None  # all tried
    assert repin((SAMSUNG, 6, 2), G1_RAISED_DRAW, cycle, frozenset({cycle[1].name})) is None  # raised is lighter


def test_re_pins_of_a_three_pack_cycle_never_reopen_and_end() -> None:
    """Each re-pin takes a pack not tried before, so a cycle of n packs re-pins at most n - 1 times."""
    from src.tools.as_built.pack_pin import repin
    # Arrange: three packs; every one holds a light draw, and the raised pack is heavier than all of them
    cycle = (_pinned_pack(M35A, 6, 4), _pinned_pack(SAMSUNG, 6, 3), _pinned_pack("Molicel INR-21700-P50B", 6, 3))
    light = PackDraw(segments=((95.0, 150.0 * 3600.0),), reserve=0.2, peak_power_w=264.0)
    tried, chain = frozenset({cycle[0].name}), []
    # Act
    while (found := repin((M35A, 6, 6), light, cycle, tried)) is not None:
        chain.append(found.name)
        tried = tried | {found.name}
    # Assert: the lightest untried first, each once, then none
    assert len(chain) == len(set(chain)) == 2 and set(chain) | {cycle[0].name} == {p.name for p in cycle}
    assert [p.mass_kg for p in cycle if p.name == chain[0]][0] <= [p.mass_kg for p in cycle if p.name == chain[1]][0]


# ------------------------------------------------------------------ review of Task 13r (B): the lightest raise seen


def test_a_re_pinned_pack_that_is_raised_goes_back_to_the_lighter_earlier_raise() -> None:
    """g1's cycle, synthetic: M35A 6S4P pinned, raised to 6S5P (1.584 kg) and re-pinned to Samsung 6S3P; when the
    Samsung pass then needs 6S4P (heavier than M35A 6S5P), the pin goes back to M35A 6S5P, not up to Samsung 6S4P."""
    from src.tools.as_built.pack_pin import lighter_raise, with_raise
    # Arrange
    raises = with_raise({}, (M35A, 6, 5))
    samsung_raised = (SAMSUNG, 6, 4)
    assert _pinned_pack(SAMSUNG, 6, 4).mass_kg > _pinned_pack(M35A, 6, 5).mass_kg  # the case the review names
    # Act
    raises = with_raise(raises, samsung_raised)
    back = lighter_raise(raises, samsung_raised)
    # Assert
    assert back == (M35A, 6, 5)


def test_a_raise_of_a_cell_replaces_its_earlier_raise_so_the_pin_never_goes_back_to_strings_that_failed() -> None:
    from src.tools.as_built.pack_pin import lighter_raise, with_raise
    # Arrange: M35A went 6S5P -> 6S6P on its own pass; Samsung 6S4P was raised before
    raises = with_raise(with_raise(with_raise({}, (M35A, 6, 5)), (SAMSUNG, 6, 4)), (M35A, 6, 6))
    # Act / Assert: 6S5P is gone; Samsung 6S4P is the lighter one if M35A 6S6P is the heavier
    assert (M35A, 6, 5) not in raises.values()
    m35a6, samsung4 = _pinned_pack(M35A, 6, 6).mass_kg, _pinned_pack(SAMSUNG, 6, 4).mass_kg
    expected = (SAMSUNG, 6, 4) if samsung4 < m35a6 else None
    assert lighter_raise(raises, (M35A, 6, 6)) == expected


def test_no_pin_back_when_the_raise_is_the_lightest_seen() -> None:
    from src.tools.as_built.pack_pin import lighter_raise, with_raise
    raises = with_raise(with_raise({}, (SAMSUNG, 6, 4)), (M35A, 6, 5))
    assert lighter_raise(raises, (M35A, 6, 5)) is None
