"""Gust-flutter Task 16: the gust loads, flutter and flight-gust rows in the report, Streamlit and the web API.

Every figure comes from the record (StructureChecks, GustCaseResult with the limits it was judged against) or a cited
constant; the flight-gust characterisation (in-pulse alpha, the post-pulse overshoot, recovery) is labelled as such
and never as a limit (user ruling 2026-12-19, AEP-83 UL47.4 "characterise"). Records saved before the feature render
with no new rows."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Optional

import pytest

from src.agent import critic, nodes, report
from src.agent.agent_schemas import ReportNarrative
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.state import FCSArtifacts, GustCaseResult
from src.schemas.structure import FlutterRecord, GustLoadRecord, StructureChecks, TailGustRecord
from src.tools.fabrication.structure_checks import NO_BALANCING_NOTE, TAIL_TORSION_NOTE
from src.tools.flight_control import flight_test as ft
from src.tools.flight_control import sitl_validator as sv
from src.tools.structures.gust_basis import AEP83_EDITION as ED
from src.ui import gate_text, presenters
from src.ui.agent_service import AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.results_summary import checks_line
from tests.gate_fixtures import cad_artifacts
from tests.test_flight_control import load_design
from tests.test_sitl_gust_scoring import _passing_three
from tests.test_sitl_validation import _synthetic_log

# Test inputs (not engineering figures): a 3000 m flutter altitude, a gated htail short of 45.0 m/s, an advisory wing
# on a panel of AR 5.6 (outside TN 4197's 0.5-3), a closed fin; the wing gust cases at the AEP-83 Ed A UL5.3 values.
ALTITUDE_M = 3000.0
N_LIMIT = 4.0  # schemas.fabrication.DEFAULT_N_LIMIT
FIX_TRIED = "tried 4 mm to 6x4 mm carbon tubes; the stiffest still falls short"
WING = FlutterRecord(surface="wing", flutter_speed_ms=36.0, required_ms=45.0, gated=False, panel_aspect_ratio=5.6,
                     thickness_ratio=0.08, passed=False)
HTAIL = FlutterRecord(surface="htail", flutter_speed_ms=41.2, required_ms=45.0, gated=True, panel_aspect_ratio=2.0,
                      thickness_ratio=0.08, passed=False, fix_tried=FIX_TRIED)
FIN = FlutterRecord(surface="vtail", flutter_speed_ms=60.0, required_ms=45.0, gated=True, panel_aspect_ratio=1.5,
                    thickness_ratio=0.08, passed=True)
CHECKS = StructureChecks(
    altitude_m=ALTITUDE_M,
    wing_gust=(GustLoadRecord(case="V_C", speed_ms=18.0, gust_ms=15.2, load_factor=4.6, alleviation=0.71),
               GustLoadRecord(case="V_Cmax", speed_ms=22.7, gust_ms=7.6, load_factor=3.1, alleviation=0.71)),
    tail_gust=(TailGustRecord(surface="htail", gust_panel_load_n=31.5, r35_panel_load_n=22.0, governing="gust",
                              balancing_load_included=False),),
    flutter=(WING, HTAIL, FIN), notes=(NO_BALANCING_NOTE, TAIL_TORSION_NOTE))
LIMITS: dict[str, float] = {"roll_limit_deg": 45.0, "pitch_max_deg": 20.0, "pitch_min_deg": -20.0,
                            "stall_alpha_deg": 8.89}  # param_generator's flown limits; g1's CL_max alpha
CHARACTERISATION: dict[str, Any] = {"post_pulse_peak_alpha_deg": 11.86, "time_above_stall_s": 0.2,
                                    "track_settled": True, "track_residual_m": 0.05, "altitude_settled": False,
                                    "altitude_residual_m": 0.43}
PLANTS = ("nominal", "hot", "sluggish")
CASES = ("vertical_gust", "lateral_gust", "crosswind")
REFERENCE = "(characterised; 3 s reference, not gated)"


def _case(plant: str, case: str, *, passed: bool = True, error: Optional[str] = None, pitch: float = 13.21,
          characterised: bool = True, **update: Any) -> GustCaseResult:
    fields = dict(plant=plant, case=case, peak_bank_deg=0.12, peak_pitch_deg=pitch, min_pitch_deg=-11.28,
                  max_alpha_deg=37.03, stalled=False, track_recovery_s=0.0, altitude_recovery_s=6.0, passed=passed,
                  error=error, **LIMITS, **(CHARACTERISATION if characterised else {}))
    return GustCaseResult(**{**fields, **update})


def _fcs(*cases: GustCaseResult) -> FCSArtifacts:
    gust_passed = all(c.passed for c in cases) if cases else None
    return FCSArtifacts(param_path="p", sitl_report_path="r", passed=gust_passed is not False, roll_overshoot=0.1,
                        pitch_overshoot=0.1, roll_settling_s=1.0, pitch_settling_s=1.0,
                        max_transition_altitude_loss_m=0.0, gust_cases=cases, gust_passed=gust_passed)


def _nine(*replaced: GustCaseResult) -> tuple[GustCaseResult, ...]:
    swap = {(r.plant, r.case): r for r in replaced}
    return tuple(swap.get((p, c), _case(p, c)) for p in PLANTS for c in CASES)


def _row(rows: list[dict[str, str]], check: str) -> dict[str, str]:
    return next(r for r in rows if r["Check"].startswith(check))


# --------------------------------------------------------------------------------------- structure rows ---
def test_structure_rows_cite_the_sources_and_mark_advisory_surfaces() -> None:
    rows = presenters.structure_rows(CHECKS, n_limit=N_LIMIT)
    assert all(list(r) == ["Check", "Result", "Limit", "Status"] for r in rows)
    assert _row(rows, "Wing gust load factor at V_C ") == {
        "Check": f"Wing gust load factor at V_C (U 15.2 m/s, {ED} UL5.3)",
        "Result": "n 4.60 at 18.0 m/s EAS (K_g 0.71; CS-VLA 341); down gust n -2.60", "Limit": "n_limit 4",
        "Status": "sizes the spar"}  # a record without the down gust's own figures: 2 - n (fix round 1 of 13k)
    assert _row(rows, "Wing gust load factor at V_Cmax")["Status"] == "within n_limit"
    assert _row(rows, "htail gust panel load") == {
        "Check": "htail gust panel load vs R35 (governing)", "Result": "gust 31.5 N (no balancing load)",
        "Limit": "R35 22.0 N", "Status": "gust governs"}
    wing = _row(rows, "wing: Flutter speed")
    assert wing["Check"] == "wing: Flutter speed (NACA TN 4197, estimate)" and wing["Status"] == "advisory"
    assert wing["Limit"] == "≥ 1.22 V_D = 45.0 m/s TAS at 3000 m"
    assert wing["Result"] == "36.0 m/s TAS, margin 0.80 (advisory: panel AR 5.6 outside TN 4197's 0.5–3)"
    htail = _row(rows, "htail: Flutter speed")
    assert htail["Status"] == "fail" and htail["Result"] == f"41.2 m/s TAS, margin 0.92; {FIX_TRIED}"
    assert _row(rows, "vtail: Flutter speed")["Status"] == "pass"
    assert [r["Result"] for r in rows if r["Check"] == "Note"] == [NO_BALANCING_NOTE, TAIL_TORSION_NOTE]


def test_structure_rows_without_a_recorded_n_limit_never_guess_one() -> None:
    vc = _row(presenters.structure_rows(CHECKS), "Wing gust load factor at V_C ")
    assert vc["Limit"] == "n_limit not recorded" and vc["Status"] == ""


def test_an_unassessed_surface_says_so_with_its_reason() -> None:
    unassessed = HTAIL.model_copy(update={"flutter_speed_ms": 0.0, "note": "the spar ends inboard", "fix_tried": None})
    checks = CHECKS.model_copy(update={"flutter": (unassessed,)})
    row = _row(presenters.structure_rows(checks), "htail: Flutter speed")
    assert row["Result"] == "not assessed (the spar ends inboard); no fix tried is recorded for it"
    assert row["Status"] == "fail"


def test_the_gust_rating_is_shown_plainly_as_a_limit_on_the_design() -> None:
    rated = CHECKS.model_copy(update={"wing_gust": (CHECKS.wing_gust[0].model_copy(update={"gust_ms": 9.1}),)})
    rows = presenters.structure_rows(rated, n_limit=N_LIMIT, gust_rating_ms=9.1)
    assert rows[0] == {"Check": "Gust rating (a limit on this design)",
                       "Result": "rated to 9.1 m/s gust, below STANAG 4703's 15.2 m/s (a gust rating at which the "
                                 "kit builds; the search does not guarantee it is the highest that builds)",
                       "Limit": f"{ED} UL5.3: 15.2 m/s at V_C", "Status": "rated below the standard"}
    assert _row(rows, "Wing gust load factor at V_C ")["Check"] == (
        "Wing gust load factor at V_C (U 9.1 m/s, design gust rating)")


def test_a_rated_designs_v_cmax_gust_is_cited_as_rating_scaled() -> None:
    """Review (Important): the rated V_C gust is the design's rating, the V_Cmax gust is scaled from AEP-83 UL5.3
    (gust_loads.gust_velocities_ms), and the estimates sentence says so instead of quoting 15.2 / 7.6 m/s."""
    vc, vcmax = CHECKS.wing_gust
    rated = CHECKS.model_copy(update={"wing_gust": (vc.model_copy(update={"gust_ms": 9.1}),
                                                    vcmax.model_copy(update={"gust_ms": 4.55}))})
    rows = presenters.structure_rows(rated, n_limit=N_LIMIT, gust_rating_ms=9.1)
    assert _row(rows, "Wing gust load factor at V_Cmax")["Check"] == (
        f"Wing gust load factor at V_Cmax (U 4.5 m/s, rating-scaled from {ED} UL5.3)")
    rated_text = " ".join(presenters.structure_estimates(9.1))
    assert "gust rating, 9.1 m/s at V_C" in rated_text and "4.5 m/s at V_Cmax" in rated_text
    assert "±15.2 m/s at V_C and ±7.6 m/s" not in rated_text
    assert "±15.2 m/s at V_C and ±7.6 m/s at V_Cmax" in " ".join(presenters.structure_estimates(None))


# --------------------------------------------------------------------------------------- gust case rows ---
def test_gust_rows_list_every_plant_and_case() -> None:
    rows = presenters.gust_case_rows(_fcs(*_nine()))
    assert [(r["Plant"], r["Case"]) for r in rows] == [(p, c) for p in PLANTS for c in CASES]
    row = rows[0]
    assert row["Peak bank"] == "0.1° (limit ±45°)"
    assert row["Pitch range"] == "-11.3° to 13.2° (limits -20° to 20°)"
    assert row["Stall at window end"] == "no (stall alpha 8.89°)" and row["Pass"] == "yes"
    assert row["In-pulse max alpha (characterised)"] == "37.0°"
    assert row["After the pulse (characterised)"] == "alpha peak 11.9°, 0.20 s above stall"
    assert row[f"Track recovery {REFERENCE}"] == "0.00 s"
    assert row[f"Altitude recovery {REFERENCE}"] == "not settled in 6.0 s (residual 0.43 m)"
    assert row["Note"] == ""


def test_an_unflown_case_is_worded_as_unflown_never_as_a_breach() -> None:
    unflown = _case("hot", "crosswind", passed=False, error="not flown: mission upload refused")
    row = presenters.gust_case_rows(_fcs(*_nine(unflown)))[5]
    assert row["Pass"] == "no" and row["Note"] == "not flown: mission upload refused"
    assert {row[k] for k in ("Peak bank", "Pitch range", "Stall at window end")} == {"-"}
    assert "limit" not in row["Note"]


def test_a_breach_and_a_cut_window_show_their_numbers_against_the_recorded_limits() -> None:
    breach = _case("sluggish", "vertical_gust", passed=False, pitch=24.0, stalled=True,
                   detail="window not complete: the window was cut short and a limit was already exceeded")
    row = presenters.gust_case_rows(_fcs(*_nine(breach)))[6]
    assert row["Pitch range"] == "-11.3° to 24.0° (limits -20° to 20°)" and row["Pass"] == "no"
    assert row["Stall at window end"] == "yes (stall alpha 8.89°)"
    assert row["Note"].startswith("window not complete")


def test_a_gust_record_saved_before_the_limits_and_characterisation_still_renders() -> None:
    bare = GustCaseResult(plant="nominal", case="crosswind", peak_bank_deg=2.93, peak_pitch_deg=3.36,
                          min_pitch_deg=2.69, max_alpha_deg=3.04, stalled=False, track_recovery_s=6.0,
                          altitude_recovery_s=6.0, passed=True)
    row = presenters.gust_case_rows(_fcs(bare))[0]
    assert row["Peak bank"] == "2.9°" and row["Pitch range"] == "2.7° to 3.4°"
    assert row["Stall at window end"] == "no" and row["After the pulse (characterised)"] == "-"
    assert row[f"Track recovery {REFERENCE}"] == "not recorded"  # never the 6 s window sentinel (review minor 1)
    assert row[f"Altitude recovery {REFERENCE}"] == "not recorded"


def test_fcs_rows_add_one_gust_row_when_the_cases_flew() -> None:
    passing = _row(presenters.fcs_rows(_fcs(*_nine())), "Gust and crosswind cases")
    assert passing == {"Check": "Gust and crosswind cases (AUTO leg)", "Result": "9 of 9 passed",
                       "Limit": "bank and pitch within the flown limits; no stall at the end of the window",
                       "Pass": "yes"}
    breach = _case("hot", "crosswind", passed=False, peak_bank_deg=50.0)
    failing = _row(presenters.fcs_rows(_fcs(*_nine(breach))), "Gust and crosswind cases")
    assert failing["Result"] == "8 of 9 passed" and failing["Pass"] == "no"


def test_the_characterisation_note_names_its_source_and_says_not_gated() -> None:
    note = presenters.gust_flight_note(_fcs(*_nine()))
    assert f"{ED} UL47.4" in note and f"{ED} UL5.3's 15.2 m/s" in note and "AEP-83 Ed A" not in note
    assert "AEP-83 UL47.4" not in note and "characterise" in note and "not limits" in note
    assert "SRS 4.4" in note and "3 s" in note


# ----------------------------------------------------------------------------- characterisation on the record ---
def test_gust_results_carry_the_characterisation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sv, "fly", lambda model, params, work_dir, config: _synthetic_log(ft, 0.4))
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: _passing_three())
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                                     config=sv.SitlConfig(gust_cases=True))
    saved = json.loads((tmp_path / "sitl_report.json").read_text())["attempts"][-1]["gust_cases"]
    assert len(saved) == len(fcs.gust_cases) > 0
    for row, raw in zip(fcs.gust_cases, saved):
        assert (row.post_pulse_peak_alpha_deg, row.time_above_stall_s, row.track_settled, row.track_residual_m,
                row.altitude_settled, row.altitude_residual_m) == (
            raw["post_pulse_peak_alpha_deg"], raw["time_above_stall_s"], raw["track_settled"],
            raw["track_residual_m"], raw["altitude_settled"], raw["altitude_residual_m"])


def test_a_record_without_characterisation_dumps_as_before() -> None:
    dumped = _case("nominal", "crosswind", characterised=False).model_dump()
    assert not set(CHARACTERISATION) & set(dumped)


# ---------------------------------------------------------------------------------------- old records ---
def test_old_records_render_with_no_new_rows() -> None:
    old_fcs = _fcs()
    assert presenters.gust_case_rows(old_fcs) == []
    assert not any(r["Check"].startswith("Gust and crosswind") for r in presenters.fcs_rows(old_fcs))
    gates = ({"name": "static_margin", "passed": True, "status": "pass", "detail": "ok"},)
    assert presenters.gates_with_flight_gust(gates, old_fcs) == gates
    assert presenters.gates_with_flight_gust(gates, None) == gates
    view = AgentRunView("converged", cad=cad_artifacts(), fcs=old_fcs, gates=gates)
    assert gate_text.structure_gate_sentences(view) == []


# ---------------------------------------------------------------------------------- the pass gate row ---
def test_a_passing_gust_record_gets_its_pass_row() -> None:
    gates = ({"name": "static_margin", "passed": True, "status": "pass", "detail": "ok"},)
    rows = presenters.gates_with_flight_gust(gates, _fcs(*_nine()))
    assert [g["name"] for g in rows] == ["static_margin", "flight_gust"]
    assert rows[1]["status"] == "pass" and rows[1]["detail"] == critic.flight_gust_gate(_fcs(*_nine())).detail
    assert presenters.gates_with_flight_gust(rows, _fcs(*_nine())) == rows  # never twice


def test_the_report_inputs_and_the_view_carry_the_pass_row(tmp_path: Path) -> None:
    from src.ui.agent_service import to_view
    state: dict[str, Any] = {"requirements": G1_ELECTRIC_FW, "run_id": "r", "out_dir": str(tmp_path),
                             "fcs_artifacts": _fcs(*_nine()), "gate_results": [], "converged": True}
    assert [g["name"] for g in nodes._report_inputs(state).final_gates] == ["flight_gust"]
    view = to_view(state, used_llm=False)
    assert [g["name"] for g in view.gates] == ["flight_gust"]
    assert checks_line(view) != checks_line(replace(view, gates=()))  # the checks line counts the pass row


# --------------------------------------------------------------------------------------- gate sentences ---
def test_gate_sentences_for_flutter_and_flight_gust() -> None:
    cad = cad_artifacts(structure_checks=CHECKS)
    flutter = critic.gates_as_dicts([critic.flutter_gate(cad)])[0]
    view = AgentRunView("not_converged", cad=cad, gates=(flutter,))
    assert gate_text.gate_sentence(flutter, view) == (
        "A tail surface may flutter below 1.22 × the design dive speed: htail (41.2 m/s against 45.0 m/s).")
    no_kit = critic.gates_as_dicts([critic.flutter_gate(cad_artifacts())])[0]
    assert gate_text.gate_sentence(no_kit, AgentRunView("converged", cad=cad_artifacts())) == (
        "Flutter: not assessed (no laser-cut kit).")
    breach = _case("sluggish", "vertical_gust", passed=False, pitch=24.0)
    fcs = _fcs(*_nine(breach))
    gust = critic.gates_as_dicts([critic.flight_gust_gate(fcs)])[0]
    view = AgentRunView("not_converged", cad=cad, fcs=fcs, gates=(flutter, gust))
    assert gate_text.gate_sentence(gust, view) == (
        "The aircraft did not hold the AUTO leg through the gust or crosswind: vertical_gust.")
    assert gate_text.structure_gate_sentences(view) == [gate_text.gate_sentence(flutter, view),
                                                        gate_text.gate_sentence(gust, view)]


def test_a_short_wing_is_named_as_the_wing() -> None:
    short_wing = WING.model_copy(update={"gated": True, "panel_aspect_ratio": 2.5})
    cad = cad_artifacts(structure_checks=CHECKS.model_copy(update={"flutter": (short_wing, FIN)}))
    gate = critic.gates_as_dicts([critic.flutter_gate(cad)])[0]
    assert gate_text.gate_sentence(gate, AgentRunView("not_converged", cad=cad)) == (
        "The wing may flutter below 1.22 × the design dive speed: wing (36.0 m/s against 45.0 m/s).")


# ---------------------------------------------------------------------------------------------- report ---
def _inputs(tmp_path: Path, **update: Any) -> report.ReportInputs:
    fields = dict(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=None, bom=None, aero=None,
                  cad=cad_artifacts(structure_checks=CHECKS), fcs=_fcs(*_nine()), converged=True, iterations=1)
    return report.ReportInputs(**{**fields, **update})


NARRATIVE = ReportNarrative(executive_summary="s", trade_offs="t", risks_and_next_steps="r")


def test_report_has_the_gust_and_flutter_section(tmp_path: Path) -> None:
    text = report.render(_inputs(tmp_path), NARRATIVE)
    section = text.split("## Gust loads and flutter\n", 1)[1].split("\n## ", 1)[0]
    assert text.index("## CAD, mass properties") < text.index("## Gust loads and flutter")
    assert f"Wing gust load factor at V_C (U 15.2 m/s, {ED} UL5.3)" in section
    assert "≥ 1.22 V_D = 45.0 m/s TAS at 3000 m" in section and "n_limit 4" in section  # the default settings
    for phrase in ("0.5–3", "carbon spar alone", "K_gt", "downwash factor of 1", "balancing", "AEP-83 Ed. A"):
        assert phrase in section, phrase
    sitl = text.split(f"## {report.SECTION_SITL}\n", 1)[1].split("\n## ", 1)[0]
    assert "| Plant | Case |" in sitl and "In-pulse max alpha (characterised)" in sitl
    assert f"{ED} UL47.4" in sitl


def test_an_old_report_has_no_gust_section(tmp_path: Path) -> None:
    text = report.render(_inputs(tmp_path, cad=cad_artifacts(), fcs=_fcs()), NARRATIVE)
    assert "Gust loads and flutter" not in text and "characterised" not in text


# ------------------------------------------------------------------------------------------- streamlit ---
def test_the_streamlit_panels_show_the_tables_and_the_notes() -> None:
    from streamlit.testing.v1 import AppTest

    def script() -> None:
        from src.ui import results_panel
        from src.ui.agent_service import AgentRunView
        from tests.gate_fixtures import cad_artifacts
        from tests.test_gust_presenters import CHECKS, _fcs, _nine

        view = AgentRunView("converged", cad=cad_artifacts(structure_checks=CHECKS), fcs=_fcs(*_nine()))
        for panel in (results_panel.structure_panel, results_panel.gust_panel, results_panel.gate_sentence_panel):
            panel(view)
        old = AgentRunView("converged", cad=cad_artifacts(), fcs=_fcs())
        for panel in (results_panel.structure_panel, results_panel.gust_panel, results_panel.gate_sentence_panel):
            panel(old)

    at = AppTest.from_function(script).run()
    assert not at.exception
    assert [s.value for s in at.subheader] == ["Gust loads and flutter", "Gust and crosswind cases (AUTO leg)"]
    assert len(at.dataframe) == 2
    captions = " ".join(c.value for c in at.caption)
    assert f"{ED} UL47.4" in captions and "TN 4197" in captions
