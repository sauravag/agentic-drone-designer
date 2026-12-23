"""Laser kit settings panel: the bed, sheet and tube stock, and the structural allowables, edited in the web form.

Session state is the store, in display units (mm for lengths, MPa for stresses; everything else in the model's own
unit): one `fab_<field>` key per scalar FabricationSettings field, plus the sheet and tube tables, the rod list and
the D-box sheet ladder.
The scalar inputs are generated from the model's fields (label from the description, bounds from the constraints),
so a new field appears here without editing this file. A loaded or re-run design is queued with `restore` and
copied into the widgets at the start of the next render, before they are drawn.
"""

from typing import Final, Optional

import streamlit as st

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.ui.kit_form import (ADVANCED_CAPTION, ADVANCED_TITLE, CORE_LABELS, DBOX_HELP, DBOX_LABEL, KIT_CAPTION,
                             RODS_HELP, RODS_LABEL, SCALAR_FIELDS, SHEET_HELP, SHEETS_TITLE, TUBE_HELP, TUBES_TITLE,
                             build_settings, dbox_text, display_values, field_help, field_label, is_whole,
                             rods_text, sheet_rows, tube_rows)
from src.ui.kit_form import as_shown as _as_shown
from src.ui.kit_form import bounds as _bounds
from src.ui.kit_form import step as _step

KEY_PREFIX: Final[str] = "fab_"
RESET_KEY: Final[str] = "reset_fabrication"
SHEETS_KEY: Final[str] = "fab_sheets_rows"  # the sheet table as last edited (display units)
TUBES_KEY: Final[str] = "fab_tubes_rows"
RODS_KEY: Final[str] = "fab_rods_mm"
DBOX_KEY: Final[str] = "fab_dbox_sheets_mm"
SHEETS_SOURCE_KEY: Final[str] = "fab_sheets_source"  # the rows the editor was seeded with
TUBES_SOURCE_KEY: Final[str] = "fab_tubes_source"
TABLE_VERSION_KEY: Final[str] = "fab_table_version"  # bumped to make the data editors forget their edits
PENDING_KEY: Final[str] = "fab_pending"
FORMAT: Final[str] = "%g"
INT_FORMAT: Final[str] = "%d"
ADVANCED_COLUMNS: Final[int] = 2
CORE_COLUMNS: Final[int] = 4


# ------------------------------------------------------------------ state ---
def _key(name: str) -> str:
    return f"{KEY_PREFIX}{name}"


def _load(settings: FabricationSettings) -> None:
    """Copy `settings` into the widgets' keys; the data editors restart from the new rows."""
    for name, value in display_values(settings).items():
        st.session_state[_key(name)] = value
    sheets, tubes = sheet_rows(settings), tube_rows(settings)
    st.session_state.update({SHEETS_SOURCE_KEY: sheets, SHEETS_KEY: sheets, TUBES_SOURCE_KEY: tubes,
                             TUBES_KEY: tubes, RODS_KEY: rods_text(settings), DBOX_KEY: dbox_text(settings),
                             TABLE_VERSION_KEY: st.session_state.get(TABLE_VERSION_KEY, 0) + 1})


def _init_state() -> None:
    if _key(SCALAR_FIELDS[0]) not in st.session_state:
        _load(DEFAULT_FABRICATION)


def _reset() -> None:
    """on_click callback: runs before widgets are instantiated, so the keys may be reassigned."""
    st.session_state.pop(PENDING_KEY, None)  # a queued design must not win over an explicit reset
    _load(DEFAULT_FABRICATION)


def current_fabrication() -> tuple[Optional[FabricationSettings], list[str]]:
    """The panel's values as validated settings, or (None, messages) when anything is invalid."""
    _init_state()
    values = {name: st.session_state[_key(name)] for name in SCALAR_FIELDS}
    return build_settings(values, st.session_state[SHEETS_KEY], st.session_state[TUBES_KEY],
                          st.session_state[RODS_KEY], st.session_state[DBOX_KEY])


def restore(settings: FabricationSettings) -> bool:
    """Show a loaded or re-run design's own settings in the panel (applied at the next render).

    True when they were queued, i.e. the panel holds something else; the caller reruns when it can."""
    current = current_fabrication()[0]
    if current is not None and _as_shown(current) == _as_shown(settings):
        return False
    st.session_state[PENDING_KEY] = settings
    return True


def shows(settings: FabricationSettings) -> bool:
    """True when the panel holds `settings` (counting a design queued for the next render as already shown)."""
    shown = st.session_state.get(PENDING_KEY)
    if shown is None:
        shown = current_fabrication()[0]
    return shown is not None and _as_shown(shown) == _as_shown(settings)


def _apply_pending() -> None:
    pending: Optional[FabricationSettings] = st.session_state.pop(PENDING_KEY, None)
    if pending is not None:
        _load(pending)


# ---------------------------------------------------------------- widgets ---
def _number(name: str) -> None:
    low, high = _bounds(name)
    st.number_input(field_label(name), min_value=low, max_value=high, step=_step(name),
                    format=INT_FORMAT if is_whole(name) else FORMAT, key=_key(name), help=field_help(name))


def _bed_inputs() -> None:
    for column, name in zip(st.columns(CORE_COLUMNS), CORE_LABELS):
        with column:
            _number(name)


def _table(title: str, help_text: str, source_key: str, value_key: str, editor_key: str) -> None:
    st.markdown(f"**{title}**", help=help_text)
    edited = st.data_editor(st.session_state[source_key], key=editor_key, num_rows="dynamic", hide_index=True,
                            width="stretch")
    # a list in gives a list out; a DataFrame (older Streamlit, or a frame in session state) gives a frame
    st.session_state[value_key] = edited.to_dict("records") if hasattr(edited, "to_dict") else list(edited)


def _stock_tables() -> None:
    version = st.session_state[TABLE_VERSION_KEY]
    sheets_col, tubes_col = st.columns(2)
    with sheets_col:
        _table(SHEETS_TITLE, SHEET_HELP, SHEETS_SOURCE_KEY, SHEETS_KEY, f"fab_sheets_editor_{version}")
    with tubes_col:
        _table(TUBES_TITLE, TUBE_HELP, TUBES_SOURCE_KEY, TUBES_KEY, f"fab_tubes_editor_{version}")
    st.text_input(RODS_LABEL, key=RODS_KEY, help=RODS_HELP)
    st.text_input(DBOX_LABEL, key=DBOX_KEY, help=DBOX_HELP)


def _advanced_inputs() -> None:
    st.caption(ADVANCED_CAPTION)
    names = [n for n in SCALAR_FIELDS if n not in CORE_LABELS]
    for offset, column in enumerate(st.columns(ADVANCED_COLUMNS)):
        with column:
            for name in names[offset::ADVANCED_COLUMNS]:
                _number(name)


def render_fabrication_panel() -> None:
    """Draws into the current container (the Advanced section's second tab); it has no expander of its own."""
    _init_state()
    _apply_pending()
    st.caption(f"{KIT_CAPTION}; they apply to both forms.")
    _bed_inputs()
    _stock_tables()
    with st.popover(ADVANCED_TITLE):  # secondary: a popover keeps it out of the way
        _advanced_inputs()
    st.button("Reset to defaults", key=RESET_KEY, on_click=_reset)
    for message in current_fabrication()[1]:
        st.error(message)
