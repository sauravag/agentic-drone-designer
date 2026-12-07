"""Edit and re-run: which fields the edit panel holds and how an edit becomes a change set."""

from pathlib import Path
from typing import Any

import pytest

from src.schemas.requirements import HAND_LAUNCH_DEFAULTS
from src.ui.agent_service import AgentRunView
from src.ui.edit_panel import EDITABLE_FIELDS, edit_values, manual_change
from src.schemas.changes import LABEL_MAX_LEN
from tests.reference_designs import G1_ELECTRIC_FW


@pytest.fixture()
def run_view(tmp_path: Path) -> AgentRunView:
    return AgentRunView("converged", run_id="r1", out_dir=tmp_path, requirements=G1_ELECTRIC_FW)


def test_edit_values_cover_every_requirement_field(run_view: AgentRunView) -> None:
    values = edit_values(run_view)
    assert set(EDITABLE_FIELDS) - set(values) == {"group_constraint"}  # G1 runs with an auto size class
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
    values: dict[str, Any] = {**edit_values(run_view), "hand_launch_max_mtow_kg": HAND_LAUNCH_DEFAULTS["hand_launch_max_mtow_kg"] + 0.001}
    assert manual_change(run_view, values).is_empty()


def test_a_cleared_box_counts_as_unedited(run_view: AgentRunView) -> None:
    assert manual_change(run_view, {**edit_values(run_view), "endurance_hours": None}).is_empty()


def test_a_long_label_is_cut(run_view: AgentRunView) -> None:
    values = {**edit_values(run_view), "endurance_hours": 8.0, "combat_radius_km": 120.0,
              "cruise_speed_ms": 30.0, "service_ceiling_m": 3000.0, "design_wind_ms": 9.0, "payload_mass_kg": 0.9,
              "takeoff_altitude_m": 1500.0}
    assert len(manual_change(run_view, values).label) <= LABEL_MAX_LEN
