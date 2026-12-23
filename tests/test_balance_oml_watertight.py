"""Task 18 (coordinator ruling): a wing station whose OpenVSP OML exports non-watertight (OpenVSP's "STEP cutout lies in
no face" trim failure: no solid in the trimmed STEP) is an infeasible station, like one with no packing slot. The
balance search books it and moves on; only when every station fails does the build fail, naming the cause. Found on
the hand-launched g1 at pod 182.1 mm, station 0.250 (task18-logs/oml-station-probe.log)."""

import dataclasses
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Sequence

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.tools.aero_cad import build  # noqa: E402
from src.tools.aero_cad.cad_packer import CADPackingError, OmlNotWatertightError  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.aero_cad.oml import _tail_probe, load_aircraft_oml, load_oml  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_oml, boom_rods, tail_slabs  # noqa: E402
from tests.reference_designs import saved_kit_design  # noqa: E402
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
    loaded = load_oml(step)
    assert len(loaded.solids()) == 2
    assert loaded.volume == pytest.approx(pod.volume + wing.volume, rel=1e-9)
    assert loaded.area == pytest.approx(pod.area + wing.area, rel=1e-9)


def test_a_step_without_a_solid_raises_the_watertight_error(tmp_path: Path) -> None:
    step = tmp_path / "oml.step"
    bd.export_step(bd.Face.make_rect(1.0, 1.0), str(step))  # a surface, no solid: what a failed trim leaves
    with pytest.raises(OmlNotWatertightError, match="not watertight"):
        load_oml(step)


def _written(path: Path, solids: Sequence[bd.Shape]) -> Path:
    bd.export_step(bd.Compound([s for shape in solids for s in shape.solids()]), str(path), unit=bd.Unit.M)
    return path


def _g1_layout() -> AircraftLayout:
    return layout_from_sizing(saved_kit_design("g1")[1])


def _halves(layout: AircraftLayout) -> dict[str, bd.Shape]:
    """A pod, each wing half as a slab outboard of it, the tail panels and the tail boom."""
    wing, half_width = layout.wing, layout.pod.width_m / 2
    pod = bd.Pos(layout.pod.length_m / 2, 0.0, 0.0) * bd.Box(layout.pod.length_m, 2 * half_width, 2 * half_width)
    span = wing.semi_span_m - half_width
    slabs = {name: bd.Pos(wing.x_le_root_m + wing.root_chord_m / 2, side * (half_width + span / 2), wing.z_root_m)
             * bd.Box(wing.root_chord_m, span, 0.1 * wing.root_chord_m)
             for name, side in (("right wing", 1.0), ("left wing", -1.0))}
    return {"pod": pod, **slabs, **tail_slabs(layout), **boom_rods(layout)}


@pytest.mark.parametrize("lost", [("pod",), ("right wing",), ("left wing",), ("right wing", "left wing"), ("vtail",),
                                  ("right htail",), ("left htail",), ("right htail", "left htail"), ("tail boom",)])
def test_an_oml_without_the_pod_or_the_wing_is_refused_by_name(tmp_path: Path, lost: tuple[str, ...]) -> None:
    layout = _g1_layout()
    step = _written(tmp_path / "oml.step", [s for name, s in _halves(layout).items() if name not in lost])
    with pytest.raises(OmlNotWatertightError, match=f"lacks the {', the '.join(lost)}: "):
        load_aircraft_oml(step, layout)


@pytest.mark.parametrize("lost", ["right vtail pair", "left vtail pair", "tail boom"])
def test_an_oml_without_a_v_tail_panel_or_its_boom_is_refused(tmp_path: Path, lost: str) -> None:
    layout = layout_from_sizing(saved_kit_design("g2_vtail")[1], 0.30, propeller_diameter_m=0.5)
    step = _written(tmp_path / "oml.step", [s for name, s in _halves(layout).items() if name != lost])
    with pytest.raises(OmlNotWatertightError, match=f"lacks the {lost}: "):
        load_aircraft_oml(step, layout)


CLEAR_OF_THE_POD: float = 0.75  # of its width: past the square pod's corner, so a tail over the pod touches nothing


def _whole_bodies(layout: AircraftLayout) -> tuple[list[bd.Shape], float]:
    """The pod, both wing halves, every tail panel from clear of the pod to its tip and the boom, and the volume they
    fill by hand: nothing overlaps but the boom's root in the pod."""
    pod, wing, boom = layout.pod, layout.wing, layout.tail_boom
    bodies, root = _halves(layout), CLEAR_OF_THE_POD * layout.pod.width_m
    tails: list[bd.Shape] = []
    volume = pod.length_m * pod.width_m**2 + 2 * 0.1 * wing.root_chord_m**2 * (wing.semi_span_m - pod.width_m / 2)
    if boom is not None:
        volume += math.pi * boom.diameter_m**2 / 4 * (boom.x_end_m - pod.length_m)
    for surface in layout.tail_surfaces:
        plan = surface.planform
        size = (plan.root_chord_m, plan.semi_span_m - root, 0.1 * plan.root_chord_m)
        slab = bd.Pos(plan.x_le_root_m + size[0] / 2, root + size[1] / 2, 0.0) * bd.Box(*size)
        right = bd.Pos(0.0, 0.0, plan.z_root_m) * bd.Rot(surface.dihedral_deg, 0.0, 0.0) * slab
        panels = [right, right.mirror(bd.Plane.XZ)] if plan.is_symmetric else [right]
        tails += panels
        volume += len(panels) * math.prod(size)
    kept = [bodies[name] for name in ("pod", "right wing", "left wing", "tail boom") if name in bodies]
    return [*kept, *tails], volume


