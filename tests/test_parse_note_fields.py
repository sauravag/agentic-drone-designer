from src.agent import parsing
from src.agent.parse_note_fields import note_fields
from tests.agent_fakes import SRS_DRAFT


def test_each_engine_note_maps_to_its_fields():
    assert note_fields("Mission radius not stated: assumed 25 km.") == ("combat_radius_km",)
    assert note_fields("Payload SIYI ZT6: unstated mass and power taken from its datasheet (0.197 kg, 6.5 W).") == (
        "payload_model", "payload_mass_kg", "payload_power_w")
    assert note_fields("Payload sensor 'sar' ignored: SIYI ZT6 is an EO/IR payload.") == ("payload_model",)
    assert note_fields("VTOL not required and runway availability not stated: assumed a runway (fixed-wing).") == (
        "airframe_topology", "runway_available")


def test_general_notes_have_no_fields():
    assert note_fields("Read from the request: payload mass, endurance.") == ()
    assert note_fields("Ambiguity noted by the parser: 'long' range") == ()


def test_the_srs_parse_notes_map_in_order(catalog):
    outcome = parsing.to_requirements(SRS_DRAFT, catalog)
    assert [note_fields(n) for n in outcome.assumptions] == [
        (), ("payload_power_w",), ("cruise_speed_ms",), ("flight_controller",), ("companion_computer",)]


# (draft changes, {note start: fields}): drives the real branches of parsing.py that write a note.
def _units(**kw):
    from src.agent.agent_schemas import Distance, Mass
    return {"total_range": Distance(value=100, unit="km"), "payload_mass": Mass(value=0.5, unit="kg")} | kw


PARSING_NOTE_CASES = [
    ({"radius": None, "total_range": _units()["total_range"]}, {"Mission radius taken as half": ("combat_radius_km",)}),
    ({"radius": None}, {"Mission radius not stated": ("combat_radius_km",)}),
    ({"payload_model": "SIYI ZT6", "payload_mass": None, "payload_sensor": "sar"},
     {"Payload SIYI ZT6: unstated": ("payload_model", "payload_mass_kg", "payload_power_w"),
      "Payload sensor 'sar' ignored": ("payload_model",)}),
    ({"payload_model": "Acme X9"}, {"Payload 'Acme X9' is not in the catalogue": ("payload_model",)}),
    # master merge: since payload placement a stated sensor type is validated (an unknown one is a clarification,
    # `test_an_unknown_sensor_type_is_a_clarification_not_a_crash`), so no catalogue match is a payload heavier than the
    # heaviest class (45 kg)
    ({"payload_mass": _units()["payload_mass"].model_copy(update={"value": 46.0})},
     {"Payload power not stated and no catalog match": ("payload_power_w",)}),
    ({}, {"Payload power not stated: ": ("payload_power_w",)}),
    ({"cruise_speed": None}, {"Cruise speed not stated": ("cruise_speed_ms",)}),
    ({"launch_method": "hand", "vtol_required": True}, {"Both a hand launch and VTOL": ("launch_method",)}),
    ({"launch_method": "runway", "vtol_required": True, "runway_available": None}, {"Both a runway launch and VTOL": ("launch_method",)}),
    ({"vtol_required": False, "runway_available": None},
     {"VTOL not required and runway": ("airframe_topology", "runway_available")}),
    ({"vtol_required": None, "runway_available": None}, {"Runway availability not stated": ("runway_available",)}),
    ({}, {"Flight controller not stated": ("flight_controller",),
          "Companion computer not stated": ("companion_computer",)}),
]


def test_every_note_parsing_can_write_maps_to_its_fields(catalog):
    exercised = set()
    for changes, expected in PARSING_NOTE_CASES:
        outcome = parsing.to_requirements(SRS_DRAFT.model_copy(update=changes), catalog)
        for note in outcome.assumptions:
            starts = [s for s in expected if note.startswith(s)]
            if starts:
                assert note_fields(note) == expected[starts[0]], note
                exercised.add(starts[0])
        assert {s for s in expected if any(n.startswith(s) for n in outcome.assumptions)} == set(expected), (
            changes, outcome.assumptions)
    assert exercised == {start for _, expected in PARSING_NOTE_CASES for start in expected}


def test_an_unknown_sensor_type_is_a_clarification_not_a_crash(catalog):
    """Master merge: a sensor type the catalogue does not know reached `payload_mount.custom_mount` through the payload
    matcher and raised a KeyError before the requirement's own validation could ask; it now matches no class and the
    parse returns the clarification that names the field."""
    outcome = parsing.to_requirements(SRS_DRAFT.model_copy(update={"payload_sensor": "no_such_sensor"}), catalog)
    assert outcome.clarification is not None and "payload_sensor_type" in outcome.clarification
