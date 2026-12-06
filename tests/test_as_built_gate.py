"""Plan Task 16: the sized vs as-built agreement gate and the report's as-built section (kit-fix spec 5.2, 5.5,
5.6; rulings K-54, K-57, K-60)."""

import re
from dataclasses import replace
from pathlib import Path
from typing import Optional

import pytest

from src.agent import critic, nodes, report
from src.schemas.components import SelectedBOM
from src.schemas.fabrication import UNCHECKED_KIT_LOAD_CASES_TEXT
from src.schemas.state import NO_KIT_PREFIX, AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.as_built.agreement import AGREEMENT_TOLERANCE
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE, CYCLE_SKIP_FLAG, KIT_SOURCE, MODEL_ESTIMATE
from src.tools.database.matcher import MTOW_TOLERANCE
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW

KIT_POD_M: tuple[float, float] = (0.1638, 0.8928)
CAD_POD_M: tuple[float, float] = (0.1650, 0.8950)


def _sizing(mtow: float, source: Optional[str], **update: object) -> SizingOutput:
    """matched G1 with the closure's fields set (a copy: the mass closure is not re-validated)."""
    fields: dict[str, object] = {"mtow_kg": mtow, "structure_source": source, "built_mass_passes": 3}
    if source in (KIT_SOURCE, CYCLE_RESOLVED_KIT_SOURCE):
        fields |= {"built_pod_diameter_m": KIT_POD_M[0], "built_pod_length_m": KIT_POD_M[1],
                   "kit_pod_anchor_m": 0.1371}
    return matched_g1()[0].model_copy(update=fields | update)


def kit_sizing(mtow: float) -> SizingOutput:
    return _sizing(mtow, KIT_SOURCE)


def nokit_sizing(mtow: float) -> SizingOutput:
    return _sizing(mtow, MODEL_ESTIMATE)


def cad(as_built: float, **update: object) -> CADArtifacts:
    fields: dict[str, object] = {"oml_vsp3_path": "a.vsp3", "oml_step_path": "b.step",
                                 "assembly_step_path": "c.step", "x_cg_m": 0.3, "static_margin": 0.11,
                                 "collision_count": 0, "as_built_mass_kg": as_built, "ixx_kgm2": 1.0,
                                 "iyy_kgm2": 1.0, "izz_kgm2": 1.0, "ixz_kgm2": 0.0}
    return CADArtifacts(**(fields | update))


def agreement_gate(sizing: SizingOutput, built: CADArtifacts) -> critic.GateResult:
    """The gate on matched G1's requirements and parts list (the limits K-70 re-checks)."""
    return critic.agreement_gate(sizing, built, G1_ELECTRIC_FW, matched_g1()[1])


# ------------------------------------------------------------------------------------------- the gate ---
def test_kit_design_outside_tolerance_fails_gate() -> None:
    gate = agreement_gate(kit_sizing(mtow=10.0), cad(as_built=10.4))
    assert not gate.passed and "3 %" in gate.detail
    assert gate.name == "as_built_agreement"
    assert "+4.0 %" in gate.detail and "10.000 kg" in gate.detail and "10.400 kg" in gate.detail


def test_kit_design_inside_tolerance_passes_gate() -> None:
    gate = agreement_gate(kit_sizing(mtow=10.0), cad(as_built=9.75))
    assert gate.passed and "-2.5 %" in gate.detail


def test_the_gate_reuses_the_mtow_tolerance() -> None:
    assert AGREEMENT_TOLERANCE == MTOW_TOLERANCE
    assert f"{MTOW_TOLERANCE * 100:g} %" in agreement_gate(kit_sizing(mtow=10.0), cad(as_built=10.0)).detail


def test_no_kit_design_reports_model_estimate() -> None:
    gate = agreement_gate(nokit_sizing(mtow=10.0), cad(as_built=11.0))
    assert gate.passed and "structure: model estimate" in gate.detail
    # review M3: not gated is its own status, not a pass (`passed` stays True so convergence is unaffected)
    assert not gate.gated and critic.gates_as_dicts([gate])[0]["status"] == "not gated"


