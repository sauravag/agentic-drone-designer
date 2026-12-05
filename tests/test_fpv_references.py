"""Registry tests for the researched FPV reference rows (Task 5): commercial frames and builds, practice defaults.

Each prop size and each required practice default is either covered by sourced rows or declared missing, and the
research doc records every row and every gap.
"""

from pathlib import Path
from typing import Final

import pytest

from src.schemas.fpv_catalog.references import (COMMERCIAL_BUILDS, COMMERCIAL_FRAMES, MISSING_PRACTICE_DEFAULTS,
                                                PRACTICE_DEFAULTS, SIZES_WITHOUT_FRAME,
                                                SIZES_WITHOUT_FREESTYLE_BUILDS)
from src.schemas.fpv_requirements import PROP_SIZES_IN
from src.tools.database.fpv_seed import FRAME_TABLE, load_fpv_part
from src.tools.database.seed_data import seed_database

# Test-local (ruling PF-12): the practice defaults the FPV sizing needs, keyed (profile, field).
REQUIRED_PRACTICE_KEYS: Final[tuple[tuple[str, str], ...]] = (
    ("scout", "thrust_to_weight_min"), ("freestyle", "thrust_to_weight_min"), ("scout", "flight_time_min"))
# Physical sanity bounds (test bounds, not design figures): a 3-7 inch frame or build outside them is a unit leak.
FRAME_MASS_SANITY_KG: Final[tuple[float, float]] = (0.01, 1.0)
BUILD_AUW_SANITY_KG: Final[tuple[float, float]] = (0.05, 3.0)
REFERENCE_FREESTYLE_SIZE_IN: Final[int] = 5  # fpv5_free
REFERENCE_SCOUT_SIZE_IN: Final[int] = 7  # fpv7_scout
RESEARCH_DOC: Final[Path] = Path(__file__).resolve().parents[1] / "docs/research/2026-12-03-fpv-references.md"
NOT_FOUND_HEADING: Final[str] = "## Not found"


def _not_found_section() -> str:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    assert NOT_FOUND_HEADING in text, f"{RESEARCH_DOC.name} has no '{NOT_FOUND_HEADING}' section"
    return text.split(NOT_FOUND_HEADING, 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_every_size_has_a_frame_or_is_declared_missing(size: int) -> None:
    assert any(f.prop_size_in == size for f in COMMERCIAL_FRAMES) != (size in SIZES_WITHOUT_FRAME)


@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_every_size_has_freestyle_builds_or_is_declared_missing(size: int) -> None:
    has_builds = any(b.prop_size_in == size and b.category == "freestyle" for b in COMMERCIAL_BUILDS)
    assert has_builds != (size in SIZES_WITHOUT_FREESTYLE_BUILDS)


@pytest.mark.parametrize("key", REQUIRED_PRACTICE_KEYS)
def test_practice_default_is_unique_or_declared_missing(key: tuple[str, str]) -> None:
    count = sum((d.profile, d.field) == key for d in PRACTICE_DEFAULTS)
    assert (count == 1) != (key in MISSING_PRACTICE_DEFAULTS) and count <= 1


def test_declared_gaps_name_only_known_keys() -> None:
    assert SIZES_WITHOUT_FRAME | SIZES_WITHOUT_FREESTYLE_BUILDS <= set(PROP_SIZES_IN)
    assert MISSING_PRACTICE_DEFAULTS <= set(REQUIRED_PRACTICE_KEYS)


def test_reference_sizes_are_covered() -> None:  # fpv5_free and fpv7_scout depend on these
    assert REFERENCE_FREESTYLE_SIZE_IN not in SIZES_WITHOUT_FRAME | SIZES_WITHOUT_FREESTYLE_BUILDS
    assert REFERENCE_SCOUT_SIZE_IN not in SIZES_WITHOUT_FRAME


def test_reference_masses_are_physical() -> None:
    low, high = FRAME_MASS_SANITY_KG
    assert all(low <= f.mass_kg <= high for f in COMMERCIAL_FRAMES)
    low, high = BUILD_AUW_SANITY_KG
    assert all(low <= b.all_up_weight_kg <= high for b in COMMERCIAL_BUILDS)


def test_row_names_are_unique() -> None:
    names = [f.name for f in COMMERCIAL_FRAMES] + [b.name for b in COMMERCIAL_BUILDS]
    assert len(names) == len(set(names))


def test_every_source_quotes_the_text_it_backs() -> None:  # M2: the quote is the human check on field matching
    rows = (*COMMERCIAL_FRAMES, *COMMERCIAL_BUILDS, *PRACTICE_DEFAULTS)
    assert all(source.note for row in rows for source in row.sources)


def test_researched_frames_round_trip_through_the_seeded_catalogue(tmp_path: Path) -> None:
    db = seed_database(tmp_path / "c.db")
    loaded = [load_fpv_part(db, FRAME_TABLE, f.name).model_copy(update={"id": None}) for f in COMMERCIAL_FRAMES]
    assert loaded == list(COMMERCIAL_FRAMES)


def test_research_doc_lists_every_row() -> None:
    text = RESEARCH_DOC.read_text(encoding="utf-8")
    names = [f.name for f in COMMERCIAL_FRAMES] + [b.name for b in COMMERCIAL_BUILDS]
    urls = [s.url for d in PRACTICE_DEFAULTS for s in d.sources]
    assert [item for item in names + urls if item not in text] == []


def test_research_doc_not_found_section_matches_declared_gaps() -> None:
    section = _not_found_section()
    missing = [f"{size}-inch frame" for size in sorted(SIZES_WITHOUT_FRAME)]
    missing += [f"{size}-inch freestyle build" for size in sorted(SIZES_WITHOUT_FREESTYLE_BUILDS)]
    missing += [f"{profile} {field}" for profile, field in sorted(MISSING_PRACTICE_DEFAULTS)]
    assert [item for item in missing if item not in section] == []
