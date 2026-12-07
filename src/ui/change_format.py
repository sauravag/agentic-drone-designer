"""How a proposed change reads as text (shared by the option cards, the chat panel and the results summary)."""
from src.agent.report import inline
from src.schemas.changes import ChangeSet
from src.ui.agent_service import AgentRunView


def change_text(change: ChangeSet, view: AgentRunView, plain: bool = False) -> str:
    """'Endurance (h) 6 → 3.2' for every field the change actually moves; else the label, escaped for markdown
    unless `plain` (for widgets that show text verbatim, such as st.dataframe)."""
    rows = change.describe(view.requirements, view.design_assumptions) if view.requirements else []
    fallback = " ".join(change.label.split()) if plain else inline(change.label)
    return "; ".join(f"{label} {old} → {new}" for label, old, new in rows) or fallback
