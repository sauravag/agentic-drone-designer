"""Payload mount: derived from the sensor type, with the SAR/GMTI pod's explicit external override."""

import json
from pathlib import Path
from typing import get_args

from src.schemas.components import SelectedBOM
from src.schemas.payload_catalog import PAYLOADS, payload_spec
from src.schemas.payload_mount import SENSOR_MOUNTS, custom_mount, mount_of
from src.schemas.requirements import SensorType
from src.tools.database.matcher import load_catalog
from src.tools.database.seed_data import seed_database

KIT_BOM: Path = Path(__file__).parent / "data" / "kit_designs" / "g1" / "bom.json"


def test_every_sensor_type_has_a_mount() -> None:
    assert set(SENSOR_MOUNTS) == set(get_args(SensorType))


def test_catalogue_mounts_follow_decision_1() -> None:
    for p in PAYLOADS:
        expected_external: bool = p.sensor_type in ("eo", "eo_ir") or p.name == "SAR/GMTI pod"
        assert (mount_of(p) == "external") == expected_external, p.name
    assert mount_of(payload_spec("Mini SAR")) == "internal"
    assert mount_of(payload_spec("LiDAR mapping unit")) == "internal_window"
    assert mount_of(payload_spec("SIGINT receiver")) == "internal"


def test_unstated_custom_is_an_internal_nadir_box() -> None:
    assert custom_mount(None) == "internal_window"
    assert custom_mount("eo_ir") == "external"
    assert custom_mount("sar") == "internal"


def test_saved_bom_without_mount_derives_it() -> None:
    bom = SelectedBOM.model_validate(json.loads(KIT_BOM.read_text()))
    assert bom.built_payload.mount is None
    assert mount_of(bom.built_payload) == "internal_window"


def test_catalogue_db_carries_the_mount_column(tmp_path: Path) -> None:
    db: Path = seed_database(tmp_path / "catalog.db")
    rows = {p.name: p for p in load_catalog(db, "payloads")}
    assert rows["SAR/GMTI pod"].mount == "external"
