"""Task 6 fix round 1, user decision A (2026-12-18): a design whose wing-capacity levers stop at a hard requirement
limit is built with a gust rating, a V_C gust U <= 15.2 m/s (AEP-83 Ed A UL5.3) that closes within the limits (a
closing rating, not guaranteed the highest: Task 17 ruling, tests at the end). V_Cmax's gust scales in the same proportion (the spec gives it no basis of its own: Ed A's 7.6 m/s is half
the V_C value). The rating is a rule-only sizing parameter booked on the sizing output; a design that meets
15.2 m/s is unchanged."""

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import GUST_RATING_KEY, OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.tubes import design_gust_cases
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS
from src.tools.structures.gust_loads import WingGustBasis, wing_gust_cases
from tests.reference_designs import CASES

SETTINGS = DEFAULT_FABRICATION
G1_EPP_HAND_CL_MAX = 1.1791235672552  # tests/data/closed_designs/g1_epp_hand_sizing.json (the gust cap's V_S)
BASIS = WingGustBasis(3.0, 0.32, 0.17, 12.0, 18.0, cl_max=G1_EPP_HAND_CL_MAX)


def _rated(rating: float) -> WingGustBasis:
    return WingGustBasis(3.0, 0.32, 0.17, 12.0, 18.0, gust_rating_ms=rating, cl_max=G1_EPP_HAND_CL_MAX)


def test_the_rating_knob_is_unset_by_default_and_bounded_by_the_standard():
    assert OVERRIDE_DEFAULTS[GUST_RATING_KEY] == 0.0  # 0: no rating, the full STANAG gust
    assert OVERRIDE_BOUNDS[GUST_RATING_KEY] == (0.0, GUST_UDE_AT_VC_MS)


def test_no_rating_keeps_the_standard_gusts():
    vc, vcmax = wing_gust_cases(BASIS)
    assert (vc.gust_ms, vcmax.gust_ms) == (GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS)


def test_a_rating_scales_both_gusts_in_the_same_proportion():
    vc, vcmax = wing_gust_cases(_rated(10.0))
    assert vc.gust_ms == 10.0
    assert vcmax.gust_ms == pytest.approx(GUST_UDE_AT_VCMAX_MS * 10.0 / GUST_UDE_AT_VC_MS)
    full_vc, full_vcmax = wing_gust_cases(BASIS)
    # the uncapped (Pratt) n scales with the gust; the capped n need not (Task 13k: the cap is the wing's lift)
    assert vc.pratt_load_factor < full_vc.pratt_load_factor and vcmax.pratt_load_factor < full_vcmax.pratt_load_factor


@pytest.mark.parametrize("rating", [0.0, -1.0, GUST_UDE_AT_VC_MS + 0.1])
def test_a_rating_outside_the_standard_is_refused(rating):
    with pytest.raises(ValueError):
        wing_gust_cases(_rated(rating))


def test_sizing_books_the_rating_and_the_kit_and_epp_inputs_see_it():
    rated = size_aircraft(CASES["g1"], {GUST_RATING_KEY: 10.0})
    assert rated.gust_rating_ms == 10.0
    assert [c.gust_ms for c in design_gust_cases(rated)] == pytest.approx(
        [10.0, GUST_UDE_AT_VCMAX_MS * 10.0 / GUST_UDE_AT_VC_MS])
    epp_inputs = kit_wing_spar_inputs(rated, SETTINGS)
    assert epp_inputs.gust_rating_ms == 10.0 and epp_inputs.gust_basis().gust_rating_ms == 10.0


def test_an_unrated_sizing_books_none_and_serialises_as_before():
    sizing = size_aircraft(CASES["g1"])
    assert sizing.gust_rating_ms is None
    assert "gust_rating_ms" not in sizing.model_dump_json()


# ------------------------------------------------------------------------------------ the search on U ---
from src.tools.as_built.gust_rating import (  # noqa: E402
    GUST_RATING_FLOOR_MS, GUST_RATING_RESOLUTION_MS, MAX_RATING_EVALUATIONS, search_gust_rating,
)


