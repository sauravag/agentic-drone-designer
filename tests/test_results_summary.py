"""The verdict, the Asked / Got rows and the checks line for a run (UI improvements, Task 4)."""
from dataclasses import replace
from pathlib import Path

import pytest

from src import pipeline
from src.agent.critic import GROUP_UPPER_KG
from src.schemas.changes import ChangeSet
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.reserve import installed_reserve
from src.tools.sizing.topology import ELECTRIC_MAX_MTOW_KG
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from src.ui.cost_presenters import NOT_PRICED_TEXT
from src.ui.gate_text import failure_sentence, gate_sentence
from src.ui.results_summary import (NOT_COMPUTED, TOP_FIXES, asked_got_rows, checks_line, run_caption, run_number,
                                    time_on_station_text, verdict)
from tests.gate_fixtures import cad_artifacts
from tests.reference_designs import G1_CUSTOM_PAYLOAD, G1_ELECTRIC_FW, G1_EPP_HAND, G2_ELECTRIC_VTOL, REQ_FAILED

QUICK_STAGES = {"aero_cad": False, "sitl": False}
PASSED_GATES = tuple({"name": name, "passed": True, "status": "pass", "detail": ""}
                     for name in ("collisions_and_group", "reserve"))


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> pipeline.DesignRun:
    root = tmp_path_factory.mktemp("results_summary")
    return pipeline.run_design(G1_ELECTRIC_FW, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)


@pytest.fixture(scope="module")
def run_view(run: pipeline.DesignRun) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW, sizing=run.sizing, bom=run.bom,
                        gates=PASSED_GATES, run_stages=QUICK_STAGES)


@pytest.fixture(scope="module")
def custom_view(tmp_path_factory: pytest.TempPathFactory) -> AgentRunView:
    """The G1 mission with its 1.0 kg Custom payload (an internal nadir box): the payload rows' subject since the G1
    reference carries the named, external NextVision Raptor (Task 11c)."""
    root = tmp_path_factory.mktemp("results_summary_custom")
    custom = pipeline.run_design(G1_CUSTOM_PAYLOAD, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)
    return AgentRunView("converged", run_id="r2", requirements=G1_CUSTOM_PAYLOAD, sizing=custom.sizing,
                        bom=custom.bom, gates=PASSED_GATES, run_stages=QUICK_STAGES)


@pytest.fixture(scope="module")
def hybrid_view() -> AgentRunView:
    req = G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0})
    return AgentRunView("converged", run_id="h1", requirements=req, sizing=size_aircraft(req))


@pytest.fixture(scope="module")
def refused_view() -> AgentRunView:
    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "sizing failed: spiral",
            "failure_kind": "mass_spiral"}
    return AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=(gate,))


def test_fixes_are_defanged_like_the_sentence(refused_view: AgentRunView) -> None:
    change = {"label": "Try [x](http://e.com) <b>", "requirements": {}, "knobs": {}, "assumptions": {}}
    view = replace(refused_view, options=(_option("lever", change),))
    (fix,) = verdict(view).fixes
    assert "[x]" not in fix.replace("\\[", "") and "<b>" not in fix


def _option(lever: str, change: dict[str, object], closes: bool = True) -> dict[str, object]:
    result = {"closes": closes, "mtow_kg": 20.0, "dod_group": 2, "propulsion": "electric", "reason": ""}
    return {"lever": lever, "change": ChangeSet.model_validate(change).model_dump(), "result": result,
            "relative_change": 0.5, "closes": closes, "mtow_saved_kg": None, "group_drop": False}


FIRST_CHANGE = {"label": "Li-ion", "requirements": {}, "knobs": {},
                "assumptions": {"liion_specific_energy_wh_kg": 350.0}}
SECOND_CHANGE = {"label": "hybrid", "requirements": {"propulsion_type": "series_hybrid"}, "knobs": {},
                 "assumptions": {"fuel_reserve_fraction": 0.15}}
THIRD_CHANGE = {"label": "endurance", "requirements": {"endurance_hours": 3.0}, "knobs": {}, "assumptions": {}}


@pytest.fixture(scope="module")
def refused_view_with_options(refused_view: AgentRunView) -> AgentRunView:
    options = (_option("liion", FIRST_CHANGE), _option("propulsion", SECOND_CHANGE),
               _option("endurance", THIRD_CHANGE), _option("other", THIRD_CHANGE, closes=False))
    return replace(refused_view, explorer_mode="closure", options=options)


def test_converged_verdict_reads_works_with_payload_endurance_and_radius(run_view: AgentRunView) -> None:
    v = verdict(run_view)
    # Task 11c: G1 carries the NextVision Raptor (0.64 kg; was a 1 kg Custom payload)
    assert v.kind == "works" and v.sentence.startswith("✅ Works: 0.64 kg for 2 h on station, 15 km radius.")
    assert "Electric" in v.sentence and "runway take-off" in v.sentence


