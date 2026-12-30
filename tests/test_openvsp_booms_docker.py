"""OpenVSP builds every tail and lift boom as the constant-diameter tube the layout gives and sizing books, and the
aircraft with those booms trims into one solid at every wing station the balance search tries (Docker only)."""
import json
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Final, Iterator, Optional

import numpy as np
import pytest

pytest.importorskip("openvsp")

from src.schemas.state import TailSurface  # noqa: E402
from src.tools.aero_cad import openvsp_builder as ob  # noqa: E402
from src.tools.aero_cad.build import SCAN_STATIONS  # noqa: E402
from src.tools.aero_cad.cad_packer import OmlNotWatertightError  # noqa: E402
from src.tools.aero_cad.components import boom_obstacles, overlap_volume_m3  # noqa: E402
from src.tools.aero_cad.layout import (DEFAULT_WING_STATION, AircraftLayout, Boom, layout_from_sizing,  # noqa: E402
                                       tail_trailing_edge_m)
from src.tools.aero_cad.oml import load_oml  # noqa: E402
from src.tools.aero_cad.oml_whole import check_oml_whole  # noqa: E402
from src.tools.sizing.layouts import PusherBoomClearanceError  # noqa: E402
from src.tools.sizing.mission_solver import size_aircraft  # noqa: E402
from src.tools.sizing.pod_record import record_of  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _fitted_layout  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

BUILT_TOLERANCE_M: Final[float] = 1e-4  # OpenVSP measures its bounding box on the drawn surface
STATIONS_ALONG_BOOM: Final[tuple[float, ...]] = (0.02, 0.10, 0.25, 0.50, 0.75, 0.90, 0.98)  # fractions of the length
MESH_SKIN_TOLERANCE: Final[float] = 0.01  # CompGeom measures a 16-sided mesh: 0.64 % less skin than the round tube

# The layout the full design loop ended on for each of the seven references, and g1_hand's first (2026-12-23, Docker,
# master c122790), as the fields `layout_from_sizing` reads. The booms are thinnest against their tails here: g1_hand's
# final layout is where a tube left OpenVSP without a solid, so it is tried at every station the search tries and the
# others are sampled.
LOOP_LAYOUTS: Final[dict[str, dict]] = json.loads(
    (Path(__file__).parent / "data" / "oml" / "loop_layouts.json").read_text())
SEARCH_STATIONS: Final[tuple[float, ...]] = tuple(sorted({DEFAULT_WING_STATION, *SCAN_STATIONS}))
SAMPLED_STATIONS: Final[tuple[float, ...]] = (0.20, 0.35, 0.50)


def _booms(layout: AircraftLayout) -> dict[str, Boom]:
    """The layout's booms by the names the builder gives them."""
    return {**{"TailBoom" if i == 0 else f"TailBoom{i}": b for i, b in enumerate(layout.tail_booms)},
            **{f"VtolBoom{i}": b for i, b in enumerate(layout.vtol_booms)}}


def _loop_layout(entry: dict, station: float, pod: Optional[PodShape] = None) -> AircraftLayout:
    """The recorded design at `station`, on `pod` instead of its own round one when given."""
    pod = pod or PodShape.round_pod(entry["pod_diameter_m"], entry["pod_length_m"])
    # wing_joint and propulsion_match: the layout reads the joint the pod was sized for and the matched motor's length;
    # these recorded round-pod designs have neither (the motor mount then takes its length fraction)
    sizing = SimpleNamespace(**{**entry["sizing"], "pod": record_of(pod), "tail_boom_tube_m": None, "wing_joint": None,
                                "propulsion_match": None,
                                "tail_surfaces": tuple(TailSurface(**t) for t in entry["sizing"]["tail_surfaces"])})
    return layout_from_sizing(sizing, station,  # type: ignore[arg-type]
                              propeller_diameter_m=entry["propeller_diameter_m"])


