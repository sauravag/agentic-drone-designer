"""Registry tests for the researched FPV electronics and ground kit (Task 7): flight controllers, GPS units, ELRS
receivers, analog cameras, analog VTXs, antennas and goggles.

Each role has at least three options or a declared gap, every flight controller cites its official ArduPilot board
page, every VTX connector and ESC mount has a matching part, and the research doc records every row, gap and unpriced
part.
"""

import csv
from pathlib import Path
from typing import Final

import pytest

from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.fpv_catalog.electronics import (ELECTRONICS_GAPS, FPV_ANTENNAS, FPV_CAMERAS, FPV_FLIGHT_CONTROLLERS,
                                                 FPV_GOGGLES, FPV_GPS_UNITS, FPV_RECEIVERS, FPV_VTXS)
from src.schemas.fpv_catalog.escs import FPV_ESCS
from src.schemas.fpv_components import FpvPart
from src.schemas.price_list import COMPARABLE_PREFIX, DEFAULT_PRICE_DIR
from src.tools.database import fpv_seed
from src.tools.database.fpv_seed import load_fpv_part
from src.tools.database.seed_data import seed_database

MIN_OPTIONS_PER_ROLE: Final[int] = 3  # spec §9
ARDUPILOT_SOURCE_PREFIXES: Final[tuple[str, ...]] = ("https://ardupilot.org/", "https://github.com/ArduPilot/")
RESEARCH_DOC: Final[Path] = Path(__file__).resolve().parents[1] / "docs/research/2026-12-03-fpv-electronics.md"
GAPS_HEADING: Final[str] = "## Gaps"
UNPRICED_HEADING: Final[str] = "## Unpriced parts"
PRICE_FILE: Final[str] = "avionics.csv"

# Test-local helpers (ruling PF-12): role -> the registry that holds it, and the seeded table it lands in.
ELECTRONICS_ROLES: Final[dict[str, tuple[FpvPart, ...]]] = {
    "flight_controller": FPV_FLIGHT_CONTROLLERS, "gps": FPV_GPS_UNITS, "receiver": FPV_RECEIVERS,
    "camera": FPV_CAMERAS, "vtx": FPV_VTXS, "antenna": FPV_ANTENNAS, "goggles": FPV_GOGGLES}
ROLE_TABLES: Final[dict[str, str]] = {
    "flight_controller": "fpv_flight_controllers", "gps": "fpv_gps_units", "receiver": "fpv_receivers",
    "camera": "fpv_cameras", "vtx": "fpv_vtxs", "antenna": "fpv_antennas", "goggles": "fpv_goggles"}
ELECTRONICS_PARTS: Final[tuple[FpvPart, ...]] = tuple(p for rows in ELECTRONICS_ROLES.values() for p in rows)


def _section(heading: str) -> str:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    assert heading in text, f"{RESEARCH_DOC.name} has no '{heading}' section"
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def _exact_price_keys() -> set[str]:
    with (DEFAULT_PRICE_DIR / PRICE_FILE).open(encoding="utf-8", newline="") as handle:
        return {row["item_key"] for row in csv.DictReader(handle) if not row["item_key"].startswith(COMPARABLE_PREFIX)}


@pytest.mark.parametrize("role", ELECTRONICS_ROLES)
def test_three_options_per_electronics_role_or_declared_gap(role: str) -> None:
    assert (len(ELECTRONICS_ROLES[role]) >= MIN_OPTIONS_PER_ROLE) != (role in ELECTRONICS_GAPS)


def test_declared_gaps_name_only_known_roles_and_give_a_reason() -> None:
    assert set(ELECTRONICS_GAPS) <= set(ELECTRONICS_ROLES)
    assert all(reason.strip() for reason in ELECTRONICS_GAPS.values())


def test_every_fc_cites_its_ardupilot_board_page() -> None:
    assert FPV_FLIGHT_CONTROLLERS
    for fc in FPV_FLIGHT_CONTROLLERS:
        assert any(s.url.startswith(ARDUPILOT_SOURCE_PREFIXES) and "ardupilot_board" in s.figures
                   for s in fc.sources), fc.name


def test_every_vtx_connector_has_an_antenna() -> None:
    connectors = {a.connector for a in FPV_ANTENNAS}
    assert FPV_VTXS and [v.name for v in FPV_VTXS if v.antenna_connector not in connectors] == []


def test_every_esc_mount_has_a_flight_controller() -> None:
    mounts = {fc.mount_pattern for fc in FPV_FLIGHT_CONTROLLERS}
    assert FPV_ESCS  # review M3: not vacuous
    assert [e.name for e in FPV_ESCS if e.mount_pattern not in mounts] == []


def test_every_source_quotes_the_text_it_backs() -> None:  # review I2 / M2: literal maker text is the human check
    assert ELECTRONICS_PARTS and all(source.note for part in ELECTRONICS_PARTS for source in part.sources)


def test_part_names_are_unique() -> None:
    names = [p.name for p in ELECTRONICS_PARTS]
    assert len(names) == len(set(names))


def test_research_doc_lists_every_row() -> None:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    assert [p.name for p in ELECTRONICS_PARTS if p.name not in text] == []


def test_research_doc_lists_every_gap() -> None:
    section = _section(GAPS_HEADING)
    assert [role for role in ELECTRONICS_GAPS if f"`{role}`" not in section] == []


def test_research_doc_lists_every_unpriced_part() -> None:
    section = _section(UNPRICED_HEADING)
    priced = _exact_price_keys()
    assert [p.name for p in ELECTRONICS_PARTS if p.name not in priced and p.name not in section] == []


def test_priced_parts_get_a_figure_from_the_live_price_list() -> None:
    fpv_seed.fpv_catalog.cache_clear()
    try:
        priced = _exact_price_keys()
        for role, table in ROLE_TABLES.items():
            texts = {r.name: r.reference_price_usd for r in fpv_seed.fpv_rows(table)}
            assert texts, role
            assert [n for n, t in texts.items() if n in priced and t == PRICE_NOT_FOUND] == [], role
    finally:
        fpv_seed.fpv_catalog.cache_clear()


def test_researched_parts_round_trip_through_the_seeded_catalogue(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    for role, table in ROLE_TABLES.items():
        rows = ELECTRONICS_ROLES[role]
        loaded = [load_fpv_part(db, table, r.name).model_copy(update={"id": None, "reference_price_usd": None})
                  for r in rows]
        assert loaded == list(rows), table
