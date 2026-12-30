"""Task 16 fix round 1, user ruling 2026-12-20 "Fly its own rating": a gust-rated design (`SizingOutput.gust_rating_ms`,
e.g. the EPP aircraft at 9.0 m/s) flies the SITL gust cases at its rating, scaled as `gust_loads.gust_velocities_ms`
scales it; the crosswind (a separate borrowed figure) is unchanged and a full-rated design flies exactly as before.
The gust flown is on the record, and the report, SITL row, gate sentence and API say so plainly."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from src import pipeline
from src.agent import critic, report
from src.agent.agent_schemas import ReportNarrative
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.flight_control import flight_test as ft
from src.tools.flight_control import gust_flight as gf
from src.tools.flight_control import sitl_validator as sv
from src.tools.flight_control.wind import wind_events
from src.tools.structures.gust_basis import AEP83_EDITION, CROSSWIND_MS, GUST_UDE_AT_VC_MS
from src.tools.structures.gust_loads import GUST_RATING_CAVEAT, gust_velocities_ms
from src.ui import gate_text, presenters
from src.ui.agent_service import AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW
from tests.gate_fixtures import cad_artifacts
from tests.test_flight_control import load_design
from tests.test_gust_presenters import CHECKS, _case, _fcs, _nine
from tests.test_sitl_gust_scoring import _passing_three
from tests.test_sitl_validation import _synthetic_log

RATING_MS = 9.0  # the EPP aircraft's gust rating (Task 10 report 9.1; Task 17: 9.0 with the density at its fixed point)
RATED_TEXT = "flown at its 9.0 m/s gust rating, not the standard's 15.2 m/s"


def _peaks(events: Any) -> dict[str, float]:
    return {event.case: event.peak_ms for event in events}


def test_wind_events_fly_the_given_gust_and_keep_the_crosswind() -> None:
    rated = _peaks(wind_events(0.0, 0.2, 18.0, gust_ms=RATING_MS))
    assert rated == {"vertical_gust": RATING_MS, "lateral_gust": RATING_MS, "crosswind": CROSSWIND_MS}
    assert wind_events(0.0, 0.2, 18.0) == wind_events(0.0, 0.2, 18.0, gust_ms=GUST_UDE_AT_VC_MS)  # byte-identical


def _fly_through_the_pipeline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rating: Any) -> tuple[Any, list[Any]]:
    """pipeline.run_sitl -> generate_and_verify_fcs -> fly, with the flight replaced at `fly`: the leg facts `fly`
    would hand the gust leg are recorded."""
    seen: list[gf.GustFlightFacts] = []

    def fly(model: Any, params: Any, work_dir: Any, config: sv.SitlConfig) -> ft.FlightLog:
        seen.append(sv.gust_leg_facts(model, config))
        return _synthetic_log(ft, 0.4)

    monkeypatch.setattr(sv, "fly", fly)
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: _passing_three())
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    req, sizing, bom, aero, cad = load_design("g1")
    sizing = sizing.model_copy(update={"gust_rating_ms": rating})
    fcs = pipeline.run_sitl(req, sizing, bom, aero, cad, tmp_path, lambda _: None, DEFAULT_ASSUMPTIONS)
    return fcs, seen


def test_a_rated_design_flies_its_rating_from_sizing_to_fly(monkeypatch: pytest.MonkeyPatch,
                                                            tmp_path: Path) -> None:
    fcs, seen = _fly_through_the_pipeline(monkeypatch, tmp_path, RATING_MS)
    assert seen and all(facts.gust_ms == gust_velocities_ms(RATING_MS)[0] == RATING_MS for facts in seen)
    events = wind_events(0.0, seen[0].mean_chord_m, seen[0].airspeed_ms, gust_ms=seen[0].gust_ms)
    assert _peaks(events)["vertical_gust"] == RATING_MS and _peaks(events)["crosswind"] == CROSSWIND_MS
    assert fcs.gust_rating_flown_ms == RATING_MS


def test_a_full_rated_design_flies_the_standard_gust_unchanged(monkeypatch: pytest.MonkeyPatch,
                                                               tmp_path: Path) -> None:
    fcs, seen = _fly_through_the_pipeline(monkeypatch, tmp_path, None)
    assert seen and all(facts.gust_ms == GUST_UDE_AT_VC_MS for facts in seen)
    assert seen[0] == gf.GustFlightFacts(seen[0].mean_chord_m, seen[0].airspeed_ms)  # the default facts, as before
    assert fcs.gust_rating_flown_ms is None and "gust_rating_flown_ms" not in fcs.model_dump()


# --------------------------------------------------------------------------------------- the words ---
def _rated_fcs(*cases: Any) -> Any:
    return _fcs(*cases).model_copy(update={"gust_rating_flown_ms": RATING_MS})


def test_the_sitl_row_note_and_gate_sentence_say_the_rating_was_flown() -> None:
    rated, full = _rated_fcs(*_nine()), _fcs(*_nine())
    assert presenters.gust_summary_row(rated)["Result"] == f"9 of 9 passed ({RATED_TEXT}; {GUST_RATING_CAVEAT})"
    assert presenters.gust_summary_row(full)["Result"] == "9 of 9 passed"
    assert RATED_TEXT in presenters.gust_flight_note(rated) and RATED_TEXT not in presenters.gust_flight_note(full)
    assert "9.0 m/s 1-cosine gusts" in presenters.gust_flight_note(rated)
    gate = critic.gates_as_dicts([critic.flight_gust_gate(rated)])[0]
    assert gate_text.gate_sentence(gate, AgentRunView("converged", fcs=rated)) == (
        f"The aircraft held the AUTO leg through the gust and crosswind cases ({RATED_TEXT}; {GUST_RATING_CAVEAT}).")
    breach = _rated_fcs(*_nine(_case("sluggish", "vertical_gust", passed=False, pitch=24.0)))
    gate = critic.gates_as_dicts([critic.flight_gust_gate(breach)])[0]
    assert gate_text.gate_sentence(gate, AgentRunView("not_converged", fcs=breach)) == (
        f"The aircraft did not hold the AUTO leg through the gust or crosswind ({RATED_TEXT}; {GUST_RATING_CAVEAT}): "
        "vertical_gust.")


def test_the_report_and_the_api_say_the_rating_was_flown(tmp_path: Path) -> None:
    from src.api import run_detail
    rated = _rated_fcs(*_nine())
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=None, bom=None,
                                 aero=None, cad=cad_artifacts(), fcs=rated, converged=True, iterations=1)
    text = report.render(inputs, ReportNarrative(executive_summary="s", trade_offs="t", risks_and_next_steps="r"))
    assert text.count(RATED_TEXT) >= 2  # the SITL row and the note under the gust table
    view = AgentRunView("converged", fcs=rated)
    assert RATED_TEXT in run_detail._texts(view)["gust_characterisation"]
    assert any(RATED_TEXT in cell for row in run_detail._tables(view)["fcs"]["rows"] for cell in row)


# ---------------------------------------------------------------------------------- n_limit honesty ---
NOT_RECORDED = "n_limit 4 (default; no fabrication settings recorded)"


def test_a_missing_fabrication_file_labels_the_default_n_limit_in_every_surface(
        tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    from src.api import run_detail
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=None, bom=None,
                                 aero=None, cad=cad_artifacts(structure_checks=CHECKS), fcs=None, converged=True,
                                 iterations=1)
    with caplog.at_level(logging.WARNING, logger="src.agent.report"):
        path = report.write_report(inputs, ReportNarrative(executive_summary="s", trade_offs="t",
                                                           risks_and_next_steps="r"))
    assert NOT_RECORDED in path.read_text()
    assert sum("fabrication" in r.getMessage() for r in caplog.records) == 1  # read once per report (minor 4)
    unrecorded = AgentRunView("converged", cad=cad_artifacts(structure_checks=CHECKS), fabrication_recorded=False)
    assert any(NOT_RECORDED in cell for row in run_detail._tables(unrecorded)["structure"]["rows"] for cell in row)
    recorded = AgentRunView("converged", cad=cad_artifacts(structure_checks=CHECKS))
    rows = presenters.kit_structure_rows(recorded.cad, recorded.fabrication, None, recorded.fabrication_recorded)
    assert rows is not None and not any("default" in r["Limit"] for r in rows)


def test_a_recorded_fabrication_file_shows_the_plain_n_limit(tmp_path: Path) -> None:
    (tmp_path / report.FABRICATION_FILE).write_text(DEFAULT_FABRICATION.model_dump_json())
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=None, bom=None,
                                 aero=None, cad=cad_artifacts(structure_checks=CHECKS), fcs=None, converged=True,
                                 iterations=1)
    text = report.render(inputs, ReportNarrative(executive_summary="s", trade_offs="t", risks_and_next_steps="r"))
    assert "| n_limit 4 |" in text and "default; no fabrication" not in text


# ---------------------------------------------------------------------------------- the gate row ---
def test_a_critic_recorded_failing_gust_row_is_left_unchanged_by_a_passing_record() -> None:
    """Review minor 8: the critic's own failed row stays, even if the record now reads passing."""
    failed = {"name": "flight_gust", "passed": False, "status": "fail", "detail": "recorded by the critic"}
    gates = ({"name": "static_margin", "passed": True, "status": "pass", "detail": "ok"}, failed)
    assert critic.gates_with_flight_gust(gates, _fcs(*_nine())) == gates
    assert presenters.gates_with_flight_gust is critic.gates_with_flight_gust  # re-exported, one definition


