"""How a proposed change reads as text (shared by the option cards, the chat panel, the edit panel, the history and
the results summary): the UI's plain labels and value words (`plain_labels`), never the report's."""
from typing import Mapping, Optional

from src.agent.report import inline
from src.schemas.changes import ChangeSet
from src.schemas.knobs import OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS
from src.ui.agent_service import AgentRunView
from src.ui.plain_labels import CHANGE_LABELS, CHANGE_WORDS


def approved_knobs(view: AgentRunView) -> dict[str, float]:
    """The solver knobs the user approved for `view`: those its own reviewed change set moved off their defaults (a
    value outside the bounds, from a damaged file, does not count)."""
    if view.lineage is None:
        return {}
    knobs = view.lineage.change_set.knobs.model_dump(exclude_none=True)
    return {name: value for name, value in knobs.items()
            if value != OVERRIDE_DEFAULTS[name] and OVERRIDE_BOUNDS[name][0] <= value <= OVERRIDE_BOUNDS[name][1]}


def change_rows(change: ChangeSet, view: AgentRunView,
                knobs: Optional[Mapping[str, float]] = None) -> list[tuple[str, str, str]]:
    """(plain label, old, new) for every field the change actually moves on `view`; empty without requirements. A knob
    is compared with its value in `knobs` (such as `approved_knobs`), else with its default."""
    if view.requirements is None:
        return []
    return change.describe(view.requirements, view.design_assumptions, knobs, labels=CHANGE_LABELS, words=CHANGE_WORDS)


def change_text(change: ChangeSet, view: AgentRunView, plain: bool = False,
                knobs: Optional[Mapping[str, float]] = None) -> str:
    """'Endurance (h) 6 → 3.2' for every field the change actually moves; else the label, escaped for markdown
    unless `plain` (for widgets that show text verbatim, such as st.dataframe)."""
    fallback = " ".join(change.label.split()) if plain else inline(change.label)
    return "; ".join(f"{label} {old} → {new}" for label, old, new in change_rows(change, view, knobs)) or fallback
