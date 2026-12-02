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
from src.ui.examples import G1_ELECTRIC_FW, G1_EPP_HAND

RAPTOR_KG = 0.640
RAPTOR_W = 7.0
LIDAR_CLASS_KG = 1.2
OVER_HAND_LAUNCH_PAYLOAD_KG = 3.0


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("kitfix") / "catalog.db")


def test_named_payload_part_books_datasheet_mass_and_power(db: Path) -> None:
    part = payload_part(db, component_needs(size_aircraft(G1_EPP_HAND), G1_EPP_HAND))
    assert part.mass_kg == pytest.approx(RAPTOR_KG) and part.power_w == pytest.approx(RAPTOR_W)
    assert part.name == "NextVision Raptor"  # no "(edited)" suffix


def test_custom_payload_books_the_generic_class_it_rounds_to() -> None:
    assert booked_payload(G1_ELECTRIC_FW).mass_kg == pytest.approx(LIDAR_CLASS_KG)  # 1.0 kg asked -> LiDAR class


def test_sizing_books_the_selected_payload() -> None:
    sizing = size_aircraft(G1_EPP_HAND)
    assert sizing.payload_mass_kg == pytest.approx(RAPTOR_KG)
    assert sizing.payload_name == "NextVision Raptor"
    assert G1_EPP_HAND.payload_mass_kg == 0.5  # the reference mission is unchanged


def test_sizing_requirements_copies_mass_and_power_from_the_part() -> None:
    part = booked_payload(G1_EPP_HAND)
    req = sizing_requirements(G1_EPP_HAND, part)
    assert (req.payload_mass_kg, req.payload_power_w) == (part.mass_kg, part.power_w)
    assert G1_EPP_HAND.payload_mass_kg == 0.5


def test_custom_rematch_is_idempotent(db: Path) -> None:
    sizing = size_aircraft(G1_ELECTRIC_FW)
    needs = component_needs(sizing, G1_ELECTRIC_FW)
    assert needs.payload_mass_kg == sizing.payload_mass_kg
    assert payload_part(db, needs).mass_kg == pytest.approx(sizing.payload_mass_kg)


def test_hand_launch_failure_names_limit_and_excess() -> None:
    heavy = G1_EPP_HAND.model_copy(update={"payload_model": CUSTOM_PAYLOAD,
                                           "payload_mass_kg": OVER_HAND_LAUNCH_PAYLOAD_KG})
    with pytest.raises(SizingDivergenceError, match=r"hand-launch mass limit.*over by \d+\.\d+ kg"):
        size_aircraft(heavy)


def test_payload_warning_says_designer_mass_was_not_booked(db: Path) -> None:
    sizing = size_aircraft(G1_EPP_HAND)
    bom = select_bom(db, component_needs(sizing, G1_EPP_HAND))
    warnings = payload_warnings(G1_EPP_HAND, bom)
    assert any("datasheet" in w and "0.50 kg" in w for w in warnings)