@pytest.fixture(params=[name for name in LOOP_LAYOUTS if name.endswith("_final")])
def built(request: pytest.FixtureRequest, tmp_path: Path) -> dict[str, tuple[str, Boom]]:
    """Each boom of a reference's final layout, built: {name: (OpenVSP geom ID, the layout's boom)}."""
    layout = _loop_layout(LOOP_LAYOUTS[request.param], DEFAULT_WING_STATION)
    ob.build_model(layout, tmp_path)
    booms = _booms(layout)
    assert booms, f"{request.param} has no boom to check"
    return {name: (ob.vsp.FindGeomsWithName(name)[0], boom) for name, boom in booms.items()}


def test_booms_are_built_at_the_layouts_size_and_place(built: dict[str, tuple[str, Boom]]) -> None:
    for name, (geom, boom) in built.items():
        low, high = ob.vsp.GetGeomBBoxMin(geom, 0, True), ob.vsp.GetGeomBBoxMax(geom, 0, True)
        radius = boom.diameter_m / 2
        asked = (boom.x_start_m, boom.y_m - radius, boom.z_m - radius, boom.x_end_m, boom.y_m + radius, boom.z_m + radius)
        assert (low.x(), low.y(), low.z(), high.x(), high.y(), high.z()) == pytest.approx(
            asked, abs=BUILT_TOLERANCE_M), name


def _rings(geom: str, boom: Boom) -> Iterator[tuple[float, np.ndarray]]:
    """(station as a fraction of the length, radii around the boom's axis) of the built surface's cross-sections."""
    for u in np.linspace(0.0, 1.0, 201):
        ring = [ob.vsp.CompPnt01(geom, 0, float(u), float(w)) for w in np.linspace(0.0, 1.0, 17)]
        x = float(np.mean([p.x() for p in ring]))
        yield (x - boom.x_start_m) / boom.length_m, np.array([math.hypot(p.y() - boom.y_m, p.z() - boom.z_m)
                                                              for p in ring])


def test_booms_keep_their_diameter_from_end_to_end(built: dict[str, tuple[str, Boom]]) -> None:
    for name, (geom, boom) in built.items():
        rings = list(_rings(geom, boom))
        for station in STATIONS_ALONG_BOOM:
            _, radii = min(rings, key=lambda ring: abs(ring[0] - station))
            assert 2.0 * radii == pytest.approx(boom.diameter_m, abs=BUILT_TOLERANCE_M), f"{name} at {station}"


def test_booms_have_the_skin_sizing_books(built: dict[str, tuple[str, Boom]]) -> None:
    """Sizing's boom drag and tube mass use the open tube's pi d L (`aero_model.boom_drag_area_ratio`); the built body
    adds its two flat ends."""
    ob.vsp.SetAnalysisInputDefaults("CompGeom")
    for key, value in (("Set", ob.OML_SET), ("WriteCSVFlag", 0), ("WriteTXTFlag", 0)):
        ob.vsp.SetIntAnalysisInput("CompGeom", key, [value])
    result = ob.vsp.ExecAnalysis("CompGeom")
    skin = dict(zip(ob.vsp.GetStringResults(result, "Comp_Name"), ob.vsp.GetDoubleResults(result, "Theo_Area")))
    for name, (_, boom) in built.items():
        tube = math.pi * boom.diameter_m * boom.length_m
        ends = 2 * math.pi * boom.diameter_m ** 2 / 4
        built_skin = sum(area for label, area in skin.items() if label.startswith(name))
        assert built_skin == pytest.approx(tube + ends, rel=MESH_SKIN_TOLERANCE), name


