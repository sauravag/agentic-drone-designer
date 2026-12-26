"""An exact pre-filter before the solid booleans of the assembly and access checks (Task 13e, fix round 1).

Two solids share no more volume than their bounding boxes do, so a pair whose boxes overlap by at most CLASH_M3 cannot
clash: the boolean is skipped. The verdicts are the same with and without it, on both wheeled references' kits."""

from pathlib import Path
from tempfile import mkdtemp
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import joint_scene
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.closure_kit import with_avionics
from src.tools.fabrication.joint_scene import CLASH_M3, overlap_m3
from src.tools.fabrication.kit_gate import default_station_layout, default_station_parts
from src.tools.fabrication.kit_pod import pod_before_kit
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES


def test_the_overlap_of_two_boxes() -> None:
    import build123d as bd

    a = bd.Box(1.0, 1.0, 1.0).bounding_box()  # centred: -0.5..0.5
    b = bd.Box(1.0, 1.0, 1.0).moved(bd.Location((0.5, 0.0, 0.0))).bounding_box()
    assert overlap_m3(a, b) == pytest.approx(0.5)
    assert overlap_m3(a, b, (-0.5, 0.0, 0.0)) == pytest.approx(0.0)
    assert overlap_m3(a, b, (0.5, 0.0, 0.0)) == pytest.approx(1.0)


def _verdict(case: str) -> Any:
    db = seed_database(Path(mkdtemp(prefix="prefilter_")) / "catalog.db")
    sizing = size_aircraft(CASES[case], {"root_thickness_scale": 1.03} if case == "g1" else {})  # the closure's root
    bom = select_bom(db, component_needs(sizing, CASES[case]))
    pod = pod_before_kit(sizing, bom, S, None).pod
    layout = default_station_layout(sizing, bom, pod, S)
    parts, _ = with_avionics(sizing, bom, layout, default_station_parts(sizing, bom, layout, S), S)
    kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), parts, S)
    return kit.side_plates


@pytest.mark.parametrize("case", ["g1_vtail", "g1"])
def test_the_verdicts_are_the_same_with_and_without_the_filter(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    with_filter = _verdict(case)
    monkeypatch.setattr(joint_scene, "BOX_PREFILTER", False)
    without = _verdict(case)
    assert with_filter == without
    assert CLASH_M3 > 0.0
