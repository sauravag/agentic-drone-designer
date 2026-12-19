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
