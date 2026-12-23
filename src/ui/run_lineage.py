"""Where a run came from, in words: the copy Streamlit's history table and the web run list share (no Streamlit).

The parent run is named by the caller: "#N" in Streamlit (the run's place in the session), "run <id>" on the web.
"""

from dataclasses import dataclass
from typing import Any, Final, Literal, Mapping, Optional

from src.schemas.state import RunLineage
from src.ui.agent_service import AgentRunView
from src.ui.change_format import approved_knobs, change_rows, change_text
from src.ui.depth_rules import run_depth_of
from src.ui.requirements_text import requirements_diff
from src.ui.run_folder import OriginRecord

SOURCE_WORDS: Final[dict[str, str]] = {"option": "option", "chat": "chat", "manual": "edited"}
FIRST_RUN: Final[str] = "first run"
FROM_DESCRIPTION: Final[str] = "from description"
FIRST_FROM_DESCRIPTION: Final[str] = "first run (from a description)"
FROM_EXAMPLE: Final[str] = "form: started from an example"
FORM_FROM_RUN: Final[str] = "form (from run {run_id})"
RERUN_FROM_RUN: Final[str] = "re-run (from run {run_id})"
NO_CHANGE: Final[str] = "no change"
CHANGE_NOT_RECORDED: Final[str] = "change not recorded"
INPUTS_NOT_RECORDED: Final[str] = "inputs not recorded"
KIT_CHANGED: Final[str] = "kit settings changed"
DEPTH_NOT_RECORDED: Final[str] = "depth not recorded"
MAX_FORM_CHANGES: Final[int] = 3  # a form run's Change cell lists this many changes, then "and N more"


@dataclass(frozen=True)
class RunOrigin:
    kind: Literal["form", "description", "rerun"]
    form_parent_run_id: Optional[str] = None  # the run whose inputs the form showed when Design was pressed


def run_ref(run_id: str) -> str:
    """How the web names a parent run."""
    return f"run {run_id}"


def lineage_label_text(label: str, parent_run_id: str, change_source: Optional[str]) -> str:
    """The change as its stored label, for a parent that is not at hand."""
    flat = " ".join(label.split())
    source = SOURCE_WORDS.get(change_source) if change_source is not None else None
    return f"{flat} (from run {parent_run_id}, {source})" if source else f"{flat} (from run {parent_run_id})"


def lineage_text(lineage: RunLineage, parent: Optional[AgentRunView], parent_ref: str,
                 parent_knobs: Optional[Mapping[str, float]] = None) -> str:
    """The change worded against the parent run (and that the kit settings changed with it: a kit-only change's label
    already says so); its stored label when the parent is not at hand. A knob is compared with its value in
    `parent_knobs`, else with its default. The web gives the knobs approved on the parent, which its re-runs keep;
    Streamlit's start at the defaults, as its review panel says."""
    if parent is None:
        return lineage_label_text(lineage.change_set.label, lineage.parent_run_id, lineage.change_source)
    source = SOURCE_WORDS[lineage.change_source]
    changes = change_rows(lineage.change_set, parent, parent_knobs)
    kit = f"; {KIT_CHANGED}" if lineage.fabrication_changes and changes else ""
    change = change_text(lineage.change_set, parent, plain=True, knobs=parent_knobs)
    return f"{change}{kit} (from {parent_ref}, {source})"


def other_input_changes(old: AgentRunView, new: AgentRunView) -> tuple[str, ...]:
    """The inputs besides the requirements that differ, as words: assumptions, kit settings, depth. A run that does not
    say its depth (an older run) reads DEPTH_NOT_RECORDED, so an unknown depth is never passed off as no change."""
    old_depth, new_depth = run_depth_of(old), run_depth_of(new)
    depth_text = DEPTH_NOT_RECORDED if old_depth is None or new_depth is None else \
        ("depth changed" if old_depth != new_depth else None)
    return tuple(text for text in (
        "design assumptions changed" if old.design_assumptions != new.design_assumptions else None,
        KIT_CHANGED if old.fabrication != new.fabrication else None,
        depth_text) if text is not None)


def form_diff(parent: AgentRunView, view: AgentRunView) -> str:
    """Every input that differs, as words (the first MAX_FORM_CHANGES, then a count); NO_CHANGE only when all of them
    match."""
    assert parent.requirements is not None and view.requirements is not None
    parts = [f"{label} {old} → {new}" for label, old, new in requirements_diff(parent.requirements,
                                                                                view.requirements)]
    parts.extend(other_input_changes(parent, view))
    hidden = len(parts) - MAX_FORM_CHANGES
    shown = "; ".join(parts[:MAX_FORM_CHANGES])
    return f"{shown} and {hidden} more" if hidden > 0 else (shown or NO_CHANGE)


def form_text(view: AgentRunView, parent: Optional[AgentRunView], parent_ref: str) -> str:
    """A form run's change: what differs from the run whose inputs the form showed."""
    if parent is None:
        return FROM_EXAMPLE
    source = f"(from {parent_ref})"
    if parent.requirements is None or view.requirements is None:
        return f"form: {INPUTS_NOT_RECORDED} {source}"
    return f"form: {form_diff(parent, view)} {source}"


def parent_run_id_of(view: AgentRunView, origin: Optional[OriginRecord]) -> Optional[str]:
    """The run this one came from: the lineage's parent, else the origin's."""
    if view.lineage is not None:
        return view.lineage.parent_run_id
    return origin.parent_run_id if origin is not None else None


def _origin_text(origin: Optional[OriginRecord]) -> Optional[str]:
    """How a run was started, from origin.json; None when there is no origin, or a form or re-run names no parent."""
    if origin is None:
        return None
    if origin.kind == "description":
        return FROM_DESCRIPTION
    if origin.parent_run_id is None:
        return None
    template = FORM_FROM_RUN if origin.kind == "form" else RERUN_FROM_RUN
    return template.format(run_id=origin.parent_run_id)


def listing_change_text(lineage: Optional[Mapping[str, Any]], origin: Optional[OriginRecord]) -> Optional[str]:
    """A list row's change, from the raw summary lineage (a stored label, nothing recomputed), else the origin."""
    if lineage is not None:
        parent, change_set = lineage.get("parent_run_id"), lineage.get("change_set")
        label = change_set.get("label") if isinstance(change_set, dict) else None
        if isinstance(parent, str) and isinstance(label, str):
            return lineage_label_text(label, parent, lineage.get("change_source"))
    return _origin_text(origin)


def detail_change_text(view: AgentRunView, origin: Optional[OriginRecord],
                       parent: Optional[AgentRunView]) -> Optional[str]:
    """A run page's change, worded against the parent when it is loaded."""
    if view.lineage is not None:
        return lineage_text(view.lineage, parent, run_ref(view.lineage.parent_run_id),
                            None if parent is None else approved_knobs(parent))
    if origin is not None and origin.kind == "form" and origin.parent_run_id is not None and parent is not None:
        return form_text(view, parent, run_ref(origin.parent_run_id))
    return _origin_text(origin)
