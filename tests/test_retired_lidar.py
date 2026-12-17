"""The LiDAR left the payload catalogue (user decision 2026-12-17: "Only the LiDAR should be removed. EO and EO/IR
should be kept."). Saved records that name it still load, read as a Custom payload with no sensor type stated, and
say so plainly in a note."""

import json
from pathlib import Path
from typing import Any, Final, Optional, get_args

import pytest

from src.agent.agent_schemas import Distance, Duration, Mass, RequirementsDraft
from src.agent.parsing import to_requirements
from src.schemas.components import SelectedBOM
from src.schemas.payload_catalog import PAYLOADS, payload_choices, payload_spec
from src.schemas.payload_mount import mount_of
from src.schemas.requirements import CUSTOM_PAYLOAD, OperationalRequirements, SensorType
from src.schemas.retired_payloads import LIDAR_REMOVED_NOTE
from src.ui.form_choices import SENSOR_TYPES
from src.ui.plain_labels import SENSOR_TYPE_WORDS
from src.ui.run_folder import load_run_view
from tests.reference_designs import G1_CUSTOM_PAYLOAD

DATA: Final[Path] = Path(__file__).parent / "data"
OLD_LIDAR_BOMS: Final[tuple[Path, ...]] = (
    DATA / "flight_control" / "legacy_g1" / "bom.json", DATA / "saved_records" / "g1_bom_with_total.json")
OLD_LIDAR_MODEL: Final[str] = "LiDAR mapping unit"  # the removed catalogue row's name, as saved records hold it


def _old_requirements(**changes: Any) -> dict[str, Any]:
    return {**G1_CUSTOM_PAYLOAD.model_dump(mode="json"), **changes}  # a record as saved before 2026-12-17


def test_the_lidar_is_gone_from_the_catalogue_and_every_choice() -> None:
    assert payload_spec(OLD_LIDAR_MODEL) is None
    assert OLD_LIDAR_MODEL not in payload_choices()
    assert all("lidar" not in p.name.lower() and p.sensor_type != "lidar" for p in PAYLOADS)
    assert "lidar" not in get_args(SensorType)
    assert "lidar" not in SENSOR_TYPES and "lidar" not in SENSOR_TYPE_WORDS


def test_the_eo_eo_ir_and_other_payloads_stay() -> None:
    kept = {p.sensor_type for p in PAYLOADS}
    assert kept == {"eo", "eo_ir", "sar", "multispectral", "hyperspectral", "sigint", "comms_relay"}
    assert payload_spec("NextVision Raptor") is not None and payload_spec("Hyperspectral imager") is not None


def test_a_saved_lidar_sensor_type_loads_as_unstated() -> None:
    req = OperationalRequirements.model_validate(_old_requirements(payload_sensor_type="lidar"))
    assert req.payload_sensor_type is None and req.payload_model == CUSTOM_PAYLOAD


def test_a_record_without_a_payload_model_keeps_the_custom_default() -> None:
    record = {k: v for k, v in _old_requirements(payload_sensor_type="lidar").items() if k != "payload_model"}
    req = OperationalRequirements.model_validate(record)
    assert (req.payload_model, req.payload_sensor_type) == (CUSTOM_PAYLOAD, None)


def test_a_saved_lidar_model_loads_as_an_unstated_custom_at_its_saved_mass() -> None:
    req = OperationalRequirements.model_validate(
        _old_requirements(payload_model=OLD_LIDAR_MODEL, payload_mass_kg=1.2, payload_power_w=25.0,
                          payload_sensor_type="lidar"))
    assert (req.payload_model, req.payload_sensor_type) == (CUSTOM_PAYLOAD, None)
    assert (req.payload_mass_kg, req.payload_power_w) == (1.2, 25.0)


@pytest.mark.parametrize("path", OLD_LIDAR_BOMS, ids=lambda p: p.parent.name)
def test_a_saved_bom_with_the_lidar_loads_inside_with_a_window(path: Path) -> None:
    bom = SelectedBOM.model_validate(json.loads(path.read_text()))
    assert bom.payload.name == OLD_LIDAR_MODEL and bom.payload.sensor_type is None
    assert mount_of(bom.payload) == "internal_window"  # where it was built: an unstated Custom's mount


def _run_folder(path: Path, requirements: dict[str, Any], bom: Optional[dict[str, Any]] = None) -> Path:
    path.mkdir(parents=True)
    (path / "requirements.json").write_text(json.dumps(requirements))
    if bom is not None:
        (path / "bom.json").write_text(json.dumps(bom))
    return path


def test_a_reopened_run_with_a_lidar_sensor_says_it_was_removed(tmp_path: Path) -> None:
    view = load_run_view(_run_folder(tmp_path / "r1", _old_requirements(payload_sensor_type="lidar")))
    assert view.requirements.payload_sensor_type is None
    assert LIDAR_REMOVED_NOTE in view.assumptions


def test_a_reopened_run_whose_parts_list_holds_the_lidar_says_it_was_removed(tmp_path: Path) -> None:
    bom = json.loads(OLD_LIDAR_BOMS[0].read_text())
    view = load_run_view(_run_folder(tmp_path / "r2", _old_requirements(), bom))
    assert view.bom is not None and view.bom.payload.name == OLD_LIDAR_MODEL
    assert view.assumptions.count(LIDAR_REMOVED_NOTE) == 1


def test_a_run_without_the_lidar_carries_no_note(tmp_path: Path) -> None:
    view = load_run_view(_run_folder(tmp_path / "r3", _old_requirements()))
    assert LIDAR_REMOVED_NOTE not in view.assumptions


def _draft(**changes: Any) -> RequirementsDraft:
    base = {"mission_name": "Mapping", "payload_mass": Mass(value=1, unit="kg"),
            "endurance": Duration(value=2, unit="h"),
            "radius": Distance(value=10, unit="km"), "runway_available": True}
    return RequirementsDraft(**{**base, **changes})


def test_the_parser_maps_a_lidar_sensor_to_an_unstated_custom_with_a_note(catalog: Path) -> None:
    parsed = to_requirements(_draft(payload_sensor="lidar"), catalog)
    assert parsed.requirements is not None
    assert (parsed.requirements.payload_model, parsed.requirements.payload_sensor_type) == (CUSTOM_PAYLOAD, None)
    assert LIDAR_REMOVED_NOTE in parsed.assumptions


def test_the_parser_says_a_named_lidar_was_removed(catalog: Path) -> None:
    parsed = to_requirements(_draft(payload_model="LiDAR scanner"), catalog)
    assert parsed.requirements is not None and parsed.requirements.payload_model == CUSTOM_PAYLOAD
    assert LIDAR_REMOVED_NOTE in parsed.assumptions
    assert not any("is not in the catalogue" in note for note in parsed.assumptions)  # one plain note, not two


def test_a_lidar_without_a_mass_takes_the_clarification_path(catalog: Path) -> None:
    parsed = to_requirements(_draft(payload_model="LiDAR", payload_mass=None), catalog)
    assert parsed.requirements is None and parsed.clarification is not None


def test_only_the_word_lidar_names_the_removed_payload() -> None:
    from src.schemas.retired_payloads import names_retired_payload
    assert all(names_retired_payload(text) for text in ("LiDAR scanner", "a lidar", "LIDAR"))
    assert not names_retired_payload("Solidar X1") and not names_retired_payload("lidars-unlimited pod")
