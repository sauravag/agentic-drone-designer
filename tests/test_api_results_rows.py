"""The run JSON's results summary: KPI tiles, gate sentences, verdict detail and stage cards."""
import json
from dataclasses import replace

from src.api.results_rows import gate_lines, kpi_tiles
from src.api.run_detail import running_placeholder
from src.ui.gate_text import gate_sentence
from src.ui.presenters import sizing_summary
from src.ui.results_summary import parts_cost_text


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
