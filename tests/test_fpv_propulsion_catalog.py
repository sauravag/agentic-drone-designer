"""Registry tests for the researched FPV propulsion rows (Task 6): motors, propellers, maker thrust tables, 4-in-1
ESCs and packs.

Each role at each prop size has at least three options or a declared gap, every propeller family is gated by a maker
thrust table whose motor is catalogued, and the research doc records every row, gap and unpriced part.
"""

import csv
import re
from pathlib import Path
from typing import Final

import pytest

from src.schemas.fpv_catalog.escs import FPV_ESCS
from src.schemas.fpv_catalog.motors import FPV_MOTORS, PROPULSION_GAPS
from src.schemas.fpv_catalog.packs import FPV_PACKS
from src.schemas.fpv_catalog.propellers import FPV_PROPELLERS
from src.schemas.fpv_catalog.thrust_tables import FPV_THRUST_TABLES, MAKER_LINE_MARKER, maker_line
from src.schemas.fpv_components import FpvMotor, FpvPack, FpvPart, FpvPropeller, hub_fits_shaft
from src.schemas.fpv_references import ThrustTableRow
from src.schemas.fpv_requirements import PROP_SIZES_IN
from src.schemas.price_list import COMPARABLE_PREFIX, DEFAULT_PRICE_DIR
from src.tools.database.catalog_variants import MAX_CELL_V
from src.tools.database.fpv_seed import load_fpv_part
from src.tools.database.seed_data import catalog_rows, seed_database
from src.tools.database.fpv_seed import registered_fpv_catalog
from src.tools.fpv.prop_gate import offered_propellers
from tests import fpv_fixtures as fx

MIN_OPTIONS_PER_ROLE: Final[int] = 3   # spec §9
MIN_THROTTLE_ROWS: Final[int] = 3      # spec §10.3 "several throttles"
MIN_ESC_OPTIONS: Final[int] = 3        # spec §9
# "calibrated propeller": propellers the thrust-table gate offers (ruling FR-25: calibrated per propeller).
GAP_ROLES: Final[tuple[str, ...]] = ("motor", "propeller", "pack", "calibrated propeller")
RESEARCH_DOC: Final[Path] = Path(__file__).resolve().parents[1] / "docs/research/2026-12-03-fpv-propulsion.md"
GAPS_HEADING: Final[str] = "## Gaps"
UNPRICED_HEADING: Final[str] = "## Unpriced parts"
# The price files whose exact rows name FPV catalogue parts (the rest of each file is fixed-wing comparables).
FPV_PRICE_FILES: Final[tuple[str, ...]] = ("motors.csv", "propellers.csv", "escs.csv", "packs.csv")

# Test-local helpers (ruling PF-12).
MOTOR_NAMES: Final[frozenset[str]] = frozenset(m.name for m in FPV_MOTORS)
PROPELLER_NAMES: Final[frozenset[str]] = frozenset(p.name for p in FPV_PROPELLERS)
PROPULSION_PARTS: Final[tuple[FpvPart, ...]] = (*FPV_MOTORS, *FPV_PROPELLERS, *FPV_ESCS, *FPV_PACKS)


def _cells_suited_to(size: int) -> frozenset[int]:
    """The series cell counts the motor makers rate for motors that suit `size`-inch props."""
    return frozenset(cells for m in FPV_MOTORS if size in m.prop_sizes_in
                     for cells in range(m.cells_min, m.cells_max + 1))


def options(role: str, size: int) -> list[FpvMotor | FpvPropeller | FpvPack]:
    """The catalogue options for `role` at a prop size: motors by `prop_sizes_in`, propellers by `size_class_in` whose
    hub fits the shaft of a motor at that size, and packs by the cells the motor makers suit to that size."""
    if role == "motor":
        return [m for m in FPV_MOTORS if size in m.prop_sizes_in]
    if role == "calibrated propeller":
        return list(offered_propellers(registered_fpv_catalog(), size))
    if role == "propeller":  # ruling FR-15: only propellers whose hub fits a catalogued motor's shaft count
        motors = options("motor", size)
        return [p for p in FPV_PROPELLERS if p.size_class_in == size and any(hub_fits_shaft(p, m) for m in motors)]
    if role == "pack":
        return [p for p in FPV_PACKS if p.series in _cells_suited_to(size)]
    raise ValueError(f"unknown role {role!r}")


