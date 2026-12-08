"""The design history: every run of the session as one row of a comparison table, each run compared with the run it
came from (spec "Step 2"). Every figure comes from the helpers the results summary uses, so the two cannot disagree.

Session key `run_origins` (run_id -> RunOrigin) records how a run was started when its lineage does not say: a form
run remembers which run's inputs the form showed when Design was pressed.
"""

from dataclasses import dataclass
from typing import Any, Final, Literal, Mapping, Optional, Sequence

import streamlit as st

from src.agent.report import inline
from src.schemas.requirements import OperationalRequirements
from src.ui import fabrication_panel, finish_line, form_sync
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_text
from src.ui.plain_labels import CHOICE_LABELS, FIELD_LABELS
from src.ui.review_widgets import choice_label
from src.ui.results_summary import (VERDICT_LABELS, parts_cost_text, run_number, time_on_station_text, verdict,
                                    weight_text)
from src.ui.run_depth import RESULT_DEPTH_LABELS, run_depth_of
from src.ui.session_keys import LAST_RUN_KEY, PENDING_KEY, RUNS_KEY

ORIGINS_KEY: Final = "run_origins"  # session: dict[run_id, RunOrigin]
SOURCE_WORDS: Final[dict[str, str]] = {"option": "option", "chat": "chat", "manual": "edited"}
EMPTY_CELL: Final[str] = "–"
UNKNOWN_DEPTH: Final[str] = "unknown"
FIRST_RUN: Final[str] = "first run"
FROM_DESCRIPTION: Final[str] = "from description"
FIRST_FROM_DESCRIPTION: Final[str] = "first run (from a description)"
FROM_EXAMPLE: Final[str] = "form: started from an example"
NO_CHANGE: Final[str] = "no change"
CHANGE_NOT_RECORDED: Final[str] = "change not recorded"
INPUTS_NOT_RECORDED: Final[str] = "inputs not recorded"
DEPTH_NOT_RECORDED: Final[str] = "depth not recorded"
MAX_FORM_CHANGES: Final[int] = 3  # a form run's Change cell lists this many changes, then "and N more"
COLUMNS: Final[tuple[str, ...]] = ("#", "Change (from run)", "Depth", "Result", "Weight", "Time on station", "Cost")
COLUMN_WIDTHS: Final[list[int]] = [1, 6, 2, 3, 2, 3, 4, 2]  # the seven columns, then the Open button


@dataclass(frozen=True)
class RunOrigin:
    kind: Literal["form", "description", "rerun"]
    form_parent_run_id: Optional[str] = None  # the run whose inputs the form showed when Design was pressed


def _value_text(field: str, value: Any) -> str:
    """A requirement as the form words it: plain choice words, `g` numbers, yes/no flags."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if field in CHOICE_LABELS or field == "group_constraint":
        return choice_label(field, "auto" if value is None else value)
    if value is None:
        return "default"
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def requirements_diff(old: OperationalRequirements,
                      new: OperationalRequirements) -> tuple[tuple[str, str, str], ...]:
    """(form label, old, new) for every input that differs, in the form's order."""
    return tuple((label, _value_text(field, getattr(old, field)), _value_text(field, getattr(new, field)))
                 for field, label in FIELD_LABELS.items()
                 if hasattr(old, field) and getattr(old, field) != getattr(new, field))


def _lineage_text(view: AgentRunView, runs: Sequence[AgentRunView]) -> str:
    lineage = view.lineage
    assert lineage is not None
    source = SOURCE_WORDS[lineage.change_source]
    parent = next((r for r in runs if r.run_id == lineage.parent_run_id), None)
    if parent is None:  # the parent is not in this session's history
        label = " ".join(lineage.change_set.label.split())
        return f"{label} (from run {lineage.parent_run_id}, {source})"
    number = run_number(runs, parent.run_id)
    return f"{change_text(lineage.change_set, parent, plain=True)} (from #{number}, {source})"


def _other_input_changes(old: AgentRunView, new: AgentRunView) -> tuple[str, ...]:
    """The inputs besides the requirements that differ, as words: assumptions, kit settings, depth. A run that does not
    say its depth (an older run) reads DEPTH_NOT_RECORDED, so an unknown depth is never passed off as no change."""
    old_depth, new_depth = run_depth_of(old), run_depth_of(new)
    depth_text = DEPTH_NOT_RECORDED if old_depth is None or new_depth is None else \
        ("depth changed" if old_depth != new_depth else None)
    return tuple(text for text in (
        "design assumptions changed" if old.design_assumptions != new.design_assumptions else None,
        "kit settings changed" if old.fabrication != new.fabrication else None,
        depth_text) if text is not None)


def _form_diff(parent: AgentRunView, view: AgentRunView) -> str:
    """Every input that differs, as words (the first MAX_FORM_CHANGES, then a count); NO_CHANGE only when all of them
    match."""
    assert parent.requirements is not None and view.requirements is not None
    parts = [f"{label} {old} → {new}" for label, old, new in requirements_diff(parent.requirements,
                                                                                view.requirements)]
    parts.extend(_other_input_changes(parent, view))
    hidden = len(parts) - MAX_FORM_CHANGES
    shown = "; ".join(parts[:MAX_FORM_CHANGES])
    return f"{shown} and {hidden} more" if hidden > 0 else (shown or NO_CHANGE)


def _form_text(view: AgentRunView, parent_id: Optional[str], runs: Sequence[AgentRunView]) -> str:
    parent = next((r for r in runs if r.run_id == parent_id and r.run_id != view.run_id), None)
    if parent is None:
        return FROM_EXAMPLE
    source = f"(from #{run_number(runs, parent.run_id)})"
    if parent.requirements is None or view.requirements is None:
        return f"form: {INPUTS_NOT_RECORDED} {source}"
    return f"form: {_form_diff(parent, view)} {source}"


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
