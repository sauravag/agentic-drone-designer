"""A mission description read by the LLM, as only the sheet fields the text actually stated (never the defaults).

The engine's own conversion (`parsing.to_requirements`) does the unit maths and the validation; this module only
picks which of its results the text stated. FPV requests are answered with a clarification, without an LLM call.
"""
import math
import re
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Final, Literal, Mapping, NamedTuple, Optional

from src import pipeline
from src.agent import parsing
from src.agent.agent_schemas import RequirementsDraft
from src.agent.llm import StructuredLLM
from src.agent.parsing import ParseOutcome
from src.agent.prompts import PARSER_SYSTEM
from src.schemas.payload_catalog import resolve_payload_name
from src.schemas.requirements import MISSION_NAME_MAX_CHARS

FPV_PATTERN: Final[re.Pattern[str]] = re.compile(r"\b(fpv|quad ?copters?|multi ?rotors?|cinewhoops?)\b", re.IGNORECASE)
FPV_CLARIFICATION: Final[str] = ("FPV quadcopters are not designed here yet. "
                                 "Describe a fixed-wing or VTOL quadplane ISR mission instead.")


@dataclass(frozen=True)
class ParsePreview:
    status: Literal["ok", "clarification"]
    fields: Mapping[str, Any]
    notes: tuple[str, ...] = ()
    clarification: Optional[str] = None


class Rule(NamedTuple):
    """One draft field: the requirement fields it sets once parsed, and its form (name, converter) when it did not."""
    draft_field: str
    parsed: tuple[str, ...]
    partial: Optional[tuple[str, Callable[[Any], Any]]]


def _as_drafted(value: Any) -> Any:
    return value


def _capped_name(value: str) -> str:
    """The validated requirements cap the name; a clarification must not send a longer one."""
    return value[:MISSION_NAME_MAX_CHARS]


RULES: Final[tuple[Rule, ...]] = (
    Rule("mission_name", ("mission_name",), ("mission_name", _capped_name)),
    Rule("payload_mass", ("payload_mass_kg",), ("payload_mass_kg", parsing.kg)),
    Rule("payload_power", ("payload_power_w",), ("payload_power_w", parsing.watts)),
    Rule("payload_sensor", ("payload_sensor_type",), ("payload_sensor_type", _as_drafted)),
    Rule("payload_model", ("payload_model", "payload_mass_kg", "payload_power_w"), None),
    Rule("endurance", ("endurance_hours",), ("endurance_hours", parsing.hours)),
    Rule("radius", ("combat_radius_km",), ("combat_radius_km", parsing.km)),
    Rule("total_range", ("combat_radius_km",), None),
    Rule("cruise_speed", ("cruise_speed_ms",), ("cruise_speed_ms", parsing.ms)),
    Rule("max_stall_speed", ("max_stall_speed_ms",), ("max_stall_speed_ms", parsing.ms)),
    Rule("design_wind", ("design_wind_ms",), ("design_wind_ms", parsing.ms)),
    Rule("service_ceiling", ("service_ceiling_m",), ("service_ceiling_m", parsing.metres)),
    Rule("takeoff_altitude", ("takeoff_altitude_m",), ("takeoff_altitude_m", parsing.metres)),
    Rule("isa_temperature_offset", ("isa_temperature_offset_c",), ("isa_temperature_offset_c", _as_drafted)),
    Rule("takeoff_air_temperature", ("isa_temperature_offset_c",), None),
    Rule("vtol_required", ("airframe_topology", "runway_available"), None),
    Rule("launch_method", ("launch_method", "runway_available"), ("launch_method", _as_drafted)),
    Rule("runway_available", ("runway_available",), ("runway_available", _as_drafted)),
    Rule("wing_material", ("wing_material",), ("wing_material", _as_drafted)),
    Rule("airframe_layout", ("airframe_layout",), ("airframe_layout", _as_drafted)),
    Rule("flight_controller", ("flight_controller",), ("flight_controller", _as_drafted)),
    Rule("companion_computer", ("companion_computer",), ("companion_computer", _as_drafted)),
    Rule("propulsion", ("propulsion_type",), ("propulsion_type", _as_drafted)),
    Rule("dod_group", ("group_constraint",), ("group_constraint", _as_drafted)),
)
AUTO_PROPULSION: Final[str] = "auto"


def _stated(draft: RequirementsDraft, rule: Rule) -> Any:
    """The drafted value, or None when the text did not state it ("auto" propulsion is the unstated default)."""
    value: Any = getattr(draft, rule.draft_field)
    if rule.draft_field == "payload_sensor" and draft.payload_model and resolve_payload_name(draft.payload_model):
        return None  # a named model brings its own sensor: the sheet's sensor type stays unstated
    return None if rule.draft_field == "propulsion" and value == AUTO_PROPULSION else value


def _parsed_fields(draft: RequirementsDraft, outcome: ParseOutcome) -> dict[str, Any]:
    """The validated requirement values for every field the draft stated (derived ones included)."""
    if outcome.requirements is None:
        return {}
    return {name: getattr(outcome.requirements, name)
            for rule in RULES if _stated(draft, rule) is not None for name in rule.parsed}


def _partial_fields(draft: RequirementsDraft) -> dict[str, Any]:
    """What can be said without the engine's validation: each stated value converted to the sheet's unit."""
    converted: dict[str, Any] = {rule.partial[0]: rule.partial[1](value) for rule in RULES
                                 if rule.partial is not None and (value := _stated(draft, rule)) is not None}
    # Nothing validated these numbers: NaN / inf cannot be sent as JSON, so they are not stated fields.
    return {name: value for name, value in converted.items() if not _is_non_finite(value)}


def _is_non_finite(value: Any) -> bool:
    return isinstance(value, float) and not math.isfinite(value)


def _without_non_finite(draft: RequirementsDraft) -> RequirementsDraft:
    """The draft with every NaN / inf number (bare or inside a quantity) cleared, i.e. counted as not stated."""
    cleared: dict[str, None] = {name: None for name in RequirementsDraft.model_fields
                                if _is_non_finite(getattr(draft, name))
                                or _is_non_finite(getattr(getattr(draft, name), "value", None))}
    return draft.model_copy(update=cleared)


def preview(llm: StructuredLLM, text: str, db_path: Path) -> ParsePreview:
    """Raises llm.LLMError when the LLM fails; the caller maps it."""
    if FPV_PATTERN.search(text):
        return ParsePreview("clarification", MappingProxyType({}), clarification=FPV_CLARIFICATION)
    pipeline.ensure_catalog(db_path)
    draft: RequirementsDraft = _without_non_finite(llm.parse(PARSER_SYSTEM, text, RequirementsDraft))
    outcome: ParseOutcome = parsing.to_requirements(draft, db_path)
    if outcome.requirements is None:
        return ParsePreview("clarification", MappingProxyType(_partial_fields(draft)),
                            clarification=outcome.clarification)
    return ParsePreview("ok", MappingProxyType(_parsed_fields(draft, outcome)), outcome.assumptions)
