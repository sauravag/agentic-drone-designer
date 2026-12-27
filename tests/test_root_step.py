"""Start where the kit builds (pod and boom plan Task 13e, part 3; typed in Task 13i): when a flat design's first pass
cuts no kit and the spar plan alone, at its root, is refused for a cause a thicker root cures (the wing capacity causes
but the overwrap's gap, which is the pod width's), the closure steps the wing root by the critic's step to the first
thickness whose spar plan passes and whose full pass is no longer refused so, before any kit pass, and says so. Round
designs, designs whose first pass cuts a kit and other refusals are left alone."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.as_built.root_step import ROOT_CURED_CAUSES, is_root_cured, stepped_root
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE
from src.tools.fabrication.spar_insert_plan import CAPACITY_CAUSES, CapacityRecord
from src.tools.fabrication.tubes import NO_WING_TUBE
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT

REFUSED = f"{NO_WING_TUBE} at y = 0.206 m"
SOCKET = CapacityRecord("socket")
BOND = CapacityRecord("bond_length", shortfall=30.5 / 30.0)
GAP = CapacityRecord(OVERWRAP_GAP_CAUSE)
SOCKET_WORDS = "no stock tube can sleeve the 14 mm spar tube as a fuselage socket and carry the 56 N·m centreline moment"


def test_a_thicker_root_cures_every_capacity_cause_but_the_overwraps_gap() -> None:
    assert ROOT_CURED_CAUSES == CAPACITY_CAUSES - {OVERWRAP_GAP_CAUSE}
    assert is_root_cured(SOCKET) and is_root_cured(BOND) and is_root_cured(CapacityRecord("insertion"))
    assert not is_root_cured(GAP) and not is_root_cured(None)


def test_the_root_steps_by_the_critics_step_to_the_first_that_fits() -> None:
    tried: list[float] = []

    def first_pass_at(root: float) -> Optional[CapacityRecord]:
        tried.append(root)
        return SOCKET if root < 1.05 else None
    assert stepped_root(1.0, first_pass_at, lambda record: record) == (1.06, None)
    assert tried == [1.03, 1.06]


def test_a_full_pass_refused_for_the_overwraps_gap_is_where_the_root_stops() -> None:
    """The gap is the pod width's lever: a root at which only it is left needs no thicker root."""
    found = stepped_root(1.0, lambda root: SOCKET if root < 1.02 else GAP, lambda record: record)
    assert found == (1.03, GAP)


def test_no_root_up_to_the_cap_fits_says_none() -> None:
    tried: list[float] = []
    assert stepped_root(1.0, lambda root: tried.append(root) or SOCKET, lambda record: record) is None
    assert tried[-1] == pytest.approx(ROOT_THICKNESS_CAP, abs=0.02) and tried[-1] <= ROOT_THICKNESS_CAP + 1e-9


@pytest.fixture(scope="module")
def g1_first(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Any, Path]:
    db = tmp_path_factory.mktemp("root_step") / "c.db"
    seed_database(db)
    sizing = size_aircraft(CASES["g1"])
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A), db


def _script(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path], fits_from: float,
            record: Optional[CapacityRecord] = BOND, is_round: bool = False,
            probe: Optional[CapacityRecord] = None) -> tuple[list[float], list[float]]:
    """`closure._pass` scripted: no kit below `fits_from` (refused with `record`), a kit from there on; the spar plan's
    probe refused with `probe` (the pass's own record when None) below `fits_from`. Returns the root of every pass and
    every probe."""
    s, bom, _ = g1_first
    roots: list[float] = []
    probed: list[float] = []
    words = REFUSED if record is None or record.cause != "socket" else SOCKET_WORDS

    def scripted(inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        root = inputs.overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0)
        roots.append(root)
        sizing = s.model_copy(update={"root_thickness_scale": root, **({"pod": None} if is_round else {})})
        if root < fits_from:
            return ClosureState(sizing, bom, sized_on, None, 0.11, words if record else "the nose is too weak",
                                capacity=record)
        return ClosureState(sizing, bom, sized_on, BuiltMass({"fuselage": 0.6}, FLAT, 0.11), 0.11)

    def spar_refusal(inputs: Any) -> Optional[CapacityRecord]:
        root = inputs.overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0)
        probed.append(root)
        return (probe or record) if root < fits_from else None
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_spar_refusal", spar_refusal)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    monkeypatch.setattr(closure, "_fly_needed_pod", lambda _inputs, closed, _refusal: closed)
    return roots, probed


def test_a_flat_first_pass_without_a_wing_tube_starts_again_where_it_fits(monkeypatch: pytest.MonkeyPatch,
                                                                         g1_first: tuple[Any, Any, Path]) -> None:
    roots, _ = _script(monkeypatch, g1_first, 1.03)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert roots[:2] == [1.0, 1.03] and all(root == 1.03 for root in roots[1:])
    assert closed.built is not None and closed.sizing.root_thickness_scale == 1.03
    assert closed.rule_overrides[ROOT_THICKNESS_SCALE_KEY] == 1.03
    assert any("thickened from x1.00 to x1.03" in note and NO_WING_TUBE in note for note in closed.notes)


