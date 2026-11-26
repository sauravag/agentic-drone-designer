"""EPP wing choice and the editable hand-launch limits (requirements, sizing, SITL throw, parser, UI)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from src.agent.agent_schemas import RequirementsDraft
from src.agent.parsing import _airframe_fields, _parsed_echo
from src.schemas.assumptions import DesignAssumptions
from src.schemas.requirements import EPP_LAYOUTS, OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.sizing.mission_solver import SizingDivergenceError, size_aircraft
from src.tools.sizing.topology import (HAND_LAUNCH_MAX_MTOW_KG, HAND_LAUNCH_SPEED_MS, HAND_LAUNCH_STALL_MARGIN,
                                       effective_max_stall_speed_ms, hand_launch_limits)
from src.ui.examples import G1_HAND_LAUNCH, G1_ELECTRIC_FW

LEGACY_DIR = Path(__file__).parent / "data" / "flight_control" / "legacy_g1"
VTAIL = "single_boom_vtail_pusher"


def _hand(**changes: Any) -> OperationalRequirements:
    return OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), **changes})


def test_epp_requires_hand_launched_fixed_wing() -> None:
    assert _hand(wing_material="epp").wing_material == "epp"
    for changes in ({"runway_available": True, "launch_method": "runway"},
                    {"airframe_topology": "quadplane_vtol", "launch_method": "auto"},
                    {"launch_method": "auto", "runway_available": True}):
        with pytest.raises(ValidationError, match="hand-launched Group 1"):
            _hand(wing_material="epp", **changes)


def test_epp_allowed_on_the_two_kit_layouts_only() -> None:
    assert set(EPP_LAYOUTS) == {"pod_boom_tractor", VTAIL}
    assert _hand(wing_material="epp", airframe_layout=VTAIL).airframe_layout == VTAIL
    with pytest.raises(ValidationError):  # twin-boom: not an enabled layout at all today
        _hand(wing_material="epp", airframe_layout="twin_boom_htail_pusher")


def test_epp_layouts_match_what_the_kit_builds() -> None:
    from src.schemas.requirements import ENABLED_LAYOUTS
    assert {layout for layout, _ in ENABLED_LAYOUTS} == set(EPP_LAYOUTS)


def test_hand_launch_mtow_limit_bounds() -> None:
    assert _hand(hand_launch_max_mtow_kg=7.0).hand_launch_max_mtow_kg == 7.0
    assert _hand(hand_launch_max_mtow_kg=HAND_LAUNCH_MAX_MTOW_KG).hand_launch_max_mtow_kg == HAND_LAUNCH_MAX_MTOW_KG
    for bad in (9.5, 0.0, -1.0):
        with pytest.raises(ValidationError):
            _hand(hand_launch_max_mtow_kg=bad)
    with pytest.raises(ValidationError):
        _hand(hand_launch_max_stall_speed_ms=0.0)


def test_default_limits_equal_todays_constants() -> None:
    limits = hand_launch_limits(G1_HAND_LAUNCH)
    assert limits.max_mtow_kg == pytest.approx(9.07)
    assert limits.max_stall_speed_ms == pytest.approx(HAND_LAUNCH_SPEED_MS / HAND_LAUNCH_STALL_MARGIN)
    assert limits.max_stall_speed_ms == pytest.approx(8.33, abs=0.005)
    assert limits.throw_speed_ms == pytest.approx(10.0)


def test_effective_stall_cap_is_the_lower_one() -> None:
    assert effective_max_stall_speed_ms(_hand(hand_launch_max_stall_speed_ms=7.0)) == pytest.approx(7.0)
    assert effective_max_stall_speed_ms(_hand(max_stall_speed_ms=6.0)) == pytest.approx(6.0)
    assert effective_max_stall_speed_ms(_hand()) == pytest.approx(HAND_LAUNCH_SPEED_MS / HAND_LAUNCH_STALL_MARGIN)
    # A runway launch ignores the hand-launch limits.
    assert effective_max_stall_speed_ms(G1_ELECTRIC_FW) == G1_ELECTRIC_FW.max_stall_speed_ms


def test_sizing_failure_names_both_masses_when_over_the_edited_limit() -> None:
    sized = size_aircraft(G1_HAND_LAUNCH)
    limit = round(sized.mtow_kg / 2, 1)
    with pytest.raises(SizingDivergenceError) as err:
        size_aircraft(_hand(hand_launch_max_mtow_kg=limit))
    text = str(err.value)
    assert f"{limit:g} kg" in text and f"{sized.mtow_kg:.1f} kg" in text


def test_sizing_carries_the_launch_and_material_for_downstream_tools() -> None:
    hand = size_aircraft(_hand(hand_launch_max_stall_speed_ms=7.5))
    assert hand.hand_launch_throw_speed_ms == pytest.approx(HAND_LAUNCH_STALL_MARGIN * 7.5)
    assert hand.wing_material == "built_up" and hand.epp_panel_density_kg_m3 is None
    runway = size_aircraft(G1_ELECTRIC_FW)
    assert runway.hand_launch_throw_speed_ms is None


def test_sitl_throw_speed_follows_the_stall_cap() -> None:
    from src.tools.flight_control.flight_model import recorded_throw_speed_ms
    assert recorded_throw_speed_ms(None) == HAND_LAUNCH_SPEED_MS  # legacy records
    assert recorded_throw_speed_ms(HAND_LAUNCH_STALL_MARGIN * 7.0) == pytest.approx(8.4)
    assert hand_launch_limits(_hand(hand_launch_max_stall_speed_ms=7.0)).throw_speed_ms == pytest.approx(8.4)


def _draft(**fields: Any) -> RequirementsDraft:
    return RequirementsDraft(mission_name="x", launch_method="hand", **fields)


def test_parser_maps_epp_and_foam_wing() -> None:
    draft = _draft(wing_material="epp")
    assert _airframe_fields(draft, [])["wing_material"] == "epp"
    assert "EPP wing" in _parsed_echo(draft)
    assert "wing_material" not in _airframe_fields(_draft(), [])


def test_parser_prompt_names_epp_and_foam_wing() -> None:
    from src.agent.prompts import PARSER_SYSTEM
    assert "EPP" in PARSER_SYSTEM and "foam wing" in PARSER_SYSTEM


def test_legacy_records_without_new_fields_load() -> None:
    req = OperationalRequirements.model_validate(json.loads((LEGACY_DIR / "requirements.json").read_text()))
    assert req.wing_material == "built_up"
    assert req.hand_launch_max_mtow_kg is None and req.hand_launch_max_stall_speed_ms is None
    sizing = SizingOutput.model_validate(json.loads((LEGACY_DIR / "sizing.json").read_text()))
    assert sizing.wing_material == "built_up" and sizing.hand_launch_throw_speed_ms is None
    assert sizing.epp_panel_density_kg_m3 is None and sizing.epp_block_density_kg_m3 is None
    assumptions = DesignAssumptions.model_validate({})
    assert (assumptions.epp_panel_density_kg_m3, assumptions.epp_block_density_kg_m3) == (45.0, 60.0)


def test_foam_densities_are_bounded_assumptions() -> None:
    with pytest.raises(ValidationError):
        DesignAssumptions(epp_panel_density_kg_m3=0.0)
