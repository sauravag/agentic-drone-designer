"""The design history: every run of the session as one row of a comparison table, each run compared with the run it
came from (spec "Step 2"). Every figure comes from the helpers the results summary uses, so the two cannot disagree.

Session key `run_origins` (run_id -> RunOrigin) records how a run was started when its lineage does not say: a form
run remembers which run's inputs the form showed when Design was pressed.
"""

from typing import Final, Mapping, Optional, Sequence

import streamlit as st

from src.agent.report import inline
from src.ui import fabrication_panel, finish_line, form_sync
from src.ui.agent_service import AgentRunView
from src.ui.requirements_text import requirements_diff, value_text  # noqa: F401 (re-exported)
from src.ui.results_summary import (VERDICT_LABELS, parts_cost_text, run_number, time_on_station_text, verdict,
                                    weight_text)
from src.ui.run_depth import RESULT_DEPTH_LABELS, run_depth_of
from src.ui.run_lineage import (CHANGE_NOT_RECORDED, FIRST_FROM_DESCRIPTION, FIRST_RUN, FROM_DESCRIPTION,  # noqa: F401
                                RunOrigin, form_text, lineage_text)
from src.ui.session_keys import LAST_RUN_KEY, PENDING_KEY, RUNS_KEY

ORIGINS_KEY: Final = "run_origins"  # session: dict[run_id, RunOrigin]
EMPTY_CELL: Final[str] = "–"
UNKNOWN_DEPTH: Final[str] = "unknown"
COLUMNS: Final[tuple[str, ...]] = ("#", "Change (from run)", "Depth", "Result", "Weight", "Time on station", "Cost")
COLUMN_WIDTHS: Final[list[int]] = [1, 6, 2, 3, 2, 3, 4, 2]  # the seven columns, then the Open button


def _lineage_text(view: AgentRunView, runs: Sequence[AgentRunView]) -> str:
    lineage = view.lineage
    assert lineage is not None
    parent = next((r for r in runs if r.run_id == lineage.parent_run_id), None)
    # a parent that is not in this session's history reads "(from run <id>, ...)"
    return lineage_text(lineage, parent, "" if parent is None else f"#{run_number(runs, parent.run_id)}")


def _form_text(view: AgentRunView, parent_id: Optional[str], runs: Sequence[AgentRunView]) -> str:
    parent = next((r for r in runs if r.run_id == parent_id and r.run_id != view.run_id), None)
    return form_text(view, parent, "" if parent is None else f"#{run_number(runs, parent.run_id)}")


def _change_cell(view: AgentRunView, index: int, runs: Sequence[AgentRunView],
                 origins: Mapping[str, RunOrigin]) -> str:
    origin = origins.get(view.run_id or "")
    if view.lineage is not None:
        return _lineage_text(view, runs)
    if index == 0:  # the first run has nothing to compare with, however it was started
        return FIRST_FROM_DESCRIPTION if origin is not None and origin.kind == "description" else FIRST_RUN
    if origin is None:
        return CHANGE_NOT_RECORDED
    return FROM_DESCRIPTION if origin.kind == "description" else _form_text(view, origin.form_parent_run_id, runs)


def _depth_cell(view: AgentRunView) -> str:
    depth = run_depth_of(view)
    return UNKNOWN_DEPTH if depth is None else RESULT_DEPTH_LABELS[depth]


def history_rows(runs: Sequence[AgentRunView], origins: Mapping[str, RunOrigin]) -> list[dict[str, str]]:
    """One row per run, oldest first, columns as in COLUMNS. Text is plain (no markdown)."""
    return [{
        "#": str(index + 1),
        "Change (from run)": _change_cell(view, index, runs, origins),
        "Depth": _depth_cell(view),
        "Result": VERDICT_LABELS[verdict(view).kind],
        "Weight": weight_text(view) or EMPTY_CELL,
        "Time on station": time_on_station_text(view) or EMPTY_CELL,
        "Cost": parts_cost_text(view) or EMPTY_CELL,
    } for index, view in enumerate(runs)]


def open_run(view: AgentRunView) -> None:
    """on_click: show `view`, load its inputs into the form and clear the finish line of the run that just ended."""
    st.session_state[LAST_RUN_KEY] = view
    if view.has_design:
        fabrication_panel.restore(view.fabrication)  # applied by the rerun that follows the callback
    form_sync.load_inputs(view)
    st.session_state[PENDING_KEY] = None
    finish_line.start_run()


def render_history() -> None:
    """The session's runs as a table, oldest first; each row's Open button shows that run and loads its inputs."""
    runs: list[AgentRunView] = st.session_state.get(RUNS_KEY, [])
    if not runs:
        return
    with st.expander("Design history", expanded=len(runs) > 1):
        header = st.columns(COLUMN_WIDTHS)
        for column, name in zip(header, COLUMNS):
            column.markdown(f"**{name}**")
        rows = history_rows(runs, st.session_state.get(ORIGINS_KEY, {}))
        for view, row in zip(runs, rows):
            cells = st.columns(COLUMN_WIDTHS)
            for column, name in zip(cells, COLUMNS):
                column.markdown(inline(row[name]))
            cells[-1].button("Open", key=f"open_run_{view.run_id}", on_click=open_run, args=(view,))