def test_a_socket_refusal_steps_the_root_too(monkeypatch: pytest.MonkeyPatch,
                                             g1_first: tuple[Any, Any, Path]) -> None:
    """g1 at the user's default root since the leg branch's merge: the fuselage socket cannot be sleeved."""
    roots, probed = _script(monkeypatch, g1_first, 1.06, record=SOCKET)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert probed[:3] == [1.0, 1.03, 1.06] and roots[:2] == [1.0, 1.06]
    assert closed.sizing.root_thickness_scale == 1.06
    assert any("thickened from x1.00 to x1.06" in note and "fuselage socket" in note for note in closed.notes)


def test_an_overwrap_gap_does_not_step_the_root(monkeypatch: pytest.MonkeyPatch,
                                                g1_first: tuple[Any, Any, Path]) -> None:
    """The gap is cured by a wider pod (the pod-width lever's), not by a thicker root."""
    roots, probed = _script(monkeypatch, g1_first, 9.0, record=GAP)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0} and probed == [1.0] and ROOT_THICKNESS_SCALE_KEY not in closed.rule_overrides


def test_the_trigger_is_the_probe_at_the_start_root_not_the_kits_words(monkeypatch: pytest.MonkeyPatch,
                                                                     g1_first: tuple[Any, Any, Path]) -> None:
    """A first pass refused for the nose, whose spar plan is refused for its bond, steps; one whose spar plan passes
    does not, whatever its kit's words say."""
    roots, _ = _script(monkeypatch, g1_first, 1.03, record=None, probe=BOND)
    closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert roots[:2] == [1.0, 1.03]
    roots, probed = _script(monkeypatch, g1_first, 9.0, record=None)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0} and probed == [1.0] and ROOT_THICKNESS_SCALE_KEY not in closed.rule_overrides


def test_a_design_whose_first_pass_cuts_its_kit_takes_no_step(monkeypatch: pytest.MonkeyPatch,
                                                             g1_first: tuple[Any, Any, Path]) -> None:
    roots, probed = _script(monkeypatch, g1_first, 1.0, record=SOCKET)
    closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0} and probed == [] and ROOT_THICKNESS_SCALE_KEY not in closed.rule_overrides


def test_a_round_design_keeps_its_root(monkeypatch: pytest.MonkeyPatch, g1_first: tuple[Any, Any, Path]) -> None:
    roots, probed = _script(monkeypatch, g1_first, 1.03, is_round=True)
    closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    assert set(roots) == {1.0} and probed == []


# ------------------------------------------------------------------ review minor 3 of Task 13e: the probe ---
def test_roots_the_spar_plan_refuses_cost_no_full_pass() -> None:
    # Arrange: the spar plan alone refuses roots below 1.09; the full pass agrees with it
    probed: list[float] = []
    passed: list[float] = []

    def probe(root: float) -> Optional[CapacityRecord]:
        probed.append(root)
        return BOND if root < 1.08 else None

    def first_pass_at(root: float) -> Optional[CapacityRecord]:
        passed.append(root)
        return BOND if root < 1.08 else None
    # Act
    found = stepped_root(1.0, first_pass_at, lambda record: record, probe=probe)
    # Assert: one full pass, at the root found
    assert found == (1.09, None)
    assert probed == [1.03, 1.06, 1.09] and passed == [1.09]


def test_a_full_pass_the_probe_let_through_that_still_refuses_steps_on() -> None:
    passed: list[float] = []

    def first_pass_at(root: float) -> Optional[CapacityRecord]:
        passed.append(root)
        return SOCKET if root < 1.05 else None
    found = stepped_root(1.0, first_pass_at, lambda record: record, probe=lambda root: None)
    assert found == (1.06, None) and passed == [1.03, 1.06]


@pytest.fixture(scope="module")
def g1_probed(g1_first: tuple[Any, Any, Path]) -> tuple[list[tuple[float, Optional[CapacityRecord]]], Any]:
    """g1's closure at the user's default root with its first pass scripted (no kit at x1.00, refused for the fuselage
    socket, as since the leg branch's merge; a kit at any other root) and the spar plan's real probe at each root."""
    probes: list[tuple[float, Optional[CapacityRecord]]] = []
    real = closure._spar_refusal
    patch = pytest.MonkeyPatch()
    roots, _ = _script(patch, g1_first, 1.01, record=SOCKET)

    def probe(inputs: Any) -> Optional[CapacityRecord]:
        probes.append((inputs.overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0), real(inputs)))
        return probes[-1][1]
    patch.setattr(closure, "_spar_refusal", probe)
    try:
        closed = closure._close(closure._Inputs(CASES["g1"], {}, A, S, g1_first[2]))
    finally:
        patch.undo()
    return probes, (roots, closed)


def test_g1_at_the_default_root_is_probed_refused_for_its_socket(g1_probed: Any) -> None:
    probes, _ = g1_probed
    assert probes[0] == (1.0, CapacityRecord("socket"))


def test_g1_steps_to_the_first_root_whose_probe_passes(g1_probed: Any) -> None:
    probes, (roots, closed) = g1_probed
    passing = next(root for root, record in probes if record is None)
    assert all(is_root_cured(record) for _, record in probes[:-1]) and probes[-1] == (passing, None)
    assert roots[:2] == [1.0, passing] and closed.sizing.root_thickness_scale == passing
    assert closed.rule_overrides[ROOT_THICKNESS_SCALE_KEY] == passing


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
