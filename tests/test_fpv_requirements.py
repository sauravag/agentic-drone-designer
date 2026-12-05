"""FPV quad requirements: the parallel FpvRequirements type and record dispatch (spec section 10.2)."""

import json
from typing import get_args

import pytest
from pydantic import ValidationError

from src.schemas.fpv_requirements import (FPV_FLIGHT_TIME_LIMIT_MIN, FPV_PAYLOAD_LIMIT_KG, FPV_PAYLOAD_POWER_LIMIT_W,
                                          FPV_TW_LIMIT, FpvRequirements, load_requirements)
from src.schemas.requirements import (ISA_OFFSET_MAX_C, ISA_OFFSET_MIN_C, MAX_TAKEOFF_ALTITUDE_M,
                                      OperationalRequirements)
from tests.reference_designs import G1_ELECTRIC_FW, KIT_DESIGN_CASES, KIT_DESIGN_DIR


def test_minimal_scout_defaults() -> None:
    req = FpvRequirements(mission_name="s", fpv_profile="scout")
    assert (req.airframe_topology, req.prop_size_in, req.resolved_gps, req.payload_mass_kg) == (
        "fpv_quad", "auto", True, 0.0)


def test_freestyle_gps_defaults_off() -> None:
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle").resolved_gps is False
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle", gps_fitted=True).resolved_gps is True


def test_scout_without_gps_is_refused() -> None:
    with pytest.raises(ValidationError, match="return home"):
        FpvRequirements(mission_name="s", fpv_profile="scout", gps_fitted=False)


@pytest.mark.parametrize("size", [2, 8, 5.5])
def test_prop_size_outside_3_to_7_is_refused(size: float) -> None:
    with pytest.raises(ValidationError):
        FpvRequirements(mission_name="f", fpv_profile="freestyle", prop_size_in=size)


@pytest.mark.parametrize("size", [3, 4, 5, 6, 7, "auto"])
def test_prop_size_3_to_7_or_auto_is_accepted(size: object) -> None:
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle", prop_size_in=size).prop_size_in == size


def test_weight_cap_on_scout_is_refused() -> None:
    with pytest.raises(ValidationError, match="freestyle"):
        FpvRequirements(mission_name="s", fpv_profile="scout", weight_cap_kg=1.0)


def test_weight_cap_on_freestyle_is_accepted() -> None:
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle", weight_cap_kg=1.0).weight_cap_kg == 1.0


def test_weight_cap_above_group1_ceiling_is_refused() -> None:
    with pytest.raises(ValidationError):
        FpvRequirements(mission_name="f", fpv_profile="freestyle", weight_cap_kg=10.0)


def test_thrust_to_weight_must_exceed_one() -> None:
    with pytest.raises(ValidationError):
        FpvRequirements(mission_name="f", fpv_profile="freestyle", thrust_to_weight_min=1.0)


@pytest.mark.parametrize("field, limit", [
    ("payload_mass_kg", FPV_PAYLOAD_LIMIT_KG), ("payload_power_w", FPV_PAYLOAD_POWER_LIMIT_W),
    ("flight_time_min", FPV_FLIGHT_TIME_LIMIT_MIN), ("thrust_to_weight_min", FPV_TW_LIMIT),
    ("takeoff_altitude_m", MAX_TAKEOFF_ALTITUDE_M), ("isa_temperature_offset_c", ISA_OFFSET_MAX_C)])
def test_upper_bounds_are_inclusive_and_refuse_beyond(field: str, limit: float) -> None:
    # Arrange
    base = {"mission_name": "f", "fpv_profile": "freestyle"}
    # Act + Assert: the limit itself is accepted, a unit-leak value above it is refused
    assert getattr(FpvRequirements(**base, **{field: limit}), field) == limit
    with pytest.raises(ValidationError):
        FpvRequirements(**base, **{field: limit + 1.0})


@pytest.mark.parametrize("field, value", [
    ("takeoff_altitude_m", -1.0), ("isa_temperature_offset_c", ISA_OFFSET_MIN_C - 1.0),
    ("payload_mass_kg", -0.1), ("payload_power_w", -0.1), ("flight_time_min", 0.0)])
def test_lower_bounds_are_refused(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        FpvRequirements(mission_name="f", fpv_profile="freestyle", **{field: value})


def test_site_bounds_match_fixed_wing() -> None:
    for field in ("takeoff_altitude_m", "isa_temperature_offset_c"):
        assert FpvRequirements.model_fields[field].metadata == OperationalRequirements.model_fields[field].metadata


def test_fixed_wing_fields_are_refused_on_fpv() -> None:
    with pytest.raises(ValidationError, match="extra"):
        FpvRequirements(mission_name="f", fpv_profile="freestyle", cruise_speed_ms=20.0)


def test_fpv_requirements_are_frozen() -> None:
    req = FpvRequirements(mission_name="f", fpv_profile="freestyle")
    with pytest.raises(ValidationError):
        req.mission_name = "other"  # type: ignore[misc]


def test_fpv_fields_are_refused_on_fixed_wing() -> None:
    data = G1_ELECTRIC_FW.model_dump()
    for extra in ({"fpv_profile": "scout"}, {"airframe_topology": "fpv_quad"}):
        with pytest.raises(ValidationError):
            OperationalRequirements.model_validate({**data, **extra})


def test_auto_topology_never_resolves_to_fpv() -> None:
    assert get_args(OperationalRequirements.model_fields["airframe_topology"].annotation) == (
        "fixed_wing", "quadplane_vtol", "auto")


def test_load_requirements_dispatches_on_topology() -> None:
    assert isinstance(load_requirements({"mission_name": "f", "airframe_topology": "fpv_quad",
                                         "fpv_profile": "freestyle"}), FpvRequirements)
    assert load_requirements(G1_ELECTRIC_FW.model_dump()) == G1_ELECTRIC_FW


def test_load_requirements_refuses_bad_fpv_record() -> None:
    with pytest.raises(ValidationError):
        load_requirements({"mission_name": "f", "airframe_topology": "fpv_quad"})


@pytest.mark.parametrize("case", KIT_DESIGN_CASES)
def test_saved_records_load_unchanged(case: str) -> None:
    data = json.loads((KIT_DESIGN_DIR / case / "requirements.json").read_text())
    assert load_requirements(data) == OperationalRequirements.model_validate(data)
