"""Plain sentences for every critic gate and failure kind (UI improvements, Task 3)."""
from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest

from src import pipeline
from src.agent import critic
from src.agent.critic import GROUP_UPPER_KG, FailureKind, GateName
from src.schemas.state import CADArtifacts, FCSArtifacts
from src.tools.sizing import layouts
from src.tools.sizing.reserve import RESERVE_MIN
from src.tools.sizing.topology import GROUP3_UPPER_KG
from src.ui.agent_service import AgentRunView
from src.ui.gate_text import (TECHNICAL_LABEL, failure_sentence, gate_sentence, run_failure_kind, sitl_sentence)
from tests.reference_designs import G1_ELECTRIC_FW, REQ_FAILED


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> pipeline.DesignRun:
    root = tmp_path_factory.mktemp("gate_text")
    return pipeline.run_design(G1_ELECTRIC_FW, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)


@pytest.fixture(scope="module")
def run_view(run: pipeline.DesignRun) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW, sizing=run.sizing, bom=run.bom)


def _cad(**update: object) -> CADArtifacts:
    fields = dict(oml_vsp3_path="a.vsp3", oml_step_path="b.step", assembly_step_path="c.step", x_cg_m=0.3,
                  static_margin=0.11, collision_count=0, as_built_mass_kg=5.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                  izz_kgm2=1.0, ixz_kgm2=0.0)
    return CADArtifacts(**{**fields, **update})


@pytest.fixture(scope="module")
def cad_view(run_view: AgentRunView) -> AgentRunView:
    return replace(run_view, cad=_cad())


@pytest.fixture(scope="module")
def refused_view() -> AgentRunView:
    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "sizing failed: spiral",
            "failure_kind": "mass_spiral"}
    return AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=(gate,))


def test_every_gate_name_and_failure_kind_has_a_sentence(run_view: AgentRunView) -> None:
    for name in get_args(GateName):
        for passed in (True, False):
            text = gate_sentence({"name": name, "passed": passed, "status": "pass" if passed else "fail",
                                  "detail": "raw"}, run_view)
            assert text and TECHNICAL_LABEL not in text, name
    for kind in get_args(FailureKind):
        assert failure_sentence(kind, run_view) and "raw" not in failure_sentence(kind, run_view)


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


def test_no_internal_ruling_ids_in_any_sentence(run_view: AgentRunView, refused_view: AgentRunView) -> None:
    import re
    texts = [failure_sentence(k, refused_view) for k in get_args(FailureKind)]
    assert not any(re.search(r"\b[KU]-\d+\b", t) for t in texts)


def test_sitl_sentences(run_view: AgentRunView) -> None:
    fcs = FCSArtifacts(param_path="a", sitl_report_path="b", passed=True, roll_overshoot=0.05, pitch_overshoot=0.05,
                       roll_settling_s=1.0, pitch_settling_s=1.0, max_transition_altitude_loss_m=0.3)
    assert "passed" in sitl_sentence(replace(run_view, fcs=fcs))
    assert "failed" in sitl_sentence(replace(run_view, fcs=fcs.model_copy(update={"passed": False})))
    assert "could not complete" in sitl_sentence(replace(run_view, status="converged_sitl_failed"))
    assert sitl_sentence(run_view) is None
