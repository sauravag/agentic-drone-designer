"""Named payloads are booked at their datasheet mass and power before sizing (kit-fix decision 4)."""

from pathlib import Path

import pytest

from src.pipeline import payload_warnings
from src.schemas.payload_catalog import CUSTOM_PAYLOAD
from src.tools.database.matcher import payload_part, select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.payload_booking import booked_payload, sizing_requirements
from src.ui.examples import EPP_PAYLOAD_KG, G1_EPP_HAND
from tests.reference_designs import G1_CUSTOM_PAYLOAD, RAPTOR_EPP_HAND, RAPTOR_EPP_PUSHER_RATING_MS, rated


RAPTOR_KG = 0.640
RAPTOR_W = 7.0
# Gust-flutter Task 17: under the full V_C wing gust (Task 6) the Raptor EPP mission does not size; it sizes at its
# gust rating (decision A; reference_designs.RAPTOR_EPP_PUSHER_RATING_MS)
RAPTOR_RATED = rated(RAPTOR_EPP_PUSHER_RATING_MS)
# the lightest internal-mount class at or above a 1.0 kg untyped Custom (Task 11c ruling): the Comms relay radio
CUSTOM_CLASS_KG = 1.5
OVER_HAND_LAUNCH_PAYLOAD_KG = 3.0


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("kitfix") / "catalog.db")


def test_named_payload_part_books_datasheet_mass_and_power(db: Path) -> None:
    part = payload_part(db, component_needs(size_aircraft(RAPTOR_EPP_HAND, RAPTOR_RATED), RAPTOR_EPP_HAND))
    assert part.mass_kg == pytest.approx(RAPTOR_KG) and part.power_w == pytest.approx(RAPTOR_W)
    assert part.name == "NextVision Raptor"  # no "(edited)" suffix


def test_custom_payload_books_the_stated_mass_and_power(db: Path) -> None:
    assert booked_payload(G1_CUSTOM_PAYLOAD) is None
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    assert sizing.payload_mass_kg == pytest.approx(G1_CUSTOM_PAYLOAD.payload_mass_kg)
    assert sizing.payload_name is None
    # the parts list still shows the generic class it rounds to (1.0 kg asked -> the Comms relay radio class), as a
    # reference only
    part = payload_part(db, component_needs(sizing, G1_CUSTOM_PAYLOAD))
    assert part.mass_kg == pytest.approx(CUSTOM_CLASS_KG)


def test_sizing_books_the_selected_payload() -> None:
    sizing = size_aircraft(RAPTOR_EPP_HAND, RAPTOR_RATED)
    assert sizing.payload_mass_kg == pytest.approx(RAPTOR_KG)
    assert sizing.payload_name == "NextVision Raptor"
    assert RAPTOR_EPP_HAND.payload_mass_kg == RAPTOR_KG  # the reference mission is unchanged (final review M1)


def test_sizing_requirements_copies_mass_and_power_from_a_named_part() -> None:
    part = booked_payload(G1_EPP_HAND)
    req = sizing_requirements(G1_EPP_HAND, part)
    assert (req.payload_mass_kg, req.payload_power_w) == (part.mass_kg, part.power_w)
    assert G1_EPP_HAND.payload_mass_kg == EPP_PAYLOAD_KG
    assert sizing_requirements(G1_CUSTOM_PAYLOAD, None) is G1_CUSTOM_PAYLOAD


def test_custom_rematch_is_idempotent(db: Path) -> None:
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    needs = component_needs(sizing, G1_CUSTOM_PAYLOAD)
    assert needs.payload_mass_kg == sizing.payload_mass_kg
    assert payload_part(db, needs).mass_kg >= sizing.payload_mass_kg  # the class never under-delivers


def test_custom_payload_heavier_than_every_class_still_sizes() -> None:
    assert size_aircraft(G1_CUSTOM_PAYLOAD.model_copy(update={"payload_mass_kg": 60.0})).payload_mass_kg == 60.0


def test_hand_launch_failure_names_limit_and_excess() -> None:
    heavy = G1_EPP_HAND.model_copy(update={"payload_model": CUSTOM_PAYLOAD,
                                           "payload_mass_kg": OVER_HAND_LAUNCH_PAYLOAD_KG})
    with pytest.raises(SizingDivergenceError, match=r"hand-launch mass limit.*over by \d+\.\d+ kg"):
        size_aircraft(heavy)