def test_refusal_verdict_names_the_failure_and_the_two_closest_fixes(refused_view_with_options: AgentRunView) -> None:
    view = refused_view_with_options
    v = verdict(view)
    assert v.kind == "does_not_close" and v.sentence.startswith("❌ ISR-Forge found no battery-electric quadplane")
    assert len(v.fixes) == TOP_FIXES
    assert v.fixes[0] == change_text(ChangeSet.model_validate(FIRST_CHANGE), view, plain=True)
    assert v.fixes[1] == change_text(ChangeSet.model_validate(SECOND_CHANGE), view, plain=True)


def test_not_converged_with_a_sizing_lists_each_failed_gate(run_view: AgentRunView) -> None:
    gates = ({"name": "reserve", "passed": False, "status": "fail", "detail": "x"},)
    v = verdict(replace(run_view, status="not_converged", gates=gates))
    assert v.sentence == "❌ Does not pass every check:" and v.bullets == (gate_sentence(gates[0], run_view),)


def test_sitl_failed_verdict_is_a_warning_with_the_flight_sentence(run_view: AgentRunView) -> None:
    v = verdict(replace(run_view, status="converged_sitl_failed"))
    assert v.kind == "flight_test_failed"
    assert v.sentence.startswith("⚠️ Sizes and passes the checks, but the simulated flight failed:")


def test_an_error_view_reads_as_an_error() -> None:
    v = verdict(AgentRunView("error", message="boom"))
    assert v.kind == "error" and "boom" in v.sentence


def test_a_clarification_view_asks_for_more_information_never_an_error() -> None:
    v = verdict(AgentRunView("clarification", message="Which payload?"))
    assert v.kind == "needs_info" and v.sentence == "Needs more information: Which payload?"
    assert verdict(AgentRunView("clarification")).sentence == "Needs more information:"


def test_time_on_station_needs_the_computed_reserve(run_view: AgentRunView) -> None:
    r = installed_reserve(run_view.sizing, run_view.bom)
    assert time_on_station_text(run_view) == f"2.0 h + {r:.0%} reserve"
    assert time_on_station_text(replace(run_view, bom=None)) is None


def test_rows_mark_auto_choices_and_hide_fixed_ones(run_view: AgentRunView) -> None:
    rows = {r["Row"]: r for r in asked_got_rows(run_view)}
    assert rows["Propulsion"]["Asked"] == "auto" and rows["Propulsion"]["Got"] == "electric · chosen"
    assert rows["Airframe"]["Got"].endswith("· chosen") and "Size class" in rows and "Launch" in rows
    assert rows["Range"]["Got"] == "sized for it"
    assert rows["Total flight time"]["Got"].endswith(" h (climb, transit there and back, on station)")
    fixed = replace(run_view, requirements=G1_ELECTRIC_FW.model_copy(
        update={"airframe_topology": "fixed_wing", "group_constraint": 1, "launch_method": "runway"}))
    assert {"Airframe", "Size class", "Launch"}.isdisjoint(r["Row"] for r in asked_got_rows(fixed))


def test_size_class_names_the_limit_from_its_source(run_view: AgentRunView) -> None:
    got = {r["Row"]: r for r in asked_got_rows(run_view)}["Size class"]["Got"]
    assert got == f"Group 1 (US DoD, under {GROUP_UPPER_KG[1]:g} kg) · chosen"


def test_hybrid_switch_row_gives_the_reason_with_the_source_limits(hybrid_view: AgentRunView) -> None:
    got = {r["Row"]: r for r in asked_got_rows(hybrid_view)}["Propulsion"]["Got"]
    assert got.startswith("series hybrid (petrol generator) · chosen: ")
    assert f"{ELECTRIC_MAX_MTOW_KG:g} kg" in got or "could not close" in got


@pytest.mark.parametrize("tripped, expected", [("mtow", "(over 15 kg)"), ("endurance", "(over 3 h)"),
                                                ("both", "(over 15 kg and over 3 h)")])
def test_envelope_reason_names_only_the_limit_that_tripped(hybrid_view: AgentRunView, tripped: str,
                                                           expected: str) -> None:
    choice = hybrid_view.sizing.propulsion_choice.model_copy(update={
        "reason": "outside_electric_envelope", "limit_tripped": tripped, "electric_mtow_kg": 16.2,
        "max_mtow_kg": 15.0, "max_endurance_h": 3.0})
    view = replace(hybrid_view, sizing=hybrid_view.sizing.model_copy(update={"propulsion_choice": choice}))
    got = {r["Row"]: r for r in asked_got_rows(view)}["Propulsion"]["Got"]
    assert "battery-electric closes at 16.2 kg but is outside the electric envelope " + expected in got


