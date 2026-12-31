"""Edit and re-run without Streamlit: which edits of a run make up a change set, and the words of the review. The
classic UI's edit panel and the web's mission sheet share it.

The two differ in what they hold. Streamlit's boxes cover the editable requirements only (`manual_change`). The web's
sheet shows every input, so a change states the sheet's value wherever the change set would imply another one
(`sheet_change`), and the inputs a change set cannot carry are refused in words (`locked_errors`).
"""

from numbers import Real
from typing import Any, Final, Literal, Mapping, Optional, Sequence

from src.schemas.changes import (LABEL_MAX_LEN, AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges,
                                 merged_requirement_values)
from src.schemas.knobs import OVERRIDE_DEFAULTS
from src.schemas.requirements import ARK_JETSON_PAB, HAND_LAUNCH_DEFAULTS
from src.ui.agent_service import AgentRunView
from src.ui.assumption_fields import ASSUMPTION_GROUPS, EPP_ASSUMPTION_GROUP
from src.ui.change_format import approved_knobs, change_rows, change_text
from src.ui.depth_rules import RESULT_DEPTH_LABELS, run_depth_of
from src.ui.plain_labels import AUTO, CHANGE_LABELS, FIELD_LABELS
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE, form_defaults
from src.ui.run_lineage import KIT_CHANGED

Source = Literal["option", "chat", "manual"]

EDITABLE_FIELDS: Final[tuple[str, ...]] = tuple(RequirementChanges.model_fields)
NO_EDIT_LABEL: Final[str] = "No edits"
EDITED_SUFFIX: Final[str] = " (edited)"
KIT_SUFFIX: Final[str] = f"; {KIT_CHANGED}"
KIT_LABEL_PREFIX: Final[str] = "Kit settings: "

EDIT_LABEL: Final[str] = "Edit and re-run"
REVIEW_HEADING: Final[str] = "Review the change"
RERUN_LABEL: Final[str] = "Re-run"
CANCEL_LABEL: Final[str] = "Cancel"
RERUN_NOT_STARTED: Final[str] = "Re-run not started"
RERUN_FAILURE: Final[str] = "The re-run failed unexpectedly; details are in the server log."

# Inputs a change set cannot carry (it is also the list of what the LLM may alter), so a re-run keeps the run's value
LOCKED_FIELDS: Final[tuple[str, ...]] = ("mission_name", "payload_sensor_type", "epp_panel_density_kg_m3",
                                         "epp_block_density_kg_m3")
LOCKED_REASON: Final[str] = "Can be changed only in a new design."
SHEET_LABELS: Final[dict[str, str]] = {
    **FIELD_LABELS, **{name: label for group in (*ASSUMPTION_GROUPS.values(), EPP_ASSUMPTION_GROUP[1])
                       for name, label in group}}


# The sheet's selects whose "auto" is the requirement's None (the size class; the battery chemistry, Task 13j).
AUTO_WHEN_NONE: Final[tuple[str, ...]] = ("group_constraint", "battery_chemistry")


# --------------------------------------------------------------------------------------------- edits of a run ---
def edit_values(view: AgentRunView) -> dict[str, Any]:
    """The run's value of every editable field. A hand limit that was never set holds its default (the form's boxes
    always hold a number); an auto size class has no value, so it is left out."""
    assert view.requirements is not None
    values: dict[str, Any] = {name: getattr(view.requirements, name) for name in EDITABLE_FIELDS}
    for name, default in HAND_LAUNCH_DEFAULTS.items():
        if values[name] is None:
            values[name] = default
    for name in AUTO_WHEN_NONE:
        if values[name] is None:
            del values[name]
    return values


def _is_edited(name: str, run_value: Any, new: Any) -> bool:
    """A hand limit within the form's tolerance of the run's counts as unchanged; one that is not a number counts as
    edited, so the change set's own validation refuses it. A None value is treated as unedited (defensive: the boxes
    are never empty today, but a silent drop would be wrong for a box that could be)."""
    if new is None:
        return False
    if name in HAND_LAUNCH_DEFAULTS and isinstance(new, Real):
        return not abs(new - run_value) < HAND_LIMIT_FORM_TOLERANCE
    return bool(new != run_value)


