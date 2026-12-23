"""The wording of improvement and closure options, and the explore copy. No Streamlit here: the web UI words options
through the same functions. `escape` is the text escape of the surface that shows the line (identity by default;
Streamlit passes `inline`). Every number shown comes from the explorer / solver, never from an LLM."""

import json
from typing import Any, Callable, Final, Mapping, Optional, Sequence

from src.agent.evaluator import fact_text, floor_note
from src.agent.explorer import TIME_BUDGET_REASON
from src.schemas.changes import ChangeSet
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_rows

Escape = Callable[[str], str]


def _plain(text: str) -> str:
    return text


CLOSURE_MODE: Final[str] = "closure"
CLOSING_HEADING: Final[str] = "Options that would close the design"
NONE_CLOSE_HEADING: Final[str] = "No single change closes the design (checked with sizing + catalog)"
NOT_CHECKED_TEXT: Final[str] = "not checked (ran out of time)"  # what a time-budget-cut option reads
NONE_EVALUATED_HEADING: Final[str] = "No option was checked"
CHECKED_NOTE: Final[str] = "checked with sizing + catalog only"
# Final review M2: the card whose result is the kit-closed evaluation is marked, without "only"
KIT_CLOSED_MARK: Final[str] = "kit-closed"
KIT_CHECKED_NOTE: Final[str] = "checked with sizing + catalog and the kit closure"
MINUS: Final[str] = "−"  # the typographic minus for mass savings
SAVING_DECIMALS: Final[int] = 1  # kg, as savings are shown: what rounds to 0.0 is no saving
SAME_WEIGHT_TEXT: Final[str] = "about the same weight"
HEAVIER_TEXT: Final[str] = "{figure} heavier"
MODEL_SAVING_LABEL: Final[str] = "model estimate"  # K-59: the improvement ranking basis
KIT_SAVING_LABEL: Final[str] = "kit-closed"  # K-59: base closed MTOW - chosen option closed MTOW
EXPLORE_FAILURE: Final[str] = "Exploring alternatives failed unexpectedly; details are in the server log."
EXPLORE_LABEL: Final[str] = "Explore alternatives"
EXPLORE_HELP: Final[str] = "What would make this design lighter (sizing + catalog checks, no full run)"
EXPLORE_BUSY_TEXT: Final[str] = "Checking alternatives with sizing + catalog…"
ALTERNATIVES_HEADING: Final[str] = "Alternatives"
NO_ALTERNATIVES: Final[str] = "No alternative within the explored ranges makes this design lighter."
OTHERS_HEADING: Final[str] = "Other options (checked and not closing, or not checked):"
SELECT_LABEL: Final[str] = "Select"
GROUP_DROP_TEXT: Final[str] = ", drops a DoD group"


def readable_change(option: Mapping[str, Any]) -> Optional[ChangeSet]:
    """The option's change, or None when it does not validate or holds a NaN or infinity (a damaged options file)."""
    try:
        change = ChangeSet.model_validate(option.get("change"))
        json.dumps(change.model_dump(), allow_nan=False)
    except ValueError:  # pydantic's ValidationError is a ValueError
        return None
    return change


