"""Edit, review and re-run a finished design: the draft that fills the mission sheet, the review that turns the sheet
into old -> new rows and a change set, and the run of exactly that change.

The change a review returns is what the page sends back to run. Draft, review and re-run all check a change with
`change_problems`, so a change that skipped the review is refused in the same words, before anything is queued. Kept
free of Streamlit.
"""
from typing import Annotated, Any, Collection, Final, Iterable, Mapping, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from src.agent.parsing import issue_message
from src.api.errors import HTTP_UNPROCESSABLE, ApiError
from src.api.rerun_knobs import (MANUAL, knob_notes, moved_baselines, proposal_with_knobs, proposals_as_drafted,
                                 set_knobs, starting_knobs, unstated_knobs)
from src.api.rule_words import worded_rules
from src.api.run_service import INVALID_SHEET_MESSAGE, RerunPlan, RunSpec, check_toolchain
from src.api.tables import table
from src.schemas.assumptions import DesignAssumptions
from src.schemas.changes import (AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges, apply_changes,
                                 merged_requirement_values)
from src.schemas.fabrication import FabricationSettings, changed_fields
from src.schemas.knobs import OVERRIDE_BOUNDS
from src.schemas.payload_catalog import payload_edited, payload_spec
from src.schemas.requirements import HAND_LAUNCH_DEFAULTS, broken_rules
from src.ui.agent_service import NO_CHANGE, AgentRunView
from src.ui.change_format import approved_knobs, change_rows
from src.ui.depth_rules import (RESULT_DEPTH_LABELS, UNKNOWN_DEPTH_CAPTION, RunDepth, depth_flags, depth_options,
                                run_depth_of)
from src.ui.edit_change import (AUTO_WHEN_NONE, LOCKED_FIELDS, LOCKED_REASON, SHEET_LABELS, Source, edited_fields,
                                locked_errors, reviewed_change, same_effect, sheet_change, sheet_values)
from src.ui.kit_diff import kit_diff
from src.ui.kit_form import KitForm, fitting_form, settings_from_form
from src.ui.number_text import exact_text
from src.ui.plain_labels import AUTO, CHANGE_LABELS
from src.ui.presenters import form_defaults
from src.ui.run_folder import OriginRecord

INPUT_COLUMN: Final[str] = "Input"
RUN_COLUMN: Final[str] = "This run"
NEW_COLUMN: Final[str] = "New run"
KIT_NOT_RECORDED: Final[str] = "This run does not record its kit settings, so the defaults are shown."
KIT_NOT_EDITABLE: Final[str] = ("This run's laser kit settings don't fit the form on this page, so they can't be "
                                "edited here. The re-run uses them exactly as they are.")
ASSUMPTIONS_NOT_RECORDED: Final[str] = (
    "This run does not record its design assumptions, so the defaults are shown.")
# The review's "This run" cell where the run records none; the page marks its sheet in the same words (rowMarks.ts).
NOT_RECORDED: Final[str] = "{value} (default, not recorded)"
CHOOSE_DEPTH: Final[str] = "Choose how thorough the re-run should be."
DEPTH_IS_KEPT: Final[str] = "This run's depth is {depth}, and a re-run keeps it."
# The review's caption, a sentence at a time. Streamlit's own words for the same facts are `inheritance_text`.
STARTS_FROM: Final[str] = 'This starts a new design from "{design}".'
SOURCE_NOTES: Final[dict[Source, str]] = {
    "manual": "", "option": " You picked this from the options the app found.",
    "chat": " The design chat proposed this."}
DEPTH_NOTE: Final[str] = " It is as thorough as the original ({depth})."
DEFAULT_ASSUMPTIONS_NOTE: Final[str] = (
    " It uses the default design assumptions{changes}, as the original does not record its own.")
WITH_CHANGES: Final[str] = " with the changes listed here"
ORIGINAL_KIT: Final[str] = " It uses the original's laser kit settings."
EDITED_KIT: Final[str] = " It uses the laser kit settings you edited."
DEFAULT_KIT: Final[str] = " It uses the default laser kit settings{edits}, as the original does not record its own."
WITH_EDITS: Final[str] = " with your edits"
PAYLOAD_NOTE: Final[str] = (" {name} is always sized at its datasheet {mass:g} kg and {power:g} W, not at the values "
                            "on the sheet; choose Custom payload to use your own.")
