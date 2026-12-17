"""Balancing a design with an internal payload (Task 11b: the G1 V-tail pusher no longer balanced in the full CAD
run). With the LiDAR inside the pod rather than in the chin, g1_vtail's margin first reaches the 0.08-0.14 band near
wing station 0.59; the balance scan stopped at 0.55, so no evaluated pair straddled the target and the search ended
unbalanced at 0.500 (SM 0.066). The scan now reaches 0.60 and 0.65, inside WING_STATION_BOUNDS, with the evaluation
budget grown by the same two stations.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad import build  # noqa: E402
from src.tools.aero_cad.layout import WING_STATION_BOUNDS  # noqa: E402

BAND = SimpleNamespace(minimum=0.08, maximum=0.14, target=0.11)
AFT_BALANCE_STATION: float = 0.59  # where the stub's margin meets the band's target: aft of every pre-11b station
MARGIN_SLOPE: float = 4.0  # stub margin per unit wing station (g1_vtail in Docker: about 3.8 between 0.58 and 0.60)


def _stub_search(monkeypatch: pytest.MonkeyPatch, margin: Callable[[float], float]) -> build.BalancedDesign:
    """Balance a stub design (1 m pod, packings at `margin(station)`, one packing configuration, a kit everywhere)."""
    def layout(_sizing: object, station: float, *_a: object, **_k: object) -> SimpleNamespace:
        wing = SimpleNamespace(x_le_root_m=station, root_chord_m=0.2)
        return SimpleNamespace(wing_station=round(station, 6), wing=wing, fuselage_length_m=1.0)

    def packing(_s: object, _b: object, _a: object, lay: SimpleNamespace, *_r: object) -> SimpleNamespace:
        sm = margin(lay.wing_station)
        return SimpleNamespace(static_margin=sm, band=BAND, interference_count=0, kit=object(), components=(),
                               is_balanced=BAND.minimum <= sm <= BAND.maximum, clearance=SimpleNamespace(strikes=False))

    monkeypatch.setattr(build, "kit_fuselage_diameter_m", lambda *_, **__: 0.1)
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing", layout)
    monkeypatch.setattr(build, "pack_layout", packing)
    sizing = SimpleNamespace(dod_group=1, fuselage_diameter_m=0.1, kit_pod_anchor_m=None)
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))

    def analyse(_layout: SimpleNamespace) -> build.OmlAnalysis:
        return build.OmlAnalysis(None, Path("oml.vsp3"), Path("oml.step"))  # type: ignore[arg-type]

    return build.balance_design(sizing, bom, analyse)  # type: ignore[arg-type]


def test_the_scan_reaches_a_balance_aft_of_the_old_last_station(monkeypatch: pytest.MonkeyPatch) -> None:
    design = _stub_search(monkeypatch, lambda station: BAND.target + MARGIN_SLOPE * (station - AFT_BALANCE_STATION))
    assert design.packing.is_balanced
    assert design.layout.wing_station == pytest.approx(AFT_BALANCE_STATION, abs=0.01)
    assert design.total_iterations <= build.MAX_BALANCE_ITERATIONS


def test_scan_stations_stay_inside_the_wing_station_bounds() -> None:
    lo, hi = WING_STATION_BOUNDS
    assert all(lo <= s <= hi for s in build.SCAN_STATIONS)
    assert max(build.SCAN_STATIONS) > AFT_BALANCE_STATION


def test_the_budget_keeps_three_refining_evaluations_after_a_full_scan() -> None:
    assert build.MAX_BALANCE_ITERATIONS == 1 + len(build.SCAN_STATIONS) + 3
