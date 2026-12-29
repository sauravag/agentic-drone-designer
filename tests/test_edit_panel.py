"""Edit and re-run: which fields the edit panel holds and how an edit becomes a change set."""

from pathlib import Path
from typing import Any

import pytest

from src.schemas.changes import LABEL_MAX_LEN
from src.schemas.requirements import HAND_LAUNCH_DEFAULTS
from src.ui import edit_panel, form_sync, review_widgets, run_depth
from src.ui.agent_service import AgentRunView
from src.ui.edit_panel import EDITABLE_FIELDS, edit_values, manual_change
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE
from tests.reference_designs import G1_ELECTRIC_FW


@pytest.fixture()
def run_view(tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW)


def test_edit_values_cover_every_requirement_field(run_view: AgentRunView) -> None:
    values = edit_values(run_view)
    # G1 runs with an auto size class and the auto battery chemistry (AUTO_WHEN_NONE; the chemistry came in 672cb45d)
    assert set(EDITABLE_FIELDS) - set(values) == {"group_constraint", "battery_chemistry"}
    assert values["endurance_hours"] == 2.0


def test_edit_values_give_unset_hand_limits_their_defaults(run_view: AgentRunView) -> None:
    values = edit_values(run_view)
    assert {name: values[name] for name in HAND_LAUNCH_DEFAULTS} == HAND_LAUNCH_DEFAULTS


def test_manual_change_keeps_only_the_edited_fields(run_view: AgentRunView) -> None:
    change = manual_change(run_view, {**edit_values(run_view), "endurance_hours": 8.0})
    assert change.requirements.model_dump(exclude_none=True) == {"endurance_hours": 8.0}
    assert change.label == "Endurance (h) 2 → 8"


def test_manual_change_ignores_unedited_hand_limits_and_auto_group(run_view: AgentRunView) -> None:  # Review Focus 4
    assert manual_change(run_view, edit_values(run_view)).is_empty()


def test_a_hand_limit_typed_at_the_default_counts_as_unedited(run_view: AgentRunView) -> None:
    nudged = HAND_LAUNCH_DEFAULTS["hand_launch_max_mtow_kg"] + HAND_LIMIT_FORM_TOLERANCE / 2
    values: dict[str, Any] = {**edit_values(run_view), "hand_launch_max_mtow_kg": nudged}
    assert manual_change(run_view, values).is_empty()


def test_a_none_value_counts_as_unedited_defensively(run_view: AgentRunView) -> None:
    assert manual_change(run_view, {**edit_values(run_view), "endurance_hours": None}).is_empty()


def test_a_long_label_is_cut(run_view: AgentRunView) -> None:
    values = {**edit_values(run_view), "endurance_hours": 8.0, "combat_radius_km": 120.0,
              "cruise_speed_ms": 30.0, "service_ceiling_m": 3000.0, "design_wind_ms": 9.0, "payload_mass_kg": 0.9,
              "takeoff_altitude_m": 1500.0}
    assert len(manual_change(run_view, values).label) <= LABEL_MAX_LEN


def test_the_old_value_of_an_edited_row_is_the_runs_own(run_view: AgentRunView) -> None:
    assert edit_panel._old_text(run_view, "endurance_hours", 1.5) == "2"
    assert edit_panel._old_text(run_view, "propulsion_type", "series_hybrid") == "auto"


def test_choice_labels_are_plain_words() -> None:
    assert review_widgets.choice_label("airframe_layout", "pod_boom_tractor") != "pod_boom_tractor"
    assert review_widgets.choice_label("group_constraint", 2) == "Group 2"
    assert review_widgets.choice_label("propulsion_type", "electric") == "electric"


def test_the_caption_note_for_a_fixed_size_class(run_view: AgentRunView) -> None:
    pinned = AgentRunView("converged", run_id="r1", out_dir=run_view.out_dir,
                          requirements=G1_ELECTRIC_FW.model_copy(update={"group_constraint": 2}))
    assert "Size class auto can be set only in the form" in edit_panel._caption(pinned, 1)
    assert "Size class is auto" in edit_panel._caption(run_view, 1)


def test_a_depth_difference_marks_the_form_edited(run_view: AgentRunView, monkeypatch: pytest.MonkeyPatch) -> None:
    stages = {"aero_cad": True, "sitl": True}
    view = AgentRunView("converged", run_id="r1", out_dir=run_view.out_dir, requirements=G1_ELECTRIC_FW,
                        run_stages=stages)
    pending = form_sync.PendingInputs("r1", G1_ELECTRIC_FW, view.design_assumptions, "full")
    monkeypatch.setattr(run_depth, "depth_widget_values", lambda depth, *a, **k: {run_depth.RUN_DEPTH_KEY: depth})
    monkeypatch.setattr(form_sync.fabrication_panel, "shows", lambda settings: True)
    state: dict[str, Any] = dict(form_sync._widget_values(pending))
    monkeypatch.setattr(form_sync.st, "session_state", state)
    assert form_sync._is_edited(view) is False
    state[run_depth.RUN_DEPTH_KEY] = "quick"
    assert form_sync._is_edited(view) is True


def test_every_literal_select_has_plain_words() -> None:
    for section, model in review_widgets.SECTIONS.items():
        for field in model.model_fields:
            for value in review_widgets.field_choices(section, field) or ():
                if field != "payload_model":
                    assert "_" not in review_widgets.choice_label(field, value), (field, value)
