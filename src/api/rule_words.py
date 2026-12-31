"""The requirements' rules between fields in the web's words: on a field of the sheet, with the sheet's own labels and
choices. The schema's text (`OperationalRequirements`) names fields and values the way code does; the design chat's
model and Streamlit read that text, so it stays, and only the API translates it. No Streamlit here.
"""
import re
from typing import Any, Callable, Final, Mapping, Optional

from pydantic import TypeAdapter, ValidationError

from src.schemas.requirements import (ENABLED_LAYOUTS, EPP_LAYOUTS, EPP_NEEDS_HAND_LAUNCH, EPP_WING, GROUP1_NO_RUNWAY,
                                      LAYOUT_LABELS,
                                      REQUIREMENT_RULES, VTAIL_PUSHER_LAYOUT, VTAIL_PUSHER_NO_RUNWAY,
                                      WING_MATERIAL_LABELS, OperationalRequirements, broken_rules, with_legacy_launch)
from src.ui.plain_labels import AIRFRAME_WORDS, FIELD_LABELS, LAUNCH_WORDS

Words = Callable[[Mapping[str, Any], str], str]
RULE_PREFIX: Final[str] = "Form: "  # how `presenters.parse_form` marks an error that belongs to no field
HAND: Final[str] = LAUNCH_WORDS["hand"]
EPP: Final[str] = WING_MATERIAL_LABELS[EPP_WING]
_TOPOLOGIES: Final[re.Pattern[str]] = re.compile("|".join(AIRFRAME_WORDS))


def _checked(values: Mapping[str, Any], name: str) -> Any:
    """The value of `name` that the rule saw: the field's default when it was left out, and a number sent as text
    ("18") as the number. Raises ValidationError when it is not valid on its own: no such value, or out of range."""
    field = OperationalRequirements.model_fields[name]
    return TypeAdapter(field.rebuild_annotation()).validate_python(values.get(name, field.default))


def _layouts(names: list[str]) -> str:
    return " or ".join(LAYOUT_LABELS[name] for name in names)


def _layout_words(values: Mapping[str, Any], message: str) -> str:
    """`message` lists the airframes the layout is not built for, before its "; available:" part."""
    missing = _TOPOLOGIES.findall(message.partition(";")[0])
    built = [name for name in LAYOUT_LABELS if all((name, topology) in ENABLED_LAYOUTS for topology in missing)]
    airframes = " or ".join(AIRFRAME_WORDS[topology] for topology in missing)
    layout = LAYOUT_LABELS[_checked(values, "airframe_layout")]
    return f"{layout} is not available yet for {airframes}; choose {_layouts(built)}"


# (a piece of the schema's message, the field to show it on, its words)
_RULES: Final[tuple[tuple[str, str, Words], ...]] = (
    ("must be below the cruise speed", "design_wind_ms",
     lambda v, _: f"must be below the cruise speed ({_checked(v, 'cruise_speed_ms'):g} m/s), or the aircraft could not "
                  "make headway on the way out"),
    ("must be below the service ceiling", "takeoff_altitude_m",
     lambda v, _: f"must be below the service ceiling ({_checked(v, 'service_ceiling_m'):g} m); both are above mean "
                  "sea level"),
    ("a quadplane launches vertically", "launch_method",
     lambda *_: f"a {AIRFRAME_WORDS['quadplane_vtol']} takes off vertically, so choose auto"),
    ("launch_method='runway' needs", "launch_method",
     lambda *_: f"a {LAUNCH_WORDS['runway']} needs {FIELD_LABELS['runway_available']} ticked; without a runway a "
                f"{AIRFRAME_WORDS['fixed_wing']} needs {HAND}"),
    ("a fixed-wing without a runway needs", "launch_method",
     lambda *_: f"a {AIRFRAME_WORDS['fixed_wing']} without a runway needs {HAND} (or choose "
                f"{AIRFRAME_WORDS['quadplane_vtol']} as the {FIELD_LABELS['airframe_topology']})"),
    (VTAIL_PUSHER_NO_RUNWAY, "launch_method",
     lambda *_: f"a {LAYOUT_LABELS[VTAIL_PUSHER_LAYOUT]} cannot take off from a runway: its propeller, at the end of "
                "the tail boom, would need wheels so tall to clear the ground that it would tip over; choose "
                f"{HAND}, {AIRFRAME_WORDS['quadplane_vtol']} as the {FIELD_LABELS['airframe_topology']}, or "
                f"{LAYOUT_LABELS['pod_boom_tractor']} for a {LAUNCH_WORDS['runway']}"),
    (GROUP1_NO_RUNWAY, "launch_method",
     lambda *_: "Group 1 aircraft are hand-launched and land on their belly, with no landing gear, so not from a "
                f"runway; choose {HAND} as the {FIELD_LABELS['launch_method']}, or Group 2 or Group 3 as the "
                f"{FIELD_LABELS['group_constraint']} for a {LAUNCH_WORDS['runway']}"),
    (EPP_NEEDS_HAND_LAUNCH, "wing_material",
     lambda *_: f"{EPP} is for hand-launched {AIRFRAME_WORDS['fixed_wing']}s, so choose {HAND} as the "
                f"{FIELD_LABELS['launch_method']}"),
    ("an EPP wing is not available yet", "wing_material",
     lambda *_: f"{EPP} is not available yet for this {FIELD_LABELS['airframe_layout'].lower()}; choose "
                f"{_layouts(list(EPP_LAYOUTS))}"),
    ("airframe layout ", "airframe_layout", _layout_words),
)


def worded_rule(message: str, values: Mapping[str, Any]) -> Optional[tuple[str, str]]:
    """(field, words) for the schema's message about a rule between fields; None for one not listed here. `values`
    are the requirements the rule refused, as they were sent."""
    return next(((field, words(values, message)) for piece, field, words in _RULES if piece in message), None)


def worded_rules(values: Mapping[str, Any]) -> list[tuple[Optional[str], str]]:
    """(field, words) of every rule between fields that `values` break, not only the first, which is all the schema
    raises. `values` holds what is valid on its own: a rule that reads anything else waits. No field for a rule not
    listed here, which keeps the schema's words."""
    return [worded_rule(message, values) or (None, message) for message in broken_rules(values)]


def _valid_alone(sent: Mapping[str, Any]) -> dict[str, Any]:
    """What the rules read of a raw sheet, as the schema would read it, without what is not valid on its own."""
    values = with_legacy_launch(dict(sent))
    valid: dict[str, Any] = {}
    for name in sorted({name for rule in REQUIREMENT_RULES for name in rule.reads}):
        if name not in values and OperationalRequirements.model_fields[name].is_required():
            continue
        try:
            valid[name] = _checked(values, name)
        except ValidationError:
            continue
    return valid


def worded_form_errors(errors: list[str], values: Mapping[str, Any]) -> list[str]:
    """`parse_form`'s errors, with every broken rule between fields on its field in place of the one it reports."""
    fields = [error for error in errors if not error.startswith(RULE_PREFIX)]
    rules = [message if name is None else f"{FIELD_LABELS[name]}: {message}"
             for name, message in worded_rules(_valid_alone(values))]
    return [*fields, *rules]