def _as_number(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None


def _tried_row(label: str, old: str, new: str) -> str:
    """'Endurance (h): tried down to 0.5' for a scanned number; 'Airframe quadplane_vtol → fixed_wing' otherwise."""
    old_num, new_num = _as_number(old), _as_number(new)
    if old_num is None or new_num is None:
        return f"{label} {old} → {new}"
    return f"{label}: tried {'down' if new_num < old_num else 'up'} to {new}"


def tried_text(change: ChangeSet, view: AgentRunView, escape: Escape = _plain) -> str:
    """What a non-closing option tried, worded so it does not read as a proposal."""
    return "; ".join(_tried_row(*row) for row in change_rows(change, view)) or escape(change.label)


def not_checked_text(change: ChangeSet, view: AgentRunView, escape: Escape = _plain) -> str:
    """'Endurance (h) 5.0, Cruise speed (m/s) 20.0: not checked (ran out of time)': no "tried", the suffix once."""
    what = ", ".join(f"{label} {new}" for label, _old, new in change_rows(change, view)) or escape(change.label)
    return f"{what}: {NOT_CHECKED_TEXT}"


def outcome_text(result: dict[str, Any]) -> str:
    """Solver figures at the precision the explanation's facts carry, plus the reserve-floor note if any."""
    parts: list[str] = [f"MTOW {fact_text(result['mtow_kg'])} kg", f"Group {result['dod_group']}"]
    if result.get("battery_mass_kg"):
        parts.append(f"battery {fact_text(result['battery_mass_kg'])} kg")
    if result.get("fuel_mass_kg"):
        parts.append(f"fuel {fact_text(result['fuel_mass_kg'])} kg")
    note = floor_note(result.get("reserve_floor_applied"))
    return " · ".join([*parts, *([note] if note else [])])


def saving_text(mtow_saved_kg: float) -> str:
    """'MTOW − 3.1 kg' for a lighter design, '0.1 kg heavier' when the step makes it heavier, and in words when the
    difference rounds to nothing."""
    rounded = round(mtow_saved_kg, SAVING_DECIMALS)
    if rounded == 0:
        return SAME_WEIGHT_TEXT
    figure = f"{abs(rounded):.{SAVING_DECIMALS}f} kg"
    return f"MTOW {MINUS} {figure}" if rounded > 0 else HEAVIER_TEXT.format(figure=figure)


def _deciding_saving(option: Any) -> Optional[float]:
    """The saving as its card shows it, rounded: the kit-closed one when the option has it. None when there is none to
    read, a damaged option included (`option_guard` skips those)."""
    if not isinstance(option, Mapping):
        return None
    kit_closed = option.get("kit_closed_saved_kg")
    saved = option.get("mtow_saved_kg") if kit_closed is None else kit_closed
    is_number = isinstance(saved, (int, float)) and not isinstance(saved, bool)
    return round(saved, SAVING_DECIMALS) if is_number else None


def is_no_lighter(option: Any) -> bool:
    """True for an option that weighs about the same as the design, or more."""
    saved = _deciding_saving(option)
    return saved is not None and saved <= 0


def savings_order(options: Sequence[dict[str, Any]]) -> list[int]:
    """The places of `options` in the order they are shown: the cards of those that are no lighter after the others,
    the explorer's order otherwise."""
    return sorted(range(len(options)),
                  key=lambda index: is_no_lighter(options[index]) and bool(options[index].get("closes")))


def savings_first(options: Sequence[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    """The alternatives as they are shown (see `savings_order`)."""
    return tuple(options[index] for index in savings_order(options))


def unevaluated(option: dict[str, Any]) -> bool:
    """An option the time budget cut (re-review N2): it was never checked, so no basis is shown."""
    return (option.get("result") or {}).get("reason") == TIME_BUDGET_REASON


def basis_suffix(option: dict[str, Any]) -> str:
    """' (<how the option was ranked>)' for an evaluated option, '' otherwise (K-58; shown on every evaluated one)."""
    return f" ({option['basis']})" if option.get("basis") and not unevaluated(option) else ""


def checked_text(option: dict[str, Any]) -> str:
    """How the card's result was checked: marked "kit-closed" when it is the kit-closed evaluation (review M2), else
    sizing + catalog only; each with the option's ranking basis."""
    if unevaluated(option):
        return NOT_CHECKED_TEXT
    if option.get("kit_closed"):
        return f"{KIT_CLOSED_MARK}: {KIT_CHECKED_NOTE}{basis_suffix(option)}"
    return f"{CHECKED_NOTE}{basis_suffix(option)}"


def savings_text(option: dict[str, Any]) -> str:
    """The card's savings, each with its basis (ruling K-59: no card mixes bases): the model-estimate ranking saving,
    and for the chosen option its kit-closed saving."""
    parts = [f"{MODEL_SAVING_LABEL}: {saving_text(option['mtow_saved_kg'])}"]
    if option.get("kit_closed_saved_kg") is not None:
        parts.append(f"{KIT_SAVING_LABEL}: {saving_text(option['kit_closed_saved_kg'])}")
    return "; ".join(parts)


def savings_suffix(option: dict[str, Any], saving: bool) -> str:
    """': <savings>' (and the DoD-group drop) for an improvement card, else ''."""
    if not saving or option.get("mtow_saved_kg") is None:
        return ""
    drop = GROUP_DROP_TEXT if option.get("group_drop") else ""
    return f": {savings_text(option)}{drop}"


def card_title(option: dict[str, Any], change_words: str, saving: bool) -> str:
    """The change in words, then its savings for an improvement card."""
    return f"{change_words}{savings_suffix(option, saving)}"


def card_detail(option: dict[str, Any]) -> str:
    """The card's second line: the solver outcome and how it was checked."""
    return f"{outcome_text(option['result'])} — {checked_text(option)}"


def other_line(option: dict[str, Any], view: AgentRunView, escape: Escape = _plain) -> str:
    """One entry of the compact list: what was tried and why it does not close, or that it was never checked."""
    change = ChangeSet.model_validate(option["change"])
    if unevaluated(option):
        return not_checked_text(change, view, escape)
    return f"{tried_text(change, view, escape)} — {escape(str(option['result']['reason']))}{basis_suffix(option)}"


def options_heading(options: tuple[dict[str, Any], ...]) -> str:
    """The cards' heading; the "checked" claim only when at least one option was actually evaluated."""
    if any(o.get("closes") for o in options):
        return CLOSING_HEADING
    return NONE_CLOSE_HEADING if not all(unevaluated(o) for o in options) else NONE_EVALUATED_HEADING