def test_gate_statuses_are_pass_fail_and_not_gated() -> None:
    gates = [agreement_gate(kit_sizing(10.0), cad(10.0)), agreement_gate(kit_sizing(10.0), cad(10.4)),
             agreement_gate(nokit_sizing(10.0), cad(11.0))]
    assert [g["status"] for g in critic.gates_as_dicts(gates)] == ["pass", "fail", "not gated"]


def test_the_report_and_ui_gate_rows_show_the_status(tmp_path: Path) -> None:
    from src.ui import presenters

    dicts = critic.gates_as_dicts([agreement_gate(nokit_sizing(10.0), cad(11.0))])
    assert presenters.gate_rows(dicts) == [{"Gate": "as_built_agreement", "Status": "not gated",
                                            "Detail": dicts[0]["detail"]}]
    # a gate dict saved before the status existed reads its status from `passed`
    assert presenters.gate_rows([{"name": "reserve", "passed": False, "detail": "d"}])[0]["Status"] == "fail"
    inputs = report.ReportInputs(run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=None, bom=None,
                                 aero=None, cad=None, fcs=None, converged=True, iterations=0, final_gates=dicts)
    assert "| as_built_agreement | not gated |" in render_report(inputs)


def test_a_record_sized_before_the_closure_is_a_model_estimate() -> None:
    gate = agreement_gate(_sizing(10.0, None), cad(as_built=12.0))
    assert gate.passed and "structure: model estimate" in gate.detail


def test_a_cycle_resolved_kit_outside_tolerance_is_a_warning_not_a_failure() -> None:
    # K-57/K-64: g1 at the balanced-station CAD (Task 15 Docker): sized 4.278 kg, as built 4.144 kg, -3.1 % in total
    # (this stub CAD has no ledger, so the totals are compared; with g1's real CAD ledger the gear-excluded gap is
    # -3.3 %, K-66, kit-fix re-baseline notes "Step 3"); the gap is flagged but does not block convergence
    gate = agreement_gate(_sizing(4.278, CYCLE_RESOLVED_KIT_SOURCE), cad(as_built=4.144))
    assert gate.passed
    assert "sized and built disagree by -3.1 %" in gate.detail and "kit cycle" in gate.detail
    assert "WARNING (not blocking)" in gate.detail
    assert not re.search(r"\bK-?\d+\b", gate.detail)  # final review M3: no internal ruling IDs in user-facing text
    assert gate.detail.count("-3.1 %") == 1  # review M2: the gap is quoted once


def test_only_the_cycle_resolved_disagreement_is_a_design_warning() -> None:
    from src import pipeline

    cycle = pipeline.design_warnings(_sizing(4.278, CYCLE_RESOLVED_KIT_SOURCE), None, cad(as_built=4.144))
    assert any("sized and built disagree by -3.1 %" in w for w in cycle)
    plain = pipeline.design_warnings(kit_sizing(10.0), None, cad(as_built=10.1))  # kit within tolerance
    assert not any("disagree" in w for w in plain)
    nokit = pipeline.design_warnings(nokit_sizing(10.0), None, cad(as_built=10.6))
    assert not any("disagree" in w for w in nokit)


def test_the_generic_total_band_line_is_for_designs_without_a_kit_only() -> None:
    # review I2: a kit-built design's agreement is the gate's (gear excluded, K-66); the old total-vs-total line could
    # repeat a K-64 warning with other figures or contradict a passing gate
    from src import pipeline

    def band(warnings: tuple[str, ...]) -> list[str]:
        return [w for w in warnings if "convergence band" in w]

    cycle = pipeline.design_warnings(_sizing(4.278, CYCLE_RESOLVED_KIT_SOURCE), None, cad(as_built=4.144))
    assert band(cycle) == [] and len([w for w in cycle if "disagree" in w]) == 1
    passing = pipeline.design_warnings(_geared(10.0, 0.5), None,
                                       cad(as_built=10.35, as_built_ledger={"landing_gear": 0.9, "wing": 1.0}))
    assert band(passing) == [] and not any("disagree" in w for w in passing)
    assert len(band(pipeline.design_warnings(nokit_sizing(10.0), None, cad(as_built=10.6)))) == 1


def test_a_cycle_resolved_kit_inside_tolerance_passes_and_still_says_so() -> None:
    gate = agreement_gate(_sizing(10.0, CYCLE_RESOLVED_KIT_SOURCE), cad(as_built=10.1))
    assert gate.passed and "cycle-resolved" in gate.detail