def test_payload_warning_says_designer_mass_was_not_booked(db: Path) -> None:
    edited = G1_EPP_HAND.model_copy(update={"payload_mass_kg": 0.5})
    sizing = size_aircraft(edited)
    bom = select_bom(db, component_needs(sizing, edited))
    warnings = payload_warnings(edited, bom)
    assert any("booked at datasheet" in w and "(requested 0.50 kg" in w and "edited values ignored" in w
               for w in warnings)


def test_the_epp_reference_states_its_payload_at_datasheet_values(db: Path) -> None:
    """Final review M1: the EPP reference warned about an edit the designer never made; it now states its payload's
    datasheet mass and power (the NightHawk2-UZ since later-queue Task 13), so its runs carry no payload warning."""
    assert (G1_EPP_HAND.payload_mass_kg, G1_EPP_HAND.payload_power_w) == (EPP_PAYLOAD_KG, 6.0)
    assert not G1_EPP_HAND.payload_edited
    sizing = size_aircraft(G1_EPP_HAND)
    assert payload_warnings(G1_EPP_HAND, select_bom(db, component_needs(sizing, G1_EPP_HAND))) == ()


# ---------------------------------------------------------------- K-3: one payload source ---
EDITED_RAPTOR = RAPTOR_EPP_HAND.model_copy(update={"payload_mass_kg": 0.9, "payload_power_w": 60.0})
UNEDITED_RAPTOR = RAPTOR_EPP_HAND.model_copy(update={"payload_mass_kg": RAPTOR_KG, "payload_power_w": RAPTOR_W})


def test_edited_named_payload_sizes_and_powers_at_datasheet() -> None:
    edited, plain = size_aircraft(EDITED_RAPTOR, RAPTOR_RATED), size_aircraft(UNEDITED_RAPTOR, RAPTOR_RATED)
    assert edited.payload_mass_kg == pytest.approx(RAPTOR_KG)
    assert edited.mtow_kg == pytest.approx(plain.mtow_kg, rel=1e-9)
    assert edited.avionics_set == plain.avionics_set  # the bus and hotel current read the booked 7 W, not 60 W
    assert edited.estimated_wiring_kg == pytest.approx(plain.estimated_wiring_kg, rel=1e-9)


def test_edited_named_payload_reports_the_datasheet_values_and_message() -> None:
    from src.agent.report import requirement_rows
    from src.ui import electrical_presenters
    from src.ui.presenters import booked_payload_power_w, payload_summary

    assert booked_payload_power_w(EDITED_RAPTOR) == RAPTOR_W
    note = "booked at datasheet 0.64 kg / 7 W; edited values ignored — choose Custom to size a different payload"
    assert note in payload_summary(EDITED_RAPTOR) and "(0.64 kg, 7 W)" in payload_summary(EDITED_RAPTOR)
    rows = dict(requirement_rows(EDITED_RAPTOR))
    assert note in rows["Payload"] and rows["Payload mass (kg)"] == "0.64" and rows["Payload power (W)"] == "7.0"
    sizing = size_aircraft(EDITED_RAPTOR, RAPTOR_RATED)
    budget = electrical_presenters.power_budget_rows(sizing.avionics_set, booked_payload_power_w(EDITED_RAPTOR),
                                                     sizing.avionics_power_w)
    assert next(r for r in budget if r["Part"] == "Payload")["Max (W)"] == "7.0 W"


def test_payload_warning_for_an_edited_named_payload_and_not_for_the_datasheet(db: Path) -> None:
    sizing = size_aircraft(EDITED_RAPTOR, RAPTOR_RATED)
    bom = select_bom(db, component_needs(sizing, EDITED_RAPTOR))
    (warning,) = payload_warnings(EDITED_RAPTOR, bom)
    requested = f"(requested {EDITED_RAPTOR.payload_mass_kg:.2f} kg / {EDITED_RAPTOR.payload_power_w:.0f} W)"
    assert f"booked at datasheet 0.64 kg / 7 W {requested}; edited values ignored" in warning
    assert warning.endswith("choose Custom to size a different payload.")
    assert payload_warnings(UNEDITED_RAPTOR, bom) == ()


def test_custom_payload_report_values_are_the_stated_ones() -> None:
    from src.ui.presenters import booked_payload_power_w, payload_summary

    assert booked_payload_power_w(G1_CUSTOM_PAYLOAD) == G1_CUSTOM_PAYLOAD.payload_power_w
    assert payload_summary(G1_CUSTOM_PAYLOAD) == "Custom payload (1 kg, 15 W)"
