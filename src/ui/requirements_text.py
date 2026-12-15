"""A requirement as the form words it, and the diff between two requirement sets (Streamlit-free)."""
from typing import Any

from src.schemas.requirements import OperationalRequirements
from src.ui.plain_labels import CHOICE_LABELS, FIELD_LABELS, choice_label


def value_text(field: str, value: Any) -> str:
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
    return tuple((label, value_text(field, getattr(old, field)), value_text(field, getattr(new, field)))
                 for field, label in FIELD_LABELS.items()
                 if hasattr(old, field) and getattr(old, field) != getattr(new, field))