@pytest.mark.parametrize("station", [0.15, 0.30, 0.65])
@pytest.mark.parametrize("case", ["g1", "g1_hand", "g2", "g2_vtail"])
def test_an_oml_with_every_whole_body_is_accepted_and_keeps_its_volume(tmp_path: Path, case: str,
                                                                       station: float) -> None:
    """Bodies made from the layout alone, not placed where the loader looks."""
    layout = layout_from_sizing(saved_kit_design(case)[1], station, propeller_diameter_m=0.5)
    bodies, volume = _whole_bodies(layout)
    oml = load_aircraft_oml(_written(tmp_path / "oml.step", bodies), layout)
    assert oml.is_valid
    assert oml.volume == pytest.approx(volume, rel=1e-6)


def test_a_tail_probe_stands_square_to_its_panel() -> None:
    """Across a fin the bar lies along y; across a V-tail panel it leans in by the dihedral, the other way each side."""
    fin = next(s for s in _g1_layout().tail_surfaces if s.is_vertical)
    size = _tail_probe(fin, 1.0).bounding_box().size
    assert size.Y == pytest.approx(0.2 * fin.planform.chord_at(fin.planform.semi_span_m / 2)) and size.Z < 0.003
    pair, = layout_from_sizing(saved_kit_design("g2_vtail")[1], 0.30, propeller_diameter_m=0.5).tail_surfaces
    for side in (1.0, -1.0):
        probe = _tail_probe(pair, side)
        lean = max(probe.edges(), key=lambda e: e.length)
        along = (lean @ 1 - lean @ 0) * math.copysign(1.0, (lean @ 1 - lean @ 0).Z)
        assert math.degrees(math.atan2(-side * along.Y, along.Z)) == pytest.approx(pair.dihedral_deg, abs=1e-6)


def test_a_boom_that_hardly_leaves_the_pod_is_not_looked_for(tmp_path: Path) -> None:
    """OpenVSP's boom ends in a point, too thin there to find."""
    layout = layout_from_sizing(saved_kit_design("g1")[1], 0.40)
    boom = dataclasses.replace(layout.tail_boom, length_m=1.05 * (layout.pod.length_m - layout.tail_boom.x_start_m))
    layout = dataclasses.replace(layout, tail_booms=(boom,))
    step = _written(tmp_path / "oml.step", [s for name, s in _halves(layout).items() if name != "tail boom"])
    assert load_aircraft_oml(step, layout).is_valid


def _box(x_m: float, side_m: float = 0.1) -> bd.Shape:
    return bd.Pos(x_m, 0.0, 0.0) * bd.Box(side_m, side_m, side_m)


def test_only_solids_that_hang_together_are_fused(tmp_path: Path) -> None:
    """Three boxes in a chain (the last two are met before the link between them) and one apart."""
    step = _written(tmp_path / "oml.step", [_box(0.0), _box(0.16), _box(0.5), _box(0.08)])
    solids = sorted(load_oml(step).solids(), key=lambda s: s.center().X)
    assert [s.volume for s in solids] == pytest.approx([0.26 * 0.01, 0.001], rel=1e-9)


def test_solids_that_all_overlap_are_fused_in_one_go(tmp_path: Path) -> None:
    step = _written(tmp_path / "oml.step", [_box(0.0), _box(0.16), _box(0.08)])
    solids = bd.import_step(str(step)).scale(1e-3).solids()
    expected, loaded = solids[0].fuse(*solids[1:]).clean(), load_oml(step)
    assert type(loaded) is type(expected) and (loaded.volume, loaded.area) == (expected.volume, expected.area)


def test_the_synthetic_oml_has_the_pods_own_section(tmp_path: Path) -> None:
    """The packing tests' stand-in OML: a flat pod is a rounded rectangle, not the circle of the same area."""
    pod = PodShape.flat(0.116, 0.097, 0.682)
    layout = dataclasses.replace(_g1_layout(), pod=pod)
    oml = load_oml(_synthetic_oml(layout, tmp_path / "o.step"))
    cut = bd.Compound(oml.intersect(bd.Plane((0.05, 0.0, 0.0), z_dir=(1, 0, 0))).faces())
    size, corner = cut.bounding_box().size, 0.125 * 0.097
    assert (size.Y, size.Z) == (pytest.approx(0.116, abs=1e-9), pytest.approx(0.097, abs=1e-9))
    assert cut.faces()[0].area == pytest.approx(0.116 * 0.097 - (4.0 - math.pi) * corner**2, rel=1e-9)