def _closing_below(threshold: float, asked: list[float]):
    def closes(rating: float) -> bool:
        asked.append(rating)
        return rating <= threshold + 1e-9
    return closes


def test_the_search_finds_the_largest_closing_rating_on_its_grid():
    asked: list[float] = []
    assert search_gust_rating(_closing_below(11.37, asked)) == pytest.approx(11.3)
    assert len(asked) <= MAX_RATING_EVALUATIONS
    assert all(GUST_RATING_FLOOR_MS - 1e-9 <= u <= GUST_UDE_AT_VC_MS + 1e-9 for u in asked)


def test_the_search_is_bounded_and_documented():
    assert GUST_RATING_FLOOR_MS == GUST_UDE_AT_VCMAX_MS  # the standard's own lower gust value (a flagged call)
    assert GUST_RATING_RESOLUTION_MS == 0.1


def test_no_rating_when_even_the_floor_does_not_close():
    assert search_gust_rating(_closing_below(5.0, [])) is None


def test_a_design_closing_at_the_standard_returns_the_standard_after_one_closure():
    # review: "closes at 15.2" is told apart from "not even at the floor" (None)
    asked: list[float] = []
    assert search_gust_rating(_closing_below(20.0, asked)) == GUST_UDE_AT_VC_MS
    assert asked == [GUST_UDE_AT_VC_MS]


def test_the_floor_itself_can_be_the_rating():
    assert search_gust_rating(_closing_below(GUST_RATING_FLOOR_MS, [])) == pytest.approx(GUST_RATING_FLOOR_MS)


# ---------------------------------------------------------------------- the critic's fallback and its warning ---
from src.agent import critic, nodes  # noqa: E402
from src.agent.wing_levers import CapacityPlan, CapacityReading  # noqa: E402
from src.schemas.knobs import MIN_POD_DIAMETER_KEY, ROOT_THICKNESS_SCALE_KEY  # noqa: E402
from src.schemas.state import WingCapacityFailure  # noqa: E402
from src.ui import presenters  # noqa: E402
from tests.gate_fixtures import cad_artifacts  # noqa: E402
from tests.reference_designs import G1_EPP_HAND, saved_kit_design  # noqa: E402
from tests.test_wing_lever_stop import SPIRAL  # noqa: E402

WARNING = ("rated to 11.3 m/s gust, below STANAG 4703's 15.2 m/s (a gust rating at which the kit builds; the search "
           "does not guarantee it is the highest that builds)")
SM_KNOB = critic.TAILED_SM_KNOB


def _stopped_state() -> dict:
    failure = WingCapacityFailure(cause="socket", multiplier=None, shortfall=None, pod_m=0.163, refused_at_kg=17.4,
                                  diverged=True)
    return {"stage_error": {"stage": "sizing", "message": "EPP foam wing does not close",
                            "failure_kind": "wing_capacity", "wing_capacity": failure},
            "sizing_overrides": {ROOT_THICKNESS_SCALE_KEY: 1.03, MIN_POD_DIAMETER_KEY: 0.171, "aspect_ratio": 9.07},
            "critic_log": SPIRAL, "requirements": G1_EPP_HAND}


def test_a_stopped_lever_path_falls_back_to_the_searched_rating(monkeypatch, tmp_path):
    searched = []

    def search(closes):
        searched.append(closes)
        return 11.3

    monkeypatch.setattr(nodes, "search_gust_rating", search)
    monkeypatch.setattr(nodes, "rating_closes", lambda req, overrides, *a: ("closes", dict(overrides)))
    plan = nodes._capacity_plan(_stopped_state(), db_path=tmp_path / "db")
    assert len(searched) == 1
    # the rating is searched with the levers put back where the run's first capacity pass found them
    assert searched[0] == ("closes", {ROOT_THICKNESS_SCALE_KEY: 1.0, MIN_POD_DIAMETER_KEY: 0.0, "aspect_ratio": 12.0})
    assert plan.stopped and plan.lever == "gust_rating" and plan.gust_rating_ms == 11.3
    assert "fallback: " + WARNING in plan.summary()
    assert plan.record()["gust_rating_ms"] == 11.3


