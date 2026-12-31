"""Kit-fix Task 3: sizing books the rounded pack (the lightest at the energy sizing needs) and re-solves until the pack
choice stops changing (spec 5.1, rulings K2/K3)."""

import json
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
from src.schemas.pack_draw import PackDraw
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.database.matcher import select_bom
from src.tools.database.packs import build_pack, class_cells, lightest_pack
from src.tools.database.seed_data import seed_database
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pack_loop import MAX_PACK_PASSES, PackSizing, size_with_pack
from src.units import WH_TO_J
from tests.reference_designs import CASES, G1_ELECTRIC_FW, G1_HAND_LAUNCH, G2_VTAIL_PUSHER_VTOL, saved_kit_design

FAKE_STRING_KG: Final[float] = 0.25  # fake pack: mass per parallel string
FAKE_STRING_WH: Final[float] = 50.0
FAKE_BASE_MTOW_KG: Final[float] = 10.0


def _db() -> Path:
    path: Path = Path(tempfile.mkdtemp(prefix="pack_loop_")) / "catalog.db"
    seed_database(path)
    return path


DB: Final[Path] = _db()
SAVED_MATCHED_DIR: Final[Path] = Path(__file__).parent / "data" / "flight_control"


# The SizingOutput keys the pack loop added (kit-fix Task 3): a record saved before it has none of them
PACK_LOOP_KEYS: Final[tuple[str, ...]] = ("battery_pack_name", "battery_cell_name", "battery_series",
                                          "battery_parallel", "pack_passes", "sizing_notes")


def _saved_matched_design(case: str) -> tuple[OperationalRequirements, SizingOutput]:
    """(requirements, sizing) of a matched design as saved before the pack loop: the saved fixture
    (tests/data/flight_control/<case>) without the pack-loop keys. Step 1 re-baseline (kit-fix spec §5.1): the
    fixtures were regenerated with the pack loop, so the pre-loop record is the same JSON with those keys removed."""
    folder: Path = SAVED_MATCHED_DIR / case
    saved: dict = json.loads((folder / "sizing.json").read_text())
    legacy = {key: value for key, value in saved.items() if key not in PACK_LOOP_KEYS}
    return (OperationalRequirements.model_validate_json((folder / "requirements.json").read_text()),
            SizingOutput.model_validate(legacy))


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
    # Arrange: P 3 -> 4 -> 4 with MTOW following the pack mass (the last sizing moved MTOW by 0.25 kg). Sizing is
    # deterministic, so the repeat is the fixed point: no confirming sizing (ruling K-6).
    size = _CountingSize(fake_size_with_pack_mass)
    result = size_with_pack(size, fake_pick([3, 4, 4]), mtow_of)
    assert result.pack.parallel == 4 and result.passes == 2
    assert size.calls == 3  # the pack-free start, then P3 and P4 once each
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)


def test_pack_cycle_reuses_the_heavier_packs_evaluation():
    size = _CountingSize(fake_size_with_pack_mass)
    result = size_with_pack(size, fake_pick([3, 4, 3]), mtow_of)  # re-pick at P4's MTOW: 3 (lighter), accepted
    assert result.evaluation.pack.parallel == 4
    assert result.evaluation.mtow_kg == pytest.approx(FAKE_BASE_MTOW_KG + 4 * FAKE_STRING_KG)
    assert size.calls == 3  # no re-size: the P4 evaluation is reused


def test_pack_cycle_raises_when_the_heaviest_pack_needs_a_heavier_one():
    with pytest.raises(SizingDivergenceError, match="needs a heavier pack still.*4S5P"):
        size_with_pack(fake_size, fake_pick([3, 4, 3, 5]), mtow_of)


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

POWER_CELL: Final[str] = "Molicel INR-18650-P30B"  # 30 A (80 °C cut-off) on 3 Ah: a 10C rating
POWER_LIMITED: Final[PackDraw] = PackDraw.single(5000.0, 100.0 * WH_TO_J, 0.0)


def test_c_rate_ceiling_caps_the_cell_current():
    cell = next(c for c in class_cells(POWER_CELL) if c.name == POWER_CELL)
    derated = build_pack(cell, 12, POWER_LIMITED, DEFAULT_ASSUMPTIONS)  # power cells: 4C by default
    lowered = build_pack(cell, 12, POWER_LIMITED, DesignAssumptions(liion_power_cell_max_c_rate=2.0))
    assert derated.max_c_rate == pytest.approx(DEFAULT_ASSUMPTIONS.liion_power_cell_max_c_rate)
    assert lowered.max_c_rate == pytest.approx(2.0)
    assert lowered.parallel > derated.parallel


def test_binding_c_rate_changes_the_pick():
    cells = class_cells(POWER_CELL)
    picks = {rate: lightest_pack(cells, 12, POWER_LIMITED, DesignAssumptions(liion_power_cell_max_c_rate=rate))[1].name
             for rate in (0.5, 5.0)}
    assert picks[0.5] != picks[5.0]


