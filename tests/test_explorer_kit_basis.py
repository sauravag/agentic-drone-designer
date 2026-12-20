"""Final review I3 / K-72, I4 / K-73 and M6: which basis the explorers, the chat and the evaluator use.

K-73: `evaluate` defaults to the model estimate; the kit closure runs only when a caller passes the run's fabrication
settings, and on those settings. K-72: the closure explorer's reference kit-confirm runs before the lever deadline
starts; a reference that fails only as built has its levers bisected against kit-closed feasibility (with a real kit
closure here: g1_hand under a hand-launch mass ceiling between its model-estimate and kit-closed MTOW). M6: after a
CAD re-run the improvement explorer's kit-closed saving is measured against the host closure, the basis its chosen
option is closed on.
"""

import dataclasses
import math
from pathlib import Path
from typing import Any, Final

import pytest

from src.agent import design_chat, evaluator, explorer
from src.agent.agent_schemas import DesignerTurn, FieldChange, ProposedChange
from src.agent.evaluator import MODEL_ESTIMATE_CHECK_NOTE, Evaluation, evaluate
from src.agent.explorer import KIT_SEARCH_BASIS_NOTE, LEVERS, TIME_BUDGET_REASON, explore_closure
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.changes import apply_changes
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import CADArtifacts
from src.tools.as_built.closure import size_as_built
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.topology import hand_launch_limits
from src.ui import agent_service
from src.ui.examples import G1_HAND_LAUNCH
from tests.agent_fakes import ScriptedLLM
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED

A = DEFAULT_ASSUMPTIONS
S = DEFAULT_FABRICATION
# Measured on the host (final fix wave): g1_hand sizes to 6.932 kg on the model estimate and closes on its kit at
# 7.001 kg, so a 6.96 kg hand-launch ceiling (between the two) closes on the model estimate and fails as built (its kit
# pass sizes past the ceiling). Electric pinned: with "auto" propulsion the failing kit pass falls back to the hybrid and
# the closure ends on the no-kit model estimate, which closes. Task 11c (master): the G1 hand-launched reference carries
# the NextVision Raptor, whose kit closes lighter than its model estimate, so the case keeps the mission's 1.0 kg Custom
# payload, and the ceiling is computed: midway between that mission's model-estimate and kit-closed MTOW
# (`as_built_only`), so it does not hang on a measured number. Master merge: the kit-closed MTOW there is the
# stand-in's (the real kit closure plus STAND_IN_KIT_EXTRA_KG, below), as the K-72 rows see it.
CEILING_FRACTION: Final[float] = 0.5  # where between the model-estimate and the kit-closed MTOW the ceiling sits
# A budget far shorter than the reference's kit-confirm (one cold kit closure, tens of seconds): levers are evaluated
# only if the deadline starts after the confirm.
SHORTER_THAN_THE_CONFIRM_S: Final[float] = 1.0
CUSTOM_SETTINGS: Final[FabricationSettings] = FabricationSettings(bed_width_m=0.5, bed_height_m=0.3)
# Task 17 group (e), coordinator ruling: a STAND-IN FIGURE, not a product value. Under the V_C wing gust (Task 6) no
# reference closes on the model estimate but fails as built: g1_hand's kit is refused at the default knobs, so its
# kit closure ends on the model estimate (6.932 kg, closes under 6.96 kg; task17-logs/full2/shard_*.log); at its lever
# end (AR 9.073724) kit-closed and model differ by 0.8 g (5.98317 / 5.98239 kg, task17-logs/e/pod-growth-probe.log,
# d/kit-records-probe.log), and g1's kit closes lighter than its model (4.0919 / 4.2779 kg). The K-72 rows therefore
# book this extra mass on the real kit closure (`evaluator.size_as_built`), the measured pre-gust gap (7.001 - 6.932
# kg), so the kit-closed MTOW sits above the ceiling while the model estimate stays below it; the explorer's lever
# search and its bisection against kit-closed feasibility run unchanged. The ceiling is applied as sizing applies it
# (`topology.hand_launch_limits`; over it sizing raises `SizingDivergenceError`), since sizing, not a gate, enforces it.
STAND_IN_KIT_EXTRA_KG: Final[float] = 0.069


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from src.tools.database.seed_data import seed_database

    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


