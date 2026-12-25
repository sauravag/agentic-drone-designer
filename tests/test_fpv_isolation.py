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
# gust-flutter Task 6c2: g1 sizing/layout/vsp_geometry moved (MTOW 4.06142 -> 4.06178 kg): overwrap joiner lap sized on the DP460 composite row, 6.89 MPa, not the aluminium round-down 15 MPa (user decision 2026-12-17).
# gust-flutter Task 17 (group (d)): g1 sizing/layout/kit/vsp_geometry moved (the V_C wing gust refuses g1's kit at the default knobs: model estimate, MTOW 4.06178 -> 4.27790 kg, the kit snapshot is the refusal), g1_kit's kit gains bonded root inserts, and g1/g2/g3 sizing gain `root_thickness_scale` and `service_ceiling_m` (Tasks 6e, 9); tests/data/kit_designs unchanged (coordinator ruling: fixed test inputs). Reasons: docs/superpowers/plans/2026-12-16-gust-flutter-notes.md, "Re-baseline record (Task 17)".
# gust-flutter Task 18 (pod rule): g1/kit.json's refusal is read on the 139.8 mm pod where the socket check starts
# (single-root wording), not the 203.7 mm near-cap pod; notes "2026-12-20, Task 18 pod rule".
# Payload placement Phase A (Task 11, master): g1/g2/g3 sizing + layout, g1/g2 vsp_geometry and g1/g1_kit kit moved: the
# internal payload is placed and wired in the pod and the kit cuts its belly window
# (docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md). Task 11c: G1 carries the NextVision Raptor
# (user decision 2026-12-17) and its shallow root takes the WR-01 fallbacks; the saved kit designs gained the
# g1_custom / g1_hand_custom records. Final review I1: g2 sizing, layout and vsp_geometry moved (with no kit, sizing
# flies the pod its pack needs). Master was 98d3e875...5ce9.
# Gust-flutter master merge (2026-12-21): both together, every golden regenerated on the host and in Docker (g1 the
# Raptor model estimate on its flown pod, its kit refused; g1_kit's tractor kit at root x1.09; g2/g3 sizing as master's
# plus the branch's keys); notes "Master merge", merge-logs/digest.log.
# Boom fix (2026-12-23, Docker): g1 and g2 vsp_geometry.json only: OpenVSP builds each boom as a tube (a FUSELAGE, not a
# POD, which came out twice as thick), and its built length and diameter are recorded.
FIXED_WING_GOLDEN_DIGEST: Final[str] = "e220c7ce0c7e28c73ca5d3ddf16e418d72df368907f1450ce6fac2b6545223f1"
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


@pytest.mark.xfail(strict=True, reason="Task 17: the goldens are of the round g1 (a G1 run); no FPV figure moved")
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
    # Task 11c: G1 carries the named NextVision Raptor, booked at its catalogue row (no booked Custom part; no mount
    # override: eo_ir, external), and the saved G1 design was regenerated with it (`mount` included)
    assert bom["payload_booked"] is None and bom["payload"]["mount"] is None
    assert _bom_text(bom) == _bom_text(json.loads(SAVED_G1_BOM.read_text()))
    match = json.loads((GOLDEN_DIR / "g1" / "sizing.json").read_text())["propulsion_match"]
    assert (bom["battery"]["series"], bom["cruise_motor"]["name"], bom["cruise_esc"]["name"]) == (
        match["series"], match["cruise_motor"], match["cruise_esc"])
    assert bom["battery"]["name"] == sizing["battery_pack_name"]
    powertrain = {k: bom[k] for k in sorted(POWERTRAIN_KEYS)}  # every value of the three records, not only names
    assert canonical(strip_display_only(powertrain), digits=SNAPSHOT_DIGITS) == G1_RUN_POWERTRAIN.read_text().strip()
