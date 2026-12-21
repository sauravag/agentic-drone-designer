"""parse_preview: the LLM's reading of a mission, as only the fields the text stated; FPV; the rate limiter."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from src.agent.agent_schemas import Altitude, Distance, Mass, Speed, Temperature
from src.agent.parse_preview import FPV_CLARIFICATION, preview
from src.api.limits import RateLimiter
from src.schemas.payload_catalog import PAYLOADS
from src.schemas.requirements import MISSION_NAME_MAX_CHARS
from tests.agent_fakes import SRS_DRAFT, SRS_PROMPT, ScriptedLLM


def test_a_full_request_fills_only_the_stated_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT), SRS_PROMPT, catalog)
    assert result.status == "ok"
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5, "payload_sensor_type": "eo_ir",
                                   "endurance_hours": 6.0, "combat_radius_km": 80.0, "runway_available": False,
                                   "airframe_topology": "quadplane_vtol", "group_constraint": 2}
    assert result.notes[0].startswith("Read from the request:")


def test_a_missing_fact_returns_the_question_and_the_partial_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT.model_copy(update={"endurance": None})), "x", catalog)
    assert result.status == "clarification"
    assert result.clarification == "Please specify the endurance (time on station) for this mission."
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5,
                                   "payload_sensor_type": "eo_ir", "combat_radius_km": 80.0,
                                   "runway_available": False, "group_constraint": 2}
    assert result.notes == ()


def test_preview_lists_the_stated_sensor(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT), SRS_PROMPT, catalog)
    assert result.fields["payload_sensor_type"] == "eo_ir"
    unstated = SRS_DRAFT.model_copy(update={"payload_sensor": None})
    assert "payload_sensor_type" not in preview(ScriptedLLM(draft=unstated), SRS_PROMPT, catalog).fields


def test_a_named_model_does_not_state_a_sensor_type(catalog):
    named = SRS_DRAFT.model_copy(update={"payload_model": "SIYI ZT30", "payload_sensor": "multispectral"})
    result = preview(ScriptedLLM(draft=named), SRS_PROMPT, catalog)
    assert "payload_sensor_type" not in result.fields
    incomplete = named.model_copy(update={"endurance": None})
    assert "payload_sensor_type" not in preview(ScriptedLLM(draft=incomplete), "x", catalog).fields


def test_an_fpv_request_is_a_clarification_without_an_llm_call(catalog):
    llm = ScriptedLLM()
    result = preview(llm, "Design a 7-inch FPV quad for scouting", catalog)
    assert (result.status, result.clarification, llm.calls) == ("clarification", FPV_CLARIFICATION, [])
    assert preview(ScriptedLLM(draft=SRS_DRAFT), "a VTOL quadplane", catalog).status == "ok"


def test_rate_limiter_allows_limit_per_window():
    now = [0.0]
    limiter = RateLimiter(2, 60.0, clock=lambda: now[0])
    assert [limiter.allow(), limiter.allow(), limiter.allow()] == [True, True, False]
    now[0] = 60.1
    assert limiter.allow() is True


def _draft(**changes):
    return SRS_DRAFT.model_copy(update=changes)


def test_non_finite_numbers_are_dropped_from_a_clarification(catalog):
    draft = _draft(endurance=None, isa_temperature_offset=float("nan"),
                   cruise_speed=Speed(value=float("inf"), unit="m/s"))
    result = preview(ScriptedLLM(draft=draft), "x", catalog)
    assert result.status == "clarification"
    assert "isa_temperature_offset_c" not in result.fields and "cruise_speed_ms" not in result.fields
    assert result.fields["combat_radius_km"] == 80.0


def test_a_clarification_caps_the_mission_name(catalog):
    draft = _draft(endurance=None, mission_name="n" * (MISSION_NAME_MAX_CHARS + 50))
    assert len(preview(ScriptedLLM(draft=draft), "x", catalog).fields["mission_name"]) == MISSION_NAME_MAX_CHARS


def test_auto_propulsion_is_not_a_stated_field(catalog):
    assert "propulsion_type" not in preview(ScriptedLLM(draft=SRS_DRAFT), "x", catalog).fields
    stated = _draft(propulsion="series_hybrid")
    assert preview(ScriptedLLM(draft=stated), "x", catalog).fields["propulsion_type"] == "series_hybrid"


def test_derived_values_appear_when_the_engine_derived_them(catalog):
    draft = _draft(radius=None, total_range=Distance(value=160, unit="km"), vtol_required=None,
                   runway_available=True, takeoff_altitude=Altitude(value=1000, unit="m"),
                   takeoff_air_temperature=Temperature(value=35, unit="C"))
    fields = preview(ScriptedLLM(draft=draft), "x", catalog).fields
    assert fields["combat_radius_km"] == 80.0
    assert fields["isa_temperature_offset_c"] == pytest.approx(35.0 - (15.0 - 6.5))
    assert fields["runway_available"] is True and "airframe_topology" not in fields


def test_a_named_payload_fills_model_mass_and_power(catalog):
    spec = PAYLOADS[0]
    draft = _draft(payload_model=spec.name, payload_mass=None)
    fields = preview(ScriptedLLM(draft=draft), "x", catalog).fields
    assert (fields["payload_model"], fields["payload_mass_kg"], fields["payload_power_w"]) == (
        spec.name, spec.mass_kg, spec.power_w)


def test_rate_limiter_is_exact_under_threads():
    limiter = RateLimiter(50, 60.0, clock=lambda: 0.0)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: limiter.allow(), range(400)))
    assert results.count(True) == 50


def test_an_infinite_payload_mass_counts_as_not_stated(catalog):
    draft = _draft(payload_mass=Mass(value=float("inf"), unit="kg"))
    result = preview(ScriptedLLM(draft=draft), "x", catalog)
    assert result.status == "clarification" and "payload mass" in result.clarification
    assert "payload_mass_kg" not in result.fields


def test_non_finite_values_never_reach_a_successful_parse(catalog):
    draft = _draft(cruise_speed=Speed(value=float("inf"), unit="m/s"), isa_temperature_offset=float("nan"))
    result = preview(ScriptedLLM(draft=draft), "x", catalog)
    assert result.status == "ok"
    assert "cruise_speed_ms" not in result.fields and "isa_temperature_offset_c" not in result.fields
