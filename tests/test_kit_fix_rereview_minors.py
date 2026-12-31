"""Kit-fix final re-review minors N1-N7 and the hand-launch "over by 0.00 kg" message (ruling K-74)."""

import inspect
from pathlib import Path

import pytest

from src.agent import design_chat, explorer
from src.agent.agent_schemas import DesignerTurn, FieldChange, ProposedChange
from src.agent.evaluator import MODEL_ESTIMATE_CHECK_NOTE, Evaluation
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.as_built import closure
from src.tools.as_built.agreement import as_built_agreement
from src.tools.as_built.closure import AS_BUILT_LEDGER_SOURCE, CAD_CAP_FLAG, CYCLE_RESOLVED_KIT_SOURCE
from src.tools.as_built.limits import as_built_limit_failures
from src.tools.sizing import mission_solver, spar_failure
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.topology import hand_launch_limits
from src.ui.design_loop import NOT_CHECKED_TEXT, basis_suffix, checked_text
from src.ui.examples import G1_HAND_LAUNCH
from tests.agent_fakes import ScriptedLLM
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED

WITHIN_TOLERANCE: float = 1.02  # 2 % heavier: inside the 3 % agreement band


def _cycle(mtow: float, **update: object) -> SizingOutput:
    return matched_g1()[0].model_copy(update={"mtow_kg": mtow, "structure_source": CYCLE_RESOLVED_KIT_SOURCE} | update)


def _cad(as_built: float) -> CADArtifacts:
    return CADArtifacts(oml_vsp3_path="a", oml_step_path="b", assembly_step_path="c", x_cg_m=0.3, static_margin=0.11,
                        collision_count=0, as_built_mass_kg=as_built, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0,
                        ixz_kgm2=0.0)


# ------------------------------------------------------------------------------------------------- N1 ---
def test_the_k71_design_is_labelled_as_resized_on_the_as_built_ledger() -> None:
    assert AS_BUILT_LEDGER_SOURCE == "re-sized on the as-built ledger; no kit"
    assert AS_BUILT_LEDGER_SOURCE in CAD_CAP_FLAG and "model estimate" not in CAD_CAP_FLAG
    assert '"structure_source": AS_BUILT_LEDGER_SOURCE' in inspect.getsource(closure._cap_result)
    labelled = SizingOutput.model_validate(
        {**matched_g1()[0].model_dump(exclude=set(SizingOutput.model_computed_fields)),
         "structure_source": AS_BUILT_LEDGER_SOURCE})
    agreement = as_built_agreement(labelled, _cad(10.0), G1_ELECTRIC_FW, matched_g1()[1])
    assert not agreement.gated and AS_BUILT_LEDGER_SOURCE in agreement.detail
    assert "model estimate" not in agreement.detail


# ------------------------------------------------------------------------------------------------- N2 ---
def test_a_budget_cut_card_says_only_not_evaluated() -> None:
    cut = {"basis": explorer.KIT_SEARCH_BASIS_NOTE, "kit_closed": False,
           "result": {"reason": explorer.TIME_BUDGET_REASON}}
    assert basis_suffix(cut) == "" and checked_text(cut) == NOT_CHECKED_TEXT
    option = explorer.ExploreOption("endurance", explorer._change("x"),
                                    Evaluation(False, None, None, None, None, None, explorer.TIME_BUDGET_REASON),
                                    0.1, False, None, False)
    assert explorer._kit_searched(option).basis == ""


# ------------------------------------------------------------------------------------------------- N3 ---
def test_the_budget_comment_states_the_one_closure_overrun() -> None:
    source = inspect.getsource(explorer)
    assert "overrun" in source and "one kit closure" in source
    notes = Path(__file__).resolve().parents[1] / "docs/superpowers/plans/2026-12-02-kit-fix-rebaseline-notes.md"
    assert "one in-flight kit closure" in notes.read_text()


# ------------------------------------------------------------------------------------------------- N4 ---
def test_a_proposal_checked_without_a_what_if_carries_the_basis_note(tmp_path: Path) -> None:
    from src.tools.database.seed_data import seed_database

    db = seed_database(tmp_path / "catalog.db")
    proposal = ProposedChange(label="Shorter", changes=[FieldChange(field="endurance_hours", value="4.0")])
    turns = [DesignerTurn(message="try 4 h", what_ifs=[], proposal=proposal, done=True)]
    ctx = design_chat.ChatContext(requirements=REQ_FAILED, assumptions=DEFAULT_ASSUMPTIONS, failed_gates=(),
                                  options=(), allow_knobs=False, db_path=db)
    reply = design_chat.answer(ScriptedLLM(designer_turns=turns), ctx, (), "shorter?")
    assert reply.proposal is not None and MODEL_ESTIMATE_CHECK_NOTE in reply.text


# ------------------------------------------------------------------------------------------------- N5 ---
@pytest.mark.parametrize("has_req, has_bom, missing", [(True, False, "parts list"), (False, True, "requirements")])
def test_unchecked_limits_are_not_called_a_breach(has_req: bool, has_bom: bool, missing: str) -> None:
    req = G1_ELECTRIC_FW if has_req else None
    bom = matched_g1()[1] if has_bom else None
    agreement = as_built_agreement(_cycle(10.0), _cad(11.0), req, bom)
    assert agreement.blocks and f"limits not checked: {missing}" in agreement.detail
    assert "breaks a mission limit" not in agreement.detail


# ------------------------------------------------------------------------------------------------- N6 ---
def test_a_heavier_kit_within_the_band_says_its_limits_were_not_rechecked() -> None:
    agreement = as_built_agreement(_cycle(10.0), _cad(10.0 * WITHIN_TOLERANCE), G1_ELECTRIC_FW, matched_g1()[1])
    assert agreement.within and "within ±3 %; limits not re-checked" in agreement.detail


# ------------------------------------------------------------------------------------------------- N7 ---
def test_the_lower_stall_limit_is_named() -> None:
    cap = hand_launch_limits(G1_HAND_LAUNCH).max_stall_speed_ms
    stricter = OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "max_stall_speed_ms": cap - 1.0})
    failures = as_built_limit_failures(stricter, _cycle(4.0, v_stall_takeoff_ms=cap - 1.0), matched_g1()[1], 5.0)
    stall = next(f for f in failures if "stalls" in f)
    assert "stall-speed limit" in stall and "hand-launch stall cap" not in stall
    at_cap = as_built_limit_failures(G1_HAND_LAUNCH, _cycle(4.0, v_stall_takeoff_ms=cap), matched_g1()[1], 5.0)
    assert any("hand-launch stall cap" in f for f in at_cap)


# --------------------------------------------------------------------------------------------- rounding ---
@pytest.mark.parametrize("excess, text", [(0.001, "at the ceiling"), (0.004, "at the ceiling"),
                                          (0.04, "over by 0.04 kg")])
def test_the_hand_launch_excess_never_reads_over_by_zero(excess: float, text: str) -> None:
    ceiling = hand_launch_limits(G1_HAND_LAUNCH).max_mtow_kg
    with pytest.raises(SizingDivergenceError) as exc:
        mission_solver._material_and_launch_fields(G1_HAND_LAUNCH, DEFAULT_ASSUMPTIONS, "hand", ceiling + excess)
    message = str(exc.value)
    assert text in message and "over by 0.00" not in message and f"{ceiling + excess:.3f} kg" in message
    assert spar_failure.ceiling_excess_text(ceiling + excess, ceiling) == text
