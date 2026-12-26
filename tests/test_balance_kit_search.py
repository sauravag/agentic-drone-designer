"""The balance search's kit hunt (ruling T4-2, review I1/I2), on a fake analyser and fake packings: a Group 1-2 design
prefers a balanced wing station that builds its kit, falls back to the first balanced station within a bounded
number of evaluations when none does, and Group 3 stops at the first balanced station as before."""

from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import build  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod  # noqa: E402
from src.tools.sizing.pod_shape import POD_PROFILE, PodShape  # noqa: E402

POD = SimpleNamespace(profile=POD_PROFILE)
BAND = SimpleNamespace(minimum=0.08, maximum=0.14, target=0.11)
FIRST_STATION: float = 0.30
KIT_GROUP, SHELL_GROUP = 1, 3


def _packing(margin: float, has_kit: bool) -> SimpleNamespace:
    balanced: bool = BAND.minimum <= margin <= BAND.maximum
    return SimpleNamespace(static_margin=margin, band=BAND, interference_count=0, is_balanced=balanced,
                           kit=object() if has_kit else None, components=(), clearance=SimpleNamespace(strikes=False))


STUB_ROOT_CHORD: float = 0.2  # of the stub's 1 m pod: the root's TE meets no section break at the stations used


@pytest.fixture(autouse=True)
def _propeller_as_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """The stub layouts carry no propeller station; where the BOM's propeller goes is not what these tests are about
    (`components.with_bom_propeller`, added to the search in Task 13a, is left out of them)."""
    monkeypatch.setattr(build, "with_bom_propeller", lambda layout, _bom: layout)


def _layout(station: float) -> SimpleNamespace:
    """A stub layout: a 1 m pod whose wing root starts at `station` (the search keeps the root off section breaks)."""
    wing = SimpleNamespace(x_le_root_m=station, root_chord_m=STUB_ROOT_CHORD)
    return SimpleNamespace(wing_station=round(station, 6), wing=wing, fuselage_length_m=1.0, pod=POD)


def _run(monkeypatch: pytest.MonkeyPatch, group: int, kit_stations: set[float],
         margins: Optional[dict[float, float]] = None) -> build.BalancedDesign:
    """Balance a fake design: every station balanced at the target margin (or `margins`), a kit only at
    `kit_stations`."""
    margins = margins or {}
    # Task 15: the anchor is a keyword
    monkeypatch.setattr(build, "kit_pod", lambda *_, **__: KitPod(PodShape.round_pod(0.1, 1.0)))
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


# ------------------------------------------------- OML trim failure at a fuselage section break (fix round 2) ---
BREAK: float = 0.15  # POD_PROFILE's first section break; the stub pod is 1 m, so the wing LE fraction = station


def _trim_search(monkeypatch: pytest.MonkeyPatch, fails: callable) -> tuple[build._Search, list[float]]:
    """A search whose stub OpenVSP export leaves no solid OML at the stations `fails` names (as g1 at 0.15 did,
    Docker 2026-12-16); every other station packs at the band's target margin. Returns the search and the stations
    analysed, in order."""
    monkeypatch.setattr(build, "kit_pod", lambda *_, **__: KitPod(PodShape.round_pod(0.1, 1.0)))
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing", lambda _s, station, *_a, **_k: _layout(station))
    monkeypatch.setattr(build, "pack_layout", lambda *_a, **_k: _packing(BAND.target, False))
    analysed: list[float] = []

    def analyse(layout: SimpleNamespace) -> build.OmlAnalysis:
        analysed.append(layout.wing_station)
        if fails(layout.wing_station):
            raise build.OmlNotWatertightError("OML STEP oml.step has no solid: the surface is not watertight")
        return build.OmlAnalysis(None, Path("oml.vsp3"), Path("oml.step"))  # type: ignore[arg-type]

    sizing = SimpleNamespace(dod_group=SHELL_GROUP, fuselage_diameter_m=0.1, kit_pod_anchor_m=None)
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))
    return build._Search(sizing, bom, analyse), analysed  # type: ignore[arg-type]