def test_payload_row_names_the_parts_list_class_for_a_custom_payload(custom_view: AgentRunView) -> None:
    got = {r["Row"]: r for r in asked_got_rows(custom_view)}["Payload"]["Got"]
    assert got.startswith("sized for 1 kg, 15 W")
    assert ("as a size reference" in got) == (custom_view.bom.payload_booked is not None)


def test_stall_row_marks_the_hand_launch_cap() -> None:
    req = G1_ELECTRIC_FW.model_copy(update={"launch_method": "hand", "runway_available": False,
                                            "max_stall_speed_ms": 30.0})
    rows = {r["Row"]: r for r in asked_got_rows(AgentRunView("not_converged", requirements=req))}
    assert "(hand-launch cap)" in rows["Stall speed"]["Asked"]


def test_weight_and_span_add_the_as_built_mass_when_a_kit_was_built(run_view: AgentRunView) -> None:
    plain = {r["Row"]: r for r in asked_got_rows(run_view)}["Weight / span"]["Got"]
    kit = cad_artifacts(as_built_mass_kg=5.0, kit_mass_kg=1.0)
    built = {r["Row"]: r for r in asked_got_rows(replace(run_view, cad=kit))}
    assert "as built" not in plain and built["Weight / span"]["Got"].endswith("· 5.00 kg as built")


def test_checks_line_counts_statuses_and_quick_check_gaps(run_view: AgentRunView) -> None:
    # Task 6g: the wing_capacity gate is one more check, counted 'not run' when no CAD ran; gust-flutter Task 11
    # the flutter gate one more (the SITL flight_gust gate is not counted here).
    assert checks_line(run_view) == ("Checks: 2 passed · 5 not run (quick check) · "
                                     "simulated flight: not run (quick check)")


def test_checks_line_counts_failures_and_the_flight_outcome(run_view: AgentRunView) -> None:
    gates = (*PASSED_GATES, {"name": "static_margin", "passed": False, "status": "fail", "detail": ""})
    line = checks_line(replace(run_view, gates=gates, cad=cad_artifacts(), status="converged_sitl_failed"))
    assert line == "Checks: 2 passed · 1 failed · simulated flight: could not complete"


def test_a_legacy_view_without_run_facts_reads_not_computed(run_view: AgentRunView) -> None:
    legacy = replace(run_view, sizing=run_view.sizing.model_copy(update={"propulsion_choice": None}), bom=None,
                     cost=None, gates=({"name": "pipeline", "passed": False, "detail": "x"},))
    rows = {r["Row"]: r for r in asked_got_rows(legacy)}
    assert rows["Time on station"]["Got"] == NOT_COMPUTED and rows["Propulsion"]["Got"] == "electric · chosen"
    assert rows["Parts cost"]["Got"] == NOT_PRICED_TEXT and verdict(legacy)


def test_a_refusal_without_a_failure_kind_or_options_still_reads_plainly(refused_view: AgentRunView) -> None:
    v = verdict(replace(refused_view, gates=(), options=(), explorer_note="closes unchanged"))
    assert v.sentence == "❌ " + failure_sentence("other", refused_view) and v.fixes == ()


def test_refusal_rows_never_show_a_sizing_figure(refused_view: AgentRunView) -> None:
    rows = {r["Row"]: r for r in asked_got_rows(refused_view)}
    assert rows["Weight / span"]["Got"] == NOT_COMPUTED and rows["Range"]["Got"] == NOT_COMPUTED
    assert rows["Payload"]["Got"] == NOT_COMPUTED and rows["Propulsion"]["Got"] == NOT_COMPUTED


def test_run_number_and_caption() -> None:
    views = [AgentRunView("converged", run_id="a"), AgentRunView("converged", run_id="b")]
    assert run_number(views, "b") == 2 and run_number(views, "zz") is None and run_number(views, None) is None
    assert run_caption(views[1], 2) == "Run #2 · `b`"


def test_range_reads_sized_for_it_whenever_a_sizing_exists(run_view: AgentRunView) -> None:
    failed = replace(run_view, status="not_converged",
                     gates=({"name": "reserve", "passed": False, "status": "fail"},))
    assert {r["Row"]: r for r in asked_got_rows(failed)}["Range"]["Got"] == "sized for it"


FULL_STAGES = {"aero_cad": True, "sitl": True}


