"""Kit-fix Task 3: sizing books the rounded pack (the lightest at the energy sizing needs) and re-solves until the pack
choice stops changing (spec 5.1, rulings K2/K3)."""

import re
import tempfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import Battery, SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.database.matcher import select_bom
from src.tools.database.packs import build_pack, class_cells, lightest_pack
from src.tools.database.seed_data import seed_database
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pack_loop import MAX_PACK_PASSES, PACK_LOOP_MTOW_TOL, PackSizing, size_with_pack
from src.units import WH_TO_J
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
    """Picks the packs of `parallels` in turn, whatever the evaluation, then repeats the last one."""
    queue: Iterator[int] = iter(parallels)
    last: list[int] = []

    def pick(_evaluation: _FakeEvaluation) -> Battery:
        last[:] = [next(queue, *last)]
        return _fake_pack(last[0])
    return pick


@dataclass
class _CountingSize:
    """`size_fixed` that counts its calls (the loop must not re-size a pack it already sized)."""
    sizer: Callable[[Optional[Battery]], _FakeEvaluation]
    calls: int = 0

    def __call__(self, pack: Optional[Battery]) -> _FakeEvaluation:
        self.calls += 1
        return self.sizer(pack)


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


def test_repeated_pack_stops_without_re_sizing():
    # Arrange: P 3 -> 4 -> 4 with MTOW following the pack mass (the last sizing moved MTOW by 0.25 kg, far above
    # PACK_LOOP_MTOW_TOL). Sizing is deterministic, so the repeat is the fixed point: no confirming sizing (ruling K-6).
    size = _CountingSize(fake_size_with_pack_mass)
    result = size_with_pack(size, fake_pick([3, 4, 4]), mtow_of)
    assert result.pack.parallel == 4 and result.passes == 2
    assert size.calls == 3  # the pack-free start, then P3 and P4 once each
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)
    assert PACK_LOOP_MTOW_TOL < FAKE_STRING_KG / FAKE_BASE_MTOW_KG


def test_pack_cycle_reuses_the_heavier_packs_evaluation():
    size = _CountingSize(fake_size_with_pack_mass)
    result = size_with_pack(size, fake_pick([3, 4, 3]), mtow_of)  # re-pick at P4's MTOW: 3 (lighter), accepted
    assert result.evaluation.pack.parallel == 4
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)
    assert size.calls == 3  # no re-size: the P4 evaluation is reused


def test_pack_cycle_raises_when_the_heaviest_pack_needs_a_heavier_one():
    with pytest.raises(SizingDivergenceError, match="needs a heavier pack still.*4S5P"):
        size_with_pack(fake_size, fake_pick([3, 4, 3, 5]), mtow_of)


def test_warm_start_that_repeats_sizes_once():
    size = _CountingSize(fake_size)
    result = size_with_pack(size, fake_pick([4]), mtow_of, start=_fake_pack(4))
    assert (result.pack.parallel, result.passes, size.calls) == (4, 1, 1)


def test_warm_start_moves_on_when_the_pick_differs():
    size = _CountingSize(fake_size)
    result = size_with_pack(size, fake_pick([5, 5]), mtow_of, start=_fake_pack(4))
    assert (result.pack.parallel, result.passes, size.calls) == (5, 2, 2)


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


# ------------------------------------------------------------------ ruling K-5: the C-rate assumption derates the cell

HIGH_DRAIN: Final[str] = "Li-ion 18650 high-drain 2.5Ah"  # 30 A on 2.5 Ah: a 12C rating
POWER_LIMITED_WH: Final[float] = 100.0
POWER_LIMITED_W: Final[float] = 5000.0


def test_c_rate_assumption_caps_the_cell_current():
    cell = next(c for c in class_cells(HIGH_DRAIN) if c.name == HIGH_DRAIN)
    derated = build_pack(cell, 12, POWER_LIMITED_WH * WH_TO_J, POWER_LIMITED_W, DEFAULT_ASSUMPTIONS)  # 3C default
    rated = build_pack(cell, 12, POWER_LIMITED_WH * WH_TO_J, POWER_LIMITED_W, DesignAssumptions(liion_max_c_rate=30))
    assert derated.max_c_rate == pytest.approx(DEFAULT_ASSUMPTIONS.liion_max_c_rate)
    assert rated.max_c_rate == pytest.approx(cell.max_current_a / (cell.capacity_wh / cell.nominal_voltage_v))
    assert derated.parallel > rated.parallel


def test_binding_c_rate_changes_the_pick():
    cells = class_cells(HIGH_DRAIN)
    picks = {rate: lightest_pack(cells, 12, POWER_LIMITED_WH * WH_TO_J, POWER_LIMITED_W,
                                 DesignAssumptions(liion_max_c_rate=rate))[1].name for rate in (3.0, 30.0)}
    assert picks[3.0] != picks[30.0]


# ------------------------------------------------------------------ ruling K-7: the matcher's pack keeps the reserve

_OBJECTIVE = re.compile(r"for ([0-9.]+) Wh of mission energy")
_PACK_ESTIMATE = re.compile(r"pack estimate .*: ([0-9.]+) Wh, [0-9.]+ kg, for ([0-9.]+) Wh with the reserve")


@pytest.mark.parametrize("case", ["g1", "g2"])
def test_matcher_pack_estimate_holds_the_mission_energy_with_the_reserve(case):
    sizing, _ = sized_and_matched(CASES[case])
    notes: str = " | ".join(sizing.propulsion_match.notes)
    mission_wh = float(_OBJECTIVE.search(notes).group(1))
    capacity_wh, needed_wh = (float(g) for g in _PACK_ESTIMATE.search(notes).groups())
    assert needed_wh == pytest.approx(mission_wh / (1.0 - sizing.energy_reserve_fraction), abs=0.1)
    assert capacity_wh >= needed_wh - 0.5  # whole Wh in the note


# ------------------------------------------------------------------ minor 5: a booked cell other than the matched one


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_booked_cell_other_than_the_matched_one_is_noted(case):
    sizing, _ = sized_and_matched(CASES[case])
    differs: bool = sizing.battery_cell_name != sizing.propulsion_match.cell_name
    assert differs == any("differs from the matched cell" in note for note in sizing.sizing_notes)
