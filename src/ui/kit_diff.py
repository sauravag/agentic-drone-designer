"""What differs between two sets of laser kit settings, in the panel's words and units (Streamlit-free).

Every figure is shown to the panel's 12 significant digits, so settings differ exactly when this lists a row.
"""

from collections import Counter
from typing import Any

from src.schemas.fabrication import FabricationSettings
from src.ui.kit_form import MM, SIGNIFICANT_DIGITS, TABLE_FIELDS, display_values, field_label


def _num(value: float) -> str:
    return f"{value:.{SIGNIFICANT_DIGITS}g}"


def _sheet_entry(sheet: Any) -> str:
    return (f"{sheet.name} ({_num(sheet.thickness_m / MM)} mm, {_num(sheet.density_kg_m3)} kg/m3: "
            f"{', '.join(sheet.families)})")


def _tube_entry(tube: Any) -> str:
    return f"{_num(tube.od_m / MM)} × {_num(tube.id_m / MM)} mm"


def _mm_entries(values_m: tuple[float, ...]) -> list[str]:
    return [f"{_num(v / MM)} mm" for v in values_m]


def _entries(settings: FabricationSettings, name: str) -> list[str]:
    value = getattr(settings, name)
    if name == "sheets":
        return [_sheet_entry(s) for s in value]
    return [_tube_entry(t) for t in value] if name == "tubes" else _mm_entries(value)


def _count(entries: list[str]) -> str:
    return f"{len(entries)} {'entry' if len(entries) == 1 else 'entries'}"


def _table_diff(label: str, old: list[str], new: list[str]) -> tuple[str, str, str]:
    added = list((Counter(new) - Counter(old)).elements())
    removed = list((Counter(old) - Counter(new)).elements())
    parts = [text for text in (f"added {', '.join(added)}" if added else "",
                               f"removed {', '.join(removed)}" if removed else "") if text]
    return label, _count(old), f"{_count(new)}: {'; '.join(parts) or 'reordered'}"


def kit_diff(old: FabricationSettings, new: FabricationSettings) -> list[tuple[str, str, str]]:
    """(label, old, new) for each setting that differs as the panel shows it, in field order; a table or list says
    which entries were added or removed."""
    before, after = display_values(old), display_values(new)
    rows: list[tuple[str, str, str]] = []
    for name in FabricationSettings.model_fields:
        if name in TABLE_FIELDS:
            old_entries, new_entries = _entries(old, name), _entries(new, name)
            if old_entries != new_entries:
                rows.append(_table_diff(field_label(name), old_entries, new_entries))
        elif before[name] != after[name]:
            rows.append((field_label(name), _num(before[name]), _num(after[name])))
    return rows
