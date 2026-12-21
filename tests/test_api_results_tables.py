"""The run JSON's Streamlit-parity tables and texts: CD0 correction, critic iterations, electrical, chart text."""
import json
from dataclasses import replace

from src.api.results_rows import (CRITIC_COLUMNS, QUANTITY_COLUMNS, avionics_notes, critic_iteration_rows,
                                  electrical_tables, file_size_text, mass_item_label, mass_text)
from src.api.tables import pairs
from src.schemas.knobs import CD0_CORRECTION_KEY
from src.ui.electrical_presenters import avionics_note_lines, link_budget_rows, power_module_gap_of
from src.ui.presenters import sizing_summary
from src.ui.results_summary import critic_note
from src.ui.run_folder import load_run_view
from tests.api_helpers import copy_run, edit_summary

HOSTILE = "<img src=x onerror=alert(1)>"


def test_the_sizing_table_shows_a_booked_cd0_correction(quick_run):
    client, run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"{run_id}-cd0")
    edit_summary(copy, final_overrides={CD0_CORRECTION_KEY: 0.01})
    view, body = load_run_view(copy), client.get(f"/api/runs/{copy.name}").json()
    assert body["tables"]["sizing"] == pairs(sizing_summary(view.sizing, 0.01)) != pairs(sizing_summary(view.sizing))


def test_critic_iterations_match_streamlits_table(quick_run):
    client, run_id, run_dir = quick_run
    log = json.loads((run_dir / "critic_log.json").read_text())
    critic = client.get(f"/api/runs/{run_id}").json()["tables"]["critic_iterations"]
    assert critic["columns"] == ["Iteration", "Failed gates", "Changes", "Summary"]
    assert critic["rows"] == [[str(e["iteration"]), ", ".join(e["failed"]) or "-", "; ".join(e["changes"]) or "-",
                               e.get("summary", "")] for e in log]


def test_critic_rows_fill_missing_fields_like_streamlit():
    rows = critic_iteration_rows([{"iteration": 2, "failed": ["reserve", "flutter"], "changes": ["a", "b"],
                                   "summary": "s"}, {}])
    assert CRITIC_COLUMNS == ("Iteration", "Failed gates", "Changes", "Summary")
    assert rows == [{"Iteration": "2", "Failed gates": "reserve, flutter", "Changes": "a; b", "Summary": "s"},
                    {"Iteration": "", "Failed gates": "-", "Changes": "-", "Summary": ""}]


def test_the_electrical_tables_follow_the_streamlit_panel(quick_run):
    client, run_id, run_dir = quick_run
    view, body = load_run_view(run_dir), client.get(f"/api/runs/{run_id}").json()
    assert body["tables"]["link_budget"] == pairs(link_budget_rows(view.requirements, view.sizing.avionics_set),
                                                  QUANTITY_COLUMNS) and QUANTITY_COLUMNS == ("Quantity", "Value")
    assert body["tables"]["power_budget"]["rows"] and body["tables"]["wiring_pod"]["columns"] == ["Quantity", "Value"]
    assert body["texts"]["avionics_notes"] == avionics_note_lines(
        view.bom, view.sizing.regulated_rails, view.cost, power_module_gap=power_module_gap_of(view.sizing))


def test_a_run_without_a_parts_list_has_no_electrical_tables(quick_view):
    assert set(electrical_tables(replace(quick_view, bom=None)).values()) == {None}
    assert avionics_notes(replace(quick_view, bom=None)) is None


def test_chart_items_carry_display_text(quick_run):
    client, run_id, _ = quick_run
    body = client.get(f"/api/runs/{run_id}").json()
    assert all(i["mass_text"] == f"{i['mass_kg']:.2f} kg" and i["label"] for i in body["charts"]["mass_budget"])
    rows = {row[0]: row[1] for row in body["tables"]["cost_summary"]["rows"]}
    assert all(g["cost_text"] == rows[g["label"]] for g in body["charts"]["cost_by_group"])
    assert all("priced_low_usd" in g and "priced_high_usd" in g for g in body["charts"]["cost_by_group"])


def test_texts_carry_cost_warnings_and_the_critic_note(quick_run):
    client, run_id, run_dir = quick_run
    view, texts = load_run_view(run_dir), client.get(f"/api/runs/{run_id}").json()["texts"]
    assert texts["cost_warnings"] == list(view.cost.warnings)
    assert texts["critic_note"] == critic_note(view)
    assert "rc_loss" in texts and "avionics_notes" in texts


def test_hostile_text_in_a_cost_warning_comes_back_verbatim(quick_view):
    from src.api.run_detail import _texts
    cost = quick_view.cost.model_copy(update={"warnings": [HOSTILE]})
    assert _texts(replace(quick_view, cost=cost))["cost_warnings"] == [HOSTILE]


def test_file_size_text_reads_like_a_file_manager():
    assert [file_size_text(n) for n in (512, 1536, 5 * 1024**2)] == ["512 B", "1.5 kB", "5.0 MB"]


def test_item_labels_and_mass_text():
    assert mass_item_label("battery_pack") == "Battery pack" and mass_text(1.234) == "1.23 kg"


def test_every_file_entry_carries_size_text(quick_run):
    client, run_id, _ = quick_run
    files = client.get(f"/api/runs/{run_id}").json()["files"]
    assert files and all(f["size_text"] == file_size_text(f["size_bytes"]) for f in files)


def test_a_malformed_critic_entry_gives_safe_strings_and_a_warning(caplog):
    rows = critic_iteration_rows([{"iteration": 1, "failed": None, "changes": [1, "ok"]},
                                  {"iteration": 2, "failed": "reserve", "changes": [None]}])
    assert rows == [{"Iteration": "1", "Failed gates": "-", "Changes": "ok", "Summary": ""},
                    {"Iteration": "2", "Failed gates": "-", "Changes": "-", "Summary": ""}]
    assert "critic" in caplog.text.lower()


def test_a_run_with_a_bad_critic_entry_still_returns_the_run(quick_run):
    client, run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"{run_id}-badcritic")
    log = json.loads((copy / "critic_log.json").read_text())
    log[0] = {**log[0], "failed": None, "changes": [1, {"x": 2}]}
    (copy / "critic_log.json").write_text(json.dumps(log))
    response = client.get(f"/api/runs/{copy.name}")
    assert response.status_code == 200
    assert response.json()["tables"]["critic_iterations"]["rows"][0][1:3] == ["-", "-"]
