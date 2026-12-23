"""Task 18 (coordinator ruling): a wing station whose OpenVSP OML exports non-watertight (OpenVSP's "STEP cutout lies in
no face" trim failure: no solid in the trimmed STEP) is an infeasible station, like one with no packing slot. The
balance search books it and moves on; only when every station fails does the build fail, naming the cause. Found on
the hand-launched g1 at pod 182.1 mm, station 0.250 (task18-logs/oml-station-probe.log)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools.aero_cad import build, cad_packer, oml_whole  # noqa: E402
from src.tools.aero_cad.cad_packer import CADPackingError, OmlNotWatertightError  # noqa: E402
from tests.test_balance_kit_search import BAND, FIRST_STATION, KIT_GROUP, _layout, _packing  # noqa: E402


def _balance(monkeypatch: pytest.MonkeyPatch, leaky: set[float] | None) -> build.BalancedDesign:
    """Balance a fake design whose OML is not watertight at the `leaky` stations (None: at every station)."""
    def pack(_s: object, _b: object, _a: object, layout: SimpleNamespace, *_r: object) -> SimpleNamespace:
        if leaky is None or layout.wing_station in leaky:
            raise OmlNotWatertightError(f"OML STEP at station {layout.wing_station} has no solid")
        return _packing(BAND.target, has_kit=True)

    monkeypatch.setattr(build, "kit_fuselage_diameter_m", lambda *_, **__: 0.1)
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing", lambda _s, station, *_a, **_k: _layout(station))
    monkeypatch.setattr(build, "pack_layout", pack)
    sizing = SimpleNamespace(dod_group=KIT_GROUP, fuselage_diameter_m=0.1, kit_pod_anchor_m=None)
    bom = SimpleNamespace(cruise_propeller=SimpleNamespace(diameter_m=0.3))

    def analyse(_layout: SimpleNamespace) -> build.OmlAnalysis:
        return build.OmlAnalysis(None, Path("oml.vsp3"), Path("oml.step"))  # type: ignore[arg-type]
    return build.balance_design(sizing, bom, analyse, wing_station=FIRST_STATION)  # type: ignore[arg-type]


def test_a_station_whose_oml_is_not_watertight_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    design = _balance(monkeypatch, {FIRST_STATION})
    assert design.layout.wing_station != FIRST_STATION and design.packing.is_balanced
    assert design.total_iterations >= 2  # the leaky station was evaluated, then the next one


def test_every_station_leaking_fails_the_build_naming_the_cause(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(CADPackingError, match="no wing station produced a packable layout.*not watertight") as error:
        _balance(monkeypatch, None)
    assert str(error.value).count("has no solid") == 1  # the cause is told once


def test_a_step_without_a_solid_raises_the_watertight_error(tmp_path: Path) -> None:
    step = tmp_path / "oml.step"
    bd.export_step(bd.Face.make_rect(1.0, 1.0), str(step))  # a surface, no solid: what a failed trim leaves
    with pytest.raises(OmlNotWatertightError, match="not watertight"):
        cad_packer._load_oml(step)


NO_BOOMS = SimpleNamespace(tail_booms=(), vtol_booms=())
SPLINTER_M: float = 1e-3  # OpenVSP 3.56 left a 1 mm, zero-volume splinter as the only solid of a hand-launched g1


def test_a_step_holding_only_part_of_the_aircraft_raises_the_watertight_error(tmp_path: Path) -> None:
    step = tmp_path / "oml.step"
    bd.export_step(bd.Box(SPLINTER_M, SPLINTER_M, SPLINTER_M), str(step), unit=bd.Unit.M)
    with pytest.raises(OmlNotWatertightError, match="holds a solid with .* of the aircraft's"):
        oml_whole.check_oml_whole(step, 3.27, NO_BOOMS)


def test_a_solid_with_invalid_faces_raises_the_watertight_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = SimpleNamespace(area=0.88, is_valid=False)  # OpenVSP wrote such solids beside V-tail roots and lift booms
    monkeypatch.setattr(oml_whole, "_load_oml", lambda _step: bad)
    with pytest.raises(OmlNotWatertightError, match="invalid faces"):
        oml_whole.check_oml_whole(tmp_path / "oml.step", 0.88, NO_BOOMS)


def test_a_step_holding_the_whole_aircraft_passes(tmp_path: Path) -> None:
    step = tmp_path / "oml.step"
    bd.export_step(bd.Box(1.0, 0.2, 0.2), str(step), unit=bd.Unit.M)
    oml_whole.check_oml_whole(step, 0.878, NO_BOOMS)  # OpenVSP's mesh reads a fraction of a per cent low


# ------------------------------------------------- a missing solid is retried beside, and never silent (boom fix) ---
def _near(station: float) -> set[float]:
    """`station` and the retry station beside it: neither gives a solid."""
    return {station, round(station + build.RETRY_STATION_STEP, build.STATION_DECIMALS)}


def test_the_loaders_missing_solid_is_retried_beside_the_station(monkeypatch: pytest.MonkeyPatch) -> None:
    """The packer's STEP loader is what finds the missing solid in a real run; `_build` used to swallow its error, so
    the retry never ran."""
    design = _balance(monkeypatch, {FIRST_STATION})
    assert design.layout.wing_station == pytest.approx(FIRST_STATION + build.RETRY_STATION_STEP)
    assert design.stations_without_oml == ()  # the station beside it answered for it


def test_a_station_no_solid_was_found_for_is_reported_and_logged(monkeypatch: pytest.MonkeyPatch,
                                                                 caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger=build.__name__):
        design = _balance(monkeypatch, _near(FIRST_STATION))
    assert design.stations_without_oml == (FIRST_STATION,)
    assert any("no solid" in r.getMessage() and "0.300" in r.getMessage() for r in caplog.records)
