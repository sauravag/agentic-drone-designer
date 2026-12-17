"""Ruling K-17: the aircraft is placed, wired and weighed with the BOOKED payload (a Custom payload's stated mass and
power, a named model's datasheet row); the generic catalogue class a Custom payload is matched to is the parts-list
reference and the envelope only."""

from pathlib import Path
from typing import Any, Final

import pytest

from src.pipeline import payload_warnings
from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.aero_cad.placed import payload
from src.tools.database.matcher import select_bom
from src.tools.electrical import wiring
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.ui import presenters
from tests.reference_designs import G1_CUSTOM_PAYLOAD, G1_EPP_HAND

# The generic class a 1.0 kg untyped Custom payload is matched to: the lightest internal-mount class at or above its
# mass (Task 11c ruling, Decision 2: an internal nadir box), the Comms relay radio, 1.5 kg (was the LiDAR class, 1.2 kg,
# removed 2026-12-17)
G1_CLASS: Final[str] = "Comms relay radio"


def _design(catalog: Path, req: OperationalRequirements) -> tuple[SizingOutput, SelectedBOM]:
    sizing = size_aircraft(req)
    return sizing, select_bom(catalog, component_needs(sizing, req))


@pytest.fixture(scope="module")
def g1(catalog: Path) -> tuple[SizingOutput, SelectedBOM]:
    return _design(catalog, G1_CUSTOM_PAYLOAD)


def test_a_custom_payload_is_booked_at_its_stated_mass_and_power_in_the_class_envelope(g1) -> None:
    _, bom = g1
    line, booked = bom.payload, bom.payload_booked
    assert line.name == G1_CLASS and line.mass_kg > G1_CUSTOM_PAYLOAD.payload_mass_kg
    assert booked is not None and bom.built_payload == booked
    assert (booked.mass_kg, booked.power_w) == (G1_CUSTOM_PAYLOAD.payload_mass_kg, G1_CUSTOM_PAYLOAD.payload_power_w)
    assert (booked.length_m, booked.width_m, booked.height_m) == (line.length_m, line.width_m, line.height_m)


def test_a_named_payload_is_built_at_its_datasheet_row(catalog: Path) -> None:
    _, bom = _design(catalog, G1_EPP_HAND)
    assert bom.payload_booked is None
    assert bom.built_payload == bom.payload and bom.payload.mass_kg == pytest.approx(0.32)  # NightHawk2-UZ row


def test_the_placed_payload_and_the_hardware_total_carry_the_booked_mass(g1) -> None:
    sizing, bom = g1
    assert payload(bom, layout_from_sizing(sizing)).mass_kg == pytest.approx(sizing.payload_mass_kg)
    class_total = bom.model_copy(update={"payload_booked": None}).total_hardware_mass_kg
    assert bom.total_hardware_mass_kg == pytest.approx(class_total - bom.payload.mass_kg + sizing.payload_mass_kg)


def test_the_routed_payload_feed_carries_the_booked_power(g1, monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = g1
    seen: dict[str, Any] = {}
    monkeypatch.setattr(wiring, "route_wiring", lambda *args, **kwargs: seen.update(power=args[4]) or ())
    wiring.routed_wiring(sizing, bom, layout_from_sizing(sizing), ())
    assert seen["power"] == G1_CUSTOM_PAYLOAD.payload_power_w != bom.payload.power_w


def test_a_bom_saved_before_the_field_builds_its_parts_list_line() -> None:
    legacy = SelectedBOM.model_validate_json(
        (Path(__file__).parent / "data" / "kit_designs" / "g1" / "bom.json").read_text())
    assert legacy.payload_booked is None and legacy.built_payload == legacy.payload


def test_the_parts_list_row_names_the_class_envelope_at_the_built_mass(g1) -> None:
    _, bom = g1
    (row,) = [r for r in presenters.bom_rows(bom) if r["Part"] == "Payload"]
    assert row["Item"] == f"Custom payload ({G1_CLASS} envelope)"
    assert row["Mass (kg)"] == pytest.approx(G1_CUSTOM_PAYLOAD.payload_mass_kg)


def test_the_class_warning_says_the_design_is_built_at_the_stated_mass(g1) -> None:
    _, bom = g1
    notes = payload_warnings(G1_CUSTOM_PAYLOAD, bom)
    assert not any("heavier" in n or "optimistic" in n for n in notes)
    assert any(f"Catalog payload class '{G1_CLASS}'" in n and "built at the stated 1.00 kg" in n for n in notes)
