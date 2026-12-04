"""Blade count in the BEMT prop tables (FPV Task 8, spec §10.3).

FPV props are mostly three-blade: the generic BEMT blade is scaled to each prop's diameter, pitch and blade count.
A two-blade call (every fixed-wing caller) keeps its cache file name and its table exactly as before.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final

import pytest

from src.tools.database import fpv_seed
from src.tools.propulsion import prop_tables
from src.tools.propulsion.bemt import PROP_AIRFOIL, PROP_MODEL_VERSION
from src.tools.propulsion.prop_tables import (GRID_SPEC, TWO_BLADES, PropellerTable, _cache_path, propeller_table)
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
    expected: str = f"prop_v{PROP_MODEL_VERSION}_{PROP_AIRFOIL}_g{GRID_SPEC}_D0.254_P0.1778.json"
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
    return PropellerTable(0.2, 0.1, (0.0, 1.0), (0.2, 0.4), (0.5, 1.0),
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
    calls: list[tuple[float, float, int]] = []
    fixed = [SimpleNamespace(diameter_m=0.254, pitch_m=0.1778)]
    fpv = [SimpleNamespace(diameter_m=0.127, pitch_m=0.1092, blades=3),
           SimpleNamespace(diameter_m=0.254, pitch_m=0.1778, blades=2)]
    monkeypatch.setattr(prop_tables, "_catalogue_propellers", lambda: fixed)
    monkeypatch.setattr(fpv_seed, "fpv_rows", lambda table: fpv if table == "fpv_propellers" else pytest.fail(table))
    monkeypatch.setattr(prop_tables, "propeller_table", lambda d, p, n=TWO_BLADES: calls.append((d, p, n)))
    # Act
    summary = prop_tables.warm_cache()
    # Assert
    assert sorted(calls) == [(0.127, 0.1092, 3), (0.254, 0.1778, 2)]
    assert summary.distinct == 2
    assert summary.failed == ()


# ---------------------------------------------------------------- FR-22: per-table tip-Mach ceiling

LEGACY_GRID_SPEC: Final[str] = "62de5fd28b"  # the grid hash every pre-FPV cache file is keyed by
SHARED_CACHE: Final[Path] = prop_tables.cache_dir()  # read at import, before the autouse fixture redirects it
HIGH_PITCH: Final[tuple[float, float]] = (0.1016, 0.10922)  # HQProp 4 in x 4.3 in: P/D 1.075
POLAR_MACH_TOP: Final[float] = 0.85
# Fixed-wing sizes rebuilt against the shared cache: smallest, a mid size, the highest P/D in the catalogue.
REBUILD_SAMPLE: Final[tuple[tuple[float, float], ...]] = ((0.2032, 0.1016), (0.254, 0.1778), (0.2032, 0.1422))


def _fixed_wing_sizes() -> list[tuple[float, float]]:
    from src.tools.database.seed_data import catalog_rows
    return sorted({(p.diameter_m, p.pitch_m) for p in catalog_rows("propellers")})


def test_fixed_wing_cache_keys_are_unchanged() -> None:
    assert GRID_SPEC == LEGACY_GRID_SPEC
    for diameter_m, pitch_m in _fixed_wing_sizes():
        legacy: str = f"prop_v1_naca4409_g{LEGACY_GRID_SPEC}_D{float(diameter_m)!r}_P{float(pitch_m)!r}.json"
        assert _cache_path(diameter_m, pitch_m).name == legacy


@pytest.mark.parametrize("size", REBUILD_SAMPLE)
def test_fixed_wing_table_rebuilds_byte_identical(size: tuple[float, float]) -> None:
    cached: Path = SHARED_CACHE / _cache_path(*size).name
    if not cached.is_file():
        pytest.skip(f"no shared cache file {cached.name}")
    payload: dict[str, Any] = prop_tables._to_payload(prop_tables._build_table(*size))
    assert payload.pop("n_blades") == TWO_BLADES
    assert json.dumps(payload) == cached.read_text(encoding="utf-8")


def test_high_pitch_prop_gets_a_reduced_mach_ceiling() -> None:
    table: PropellerTable = propeller_table(*HIGH_PITCH, THREE_BLADES)
    top: float = table.tip_mach[-1]
    assert top < prop_tables.TABLE_MAX_TIP_MACH
    helical: float = top * (1.0 + (prop_tables.zero_thrust_j_at_top(table) / prop_tables.math.pi) ** 2) ** 0.5
    assert helical <= POLAR_MACH_TOP


def test_lookup_above_a_reduced_ceiling_raises() -> None:
    table: PropellerTable = propeller_table(*HIGH_PITCH, THREE_BLADES)
    rho, mu = air_properties(0.0)
    sound: float = prop_tables.TABLE_SPEED_OF_SOUND
    rpm_above: float = 1.01 * table.tip_mach[-1] * sound / (prop_tables.math.pi * HIGH_PITCH[0]) * 60.0
    with pytest.raises(ValueError, match="outside the table range"):
        table.thrust_n(rpm_above, 0.0, rho * prop_tables.TABLE_MU / mu, prop_tables.TABLE_MU, sound)


def test_zero_thrust_j_interpolates_the_ct_crossing() -> None:
    table: PropellerTable = _small_table(TWO_BLADES)  # CT 0.1 at J 0, 0.0 at J 1 in every row
    assert prop_tables.zero_thrust_j_at_top(table) == 1.0
    half = PropellerTable(0.2, 0.1, (0.0, 1.0), (0.2, 0.4), (0.5, 1.0),
                          (((0.1, 0.0), (0.1, 0.0)), ((0.1, -0.1), (0.1, -0.3))), table.cp, table.j_limit)
    assert prop_tables.zero_thrust_j_at_top(half) == 0.5


def test_a_table_that_builds_keeps_the_full_mach_ceiling() -> None:
    assert propeller_table(*FIVE_INCH, THREE_BLADES).tip_mach[-1] == prop_tables.TABLE_MAX_TIP_MACH


def test_a_failure_not_at_the_polar_mach_top_still_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.tools.propulsion.bemt import PropModelError

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise PropModelError("every point failed")
    monkeypatch.setattr(prop_tables, "bemt_points", broken)
    with pytest.raises(PropModelError, match="every point failed"):
        prop_tables._build_table(*HIGH_PITCH, THREE_BLADES)
