"""Blade count in the BEMT prop tables (FPV Task 8, spec §10.3).

FPV props are mostly three-blade: the generic BEMT blade is scaled to each prop's diameter, pitch and blade count.
A two-blade call (every fixed-wing caller) keeps its cache file name and its table exactly as before.
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final

import pytest

from src.tools.database import fpv_seed
from src.tools.propulsion import prop_tables
from src.tools.propulsion.bemt import (PROP_AIRFOIL, PROP_MODEL_VERSION, PolarMachTopError, PropModelError,
                                       generic_blade)
from src.tools.propulsion.prop_tables import (FPV_GRID, GRID_SPEC, TWO_BLADES, PropellerTable, _cache_path,
                                              propeller_table)
from src.tools.sizing.aero_model import air_properties, speed_of_sound_ms

FIVE_INCH: Final[tuple[float, float]] = (0.127, 0.1092)  # HQProp 5 in x 4.3 in
THREE_BLADES: Final[int] = 3
STATIC_RPM: Final[float] = 20_000.0


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Never touch the shared table cache: point it at a temp dir and drop the in-memory cache."""
    monkeypatch.setenv(prop_tables.CACHE_DIR_ENV, str(tmp_path))
    propeller_table.cache_clear()
    yield tmp_path
    propeller_table.cache_clear()


def test_two_blade_cache_path_is_unchanged() -> None:
    # the library versions joined the key (review 13p-b, I1): the rest of the name is unchanged
    # rebaseline fixes 2 (s): the fixed-wing grid's own spec keys its files (the thin-air density refinement)
    expected: str = (f"prop_v{PROP_MODEL_VERSION}_{PROP_AIRFOIL}_g{prop_tables.FIXED_WING_GRID.spec}_"
                     f"l{prop_tables.LIBRARY_SPEC}_"
                     "D0.254_P0.1778.json")
    assert _cache_path(0.254, 0.1778).name == expected
    assert _cache_path(0.254, 0.1778, TWO_BLADES).name == expected


def test_three_blade_cache_path_differs() -> None:
    path: Path = _cache_path(0.127, 0.1092, THREE_BLADES)
    assert path.name.endswith("_B3.json")
    assert path.name == _cache_path(0.127, 0.1092).name.replace(".json", "_B3.json")


def test_three_blade_table_makes_more_static_thrust() -> None:
    # Arrange
    rho, mu = air_properties(0.0)
    sound: float = speed_of_sound_ms(0.0)
    # Act
    two, three = (propeller_table(*FIVE_INCH, n) for n in (TWO_BLADES, THREE_BLADES))
    # Assert: more solidity, more static thrust at the same rpm; each table records its blade count
    assert three.thrust_n(STATIC_RPM, 0.0, rho, mu, sound) > two.thrust_n(STATIC_RPM, 0.0, rho, mu, sound)
    assert (two.n_blades, three.n_blades) == (TWO_BLADES, THREE_BLADES)
    saved: dict[str, Any] = json.loads(_cache_path(*FIVE_INCH, THREE_BLADES).read_text(encoding="utf-8"))
    assert saved["n_blades"] == THREE_BLADES


def test_two_blade_default_matches_explicit_two_blades() -> None:
    assert propeller_table(*FIVE_INCH) == propeller_table(*FIVE_INCH, TWO_BLADES)


def _small_table(n_blades: int) -> PropellerTable:
    return PropellerTable(0.2, 0.1, (0.0, 1.0), (0.4, 0.8), (0.5, 1.0),  # ends at the full tip-Mach ceiling
                          (((0.1, 0.0), (0.1, 0.0)), ((0.1, 0.0), (0.1, 0.0))),
                          (((0.05, 0.01), (0.05, 0.01)), ((0.05, 0.01), (0.05, 0.01))),
                          ((1.0, 1.0), (1.0, 1.0)), n_blades)


def test_cache_payload_without_blades_loads_as_two_blade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: a pre-Task-8 payload (no "n_blades" key) at the unchanged two-blade path
    payload: dict[str, Any] = prop_tables._to_payload(_small_table(TWO_BLADES))
    del payload["n_blades"]
    _cache_path(0.2, 0.1).write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(prop_tables, "_build_table", lambda *a: pytest.fail("must load, not rebuild"))
    # Act
    table: PropellerTable = propeller_table(0.2, 0.1)
    # Assert
    assert table.n_blades == TWO_BLADES
    assert table == _small_table(TWO_BLADES)


