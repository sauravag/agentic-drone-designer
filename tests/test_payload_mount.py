"""Payload mount: derived from the sensor type, with the SAR/GMTI pod's explicit external override."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import get_args

import pytest

from src.agent.agent_schemas import Mass, RequirementsDraft
from src.agent.evaluator import evaluate
from src.agent.parsing import to_requirements
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.payload_catalog import PAYLOADS, payload_spec
from src.schemas.payload_mount import SENSOR_MOUNTS, custom_mount, mount_of, requirement_mount
from src.schemas.requirements import OperationalRequirements, SensorType
from src.tools.as_built.closure import size_as_built
from src.tools.database.matcher import load_catalog, select_bom
from src.tools.database.seed_data import CATALOG_VERSION, catalog_version, seed_database
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW, G1_EPP_HAND
from tests.reference_designs import G1_CUSTOM_PAYLOAD

# Saved g2 (2026-11-25): its 3 kg Custom payload's parts-list line, the Hyperspectral imager class, has no mount field
KIT_BOM: Path = Path(__file__).parent / "data" / "kit_designs" / "g2" / "bom.json"


def test_every_sensor_type_has_a_mount() -> None:
    assert set(SENSOR_MOUNTS) == set(get_args(SensorType))


def test_catalogue_mounts_follow_decision_1() -> None:
    for p in PAYLOADS:
        expected_external: bool = p.sensor_type in ("eo", "eo_ir") or p.name == "SAR/GMTI pod"
        assert (mount_of(p) == "external") == expected_external, p.name
    assert mount_of(payload_spec("Mini SAR")) == "internal"
    assert mount_of(payload_spec("Hyperspectral imager")) == "internal_window"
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


KIT_REQUIREMENTS: Path = Path(__file__).parent / "data" / "kit_designs" / "g1" / "requirements.json"
STALE_CATALOG_VERSION: int = CATALOG_VERSION - 1


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("mount") / "catalog.db")


def _booked(req: OperationalRequirements, db: Path) -> SelectedBOM:
    return select_bom(db, component_needs(size_aircraft(req), req), DEFAULT_ASSUMPTIONS)


def _set_user_version(db: Path, version: int) -> None:
    with closing(sqlite3.connect(db)) as conn:
        conn.execute(f"PRAGMA user_version = {version}")


def test_sensor_type_is_re_exported_from_components() -> None:
    from src.schemas.components import SensorType as reexported

    assert reexported is SensorType


def test_requirements_saved_before_sensor_type_load() -> None:
    req = OperationalRequirements.model_validate_json(KIT_REQUIREMENTS.read_text())
    assert req.payload_sensor_type is None


def test_stated_type_rides_to_the_booked_part(db: Path) -> None:
    req = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "multispectral"})
    bom = _booked(req, db)
    assert bom.payload_booked.sensor_type == "multispectral"
    assert bom.payload_booked.mount == "internal_window"
    # Final review I2: a stated type matches its own type's classes first, then same-mount classes, then all. The only
    # multispectral class (0.17 kg) is lighter than the stated 1.0 kg, so the envelope is the lightest internal-window
    # class at or above it, the Hyperspectral imager (it was the EO/IR 30x zoom gimbal, a chin turret, by mass only).
    assert bom.payload.name == "Hyperspectral imager"


def test_unstated_custom_books_an_internal_nadir_box(db: Path) -> None:
    assert _booked(G1_CUSTOM_PAYLOAD, db).payload_booked.mount == "internal_window"


def test_named_model_needs_no_stated_type(db: Path) -> None:
    needs = component_needs(size_aircraft(G1_EPP_HAND), G1_EPP_HAND)
    assert needs.payload_stated_sensor_type is None
    assert _booked(G1_EPP_HAND, db).payload_booked is None


def test_requirement_mount() -> None:
    assert requirement_mount(G1_CUSTOM_PAYLOAD) == "internal_window"
    assert requirement_mount(G1_ELECTRIC_FW) == "external"  # the NextVision Raptor: an eo_ir gimbal
    assert requirement_mount(G1_EPP_HAND) == "external"  # NightHawk2-UZ: an eo_ir gimbal
    assert requirement_mount(G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "eo_ir"})) == "external"


def test_named_model_ignores_a_stated_sensor_type() -> None:
    req = G1_EPP_HAND.model_copy(update={"payload_sensor_type": "sar"})
    assert requirement_mount(req) == "external"
    assert component_needs(size_aircraft(req), req).payload_stated_sensor_type is None


# A Custom payload with no stated power: the parser reads the catalogue for the class match's power.
UNPOWERED_DRAFT: RequirementsDraft = RequirementsDraft(mission_name="Stale catalogue parse",
                                                       payload_mass=Mass(value=1, unit="kg"))


@pytest.mark.parametrize("entry", ["size_as_built", "evaluate", "to_requirements"])
def test_stale_catalogue_is_reseeded_before_sizing(tmp_path: Path, entry: str) -> None:
    db: Path = seed_database(tmp_path / "catalog.db")
    _set_user_version(db, STALE_CATALOG_VERSION)
    if entry == "size_as_built":
        size_as_built(G1_ELECTRIC_FW, None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, db)
    elif entry == "evaluate":
        evaluate(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, {}, db)
    else:
        to_requirements(UNPOWERED_DRAFT, db)
    assert catalog_version(db) == CATALOG_VERSION


# ------------------------------------------------- Task 11c round 1: the untyped Custom envelope (Decision 2) ---
def test_an_untyped_custom_gets_an_internal_envelope_and_no_sensor_type(db: Path) -> None:
    """Decision 2: an untyped Custom payload is an internal nadir box. Its envelope is the lightest internal-mount
    generic class at or above its mass (1.0 kg: not the EO/IR 30x zoom gimbal), and the booked part never takes that
    class's sensor type."""
    bom = _booked(G1_CUSTOM_PAYLOAD, db)
    assert mount_of(bom.payload) != "external" and bom.payload.mass_kg >= G1_CUSTOM_PAYLOAD.payload_mass_kg
    assert bom.payload_booked.sensor_type is None and bom.payload_booked.mount == "internal_window"
    assert mount_of(bom.built_payload) == "internal_window"