@pytest.mark.parametrize("name", LOOP_LAYOUTS)
def test_the_design_loops_layouts_give_a_whole_solid(name: str, tmp_path: Path) -> None:
    failed: dict[float, str] = {}
    for station in SEARCH_STATIONS if name.startswith("g1_hand") else SAMPLED_STATIONS:
        try:
            layout = _loop_layout(LOOP_LAYOUTS[name], station)
        except PusherBoomClearanceError:  # no boom to build this far forward: the search skips it for that reason
            continue
        model = ob.build_model(layout, tmp_path)
        _, step = ob.export_oml(tmp_path)
        try:
            ob.ensure_whole_oml(model, layout, step)
            assert load_oml(step).is_valid
        except OmlNotWatertightError as exc:
            failed[station] = str(exc)
    assert not failed, f"{name}: no whole solid at {failed}"


# Where master's spindle booms left a solid with two invalid faces beside the V-tail roots (2026-12-23), which the loader
# took without a word: the plainly sized pod, aft wing stations.
SPINDLE_FACE_FAULTS: Final[tuple[tuple[str, float], ...]] = (("g2_vtail", 0.65),)


@pytest.mark.parametrize(("case", "station"), SPINDLE_FACE_FAULTS)
def test_the_boom_meets_an_aft_v_tail_in_valid_faces(case: str, station: float, tmp_path: Path) -> None:
    layout = layout_from_sizing(size_aircraft(CASES[case]), station)
    ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    check_oml_whole(step, ob.oml_skin_m2(), layout)
    assert load_oml(step).is_valid


# Where OpenVSP itself leaves no solid (sweep at every 0.01 of the pod length, 2026-12-23): the tail roots pinch off a
# patch of the thin boom's skin.
PINCHED: Final[tuple[tuple[str, float], ...]] = (("g1_hand_first", 0.37), ("g1_hand_final", 0.35))


@pytest.mark.parametrize(("name", "station"), PINCHED)
def test_a_boom_openvsp_cannot_trim_is_fused_on_as_the_same_tube(name: str, station: float, tmp_path: Path) -> None:
    layout = _loop_layout(LOOP_LAYOUTS[name], station)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    with pytest.raises(OmlNotWatertightError):  # OpenVSP trims it after all: this row tests nothing any more
        check_oml_whole(step, ob.oml_skin_m2(), layout)
    assert ob.ensure_whole_oml(model, layout, step) == "tail boom"
    oml = load_oml(step)
    (boom,) = layout.tail_booms
    assert len(oml.solids()) == 1 and oml.is_valid
    assert oml.bounding_box().max.X == pytest.approx(boom.x_end_m, abs=BUILT_TOLERANCE_M)
    assert all(ob.vsp.GetSetFlag(geom, ob.OML_SET) for geom in model.boom_ids)  # the booms stay in the drag set


# A random layout near G2 (review, 2026-12-23): 47.7 mm lift booms leave invalid faces in the wing from about 0.275 to
# 0.290, and its H-tail and fin stand clear of the pod, on the tail boom alone.
LIFT_BOOM_FAULT: Final[dict] = json.loads(
    (Path(__file__).parent / "data" / "oml" / "lift_boom_fault_layout.json").read_text())
LIFT_BOOM_FAULT_STATIONS: Final[tuple[float, ...]] = (0.275, 0.285)


@pytest.mark.parametrize("station", LIFT_BOOM_FAULT_STATIONS)
def test_a_lift_boom_fault_leaves_the_tail_on_its_boom(station: float, tmp_path: Path) -> None:
    layout = _loop_layout(LIFT_BOOM_FAULT, station)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    assert not load_oml(step).is_valid  # OpenVSP trims it after all: this row tests nothing any more
    fused = ob.ensure_whole_oml(model, layout, step)
    oml = load_oml(step)
    assert len(oml.solids()) == 1 and oml.is_valid
    assert oml.bounding_box().max.X == pytest.approx(tail_trailing_edge_m(layout.tail_surfaces), abs=BUILT_TOLERANCE_M)
    assert fused == "lift booms"