def test_the_critic_applies_the_rating_and_restores_the_levers(monkeypatch, tmp_path):
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: 11.3)
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: None)
    state = _stopped_state()
    plan = nodes._capacity_plan(state, db_path=tmp_path / "db")
    gate = critic.pipeline_gate("sizing", "EPP foam wing does not close", "wing_capacity")
    overrides, changes = critic.apply_adjustments(state["sizing_overrides"], "electric", [], [gate], None, "sizing",
                                                  band=None, sm_knob=SM_KNOB, capacity=plan)
    assert overrides == {ROOT_THICKNESS_SCALE_KEY: 1.0, MIN_POD_DIAMETER_KEY: 0.0, "aspect_ratio": 12.0,
                         GUST_RATING_KEY: 11.3}
    assert {c.knob for c in changes} == {ROOT_THICKNESS_SCALE_KEY, MIN_POD_DIAMETER_KEY, "aspect_ratio",
                                         GUST_RATING_KEY}
    assert all(c.source == "rule" for c in changes)
    assert critic.unfixable([gate], None, "sizing", band=None, sm_knob=SM_KNOB, capacity=plan) == []


def test_no_search_without_a_database_or_once_a_rating_is_set(monkeypatch, tmp_path):
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: pytest.fail("searched"))
    assert nodes._capacity_plan(_stopped_state()).lever == ""
    rated = _stopped_state()
    rated["sizing_overrides"] = {**rated["sizing_overrides"], GUST_RATING_KEY: 11.3}
    assert nodes._capacity_plan(rated, db_path=tmp_path / "db").lever == ""


def test_no_rating_found_keeps_the_stop(monkeypatch, tmp_path):
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: None)
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: None)
    plan = nodes._capacity_plan(_stopped_state(), db_path=tmp_path / "db")
    assert plan.stopped and plan.lever == ""


def test_a_rated_design_passes_the_capacity_gate_as_a_warning_and_says_so_everywhere():
    _, sizing, bom = saved_kit_design("g1")
    rated = sizing.model_copy(update={"gust_rating_ms": 11.3})
    gate = critic.wing_capacity_gate(cad_artifacts(), None, gust_rating_ms=rated.gust_rating_ms)
    assert gate.passed and gate.warned and WARNING in gate.detail
    assert ("Gust rating", WARNING) in presenters.sizing_summary(rated)
    assert all(label != "Gust rating" for label, _ in presenters.sizing_summary(sizing))
    from src.pipeline import design_warnings
    assert any(WARNING in w for w in design_warnings(rated, None, None))
    assert not any("rated to" in w for w in design_warnings(sizing, None, None))
    assert not critic.wing_capacity_gate(cad_artifacts(), None).warned  # unrated: unchanged


def test_a_reading_carries_no_rating_field():  # the reading's own fields are unchanged (records reopen)
    assert "gust_rating_ms" not in CapacityReading.__dataclass_fields__
    assert "gust_rating_ms" in CapacityPlan.__dataclass_fields__