def test_the_agent_layer_no_longer_imports_the_ui_for_the_gate_row() -> None:
    source = Path(critic.__file__).with_name("nodes.py").read_text()
    assert "src.ui.gust_presenters" not in source


# ------------------------------------------------------------------------- Task 16 Lows (folded into Task 17) ---
def test_the_rated_note_names_the_aircraft_as_the_one_flown_at_its_rating() -> None:
    note = presenters.gust_flight_note(_rated_fcs(*_nine()))
    assert f"(CS-VLA 333(c)), because the aircraft was {RATED_TEXT} ({GUST_RATING_CAVEAT}); the " in note
    assert "(CS-VLA 333(c)), flown at its" not in note  # no "its" whose referent is the gusts


def test_a_rating_equal_to_the_standard_reads_as_the_standard() -> None:
    at_standard = _fcs(*_nine()).model_copy(update={"gust_rating_flown_ms": GUST_UDE_AT_VC_MS})
    assert presenters.rated_flight_text(at_standard) is None
    assert presenters.gust_summary_row(at_standard)["Result"] == "9 of 9 passed"
    assert presenters.gust_flight_note(at_standard) == presenters.gust_flight_note(_fcs(*_nine()))


def test_the_rating_warning_cites_the_aep83_edition_constant() -> None:
    _, sizing, _, _, _ = load_design("g1")
    rated = sizing.model_copy(update={"gust_rating_ms": RATING_MS})
    warning = next(w for w in pipeline.design_warnings(rated, None, None) if w.startswith("Wing rated"))
    assert f". {AEP83_EDITION} UL5.3 at V_C:" in warning and "AEP-83 Ed A UL5.3" not in warning