KIT_MISSING: Final[str] = "The kit settings are missing: send the ones {source}."
FROM_REVIEW: Final[str] = "the review returned"
FROM_SHEET: Final[str] = "on the sheet"
ENTER_NUMBER: Final[str] = "enter a number"
CHOOSE_VALUE: Final[str] = "choose a value"
NOT_ON_SHEET: Final[str] = "not an input of the mission sheet"
NOT_PROPOSED: Final[str] = "not part of this proposal"
OUT_OF_RANGE: Final[str] = "{value} is outside the allowed range {low}-{high}"
SIZE_CLASS: Final[str] = "group_constraint"
SIZE_CLASS_WORDS: Final[str] = "Input should be 1, 2 or 3"
# A value's label where the user set it: the sheet's own, else (a knob) the change's
LABELS: Final[dict[str, str]] = {**CHANGE_LABELS, **SHEET_LABELS}
ASSUMPTION_ROWS: Final[frozenset[str]] = frozenset(CHANGE_LABELS[name] for name in AssumptionChanges.model_fields)


# --------------------------------------------------------------------------------------- the request bodies ---
_STRICT: Final[ConfigDict] = ConfigDict(strict=True, allow_inf_nan=False)


class StrictRequirements(RequirementChanges):
    """Requirement changes as a browser may send them: a number is a JSON number, never "3" or true."""
    model_config = _STRICT

    @field_validator(SIZE_CLASS, mode="before")
    @classmethod
    def _not_a_boolean(cls, value: Any) -> Any:
        if isinstance(value, bool):  # a Literal takes true for 1, even in strict mode
            raise ValueError(SIZE_CLASS_WORDS)
        return value


class StrictAssumptions(AssumptionChanges):
    model_config = _STRICT


class StrictKnobs(KnobChanges):
    model_config = _STRICT


class StrictChangeSet(ChangeSet):
    model_config = _STRICT

    requirements: StrictRequirements
    assumptions: StrictAssumptions
    knobs: StrictKnobs


def _plain(change: ChangeSet) -> ChangeSet:
    return ChangeSet.model_validate(change.model_dump())


SentChange = Annotated[StrictChangeSet, AfterValidator(_plain)]  # checked strictly, then an ordinary ChangeSet


