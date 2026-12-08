"""Plain sentences for every critic gate and failure kind (UI improvements, Task 3)."""
import re
from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest

from src import pipeline
from src.agent import critic
from src.tools.aero_cad.stability import LD_DEVIATION_TOLERANCE
from src.agent.critic import GROUP_UPPER_KG, FailureKind, GateName
from src.schemas.state import CADArtifacts, FCSArtifacts
from src.tools.as_built.agreement import AGREEMENT_TOLERANCE
from src.tools.sizing import layouts
from src.tools.sizing.reserve import RESERVE_MIN
from src.tools.sizing.topology import GROUP3_UPPER_KG
from src.ui.agent_service import AgentRunView
from src.units import PERCENT
from src.ui.gate_text import (TECHNICAL_LABEL, failure_sentence, gate_sentence, run_failure_kind, sitl_sentence)
from tests.gate_fixtures import cad_artifacts
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> pipeline.DesignRun:
    root = tmp_path_factory.mktemp("gate_text")
    return pipeline.run_design(G1_ELECTRIC_FW, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)


@pytest.fixture(scope="module")
def run_view(run: pipeline.DesignRun) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW, sizing=run.sizing, bom=run.bom)


_cad = cad_artifacts


@pytest.fixture(scope="module")
def cad_view(run_view: AgentRunView) -> AgentRunView:
    return replace(run_view, cad=_cad())


@pytest.fixture(scope="module")
def refused_view() -> AgentRunView:
    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "sizing failed: spiral",
            "failure_kind": "mass_spiral"}
    return AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=(gate,))


DETAIL_MARKER = "zz-raw-detail-marker"


def test_every_gate_name_and_failure_kind_has_a_sentence(run_view: AgentRunView) -> None:
    for name in get_args(GateName):
        for passed in (True, False):
            text = gate_sentence({"name": name, "passed": passed, "status": "pass" if passed else "fail",
                                  "detail": DETAIL_MARKER}, run_view)
            assert text and TECHNICAL_LABEL not in text and DETAIL_MARKER not in text, name
    for kind in get_args(FailureKind):
        text = failure_sentence(kind, run_view)
        gate = {"name": "pipeline", "passed": False, "detail": DETAIL_MARKER, "failure_kind": kind}
        assert text and DETAIL_MARKER not in text and gate_sentence(gate, run_view) == text


def test_an_unknown_gate_falls_back_to_its_detail_labelled_technical(run_view: AgentRunView) -> None:
    assert gate_sentence({"name": "new_gate", "passed": False, "detail": "SM 0.01"}, run_view) == "SM 0.01 (technical)"


def test_static_margin_sentence_uses_the_cad_and_the_layout_band(cad_view: AgentRunView) -> None:
    band = layouts.static_margin_band(cad_view.sizing.airframe_layout)
    text = gate_sentence({"name": "static_margin", "passed": True, "status": "pass", "detail": ""}, cad_view)
    assert f"{cad_view.cad.static_margin:.0%}" in text and f"{band.minimum}" in text


def test_static_margin_without_cad_says_not_run(run_view: AgentRunView) -> None:
    text = gate_sentence({"name": "static_margin", "passed": True, "status": "pass", "detail": ""}, run_view)
    assert "not run (quick check)" in text


def test_group_sentence_without_cad_says_fit_not_checked(run_view: AgentRunView) -> None:
    text = gate_sentence({"name": "collisions_and_group", "passed": True, "status": "pass", "detail": ""}, run_view)
    assert "fit not checked (quick check)" in text and f"{GROUP_UPPER_KG[1]}" in text


def test_group_sentence_with_cad_names_clashes_and_prop_strike(run_view: AgentRunView) -> None:
    view = replace(run_view, cad=_cad(collision_count=2, prop_strike="propeller strikes the tail"))
    text = gate_sentence({"name": "collisions_and_group", "passed": False, "status": "fail", "detail": ""}, view)
    assert "2 part clash" in text and "prop strike" in text


def test_group_sentence_with_cad_over_the_limit_names_both_masses(run_view: AgentRunView) -> None:
    view = replace(run_view, cad=_cad(as_built_mass_kg=GROUP_UPPER_KG[1] + 1.0))
    text = gate_sentence({"name": "collisions_and_group", "passed": False, "status": "fail", "detail": ""}, view)
    assert "Too heavy for Group 1" in text and f"{GROUP_UPPER_KG[1]}" in text


def test_reserve_sentence_names_battery_or_fuel_and_the_minimum(run_view: AgentRunView) -> None:
    text = gate_sentence({"name": "reserve", "passed": True, "status": "pass", "detail": ""}, run_view)
    assert "battery" in text and f"{RESERVE_MIN:.0%}" in text