def test_payload_with_other_blade_count_is_stale() -> None:
    payload: dict[str, Any] = prop_tables._to_payload(_small_table(THREE_BLADES))
    with pytest.raises(ValueError, match="n_blades"):
        prop_tables._from_payload(payload, 0.2, 0.1, TWO_BLADES)
    assert prop_tables._from_payload(payload, 0.2, 0.1, THREE_BLADES).n_blades == THREE_BLADES


def test_build_passes_blade_count_to_the_blade(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: record the blade count the BEMT solver sees
    seen: list[int] = []
    real = prop_tables.bemt_points

    def spy(blade, *args, **kwargs):  # type: ignore[no-untyped-def]
        seen.append(blade.n_blades)
        return real(blade, *args, **kwargs)
    monkeypatch.setattr(prop_tables, "bemt_points", spy)
    # Act
    table: PropellerTable = prop_tables._build_table(*FIVE_INCH, THREE_BLADES)
    # Assert
    assert set(seen) == {THREE_BLADES}
    assert table.n_blades == THREE_BLADES


@pytest.mark.parametrize("bad", [0, -1, 2.5, True])
def test_propeller_table_rejects_a_bad_blade_count(bad: Any) -> None:
    with pytest.raises(ValueError, match="blade"):
        propeller_table(*FIVE_INCH, bad)


def test_warm_cache_includes_fpv_propellers(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: one fixed-wing prop and two FPV props (one shares the fixed-wing size and blade count)
    calls: list[tuple[float, float, int, str]] = []
    fixed = [SimpleNamespace(diameter_m=0.254, pitch_m=0.1778)]
    fpv = [SimpleNamespace(diameter_m=0.127, pitch_m=0.1092, blades=3),
           SimpleNamespace(diameter_m=0.254, pitch_m=0.1778, blades=2)]
    monkeypatch.setattr(prop_tables, "_catalogue_propellers", lambda: fixed)
    monkeypatch.setattr(fpv_seed, "fpv_rows", lambda table: fpv if table == "fpv_propellers" else pytest.fail(table))
    monkeypatch.setattr(prop_tables, "propeller_table",
                        lambda d, p, n=TWO_BLADES, g=prop_tables.FIXED_WING_GRID: calls.append((d, p, n, g.name)))
    # Act
    summary = prop_tables.warm_cache()
    # Assert: FPV props are tabulated on the FPV grid (FR-26), even at a fixed-wing size and blade count
    assert sorted(calls) == [(0.127, 0.1092, 3, "fpv"), (0.254, 0.1778, 2, "fixed-wing"), (0.254, 0.1778, 2, "fpv")]
    assert summary.distinct == 3
    assert summary.failed == ()


# ---------------------------------------------------------------- FR-22: per-table tip-Mach ceiling

LEGACY_GRID_SPEC: Final[str] = "62de5fd28b"  # the grid hash every pre-FPV cache file is keyed by
# sha256 of the canonical payload (no "n_blades"; every grid value written to PIN_SIGNIFICANT_DIGITS) for every
# fixed-wing catalogue prop, from fresh builds whose unrounded payloads were byte-identical to the pre-Task-8 cache.
PINNED_HASHES: Final[Path] = Path(__file__).parent / "data" / "fixed_wing_prop_table_hashes.json"
# Why 6: CT and CP built on macOS arm64 and in the Linux Docker image differ by float noise of up to 2e-11 relative
# (axes and j_limit are exact). Rounding still splits a value lying on a rounding boundary: measured over all 132
# tables, 10 digits split 69 tables, 9 split 13, 8 split 1, 7 and 6 split none (about x10 fewer per digit dropped).
# 6 keeps the expected split count about two orders below one table, while a real model change (> 1e-6 relative)
# still moves the hash (see the mutation tests below).
PIN_SIGNIFICANT_DIGITS: Final[int] = 6
GRID_KEYS: Final[frozenset[str]] = frozenset({"j", "tip_mach", "rho_eq", "ct", "cp", "j_limit"})
HIGH_PITCH: Final[tuple[float, float]] = (0.1016, 0.10922)  # HQProp 4 in x 4.3 in: P/D 1.075
POLAR_MACH_TOP: Final[float] = 0.85


def _fixed_wing_sizes() -> list[tuple[float, float]]:
    from src.tools.database.seed_data import catalog_rows
    return sorted({(p.diameter_m, p.pitch_m) for p in catalog_rows("propellers")})


def _canonical(values: Any) -> Any:
    """Nested grid values as strings at PIN_SIGNIFICANT_DIGITS (string, not float, so the text is exact)."""
    if isinstance(values, list):
        return [_canonical(v) for v in values]
    return format(values, f".{PIN_SIGNIFICANT_DIGITS - 1}e")


def _table_hash(table: PropellerTable) -> str:
    """The pinned fingerprint: the payload without "n_blades", grid values rounded to PIN_SIGNIFICANT_DIGITS."""
    payload: dict[str, Any] = prop_tables._to_payload(table)
    assert payload.pop("n_blades") == TWO_BLADES
    canonical: dict[str, Any] = {k: _canonical(v) if k in GRID_KEYS else v for k, v in payload.items()}
    return hashlib.sha256(json.dumps(canonical).encode("utf-8")).hexdigest()


def _pins() -> dict[str, str]:
    pinned: dict[str, Any] = json.loads(PINNED_HASHES.read_text(encoding="utf-8"))
    assert pinned["grid"] == prop_tables.FIXED_WING_GRID.spec  # regenerated for the thin-air refinement (fixes 2, s)
    assert pinned["significant_digits"] == PIN_SIGNIFICANT_DIGITS
    return pinned["tables"]


def _size_key(diameter_m: float, pitch_m: float) -> str:
    return f"D{float(diameter_m)!r}_P{float(pitch_m)!r}"


def test_fixed_wing_cache_keys_are_the_fixed_wing_grid_s() -> None:
    # GRID_SPEC (and so the FPV key) is unchanged; rebaseline fixes 2 (s) keys the fixed-wing files by the fixed-wing
    # grid's own spec, GRID_SPEC with its thin-air density refinement
    assert GRID_SPEC == LEGACY_GRID_SPEC != prop_tables.FIXED_WING_GRID.spec
    for diameter_m, pitch_m in _fixed_wing_sizes():
        name: str = (f"prop_v1_naca4409_g{prop_tables.FIXED_WING_GRID.spec}_l{prop_tables.LIBRARY_SPEC}_"
                     f"{_size_key(diameter_m, pitch_m)}.json")  # the library versions joined the key (I1)
        assert _cache_path(diameter_m, pitch_m).name == name


def test_every_fixed_wing_prop_has_a_pinned_hash() -> None:
    assert set(_pins()) == {_size_key(*size) for size in _fixed_wing_sizes()}


@pytest.mark.parametrize("size", _fixed_wing_sizes(), ids=lambda size: _size_key(*size))
def test_fixed_wing_table_matches_its_pinned_hash(size: tuple[float, float]) -> None:
    # Arrange + Act: a fresh build, whatever cache is present
    table: PropellerTable = prop_tables._build_table(*size)
    # Assert
    assert table.ceiling_rule is None
    assert _table_hash(table) == _pins()[_size_key(*size)]


MUTATION_SIZE: Final[tuple[float, float]] = (0.2032, 0.1016)
REAL_CHANGE: Final[float] = 1e-5  # relative: well above the pin precision, far below any model change worth keeping
FLOAT_NOISE: Final[float] = 1e-12  # relative: the scale of the host/Docker difference


def _with_ct_cell(table: PropellerTable, factor: float) -> PropellerTable:
    """The table with one mid-grid CT value scaled by `factor`."""
    planes = [[list(row) for row in plane] for plane in table.ct]
    m, k, i = len(planes) // 2, len(planes[0]) // 2, len(planes[0][0]) // 4
    planes[m][k][i] *= factor
    return replace(table, ct=tuple(tuple(tuple(row) for row in plane) for plane in planes))


def test_pinned_hash_catches_a_one_cell_change_but_not_float_noise() -> None:
    table: PropellerTable = prop_tables._build_table(*MUTATION_SIZE)
    pin: str = _pins()[_size_key(*MUTATION_SIZE)]
    assert _table_hash(table) == pin
    assert _table_hash(_with_ct_cell(table, 1.0 + REAL_CHANGE)) != pin
    assert _table_hash(_with_ct_cell(table, 1.0 + FLOAT_NOISE)) == pin


def test_pinned_hash_catches_a_small_model_change(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: the generic blade with every chord 0.1 % wider (a real, small model change)
    real_blade = prop_tables.generic_blade

    def wider(diameter_m: float, pitch_m: float, n_blades: int = TWO_BLADES) -> Any:
        blade = real_blade(diameter_m, pitch_m, n_blades)
        return replace(blade, chord_over_radius=tuple(c * 1.001 for c in blade.chord_over_radius))
    monkeypatch.setattr(prop_tables, "generic_blade", wider)
    # Act + Assert
    assert _table_hash(prop_tables._build_table(*MUTATION_SIZE)) != _pins()[_size_key(*MUTATION_SIZE)]


def test_high_pitch_prop_gets_a_reduced_mach_ceiling() -> None:
    table: PropellerTable = propeller_table(*HIGH_PITCH, THREE_BLADES, FPV_GRID)
    top: float = table.tip_mach[-1]
    assert top < prop_tables.TABLE_MAX_TIP_MACH
    helical: float = top * (1.0 + (prop_tables._zero_thrust_j_at_top(table) / prop_tables.math.pi) ** 2) ** 0.5
    assert helical <= POLAR_MACH_TOP
    assert table.ceiling_rule == prop_tables.CEILING_RULE


def test_lookup_above_a_reduced_ceiling_raises() -> None:
    table: PropellerTable = propeller_table(*HIGH_PITCH, THREE_BLADES, FPV_GRID)
    rho, mu = air_properties(0.0)
    sound: float = prop_tables.TABLE_SPEED_OF_SOUND
    rpm_above: float = 1.01 * table.tip_mach[-1] * sound / (prop_tables.math.pi * HIGH_PITCH[0]) * 60.0
    with pytest.raises(ValueError, match="outside the table range"):
        table.thrust_n(rpm_above, 0.0, rho * prop_tables.TABLE_MU / mu, prop_tables.TABLE_MU, sound)


def test_zero_thrust_j_interpolates_the_ct_crossing() -> None:
    table: PropellerTable = _small_table(TWO_BLADES)  # CT 0.1 at J 0, 0.0 at J 1 in every row
    assert prop_tables._zero_thrust_j_at_top(table) == 1.0
    half = PropellerTable(0.2, 0.1, (0.0, 1.0), (0.2, 0.4), (0.5, 1.0),
                          (((0.1, 0.0), (0.1, 0.0)), ((0.1, -0.1), (0.1, -0.3))), table.cp, table.j_limit)
    assert prop_tables._zero_thrust_j_at_top(half) == 0.5


def test_zero_thrust_j_raises_a_named_error_when_a_row_never_crosses() -> None:
    table: PropellerTable = _small_table(TWO_BLADES)
    positive = PropellerTable(0.2, 0.1, table.j, table.tip_mach, table.rho_eq,
                              (table.ct[0], ((0.1, 0.0), (0.1, 0.05))), table.cp, table.j_limit)
    with pytest.raises(ValueError, match="row 1 never reaches CT <= 0"):
        prop_tables._zero_thrust_j_at_top(positive)


def test_a_table_that_builds_keeps_the_full_mach_ceiling() -> None:
    table: PropellerTable = propeller_table(*FIVE_INCH, THREE_BLADES)
    assert table.tip_mach[-1] == prop_tables.TABLE_MAX_TIP_MACH
    assert table.ceiling_rule is None


def test_the_polar_mach_failure_is_typed() -> None:
    blade = generic_blade(*HIGH_PITCH, THREE_BLADES)
    with pytest.raises(PolarMachTopError, match="before zero thrust"):
        prop_tables._build_to(blade, prop_tables.TABLE_MAX_TIP_MACH)


def test_a_polar_mach_failure_takes_the_capped_path(monkeypatch: pytest.MonkeyPatch) -> None:
    # Arrange: the full-ceiling build fails at the polar top; record the ceiling the capped path is handed
    sentinel: PropellerTable = _small_table(THREE_BLADES)
    handed: list[float] = []

    def full_fails(blade: Any, mach_top: float, grid: Any = None) -> PropellerTable:
        raise PolarMachTopError("section Mach number 0.851 exceeds the polar grid top 0.85")
    monkeypatch.setattr(prop_tables, "_build_to", full_fails)
    monkeypatch.setattr(prop_tables, "_build_capped",
                        lambda blade, ceiling, grid=None: handed.append(ceiling) or sentinel)
    # Act
    table: PropellerTable = prop_tables._build_table(*FIVE_INCH, THREE_BLADES, FPV_GRID)
    # Assert
    assert table is sentinel
    assert len(handed) == 1 and handed[0] < prop_tables.TABLE_MAX_TIP_MACH


def test_a_fixed_wing_polar_mach_failure_is_reraised_uncapped(monkeypatch: pytest.MonkeyPatch) -> None:
    # Ruling FR-36 (review M-1): the per-table ceiling is FPV-only; a fixed-wing prop failing at the polar top stays
    # refused, so match_search keeps skipping it.
    error = PolarMachTopError("section Mach number 0.851 exceeds the polar grid top 0.85")

    def full_fails(blade: Any, mach_top: float, grid: Any = None) -> PropellerTable:
        raise error
    monkeypatch.setattr(prop_tables, "_build_to", full_fails)
    monkeypatch.setattr(prop_tables, "_build_capped", lambda *a: pytest.fail("must not cap a fixed-wing table"))
    with pytest.raises(PolarMachTopError) as raised:
        prop_tables._build_table(*FIVE_INCH, THREE_BLADES)
    assert raised.value is error


def test_a_capped_payload_off_the_fpv_grid_is_stale() -> None:
    payload: dict[str, Any] = prop_tables._to_payload(propeller_table(*HIGH_PITCH, THREE_BLADES, FPV_GRID))
    with pytest.raises(ValueError, match="FPV-only"):
        prop_tables._from_payload(payload, *HIGH_PITCH, THREE_BLADES)


@pytest.mark.parametrize("error", [PropModelError("BEMT failed at J 0.300 before zero thrust"),
                                   PropModelError("section Reynolds number 9e3 is outside the polar grid")])
def test_a_failure_other_than_the_polar_mach_top_is_reraised_uncapped(
        monkeypatch: pytest.MonkeyPatch, error: PropModelError) -> None:
    def full_fails(blade: Any, mach_top: float, grid: Any = None) -> PropellerTable:
        raise error
    monkeypatch.setattr(prop_tables, "_build_to", full_fails)
    monkeypatch.setattr(prop_tables, "_build_capped", lambda *a: pytest.fail("must not cap a non-Mach failure"))
    with pytest.raises(PropModelError) as raised:
        prop_tables._build_table(*FIVE_INCH, THREE_BLADES)
    assert raised.value is error


def test_a_failure_not_at_the_polar_mach_top_still_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise PropModelError("every point failed")
    monkeypatch.setattr(prop_tables, "bemt_points", broken)
    with pytest.raises(PropModelError, match="every point failed"):
        prop_tables._build_table(*HIGH_PITCH, THREE_BLADES)


def test_capped_payload_records_the_ceiling_rule() -> None:
    table: PropellerTable = propeller_table(*HIGH_PITCH, THREE_BLADES, FPV_GRID)
    payload: dict[str, Any] = prop_tables._to_payload(table)
    assert payload["ceiling_rule"] == prop_tables.CEILING_RULE
    assert prop_tables._from_payload(payload, *HIGH_PITCH, THREE_BLADES, FPV_GRID) == table


@pytest.mark.parametrize("rule", ["0000000000", None])
def test_capped_payload_with_another_or_no_ceiling_rule_is_stale(rule: str | None) -> None:
    payload: dict[str, Any] = prop_tables._to_payload(propeller_table(*HIGH_PITCH, THREE_BLADES, FPV_GRID))
    if rule is None:
        del payload["ceiling_rule"]
    else:
        payload["ceiling_rule"] = rule
    with pytest.raises(ValueError, match="ceiling_rule"):
        prop_tables._from_payload(payload, *HIGH_PITCH, THREE_BLADES, FPV_GRID)


def test_uncapped_payload_carrying_a_ceiling_rule_is_stale() -> None:
    payload: dict[str, Any] = {**prop_tables._to_payload(_small_table(TWO_BLADES)), "ceiling_rule": "abc"}
    with pytest.raises(ValueError, match="ceiling_rule"):
        prop_tables._from_payload(payload, 0.2, 0.1)


def test_the_capped_path_steps_down_only_on_the_polar_mach_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    other = PropModelError("section Reynolds number 9e3 is outside the polar grid")
    tried: list[float] = []

    def fails(blade: Any, mach_top: float, grid: Any = None) -> PropellerTable:
        tried.append(mach_top)
        raise other
    monkeypatch.setattr(prop_tables, "_build_to", fails)
    with pytest.raises(PropModelError) as raised:
        prop_tables._build_capped(generic_blade(*FIVE_INCH, THREE_BLADES), 0.7)
    assert raised.value is other
    assert tried == [0.7]
