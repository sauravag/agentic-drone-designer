"""The scoped re-review of Task 13a's fix round 3 (2026-12-25), its minor points: the closure's kit cache lets its kits go
after each closure and keeps no raised exception; a design settled after a pin counts every pass; the pin takes the
pack that holds the most energy, as its note says."""

from pathlib import Path
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import closure_kit
from src.tools.fabrication.kit import KitUnavailable
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT, ROOT


def _refuse(*_: object) -> Any:
    raise KitUnavailable("no", grows="height")


def _stub_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """The cache's keys are JSON; these tests give it stand-in keys, read back as nothing."""
    for model in (closure_kit.SelectedBOM, closure_kit.SizingOutput, closure_kit.FabricationSettings):
        monkeypatch.setattr(model, "model_validate_json", classmethod(lambda cls, _json: None))


def test_a_kept_refusal_is_raised_afresh_and_kept_without_its_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    closure_kit._kept_choice.cache_clear()
    monkeypatch.setattr(closure_kit, "_chosen", _refuse)
    _stub_models(monkeypatch)
    args = ("s", "b", FLAT, "x")
    kept = closure_kit._kept_choice(*args)
    assert isinstance(kept, KitUnavailable) and kept.__traceback__ is None and kept.__context__ is None
    raised = []
    for _ in range(2):
        with pytest.raises(KitUnavailable) as caught:
            closure_kit._fresh_or_kept(closure_kit._kept_choice(*args))
        raised.append(caught.value)
    assert raised[0] is not raised[1] and all(one is not kept for one in raised)
    assert all(str(one) == "no" and one.grows == "height" for one in raised)


def test_a_closure_lets_its_kits_go_when_it_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    """A server process holds no closure kit between runs: the cache is emptied when a closure ends."""
    closure_kit._kept_choice.cache_clear()
    monkeypatch.setattr(closure_kit, "_chosen", lambda *_: ("a kit", None))
    _stub_models(monkeypatch)
    closure_kit._kept_choice("s", "b", FLAT, "x")
    assert closure_kit._kept_choice.cache_info().currsize == 1
    monkeypatch.setattr(closure, "_close", lambda inputs: "closed")
    assert closure._closed(closure._Keyed("a key no other test uses", None), 0) == "closed"
    assert closure_kit._kept_choice.cache_info().currsize == 0
    assert closure_kit.CHOICE_CACHE_SIZE <= 32


@pytest.fixture(scope="module")
def g1_first(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Any, Path]:
    db = tmp_path_factory.mktemp("rereview") / "c.db"
    seed_database(db)
    sizing = size_aircraft(CASES["g1"], ROOT)
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A), db


def _pack(base: Any, cell: str, parallel: int, mass_kg: float, wh: float) -> Any:
    return base.model_copy(update={"name": f"{cell} {base.series}S{parallel}P", "cell_name": cell,
                                   "parallel": parallel, "mass_kg": mass_kg, "capacity_wh": wh})


