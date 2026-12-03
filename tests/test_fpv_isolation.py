"""Guard: the FPV quad phase must leave the fixed-wing and quadplane goldens and the pre-FPV catalogue untouched."""

from pathlib import Path
from typing import Final

from src.tools.database.seed_data import CATALOG_TABLES
from tests.golden import golden_digest

# sha256 over every file under tests/data/golden/propulsion_matching and tests/data/kit_designs at master b401505.
FIXED_WING_GOLDEN_DIGEST: Final[str] = "d4531f4a521b90ac32c61c6d5c5a8bf7969848556a1adc4ffde376ab24e74db9"
PRE_FPV_TABLES: Final[frozenset[str]] = frozenset({
    "cruise_motors", "vtol_motors", "ice_generators", "cells", "propellers", "escs", "payloads",
    "gps_units", "airspeed_sensors", "power_modules", "rc_receivers", "telemetry_links"})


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
