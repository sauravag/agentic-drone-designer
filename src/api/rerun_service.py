"""Edit, review and re-run a finished design: the draft that fills the mission sheet, the review that turns the sheet
into old -> new rows and a change set, and the run of exactly that change.

The change a review returns is what the page sends back to run. Draft, review and re-run all check a change with
`change_problems`, so a change that skipped the review is refused in the same words, before anything is queued. Kept
free of Streamlit.
"""
from typing import Annotated, Any, Final, Iterable, Mapping, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from src.api.errors import HTTP_UNPROCESSABLE, ApiError
from src.api.run_service import INVALID_SHEET_MESSAGE, RerunPlan, RunSpec, check_toolchain
from src.api.tables import table
from src.schemas.assumptions import DesignAssumptions
from src.schemas.changes import (AssumptionChanges, ChangeSet, KnobChanges, RequirementChanges, apply_changes,
                                 merged_requirement_values)
from src.schemas.fabrication import FabricationSettings, changed_fields
from src.schemas.knobs import OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS
from src.schemas.payload_catalog import payload_booking_note
from src.ui.agent_service import NO_CHANGE, AgentRunView
from src.ui.change_format import change_rows
from src.ui.depth_rules import (RESULT_DEPTH_LABELS, UNKNOWN_DEPTH_CAPTION, RunDepth, depth_flags, depth_options,
                                run_depth_of)
from src.ui.edit_change import (LOCKED_FIELDS, LOCKED_REASON, SHEET_LABELS, Source, inheritance_text, locked_errors,
                                reviewed_change, sheet_change, sheet_values)
from src.ui.kit_diff import kit_diff
from src.ui.kit_form import SIGNIFICANT_DIGITS, KitForm, kit_form, settings_from_form
from src.ui.plain_labels import AUTO, CHANGE_LABELS
from src.ui.presenters import form_defaults
from src.ui.run_folder import OriginRecord
from src.ui.run_lineage import run_ref

MANUAL: Final[str] = "manual"
INPUT_COLUMN: Final[str] = "Input"
RUN_COLUMN: Final[str] = "This run"
NEW_COLUMN: Final[str] = "New run"
KIT_NOT_RECORDED: Final[str] = "This run does not record its kit settings, so the defaults are shown."
CHOOSE_DEPTH: Final[str] = "Choose how thorough the re-run should be."
DEPTH_IS_KEPT: Final[str] = "This run's depth is {depth}, and a re-run keeps it."
SOURCE_NOTE: Final[str] = " Source: {source}."
PAYLOAD_NOTE: Final[str] = " Payload: {note}."
CRITIC_KNOB: Final[str] = "{default} (default; this run ended at {ended})"
ENTER_NUMBER: Final[str] = "enter a number"
CHOOSE_VALUE: Final[str] = "choose a value"
NOT_ON_SHEET: Final[str] = "not an input of the mission sheet"
NOT_PROPOSED: Final[str] = "not part of this proposal"
OUT_OF_RANGE: Final[str] = "{value} is outside the allowed range {low}-{high}"
SIZE_CLASS: Final[str] = "group_constraint"
SIZE_CLASS_WORDS: Final[str] = "Input should be 1, 2 or 3"
PYDANTIC_PREFIX: Final[str] = "Value error, "
# A value's label where the user set it: the sheet's own, else (a knob) the change's
LABELS: Final[dict[str, str]] = {**CHANGE_LABELS, **SHEET_LABELS}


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
    kit: KitForm

    @model_validator(mode="after")
    def _proposal(self) -> "ReviewRequest":
        _check_proposal(self.source, self.original)
        return self


class RerunRequest(_Request):
    change: SentChange
    kit: Optional[KitForm] = None  # omitted: the parent's own kit settings
    depth: Optional[RunDepth] = None  # only for a run that does not record its depth


# ----------------------------------------------------------------------------------------- checking a change ---
def _invalid(problems: Iterable[str]) -> ApiError:
    return ApiError(HTTP_UNPROCESSABLE, "invalid", INVALID_SHEET_MESSAGE, tuple(problems))


def _no_change_text(change: ChangeSet) -> str:
    return NO_CHANGE.format(label=change.label)  # verbatim: the page shows it as text


def _named_errors(exc: ValidationError) -> list[tuple[Optional[str], str]]:
    """(field, words) of each pydantic error; no field for a rule between fields."""
    return [(str(error["loc"][0]) if error["loc"] else None, error["msg"].removeprefix(PYDANTIC_PREFIX))
            for error in exc.errors()]


def _worded(field: Optional[str], message: str) -> str:
    return message if field is None else f"{LABELS.get(field, field)}: {message}"


def _number(value: float) -> str:
    return f"{value:.{SIGNIFICANT_DIGITS}g}"


def _set_values(changes: BaseModel) -> dict[str, Any]:
    return changes.model_dump(exclude_none=True)


