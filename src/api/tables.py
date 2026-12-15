"""Presenter rows as display strings for the browser: `{"columns": [...], "rows": [[...]]}`.

The presenters already round and format every figure; this module only prints what they return (decision 9)."""
from typing import Any, Mapping, Sequence


def cell_text(value: Any) -> str:
    """One display cell: None is blank, a bool reads yes/no, a number prints as given (no rounding here)."""
    if value is None:
        return ""
    if isinstance(value, bool):  # before int: bool is an int subclass
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value)


def table(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Columns are the first row's keys, in the presenter's order."""
    if not rows:
        return {"columns": [], "rows": []}
    columns: list[str] = list(rows[0])
    return {"columns": columns, "rows": [[cell_text(row.get(column)) for column in columns] for row in rows]}


def pairs(rows: Sequence[tuple[str, str]], columns: tuple[str, str] = ("Item", "Value")) -> dict[str, Any]:
    """(label, value) presenter pairs as a two-column table."""
    return {"columns": list(columns), "rows": [[cell_text(label), cell_text(value)] for label, value in rows]}
