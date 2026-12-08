"""How a proposed change reads as text (shared by the option cards, the chat panel, the edit panel, the history and
the results summary): the UI's plain labels and value words (`plain_labels`), never the report's."""
from src.agent.report import inline
from src.schemas.changes import ChangeSet
from src.ui.agent_service import AgentRunView
from src.ui.plain_labels import CHANGE_LABELS, CHANGE_WORDS


def change_rows(change: ChangeSet, view: AgentRunView) -> list[tuple[str, str, str]]:
    """(plain label, old, new) for every field the change actually moves on `view`; empty without requirements."""
    if view.requirements is None:
        return []
    return change.describe(view.requirements, view.design_assumptions, labels=CHANGE_LABELS, words=CHANGE_WORDS)


def change_text(change: ChangeSet, view: AgentRunView, plain: bool = False) -> str:
    """'Endurance (h) 6 → 3.2' for every field the change actually moves; else the label, escaped for markdown
    unless `plain` (for widgets that show text verbatim, such as st.dataframe)."""
    fallback = " ".join(change.label.split()) if plain else inline(change.label)
    return "; ".join(f"{label} {old} → {new}" for label, old, new in change_rows(change, view)) or fallback
