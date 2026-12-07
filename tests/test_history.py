"""The design history table: each run compared with the run it came from (UI improvements, Task 13)."""
from dataclasses import replace

import pytest

from src import pipeline
from src.schemas.changes import ChangeSet
from src.schemas.state import RunLineage
from src.ui.agent_service import AgentRunView
from src.ui.history import EMPTY_CELL, RunOrigin, history_rows, requirements_diff
from src.ui.results_summary import time_on_station_text, verdict
from tests.reference_designs import G1_ELECTRIC_FW, G2_ELECTRIC_VTOL, REQ_FAILED

QUICK_STAGES = {"aero_cad": False, "sitl": False}
EMPTY_CHANGE = ChangeSet.model_validate({"label": "none", "requirements": {}, "assumptions": {}, "knobs": {}})


@pytest.fixture(scope="module")
def run_view(tmp_path_factory: pytest.TempPathFactory) -> AgentRunView:
    root = tmp_path_factory.mktemp("history")
    run = pipeline.run_design(G1_ELECTRIC_FW, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)
    return AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW, sizing=run.sizing, bom=run.bom,
                        run_stages=QUICK_STAGES)


@pytest.fixture(scope="module")
def hybrid_view(tmp_path_factory: pytest.TempPathFactory) -> AgentRunView:
    root = tmp_path_factory.mktemp("history_hybrid")
    req = G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0})
    run = pipeline.run_design(req, outputs_root=root / "o", db_path=root / "c.db", with_aero_cad=False)
    return AgentRunView("converged", run_id="h1", requirements=req, sizing=run.sizing, bom=run.bom,
                        run_stages=QUICK_STAGES)


@pytest.fixture(scope="module")
def refused_view() -> AgentRunView:
    gate = {"name": "pipeline", "passed": False, "status": "fail", "detail": "sizing failed: spiral",
            "failure_kind": "mass_spiral"}
    return AgentRunView("not_converged", run_id="r1", requirements=REQ_FAILED, gates=(gate,))


def test_requirements_diff_uses_form_labels() -> None:
    new = G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 8.0})
    assert requirements_diff(G1_ELECTRIC_FW, new) == (("Endurance (h)", "2", "8"),)


def test_requirements_diff_words_choices_plainly() -> None:
    new = G1_ELECTRIC_FW.model_copy(update={"propulsion_type": "series_hybrid"})
    assert requirements_diff(G1_ELECTRIC_FW, new) == (("Propulsion", "auto", "series hybrid"),)


def test_history_rows_compare_each_run_with_its_own_parent(run_view: AgentRunView, hybrid_view: AgentRunView) -> None:
    change = ChangeSet.model_validate({"label": "x", "requirements": {"endurance_hours": 8.0},
                                       "assumptions": {}, "knobs": {}})
    child = replace(hybrid_view, run_id="b", lineage=RunLineage(parent_run_id="a", change_set=change,
                                                                change_source="manual"))
    rows = history_rows([replace(run_view, run_id="a"), child], {})
    assert rows[0]["Change (from run)"] == "first run" and rows[0]["#"] == "1"
    assert rows[1]["Change (from run)"] == "Endurance (h) 2 → 8 (from #1, edited)"
    assert rows[1]["Depth"] == "Quick" and rows[1]["Result"] == "Works"
    assert rows[1]["Weight"].endswith(" kg") and rows[1]["Time on station"].endswith("reserve")


def test_a_form_run_reads_its_diff_against_the_inputs_it_started_from(run_view: AgentRunView) -> None:
    second = replace(run_view, run_id="b", requirements=run_view.requirements.model_copy(
        update={"combat_radius_km": 30.0}))
    rows = history_rows([replace(run_view, run_id="a"), second], {"b": RunOrigin("form", "a")})
    assert rows[1]["Change (from run)"] == "form: Range: radius from base (km) 15 → 30 (from #1)"


def test_a_form_run_with_the_same_inputs_says_no_change(run_view: AgentRunView) -> None:
    rows = history_rows([replace(run_view, run_id="a"), replace(run_view, run_id="b")], {"b": RunOrigin("form", "a")})
    assert rows[1]["Change (from run)"] == "form: no change (from #1)"


def test_a_form_run_without_a_parent_reads_example_inputs(run_view: AgentRunView) -> None:
    rows = history_rows([run_view], {"r1": RunOrigin("form")})
    assert rows[0]["Change (from run)"] == "form: example inputs"


def test_the_figures_are_the_summarys_own(run_view: AgentRunView) -> None:
    (row,) = history_rows([run_view], {})
    assert row["Time on station"] == time_on_station_text(run_view)
    assert row["Result"] == "Works" and verdict(run_view).kind == "works"
    assert row["Weight"] == f"{run_view.sizing.mtow_kg:.1f} kg"


def test_an_unstamped_run_has_unknown_depth(run_view: AgentRunView) -> None:
    (row,) = history_rows([replace(run_view, run_stages=None)], {})
    assert row["Depth"] == "unknown"


def test_history_rows_read_plainly_for_odd_runs(run_view: AgentRunView, refused_view: AgentRunView) -> None:
    orphan = replace(run_view, run_id="c", lineage=RunLineage(parent_run_id="gone", change_set=EMPTY_CHANGE,
                                                              change_source="option"))
    rows = history_rows([refused_view, orphan], {"r1": RunOrigin("description")})
    assert rows[0]["Change (from run)"] == "from description" and rows[0]["Weight"] == EMPTY_CELL
    assert "gone" in rows[1]["Change (from run)"] and rows[1]["Result"] == "Works"
