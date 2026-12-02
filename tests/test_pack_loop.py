"""Kit-fix Task 3: sizing books the rounded pack (the lightest at the energy sizing needs) and re-solves until the pack
choice stops changing (spec 5.1, rulings K2/K3)."""

import tempfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Optional

import pytest

from src.schemas.components import Battery, SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pack_loop import MAX_PACK_PASSES, PACK_LOOP_MTOW_TOL, PackSizing, size_with_pack
from tests.reference_designs import CASES, G2_VTAIL_PUSHER_VTOL, saved_kit_design

FAKE_STRING_KG: Final[float] = 0.25  # fake pack: mass per parallel string
FAKE_STRING_WH: Final[float] = 50.0
FAKE_BASE_MTOW_KG: Final[float] = 10.0


def _db() -> Path:
    path: Path = Path(tempfile.mkdtemp(prefix="pack_loop_")) / "catalog.db"
    seed_database(path)
    return path


DB: Final[Path] = _db()
SAVED_MATCHED_DIR: Final[Path] = Path(__file__).parent / "data" / "flight_control"


def _saved_matched_design(case: str) -> tuple[OperationalRequirements, SizingOutput]:
    """(requirements, sizing) of a matched design saved before the pack loop (tests/data/flight_control/<case>)."""
    folder: Path = SAVED_MATCHED_DIR / case
    return (OperationalRequirements.model_validate_json((folder / "requirements.json").read_text()),
            SizingOutput.model_validate_json((folder / "sizing.json").read_text()))


# ------------------------------------------------------------------ fakes for the generic loop


@dataclass(frozen=True)
class _FakeEvaluation:
    pack: Optional[Battery]
    mtow_kg: float


def _fake_pack(parallel: int) -> Battery:
    return Battery(name=f"fake cell 4S{parallel}P", mass_kg=FAKE_STRING_KG * parallel, chemistry="li_ion",
                   capacity_wh=FAKE_STRING_WH * parallel, max_c_rate=5.0, voltage_v=14.4, length_m=0.1,
                   width_m=0.1, height_m=0.1, cell_name="fake cell", series=4, parallel=parallel)


def fake_size(pack: Optional[Battery]) -> _FakeEvaluation:
    """A sizing whose MTOW does not depend on the pack (the loop then settles on the first repeat)."""
    return _FakeEvaluation(pack, FAKE_BASE_MTOW_KG)


def fake_size_with_pack_mass(pack: Optional[Battery]) -> _FakeEvaluation:
    """A sizing whose MTOW carries the pack mass (a new pack moves MTOW)."""
    return _FakeEvaluation(pack, FAKE_BASE_MTOW_KG + (pack.mass_kg if pack is not None else 0.0))


def fake_pick(parallels: Iterable[int]) -> Callable[[_FakeEvaluation], Battery]:
    """Picks the packs of `parallels` in turn, whatever the evaluation."""
    queue: Iterator[int] = iter(parallels)
    return lambda _evaluation: _fake_pack(next(queue))


def mtow_of(evaluation: _FakeEvaluation) -> float:
    return evaluation.mtow_kg


def test_pack_loop_settles_when_state_repeats():          # fake size_fixed/pick: P 3 -> 4 -> 4
    result = size_with_pack(fake_size, fake_pick([3, 4, 4]), mtow_of)
    assert result.pack.parallel == 4 and result.passes == 2


def test_pack_cycle_takes_heavier_pack_with_note():        # P 3 -> 4 -> 3
    result = size_with_pack(fake_size, fake_pick([3, 4, 3]), mtow_of)
    assert result.pack.parallel == 4 and any("cycled" in n for n in result.notes)


def test_pack_loop_cap_raises_readable_error():            # never repeats
    with pytest.raises(SizingDivergenceError, match=f"did not settle in {MAX_PACK_PASSES}"):
        size_with_pack(fake_size, fake_pick(range(3, 40)), mtow_of)


def test_pack_loop_returns_the_evaluation_sized_with_the_pack():
    result: PackSizing[_FakeEvaluation] = size_with_pack(fake_size, fake_pick([3, 4, 4]), mtow_of)
    assert result.evaluation.pack == result.pack


def test_repeated_pack_with_moving_mtow_re_sizes_before_stopping():
    # Arrange: P 3 -> 4 -> 4 -> 4, with MTOW following the pack mass: the first repeat of 4 follows a 0.25 kg MTOW move
    # (above PACK_LOOP_MTOW_TOL), so the pack is sized once more and the loop stops when MTOW holds.
    result = size_with_pack(fake_size_with_pack_mass, fake_pick([3, 4, 4, 4]), mtow_of)
    assert result.pack.parallel == 4 and result.passes == 3
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)
    assert PACK_LOOP_MTOW_TOL < FAKE_STRING_KG / FAKE_BASE_MTOW_KG


def test_pack_cycle_re_sizes_with_the_heavier_pack():
    result = size_with_pack(fake_size_with_pack_mass, fake_pick([3, 4, 3]), mtow_of)
    assert result.evaluation.pack.parallel == 4
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)


def test_pack_loop_cap_names_the_packs_tried():
    with pytest.raises(SizingDivergenceError, match="fake cell 4S3P.*fake cell 4S10P"):
        size_with_pack(fake_size, fake_pick(range(3, 40)), mtow_of)


# ------------------------------------------------------------------ the reference designs


@cache
def sized_and_matched(req: OperationalRequirements) -> tuple[SizingOutput, SelectedBOM]:
    sizing: SizingOutput = size_aircraft(req)
    return sizing, select_bom(DB, component_needs(sizing, req))


@pytest.mark.parametrize("case", sorted(CASES))
def test_sized_battery_is_the_bom_pack(case):
    sizing, bom = sized_and_matched(CASES[case])
    assert bom.battery.name == sizing.battery_pack_name
    assert bom.battery.mass_kg == pytest.approx(sizing.battery_mass_kg, rel=1e-9)


@pytest.mark.parametrize("case", sorted(CASES))
def test_sizing_records_the_pack_and_its_passes(case):
    sizing, bom = sized_and_matched(CASES[case])
    assert (sizing.battery_cell_name, sizing.battery_series, sizing.battery_parallel) == (
        bom.battery.cell_name, bom.battery.series, bom.battery.parallel)
    assert sizing.pack_passes is not None and 1 <= sizing.pack_passes <= MAX_PACK_PASSES
    assert any("pass budget" in note for note in sizing.sizing_notes)


def test_g2_vtail_repicks_away_from_the_4680_cell():
    assert size_aircraft(G2_VTAIL_PUSHER_VTOL).battery_cell_name != "Li-ion 4680 22Ah"


def test_legacy_sizing_without_pack_fields_loads_and_matches():
    # The kit_designs records predate propulsion matching (select_bom refuses them for that reason, not for the pack
    # fields), so the legacy record here is the matched G2 saved before the pack loop.
    req, sizing = _saved_matched_design("g2")
    assert sizing.battery_pack_name is None and sizing.sizing_notes == ()
    bom = select_bom(DB, component_needs(sizing, req))     # falls back to the match's cell
    assert (bom.battery.cell_name, bom.battery.series) == (sizing.propulsion_match.cell_name,
                                                           sizing.propulsion_match.series)


def test_legacy_kit_design_record_loads_without_pack_fields():
    _, sizing, _ = saved_kit_design("g2")
    assert sizing.battery_pack_name is None and sizing.pack_passes is None