def test_ld_low_sentences_follow_the_driver(cad_view: AgentRunView) -> None:
    induced = gate_sentence({"name": "lift_to_drag", "passed": False, "side": "low", "driver": "induced"}, cad_view)
    parasite = gate_sentence({"name": "lift_to_drag", "passed": False, "side": "low", "driver": "parasite"}, cad_view)
    assert "longer, slimmer wing" in induced and "no wing change fixes it" in parasite


def test_agreement_not_gated_and_warned_read_differently(cad_view: AgentRunView) -> None:
    base = {"name": "as_built_agreement", "passed": True}
    assert "not applicable" in gate_sentence({**base, "status": "not gated", "gated": False}, cad_view)
    assert "warning, not a failure" in gate_sentence({**base, "status": "pass", "warned": True}, cad_view)


def test_pipeline_gate_sentences_follow_the_failure_kind(refused_view: AgentRunView) -> None:
    gate = {"name": "pipeline", "passed": False, "detail": "x", "failure_kind": "no_propulsion_match",
            "stage": "propulsion_match"}
    assert gate_sentence(gate, refused_view) == failure_sentence("no_propulsion_match", refused_view)


@pytest.mark.parametrize("stage", ["sizing", "propulsion_match", "cots", "aero_cad"])
def test_the_pipeline_gate_sentence_is_chosen_by_its_stage_not_its_detail(stage: str,
                                                                          refused_view: AgentRunView) -> None:
    gate = critic.gates_as_dicts([critic.pipeline_gate(stage, "boom", "other")])[0]
    gate = {**gate, "detail": "aero_cad failed: misleading" if stage != "aero_cad" else "nothing useful"}
    text = gate_sentence(gate, refused_view)
    assert (text == "The 3D model could not be built or balanced.") == (stage == "aero_cad")


def test_failure_sentences_use_the_requirements_and_source_limits(refused_view: AgentRunView) -> None:
    assert failure_sentence("mass_spiral", refused_view).startswith("ISR-Forge found no battery-electric")
    assert f"{GROUP3_UPPER_KG:g}" in failure_sentence("beyond_group3", refused_view)


def test_failure_sentence_without_requirements_never_raises() -> None:
    view = AgentRunView("not_converged")
    assert failure_sentence("mass_spiral", view) and failure_sentence("unheard_of", view) == "Sizing did not close."


def test_run_failure_kind_reads_the_pipeline_gate_or_other(refused_view: AgentRunView) -> None:
    assert run_failure_kind(refused_view) == "mass_spiral"
    assert run_failure_kind(replace(refused_view, gates=())) == "other"


RULING_ID = re.compile(r"\b(?:K|U|R|B|M|FR|PF)-?\d+\b")


def test_no_internal_ruling_ids_in_any_sentence(cad_view: AgentRunView, refused_view: AgentRunView) -> None:
    gates = [{"name": name, "passed": passed, "status": "pass" if passed else "fail", "side": side, "driver": driver,
              "warned": warned, "limit_failures": ("stall",), "detail": "raw"}
             for name in get_args(GateName) for passed in (True, False) for side in ("", "low", "high")
             for driver in ("", "induced", "parasite") for warned in (True, False)]
    texts = [gate_sentence(g, v) for g in gates for v in (cad_view, refused_view)]
    texts += [failure_sentence(k, refused_view) for k in get_args(FailureKind)]
    assert texts and not [t for t in texts if RULING_ID.search(t)]


def test_an_unknown_gate_without_a_detail_never_reads_none(run_view: AgentRunView) -> None:
    for detail in (None, ""):
        text = gate_sentence({"name": "new_gate", "passed": False, "detail": detail}, run_view)
        assert text == "(no detail) (technical)"


def test_static_margin_failure_with_cad_names_the_band(run_view: AgentRunView) -> None:
    view = replace(run_view, cad=_cad(static_margin=0.95))
    band = layouts.static_margin_band(view.sizing.airframe_layout)
    text = gate_sentence({"name": "static_margin", "passed": False, "status": "fail"}, view)
    assert text.startswith("Not stable in pitch") and "95%" in text and f"{band.minimum}" in text


def test_lift_to_drag_pass_and_high_sides_name_the_agreement_band(cad_view: AgentRunView) -> None:
    band = f"±{LD_DEVIATION_TOLERANCE:.0%}"
    assert band in gate_sentence({"name": "lift_to_drag", "passed": True}, cad_view)
    high = gate_sentence({"name": "lift_to_drag", "passed": False, "side": "high"}, cad_view)
    assert "less drag" in high and band in high


