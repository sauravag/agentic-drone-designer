"""The tail boom's tube, chosen once per closure (pod and boom plan Task 13e, part 4).

A g1_vtail run (retired in Task 13g; these tests run on g1) from the picker spent 204 s of 417 s in the tube's choice: each pass chose it again, with a kit for each
tube tried. Now the closure keeps the tube it chose, building one kit on it, while the arm, the tail's loads at the
boom's root and the pod's length stay within TUBE_HOLD_TOL of what they were, and the tube still passes its own checks.
The state the closure settles on is built again with the tube chosen afresh, and must come out the same kit, with the
same verdict and reasons; where it does not, the closure chooses the tube on every pass from there."""

from pathlib import Path
from tempfile import mkdtemp
from typing import Any, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.as_built import closure
from src.tools.as_built.closure import ClosureState
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import closure_kit
from src.tools.fabrication.closure_kit import TUBE_HOLD_TOL, TubeHold
from src.tools.fabrication.kit_pod import pod_before_kit
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_shape import PodShape
from tests.reference_designs import CASES
from tests.test_pod_switch import FLAT, ROOT

HOLD = TubeHold((0.025, 0.023), 0.68, 20.0, 3.0, 0.80)


def test_a_hold_holds_while_what_decided_it_stays_within_its_tolerance() -> None:
    near = TubeHold((0.025, 0.023), 0.68 * (1 + 0.9 * TUBE_HOLD_TOL), 20.0, 3.0, 0.80)
    assert HOLD.holds(near)
    assert not HOLD.holds(TubeHold((0.025, 0.023), 0.68, 20.0 * (1 + 1.1 * TUBE_HOLD_TOL), 3.0, 0.80))
    assert not HOLD.holds(TubeHold((0.024, 0.020), 0.68, 20.0, 3.0, 0.80))


@pytest.fixture(scope="module")
def vtail() -> tuple[Any, Any, Any]:
    # Task 17b: g1 as the closure closed it, on its built pod (tests/data/closed_designs); the model sizing's first pod
    # (pod_before_kit) is refused now before a tube is chosen (the avionics bay between the nose's side plates)
    from tests.pod_fixtures import closed_design  # noqa: PLC0415
    from src.tools.sizing.pod_record import built_pod  # noqa: PLC0415

    sizing, bom = closed_design("g1")
    return sizing, bom, built_pod(sizing)


