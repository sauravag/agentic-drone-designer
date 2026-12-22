"""An edited mission sheet becomes a change set, and the review's words and labels (Streamlit-free)."""
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.changes import LABEL_MAX_LEN, AssumptionChanges, ChangeSet, apply_changes
from src.schemas.payload_catalog import payload_booking_note, payload_spec
from src.schemas.requirements import (ARK_JETSON_PAB, CUBE_ORANGE_PLUS, HAND_LAUNCH_DEFAULTS, OperationalRequirements)
from src.schemas.state import RunLineage
from src.ui import edit_change, edit_panel
from src.ui.agent_service import AgentRunView
from src.ui.change_format import change_rows
from src.ui.edit_change import (EDITABLE_FIELDS, LOCKED_FIELDS, NO_EDIT_LABEL, edited_label, inheritance_text,
                                locked_errors, reviewed_change, same_effect, sheet_change, sheet_values)
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE, form_defaults
from tests.reference_designs import CASES, G1_CUSTOM_PAYLOAD, G1_ELECTRIC_FW

ASSUMED: dict[str, Any] = DEFAULT_ASSUMPTIONS.model_dump()
STARLING = "NextVision Starling"
KIT = ["Bed width (mm) 600 → 500"]


def _view(req: OperationalRequirements, tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=req)


@pytest.fixture()
def run_view(tmp_path: Path) -> AgentRunView:
    return _view(G1_ELECTRIC_FW, tmp_path)


def _sheet(view: AgentRunView, **edits: Any) -> dict[str, Any]:
    assert view.requirements is not None
    return {**form_defaults(view.requirements), **edits}


def _proposal(label: str = "Try it", knobs: dict[str, float] | None = None, **req: Any) -> ChangeSet:
    return ChangeSet.model_validate({"label": label, "requirements": req, "assumptions": {}, "knobs": knobs or {}})


def _stated(change: ChangeSet) -> dict[str, Any]:
    return change.requirements.model_dump(exclude_none=True)


def _applied(view: AgentRunView, change: ChangeSet) -> OperationalRequirements:
    assert view.requirements is not None
    return apply_changes(view.requirements, view.design_assumptions, change)[0]


# ------------------------------------------------------------------------------ sheet -> change set ---
def test_a_sheet_edit_is_only_what_differs(run_view: AgentRunView) -> None:
    change = sheet_change(run_view, _sheet(run_view, endurance_hours=8.0),
                          {**ASSUMED, "battery_reserve_fraction": 0.25}, {"aspect_ratio": 14.0})
    assert _stated(change) == {"endurance_hours": 8.0}
    assert change.assumptions.model_dump(exclude_none=True) == {"battery_reserve_fraction": 0.25}
    assert change.knobs.model_dump(exclude_none=True) == {"aspect_ratio": 14.0}
    assert change.label == NO_EDIT_LABEL


@pytest.mark.parametrize("case", sorted(CASES))
def test_an_untouched_sheet_is_no_change(case: str, tmp_path: Path) -> None:
    view = _view(CASES[case], tmp_path)
    from_browser = json.loads(json.dumps(_sheet(view)))
    assert sheet_change(view, from_browser, ASSUMED, {}).is_empty()
    assert locked_errors(view, from_browser, ASSUMED) == []


def test_an_untouched_sheet_of_a_sized_and_reopened_run_is_no_change(quick_view: AgentRunView) -> None:
    req = quick_view.requirements
    assert req is not None and req.group_constraint is None and payload_spec(req.payload_model) is not None
    sheet, assumed = _sheet(quick_view), quick_view.design_assumptions.model_dump()
    assert sheet_change(quick_view, sheet, assumed, {}).is_empty()
    assert locked_errors(quick_view, sheet, assumed) == []
    group = sheet_change(quick_view, {**sheet, "group_constraint": 2}, assumed, {})
    assert _stated(group) == {"group_constraint": 2}


def test_a_new_payload_on_a_sized_run_keeps_the_mass_on_the_sheet(quick_view: AgentRunView) -> None:
    req = quick_view.requirements
    assert req is not None
    assumed = quick_view.design_assumptions.model_dump()
    change = sheet_change(quick_view, _sheet(quick_view, payload_model=STARLING), assumed, {})
    assert _stated(change) == {"payload_model": STARLING, "payload_mass_kg": req.payload_mass_kg,
                               "payload_power_w": req.payload_power_w}
    # recorded as the sheet says; sizing still books the datasheet, which the engine's own note says
    new = _applied(quick_view, change)
    assert payload_booking_note(new.payload_model, new.payload_mass_kg, new.payload_power_w) is not None


def test_a_fixed_size_class_can_be_set_on_an_auto_run(run_view: AgentRunView) -> None:
    assert _stated(sheet_change(run_view, _sheet(run_view, group_constraint=2), ASSUMED, {})) == {"group_constraint": 2}