def test_group_sentence_with_cad_passes_without_the_quick_check_caveat(cad_view: AgentRunView) -> None:
    text = gate_sentence({"name": "collisions_and_group", "passed": True}, cad_view)
    assert text.startswith("Parts fit without clashes") and "quick check" not in text


def test_group_sentence_over_the_limit_without_cad_names_the_sized_mass(run_view: AgentRunView) -> None:
    text = gate_sentence({"name": "collisions_and_group", "passed": False}, run_view)
    assert text.startswith("Too heavy for Group 1: sized") and f"{run_view.sizing.mtow_kg:.2f}" in text


def test_group_follows_the_requirements_constraint_when_set(cad_view: AgentRunView) -> None:
    req = G1_ELECTRIC_FW.model_copy(update={"group_constraint": 2})
    text = gate_sentence({"name": "collisions_and_group", "passed": True}, replace(cad_view, requirements=req))
    assert "Group 2" in text and f"{GROUP_UPPER_KG[2]}" in text


def test_reserve_failure_names_the_shortfall_and_the_minimum(run_view: AgentRunView) -> None:
    text = gate_sentence({"name": "reserve", "passed": False}, run_view)
    assert text.startswith("Not enough battery left at landing") and f"{RESERVE_MIN:.0%}" in text


def test_a_hybrid_reserve_sentence_says_fuel(run_view: AgentRunView) -> None:
    hybrid = replace(run_view, sizing=run_view.sizing.model_copy(update={"propulsion_type": "series_hybrid"}))
    assert "fuel" in gate_sentence({"name": "reserve", "passed": True}, hybrid)


TOLERANCE_TEXT = f"±{AGREEMENT_TOLERANCE * PERCENT:g} %"


def test_as_built_tolerance_failure_names_the_tolerance_from_its_constant(cad_view: AgentRunView) -> None:
    text = gate_sentence({"name": "as_built_agreement", "passed": False, "status": "fail", "gated": True,
                          "limit_failures": ()}, cad_view)
    assert text == f"The sized and built weights disagree beyond the {TOLERANCE_TEXT} tolerance."


def test_as_built_limit_failure_names_the_limit(cad_view: AgentRunView) -> None:
    gate = {"name": "as_built_agreement", "passed": False, "status": "fail", "gated": True,
            "limits_checked": True, "limit_failures": ("stall speed 14.1 m/s over the 13 m/s cap",)}
    text = gate_sentence(gate, cad_view)
    assert text == "As built, the kit breaks a mission limit: stall speed 14.1 m/s over the 13 m/s cap."
    assert "tolerance" not in text


def test_as_built_unchecked_limits_are_not_called_a_breach(cad_view: AgentRunView) -> None:
    gate = {"name": "as_built_agreement", "passed": False, "gated": True, "limits_checked": False,
            "limit_failures": ("limits not checked: parts list",)}
    text = gate_sentence(gate, cad_view)
    assert "breaks" not in text and "parts list" in text


def test_as_built_unchecked_limits_read_the_structured_flag_not_the_text(cad_view: AgentRunView) -> None:
    gate = {"name": "as_built_agreement", "passed": False, "gated": True, "limits_checked": False,
            "limit_failures": ("no parts list",)}
    assert gate_sentence(gate, cad_view).startswith("As built, the kit could not be cleared")
    checked = gate | {"limits_checked": True, "limit_failures": ("limits not checked: looks like a prefix",)}
    assert gate_sentence(checked, cad_view).startswith("As built, the kit breaks a mission limit")


def test_sitl_sentences(run_view: AgentRunView) -> None:
    fcs = FCSArtifacts(param_path="a", sitl_report_path="b", passed=True, roll_overshoot=0.05, pitch_overshoot=0.05,
                       roll_settling_s=1.0, pitch_settling_s=1.0, max_transition_altitude_loss_m=0.3)
    assert "passed" in sitl_sentence(replace(run_view, fcs=fcs))
    assert "failed" in sitl_sentence(replace(run_view, fcs=fcs.model_copy(update={"passed": False})))
    assert "could not complete" in sitl_sentence(replace(run_view, status="converged_sitl_failed"))
    assert sitl_sentence(run_view) is None


def test_an_older_gate_without_the_flag_reads_neutrally_never_as_a_breach(cad_view: AgentRunView) -> None:
    gate = {"name": "as_built_agreement", "passed": False, "gated": True,
            "limit_failures": ("limits not checked: parts list",)}
    text = gate_sentence(gate, cad_view)
    assert text == "The kit fails the as-built check (see Technical detail)." and "breaks" not in text