def _kits(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    built: list[int] = []
    real = closure_kit.build_kit
    monkeypatch.setattr(closure_kit, "build_kit", lambda *a, **k: built.append(1) or real(*a, **k))
    closure_kit.forget_kits()
    return built


def test_a_held_tube_is_one_kit_and_the_same_kit(monkeypatch: pytest.MonkeyPatch, vtail: tuple[Any, Any, Any]) -> None:
    sizing, bom, pod = vtail
    built = _kits(monkeypatch)
    choice, _, hold, is_held = closure_kit._chosen(sizing, bom, pod, S)
    chosen_kits = len(built)
    assert not is_held and hold.tube_m == (choice.tube.od_m, choice.tube.id_m) and chosen_kits >= 1
    again = sizing.model_copy(update={"tail_boom_od_m": choice.tube.od_m, "tail_boom_id_m": choice.tube.id_m})
    held, _, kept, is_held = closure_kit._chosen(again, bom, pod, S, hold)
    assert is_held and kept == hold and len(built) <= chosen_kits + 1  # one kit at most (none when already kept)
    assert held.tube == choice.tube and held.kit.side_plates.is_ready == choice.kit.side_plates.is_ready


def test_a_hold_whose_arm_moved_is_chosen_afresh(vtail: tuple[Any, Any, Any]) -> None:
    sizing, bom, pod = vtail
    _, _, hold, _ = closure_kit._chosen(sizing, bom, pod, S)
    moved = TubeHold(hold.tube_m, hold.arm_m * (1 + 2 * TUBE_HOLD_TOL), hold.moment_nm, hold.torque_nm,
                     hold.pod_length_m)
    again = sizing.model_copy(update={"tail_boom_od_m": hold.tube_m[0], "tail_boom_id_m": hold.tube_m[1]})
    _, _, chose, is_held = closure_kit._chosen(again, bom, pod, S, moved)
    assert not is_held and chose != moved


def _kit(width_m: float, is_held: bool) -> BuiltMass:
    pod = PodShape.flat(width_m, FLAT.height_m, FLAT.length_m, FLAT.nose_length_m)
    return BuiltMass({"fuselage": 0.6}, pod, 0.11, tube_hold=HOLD if is_held else None, is_held=is_held)


def _script(monkeypatch: pytest.MonkeyPatch, afresh_same: bool, tmp: Path) -> tuple[list[Any], list[int]]:
    """`closure._pass` scripted on held kits that settle; `_kit_built` (the check afresh) gives the same kit or one
    whose pod is 5 mm wider. Returns the kits each pass was sized on, and the checks afresh made."""
    db = seed_database(tmp / "c.db")
    s = size_aircraft(CASES["g1"], ROOT)
    bom = select_bom(db, component_needs(s, CASES["g1"]), A)
    seen: list[Any] = []
    checks: list[int] = []
    wider = FLAT.width_m + 0.005

    def scripted(_inputs: Any, sized_on: Optional[BuiltMass], _anchor: Optional[float]) -> ClosureState:
        seen.append(sized_on)
        is_held = sized_on is None or sized_on.tube_hold is not None
        width = FLAT.width_m if afresh_same or not checks else wider
        return ClosureState(s, bom, sized_on, _kit(width, is_held), 0.11)

    def afresh(*_args: Any) -> tuple[BuiltMass, Optional[str]]:
        checks.append(1)
        return _kit(FLAT.width_m if afresh_same else wider, False), None
    monkeypatch.setattr(closure, "_pass", scripted)
    monkeypatch.setattr(closure, "_kit_built", afresh)
    monkeypatch.setattr(closure, "_with_overwrap_growth", lambda closed, _inputs: closed)
    closure._close(closure._Inputs(CASES["g1"], {}, A, S, db))
    return seen, checks


def test_a_state_settled_on_a_held_tube_is_checked_afresh_once(monkeypatch: pytest.MonkeyPatch,
                                                               tmp_path: Path) -> None:
    _, checks = _script(monkeypatch, True, tmp_path)
    assert checks == [1]


def test_a_check_afresh_that_differs_chooses_the_tube_on_every_pass_from_there(monkeypatch: pytest.MonkeyPatch,
                                                                              tmp_path: Path) -> None:
    seen, checks = _script(monkeypatch, False, tmp_path)
    assert checks == [1]
    first_wider = next(i for i, on in enumerate(seen) if on is not None and on.pod.width_m > FLAT.width_m + 1e-6)
    assert all(on is None or on.tube_hold is None for on in seen[first_wider:])


def test_a_check_afresh_does_not_build_the_held_tubes_kit_again(monkeypatch: pytest.MonkeyPatch,
                                                                vtail: tuple[Any, Any, Any]) -> None:
    """Review M2: the kits are kept by the design, the pod and the tube, whatever was held; choosing the tube afresh on
    a state built on a held tube builds no kit on that tube again."""
    sizing, bom, pod = vtail
    closure_kit.forget_kits()
    _, _, hold, _ = closure_kit._chosen(sizing, bom, pod, S)
    again = sizing.model_copy(update={"tail_boom_od_m": hold.tube_m[0], "tail_boom_id_m": hold.tube_m[1]})
    closure_kit._chosen(again, bom, pod, S, hold)
    tubes: list[float] = []
    real = closure_kit.build_kit
    monkeypatch.setattr(closure_kit, "build_kit",
                        lambda s, at, *a, **k: tubes.append(at.tail_boom.diameter_m) or real(s, at, *a, **k))
    closure_kit._chosen(again, bom, pod, S)
    assert hold.tube_m[0] not in tubes