def test_the_rating_pass_refuses_every_llm_move_so_the_built_design_is_the_searched_one(monkeypatch, tmp_path,
                                                                                        caplog):
    # review N1: the rating pass restores AR, root and pod width; an LLM move on any knob in that pass would build a
    # design the search never verified, so every LLM move is refused (and the refusal is logged)
    from src.agent.agent_schemas import Adjustment
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: 11.3)
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: None)
    state = _stopped_state()
    plan = nodes._capacity_plan(state, db_path=tmp_path / "db")
    gate = critic.pipeline_gate("sizing", "EPP foam wing does not close", "wing_capacity")
    llm = [Adjustment(knob="aspect_ratio", direction="decrease", reason="a lower AR cuts the root moment"),
           Adjustment(knob="fuselage_length_factor", direction="increase", reason="room")]
    with caplog.at_level("INFO", logger=critic.__name__):
        overrides, changes = critic.apply_adjustments(state["sizing_overrides"], "electric", llm, [gate], None,
                                                      "sizing", band=None, sm_knob=SM_KNOB, capacity=plan)
    assert overrides == {ROOT_THICKNESS_SCALE_KEY: 1.0, MIN_POD_DIAMETER_KEY: 0.0, "aspect_ratio": 12.0,
                         GUST_RATING_KEY: 11.3}
    assert all(c.source == "rule" for c in changes)
    assert any("gust rating" in r.getMessage() and "aspect_ratio" in r.getMessage() for r in caplog.records)


def test_a_restored_design_that_closes_at_the_standard_puts_the_levers_back_with_no_rating(monkeypatch, tmp_path):
    from src.agent.agent_schemas import Adjustment
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: GUST_UDE_AT_VC_MS)
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: None)
    state = _stopped_state()
    plan = nodes._capacity_plan(state, db_path=tmp_path / "db")
    assert plan.lever == "restore" and not plan.stopped and plan.gust_rating_ms is None
    assert "rated to" not in plan.summary() and "the levers ended" not in plan.summary()
    gate = critic.pipeline_gate("sizing", "EPP foam wing does not close", "wing_capacity")
    assert nodes._with_capacity(state, [gate], plan) == [gate]  # no levers-end stop
    llm = [Adjustment(knob="aspect_ratio", direction="decrease", reason="a lower AR cuts the root moment")]
    overrides, changes = critic.apply_adjustments(state["sizing_overrides"], "electric", llm, [gate], None, "sizing",
                                                  band=None, sm_knob=SM_KNOB, capacity=plan)
    assert overrides == {ROOT_THICKNESS_SCALE_KEY: 1.0, MIN_POD_DIAMETER_KEY: 0.0, "aspect_ratio": 12.0}
    assert all(c.source == "rule" for c in changes)
    assert critic.unfixable([gate], None, "sizing", band=None, sm_knob=SM_KNOB, capacity=plan) == []
    # searched once per run: a later stop after the restore keeps the stop
    later = {**state, "critic_log": [*state["critic_log"], {"iteration": 9, "wing_capacity": plan.record()}]}
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: pytest.fail("searched twice"))
    assert nodes._capacity_plan(later, db_path=tmp_path / "db").lever != "restore"


def test_nothing_closing_even_at_the_floor_keeps_the_stop_with_its_reason(monkeypatch, tmp_path):
    monkeypatch.setattr(nodes, "search_gust_rating", lambda closes: None)
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: None)
    state = _stopped_state()
    plan = nodes._capacity_plan(state, db_path=tmp_path / "db")
    gate = critic.pipeline_gate("sizing", "EPP foam wing does not close", "wing_capacity")
    [judged] = nodes._with_capacity(state, [gate], plan)
    assert plan.stopped and plan.lever == "" and judged.detail.startswith("the levers ended")
    assert critic.unfixable([judged], None, "sizing", band=None, sm_knob=SM_KNOB, capacity=plan) == ["pipeline"]