# A random layout near the G2 V-tail (2026-12-23): with its lift booms unrolled, OpenVSP needs the fallback, and the CAD
# kernel fuses the lift booms into a "valid" solid that does not count the booms' inside as inside: a kernel fault whose
# cause is not known, so the solid is refused.
MISFUSED: Final[dict] = json.loads((Path(__file__).parent / "data" / "oml" / "misfused_boom_layout.json").read_text())
MISFUSED_STATION: Final[float] = 0.578


def test_a_fused_solid_with_a_hollow_boom_is_not_accepted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ob, "LIFT_BOOM_ROLL_DEG", 0.0)
    layout = _loop_layout(MISFUSED, MISFUSED_STATION)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    try:
        ob.ensure_whole_oml(model, layout, step)
    except OmlNotWatertightError:
        return  # refused: the station is lost, and said to be
    for boom in boom_obstacles(layout):
        length, diameter, _ = boom.size_m
        core = replace(boom, size_m=(0.98 * length, 0.8 * diameter, 0.8 * diameter)).solid()
        assert overlap_volume_m3(core, load_oml(step)) == pytest.approx(core.volume, rel=0.01), boom.name


# A boom left out of the trimmed STEP for real, where the rest of the aircraft still gives one valid solid.
LEFT_OUT: Final[tuple[tuple[str, float, str], ...]] = (
    ("g1_final", 0.35, "TailBoom"), ("g1_hand_final", 0.20, "TailBoom"),
    ("g2_vtail_final", 0.35, "TailBoom"), ("g2_vtail_final", 0.35, "VtolBoom1"))


@pytest.mark.parametrize(("name", "station", "boom"), LEFT_OUT)
def test_a_boom_missing_from_the_step_is_noticed_and_put_back(name: str, station: float, boom: str,
                                                              tmp_path: Path) -> None:
    layout = _loop_layout(LOOP_LAYOUTS[name], station)
    model = ob.build_model(layout, tmp_path)
    (geom,) = ob.vsp.FindGeomsWithName(boom)
    ob.vsp.SetSetFlag(geom, ob.OML_SET, False)
    _, step = ob.export_oml(tmp_path)
    ob.vsp.SetSetFlag(geom, ob.OML_SET, True)
    lost = _booms(layout)[boom]
    axis_end = (lost.x_start_m + 1e-3 if boom.startswith("Vtol") else lost.x_end_m - 1e-3, lost.y_m,
                lost.z_m - 0.4 * lost.diameter_m)
    assert not any(s.is_inside(axis_end) for s in load_oml(step).solids())
    with pytest.raises(OmlNotWatertightError, match="tail boom" if boom == "TailBoom" else "left lift boom"):
        check_oml_whole(step, ob.oml_skin_m2(), layout)
    ob.ensure_whole_oml(model, layout, step)
    assert any(s.is_inside(axis_end) for s in load_oml(step).solids())


def test_a_fallback_trim_that_writes_no_file_loses_only_the_station(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    layout = _loop_layout(LOOP_LAYOUTS["g1_hand_final"], 0.35)
    model = ob.build_model(layout, tmp_path)
    _, step = ob.export_oml(tmp_path)
    real = ob.vsp.ExecAnalysis
    monkeypatch.setattr(ob.vsp, "ExecAnalysis", lambda name: "" if name == "SurfaceIntersection" else real(name))
    with pytest.raises(OmlNotWatertightError, match="did not write"):
        ob.ensure_whole_oml(model, layout, step)


def test_an_analysis_refuses_a_step_that_lacks_part_of_the_aircraft(designs: dict, tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = designs["g1"]
    real = ob.oml_skin_m2
    monkeypatch.setattr(ob, "oml_skin_m2", lambda: 1.05 * real())  # the STEP lacks 5 %, a small tail surface
    with pytest.raises(OmlNotWatertightError, match="lacks the .*: OpenVSP's trim lost it"):
        ob.analyse_layout(_fitted_layout(sizing, bom), sizing, CASES["g1"].service_ceiling_m, tmp_path)
