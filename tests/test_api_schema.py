"""GET /api/schema and /api/references: the form's own lists, labels, defaults and the six reference missions."""
import json

import pytest

from src.api import schema_payload
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.ui import form_choices, presenters
from src.ui.examples import EXAMPLE_MISSIONS
from src.ui.plain_labels import FIELD_LABELS
from src.ui.presenters import NUMBER_FIELDS
from tests.api_helpers import api_client, api_settings


@pytest.fixture(scope="module")
def client(tmp_path_factory, catalog):
    with api_client(api_settings(tmp_path_factory.mktemp("api"), catalog)) as c:
        yield c


def test_schema_sections_mirror_the_form_bounds(client):
    body = client.get("/api/schema").json()
    payload = next(s for s in body["sections"] if s["title"] == "Payload")
    assert payload["fields"][0] == {"key": "payload_mass_kg", "label": FIELD_LABELS["payload_mass_kg"],
                                    "min": 0.01, "max": 200.0, "step": 0.1, "format": "%.4f"}
    assert [s["title"] for s in body["sections"]] == list(NUMBER_FIELDS)


def test_every_number_field_appears_with_its_bounds_and_format(client):
    sections = {s["title"]: s["fields"] for s in client.get("/api/schema").json()["sections"]}
    for title, fields in NUMBER_FIELDS.items():
        expected = [{"key": k, "label": FIELD_LABELS[k], "min": lo, "max": hi, "step": st, "format": fmt}
                    for k, lo, hi, st, fmt in fields]
        assert sections[title] == expected


def test_schema_choices_use_the_form_lists_and_words(client):
    choices = client.get("/api/schema").json()["choices"]
    assert [c["value"] for c in choices["airframe_layout"]] == list(form_choices.LAYOUTS)
    assert choices["group_constraint"][1] == {"value": 1, "label": "Group 1"}
    assert [c["value"] for c in choices["propulsion_type"]] == list(form_choices.PROPULSION)


def test_schema_defaults_are_the_forms_first_example(client):
    body = client.get("/api/schema").json()
    first = next(iter(EXAMPLE_MISSIONS.values()))
    assert body["defaults"] == json.loads(json.dumps(presenters.form_defaults(first)))
    assert body["defaults"]["group_constraint"] == "auto"
    assert body["limits"]["description_max_chars"] == 2000


def test_schema_carries_sixteen_assumptions_and_the_kit_defaults(client):
    body = client.get("/api/schema").json()
    keys = [f["key"] for g in body["assumptions"]["groups"] for f in g["fields"]]
    assert len(keys) == 16 and keys[0] == "liion_energy_cell_max_c_rate"  # Task 13j: six ceilings, no densities
    assert body["fabrication"]["defaults"] == DEFAULT_FABRICATION.model_dump(mode="json")


def test_schema_describes_the_kit_form(client):
    form = client.get("/api/schema").json()["fabrication"]["form"]
    assert form["caption"].endswith("birch ply.") and form["advanced_title"] == "Structural allowables (advanced)"
    assert [f["label"] for f in form["core"]] == ["Bed width (mm)", "Bed height (mm)", "Margin (mm)", "Kerf (mm)"]
    assert form["defaults"]["values"]["bed_width_m"] == 600.0 and form["defaults"]["rods"] == "3, 4, 5, 6, 8"


def test_references_are_the_five_examples(client):
    """Five since Task 18 retired the wheeled G1 (Task 13g had retired the wheeled g1_vtail)."""
    refs = client.get("/api/references").json()
    assert [r["name"] for r in refs] == list(EXAMPLE_MISSIONS)
    assert refs[0]["id"] == "g1-hand-launched-fixed-wing-reference"
    assert refs[0]["image_url"] == "/api/references/g1-hand-launched-fixed-wing-reference/image"
    assert all(r["image_url"] is not None for r in refs) and len(refs) == 5


def test_every_reference_image_is_served_as_png(client):
    for ref in client.get("/api/references").json():
        response = client.get(ref["image_url"])
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        assert response.content.startswith(b"\x89PNG")


def test_reference_image_unknown_is_404(client):
    assert client.get("/api/references/..%2F..%2Fetc/image").status_code == 404
    assert client.get("/api/references/nope/image").json()["error"] == "not_found"


def test_reference_id_slugs_the_name():
    assert schema_payload.reference_id("G1 electric fixed-wing (reference)") == "g1-electric-fixed-wing-reference"


def test_reference_images_map_every_example_to_a_file_on_disk():
    assert list(schema_payload.REFERENCE_IMAGES) == list(EXAMPLE_MISSIONS)
    assert all((schema_payload.IMAGES_DIR / f).is_file() for f in schema_payload.REFERENCE_IMAGES.values())


def test_a_missing_image_file_gives_no_url_and_a_404(client, monkeypatch, tmp_path):
    monkeypatch.setattr(schema_payload, "IMAGES_DIR", tmp_path)  # none of the six files exist here
    assert all(r["image_url"] is None for r in client.get("/api/references").json())
    response = client.get("/api/references/g1-electric-fixed-wing-reference/image")
    assert response.status_code == 404 and response.json()["error"] == "not_found"


def test_schema_offers_the_sensor_types(client):
    body = client.get("/api/schema").json()
    assert [o["value"] for o in body["choices"]["payload_sensor_type"]] == list(form_choices.SENSOR_TYPES)
    assert body["choices"]["payload_sensor_type"][0]["label"].startswith("Not stated")
    assert body["defaults"]["payload_sensor_type"] == "unstated"


def test_layout_places_every_sheet_field_exactly_once(client):
    body = client.get("/api/schema").json()
    placed = [key for section in body["layout"] for key in section["keys"]]
    assert sorted(placed) == sorted(body["defaults"]) and len(placed) == len(set(placed))
    assert [s["title"] for s in body["layout"]] == ["Name", "Payload", "Mission", "Envelope", "Configuration",
                                                   "Avionics"]
    assert body["layout"][1]["keys"][:2] == ["payload_model", "payload_sensor_type"]


def test_an_unplaced_field_lands_in_the_fallback_section():
    layout = schema_payload.sheet_layout(["mission_name", "a_future_field", "endurance_hours"])
    assert layout == [{"title": "Name", "keys": ["mission_name"]}, {"title": "Mission", "keys": ["endurance_hours"]},
                      {"title": "More", "keys": ["a_future_field"]}]


def test_limits_carry_the_mission_name_cap(client):
    assert client.get("/api/schema").json()["limits"] == {"description_max_chars": 2000,
                                                          "mission_name_max_chars": 200,
                                                          "chat_max_chars": 2000}


def test_every_placement_key_is_a_real_sheet_field():
    defaults = presenters.form_defaults(next(iter(EXAMPLE_MISSIONS.values())))
    placed = [key for _, keys in schema_payload.SHEET_PLACEMENT for key in keys]
    assert [key for key in placed if key not in defaults] == []