def _script(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path], light: Any, heavy: Any,
            settle_on: Any) -> list[int]:
    s, bom, _ = g1_first
    base_wh = bom.battery.capacity_wh
    calls: list[int] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        calls.append(1)
        pinned = inputs.pack_pin is not None
        pack = settle_on if pinned else (light if len(calls) % 2 else heavy)
        sizing = s.model_copy(update={"battery_pack_name": pack.name, "battery_energy_j": base_wh * 1.1 * 3600.0,
                                      "battery_peak_power_w": 1.0})  # 10 % over the base pack's energy
        return ClosureState(sizing, bom.model_copy(update={"battery": pack}), sized_on,
                            BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    return calls


def test_a_design_settled_after_its_pin_counts_every_pass(monkeypatch: pytest.MonkeyPatch,
                                                          g1_first: tuple[Any, Any, Path]) -> None:
    base = g1_first[1].battery
    light = _pack(base, base.cell_name, base.parallel, base.mass_kg, base.capacity_wh)
    heavy = _pack(base, base.cell_name, base.parallel + 1, base.mass_kg + 0.05, base.capacity_wh * 1.2)
    calls = _script(monkeypatch, g1_first, light, heavy, heavy)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert closed.passes == len(calls) and closed.sizing.built_mass_passes == len(calls)


def test_the_pin_takes_the_lightest_pack_that_holds(monkeypatch: pytest.MonkeyPatch,
                                                    g1_first: tuple[Any, Any, Path]) -> None:
    """Of packs of different cells the heavier need not hold more: the pin takes the lightest one that holds the energy
    (review M1, after the re-review's point: rank by what the note claims)."""
    base = g1_first[1].battery
    dense = _pack(base, base.cell_name, base.parallel + 1, base.mass_kg, base.capacity_wh * 1.3)
    heavy = _pack(base, "Li-ion 18650 high-drain 2.5Ah", base.parallel, base.mass_kg + 0.1, base.capacity_wh)
    _script(monkeypatch, g1_first, dense, heavy, dense)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert closed.bom.battery.name == dense.name
    assert any("pinned" in note and dense.name in note and "lightest that holds" in note for note in closed.notes)


def test_a_ready_pass_after_a_not_ready_one_has_not_settled(monkeypatch: pytest.MonkeyPatch,
                                                           g1_first: tuple[Any, Any, Path]) -> None:
    """Review I1 (fix round 1 of Task 13e): two passes the same in kit, pack, pod and mass but not in their verdict
    have not settled; the closure settles when the verdict repeats too, and reports that state's kit and verdict."""
    s, bom, db = g1_first
    refusals = iter(["Do not build this kit as drawn: a made-up fault", None, None, None])
    calls: list[int] = []

    def scripted(_inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        calls.append(1)
        return ClosureState(s, bom, sized_on, BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11, next(refusals))
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, db))
    assert len(calls) == 3 and closed.passes == 3
    assert not any("not ready" in note for note in closed.notes)


def test_a_flat_closures_budget_counts_the_passes_a_pin_and_a_check_afresh_add() -> None:
    """Review I3: a pin and a held tube's failed check afresh each give the closure MAX_BUILT_PASSES more; a flat
    design's note says so, and its sizings count them (round designs keep their text until the re-baseline)."""
    n, budget = closure.MAX_BUILT_PASSES, closure.SIZING_BUDGET
    note = closure.budget_note(flat=True)
    assert f"{n} closure passes + {n} after a pin + {n} after a held tube's check afresh" in note
    assert note.endswith(f"= {(3 * n + closure.MAX_CAD_RERUNS) * budget} sizings")
    assert closure.budget_note() == closure.budget_note(flat=False) and "after a pin" not in closure.budget_note()


def test_a_cad_rerun_closed_round_keeps_the_closures_rule_settings(monkeypatch: pytest.MonkeyPatch,
                                                                    g1_first: tuple[Any, Any, Path]) -> None:
    """Review M4: past Group 1 the CAD re-run closes again on the round pod, with the root the closure stepped to and
    the pack it pinned."""
    from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY
    from src.tools.sizing.topology import GROUP1_UPPER_KG

    s, bom, db = g1_first
    built = BuiltMass({"fuselage": 0.6}, FLAT, 0.11)
    pin = (bom.battery.cell_name, bom.battery.series, bom.battery.parallel)
    host = closure.ClosedDesign(s, bom, built, 5, ("a", "b"), None, {ROOT_THICKNESS_SCALE_KEY: 1.03}, pin)
    heavy = s.model_copy(update={"mtow_kg": GROUP1_UPPER_KG + 0.5, "dod_group": 2})
    asked: list[Any] = []
    monkeypatch.setattr(closure, "size_as_built", lambda *_: host)
    monkeypatch.setattr(closure, "size_aircraft", lambda *_a, **_k: heavy)
    monkeypatch.setattr(closure, "_close", lambda inputs: asked.append(inputs) or host)
    rerun = closure.size_from_cad(CASES["g1"], {}, A, S, db, dict(built.items), FLAT)
    assert asked[0].round_only and asked[0].overrides[ROOT_THICKNESS_SCALE_KEY] == 1.03 and asked[0].pack_pin == pin
    assert rerun.rule_overrides[ROOT_THICKNESS_SCALE_KEY] == 1.03