def test_auto_never_reaches_a_change_set(tmp_path: Path) -> None:
    pinned = _view(G1_ELECTRIC_FW.model_copy(update={"group_constraint": 2}), tmp_path)
    assert sheet_change(pinned, _sheet(pinned, group_constraint="auto"), ASSUMED, {}).is_empty()


def test_a_hand_limit_shown_to_two_decimals_is_unedited(run_view: AgentRunView) -> None:
    nudged = HAND_LAUNCH_DEFAULTS["hand_launch_max_mtow_kg"] + HAND_LIMIT_FORM_TOLERANCE / 2
    assert sheet_change(run_view, _sheet(run_view, hand_launch_max_mtow_kg=nudged), ASSUMED, {}).is_empty()
    assert _stated(sheet_change(run_view, _sheet(run_view, hand_launch_max_mtow_kg=5.0), ASSUMED, {})) == {
        "hand_launch_max_mtow_kg": 5.0}


def test_the_sheet_wins_over_implied_values(tmp_path: Path) -> None:  # Review Focus 1
    custom = _view(G1_CUSTOM_PAYLOAD, tmp_path)
    change = sheet_change(custom, _sheet(custom, payload_model=STARLING), ASSUMED, {})
    assert _stated(change)["payload_mass_kg"] == G1_CUSTOM_PAYLOAD.payload_mass_kg
    assert _applied(custom, change).payload_mass_kg == G1_CUSTOM_PAYLOAD.payload_mass_kg

    ark = _view(OperationalRequirements.model_validate(
        {**G1_ELECTRIC_FW.model_dump(), "flight_controller": ARK_JETSON_PAB}), tmp_path)
    change = sheet_change(ark, _sheet(ark, flight_controller=CUBE_ORANGE_PLUS, companion_computer=False), ASSUMED, {})
    assert _applied(ark, change).companion_computer is False


def test_moving_to_the_ark_stack_states_no_companion(run_view: AgentRunView) -> None:
    sheet = _sheet(run_view, flight_controller=ARK_JETSON_PAB, companion_computer=True)
    assert _stated(sheet_change(run_view, sheet, ASSUMED, {})) == {"flight_controller": ARK_JETSON_PAB}


@pytest.mark.parametrize("edits", [{"endurance_hours": "long"}, {"hand_launch_max_mtow_kg": "heavy"},
                                   {"group_constraint": 7}])