def test_an_untyped_custom_heavier_than_every_internal_class_keeps_the_all_class_match(db: Path) -> None:
    """No internal class is at or above 20 kg (the heaviest, the Hyperspectral imager, is 3 kg): the envelope stays
    today's lightest class at or above the mass, still booked with no sensor type, as an internal nadir box."""
    heavy = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_mass_kg": 20.0, "payload_power_w": 300.0})
    bom = _booked(heavy, db)
    assert bom.payload.mass_kg >= 20.0
    assert bom.payload_booked.sensor_type is None and bom.payload_booked.mount == "internal_window"


def test_a_stated_sensor_type_is_kept_on_the_booked_part(db: Path) -> None:
    bom = _booked(G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "sar"}), db)
    assert bom.payload_booked.sensor_type == "sar" and bom.payload_booked.mount == "internal"


# ------------------------------------------------- final review I2: a stated type's class order ---
def test_a_stated_multispectral_never_takes_a_turret_envelope(db: Path) -> None:
    """1.0 kg stated multispectral: no multispectral class is that heavy, so a same-mount (internal-window) class."""
    bom = _booked(G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "multispectral"}), db)
    assert mount_of(bom.payload) == "internal_window" and "turret" not in bom.payload.name.lower()
    assert "EO/IR" not in bom.payload.name


def test_a_stated_eo_ir_never_takes_the_sigint_box(db: Path) -> None:
    """2 kg stated EO/IR: its own type's lightest class at or above 2 kg (the 3.5 kg stabilised gimbal), not the
    2.5 kg SIGINT receiver that a by-mass match would give."""
    req = G1_CUSTOM_PAYLOAD.model_copy(update={"payload_sensor_type": "eo_ir", "payload_mass_kg": 2.0,
                                                "payload_power_w": 30.0})
    bom = _booked(req, db)
    assert bom.payload.name != "SIGINT receiver"
    assert bom.payload.sensor_type == "eo_ir" and bom.payload.mass_kg >= 2.0


def test_match_payload_class_order(db: Path) -> None:
    """Own type, then same mount, then every class: each tier only when the one before has no class at the mass."""
    from src.tools.database.matcher import match_payload

    assert match_payload(db, 0.1, stated_sensor_type="multispectral").name == "Multispectral 5-band camera"
    assert match_payload(db, 1.0, stated_sensor_type="multispectral").name == "Hyperspectral imager"
    assert match_payload(db, 4.0, stated_sensor_type="multispectral").sensor_type == "eo_ir"  # all classes
    assert match_payload(db, 2.0, stated_sensor_type="eo_ir").name == "EO/IR stabilised gimbal 3.5 kg"