def test_a_kit_design_whose_cad_built_no_kit_is_not_gated_and_says_so() -> None:
    """Final review M5: the CAD's shell-model mass is no measure of a kit that was not delivered; the gate is "not
    gated" and both the gate and a design warning say the MTOW was sized on that kit."""
    from src import pipeline

    shell = cad(as_built=10.6, kit_warning=f"{NO_KIT_PREFIX}plate bolt e/d")
    gate = agreement_gate(kit_sizing(mtow=10.0), shell)
    assert gate.passed and not gate.gated and critic.gates_as_dicts([gate])[0]["status"] == "not gated"
    assert "plate bolt e/d" in gate.detail and "sized on a kit that is not delivered" in gate.detail
    warnings = pipeline.design_warnings(kit_sizing(mtow=10.0), None, shell, req=G1_ELECTRIC_FW, bom=matched_g1()[1])
    assert any(w.startswith("As-built agreement:") and "not delivered" in w for w in warnings)


def test_evaluate_gates_includes_the_agreement_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = matched_g1()
    monkeypatch.setattr(critic, "_ld_gate", lambda s, a: critic.GateResult("lift_to_drag", True, "stub"))
    gates = critic.evaluate_gates(G1_ELECTRIC_FW, sizing.model_copy(update={"structure_source": KIT_SOURCE}), bom,
                                  _aero(), cad(as_built=sizing.mtow_kg * 1.1))
    gate = next(g for g in gates if g.name == "as_built_agreement")
    assert not gate.passed
    # no sizing knob closes a sized vs built gap: the rule table has no fix for it
    assert "as_built_agreement" in critic.unfixable(gates, cad(as_built=1.0), None, band=None,
                                                    sm_knob=critic.TAILED_SM_KNOB)


def _aero() -> AeroStabilityOutput:
    return AeroStabilityOutput.model_construct()


# ------------------------------------------------------------------------------------- the report ---
def _inputs(tmp_path: Path, sizing: SizingOutput, cad_: Optional[CADArtifacts],
            bom: Optional[SelectedBOM] = None, notes: tuple[str, ...] = ()) -> report.ReportInputs:
    return report.ReportInputs(run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing,
                               bom=matched_g1()[1] if bom is None else bom, aero=None, cad=cad_, fcs=None,
                               converged=True, iterations=1, closure_notes=notes)


def render_report(inputs: report.ReportInputs) -> str:
    return report.render(inputs, report.fallback_narrative(inputs, "no LLM"))


def _section(text: str) -> str:
    return text.split(f"## {report.SECTION_AS_BUILT}", 1)[1].split("\n## ", 1)[0]


def test_report_lists_pods_pack_reserve_and_margins(tmp_path: Path) -> None:
    closed_inputs = _inputs(tmp_path, kit_sizing(4.278), cad(4.144, built_pod_m=CAD_POD_M))
    text = render_report(closed_inputs)
    for needle in ("sized pod", "built pod", "installed reserve", "24.95 kg", "30 kg"):
        assert needle in text


def test_the_as_built_section_gives_the_figures(tmp_path: Path) -> None:
    sizing, bom = kit_sizing(4.278), matched_g1()[1]
    section = _section(render_report(_inputs(tmp_path, sizing, cad(4.144, built_pod_m=CAD_POD_M, cad_reruns=0))))
    assert f"sized pod (D × L): {sizing.fuselage_diameter_m * 1e3:.1f} × {sizing.fuselage_length_m * 1e3:.1f} mm" \
        in section
    assert "163.8 × 892.8 mm (sizing closure)" in section and "165.0 × 895.0 mm (CAD)" in section
    assert f"passes: pack {sizing.pack_passes}, built 3, CAD re-run 0" in section
    assert f"pack {sizing.battery_pack_name}" in section and str(sizing.battery_cell_name) in section
    assert f"installed reserve {critic.installed_reserve(sizing, bom):.0%}" in section
    assert "structure: kit\n" in section
    assert "+20.672 kg to the Group 2 line (24.95 kg" in section and "+25.722 kg to the 30 kg line" in section


