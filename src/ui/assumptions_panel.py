"""Design assumptions panel: the designer's technology constants, edited in the web form.

Session state is the store (one `assume_<field>` key per DesignAssumptions field, in the model's own unit, no
hidden scaling); defaults come from DEFAULT_ASSUMPTIONS on first render.
"""

from typing import Final, Optional

import streamlit as st
from pydantic import ValidationError

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.ui.assumption_fields import ASSUMPTION_GROUP_HELP, ASSUMPTION_GROUPS

KEY_PREFIX: Final[str] = "assume_"
RESET_KEY: Final[str] = "reset_assumptions"
FORMAT: Final[str] = "%g"
STEP_FRACTION: Final[float] = 0.01
STEP_WIDE: Final[float] = 1.0

GROUPS: Final = ASSUMPTION_GROUPS
GROUP_HELP: Final = ASSUMPTION_GROUP_HELP
_FIELDS: Final[tuple[str, ...]] = tuple(f for fields in GROUPS.values() for f, _ in fields)


def _key(field: str) -> str:
    return f"{KEY_PREFIX}{field}"


def _init_state() -> None:
    for field in _FIELDS:
        st.session_state.setdefault(_key(field), float(getattr(DEFAULT_ASSUMPTIONS, field)))


def _reset() -> None:
    """on_click callback: runs before widgets are instantiated, so the keys may be reassigned."""
    for field in _FIELDS:
        st.session_state[_key(field)] = float(getattr(DEFAULT_ASSUMPTIONS, field))


def widget_values(assumptions: DesignAssumptions) -> dict[str, float]:
    """The `assume_<field>` session values that show `assumptions`."""
    return {_key(field): float(getattr(assumptions, field)) for field in _FIELDS}


def _step(field: str) -> float:
    return STEP_FRACTION if getattr(DEFAULT_ASSUMPTIONS, field) < STEP_WIDE else STEP_WIDE


def _number(field: str, label: str) -> None:
    info = DesignAssumptions.model_fields[field]
    bounds = {m.__class__.__name__: m for m in info.metadata}
    st.number_input(label, min_value=float(bounds["Ge"].ge), max_value=float(bounds["Le"].le), step=_step(field),
                    format=FORMAT, key=_key(field), help=info.description)


def current_assumptions() -> tuple[Optional[DesignAssumptions], list[str]]:
    """The panel's values as a validated model, or (None, messages) when any value is out of bounds."""
    _init_state()
    try:
        return DesignAssumptions(**{f: st.session_state[_key(f)] for f in _FIELDS}), []
    except ValidationError as exc:
        return None, [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]


def render_assumptions_panel() -> None:
    """Draws into the current container (the Advanced section's first tab); it has no expander of its own."""
    _init_state()
    st.caption("Technology constants the sizing chain uses. Defaults reproduce the standard results; they apply "
               "to both the description and the requirements forms.")
    for column, (title, fields) in zip(st.columns(len(GROUPS)), GROUPS.items()):
        with column:
            st.subheader(title, help=GROUP_HELP.get(title))
            for field, label in fields:
                _number(field, label)
    model, errors = current_assumptions()
    st.button("Reset to defaults", key=RESET_KEY, on_click=_reset)
    for message in errors:
        st.error(message)
    if model is not None and (changed := model.non_default()):
        st.caption("Non-default: " + ", ".join(f"{k} = {v[1]:g} (default {v[0]:g})" for k, v in changed.items()))