class _Request(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: Source


def _check_proposal(source: str, change: Optional[ChangeSet]) -> None:
    if source == MANUAL and change is not None:
        raise ValueError("an edit of the run has no proposed change")
    if source != MANUAL and change is None:
        raise ValueError(f"the proposed change is missing (source {source})")


class DraftRequest(_Request):
    change: Optional[SentChange] = None

    @model_validator(mode="after")
    def _proposal(self) -> "DraftRequest":
        _check_proposal(self.source, self.change)
        return self


class ReviewRequest(_Request):
    """The sheet as it stands. The values are checked by `review`, which names every bad one by its label."""
    original: Optional[SentChange] = None
    requirements: dict[str, Any]
    design_assumptions: dict[str, Any]
    knobs: dict[str, Any]
    kit: Optional[KitForm]  # none only for a run whose kit the form cannot hold (`_kit_settings`)

    @model_validator(mode="after")
    def _proposal(self) -> "ReviewRequest":
        _check_proposal(self.source, self.original)
        return self


class RerunRequest(_Request):
    change: SentChange
    kit: Optional[KitForm] = None  # as the review returned it; its absence is refused in words (`_kit_settings`)
    depth: Optional[RunDepth] = None  # only for a run that does not record its depth


# ----------------------------------------------------------------------------------------- checking a change ---
def _invalid(problems: Iterable[str]) -> ApiError:
    return ApiError(HTTP_UNPROCESSABLE, "invalid", INVALID_SHEET_MESSAGE, tuple(problems))


def _no_change_text(change: ChangeSet) -> str:
    return NO_CHANGE.format(label=change.label)  # verbatim: the page shows it as text


def _named_errors(exc: ValidationError) -> list[tuple[Optional[str], str]]:
    """(field, words) of each pydantic error; no field for a rule between fields."""
    return [(str(error["loc"][0]) if error["loc"] else None, issue_message(error["msg"]))
            for error in exc.errors()]


def _worded(field: Optional[str], message: str) -> str:
    return message if field is None else f"{LABELS.get(field, field)}: {message}"


def _set_values(changes: BaseModel) -> dict[str, Any]:
    return changes.model_dump(exclude_none=True)


def _parts(change: ChangeSet) -> list[ChangeSet]:
    """The change cut into pieces that `apply_changes` can refuse one by one (it stops at its first problem): the
    requirements, the assumptions, each knob."""
    empty = ChangeSet(label=change.label, requirements=RequirementChanges(), assumptions=AssumptionChanges(),
                      knobs=KnobChanges())
    knobs = [empty.model_copy(update={"knobs": KnobChanges(**{name: value})})
             for name, value in set_knobs(change).items()]
    return [empty.model_copy(update={"requirements": change.requirements}),
            empty.model_copy(update={"assumptions": change.assumptions}), *knobs]


def _change_errors(view: AgentRunView, change: ChangeSet,
                   unread: Collection[str] = ()) -> list[tuple[Optional[str], str]]:
    """(field, words) of everything `apply_changes` refuses, and every broken rule between fields (it stops at the
    first) whose values are valid on their own. `unread`: the requirements the sheet holds in no readable form, which
    `change` therefore leaves out."""
    assert view.requirements is not None
    merged = merged_requirement_values(view.requirements, change.requirements)
    raised = set(broken_rules(merged))  # `apply_changes` raises one of these; they are all said below
    errors: list[tuple[Optional[str], str]] = []
    for part in _parts(change):
        try:
            apply_changes(view.requirements, view.design_assumptions, part)
        except ValidationError as exc:
            errors.extend((field, words) for field, words in _named_errors(exc) if words not in raised)
        except ValueError:  # a knob outside its bounds
            (name, value), = set_knobs(part).items()
            low, high = (exact_text(bound) for bound in OVERRIDE_BOUNDS[name])
            errors.append((name, OUT_OF_RANGE.format(value=exact_text(value), low=low, high=high)))
    waiting = {*unread, *(field for field, _ in errors)}
    return [*errors, *worded_rules({name: value for name, value in merged.items() if name not in waiting})]


def _with_the_runs_limits(view: AgentRunView, proposal: ChangeSet) -> ChangeSet:
    """The proposal without a hand-launch limit so close to the run's that the sheet counts it as the run's: it is
    shown, reviewed and run as the run's own value, whatever else is edited."""
    same = {name: None for name in HAND_LAUNCH_DEFAULTS
            if getattr(proposal.requirements, name) is not None
            and not edited_fields(view, {name: getattr(proposal.requirements, name)})}
    return proposal.model_copy(update={"requirements": proposal.requirements.model_copy(update=same)}) \
        if same else proposal


def change_problems(view: AgentRunView, change: ChangeSet) -> list[str]:
    """Why the change cannot be applied to the run, every problem in the sheet's labels; empty when it can."""
    return [_worded(field, message) for field, message in _change_errors(view, change)]


def _kit_settings(view: AgentRunView, kit: Optional[KitForm],
                  source: str) -> tuple[Optional[FabricationSettings], list[str]]:
    """The settings to run, or the problems with them. The run's own kit is inherited as it is, whatever the form
    allows; its limits and checks are for a kit the user edits. No kit at all means the run's own one that the form
    cannot hold. For any other run it is refused: the label may say that the kit changed."""
    if kit is not None:
        return settings_from_form(kit, view.fabrication)
    if fitting_form(view.fabrication) is not None:
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", KIT_MISSING.format(source=source))
    return view.fabrication, []


# --------------------------------------------------------------------------------------------------- the draft ---
def _assumption_values(view: AgentRunView, change: ChangeSet) -> dict[str, Any]:
    return {**view.design_assumptions.model_dump(), **_set_values(change.assumptions)}


def _knob_rows(view: AgentRunView, change: Optional[ChangeSet]) -> list[dict[str, Any]]:
    """The knobs the change sets (for an edit: those approved on the run), as number boxes. `run_value` is what the run
    started from: the approved value, else the default."""
    starts = starting_knobs(view)
    knobs = approved_knobs(view) if change is None else set_knobs(change)
    return [{"key": name, "label": CHANGE_LABELS[name], "min": OVERRIDE_BOUNDS[name][0],
             "max": OVERRIDE_BOUNDS[name][1], "run_value": starts[name], "value": value}
            for name, value in knobs.items()]


def _depth_json(view: AgentRunView, aero_available: bool, sitl_available: bool) -> dict[str, Any]:
    recorded = run_depth_of(view)
    if recorded is None:
        return {"recorded": None, "text": UNKNOWN_DEPTH_CAPTION, "problem": None}
    problem = next(row["hint"] for row in depth_options(aero_available, sitl_available) if row["id"] == recorded)
    return {"recorded": recorded, "text": RESULT_DEPTH_LABELS[recorded], "problem": problem}


def _kit_json(form: Optional[KitForm]) -> Optional[dict[str, Any]]:
    return None if form is None else form.model_dump(mode="json", by_alias=True)


def draft_json(view: AgentRunView, request: DraftRequest, aero_available: bool, sitl_available: bool) -> dict[str, Any]:
    """The sheet for an edit of the run: the run's own values, the same with a proposal applied, and the proposal's
    review when it can run as it stands (else its problems). `change` is the proposal as it was sent, to post back as
    the review's `original`; the review's own `change` is the one that also states every approved knob."""
    assert view.requirements is not None
    proposed = request.change
    change = None if proposed is None else \
        _with_the_runs_limits(view, proposal_with_knobs(view, request.source, proposed))
    form = fitting_form(view.fabrication)
    kit = _kit_json(form)
    run = {"requirements": form_defaults(view.requirements), "design_assumptions": view.design_assumptions.model_dump(),
           "kit": kit}
    sheet = run if change is None else {"requirements": sheet_values(view, change),
                                        "design_assumptions": _assumption_values(view, change), "kit": kit}
    problems: list[str] = [] if change is None else change_problems(view, change)
    if change is not None and not problems and not change_rows(change, view, approved_knobs(view)):
        problems = [_no_change_text(change)]
    reviewed = None if change is None or problems else \
        _review_json(view, request.source, proposed, change, view.fabrication, kit)
    return {"run_id": view.run_id, "source": request.source,
            "change": None if proposed is None else proposed.model_dump(mode="json"), "run": run, "sheet": sheet,
            "knobs": _knob_rows(view, change), "locked": {name: LOCKED_REASON for name in LOCKED_FIELDS},
            "assumptions_note": None if view.assumptions_recorded else ASSUMPTIONS_NOT_RECORDED,
            "kit_note": KIT_NOT_EDITABLE if form is None else None if view.fabrication_recorded else KIT_NOT_RECORDED,
            "depth": _depth_json(view, aero_available, sitl_available), "review": reviewed, "problems": problems}


# -------------------------------------------------------------------------------------------------- the review ---
def _filled(names: Iterable[str], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Every value the sheet should hold; one it left out is blank (None), never "unchanged"."""
    return {name: sent.get(name) for name in names}


def _unknown(sent: Mapping[str, Any], known: Iterable[str], reason: str) -> list[str]:
    return [_worded(name, reason) for name in sent if name not in set(known)]


def _shape_errors(model: type[BaseModel], values: Mapping[str, Any]) -> dict[str, str]:
    """field -> words for each blank value, and each that is not the JSON type or choice `model` takes."""
    blanks = {name: ENTER_NUMBER if model.model_fields[name].annotation == Optional[float] else CHOOSE_VALUE
              for name, value in values.items() if value is None}
    try:
        model.model_validate({name: value for name, value in values.items() if value is not None})
    except ValidationError as exc:
        return {**blanks, **{str(name): message for name, message in _named_errors(exc)}}
    return blanks


def _stated_requirements(view: AgentRunView, sheet: Mapping[str, Any]) -> dict[str, Any]:
    """The sheet's values whose shape needs checking: a size class of "auto" is no change, or `locked_errors` refuses
    it (as it does a blank one on a run with a fixed class)."""
    assert view.requirements is not None
    def is_skipped(name: str) -> bool:
        is_fixed = getattr(view.requirements, name) is not None
        return name in AUTO_WHEN_NONE and (sheet[name] == AUTO or (is_fixed and sheet[name] is None))
    return {name: sheet[name] for name in RequirementChanges.model_fields if not is_skipped(name)}


def _sheet_change(view: AgentRunView, request: ReviewRequest,
                  original: Optional[ChangeSet]) -> tuple[ChangeSet, list[str]]:
    """The sheet as a change set, and every problem with it. A value of the wrong shape is reported and then read as
    the run's own, so the rest of the sheet is still checked; a rule between fields that reads it waits."""
    assert view.requirements is not None
    run_values = form_defaults(view.requirements)
    requirements = _filled(run_values, request.requirements)
    assumptions = _filled(DesignAssumptions.model_fields, request.design_assumptions)
    proposed = approved_knobs(view) if original is None else set_knobs(original)
    knobs = _filled(proposed, request.knobs)

    bad_requirements = _shape_errors(StrictRequirements, _stated_requirements(view, requirements))
    bad_assumptions = _shape_errors(StrictAssumptions, {n: assumptions[n] for n in AssumptionChanges.model_fields})
    bad_knobs = _shape_errors(StrictKnobs, knobs)
    change = sheet_change(view, {n: v for n, v in requirements.items() if n not in bad_requirements},
                          {n: v for n, v in assumptions.items() if n not in bad_assumptions},
                          {n: v for n, v in knobs.items() if n not in bad_knobs})
    refused = _change_errors(view, change, unread=bad_requirements)
    return change, [*_unknown(request.requirements, run_values, NOT_ON_SHEET),
                    *_unknown(request.design_assumptions, DesignAssumptions.model_fields, NOT_ON_SHEET),
                    *_unknown(request.knobs, proposed, NOT_PROPOSED),
                    *locked_errors(view, requirements, assumptions),
                    *(_worded(n, words) for bad in (bad_requirements, bad_assumptions, bad_knobs)
                      for n, words in bad.items()),
                    *(_worded(field, message) for field, message in refused)]


def _input_rows(view: AgentRunView, change: ChangeSet) -> list[tuple[str, str, str]]:
    moved = moved_baselines(view)
    unrecorded = frozenset() if view.assumptions_recorded else ASSUMPTION_ROWS
    return [(label, NOT_RECORDED.format(value=old) if label in unrecorded else moved.get(label, old), new)
            for label, old, new in change_rows(change, view, approved_knobs(view))]


def _kit_rows(view: AgentRunView, settings: FabricationSettings) -> list[tuple[str, str, str]]:
    was = "{value}" if view.fabrication_recorded else NOT_RECORDED
    return [(label, was.format(value=old), new) for label, old, new in kit_diff(view.fabrication, settings)]


def _assumptions_note(view: AgentRunView, change: ChangeSet) -> str:
    """Said when the original does not record its assumptions; else empty."""
    if view.assumptions_recorded:
        return ""
    is_changed = any(label in ASSUMPTION_ROWS for label, _old, _new in change_rows(change, view, approved_knobs(view)))
    return DEFAULT_ASSUMPTIONS_NOTE.format(changes=WITH_CHANGES if is_changed else "")


def _booking_note(view: AgentRunView, change: ChangeSet) -> str:
    """Said when the new run would state another mass or power than a named payload's datasheet; else empty."""
    assert view.requirements is not None
    merged: dict[str, Any] = merged_requirement_values(view.requirements, change.requirements)
    spec = payload_spec(merged["payload_model"])
    if spec is None or not payload_edited(merged["payload_model"], merged["payload_mass_kg"],
                                          merged["payload_power_w"]):
        return ""
    return PAYLOAD_NOTE.format(name=spec.name, mass=spec.mass_kg, power=spec.power_w)


def _kit_note(view: AgentRunView, is_edited: bool) -> str:
    if not view.fabrication_recorded:
        return DEFAULT_KIT.format(edits=WITH_EDITS if is_edited else "")
    return EDITED_KIT if is_edited else ORIGINAL_KIT


def _caption(view: AgentRunView, source: Source, proposal: Optional[ChangeSet], change: ChangeSet,
             is_kit_edited: bool) -> str:
    """What the new run is made from, in plain sentences. The depth only when the run records it: the page says the
    one the user chose."""
    assert view.requirements is not None
    depth = run_depth_of(view)
    return "".join((STARTS_FROM.format(design=view.requirements.mission_name.strip() or view.run_id),
                    SOURCE_NOTES[source],
                    "" if depth is None else DEPTH_NOTE.format(depth=RESULT_DEPTH_LABELS[depth]),
                    _assumptions_note(view, change), _kit_note(view, is_kit_edited), _booking_note(view, change),
                    knob_notes(view, source, proposal, change)))


def _review_json(view: AgentRunView, source: Source, proposal: Optional[ChangeSet], change: ChangeSet,
                 settings: FabricationSettings, kit: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The review of a change that `change_problems` accepts: its rows, what the new run inherits, and the change and
    the kit form to send back. `proposal` is what `change` came from, None for the user's own edit."""
    assert view.run_id is not None
    kit_rows = _kit_rows(view, settings)
    caption = _caption(view, source, proposal, change, is_kit_edited=bool(kit_rows))
    rows = [{INPUT_COLUMN: label, RUN_COLUMN: old, NEW_COLUMN: new}
            for label, old, new in (*_input_rows(view, change), *kit_rows)]
    return {"rows": table(rows), "caption": caption, "change": change.model_dump(mode="json"), "kit": kit}


def review(view: AgentRunView, request: ReviewRequest) -> dict[str, Any]:
    """The sheet's change as old -> new rows, and the change set and kit form to send back. Raises ApiError 422 with
    every problem at once, or in NO_CHANGE's words when the sheet matches the run."""
    drafted = () if request.original is None else tuple(
        _with_the_runs_limits(view, form) for form in proposals_as_drafted(view, request.source, request.original))
    change, problems = _sheet_change(view, request, drafted[0] if drafted else None)  # each form sets the same knobs
    settings, kit_problems = _kit_settings(view, request.kit, FROM_SHEET)
    if problems or settings is None:
        raise _invalid([*problems, *kit_problems])
    original = next((form for form in drafted if same_effect(view, form, change)), drafted[0] if drafted else None)
    kit_words = [f"{label} {old} → {new}" for label, old, new in kit_diff(view.fabrication, settings)]
    reviewed = reviewed_change(view, request.source, original, change, kit_words)
    if not kit_words and not change_rows(reviewed, view, approved_knobs(view)):
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", _no_change_text(reviewed))
    remaining = change_problems(view, reviewed)  # an unedited proposal runs as proposed, not as the sheet restates it
    if remaining:
        raise _invalid(remaining)
    return _review_json(view, request.source, request.original, reviewed, settings,
                        _kit_json(request.kit))


# -------------------------------------------------------------------------------------------------- the re-run ---
def _rerun_depth(view: AgentRunView, chosen: Optional[RunDepth]) -> RunDepth:
    recorded = run_depth_of(view)
    if recorded is not None and chosen not in (None, recorded):
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", DEPTH_IS_KEPT.format(depth=RESULT_DEPTH_LABELS[recorded]))
    depth = recorded or chosen
    if depth is None:
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", CHOOSE_DEPTH)
    return depth


def rerun_spec(view: AgentRunView, request: RerunRequest, aero_available: bool, sitl_available: bool) -> RunSpec:
    """The run of exactly the reviewed change. Everything that can refuse it does so here, not on the worker: ApiError
    422 (the change, the kit, nothing changed, the depth) or PipelineError (a missing toolchain: 409)."""
    assert view.requirements is not None
    change = request.change
    settings, kit_problems = _kit_settings(view, request.kit, FROM_REVIEW)
    problems = [*change_problems(view, change), *unstated_knobs(view, change), *kit_problems]
    if problems or settings is None:
        raise _invalid(problems)
    if not change_rows(change, view, approved_knobs(view)) and not changed_fields(view.fabrication, settings):
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", _no_change_text(change))
    with_aero_cad, with_sitl = depth_flags(_rerun_depth(view, request.depth))
    check_toolchain(with_aero_cad, with_sitl, aero_available, sitl_available)
    requirements, assumptions, _knobs = apply_changes(view.requirements, view.design_assumptions, change)
    return RunSpec(requirements=requirements, with_aero_cad=with_aero_cad, with_sitl=with_sitl,
                   design_assumptions=assumptions, fabrication=settings, parse_notes=(),
                   origin=OriginRecord(kind="rerun", parent_run_id=view.run_id),
                   rerun=RerunPlan(view, change, request.source))