# ------------------------------------------------------------------ ruling K-7: the matcher's pack keeps the reserve

_OBJECTIVE = re.compile(r"for ([0-9.]+) Wh of mission energy")
_PACK_ESTIMATE = re.compile(r"pack estimate .*: ([0-9.]+) Wh, [0-9.]+ kg, for ([0-9.]+) Wh delivered with the reserve")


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


# ------------------------------------------------------------------ ruling K-9: no warm start, no path dependence


def test_a_matched_pass_does_not_depend_on_the_previous_pass(monkeypatch: pytest.MonkeyPatch):
    from src.tools.sizing import mission_solver as ms  # noqa: PLC0415
    from src.tools.sizing.propulsion_loop import efficiencies_from  # noqa: PLC0415

    captured: dict[str, object] = {}
    real = ms.size_with_matching

    def spy(size_pass, context_for, seed, *args, **kwargs):
        captured.update(size_pass=size_pass, seed=seed)
        return real(size_pass, context_for, seed, *args, **kwargs)

    monkeypatch.setattr(ms, "size_with_matching", spy)
    final = size_aircraft(G1_HAND_LAUNCH).propulsion_match  # Task 13g: for the retired G1 V-tail
    other = size_aircraft(G1_ELECTRIC_FW).propulsion_match  # another matched set, sized in between
    size_pass, seed = captured["size_pass"], captured["seed"]
    alone = size_pass(efficiencies_from(final, seed), final)
    size_pass(efficiencies_from(other, seed), other)
    after_other = size_pass(efficiencies_from(final, seed), final)
    assert (after_other.design.pack.name, after_other.mtow_out) == (alone.design.pack.name, alone.mtow_out)


def test_pack_loop_has_no_warm_start_argument():
    # Task 13r: `fewer` (one string fewer, for the lighter fixed point) is not a start: the loop still starts pack-free
    import inspect  # noqa: PLC0415
    assert list(inspect.signature(size_with_pack).parameters) == ["size_fixed", "pick", "mtow_of", "fewer"]


# ------------------------------------------------------------------ Task 13r: the lighter fixed point


LIGHT_FIXED_POINT_KG: Final[float] = 10.8  # the fake pick: three strings hold the draw up to this take-off mass


def _string_boundary_pick(evaluation: _FakeEvaluation) -> Battery:
    """Three strings up to LIGHT_FIXED_POINT_KG, four above: with MTOW = 10 kg + the pack, both 3P (10.75 kg) and 4P
    (11.0 kg) are fixed points."""
    return _fake_pack(3 if evaluation.mtow_kg <= LIGHT_FIXED_POINT_KG else 4)


def _heavy_start_size(pack: Optional[Battery]) -> _FakeEvaluation:
    """The pack-free start books a heavier estimate (12 kg), so the loop reaches 4P first; with a pack, MTOW = 10 kg +
    the pack."""
    return _FakeEvaluation(pack, 12.0 if pack is None else FAKE_BASE_MTOW_KG + pack.mass_kg)


def _one_fewer(pack: Battery) -> Optional[Battery]:
    return _fake_pack(pack.parallel - 1) if pack.parallel > 1 else None


def test_the_pack_loop_takes_the_lighter_fixed_point_one_string_down():
    # Arrange: 4P (11.0 kg) is reached from the heavy start, and 3P (10.75 kg) is a fixed point too (g1 on the Samsung
    # 50E bus, Task 13r: 6S4P at 4.556 kg, 6S3P at 3.917 kg)
    # Act
    result = size_with_pack(_heavy_start_size, _string_boundary_pick, mtow_of, _one_fewer)
    # Assert
    assert result.pack.parallel == 3 and result.evaluation.mtow_kg == pytest.approx(10.75)
    assert result.evaluation.pack == result.pack


def test_the_pack_loop_keeps_its_pack_when_one_string_fewer_does_not_hold():
    # Arrange: 2P sizes to 10.5 kg, where the pick wants 3P: not a fixed point. From a 3P start the loop keeps 3P.
    size = _CountingSize(lambda pack: _FakeEvaluation(pack, 10.5 if pack is None else
                                                        FAKE_BASE_MTOW_KG + pack.mass_kg))
    # Act
    result = size_with_pack(size, _string_boundary_pick, mtow_of, _one_fewer)
    # Assert: the pack-free start, 3P, and the 2P trial
    assert result.pack.parallel == 3 and result.evaluation.pack.parallel == 3
    assert size.calls == 3


HEAVY_CELL_STRING_KG: Final[float] = 0.25  # the two-cell class of the review minor of Task 13r (A)
LIGHT_CELL_STRING_KG: Final[float] = 0.22
OTHER_CELL_ABOVE_KG: Final[float] = 10.9  # the fake pick: the heavy cell's 4P above this take-off mass, else light 3P


