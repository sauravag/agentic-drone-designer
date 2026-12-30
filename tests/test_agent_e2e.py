"""Milestone 5 acceptance test (SRS 7): a full end-to-end run from a natural-language prompt through the
LangGraph agent - parse, size, COTS, OpenVSP/VSPAERO + Build123d CAD, critic loop, ArduPilot SITL and the
report - that is forced through at least one critic iteration by an initially tight constraint.

The tight constraint is the SRS's own: series-hybrid sizing carries a 10 % fuel reserve (Module A) while
the critic's reserve gate demands >= 15 % (gate 4). The mission is the SRS example at 2 h endurance
(`SRS_CLOSING_PROMPT` / `SRS_CLOSING_DRAFT`), a Group 2 hybrid, so the first critique must fail and the critic must
raise `reserve_fraction` before the design closes. The SRS's own 6 h mission has sized past the 24.95 kg Group 2 line
since later-queue Task 11 (26.54 kg on the real gensets of Task 13c), so it can no longer converge as Group 2.

Needs the Docker image (OpenVSP + arduplane):
    docker compose run --rm isr-forge pytest -q tests/test_agent_e2e.py
The LLM is a deterministic scripted stand-in unless ISR_FORGE_LIVE_LLM=1 and an LLM key is set, in which
case the configured provider/model (src/agent/providers.py) parses, critiques and writes the narrative.
"""

import os
from pathlib import Path
from typing import Any

import pytest

from src import pipeline
from src.agent.graph import run_agent
from src.agent.nodes import AgentContext
from tests.agent_fakes import SRS_CLOSING_DRAFT, SRS_CLOSING_PROMPT, ScriptedLLM

REQUIRED_ARTIFACTS: tuple[str, ...] = ("oml.step", "assembly.step", "bom.json", "ardupilot.param",
                                       "sitl_report.json", "design_report.md")


def _llm(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, str]:
    if os.environ.get("ISR_FORGE_LIVE_LLM") == "1":
        from src.agent import providers
        from tests.conftest import LIVE_LLM_ENV

        for name, value in LIVE_LLM_ENV.items():  # conftest hides the keys from every other test
            monkeypatch.setenv(name, value)
        return providers.make_llm(), f"live {providers.describe()}"
    return ScriptedLLM(draft=SRS_CLOSING_DRAFT), "scripted"


@pytest.mark.docker
def test_agent_designs_the_srs_example_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not (pipeline.aero_cad_available() and pipeline.sitl_available()):
        pytest.skip("needs OpenVSP and arduplane (run in the Docker image)")
    llm, kind = _llm(monkeypatch)
    ctx = AgentContext(llm=llm, outputs_root=tmp_path / "outputs", db_path=tmp_path / "catalog.db",
                       with_aero_cad=True, with_sitl=True)
    state = run_agent(ctx, SRS_CLOSING_PROMPT)

    assert state.get("fatal_error") is None and state.get("clarification_needed") is None, kind
    assert state["converged"], (kind, state["critic_log"])
    assert state["iteration_count"] >= 1, "the reserve gate must force at least one critic loop"
    assert "reserve" in state["critic_log"][0]["failed"]
    assert state["sizing_overrides"].get("reserve_fraction", 0.0) >= 0.15
    out = Path(state["out_dir"])
    assert out.parent == tmp_path / "outputs"
    for name in REQUIRED_ARTIFACTS:
        assert (out / name).is_file() and (out / name).stat().st_size > 0, name
    req = state["requirements"]
    assert req.group_constraint == 2 and req.payload_mass_kg == pytest.approx(3.5)
    assert req.endurance_hours == pytest.approx(1.0) and req.combat_radius_km == pytest.approx(80.0)  # the 1 h draft (Task 17a)
    assert state["sizing_results"].dod_group == 2 and state["fcs_artifacts"].passed
    report = (out / "design_report.md").read_text()
    for heading in ("## Executive summary", "## Bill of materials", "## Aerodynamics and stability",
                    "## Flight control and SITL robustness check", "status **CONVERGED**"):
        assert heading in report, heading