def _parts(change: ChangeSet) -> list[ChangeSet]:
    """The change cut into pieces that `apply_changes` can refuse one by one (it stops at its first problem): the
    requirements, the assumptions, each knob."""
    empty = ChangeSet(label=change.label, requirements=RequirementChanges(), assumptions=AssumptionChanges(),
                      knobs=KnobChanges())
    knobs = [empty.model_copy(update={"knobs": KnobChanges(**{name: value})})
             for name, value in _set_values(change.knobs).items()]
    return [empty.model_copy(update={"requirements": change.requirements}),
            empty.model_copy(update={"assumptions": change.assumptions}), *knobs]


def _change_errors(view: AgentRunView, change: ChangeSet) -> list[tuple[Optional[str], str]]:
    """(field, words) of everything `apply_changes` refuses."""
    assert view.requirements is not None
    errors: list[tuple[Optional[str], str]] = []
    for part in _parts(change):
        try:
            apply_changes(view.requirements, view.design_assumptions, part)
        except ValidationError as exc:
            errors.extend(_named_errors(exc))
        except ValueError:  # a knob outside its bounds
            (name, value), = _set_values(part.knobs).items()
            low, high = OVERRIDE_BOUNDS[name]
            errors.append((name, OUT_OF_RANGE.format(value=_number(value), low=_number(low), high=_number(high))))
    return errors


def change_problems(view: AgentRunView, change: ChangeSet) -> list[str]:
    """Why the change cannot be applied to the run, every problem in the sheet's labels; empty when it can."""
    return [_worded(field, message) for field, message in _change_errors(view, change)]


# --------------------------------------------------------------------------------------------------- the draft ---
def _assumption_values(view: AgentRunView, change: ChangeSet) -> dict[str, Any]:
    return {**view.design_assumptions.model_dump(), **_set_values(change.assumptions)}


def _knob_rows(change: Optional[ChangeSet]) -> list[dict[str, Any]]:
    """The knobs the change sets, as number boxes; `run_value` is the default every re-run starts from."""
    if change is None:
        return []
    return [{"key": name, "label": CHANGE_LABELS[name], "min": OVERRIDE_BOUNDS[name][0],
             "max": OVERRIDE_BOUNDS[name][1], "run_value": OVERRIDE_DEFAULTS[name], "value": value}
            for name, value in _set_values(change.knobs).items()]


def _depth_json(view: AgentRunView, aero_available: bool, sitl_available: bool) -> dict[str, Any]:
    recorded = run_depth_of(view)
    if recorded is None:
        return {"recorded": None, "text": UNKNOWN_DEPTH_CAPTION, "problem": None}
    problem = next(row["hint"] for row in depth_options(aero_available, sitl_available) if row["id"] == recorded)
    return {"recorded": recorded, "text": RESULT_DEPTH_LABELS[recorded], "problem": problem}