def test_an_untrimmable_station_is_retried_once_at_the_nearest_station_clear_of_the_breaks(
        monkeypatch: pytest.MonkeyPatch) -> None:
    search, analysed = _trim_search(monkeypatch, lambda station: station == BREAK)
    design = search.evaluate(BREAK)
    retry: float = BREAK + build.SECTION_BREAK_CLEARANCE  # 0.145 and 0.155 are equally near: aft is taken
    assert design is not None and design.layout.wing_station == pytest.approx(retry)
    assert analysed == [BREAK, pytest.approx(retry)]
    assert search.evaluate(retry) is design and len(analysed) == 2  # cached under the station actually built


def test_a_repeat_evaluation_of_an_untrimmable_station_returns_the_same_retry_design(
        monkeypatch: pytest.MonkeyPatch) -> None:
    search, analysed = _trim_search(monkeypatch, lambda station: station == BREAK)
    first = search.evaluate(BREAK)
    assert first is not None
    assert search.evaluate(BREAK) is first and len(analysed) == 2  # same answer, no further run


def test_a_station_on_a_break_that_trims_is_built_unmoved(monkeypatch: pytest.MonkeyPatch) -> None:
    search, analysed = _trim_search(monkeypatch, lambda station: False)
    design = search.evaluate(0.25)  # the LE on the 0.25 break: OpenVSP trims it, so the search keeps it
    assert design is not None and design.layout.wing_station == 0.25 and analysed == [0.25]


def test_an_unbuildable_station_is_booked_and_the_search_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    search, analysed = _trim_search(monkeypatch, lambda station: abs(station - BREAK) < 0.02)
    assert search.evaluate(BREAK) is None  # its retry station fails too: booked, not raised
    assert "OmlNotWatertightError" in search.reasons
    assert search.evaluate(0.30) is not None  # the search continues


# ------------------------------------------------------- a margin in the band beside a collision (Task 8c, round 1) ---
def _strike_search(monkeypatch: pytest.MonkeyPatch, clear_from: float) -> tuple[build.BalancedDesign, list[float]]:
    """The margin is a hair over its target up to station 0.36 and 0.02 under it behind that, in the band everywhere;
    the propeller strikes at every station ahead of `clear_from`. Refining towards the target creeps on from 0.35 by
    half a thousandth a run. Returns the design and the stations tried, in order."""
    tried: list[float] = []

    def pack(_s: object, _b: object, _a: object, layout: SimpleNamespace, *_r: object) -> SimpleNamespace:
        tried.append(layout.wing_station)
        margin = BAND.target + (2e-4 if layout.wing_station < 0.36 else -0.02)
        packing = _packing(margin, has_kit=True)
        strikes = int(layout.wing_station < clear_from)
        return SimpleNamespace(**{**vars(packing), "interference_count": strikes,
                                  "is_balanced": packing.is_balanced and not strikes})
    _run(monkeypatch, SHELL_GROUP, set())  # sets the other stubs
    monkeypatch.setattr(build, "pack_layout", pack)
    sizing = SimpleNamespace(dod_group=SHELL_GROUP, fuselage_diameter_m=0.1, kit_pod_anchor_m=None)
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))
    design = build.balance_design(
        sizing, bom, lambda _: build.OmlAnalysis(None, Path("oml.vsp3"), Path("oml.step")),  # type: ignore[arg-type]
        wing_station=FIRST_STATION)
    return design, tried


def test_a_strike_in_the_band_does_not_eat_the_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    """At 0.35 the margin is in the band and the propeller strikes: a better margin cures nothing, so the search goes on
    to the scan's other stations and finds the clear one."""
    design, tried = _strike_search(monkeypatch, clear_from=0.44)
    assert design.packing.is_balanced and design.layout.wing_station == 0.45
    assert set(tried) <= {FIRST_STATION, *build.SCAN_STATIONS}


def test_a_strike_everywhere_still_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    design, tried = _strike_search(monkeypatch, clear_from=9.0)
    assert not design.packing.is_balanced and len(tried) <= build.MAX_BALANCE_ITERATIONS
    assert set(build.SCAN_STATIONS) - {0.10, 0.15} <= set(tried)