def test_the_fallback_loop_search_restore_then_converge_with_the_rating(monkeypatch, tmp_path):
    """End to end over two critic passes, no LLM, on a constructed closure (fast): pass 1 stops at the hand-launch
    limit, searches (the real bisection), restores the levers and sets the rating; pass 2, sized with exactly those
    overrides, converges with the capacity gate passing as the rating warning."""
    from tests.test_flight_control import load_design
    visited: list[float] = []
    verified: list[dict] = []

    def constructed(req, overrides, *rest):
        verified.append(dict(overrides))

        def closes(rating_ms: float) -> bool:
            visited.append(rating_ms)
            return rating_ms <= 9.45  # closes up to 9.4 m/s on the grid, as g1_epp_hand's real search found
        return closes

    monkeypatch.setattr(nodes, "rating_closes", constructed)
    ctx = nodes.AgentContext(llm=None, outputs_root=tmp_path, db_path=tmp_path / "db", max_iterations=10)
    first = {**_stopped_state(), "iteration_count": 4, "out_dir": str(tmp_path)}
    update = nodes.design_critic(first, ctx)
    assert visited == [15.2, 7.6, 11.4, 9.5, 8.5, 9.0, 9.2, 9.3, 9.4]
    assert update["sizing_overrides"] == {**verified[0], GUST_RATING_KEY: 9.4}  # the design the search closed
    assert verified[0] == {ROOT_THICKNESS_SCALE_KEY: 1.0, MIN_POD_DIAMETER_KEY: 0.0, "aspect_ratio": 12.0}
    assert "fallback: rated to 9.4 m/s gust" in update["critic_log"][-1]["summary"]
    # pass 2: the pipeline re-ran on those overrides (a built, balanced design; the sizing books the rating)
    req, sizing, bom, aero, cad = load_design("g1_epp_hand")
    second = {"requirements": req, "sizing_results": sizing.model_copy(update={"gust_rating_ms": 9.4}),
              "selected_bom": bom, "aero_stability": aero, "cad_artifacts": cad, "out_dir": str(tmp_path),
              "sizing_overrides": update["sizing_overrides"], "critic_log": update["critic_log"],
              "iteration_count": update["iteration_count"]}
    monkeypatch.setattr(nodes, "rating_closes", lambda *a: pytest.fail("searched again"))
    done = nodes.design_critic(second, ctx)
    assert done.get("converged") is True
    capacity = next(g for g in done["gate_results"] if g["name"] == critic.CAPACITY_GATE)
    assert capacity["passed"] and capacity["warned"] and "rated to 9.4 m/s gust" in capacity["detail"]


# ----------------------------------------- Task 17, user ruling 2026-12-20: keep the fast bisection, and say so ---
# `search_gust_rating` bisects a 0.1 m/s grid, and building is not monotone in the gust (the light pusher builds at
# 11.3, 10.4 and 9.6 m/s but not at 11.4, 9.9 or 9.7: a pack or root step opens a second feasible band,
# task17-logs/monotone/FINDING.txt). The rating it returns is one at which the kit builds, not necessarily the
# highest. Wherever a gust rating is shown (the gust-rating row and the sizing summary in the report and Streamlit,
# the capacity gate's text, the run warnings, the structure-estimates and gust-flight notes the API also serves),
# one shared sentence says so.
import inspect  # noqa: E402

from src.pipeline import design_warnings  # noqa: E402
from src.tools.as_built import gust_rating as gust_rating_module  # noqa: E402
from src.tools.structures.gust_loads import GUST_RATING_CAVEAT, rating_warning  # noqa: E402
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS  # noqa: E402
from tests.test_gust_presenters import CHECKS, _fcs, _nine  # noqa: E402


def _rated_g1_sizing():
    _, sizing, _ = saved_kit_design("g1")
    return sizing.model_copy(update={"gust_rating_ms": G1_EPP_HAND_GUST_RATING_MS})


def test_the_caveat_is_one_shared_sentence():
    assert GUST_RATING_CAVEAT == ("a gust rating at which the kit builds; the search does not guarantee it is the "
                                  "highest that builds")


def test_the_rating_warning_carries_the_caveat():
    warning = rating_warning(G1_EPP_HAND_GUST_RATING_MS)
    assert warning.startswith("rated to 9.0 m/s gust, below STANAG 4703's 15.2 m/s")
    assert GUST_RATING_CAVEAT in warning


def test_the_gust_rating_row_and_the_sizing_summary_carry_the_caveat():
    rows = presenters.structure_rows(CHECKS, n_limit=4.0, gust_rating_ms=G1_EPP_HAND_GUST_RATING_MS)
    assert GUST_RATING_CAVEAT in rows[0]["Result"]
    assert GUST_RATING_CAVEAT in dict(presenters.sizing_summary(_rated_g1_sizing()))["Gust rating"]


