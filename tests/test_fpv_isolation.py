"""Guard: the FPV quad phase must leave the fixed-wing and quadplane goldens and the pre-FPV catalogue untouched."""

import datetime as dt
import json
from pathlib import Path
from typing import Final, Optional

import pytest

from src import pipeline
from src.tools.database.seed_data import CATALOG_TABLES
from tests.golden import (GOLDEN_DIR, RUN_RECORD_KEYS, SNAPSHOT_DIGITS, canonical, golden_digest,
                          stored_snapshot, strip_display_only)
from tests.reference_designs import G1_ELECTRIC_FW

# sha256 over every file under tests/data/golden/propulsion_matching and tests/data/kit_designs at the kit-fix merge
# (feat/kit-fix 2141f60: those goldens moved there with reasons recorded in its re-baseline notes; FPV moved none).
# feat/later-queue Task 4 (G3): the three sizing.json goldens gained `power_module_gap`, one line each; no value moved
# (reason: docs/superpowers/plans/2026-12-10-later-queue-rebaseline-notes.md).
# feat/later-queue Task 7 (K-36, ruling L-2): g1 sizing/layout and g1_kit kit moved: the wing root is now the lightest
# that passes the whole kit chain, so a root refused at the pin/bolt station gives way to the next (same notes file).
# Tasks 7-8 fix round 1 (ruling L-8): g1 sizing/layout moved again (+6 g): the pod search now sizes the wing box for
# the root the kit builds (strict first, ruling L-6), so the pod widens back to 163.8 mm (same notes file).
# feat/later-queue Task 11: g3 sizing/layout moved: the genset is booked from the catalogue's genset rows (interpolant),
# not the unsourced 700 W/kg, so MTOW goes from 298.145 to 289.251 kg and the buffer pack from 50S 1.3Ah to 49S 2.2Ah
# (same notes file).
# feat/later-queue Task 13c round 2 (ruling L-17): g3 sizing/layout moved: matched passes book the genset the BOM
# picks (Rotary genset 15 kW 48S, 19.0 kg) instead of the mass curve (18.07 kg), so MTOW goes from 289.251 to
# 296.689 kg (same notes file).
# feat/later-queue Task 15 (Step 2, Docker goldens): g1/vsp_geometry.json regenerated in Docker; it follows g1's layout,
# which moved at Task 7 (K-36, L-2) and its fix round (L-6/L-8): span 2.029 -> 1.977 m (same notes file).
# Payload placement Phase A (Task 11): g1/g2/g3 sizing + layout, g1/g2 vsp_geometry and g1/g1_kit kit moved: the
# internal payload is placed and wired in the pod and the kit cuts its belly window
# (docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md).
FIXED_WING_GOLDEN_DIGEST: Final[str] = "32eed14e4a27d5d88f63176a109ab4664ae8cadecbd5255243c0352777c2c51a"
PRE_FPV_TABLES: Final[frozenset[str]] = frozenset({
    "cruise_motors", "vtol_motors", "ice_generators", "cells", "propellers", "escs", "payloads",
    "gps_units", "airspeed_sensors", "power_modules", "rc_receivers", "telemetry_links"})
FIXED_CLOCK: Final[dt.datetime] = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)  # pins run_id and created_utc
FIXED_RUN_ID: Final[str] = "20260101T000000Z-g1-electric-fixed-wing"  # G1_ELECTRIC_FW's run id at FIXED_CLOCK
# The files a sizing-only fixed-wing run writes (cost.json's content is covered by the cost tests).
FIXED_WING_RUN_FILES: Final[frozenset[str]] = frozenset({"requirements.json", "fabrication.json", "sizing.json",
                                                         "bom.json", "cost.json", "run_summary.json"})
