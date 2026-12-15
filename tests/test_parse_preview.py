"""parse_preview: the LLM's reading of a mission, as only the fields the text stated; FPV; the rate limiter."""
from src.agent.parse_preview import FPV_CLARIFICATION, preview
from src.api.limits import RateLimiter
from tests.agent_fakes import SRS_DRAFT, SRS_PROMPT, ScriptedLLM


def test_a_full_request_fills_only_the_stated_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT), SRS_PROMPT, catalog)
    assert result.status == "ok"
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5, "endurance_hours": 6.0,
                                   "combat_radius_km": 80.0, "runway_available": False,
                                   "airframe_topology": "quadplane_vtol", "group_constraint": 2}
    assert result.notes[0].startswith("Read from the request:")


def test_a_missing_fact_returns_the_question_and_the_partial_fields(catalog):
    result = preview(ScriptedLLM(draft=SRS_DRAFT.model_copy(update={"endurance": None})), "x", catalog)
    assert result.status == "clarification"
    assert result.clarification == "Please specify the endurance (time on station) for this mission."
    assert dict(result.fields) == {"mission_name": "Group 2 VTOL ISR", "payload_mass_kg": 3.5,
                                   "combat_radius_km": 80.0, "runway_available": False, "group_constraint": 2}
    assert result.notes == ()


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