def test_the_tail_gust_note_is_taken_from_its_basis() -> None:
    # review M4: the note quotes the basis's own sentences, so it cannot drift from it
    from src.tools.fabrication.load_case_basis import GUST_METHOD_BASIS

    body = report.TAIL_GUST_SCOPE_NOTE.removeprefix("Tail gust: ")
    assert body != report.TAIL_GUST_SCOPE_NOTE
    for sentence in body.split(". "):
        assert sentence.rstrip(".") in GUST_METHOD_BASIS
    assert "Out of scope by a scope decision" in body and "does not carry" in body and "K6" not in body


def test_the_section_states_the_unchecked_load_cases_and_tail_gust_scope(tmp_path: Path) -> None:
    section = _section(render_report(_inputs(tmp_path, kit_sizing(4.278), cad(4.144))))
    assert UNCHECKED_KIT_LOAD_CASES_TEXT in section
    assert report.TAIL_GUST_SCOPE_NOTE in section
    assert report.FATIGUE_NOT_MODELLED_NOTE not in section  # no lift booms on a fixed wing


def test_a_quadplane_kit_states_fatigue_not_modelled(tmp_path: Path) -> None:
    sizing = _sizing(12.0, KIT_SOURCE, airframe_topology="quadplane_vtol")
    assert report.FATIGUE_NOT_MODELLED_NOTE in _section(render_report(_inputs(tmp_path, sizing, cad(12.1))))


def test_a_cycle_resolved_design_lists_its_cycle_note_and_the_skipped_rerun(tmp_path: Path) -> None:
    note = "kit/no-kit cycle resolved to the kit: its kit builds at the sized 4.278 kg"
    sizing = _sizing(4.278, CYCLE_RESOLVED_KIT_SOURCE)
    section = _section(render_report(_inputs(tmp_path, sizing, cad(4.144, cad_rerun_flag=CYCLE_SKIP_FLAG),
                                             notes=(note,))))
    assert note in section and CYCLE_SKIP_FLAG in section
    assert "structure: kit (cycle-resolved; model breakdown)" in section
    assert "sized and built disagree by -3.1 %" in section


def test_a_rerun_count_is_read_with_its_flag(tmp_path: Path) -> None:
    flag = "re-run lost the kit — first CAD kept (WM-R bolt e/d)"
    section = _section(render_report(_inputs(tmp_path, kit_sizing(4.278),
                                             cad(4.144, cad_reruns=1, cad_rerun_flag=flag))))
    assert f"CAD re-run 1 (not kept: {flag})" in section


def test_a_no_kit_design_reports_the_model_estimate_and_no_built_pod(tmp_path: Path) -> None:
    section = _section(render_report(_inputs(tmp_path, nokit_sizing(25.107), cad(25.5))))
    assert "structure: model estimate" in section and "built pod: none (no kit)" in section
    assert "-0.157 kg to the Group 2 line" in section
    assert UNCHECKED_KIT_LOAD_CASES_TEXT not in section and "cycle and re-run notes: none" in section


def test_a_design_without_cad_says_the_cad_did_not_run(tmp_path: Path) -> None:
    section = _section(render_report(_inputs(tmp_path, kit_sizing(4.278), None)))
    assert "CAD re-run not run" in section and "agreement: not checked (no CAD)" in section


def test_a_record_sized_before_the_closure_has_no_as_built_section(tmp_path: Path) -> None:
    text = render_report(_inputs(tmp_path, _sizing(4.278, None), cad(4.144)))
    assert f"## {report.SECTION_AS_BUILT}" not in text


def test_the_agent_report_carries_the_closure_notes(tmp_path: Path) -> None:
    state = {"requirements": G1_ELECTRIC_FW, "run_id": "r1", "out_dir": str(tmp_path),
             "closure_notes": ["kit/no-kit cycle resolved to the kit"]}
    assert tuple(nodes._report_inputs(state).closure_notes) == ("kit/no-kit cycle resolved to the kit",)


# ------------------------------------------------------------------------ the agent: K-64 end to end ---
# g1's balanced-station gap (Task 15 Docker, K-57): as built 4.144 kg on a sized 4.278 kg
G1_CAD_RATIO: float = 4.144 / 4.278