@pytest.fixture(scope="module")
def as_built_only(db: Path) -> OperationalRequirements:
    """The hand-launched G1 mission with its 1.0 kg Custom payload, electric, under a hand-launch mass ceiling between
    its model-estimate MTOW and its kit-closed MTOW (both computed here, the kit closure on `db`)."""
    mission = OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "propulsion_type": "electric",
                                                      "payload_model": "custom", "payload_mass_kg": 1.0,
                                                      "payload_power_w": 15.0})
    model_kg = size_aircraft(mission).mtow_kg
    kit_kg = size_as_built(mission, None, A, S, db).sizing.mtow_kg + STAND_IN_KIT_EXTRA_KG  # as the stand-in books it
    assert model_kg < kit_kg, (model_kg, kit_kg)  # the premise: the kit closes heavier than the model estimate
    ceiling = model_kg + CEILING_FRACTION * (kit_kg - model_kg)
    return mission.model_copy(update={"hand_launch_max_mtow_kg": ceiling})


# ------------------------------------------------------------------------------------------------ K-73 ---
def test_evaluate_defaults_to_the_model_estimate(db: Path) -> None:
    plain = evaluate(G1_ELECTRIC_FW, A, {}, db)
    assert plain.mtow_kg == size_aircraft(G1_ELECTRIC_FW, {}, A.with_reserve_floor(evaluator.RESERVE_MIN)).mtow_kg