def test_the_capacity_gate_and_the_run_warning_carry_the_caveat_and_never_claim_the_largest():
    gate = critic.wing_capacity_gate(cad_artifacts(), None, gust_rating_ms=G1_EPP_HAND_GUST_RATING_MS)
    assert gate.warned and GUST_RATING_CAVEAT in gate.detail
    warning = next(w for w in design_warnings(_rated_g1_sizing(), None, None) if w.startswith("Wing rated"))
    assert GUST_RATING_CAVEAT in warning and "largest" not in warning


def test_the_structure_estimates_and_the_gust_flight_note_carry_the_caveat():
    assert GUST_RATING_CAVEAT in presenters.structure_estimates(G1_EPP_HAND_GUST_RATING_MS)[-1]
    assert GUST_RATING_CAVEAT not in presenters.structure_estimates(None)[-1]
    rated = _fcs(*_nine()).model_copy(update={"gust_rating_flown_ms": G1_EPP_HAND_GUST_RATING_MS})
    assert GUST_RATING_CAVEAT in presenters.gust_flight_note(rated)
    assert GUST_RATING_CAVEAT not in presenters.gust_flight_note(_fcs(*_nine()))


def test_the_sitl_gust_row_and_the_gate_sentence_carry_the_caveat_when_the_rating_was_flown():
    from src.ui import gate_text
    from src.ui.agent_service import AgentRunView
    rated = _fcs(*_nine()).model_copy(update={"gust_rating_flown_ms": G1_EPP_HAND_GUST_RATING_MS})
    full = _fcs(*_nine())
    assert GUST_RATING_CAVEAT in presenters.gust_summary_row(rated)["Result"]
    assert GUST_RATING_CAVEAT not in presenters.gust_summary_row(full)["Result"]
    gate = critic.gates_as_dicts([critic.flight_gust_gate(rated)])[0]
    sentence = gate_text.gate_sentence(gate, AgentRunView("converged", fcs=rated))
    assert GUST_RATING_CAVEAT in sentence and sentence.count(GUST_RATING_CAVEAT) == 1
    held = gate_text.gate_sentence(critic.gates_as_dicts([critic.flight_gust_gate(full)])[0],
                                   AgentRunView("converged", fcs=full))
    assert GUST_RATING_CAVEAT not in held


def test_the_search_docstrings_drop_the_monotone_claim_and_say_it_returns_a_closing_rating():
    module_doc = inspect.getdoc(gust_rating_module) or ""
    search_doc = inspect.getdoc(gust_rating_module.search_gust_rating) or ""
    assert "monotone" not in module_doc and "monotone" not in search_doc
    assert "largest" not in search_doc and "a closing rating" in search_doc


# Final review fix: every design error is "this rating does not close", never a crash of the search.
from src.pipeline import DESIGN_ERRORS, PipelineError  # noqa: E402
from src.tools.database.matcher import ComponentNotFoundError  # noqa: E402


def test_the_not_closing_errors_cover_every_design_error_but_the_pipelines_own():
    covered = set(gust_rating_module.NOT_CLOSING_ERRORS)
    missing = {e for e in DESIGN_ERRORS if not any(issubclass(e, c) for c in covered)}
    assert missing == {PipelineError}  # defined in pipeline (an import cycle); size_as_built never raises it


def test_a_design_error_at_a_trial_rating_means_it_does_not_close(monkeypatch):
    def fake(req, overrides, assumptions, settings, db_path):
        if overrides[GUST_RATING_KEY] < GUST_UDE_AT_VC_MS:
            raise ComponentNotFoundError("no motor fits at this rating")
        raise AssertionError("the full standard is not under test")

    monkeypatch.setattr(gust_rating_module, "size_as_built", fake)
    closes = gust_rating_module.rating_closes(CASES["g1"], {}, None, SETTINGS, None, None)
    assert closes(10.0) is False