def _cell_pack(cell: str, string_kg: float, parallel: int) -> Battery:
    return Battery(name=f"{cell} 4S{parallel}P", mass_kg=string_kg * parallel, chemistry="li_ion",
                   capacity_wh=FAKE_STRING_WH * parallel, max_c_rate=5.0, voltage_v=14.4, length_m=0.1,
                   width_m=0.1, height_m=0.1, cell_name=cell, series=4, parallel=parallel)


def _two_cell_pick(evaluation: _FakeEvaluation) -> Battery:
    """The heavy cell's 4P (11.0 kg, a fixed point) above OTHER_CELL_ABOVE_KG; below it the light cell's 3P (10.66 kg,
    a fixed point too)."""
    if evaluation.mtow_kg > OTHER_CELL_ABOVE_KG:
        return _cell_pack("heavy cell", HEAVY_CELL_STRING_KG, 4)
    return _cell_pack("light cell", LIGHT_CELL_STRING_KG, 3)


def _one_fewer_of_its_cell(pack: Battery) -> Optional[Battery]:
    string_kg = pack.mass_kg / pack.parallel
    return _cell_pack(pack.cell_name, string_kg, pack.parallel - 1) if pack.parallel > 1 else None


def test_the_pack_loop_follows_a_lighter_pack_of_another_cell_the_trial_picks():
    # Arrange: the heavy start reaches the heavy cell's 4P (11.0 kg); its one-string-fewer trial (3P, 10.75 kg) is not
    # a fixed point, but the pick there is the light cell's 3P, lighter than 4P and a fixed point itself (10.66 kg)
    # Act
    result = size_with_pack(_heavy_start_size, _two_cell_pick, mtow_of, _one_fewer_of_its_cell)
    # Assert
    assert result.pack.name == "light cell 4S3P"
    assert result.evaluation.pack == result.pack
    assert result.evaluation.mtow_kg == pytest.approx(10.66)


# ------------------------------------------------------------------ ruling K-10: the self-consistent cycle member


@dataclass(frozen=True)
class _SetEvaluation:
    set_name: Optional[str]
    mtow_kg: float


def _set_match(tag: str, mass_kg: float):
    from tests.test_propulsion_loop import _match  # noqa: PLC0415
    return _match(tag, mass_kg)


def _set_loop(sized_mtow: dict[Optional[str], float], sequence: list):
    from src.tools.sizing import propulsion_loop as loop  # noqa: PLC0415
    from src.tools.sizing.mission_profile import seed_efficiencies  # noqa: PLC0415
    from src.tools.sizing.layouts import layout_spec  # noqa: PLC0415
    from tests.test_propulsion_loop import _sequence_matcher  # noqa: PLC0415

    calls: list[Optional[str]] = []

    def size_pass(_efficiencies, match):
        name: Optional[str] = None if match is None else match.cruise_motor
        calls.append(name)
        return _SetEvaluation(name, sized_mtow[name])

    fake, _ = _sequence_matcher(sequence)
    result = loop.size_with_matching(size_pass, lambda ev: ev, seed_efficiencies(layout_spec("pod_boom_tractor"), 0.95),
                                     fake, mtow_of=lambda ev: ev.mtow_kg)
    return result, calls


def test_cycle_takes_the_lightest_self_consistent_member():
    # 2S sized at 5.00 kg re-matches to 3S; 3S sized at 4.97 kg re-matches to 2S. 3S was matched at 5.00 kg >= its own
    # 4.97 kg (consistent); 2S was last matched at 4.97 kg < its own 5.00 kg. So 3S, reusing its evaluation.
    two, three = _set_match("2S", 0.157), _set_match("3S", 0.105)
    result, calls = _set_loop({None: 4.45, "motor 2S": 5.00, "motor 3S": 4.97}, [two, three, two])
    assert result.match.set_key == three.set_key and result.evaluation.mtow_kg == 4.97
    assert calls == [None, "motor 2S", "motor 3S"]  # no re-size
    assert any("cycled" in note and "matched at a mass at least" in note for note in result.match.notes)


def test_three_set_cycle_takes_the_lightest_design_matched_at_a_heavier_mass():
    # A (5.2 kg) -> B (5.0 kg) -> C (5.1 kg) -> A. B was matched at A's 5.2 kg >= 5.0: the lightest consistent member.
    a, b, c = _set_match("A", 0.2), _set_match("B", 0.15), _set_match("C", 0.1)
    result, calls = _set_loop({None: 4.8, "motor A": 5.2, "motor B": 5.0, "motor C": 5.1}, [a, b, c, a])
    assert result.match.set_key == b.set_key and result.evaluation.mtow_kg == 5.0
    assert calls == [None, "motor A", "motor B", "motor C"]