def rows_for_family(family: str) -> list[ThrustTableRow]:
    """The thrust-table rows whose propeller belongs to `family`."""
    members = {p.name for p in FPV_PROPELLERS if p.family == family}
    return [r for r in FPV_THRUST_TABLES if r.propeller_name in members]


def _section(heading: str) -> str:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    assert heading in text, f"{RESEARCH_DOC.name} has no '{heading}' section"
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def _exact_price_keys() -> set[str]:
    keys: set[str] = set()
    for name in FPV_PRICE_FILES:
        with (DEFAULT_PRICE_DIR / name).open(encoding="utf-8", newline="") as handle:
            keys |= {row["item_key"] for row in csv.DictReader(handle)
                     if not row["item_key"].startswith(COMPARABLE_PREFIX)}
    return keys


@pytest.mark.parametrize("role", GAP_ROLES)
@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_three_options_per_role_per_size_or_declared_gap(role: str, size: int) -> None:
    assert (len(options(role, size)) >= MIN_OPTIONS_PER_ROLE) != ((role, size) in PROPULSION_GAPS)


def test_declared_gaps_name_only_known_keys_and_give_a_reason() -> None:
    assert all(role in GAP_ROLES and size in PROP_SIZES_IN for role, size in PROPULSION_GAPS)
    assert all(reason.strip() for reason in PROPULSION_GAPS.values())


def test_three_inch_propeller_gap_is_the_hub_fit() -> None:  # ruling FR-15
    assert [p.name for p in options("propeller", 3)] == ["HQProp 3X3X4"]
    assert "3X3X4" in PROPULSION_GAPS[("propeller", 3)]


def test_hub_fits_only_a_shaft_of_its_bore() -> None:
    motor = fx.fixture_motor(shaft_diameter_mm=5.0)
    assert hub_fits_shaft(fx.fixture_propeller(hub_shaft_mm=5.0), motor)
    assert not hub_fits_shaft(fx.fixture_propeller(hub_shaft_mm=1.5), motor)


def test_escs_span_three_options() -> None:
    assert len(FPV_ESCS) >= MIN_ESC_OPTIONS
    # Deliberately conservative: the motor's short-duration peak / maximum current (a 3-13 s rating) is compared with
    # the ESC's per-channel continuous rating, so a served motor never asks more than the ESC carries indefinitely.
    unserved = [m.name for m in FPV_MOTORS if not any(e.continuous_current_a >= m.max_current_a for e in FPV_ESCS)]
    assert unserved == []


def test_every_prop_family_has_a_usable_thrust_table() -> None:
    families = {p.family for p in FPV_PROPELLERS}
    assert families
    for family in families:
        rows = rows_for_family(family)
        assert len({r.throttle for r in rows}) >= MIN_THROTTLE_ROWS, family
        assert all(r.motor_name in MOTOR_NAMES for r in rows), family


def test_thrust_rows_name_catalogue_parts() -> None:
    assert FPV_THRUST_TABLES
    assert all(r.motor_name in MOTOR_NAMES and r.propeller_name in PROPELLER_NAMES for r in FPV_THRUST_TABLES)


def test_each_thrust_table_has_several_throttles() -> None:
    tables: dict[tuple[str, str, float | None], set[float]] = {}
    for r in FPV_THRUST_TABLES:
        tables.setdefault((r.motor_name, r.propeller_name, r.voltage_v), set()).add(r.throttle)
    assert all(len(throttles) >= MIN_THROTTLE_ROWS for throttles in tables.values())


def test_thrust_rows_carry_the_maker_voltage_within_the_motor_rating() -> None:  # PF-11
    motors = {m.name: m for m in FPV_MOTORS}
    assert all(r.voltage_v is not None for r in FPV_THRUST_TABLES)
    assert all(r.voltage_v <= motors[r.motor_name].cells_max * MAX_CELL_V for r in FPV_THRUST_TABLES)


