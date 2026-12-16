"""The balance search's kit hunt (ruling T4-2, review I1/I2), on a fake analyser and fake packings: a Group 1-2 design
prefers a balanced wing station that builds its kit, falls back to the first balanced station within a bounded
number of evaluations when none does, and Group 3 stops at the first balanced station as before."""

from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import build  # noqa: E402

BAND = SimpleNamespace(minimum=0.08, maximum=0.14, target=0.11)
FIRST_STATION: float = 0.30
KIT_GROUP, SHELL_GROUP = 1, 3


def _packing(margin: float, has_kit: bool) -> SimpleNamespace:
    balanced: bool = BAND.minimum <= margin <= BAND.maximum
    return SimpleNamespace(static_margin=margin, band=BAND, interference_count=0, is_balanced=balanced,
                           kit=object() if has_kit else None, components=(), clearance=SimpleNamespace(strikes=False))


STUB_ROOT_CHORD: float = 0.2  # of the stub's 1 m pod: the root's TE meets no section break at the stations used


def _layout(station: float) -> SimpleNamespace:
    """A stub layout: a 1 m pod whose wing root starts at `station` (the search keeps the root off section breaks)."""
    wing = SimpleNamespace(x_le_root_m=station, root_chord_m=STUB_ROOT_CHORD)
    return SimpleNamespace(wing_station=round(station, 6), wing=wing, fuselage_length_m=1.0)


def _run(monkeypatch: pytest.MonkeyPatch, group: int, kit_stations: set[float],
         margins: Optional[dict[float, float]] = None) -> build.BalancedDesign:
    """Balance a fake design: every station balanced at the target margin (or `margins`), a kit only at
    `kit_stations`."""
    margins = margins or {}
    monkeypatch.setattr(build, "kit_fuselage_diameter_m", lambda *_, **__: 0.1)  # Task 15: the anchor is a keyword
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing", lambda _s, station, *_a, **_k: _layout(station))
    monkeypatch.setattr(build, "pack_layout", lambda _s, _b, _a, layout, *_r: _packing(
        margins.get(layout.wing_station, BAND.target), layout.wing_station in kit_stations))
    sizing = SimpleNamespace(dod_group=group, fuselage_diameter_m=0.1,
                             kit_pod_anchor_m=None)  # Task 15: the search hands the closure's pod anchor on
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))

    def analyse(layout: SimpleNamespace) -> build.OmlAnalysis:
        return build.OmlAnalysis(None, Path("oml.vsp3"), Path("oml.step"))  # type: ignore[arg-type]
    return build.balance_design(sizing, bom, analyse, wing_station=FIRST_STATION)  # type: ignore[arg-type]


def test_kit_station_beats_a_kitless_station_with_a_better_margin(monkeypatch: pytest.MonkeyPatch) -> None:
    kit_station = 0.35
    design = _run(monkeypatch, KIT_GROUP, {kit_station}, margins={kit_station: BAND.target + 0.02})
    assert design.layout.wing_station == kit_station and design.packing.kit is not None


def test_no_kit_anywhere_returns_the_first_balanced_station_within_the_hunt_budget(
        monkeypatch: pytest.MonkeyPatch) -> None:
    design = _run(monkeypatch, KIT_GROUP, set())
    assert design.layout.wing_station == FIRST_STATION and design.packing.kit is None
    assert design.total_iterations == 1 + build.MAX_KIT_HUNT_EVALUATIONS


def test_group_3_stops_at_the_first_balanced_station(monkeypatch: pytest.MonkeyPatch) -> None:
    design = _run(monkeypatch, SHELL_GROUP, {0.35})
    assert design.layout.wing_station == FIRST_STATION and design.total_iterations == 1
