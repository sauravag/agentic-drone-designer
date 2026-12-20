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
    """Each EPP layout is one the laser-cut kit has parts for, and every layout part set the kit builds is offered."""
    from src.tools.fabrication.build_kit import BUILT_LAYOUT_PARTS  # noqa: PLC0415 (the CAD stack)
    from src.tools.sizing.layouts import layout_spec  # noqa: PLC0415

    specs = {name: layout_spec(name) for name in EPP_LAYOUTS}
    assert {(s.tail, s.propeller, s.booms) for s in specs.values()} == BUILT_LAYOUT_PARTS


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
    # The sized MTOW is quoted to 3 decimals since kit-fix ruling K-74 (ceiling messages never round the excess away)
    assert f"{limit:g} kg" in text and f"{sized.mtow_kg:.3f} kg" in text


# Later-queue Task 15: at a 7.5 m/s cap the electric design sizes to 10.0 kg, past the 9.07 kg hand-launch limit, and
# only the hybrid fallback closed it, on the retired 0.35 kW estimate genset (1.6 kg). On the real gensets (Task 13c,
# 641e695: the lightest is 3.26 kg) neither powertrain closes, so the test caps the stall at 8.0 m/s (electric,
# 7.79 kg).
EDITED_STALL_CAP_MS: float = 8.0


def test_sizing_carries_the_launch_and_material_for_downstream_tools() -> None:
    hand = size_aircraft(_hand(hand_launch_max_stall_speed_ms=EDITED_STALL_CAP_MS))
    assert hand.hand_launch_throw_speed_ms == pytest.approx(HAND_LAUNCH_STALL_MARGIN * EDITED_STALL_CAP_MS)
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


EPP_FABRICATION_FIELDS = frozenset({"epp_max_panel_length_m", "epp_belly_pad_thickness_m", "epp_nose_block_length_m",
                                    "epp_panel_crush_allow_pa", "epp_block_crush_allow_pa", "epp_bond_shear_allow_pa"})
# The legacy G1 record re-run on master (e544ea0, before the EPP wing): MTOW, empty and battery mass, and the BOM
# Re-baselined 2026-12-02 (electrical phase 2: named avionics; the record still loads and re-runs as a built-up design)
# and again 2026-12-02 for the final-review fixes (rails of ruling F-1, analog module of F-2: 4.114 -> 4.199 kg).
# Step 1 re-baseline (kit-fix spec §5.1): 4.199 -> 4.278 kg; sizing books the rounded pack (18650 high-drain 2S16P,
# 1.441 kg, on the 2S set the match now settles on) instead of the continuous 1.412 kg estimate.
# Payload placement Phase A Task 5 (4197bd1): 4.278 -> 4.267 kg. The record's untyped Custom 1 kg payload matches the
# LiDAR class, which is internal, so the wiring estimate runs its feed from the constant section, not the nose bay
# (wiring 0.1975 -> 0.1899 kg); the pack and BOM do not change.
# Task 11c: the LiDAR class was removed from the catalogue (user decision 2026-12-17), so the record's 1 kg Custom
# payload matches the lightest internal-mount class at or above it (Task 11c ruling, Decision 2: an untyped Custom is
# an internal nadir box), the Comms relay radio (1.5 kg); it is still booked at the stated 1 kg with no sensor type,
# so the sizing figures do not move.
LEGACY_MASTER_MTOW_KG = 4.266959079127029
LEGACY_MASTER_EMPTY_KG = 1.8259590791270293
LEGACY_MASTER_BATTERY_KG = 1.441
LEGACY_MASTER_BOM = {
    "battery": ("Li-ion 18650 high-drain 2.5Ah 2S16P", 1.441), "cruise_esc": ("ESC 60A 2S", 0.0226),
    "cruise_motor": ("Outrunner 2212-1713KV", 0.056), "cruise_propeller": ("Carbon cruise prop 10x8in", 0.02),
    "flight_controller": ("CubePilot Cube Orange+ (ADS-B carrier)", 0.073), "payload": ("Comms relay radio", 1.5),
}


def test_legacy_fabrication_settings_without_the_epp_fields_load_with_the_defaults() -> None:
    from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings  # noqa: PLC0415

    saved = DEFAULT_FABRICATION.model_dump(mode="json")
    assert EPP_FABRICATION_FIELDS <= saved.keys()
    legacy = json.dumps({k: v for k, v in saved.items() if k not in EPP_FABRICATION_FIELDS})
    loaded = FabricationSettings.model_validate_json(legacy)
    assert loaded == DEFAULT_FABRICATION


def test_legacy_record_re_runs_unchanged_through_sizing_and_the_bom(tmp_path: Path) -> None:
    from src.tools.database.matcher import select_bom  # noqa: PLC0415
    from src.tools.database.seed_data import seed_database  # noqa: PLC0415
    from src.tools.sizing.mission_solver import component_needs  # noqa: PLC0415

    req = OperationalRequirements.model_validate(json.loads((LEGACY_DIR / "requirements.json").read_text()))
    sizing = size_aircraft(req)
    assert sizing.wing_material == "built_up"
    assert (sizing.mtow_kg, sizing.empty_mass_kg, sizing.battery_mass_kg) == pytest.approx(
        (LEGACY_MASTER_MTOW_KG, LEGACY_MASTER_EMPTY_KG, LEGACY_MASTER_BATTERY_KG), rel=1e-9)
    bom = select_bom(seed_database(tmp_path / "catalog.db"), component_needs(sizing, req))
    parts = {name: (part.name, part.mass_kg) for name in LEGACY_MASTER_BOM if (part := getattr(bom, name)) is not None}
    assert parts == LEGACY_MASTER_BOM


def test_foam_densities_are_bounded_assumptions() -> None:
    with pytest.raises(ValidationError):
        DesignAssumptions(epp_panel_density_kg_m3=0.0)


def test_ui_hand_launch_bounds_read_the_schema_limits() -> None:
    from src.schemas.requirements import HAND_LAUNCH_MTOW_CEILING_KG, MAX_HAND_LAUNCH_STALL_CAP_MS  # noqa: PLC0415
    from src.ui.presenters import NUMBER_FIELDS  # noqa: PLC0415

    upper = {name: high for name, _, high, *_ in NUMBER_FIELDS["Hand launch"]}
    assert upper == {"hand_launch_max_mtow_kg": HAND_LAUNCH_MTOW_CEILING_KG,
                     "hand_launch_max_stall_speed_ms": MAX_HAND_LAUNCH_STALL_CAP_MS}
