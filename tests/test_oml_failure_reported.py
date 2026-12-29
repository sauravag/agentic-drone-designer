"""A wing station OpenVSP gave no solid model for is said out loud: in the static-margin gate it may have failed, in the
critic's log and in the run warnings, for every critic pass. Found in the boom audit (2026-12-23): most stations of the
hand-launched G1 had no solid, the critic grew the tail to repair the static margin, and the run reported 5.29 kg
instead of 4.42 kg without a word about the missing models."""

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src import pipeline
from src.agent import critic, nodes, report
from src.agent.graph import run_agent
from src.schemas.state import CADArtifacts, DesignState
from tests.agent_fakes import ScriptedLLM, agent_context, seeded_catalog
from tests.as_built_fixtures import cad
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW
from tests.test_flight_control import load_design

MISSING: tuple[float, ...] = (0.35, 0.4)
TOLD: str = "OpenVSP gave no solid model at wing station(s) 0.350, 0.400"
LOW_MARGIN, TARGET_MARGIN = 0.05, 0.11


def _cad(static_margin: float, missing: tuple[float, ...] = MISSING) -> CADArtifacts:
    sizing, _ = matched_g1()
    return cad(sizing.mtow_kg, static_margin=static_margin, stations_without_oml=missing)


def _margin_detail(built: CADArtifacts) -> str:
    sizing, bom = matched_g1()
    gates = critic.evaluate_gates(G1_ELECTRIC_FW, sizing, bom, load_design("g1")[3], built)
    return next(g for g in gates if g.name == "static_margin").detail


def test_a_failed_margin_gate_names_the_stations_without_a_solid() -> None:
    assert TOLD in _margin_detail(_cad(LOW_MARGIN))


def test_a_margin_gate_judged_on_every_station_says_nothing() -> None:
    assert "OpenVSP" not in _margin_detail(_cad(LOW_MARGIN, missing=()))


def test_the_pipeline_warns_of_the_stations_without_a_solid() -> None:
    sizing, _ = matched_g1()
    assert any(TOLD in w for w in pipeline.design_warnings(sizing, None, _cad(TARGET_MARGIN)))
    assert not any("OpenVSP gave" in w for w in pipeline.design_warnings(sizing, None, _cad(TARGET_MARGIN, ())))


@pytest.fixture
def one_bad_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """An agent whose first aero/CAD pass misses its margin with stations unjudged, and whose second is clean."""
    aero = load_design("g1")[3]
    passes = iter((_cad(LOW_MARGIN), *[_cad(TARGET_MARGIN, ())] * 20))
    real = critic.evaluate_gates

    def build_aero_cad(state: DesignState, ctx: Any) -> dict[str, Any]:
        return {"aero_stability": aero, "cad_artifacts": next(passes)}

    def margin_only(*args: Any, **kwargs: Any) -> list[critic.GateResult]:
        return [g for g in real(*args, **kwargs) if g.name == "static_margin"]

    monkeypatch.setattr(nodes, "build_aero_cad", build_aero_cad)
    monkeypatch.setattr(critic, "evaluate_gates", margin_only)


def test_a_missing_solid_in_an_earlier_pass_still_reaches_the_run_warnings(tmp_path: Path,
                                                                          one_bad_pass: None) -> None:
    db = seeded_catalog(tmp_path)
    state = run_agent(agent_context(tmp_path, db, ScriptedLLM()), requirements=G1_ELECTRIC_FW)
    assert state["converged"] and state["iteration_count"] == 1
    assert state["critic_log"][0]["stations_without_oml"] == list(MISSING)
    assert "stations_without_oml" not in state["critic_log"][1]
    told = [w for w in nodes.run_warnings(state) if TOLD in w]
    assert len(told) == 1 and "critic pass 0" in told[0]


# ------------------------------------------------- a model the CAD kernel had to finish is on record, too ---
def test_the_cad_record_names_the_booms_the_kernel_fused_on(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from src.tools.aero_cad import build

    analysed = (None, tmp_path / "oml.vsp3", tmp_path / "oml.step", "lift booms")
    stub = SimpleNamespace(analyse_layout=lambda *_args: analysed)
    monkeypatch.setitem(sys.modules, "src.tools.aero_cad.openvsp_builder", stub)
    monkeypatch.setattr("src.tools.aero_cad.openvsp_builder", stub, raising=False)
    monkeypatch.setattr(build, "export_artifacts", lambda *_args: cad(4.0))
    layout = SimpleNamespace(wing_station=0.4)  # Task 13m: the record keeps the station and the CG height
    packing = SimpleNamespace(mass=SimpleNamespace(cg_m=(0.3, 0.0, 0.01)))
    monkeypatch.setattr(build, "balance_design", lambda _s, _b, analyse, settings: build.BalancedDesign(
        layout=layout, analysis=analyse(None), packing=packing, iterations=1,  # type: ignore[arg-type]
        total_iterations=1))
    monkeypatch.setattr(build, "avl_after_cad", lambda *_args: None)  # AVL is not in question here
    monkeypatch.setattr(build, "vlm_after_cad", lambda *_args: None)  # nor its VLM fallback
    monkeypatch.setattr(build, "payload", lambda *_args, **_named: None)  # the camera's opening is not in question here
    monkeypatch.setattr(build, "camera_open_m2", lambda *_args: 0.0)
    sizing = SimpleNamespace(launch_method="runway")
    _, record = build.build_aero_cad(sizing, None, 500.0, tmp_path)  # type: ignore[arg-type]
    assert record.oml_fused_booms == "lift booms"


def test_the_report_names_the_booms_the_kernel_fused_on(tmp_path: Path) -> None:
    sizing, bom = matched_g1()

    def text(**update: Any) -> str:
        inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing, bom=bom,
                                     aero=None, cad=cad(sizing.mtow_kg, **update), fcs=None, converged=True,
                                     iterations=1)
        return report.render(inputs, report.fallback_narrative(inputs, "no LLM"))

    assert "OpenVSP could not trim the lift booms" in text(oml_fused_booms="lift booms")
    assert "OpenVSP could not trim" not in text()