def test_not_run_reasons_follow_the_run_depth(run_view: AgentRunView) -> None:
    # Task 6g: the wing_capacity gate is one more check, counted 'not run' when no CAD ran; gust-flutter Task 11
    # the flutter gate one more (the SITL flight_gust gate is not counted here).
    assert checks_line(replace(run_view, run_stages=None)) == (
        "Checks: 2 passed · 5 not run · simulated flight: not run")
    flight_off = replace(run_view, run_stages={"aero_cad": True, "sitl": False}, cad=cad_artifacts())
    assert checks_line(flight_off).endswith("simulated flight: not run (simulated flight off)")


def test_a_failed_earlier_step_is_the_reason_for_everything_after_it(run_view: AgentRunView) -> None:
    pipeline_gate = {"name": "pipeline", "passed": False, "status": "fail", "stage": "aero_cad"}
    view = replace(run_view, status="not_converged", run_stages=FULL_STAGES, gates=(pipeline_gate,))
    # Task 6g: the wing_capacity gate is one more check, counted 'not run' when no CAD ran; gust-flutter Task 11
    # the flutter gate one more (the SITL flight_gust gate is not counted here).
    assert checks_line(view) == ("Checks: 0 passed · 1 failed · 7 not run (an earlier step failed) · "
                                 "simulated flight: not run (an earlier step failed)")
    refused = AgentRunView("not_converged", requirements=REQ_FAILED, run_stages=QUICK_STAGES,
                           gates=(replace_gate(pipeline_gate),))
    assert checks_line(refused).endswith("simulated flight: not run (an earlier step failed)")


def replace_gate(gate: dict[str, object]) -> dict[str, object]:
    return {**gate, "stage": "sizing"}


def test_a_warned_gate_is_counted_apart_from_the_plain_passes(run_view: AgentRunView) -> None:
    warned = {"name": "as_built_agreement", "passed": True, "status": "pass", "warned": True}
    line = checks_line(replace(run_view, gates=(*PASSED_GATES, warned), run_stages=QUICK_STAGES))
    # Task 6g: the wing_capacity gate is one more check, counted 'not run' when no CAD ran; gust-flutter Task 11
    # the flutter gate one more (the SITL flight_gust gate is not counted here).
    assert line.startswith("Checks: 3 passed (1 with a warning) · 4 not run (quick check)")


def test_free_text_in_a_verdict_is_defanged() -> None:
    hostile = "see [x](http://evil.example)\n# heading"
    for status, kind in (("clarification", "needs_info"), ("error", "error")):
        v = verdict(AgentRunView(status, message=hostile))
        assert v.kind == kind and "[x]" not in v.sentence and "\n" not in v.sentence
        assert "\\[x\\]" in v.sentence


def test_a_legacy_failed_view_without_check_details_says_so(run_view: AgentRunView) -> None:
    v = verdict(replace(run_view, status="not_converged", gates=()))
    assert v.sentence == "❌ Does not pass every check (no check details recorded)" and v.bullets == ()


def test_the_service_records_which_stages_the_run_was_asked_to_do(monkeypatch: pytest.MonkeyPatch,
                                                                 tmp_path: Path) -> None:
    from src.ui import agent_service

    monkeypatch.setattr(agent_service, "run_agent", lambda *a, **k: {"fatal_error": "x"})
    args = {"outputs_root": tmp_path, "db_path": tmp_path / "c.db", "with_aero_cad": True, "with_sitl": False,
            "max_iterations": 1, "progress": lambda _: None}
    view = agent_service._run_agent(args, "", G1_ELECTRIC_FW, None, None, None, None)
    assert view.run_stages == {"aero_cad": True, "sitl": False}


def test_payload_row_says_where_the_payload_is(custom_view: AgentRunView, run_view: AgentRunView) -> None:
    pytest.importorskip("build123d")
    got = {r["Row"]: r for r in asked_got_rows(custom_view)}["Payload"]["Got"]
    assert "inside the pod, belly window" in got  # an untyped Custom payload rides inside, looking out a window
    assert "external chin turret" in {r["Row"]: r for r in asked_got_rows(run_view)}["Payload"]["Got"]  # the Raptor
    epp = AgentRunView("converged", run_id="e1", requirements=G1_EPP_HAND, sizing=size_aircraft(G1_EPP_HAND))
    assert "external chin turret" in {r["Row"]: r for r in asked_got_rows(epp)}["Payload"]["Got"]


def test_payload_row_states_the_pod_growth_and_none_without_a_bom(custom_view: AgentRunView) -> None:
    pytest.importorskip("build123d")
    got = {r["Row"]: r for r in asked_got_rows(custom_view)}["Payload"]["Got"]
    assert "pod ×" in got and "for it" in got
    no_bom = replace(custom_view, bom=None)
    assert "pod ×" not in {r["Row"]: r for r in asked_got_rows(no_bom)}["Payload"]["Got"]
