"""The run JSON's results summary: KPI tiles, gate sentences, verdict detail and stage cards."""
import json
from dataclasses import replace

import pytest

from src.api import results_rows
from src.api.results_rows import NO_VSPAERO_DETAIL, gate_lines, gate_title, kpi_tiles
from src.api.run_detail import running_placeholder
from src.schemas.state import AeroStabilityOutput
from src.ui.gate_text import gate_sentence
from src.ui.presenters import aero_rows, sizing_summary
from src.ui.results_summary import NONE_CLOSE, parts_cost_text, technical_line_texts
from src.ui.run_folder import load_run_view
from tests.api_helpers import copy_run, edit_summary

LABELS = ["Take-off mass", "Wingspan", "On station", "Loiter speed", "Cruise L/D", "Parts cost"]


def _aero() -> AeroStabilityOutput:
    return AeroStabilityOutput(cl0=0.2, cl_alpha_per_rad=5.0, cd0=0.03, ld_cruise=12.34, cm_alpha_per_rad=-1.2,
                               cn_beta_per_rad=0.1, cl_beta_per_rad=-0.1, cl_delta_a_per_rad=0.2,
                               cm_delta_e_per_rad=-1.0, cn_delta_r_per_rad=-0.05, x_np_m=0.4)


def test_kpi_tiles_come_from_the_presenters(quick_view):
    s = dict(sizing_summary(quick_view.sizing))
    tiles = kpi_tiles(quick_view)
    assert [t["label"] for t in tiles] == ["Take-off mass", "Wingspan", "On station", "Loiter speed", "Cruise L/D",
                                          "Parts cost"]
    assert tiles[0] == {"label": "Take-off mass", "value": s["MTOW"], "detail": None}
    assert tiles[1]["detail"] == f"AR {s['Aspect ratio']} · {s['Wing area']}"
    assert tiles[4] == {"label": "Cruise L/D", "value": s["Cruise L/D"], "detail": "sized (no VSPAERO run)"}
    assert tiles[5]["value"] == parts_cost_text(quick_view)


def test_a_refusal_without_sizing_has_no_tiles(quick_view):
    assert kpi_tiles(replace(quick_view, sizing=None, cost=None)) == []


def test_gate_lines_pair_each_gate_with_its_plain_sentence(quick_view):
    lines = gate_lines(quick_view)
    assert [line["name"] for line in lines] == [g["name"] for g in quick_view.gates]
    assert all(line["sentence"] == gate_sentence(g, quick_view) for line, g in zip(lines, quick_view.gates))


def test_an_unknown_gate_keeps_its_name_and_raw_detail(quick_view):
    view = replace(quick_view, gates=({"name": "flight_gust_v2", "passed": False, "status": "fail",
                                       "detail": "<img src=x onerror=alert(1)>"},))
    assert gate_lines(view) == [{"name": "flight_gust_v2", "title": "Flight gust v2", "status": "fail",
                                 "sentence": "<img src=x onerror=alert(1)> (technical)",
                                 "detail": "<img src=x onerror=alert(1)>"}]


def test_the_run_json_summary_carries_the_new_keys(quick_run):
    client, run_id, _ = quick_run
    summary = client.get(f"/api/runs/{run_id}").json()["summary"]
    assert summary["assumptions_used"] == "Assumptions used: defaults" and summary["kpis"] and summary["gates"]
    assert summary["verdict"]["technical"] == [] and summary["verdict"]["fixes_note"] is None


def test_stages_list_every_final_stage_and_each_critic_pass(quick_run):
    client, run_id, run_dir = quick_run
    titles = [card["title"] for card in client.get(f"/api/runs/{run_id}").json()["stages"]]
    log = json.loads((run_dir / "critic_log.json").read_text())
    assert titles == ["Sizing", "Parts", *(f"Design check {i + 1}" for i in range(len(log))), "Parts cost"]


def test_the_running_placeholder_lists_no_stages():
    assert running_placeholder("20261220T000000Z-x")["stages"] == []


def test_cruise_tile_shows_the_vspaero_value_with_the_sized_value_as_detail(quick_view):
    aero = _aero()
    view = replace(quick_view, aero=aero)
    s = dict(sizing_summary(view.sizing))
    measured = next(r["Value"] for r in aero_rows(aero) if r["Symbol"] == "L/D")
    tiles = kpi_tiles(view)
    assert [t["label"] for t in tiles] == LABELS
    assert tiles[4] == {"label": "Cruise L/D", "value": measured, "detail": f"sized {s['Cruise L/D']}"}
    assert tiles[4]["detail"] != NO_VSPAERO_DETAIL


def test_cruise_tile_falls_back_to_the_sized_value_without_an_ld_row(quick_view, monkeypatch):
    monkeypatch.setattr(results_rows, "aero_rows", lambda _aero: [])
    s = dict(sizing_summary(quick_view.sizing))
    tiles = kpi_tiles(replace(quick_view, aero=_aero()))
    assert [t["label"] for t in tiles] == LABELS
    assert tiles[4] == {"label": "Cruise L/D", "value": s["Cruise L/D"], "detail": NO_VSPAERO_DETAIL}


def test_a_refusal_without_sizing_carries_the_technical_lines_and_the_none_close_note(quick_run):
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, "20261214T000009Z-refusal")
    (copy / "sizing.json").unlink()
    edit_summary(copy, status="not_converged")
    verdict = client.get("/api/runs/20261214T000009Z-refusal").json()["summary"]["verdict"]
    assert verdict["technical"] == technical_line_texts(load_run_view(copy))
    assert verdict["fixes_note"] == NONE_CLOSE


@pytest.mark.parametrize("name, title", [("flutter", "Flutter margin"), ("flight_gust", "Gust and crosswind flight"),
                                         ("wing_capacity", "Wing spar capacity")])
def test_gate_titles_cover_the_later_gates(name, title):
    assert gate_title(name) == title