def test_thrust_tables_rise_with_throttle() -> None:
    tables: dict[tuple[str, str, float | None], list[ThrustTableRow]] = {}
    for r in FPV_THRUST_TABLES:
        tables.setdefault((r.motor_name, r.propeller_name, r.voltage_v), []).append(r)
    for rows in tables.values():
        thrusts = [r.thrust_g for r in sorted(rows, key=lambda r: r.throttle)]
        assert thrusts == sorted(thrusts)


def _numbers(text: str) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def test_thrust_notes_are_the_maker_line_that_holds_the_figures() -> None:  # review I2: literal text, not generated
    for r in FPV_THRUST_TABLES:
        note = r.sources[0].note
        assert note.startswith("transcribed from"), note
        assert {r.thrust_g, r.current_a, r.throttle * 100} <= _numbers(maker_line(note)), note


def test_every_thrust_row_carries_the_makers_rpm_from_its_line() -> None:  # ruling FR-27
    for r in FPV_THRUST_TABLES:
        assert r.rpm is not None and r.rpm in _numbers(maker_line(r.sources[0].note)), r
        assert "rpm" in r.sources[0].figures


def test_maker_line_survives_apostrophes_and_quotes() -> None:
    note = f"transcribed from the maker's 'HQ7x4x3' table{MAKER_LINE_MARKER}40% 648 6.4 it's 'Max'"
    assert maker_line(note) == "40% 648 6.4 it's 'Max'"
    with pytest.raises(ValueError, match="no maker line"):
        maker_line("transcribed from a table: '40% 648 6.4'")


def test_part_names_are_unique() -> None:
    names = [p.name for p in PROPULSION_PARTS]
    assert len(names) == len(set(names))


def test_every_source_quotes_the_text_it_backs() -> None:  # M2: the quote is the human check on field matching
    rows = (*PROPULSION_PARTS, *FPV_THRUST_TABLES)
    assert all(source.note for row in rows for source in row.sources)


def test_price_rows_name_catalogue_parts() -> None:
    # Later-queue Task 9-11 review (cb90fda): motors.csv also prices the fixed-wing QX-MOTOR QAA2814 cruise motors by
    # their exact names, so an exact row names an FPV part or a fixed-wing cruise motor
    catalogue = {p.name for p in PROPULSION_PARTS} | {m.name for m in catalog_rows("cruise_motors")}
    assert _exact_price_keys() <= catalogue


def test_research_doc_lists_every_row() -> None:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    assert [p.name for p in PROPULSION_PARTS if p.name not in text] == []


def test_research_doc_lists_every_gap() -> None:
    section = _section(GAPS_HEADING)
    assert [key for key in PROPULSION_GAPS if f"{key[0]}, {key[1]}-inch" not in section] == []


def test_research_doc_lists_every_unpriced_part() -> None:
    section = _section(UNPRICED_HEADING)
    priced = _exact_price_keys()
    assert [p.name for p in PROPULSION_PARTS if p.name not in priced and p.name not in section] == []


def test_researched_parts_round_trip_through_the_seeded_catalogue(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    tables = (("fpv_motors", FPV_MOTORS), ("fpv_propellers", FPV_PROPELLERS), ("fpv_escs", FPV_ESCS),
              ("fpv_packs", FPV_PACKS))
    for table, rows in tables:
        loaded = [load_fpv_part(db, table, r.name).model_copy(update={"id": None, "reference_price_usd": None})
                  for r in rows]
        assert loaded == list(rows), table


def test_pack_burst_rating_is_the_quoted_burst_and_no_duration_is_invented() -> None:
    # FR-30: burst_c only where the page gives "<n>C Burst"; no CNHL page quoted states a burst duration.
    for pack in FPV_PACKS:
        quoted = re.search(r"(\d+)C Burst", " ".join(s.note or "" for s in pack.sources))
        assert pack.burst_c == (float(quoted.group(1)) if quoted else None), pack.name
        assert pack.burst_duration_s is None and pack.max_burst_a is None, pack.name