def test_an_agent_run_of_g1_converges_with_the_agreement_warning(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    from src import pipeline
    from src.agent.graph import run_agent
    from tests.agent_fakes import ScriptedLLM, agent_context, seeded_catalog
    from tests.test_flight_control import load_design

    _, _, _, saved_aero, saved_cad = load_design("g1")

    def fake_aero_cad(sizing: SizingOutput, *args: object,
                      **kwargs: object) -> tuple[AeroStabilityOutput, CADArtifacts]:
        # a balanced CAD carrying g1's measured gap; no ledger, so no CAD re-run is considered
        return saved_aero, saved_cad.model_copy(update={
            "as_built_mass_kg": sizing.mtow_kg * G1_CAD_RATIO, "static_margin": 0.11, "collision_count": 0,
            "kit_warning": None, "as_built_ledger": None, "built_pod_m": None, "viewer_model_path": None})

    monkeypatch.setattr(pipeline, "run_aero_cad", fake_aero_cad)
    monkeypatch.setattr(critic, "_ld_gate", lambda s, a: critic.GateResult("lift_to_drag", True, "stub (K-64 test)"))
    ctx = replace(agent_context(tmp_path, seeded_catalog(tmp_path), ScriptedLLM(draft=None)), with_aero_cad=True)
    state = run_agent(ctx, requirements=G1_ELECTRIC_FW)
    assert state["sizing_results"].structure_source == CYCLE_RESOLVED_KIT_SOURCE  # g1's K-57 cycle on the host
    assert state["converged"]
    gate = next(g for g in state["gate_results"] if g["name"] == "as_built_agreement")
    assert gate["passed"] and "WARNING" in gate["detail"] and "sized and built disagree by -3.1 %" in gate["detail"]
    assert any("sized and built disagree by -3.1 %" in w for w in nodes.run_warnings(state))
    text = Path(state["final_report_path"]).read_text()
    assert "status **CONVERGED**" in text
    assert "sized and built disagree by -3.1 %" in text.split("## Warnings", 1)[1]


# --------------------------------------------------------------------------- K-66: the gear in the totals ---
def test_the_cad_gear_follows_the_cads_own_gear_geometry_not_sizings() -> None:
    # K-66 check: the CAD's residual gear is `gear_mass_kg` at the CAD's packed leg height, so it is not sizing's own
    # gear item whenever the legs differ (Docker, Task 16: g1_vtail sizing 0.3856 kg vs CAD ledger 0.3775 kg; g1
    # equal at 0.1711 kg). The as-built total therefore carries the CAD's gear, and the gate excludes the gear.
    from types import SimpleNamespace

    from src.tools.fabrication.kit_mass import residual_gear_item
    from src.tools.gear import GearGeometry, gear_mass_kg

    sizing = matched_g1()[0]
    taller = GearGeometry(kind="tricycle", contacts=(), leg_height_m=0.12, base_leg_height_m=0.10)
    layout = SimpleNamespace(fuselage_length_m=0.9, fuselage_diameter_m=0.15)
    item = residual_gear_item(sizing, layout, taller)  # type: ignore[arg-type]
    assert item is not None
    assert item.mass_kg == pytest.approx(gear_mass_kg(taller, sizing.airframe_topology, sizing.mtow_kg))
    assert item.mass_kg != pytest.approx(sizing.empty_mass_breakdown["landing_gear"])


def _geared(mtow: float, gear: float) -> SizingOutput:
    return _sizing(mtow, KIT_SOURCE, empty_mass_breakdown={**matched_g1()[0].empty_mass_breakdown,
                                                           "landing_gear": gear})


def test_the_gate_excludes_the_gear_from_both_sides() -> None:
    # totals: 10.35 vs 10.0 kg (+3.5 %, outside); without the gear: 9.45 vs 9.50 kg (-0.5 %, inside)
    sized = _geared(10.0, 0.5)
    built = cad(as_built=10.35, as_built_ledger={"landing_gear": 0.9, "wing": 1.0})
    gate = agreement_gate(sized, built)
    assert gate.passed
    assert "-0.5 %" in gate.detail and "without the landing gear" in gate.detail
    assert "sizing 0.500 kg, CAD 0.900 kg" in gate.detail and "10.000 kg vs built 10.350 kg in total" in gate.detail


def test_without_a_cad_ledger_the_totals_are_compared_and_the_detail_says_so() -> None:
    gate = agreement_gate(_geared(10.0, 0.5), cad(as_built=10.35))
    assert not gate.passed and "+3.5 %" in gate.detail and "gear not separable: no CAD ledger" in gate.detail


def test_a_ledger_without_a_gear_key_counts_as_no_cad_gear() -> None:
    # review I1/M1: a missing gear key is 0 on that side; the other side's gear is still subtracted
    gate = agreement_gate(_geared(10.0, 0.5), cad(as_built=9.5, as_built_ledger={"wing": 1.0}))
    assert gate.passed and "sizing 0.500 kg, CAD 0.000 kg" in gate.detail and "no CAD ledger" not in gate.detail


def _gearless(case: str, sized: float) -> SizingOutput:
    """The reference's own (gearless, hand-launched) sizing, labelled as its closure labels it, at its closed MTOW."""
    from src.tools.sizing.mission_solver import size_aircraft
    from tests.reference_designs import CASES

    sizing = size_aircraft(CASES[case])
    assert sizing.gear_kind == "none" and sizing.empty_mass_breakdown.get("landing_gear", 0.0) == 0.0
    source = KIT_SOURCE if case == "g1_hand" else CYCLE_RESOLVED_KIT_SOURCE
    return sizing.model_copy(update={"mtow_kg": sized, "structure_source": source})


@pytest.mark.parametrize("case, sized, built, passed, gap", [
    ("g1_hand", 7.001, 7.001, True, "+0.0 %"),        # Task 16 Docker: kit, no gear on either side
    # final review I1 / K-70: cycle-resolved and 14.3 % heavier as built, its wing (sized at the 8.333 m/s hand-launch
    # stall cap) stalls above the cap at the as-built mass, so the gate fails and names the cap (was a K-64 warning)
    ("g1_epp_hand", 3.563, 4.072, False, "+14.3 %"),
])
def test_hand_launched_kits_with_a_gearless_ledger_say_no_gear(case: str, sized: float, built: float, passed: bool,
                                                               gap: str, tmp_path: Path) -> None:
    from src.tools.database.matcher import select_bom
    from src.tools.database.seed_data import seed_database
    from src.tools.sizing.mission_solver import component_needs
    from tests.reference_designs import CASES

    sizing = _gearless(case, sized)
    bom = select_bom(seed_database(tmp_path / "catalog.db"), component_needs(sizing, CASES[case]))
    built_cad = cad(as_built=built, as_built_ledger={"wing": 0.5, "fuselage": 0.4})
    gate = critic.agreement_gate(sizing, built_cad, CASES[case], bom)
    assert gate.passed is passed and gap in gate.detail
    assert "no landing gear on either side" in gate.detail and "not separable" not in gate.detail
    assert passed or "hand-launch stall cap" in gate.detail


# ---------------------------------------------------------------- re-review out-of-scope observations ---
def test_run_warnings_still_come_through_without_requirements() -> None:
    """A run state with a sizing but no requirements still lists its design warnings (re-review observation 1)."""
    state = {"sizing_results": nokit_sizing(10.0), "cad_artifacts": cad(as_built=10.6), "converged": True}
    assert any("convergence band" in w for w in nodes.run_warnings(state))  # type: ignore[arg-type]


def test_a_blocking_agreement_is_shown_once_on_the_agent_path() -> None:
    """The critic's gate detail already carries a blocking agreement into NON-CONVERGENCE; the run warnings do not
    repeat it (re-review observation 2). The pipeline path, which has no critic, still shows it."""
    from src import pipeline

    sizing, built = kit_sizing(10.0), cad(as_built=10.6)  # a plain kit outside the band: blocks
    detail = agreement_gate(sizing, built).detail
    state = {"requirements": G1_ELECTRIC_FW, "selected_bom": matched_g1()[1], "sizing_results": sizing,
             "cad_artifacts": built, "converged": False, "validation_errors": [detail]}
    warnings = nodes.run_warnings(state)  # type: ignore[arg-type]
    assert sum(detail in w for w in warnings) == 1
    assert any(detail in w for w in pipeline.design_warnings(sizing, None, built, req=G1_ELECTRIC_FW,
                                                             bom=matched_g1()[1]))