def draft_json(view: AgentRunView, request: DraftRequest, aero_available: bool, sitl_available: bool) -> dict[str, Any]:
    """The sheet for an edit of the run: the run's own values, the same with a proposal applied, and the proposal's
    review when it can run as it stands (else its problems)."""
    assert view.requirements is not None
    change = request.change
    kit = kit_form(view.fabrication).model_dump(mode="json", by_alias=True)
    run = {"requirements": form_defaults(view.requirements), "design_assumptions": view.design_assumptions.model_dump(),
           "kit": kit}
    sheet = run if change is None else {"requirements": sheet_values(view, change),
                                        "design_assumptions": _assumption_values(view, change), "kit": kit}
    problems: list[str] = [] if change is None else change_problems(view, change)
    if change is not None and not problems and not change_rows(change, view):
        problems = [_no_change_text(change)]
    reviewed = None if change is None or problems else _review_json(view, request.source, change, view.fabrication)
    return {"run_id": view.run_id, "source": request.source,
            "change": None if change is None else change.model_dump(mode="json"), "run": run, "sheet": sheet,
            "knobs": _knob_rows(change), "locked": {name: LOCKED_REASON for name in LOCKED_FIELDS},
            "kit_note": None if view.fabrication_recorded else KIT_NOT_RECORDED,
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
    is_fixed = view.requirements.group_constraint is not None
    return {name: sheet[name] for name in RequirementChanges.model_fields
            if not (name == SIZE_CLASS and (sheet[name] == AUTO or (is_fixed and sheet[name] is None)))}


def _sheet_change(view: AgentRunView, request: ReviewRequest) -> tuple[ChangeSet, list[str]]:
    """The sheet as a change set, and every problem with it. A value of the wrong shape is reported and then read as
    the run's own, so the rest of the sheet is still checked; the rules between fields wait until all are whole."""
    assert view.requirements is not None
    run_values = form_defaults(view.requirements)
    requirements = _filled(run_values, request.requirements)
    assumptions = _filled(DesignAssumptions.model_fields, request.design_assumptions)
    proposed = {} if request.original is None else _set_values(request.original.knobs)
    knobs = _filled(proposed, request.knobs)

    bad_requirements = _shape_errors(StrictRequirements, _stated_requirements(view, requirements))
    bad_assumptions = _shape_errors(StrictAssumptions, {n: assumptions[n] for n in AssumptionChanges.model_fields})
    bad_knobs = _shape_errors(StrictKnobs, knobs)
    change = sheet_change(view, {n: v for n, v in requirements.items() if n not in bad_requirements},
                          {n: v for n, v in assumptions.items() if n not in bad_assumptions},
                          {n: v for n, v in knobs.items() if n not in bad_knobs})
    refused = [(field, message) for field, message in _change_errors(view, change)
               if field is not None or not bad_requirements]
    return change, [*_unknown(request.requirements, run_values, NOT_ON_SHEET),
                    *_unknown(request.design_assumptions, DesignAssumptions.model_fields, NOT_ON_SHEET),
                    *_unknown(request.knobs, proposed, NOT_PROPOSED),
                    *locked_errors(view, requirements, assumptions),
                    *(_worded(n, words) for bad in (bad_requirements, bad_assumptions, bad_knobs)
                      for n, words in bad.items()),
                    *(_worded(field, message) for field, message in refused)]


def _critic_knobs(view: AgentRunView, change: ChangeSet) -> dict[str, str]:
    """label -> where the run ended, for each knob the change sets that the run's critic had moved off its default."""
    ended = {name: float(_number(view.sizing_overrides[name])) for name in _set_values(change.knobs)
             if name in view.sizing_overrides}
    as_change = ChangeSet(label=change.label, requirements=RequirementChanges(), assumptions=AssumptionChanges(),
                          knobs=KnobChanges(**ended))
    return {label: end for label, _default, end in change_rows(as_change, view)}


def _input_rows(view: AgentRunView, change: ChangeSet) -> list[tuple[str, str, str]]:
    ended = _critic_knobs(view, change)
    return [(label, CRITIC_KNOB.format(default=old, ended=ended[label]) if label in ended else old, new)
            for label, old, new in change_rows(change, view)]


def _booking_note(view: AgentRunView, change: ChangeSet) -> Optional[str]:
    """The engine's own words when the new run would state another mass or power than a named payload's datasheet."""
    assert view.requirements is not None
    merged: dict[str, Any] = merged_requirement_values(view.requirements, change.requirements)
    return payload_booking_note(merged["payload_model"], merged["payload_mass_kg"], merged["payload_power_w"])


def _review_json(view: AgentRunView, source: Source, change: ChangeSet,
                 settings: FabricationSettings) -> dict[str, Any]:
    """The review of a change that `change_problems` accepts: its rows, what the new run inherits, and the change to
    send back."""
    assert view.run_id is not None
    kit_rows = kit_diff(view.fabrication, settings)
    note = _booking_note(view, change)
    caption = "".join((inheritance_text(view, run_ref(view.run_id), bool(kit_rows)),
                       "" if source == MANUAL else SOURCE_NOTE.format(source=source),
                       "" if note is None else PAYLOAD_NOTE.format(note=note)))
    rows = [{INPUT_COLUMN: label, RUN_COLUMN: old, NEW_COLUMN: new}
            for label, old, new in (*_input_rows(view, change), *kit_rows)]
    return {"rows": table(rows), "caption": caption, "change": change.model_dump(mode="json")}


def review(view: AgentRunView, request: ReviewRequest) -> dict[str, Any]:
    """The sheet's change as old -> new rows, and the change set to send back. Raises ApiError 422 with every problem
    at once, or in NO_CHANGE's words when the sheet matches the run."""
    change, problems = _sheet_change(view, request)
    settings, kit_problems = settings_from_form(request.kit, view.fabrication)
    if problems or settings is None:
        raise _invalid([*problems, *kit_problems])
    kit_words = [f"{label} {old} → {new}" for label, old, new in kit_diff(view.fabrication, settings)]
    reviewed = reviewed_change(view, request.source, request.original, change, kit_words)
    if not kit_words and not change_rows(reviewed, view):
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", _no_change_text(reviewed))
    remaining = change_problems(view, reviewed)  # an unedited proposal runs as proposed, not as the sheet restates it
    if remaining:
        raise _invalid(remaining)
    return _review_json(view, request.source, reviewed, settings)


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
    settings, kit_problems = (view.fabrication, []) if request.kit is None else \
        settings_from_form(request.kit, view.fabrication)
    problems = [*change_problems(view, change), *kit_problems]
    if problems or settings is None:
        raise _invalid(problems)
    if not change_rows(change, view) and not changed_fields(view.fabrication, settings):
        raise ApiError(HTTP_UNPROCESSABLE, "invalid", _no_change_text(change))
    with_aero_cad, with_sitl = depth_flags(_rerun_depth(view, request.depth))
    check_toolchain(with_aero_cad, with_sitl, aero_available, sitl_available)
    requirements, assumptions, _knobs = apply_changes(view.requirements, view.design_assumptions, change)
    return RunSpec(requirements=requirements, with_aero_cad=with_aero_cad, with_sitl=with_sitl,
                   design_assumptions=assumptions, fabrication=settings, parse_notes=(),
                   origin=OriginRecord(kind="rerun", parent_run_id=view.run_id),
                   rerun=RerunPlan(view, change, request.source))