def test_the_kit_closure_runs_on_the_settings_the_caller_passes(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[FabricationSettings] = []

    def spy(req: Any, knobs: Any, assumptions: Any, settings: FabricationSettings, db_path: Path) -> Any:
        seen.append(settings)
        return size_as_built(req, knobs, assumptions, S, db_path)

    monkeypatch.setattr(evaluator, "size_as_built", spy)
    evaluate(G1_ELECTRIC_FW, A, {}, db, CUSTOM_SETTINGS)
    assert explorer.unchanged_closes(G1_ELECTRIC_FW, A, db, CUSTOM_SETTINGS)
    assert seen == [CUSTOM_SETTINGS, CUSTOM_SETTINGS]


def test_chat_what_ifs_run_on_the_model_estimate_and_say_so(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    real = design_chat.evaluate

    def spy(*args: Any, **kwargs: Any) -> Evaluation:
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(design_chat, "evaluate", spy)
    what_if = ProposedChange(label="Shorter endurance", changes=[FieldChange(field="endurance_hours", value="4.0")])
    turns = [DesignerTurn(message="checking", what_ifs=[what_if], proposal=None, done=False),
             DesignerTurn(message="done", what_ifs=[], proposal=None, done=True)]
    ctx = design_chat.ChatContext(requirements=REQ_FAILED, assumptions=A, failed_gates=(), options=(),
                                  allow_knobs=False, db_path=db)
    reply = design_chat.answer(ScriptedLLM(designer_turns=turns), ctx, (), "less endurance?")
    assert calls and all(len(args) == 4 and not kwargs for args, kwargs in calls)  # no settings: the model estimate
    assert MODEL_ESTIMATE_CHECK_NOTE in reply.text
    assert any(MODEL_ESTIMATE_CHECK_NOTE in rule for rule in design_chat.RULES)


# ------------------------------------------------------------------------------------------------ K-72 ---
@pytest.fixture()
def kit_heavier_than_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stand-in (see STAND_IN_KIT_EXTRA_KG): the real kit closure, with the stand-in mass booked on its MTOW."""
    real = evaluator.size_as_built

    def heavier(req: Any, knobs: Any, assumptions: Any, settings: FabricationSettings, db_path: Path) -> Any:
        closed = real(req, knobs, assumptions, settings, db_path)
        mtow = closed.sizing.mtow_kg + STAND_IN_KIT_EXTRA_KG
        ceiling = hand_launch_limits(req).max_mtow_kg
        if mtow > ceiling:
            raise SizingDivergenceError(f"hand launch needs MTOW <= {ceiling:g} kg; this design sizes to {mtow:.3f} kg "
                                        "(stand-in kit mass, test_explorer_kit_basis)")
        return dataclasses.replace(closed, sizing=closed.sizing.model_copy(update={"mtow_kg": mtow}))
    monkeypatch.setattr(evaluator, "size_as_built", heavier)


def test_the_case_closes_on_the_model_estimate_and_fails_as_built(db: Path, as_built_only: OperationalRequirements,
                                                                  kit_heavier_than_model: None) -> None:
    """Stand-in (Task 17; see STAND_IN_KIT_EXTRA_KG)."""
    assert evaluate(as_built_only, A, {}, db).closes
    assert not evaluate(as_built_only, A, {}, db, S).closes


def test_a_reference_failing_only_as_built_searches_its_levers_on_the_kit(
        db: Path, as_built_only: OperationalRequirements, kit_heavier_than_model: None) -> None:
    """Stand-in (Task 17; see STAND_IN_KIT_EXTRA_KG): the real kit closure plus the stand-in mass: the confirm
    runs before the deadline starts, so a budget shorter than the confirm still evaluates levers; every evaluated
    option is kit-closed and labelled so; the cut ones say "time budget"."""
    options = explore_closure(as_built_only, A, db, S, time_budget_s=SHORTER_THAN_THE_CONFIRM_S)
    evaluated = [o for o in options if o.result.reason != TIME_BUDGET_REASON]
    assert evaluated, "the confirm ate the lever budget"
    assert all(o.kit_closed and o.basis == KIT_SEARCH_BASIS_NOTE for o in evaluated)
    assert all(not o.kit_closed and not o.closes for o in options if o not in evaluated)
    for option in evaluated:
        req, assumptions, knobs = apply_changes(as_built_only, A, option.change)
        assert option.closes == evaluate(req, assumptions, knobs, db, S).closes


def test_a_lever_bisects_against_kit_closed_feasibility(db: Path, as_built_only: OperationalRequirements,
                                                        kit_heavier_than_model: None) -> None:
    """Stand-in (Task 17; see STAND_IN_KIT_EXTRA_KG). Endurance, bisected on the kit closure: the value it returns
    closes as built and one step nearer the request does not (on the model estimate the request itself closes,
    so a model-estimate bisect would end one step away)."""
    search = explorer._Search(as_built_only, A, db, math.inf, S, kit_closure=True)
    lever = LEVERS["endurance"]
    option = explorer._search_monotone(search, "endurance", lever)
    assert option is not None and option.closes
    value = option.change.requirements.endurance_hours
    assert value < as_built_only.endurance_hours
    nearer = as_built_only.model_copy(update={"endurance_hours": round(value + lever.resolution, 6)})
    assert not evaluate(nearer, A, {}, db, S).closes


# -------------------------------------------------------------------------------------------------- M6 ---
def _converged(cad_reruns: int) -> agent_service.AgentRunView:
    sizing = size_aircraft(G1_ELECTRIC_FW)
    cad = CADArtifacts(oml_vsp3_path="a", oml_step_path="b", assembly_step_path="c", x_cg_m=0.3, static_margin=0.11,
                       collision_count=0, as_built_mass_kg=sizing.mtow_kg, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0,
                       ixz_kgm2=0.0, cad_reruns=cad_reruns)
    return agent_service.AgentRunView(agent_service.STATUS_CONVERGED, requirements=G1_ELECTRIC_FW, sizing=sizing,
                                      cad=cad, run_id="r1", fabrication=CUSTOM_SETTINGS)


@pytest.mark.parametrize("cad_reruns", [0, 1])
def test_the_improvement_basis_is_the_host_closure_after_a_cad_rerun(cad_reruns: int, tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    host_mtow = 4.321
    captured: dict[str, Any] = {}

    def explore_spy(req: Any, assumptions: Any, db_path: Any, settings: Any, **kwargs: Any) -> list[Any]:
        captured.update(settings=settings, basis=kwargs["run_basis"])
        return []

    def host(req: Any, assumptions: Any, knobs: Any, settings: FabricationSettings, db_path: Any) -> Evaluation:
        captured["host_settings"] = settings
        return Evaluation(True, host_mtow, 1, "electric", 1.0, 0.0, "")

    monkeypatch.setattr(agent_service, "explore_improvement", explore_spy)
    monkeypatch.setattr(agent_service, "evaluate_as_run", host)
    view = _converged(cad_reruns)
    agent_service.explore(view, tmp_path / "c.db")
    assert captured["settings"] == CUSTOM_SETTINGS
    expected = host_mtow if cad_reruns else view.sizing.mtow_kg  # type: ignore[union-attr]
    assert captured["basis"].closed_mtow_kg == expected
    if cad_reruns:
        assert captured["host_settings"] == CUSTOM_SETTINGS
