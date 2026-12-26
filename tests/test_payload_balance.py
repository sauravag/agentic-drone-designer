"""Balancing a design with an internal payload.

- Task 11b: the G1 V-tail pusher no longer balanced in the full CAD run. With its 1 kg internal payload (then the
  LiDAR class) inside the pod rather than in the chin, g1_vtail's margin first reached the 0.08-0.14 band near wing
  station 0.59; the balance scan stopped at 0.55, so no evaluated pair straddled the target and the search ended
  unbalanced at 0.500 (SM 0.066). The scan now reaches 0.60 and 0.65, inside WING_STATION_BOUNDS, with the
  evaluation budget grown by the same two stations.
- Task 11c: the payload-station screen booked sizing's wiring estimate at the avionics bay. On a pusher whose bay
  sits forward, the routed power run goes aft to the boom-end motor, so the screened margin was about 0.1 above the
  packed one and the screen took stations whose packed margin was far from the band. It now solves the sliders as
  the packing does and books the routed runs.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import build, cad_packer  # noqa: E402
from src.tools.aero_cad.layout import WING_STATION_BOUNDS  # noqa: E402
from src.tools.fabrication.kit_pod import KitPod  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import G2_VTAIL_PUSHER_VTOL  # noqa: E402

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

    monkeypatch.setattr(build, "kit_pod", lambda *_, **__: KitPod(PodShape.round_pod(0.1, 1.0)))
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing", layout)
    monkeypatch.setattr(build, "pack_layout", packing)
    # the stub layout has no propeller station, and where the BOM's propeller goes is not what this tests (Task 13a)
    monkeypatch.setattr(build, "with_bom_propeller", lambda layout, _bom: layout)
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


# ------------------------------------------------------------------------------- station screen ---
# g1_vtail with an internal payload: the screen read the bay's wiring wrongly at 0.55. Task 13g: on g2_vtail (its
# 3 kg Custom payload inside), the station whose packed margin is in the band (probe 2026-12-26: 0.1374)
PUSHER_STATION: float = 0.45
SCREEN_TOLERANCE: float = 0.02  # a third of the 0.08-0.14 band: the screen must rank stations well inside it


def test_the_payload_station_screen_books_the_routed_wiring(catalog: Path, tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """The margin screened at the payload station the packing takes equals the packed margin (before the fix:
    0.215 screened against 0.126 packed), on a pusher whose avionics bay sits forward of the payload. Task 13g: on
    the vertical V-tail pusher (the wheeled g1_vtail is retired); it is past the kit's groups, so no kit is asked for
    (no surviving pusher with a payload inside builds one)."""
    sizing: SizingOutput = size_aircraft(G2_VTAIL_PUSHER_VTOL)
    bom: SelectedBOM = select_bom(catalog, component_needs(sizing, G2_VTAIL_PUSHER_VTOL))
    layout = build._Search(sizing, bom, analyse=None)._layout(PUSHER_STATION)  # type: ignore[arg-type]
    screened: dict[float, float] = {}
    screen = cad_packer._screened_margin

    def record(design: tuple, fixed: list, airframe: object, settings: object, band: object) -> float:
        margin = screen(design, fixed, airframe, settings, band)
        screened[next(c for c in fixed if c.name == "payload").center_m[0]] = margin
        return margin

    monkeypatch.setattr(cad_packer, "_screened_margin", record)
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    payload = next(c for c in result.components if c.name == "payload")
    assert payload.is_internal
    assert screened[payload.center_m[0]] == pytest.approx(result.static_margin, abs=SCREEN_TOLERANCE)
