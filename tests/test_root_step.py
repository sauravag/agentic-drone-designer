"""Start where the kit builds (pod and boom plan Task 13e, part 3): on a "no stock tube fits the wing" refusal of its
first pass, a flat design's closure steps the wing root by the critic's step to the first thickness at which that
refusal is gone, before any kit pass, and says so. Round designs and other refusals are left alone."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.as_built.root_step import stepped_root, wing_tube_refused
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication.tubes import NO_WING_TUBE, unavailable_at
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT

REFUSED = f"{NO_WING_TUBE} at y = 0.206 m"


def test_the_refusal_is_the_kits_own_words() -> None:
    assert str(unavailable_at(0.206)) == REFUSED
    assert wing_tube_refused(f"(the 12x10 root; {REFUSED})") and not wing_tube_refused("the nose is too weak")
    assert not wing_tube_refused(None)


def test_the_root_steps_by_the_critics_step_to_the_first_that_fits() -> None:
    tried: list[float] = []

    def first_pass_at(root: float) -> Optional[str]:
        tried.append(root)
        return REFUSED if root < 1.05 else None
    assert stepped_root(1.0, first_pass_at, lambda refusal: refusal) == (1.06, None)
    assert tried == [1.03, 1.06]


def test_no_root_up_to_the_cap_fits_says_none() -> None:
    tried: list[float] = []
    assert stepped_root(1.0, lambda root: tried.append(root) or REFUSED, lambda refusal: refusal) is None
    assert tried[-1] == pytest.approx(ROOT_THICKNESS_CAP, abs=0.02) and tried[-1] <= ROOT_THICKNESS_CAP + 1e-9


@pytest.fixture(scope="module")
def g1_first(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Any, Path]:
    db = tmp_path_factory.mktemp("root_step") / "c.db"
    seed_database(db)
    sizing = size_aircraft(CASES["g1"])
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A), db


def _script(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path], fits_from: float,
            refusal: str = REFUSED, is_round: bool = False) -> list[float]:
    """`closure._pass` scripted: no kit below `fits_from` (with `refusal`), a kit from there on; returns the root of
    every pass."""
    s, bom, _ = g1_first
    roots: list[float] = []

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        root = inputs.overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0)
        roots.append(root)
        sizing = s.model_copy(update={"root_thickness_scale": root, **({"pod": None} if is_round else {})})
        if root < fits_from:
            return ClosureState(sizing, bom, sized_on, None, 0.11, refusal)
        return ClosureState(sizing, bom, sized_on, BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11)
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    monkeypatch.setattr(closure, "_fly_needed_pod", lambda _inputs, closed, _refusal: closed)
    return roots


def test_a_flat_first_pass_without_a_wing_tube_starts_again_where_it_fits(monkeypatch: pytest.MonkeyPatch,
                                                                         g1_first: tuple[Any, Any, Path]) -> None:
    roots = _script(monkeypatch, g1_first, 1.03)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert roots[:2] == [1.0, 1.03] and all(root == 1.03 for root in roots[1:])
    assert closed.built is not None and closed.sizing.root_thickness_scale == 1.03
    assert closed.rule_overrides[ROOT_THICKNESS_SCALE_KEY] == 1.03
    assert any("thickened from x1.00 to x1.03" in note and NO_WING_TUBE in note for note in closed.notes)


def test_another_refusal_does_not_step_the_root(monkeypatch: pytest.MonkeyPatch,
                                                g1_first: tuple[Any, Any, Path]) -> None:
    roots = _script(monkeypatch, g1_first, 9.0, refusal="the nose is too weak")
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0} and ROOT_THICKNESS_SCALE_KEY not in closed.rule_overrides


def test_a_round_design_keeps_its_root(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path]) -> None:
    roots = _script(monkeypatch, g1_first, 1.03, is_round=True)
    closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0}


# ------------------------------------------------------------------ review minor 3 of Task 13e: the probe ---
def test_roots_the_spar_plan_refuses_cost_no_full_pass() -> None:
    # Arrange: the spar plan alone refuses roots below 1.09; the full pass agrees with it
    probed: list[float] = []
    passed: list[float] = []

    def probe(root: float) -> Optional[str]:
        probed.append(root)
        return REFUSED if root < 1.08 else None

    def first_pass_at(root: float) -> Optional[str]:
        passed.append(root)
        return REFUSED if root < 1.08 else None
    # Act
    found = stepped_root(1.0, first_pass_at, lambda refusal: refusal, probe=probe)
    # Assert: one full pass, at the root found
    assert found == (1.09, None)
    assert probed == [1.03, 1.06, 1.09] and passed == [1.09]


def test_a_full_pass_the_probe_let_through_that_still_refuses_steps_on() -> None:
    passed: list[float] = []

    def first_pass_at(root: float) -> Optional[str]:
        passed.append(root)
        return REFUSED if root < 1.05 else None
    found = stepped_root(1.0, first_pass_at, lambda refusal: refusal, probe=lambda root: None)
    assert found == (1.06, None) and passed == [1.03, 1.06]


def test_the_closure_probes_each_root_with_the_spar_plan_only(monkeypatch: pytest.MonkeyPatch,
                                                              g1_first: tuple[Any, Any, Path]) -> None:
    # Arrange: full passes fit from 1.06; the spar plan refuses 1.03 too
    roots = _script(monkeypatch, g1_first, 1.06)
    probed: list[float] = []

    def spar_refusal(inputs: Any) -> Optional[str]:
        root = inputs.overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0)
        probed.append(root)
        return REFUSED if root < 1.05 else None
    monkeypatch.setattr(closure, "_spar_refusal", spar_refusal)
    # Act
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    # Assert: no full pass at 1.03; the closure goes on at 1.06
    assert probed == [1.03, 1.06] and roots[:2] == [1.0, 1.06] and 1.03 not in roots
    assert closed.sizing.root_thickness_scale == 1.06


def test_the_probe_runs_on_the_pod_the_first_pass_sizes_at_its_joints_width(monkeypatch: pytest.MonkeyPatch,
                                                                              g1_first: tuple[Any, Any, Path]) -> None:
    """Task 13b fix round 1, item 2: the full pass sizes a flat design again at its joint's width (`_at_joint_width`);
    the probe must ask the spar plan on that pod, so that it cannot skip a root the full pass would accept."""
    # Arrange
    s, bom, db = g1_first
    widened = s.model_copy(update={"mtow_kg": s.mtow_kg + 0.001})  # another sizing, at the joint's width
    seen: list[Any] = []
    monkeypatch.setattr(closure, "_sized", lambda *_a, **_k: (s, bom))
    monkeypatch.setattr(closure, "_at_joint_width", lambda *_a: (widened, bom))
    monkeypatch.setattr(closure, "default_station_layout",
                        lambda sizing, *_a: seen.append(sizing) or SimpleNamespace(airfoil="naca"))
    monkeypatch.setattr(closure, "load_airfoil", lambda *_a: None)
    monkeypatch.setattr(closure, "stiffened_spar_plan", lambda *_a, **_k: None)
    # Act
    refusal = closure._spar_refusal(closure._Inputs(CASES["g1"], {}, A, S, db))
    # Assert
    assert refusal is None and seen == [widened]