def edited_fields(view: AgentRunView, values: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of `values` that differ from the run, in field order."""
    run_values = edit_values(view)
    return {name: values[name] for name in EDITABLE_FIELDS
            if name in values and name in run_values and _is_edited(name, run_values[name], values[name])}


def manual_change(view: AgentRunView, values: Mapping[str, Any]) -> ChangeSet:
    """The change that takes the run to `values`: only the edited fields, labelled 'Endurance (h) 2 → 8'."""
    change = ChangeSet(label=NO_EDIT_LABEL, requirements=RequirementChanges(**edited_fields(view, values)),
                       assumptions=AssumptionChanges(), knobs=KnobChanges())
    if change.is_empty():
        return change
    return change.model_copy(update={"label": change_text(change, view, plain=True)[:LABEL_MAX_LEN]})


def old_text(view: AgentRunView, name: str, value: Any) -> str:
    """The run's value of `name` as the change rows word it. `value` is the edited one: a field is listed only when
    it differs from the run's."""
    single = ChangeSet(label=NO_EDIT_LABEL, requirements=RequirementChanges(**{name: value}),
                       assumptions=AssumptionChanges(), knobs=KnobChanges())
    return next((old for label, old, _new in change_rows(single, view) if label == CHANGE_LABELS[name]), "unchanged")


# ------------------------------------------------------------------------------------------ the web's whole sheet ---
def _run_sheet(view: AgentRunView) -> dict[str, Any]:
    """The run's own requirements as the mission sheet shows them."""
    assert view.requirements is not None
    return form_defaults(view.requirements)


def sheet_values(view: AgentRunView, change: ChangeSet) -> dict[str, Any]:
    """The mission sheet's requirement values with `change` applied: the run's own sheet, with only the fields the
    change moves (implied ones included) laid on top. So "auto" and the default hand limits stay as the sheet shows
    them, and an out-of-range proposal still shows."""
    assert view.requirements is not None
    merged = merged_requirement_values(view.requirements, change.requirements)
    moved = {name: merged[name] for name in EDITABLE_FIELDS if merged[name] != getattr(view.requirements, name)}
    return {**_run_sheet(view), **moved}


def _statable(sheet: Mapping[str, Any]) -> dict[str, Any]:
    """The sheet's values a change set can state: never the "auto" size class (`locked_errors` refuses it where it
    would be a change), nor a separate Jetson on the ARK stack, which holds its own."""
    skipped = {name for name, is_skipped in (
        *((name, sheet.get(name) == AUTO) for name in AUTO_WHEN_NONE),
        ("companion_computer", sheet.get("flight_controller") == ARK_JETSON_PAB)) if is_skipped}
    return {name: sheet[name] for name in EDITABLE_FIELDS if name in sheet and name not in skipped}


def _stated_knobs(view: AgentRunView, knobs: Mapping[str, Optional[float]]) -> dict[str, float]:
    """The knobs worth stating: off the solver's default (one not stated runs at it), or approved on the run, where
    even the default says something."""
    approved = approved_knobs(view)
    return {name: value for name, value in knobs.items()
            if value is not None and (value != OVERRIDE_DEFAULTS.get(name) or name in approved)}


def _run_with(change: ChangeSet) -> dict[str, float]:
    """The knobs a run of `change` starts with."""
    return {**OVERRIDE_DEFAULTS, **change.knobs.model_dump(exclude_none=True)}


def _differing(values: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if _is_edited(name, base[name], value)}


def sheet_change(view: AgentRunView, requirements: Mapping[str, Any], assumptions: Mapping[str, Any],
                 knobs: Mapping[str, float]) -> ChangeSet:
    """The change that takes the run to the sheet: the fields that differ from the run, then every field where the
    change would imply another value than the sheet shows (a new payload's datasheet mass, the Jetson kept when
    leaving the ARK stack). Labelled NO_EDIT_LABEL; `reviewed_change` words it.

    The new requirements hold what the sheet shows, but sizing always books a named payload at its datasheet mass
    and power (`payload_booking_note` says so). A blank (None) counts as unchanged, so callers refuse blanks first.
    A knob set to its default is left out, as it changes nothing the engine runs (`same_effect` reads it the same way),
    unless the user approved another value on the run: then going back to the default is a change and is stated.
    Raises pydantic ValidationError for wrong types."""
    run_assumptions = view.design_assumptions.model_dump()
    edited_assumptions = {name: assumptions[name] for name in AssumptionChanges.model_fields
                          if name in assumptions and assumptions[name] != run_assumptions[name]}

    def stating(fields: Mapping[str, Any]) -> ChangeSet:
        return ChangeSet.model_validate({"label": NO_EDIT_LABEL, "requirements": dict(fields),
                                         "assumptions": edited_assumptions, "knobs": _stated_knobs(view, knobs)})

    values = _statable(requirements)
    edited = _differing(values, _run_sheet(view))
    return stating({**edited, **_differing(values, sheet_values(view, stating(edited)))})


def locked_errors(view: AgentRunView, requirements: Mapping[str, Any], assumptions: Mapping[str, Any]) -> list[str]:
    """'Mission name: Can be changed only in a new design.' for each input on the sheet that differs from the run but
    that a re-run cannot change; a fixed size class set back to auto (or left blank) is one."""
    run_values = {**_run_sheet(view), **view.design_assumptions.model_dump()}
    sheet = {**run_values, **requirements, **assumptions}
    locked = [name for name in LOCKED_FIELDS if sheet[name] != run_values[name]]
    locked = [*locked, *(name for name in AUTO_WHEN_NONE  # a change set cannot set one back to auto (None)
                         if run_values[name] != AUTO and sheet[name] in (AUTO, None))]
    return [f"{SHEET_LABELS[name]}: {LOCKED_REASON}" for name in locked]


# --------------------------------------------------------------------------------------------- the reviewed change ---
def same_effect(view: AgentRunView, a: ChangeSet, b: ChangeSet) -> bool:
    """Whether both changes take the run to the same inputs: the same sheet, the same assumptions, the same knobs."""
    def assumed(change: ChangeSet) -> dict[str, Any]:
        return {**view.design_assumptions.model_dump(), **change.assumptions.model_dump(exclude_none=True)}

    return not _differing(sheet_values(view, a), sheet_values(view, b)) and assumed(a) == assumed(b) \
        and _run_with(a) == _run_with(b)


def _with_suffix(text: str, suffix: str) -> str:
    """`text` and `suffix` within the label limit; the text is what gets cut."""
    return text[:LABEL_MAX_LEN - len(suffix)] + suffix


def edited_label(label: str) -> str:
    """A proposal's label once its values were edited in the review."""
    return _with_suffix(label, EDITED_SUFFIX)


def _manual_label(view: AgentRunView, change: ChangeSet, kit_words: Sequence[str]) -> str:
    """The user's own edits in words: the fields moved, and that the kit changed; the kit rows for a kit-only edit. A
    knob kept from the run is not one of them."""
    knobs = approved_knobs(view)
    if change_rows(change, view, knobs):
        return _with_suffix(change_text(change, view, plain=True, knobs=knobs), KIT_SUFFIX if kit_words else "")
    return (KIT_LABEL_PREFIX + "; ".join(kit_words))[:LABEL_MAX_LEN] if kit_words else NO_EDIT_LABEL


def reviewed_change(view: AgentRunView, source: Source, original: Optional[ChangeSet], change: ChangeSet,
                    kit_words: Sequence[str]) -> ChangeSet:
    """The change a review runs, with its label. The user's own edits are labelled by what they change; an unedited
    proposal stays exactly as it was proposed; an edited one keeps its label, marked "(edited)" (and "; kit settings
    changed" when the kit was edited too). When the edits undid the proposal and only the kit is left, the label is
    the kit's."""
    if source == "manual" or original is None:
        return change.model_copy(update={"label": _manual_label(view, change, kit_words)})
    if not kit_words and same_effect(view, original, change):
        return original
    if kit_words and not change_rows(change, view, approved_knobs(view)):  # a kept knob is still in the change
        return change.model_copy(update={"label": _manual_label(view, change, kit_words)})
    return change.model_copy(update={"label": _with_suffix(original.label,
                                                           EDITED_SUFFIX + (KIT_SUFFIX if kit_words else ""))})


# ---------------------------------------------------------------------------------------------------------- copy ---
def inheritance_text(view: AgentRunView, based_on: str) -> str:
    """What Streamlit's re-run of `view` inherits: its depth (when the run says) and its kit settings. `based_on` names
    the run ("#3", "run <id>"). Shared by the edit and the review panels, so neither hides that choice (ruling U-17)."""
    depth = run_depth_of(view)
    at_depth = "" if depth is None else f", at its depth ({RESULT_DEPTH_LABELS[depth]})"
    return f"Applies to a new run based on {based_on}{at_depth} and with its kit settings."
