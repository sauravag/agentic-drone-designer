"""Which sheet fields an "assumed ..." parse note is about, read from the note's wording in `parsing.py`."""
import re
from typing import Final

NOTE_FIELD_PATTERNS: Final[tuple[tuple[re.Pattern[str], tuple[str, ...]], ...]] = tuple(
    (re.compile(pattern), fields) for pattern, fields in (
        (r"^Mission radius ", ("combat_radius_km",)),
        (r"^Payload power not stated", ("payload_power_w",)),
        (r"^Payload sensor '", ("payload_model",)),
        (r"^Payload '", ("payload_model",)),
        (r"^Payload .+: unstated ", ("payload_model", "payload_mass_kg", "payload_power_w")),
        (r"^Cruise speed not stated", ("cruise_speed_ms",)),
        (r"^Both a (hand|runway) launch and VTOL", ("launch_method",)),
        (r"^VTOL not required and runway", ("airframe_topology", "runway_available")),
        (r"^Runway availability not stated", ("runway_available",)),
        (r"^Flight controller not stated", ("flight_controller",)),
        (r"^Companion computer not stated", ("companion_computer",)),
    ))


def note_fields(note: str) -> tuple[str, ...]:
    """The fields of the first matching pattern; () for a note about the whole description."""
    for pattern, fields in NOTE_FIELD_PATTERNS:
        if pattern.match(note):
            return fields
    return ()
