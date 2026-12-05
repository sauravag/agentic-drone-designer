"""Guard: the FPV quad phase must leave the fixed-wing and quadplane goldens and the pre-FPV catalogue untouched."""

import datetime as dt
import hashlib
from pathlib import Path
from typing import Final, Optional

import pytest

from src import pipeline
from src.tools.database.seed_data import CATALOG_TABLES
from tests.golden import golden_digest
from tests.reference_designs import G1_ELECTRIC_FW

# sha256 over every file under tests/data/golden/propulsion_matching and tests/data/kit_designs at master b401505.
FIXED_WING_GOLDEN_DIGEST: Final[str] = "d4531f4a521b90ac32c61c6d5c5a8bf7969848556a1adc4ffde376ab24e74db9"
PRE_FPV_TABLES: Final[frozenset[str]] = frozenset({
    "cruise_motors", "vtol_motors", "ice_generators", "cells", "propellers", "escs", "payloads",
    "gps_units", "airspeed_sensors", "power_modules", "rc_receivers", "telemetry_links"})
FIXED_CLOCK: Final[dt.datetime] = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)  # pins run_id and created_utc
# sha256 of every file of a sizing-only G1_ELECTRIC_FW run (fresh catalogue, FIXED_CLOCK), measured at 33586f6 before
# the FPV pipeline branch (Task 12). A price-list or fixed-wing data change moves these on purpose; re-measure them
# at the commit before such a change, never to make a failing run pass.
FIXED_WING_RUN_SHA256: Final[dict[str, str]] = {
    "bom.json": "4b7c4e35a2a62ef6b503e47724f5efabaf17920f51d8353e2a3c2f8e06b9a76b",
    "cost.json": "656d2c113396a40e8bec538b25706fcdbf3377b033daf70c761f3af51a2e136d",
    "fabrication.json": "7c4c801af349919c8006adc497e3444b010a810f49834c1a5baa4b3c89d4b061",
    "requirements.json": "4f6e1ac9740003cd7bef0d9d7c0d3c126811529d96757b690510a4662d4e230a",
    "run_summary.json": "fc223c313615d226dcd294a213c2ba8ffb751cf3a70727c5906f116f7278514b",
    "sizing.json": "c42d9c1938b9e4eb484e8e72b82d2e0a8b32efb68c7c82d062dddc0f14170ddb",
}


class _FixedClock(dt.datetime):
    @classmethod
    def now(cls, tz: Optional[dt.tzinfo] = None) -> "dt.datetime":
        return FIXED_CLOCK


def test_fixed_wing_golden_files_unchanged() -> None:
    assert golden_digest() == FIXED_WING_GOLDEN_DIGEST


def test_fixed_wing_catalogue_tables_are_the_pre_fpv_set() -> None:
    assert set(CATALOG_TABLES) == PRE_FPV_TABLES


def test_digest_is_root_qualified_and_ignores_hidden_files(tmp_path: Path) -> None:
    # Arrange: two roots holding the same relative names with different bytes
    first, second = tmp_path / "a", tmp_path / "b"
    for root, text in ((first, "one"), (second, "two")):
        (root / "g1").mkdir(parents=True)
        (root / "g1" / "sizing.json").write_text(text)
    before = golden_digest((first, second))
    # Act + Assert: hidden files do not count
    (first / ".DS_Store").write_bytes(b"junk")
    assert golden_digest((first, second)) == before
    # Act + Assert: swapping the file between the roots moves the digest
    (first / "g1" / "sizing.json").write_text("two")
    (second / "g1" / "sizing.json").write_text("one")
    assert golden_digest((first, second)) != before


def test_fixed_wing_run_outputs_are_byte_identical(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: a fixed clock, so the run id and the summary's timestamp are the measured ones
    monkeypatch.setattr(pipeline, "datetime", _FixedClock)
    # Act
    run = pipeline.run_design(G1_ELECTRIC_FW, outputs_root=tmp_path / "o", db_path=tmp_path / "c.db",
                              with_aero_cad=False)
    # Assert
    written = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in run.out_dir.iterdir()}
    assert written == FIXED_WING_RUN_SHA256
