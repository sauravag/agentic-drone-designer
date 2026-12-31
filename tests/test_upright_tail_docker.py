"""OpenVSP's own geometry of a flat pod's tail, read back and held against the layout (Task 11d). It needs OpenVSP
(Docker)."""

import math
from pathlib import Path

import pytest

vsp = pytest.importorskip("openvsp")

from src.tools.aero_cad import openvsp_builder as ob  # noqa: E402
from src.tools.aero_cad.oml import load_oml  # noqa: E402
from src.tools.fabrication.tail_parts import tail_panels  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, contents_design, flat_design, flat_layout  # noqa: E402
from tests.test_nose_mount import CASES, PODS, STATIONS  # noqa: E402

SPANWISE, AROUND = 41, 121


def _edges(name: str, along: tuple[float, float]) -> dict[float, tuple[float, float]]:
    """{station out along the panel: (foremost x, rearmost x)} of a component's first surface."""
    gid = next(g for g in vsp.FindGeoms() if vsp.GetGeomName(g) == name)
    found: dict[float, tuple[float, float]] = {}
    for i in range(SPANWISE):
        points = [vsp.CompPnt01(gid, 0, i / (SPANWISE - 1), j / (AROUND - 1)) for j in range(AROUND)]
        out = [p.y() * along[0] + p.z() * along[1] for p in points]
        if max(out) - min(out) > 1e-3:  # a cap, or a station that turns with the dihedral
            continue
        xs = [p.x() for p in points]
        if max(xs) - min(xs) > 0.05:
            found[round(sum(out) / len(out), 4)] = (min(xs), max(xs))
    return found


@pytest.mark.parametrize("case", CASES)
def test_openvsp_draws_the_tail_the_layout_has(case: str, tmp_path: Path) -> None:
    sizing, bom = contents_design(case)
    design = flat_design(sizing, bom, PODS[case], STATIONS[case])
    layout = flat_layout(design, bom, STATIONS[case])
    ob.build_model(layout, tmp_path)
    for tail in layout.tail_surfaces:
        plan, g = tail.planform, math.radians(tail.dihedral_deg)
        read = _edges(ob.VSP_TAIL_NAMES.get(tail.name, tail.name), (math.cos(g), math.sin(g)))
        stations = sorted(read)
        assert len(stations) >= 2 and stations[0] < 0.01 and stations[-1] > 0.98 * plan.semi_span_m, stations
        for s, (front, back) in read.items():
            assert front == pytest.approx(plan.x_le_at(s), abs=2e-4), (tail.name, s)
            assert back == pytest.approx(plan.x_le_at(s) + plan.chord_at(s), abs=2e-4), (tail.name, s)
        if tail.name != "htail":
            assert max(b for _, b in read.values()) - min(b for _, b in read.values()) < 1e-4
            assert read[stations[-1]][0] - read[stations[0]][0] > 0.07
    assert len(tail_panels(layout.tail_surfaces[-1])) in (1, 2)


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("aside", (-0.01, 0.0, 0.01))
def test_openvsp_keeps_the_tail_when_it_trims_the_hull(case: str, aside: float, tmp_path: Path) -> None:
    """A boom that ended in the plane of the upright edge lost g1 its fin and its horizontal tail at every station."""
    sizing, bom = contents_design(case)
    at = STATIONS[case] + aside
    design = flat_design(sizing, bom, PODS[case], at)
    layout = flat_layout(design, bom, at)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    ob.ensure_whole_oml(model, layout, step)
    assert len(load_oml(step).solids()) == 1


@pytest.mark.parametrize("station", (0.20, 0.30, 0.38, 0.44))
def test_a_fin_thicker_than_its_boom_trims_too(station: float, tmp_path: Path) -> None:
    """g1_hand: the straight fin trimmed, the upright one did not at any of these but the first."""
    sizing, bom = contents_design("g1_hand")
    design = flat_design(sizing, bom, FLAT_CASES["g1_hand"].pod, station)
    layout = flat_layout(design, bom, station)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    assert ob.ensure_whole_oml(model, layout, step) == ""
    assert len(load_oml(step).solids()) == 1


def test_both_trims_that_failed_are_logged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           caplog: pytest.LogCaptureFixture) -> None:
    """The first says what is wrong with the hull, the second only what the cure left of it."""
    said = iter(("the first trim's hole", "the sunk fin's hole", ""))

    def check(*_: object) -> None:
        text = next(said)
        if text:
            raise ob.OmlNotWatertightError(text)
    monkeypatch.setattr(ob, "check_oml_whole", check)
    monkeypatch.setattr(ob, "oml_skin_m2", lambda: 1.0)
    monkeypatch.setattr(ob, "_trim_with_fin_sunk", lambda *_: True)
    monkeypatch.setattr(ob, "_boom_fallbacks", lambda *_: [("tail boom", (), ())])
    monkeypatch.setattr(ob, "_trim_without", lambda *_: None)
    monkeypatch.setattr(ob, "fuse_booms", lambda *_: None)
    with caplog.at_level("INFO", logger=ob.logger.name):
        assert ob.ensure_whole_oml(object(), object(), tmp_path) == "tail boom"
    assert "the first trim's hole" in caplog.text and "the sunk fin's hole" in caplog.text
