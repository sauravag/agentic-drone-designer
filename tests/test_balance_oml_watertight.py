"""Task 18 (coordinator ruling): a wing station whose OpenVSP OML exports non-watertight (OpenVSP's "STEP cutout lies in
no face" trim failure: no solid in the trimmed STEP) is an infeasible station, like one with no packing slot. The
balance search books it and moves on; only when every station fails does the build fail, naming the cause. Found on
the hand-launched g1 at pod 182.1 mm, station 0.250 (task18-logs/oml-station-probe.log)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools.aero_cad import build, cad_packer  # noqa: E402
from src.tools.aero_cad.cad_packer import CADPackingError, OmlNotWatertightError  # noqa: E402
from tests.test_balance_kit_search import BAND, FIRST_STATION, KIT_GROUP, _packing  # noqa: E402


def _balance(monkeypatch: pytest.MonkeyPatch, leaky: set[float] | None) -> build.BalancedDesign:
    """Balance a fake design whose OML is not watertight at the `leaky` stations (None: at every station)."""
    def pack(_s: object, _b: object, _a: object, layout: SimpleNamespace, *_r: object) -> SimpleNamespace:
        if leaky is None or layout.wing_station in leaky:
            raise OmlNotWatertightError(f"OML STEP at station {layout.wing_station} has no solid")
        return _packing(BAND.target, has_kit=True)

    monkeypatch.setattr(build, "kit_fuselage_diameter_m", lambda *_, **__: 0.1)
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: 1.0)
    monkeypatch.setattr(build, "layout_from_sizing",
                        lambda _s, station, *_a, **_k: SimpleNamespace(wing_station=round(station, 6)))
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
    with pytest.raises(CADPackingError, match="no wing station produced a packable layout.*not watertight"):
        _balance(monkeypatch, None)


def test_the_watertight_cause_is_named_once(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(CADPackingError) as failure:
        _balance(monkeypatch, None)
    assert str(failure.value).count("has no solid") == 1


def test_two_separate_oml_solids_load_as_one_shape(tmp_path: Path) -> None:
    """A wing that stands clear of the pod leaves two solids: the shape loaded holds both."""
    step = tmp_path / "oml.step"
    pod = bd.Box(0.68, 0.117, 0.097)
    wing = bd.Pos(0.0, 0.0, 0.5 * (0.097 + 0.020) + 0.010) * bd.Box(0.19, 1.9, 0.020)  # 10 mm above the pod
    bd.export_step(bd.Compound([*pod.solids(), *wing.solids()]), str(step), unit=bd.Unit.M)
    loaded = cad_packer._load_oml(step)
    assert len(loaded.solids()) == 2
    assert loaded.volume == pytest.approx(pod.volume + wing.volume, rel=1e-9)
    assert loaded.area == pytest.approx(pod.area + wing.area, rel=1e-9)


def test_a_step_without_a_solid_raises_the_watertight_error(tmp_path: Path) -> None:
    step = tmp_path / "oml.step"
    bd.export_step(bd.Face.make_rect(1.0, 1.0), str(step))  # a surface, no solid: what a failed trim leaves
    with pytest.raises(OmlNotWatertightError, match="not watertight"):
        cad_packer._load_oml(step)