SAVED_G1_BOM: Final[Path] = Path(__file__).parent / "data" / "flight_control" / "g1" / "bom.json"
# SelectedBOM's computed total, written to bom.json since it became a computed field; the saved G1 design predates it.
BOM_COMPUTED_KEYS: Final[frozenset[str]] = frozenset({"total_hardware_mass_kg"})
# The powertrain the matched run selects. Since later-queue Task 7 (K-36, ruling L-2) the lighter as-built G1 matches a
# 4S pack, motor and ESC, while the saved flight-control G1 design keeps its 2S set; the run's powertrain is pinned by
# the sizing golden's propulsion match instead, and every other BOM line by the saved design.
POWERTRAIN_KEYS: Final[frozenset[str]] = frozenset({"battery", "cruise_motor", "cruise_esc"})
# The BOM's payload records: the catalogue part shown in the parts list and the part the design is booked on.
PAYLOAD_KEYS: Final[tuple[str, ...]] = ("payload", "payload_booked")
# The run's battery, cruise motor and cruise ESC records (later-queue Task 7 re-baseline, ruling L-2; review M5).
G1_RUN_POWERTRAIN: Final[Path] = Path(__file__).parent / "data" / "g1_run_powertrain.json"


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


def _bom_text(dump: dict[str, object]) -> str:
    """A fixed-wing bom.json as golden text: display-only, computed and powertrain keys left out, canonical
    rounding."""
    kept = {k: v for k, v in dump.items() if k not in BOM_COMPUTED_KEYS | POWERTRAIN_KEYS}
    return canonical(strip_display_only(kept), digits=SNAPSHOT_DIGITS)


def test_fixed_wing_run_outputs_match_the_goldens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: a fixed clock, so the run id is the known one
    monkeypatch.setattr(pipeline, "datetime", _FixedClock)
    # Act
    run = pipeline.run_design(G1_ELECTRIC_FW, outputs_root=tmp_path / "o", db_path=tmp_path / "c.db",
                              with_aero_cad=False)
    out = run.out_dir
    # Assert: the same files, the stored sizing golden and the saved G1 design's parts list
    assert run.run_id == FIXED_RUN_ID and {p.name for p in out.iterdir()} == FIXED_WING_RUN_FILES
    # kit-fix dropped the NEW_SIZING_KEYS exclusion; the run record (why auto chose its powertrain) is pinned by its
    # own tests and left out, as tests/golden._sizing_text does
    sizing = {k: v for k, v in json.loads((out / "sizing.json").read_text()).items() if k not in RUN_RECORD_KEYS}
    assert canonical(strip_display_only(sizing), digits=SNAPSHOT_DIGITS) == stored_snapshot(
        (GOLDEN_DIR / "g1" / "sizing.json").read_text())
    bom = json.loads((out / "bom.json").read_text())
    # Payload placement Phase A Tasks 1-2 (634b294, fa53290): a payload record carries `mount`, which the saved G1
    # design predates. The catalogue LiDAR row has no override (None: derived from its sensor type) and the booked
    # untyped Custom is internal with a window (Decision 2); the rest of each record is the saved design's.
    assert (bom["payload"]["mount"], bom["payload_booked"]["mount"]) == (None, "internal_window")
    without_mount = {**bom, **{k: {f: v for f, v in bom[k].items() if f != "mount"} for k in PAYLOAD_KEYS}}
    assert _bom_text(without_mount) == _bom_text(json.loads(SAVED_G1_BOM.read_text()))
    match = json.loads((GOLDEN_DIR / "g1" / "sizing.json").read_text())["propulsion_match"]
    assert (bom["battery"]["series"], bom["cruise_motor"]["name"], bom["cruise_esc"]["name"]) == (
        match["series"], match["cruise_motor"], match["cruise_esc"])
    assert bom["battery"]["name"] == sizing["battery_pack_name"]
    powertrain = {k: bom[k] for k in sorted(POWERTRAIN_KEYS)}  # every value of the three records, not only names
    assert canonical(strip_display_only(powertrain), digits=SNAPSHOT_DIGITS) == G1_RUN_POWERTRAIN.read_text().strip()