def test_wrong_types_raise_a_validation_error(run_view: AgentRunView, edits: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        sheet_change(run_view, _sheet(run_view, **edits), ASSUMED, {})


# -------------------------------------------------------------------------------- change set -> sheet ---
def test_a_proposal_moves_only_its_own_fields_on_the_sheet(run_view: AgentRunView) -> None:
    assert sheet_values(run_view, _proposal(endurance_hours=3.0)) == _sheet(run_view, endurance_hours=3.0)
    spec = payload_spec(STARLING)
    assert spec is not None
    assert sheet_values(run_view, _proposal(payload_model=STARLING)) == _sheet(
        run_view, payload_model=STARLING, payload_mass_kg=spec.mass_kg, payload_power_w=spec.power_w)


def test_same_effect_compares_what_would_run(run_view: AgentRunView) -> None:
    default = HAND_LAUNCH_DEFAULTS["hand_launch_max_mtow_kg"]
    assert same_effect(run_view, _proposal(endurance_hours=2.0), _proposal())  # restates the run's value
    assert same_effect(run_view, _proposal(hand_launch_max_mtow_kg=default), _proposal())
    assert not same_effect(run_view, _proposal(endurance_hours=3.0), _proposal())
    assert not same_effect(run_view, _proposal(knobs={"aspect_ratio": 14.0}), _proposal())
    reserve = ChangeSet.model_validate({"label": "x", "requirements": {}, "knobs": {},
                                        "assumptions": {"battery_reserve_fraction": 0.25}})
    assert not same_effect(run_view, reserve, _proposal())


# --------------------------------------------------------------------------------------- locked fields ---
def test_every_sheet_field_is_either_editable_or_locked() -> None:
    assert set(OperationalRequirements.model_fields) - set(EDITABLE_FIELDS) == {"mission_name", "payload_sensor_type"}
    assert set(DesignAssumptions.model_fields) - set(AssumptionChanges.model_fields) == {
        "epp_panel_density_kg_m3", "epp_block_density_kg_m3"}
    assert set(LOCKED_FIELDS) == {"mission_name", "payload_sensor_type", "epp_panel_density_kg_m3",
                                  "epp_block_density_kg_m3"}


def test_locked_fields_and_auto_size_are_refused_in_words(run_view: AgentRunView, tmp_path: Path) -> None:
    assert locked_errors(run_view, _sheet(run_view, mission_name="Other"), ASSUMED) == [
        "Mission name: Can be changed only in a new design."]
    everything = locked_errors(run_view, _sheet(run_view, mission_name="Other", payload_sensor_type="sar"),
                               {**ASSUMED, "epp_panel_density_kg_m3": 99.0, "epp_block_density_kg_m3": 99.0})
    assert everything == [f"{label}: Can be changed only in a new design." for label in (
        "Mission name", "Sensor type (Custom payload)", "EPP panel density (kg/m³)", "EPP block density (kg/m³)")]
    pinned = _view(G1_ELECTRIC_FW.model_copy(update={"group_constraint": 2}), tmp_path)
    for blank in ("auto", None):
        assert locked_errors(pinned, _sheet(pinned, group_constraint=blank), ASSUMED) == [
            "Size class (US DoD group): Can be changed only in a new design."]
    assert locked_errors(pinned, _sheet(pinned, group_constraint=1), ASSUMED) == []


# ---------------------------------------------------------------------------------- the reviewed change ---
def test_an_unedited_proposal_keeps_its_own_change_and_label(run_view: AgentRunView) -> None:
    for original in (_proposal(payload_model=STARLING), _proposal(group_constraint=2),
                     _proposal(endurance_hours=2.0, combat_radius_km=30.0)):
        change = sheet_change(run_view, sheet_values(run_view, original), ASSUMED, {})
        assert reviewed_change(run_view, "chat", original, change, []) is original


def test_an_edited_proposal_is_labelled_edited(run_view: AgentRunView) -> None:
    original = _proposal("Longer", endurance_hours=3.0)
    change = sheet_change(run_view, _sheet(run_view, endurance_hours=4.0), ASSUMED, {})
    edited = reviewed_change(run_view, "option", original, change, [])
    assert edited.label == "Longer (edited)" and _stated(edited) == {"endurance_hours": 4.0}
    same = sheet_change(run_view, _sheet(run_view, endurance_hours=3.0), ASSUMED, {})
    assert reviewed_change(run_view, "option", original, same, KIT).label == "Longer (edited); kit settings changed"


def test_labels_for_manual_and_kit_changes(run_view: AgentRunView) -> None:
    empty = sheet_change(run_view, _sheet(run_view), ASSUMED, {})
    longer = sheet_change(run_view, _sheet(run_view, endurance_hours=8.0), ASSUMED, {})
    assert reviewed_change(run_view, "manual", None, empty, []).label == NO_EDIT_LABEL
    assert reviewed_change(run_view, "manual", None, longer, []).label == "Endurance (h) 2 → 8"
    assert reviewed_change(run_view, "manual", None, empty, KIT).label == "Kit settings: Bed width (mm) 600 → 500"
    assert reviewed_change(run_view, "manual", None, longer, KIT).label == "Endurance (h) 2 → 8; kit settings changed"


def test_a_proposal_set_back_with_a_kit_edit_is_labelled_by_the_kit(run_view: AgentRunView) -> None:
    original = _proposal("Longer", endurance_hours=3.0)
    set_back = sheet_change(run_view, _sheet(run_view), ASSUMED, {})
    assert reviewed_change(run_view, "option", original, set_back, KIT).label == "Kit settings: Bed width (mm) 600 → 500"
    assert reviewed_change(run_view, "option", original, set_back, []).label == "Longer (edited)"


def test_a_knob_set_back_with_a_kit_edit_is_labelled_by_the_kit(run_view: AgentRunView) -> None:
    original = _proposal("Wider wing", knobs={"aspect_ratio": 14.0})
    stated = ChangeSet.model_validate({"label": NO_EDIT_LABEL, "requirements": {}, "assumptions": {},
                                       "knobs": {"aspect_ratio": 12.0}})  # not empty, yet it moves nothing
    assert not stated.is_empty() and not change_rows(stated, run_view)
    assert reviewed_change(run_view, "chat", original, stated, KIT).label == "Kit settings: Bed width (mm) 600 → 500"
    set_back = sheet_change(run_view, _sheet(run_view), ASSUMED, {"aspect_ratio": 12.0})
    assert reviewed_change(run_view, "chat", original, set_back, KIT).label == "Kit settings: Bed width (mm) 600 → 500"


def test_a_long_label_keeps_both_suffixes(run_view: AgentRunView) -> None:
    original = _proposal("x" * LABEL_MAX_LEN, endurance_hours=3.0)
    change = sheet_change(run_view, _sheet(run_view, endurance_hours=4.0), ASSUMED, {})
    label = reviewed_change(run_view, "option", original, change, KIT).label
    assert len(label) == LABEL_MAX_LEN and label.endswith(" (edited); kit settings changed")
    assert label.startswith("x" * 50)


def test_a_knob_set_back_to_its_default_is_not_stated(run_view: AgentRunView) -> None:
    assert sheet_change(run_view, _sheet(run_view), ASSUMED, {"aspect_ratio": 12.0, "tail_volume_h": 0.5}).is_empty()
    change = sheet_change(run_view, _sheet(run_view), ASSUMED, {"aspect_ratio": 12.0, "tail_volume_h": 0.6})
    assert change.knobs.model_dump(exclude_none=True) == {"tail_volume_h": 0.6}
    # the engine runs the same either way: a knob left out is at its default
    assert apply_changes(run_view.requirements, run_view.design_assumptions, change)[2] == {"tail_volume_h": 0.6}
    stating = ChangeSet.model_validate({"label": "x", "requirements": {}, "assumptions": {}, "knobs": {"aspect_ratio": 12.0}})
    assert same_effect(run_view, stating, sheet_change(run_view, _sheet(run_view), ASSUMED, {}))


def _approved(view: AgentRunView, **knobs: float) -> AgentRunView:
    """`view` as a re-run whose reviewed change set `knobs`."""
    return replace(view, lineage=RunLineage(parent_run_id="r0", change_source="chat",
                                            change_set=_proposal("Earlier", knobs=knobs)))


def test_a_default_on_an_approved_knob_is_stated_and_is_a_change(run_view: AgentRunView) -> None:
    parent = _approved(run_view, aspect_ratio=14.0)
    back = sheet_change(parent, _sheet(parent), ASSUMED, {"aspect_ratio": 12.0, "tail_volume_h": 0.5})
    assert back.knobs.model_dump(exclude_none=True) == {"aspect_ratio": 12.0}
    assert reviewed_change(parent, "manual", None, back, []).label == "Aspect ratio 14 → 12"
    kept = sheet_change(parent, _sheet(parent), ASSUMED, {"aspect_ratio": 14.0})
    assert kept.knobs.aspect_ratio == 14.0
    assert reviewed_change(parent, "manual", None, kept, []).label == NO_EDIT_LABEL
    assert reviewed_change(parent, "manual", None, kept, KIT).label == "Kit settings: Bed width (mm) 600 → 500"
    assert not same_effect(parent, back, kept)


def test_a_blank_reads_as_unchanged(run_view: AgentRunView) -> None:
    blanks = {name: None for name in ("endurance_hours", "payload_mass_kg", "combat_radius_km")}
    change = sheet_change(run_view, _sheet(run_view, **blanks), {**ASSUMED, "battery_reserve_fraction": None},
                          {"aspect_ratio": None})
    assert change.is_empty()


def test_long_labels_are_cut_and_keep_their_suffix(run_view: AgentRunView) -> None:
    many = sheet_change(run_view, _sheet(run_view, endurance_hours=8.0, combat_radius_km=120.0, cruise_speed_ms=30.0,
                                         service_ceiling_m=3000.0, design_wind_ms=9.0), ASSUMED, {})
    label = reviewed_change(run_view, "manual", None, many, KIT).label
    assert len(label) == LABEL_MAX_LEN and label.endswith("; kit settings changed")
    empty = sheet_change(run_view, _sheet(run_view), ASSUMED, {})
    assert len(reviewed_change(run_view, "manual", None, empty, KIT * 9).label) == LABEL_MAX_LEN
    assert edited_label("x" * LABEL_MAX_LEN) == "x" * (LABEL_MAX_LEN - len(" (edited)")) + " (edited)"


# ------------------------------------------------------------------------------------------------ copy ---
def test_the_inheritance_line_names_the_run_its_depth_and_its_kit(tmp_path: Path) -> None:
    view = AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW,
                        run_stages={"aero_cad": False, "sitl": False})
    start = "Applies to a new run based on run r1, at its depth (Quick) and with "
    assert inheritance_text(view, "run r1") == f"{start}its kit settings."
    assert inheritance_text(view, "run r1", kit_edited=True) == f"{start}the kit settings you edited."
    assert edit_panel.inheritance_text(view, 3).startswith("Applies to a new run based on #3, at")
    assert edit_panel.inheritance_text(view, None).startswith("Applies to a new run based on `r1`, at")


def test_the_review_copy_is_streamlits() -> None:
    assert (edit_change.EDIT_LABEL, edit_change.REVIEW_HEADING, edit_change.RERUN_LABEL, edit_change.CANCEL_LABEL,
            edit_change.RERUN_NOT_STARTED, edit_change.RERUN_FAILURE) == (
        "Edit and re-run", "Review the change", "Re-run", "Cancel", "Re-run not started",
        "The re-run failed unexpectedly; details are in the server log.")
