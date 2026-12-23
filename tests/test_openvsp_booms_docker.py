"""OpenVSP builds every tail and lift boom at the length and diameter the layout gives (Docker only)."""
from pathlib import Path

import pytest

pytest.importorskip("openvsp")

from tests.cad_helpers import _fitted_layout  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

BUILT_TOLERANCE_M: float = 1e-4  # OpenVSP measures its bounding box on the drawn surface


@pytest.mark.parametrize("case", CASES)
def test_booms_are_built_at_the_layouts_size(case: str, designs: dict, tmp_path: Path) -> None:
    from src.tools.aero_cad import openvsp_builder as ob

    layout = _fitted_layout(*designs[case])
    ob.build_model(layout, tmp_path)
    booms = {**{"TailBoom" if i == 0 else f"TailBoom{i}": b for i, b in enumerate(layout.tail_booms)},
             **{f"VtolBoom{i}": b for i, b in enumerate(layout.vtol_booms)}}
    assert booms, f"{case} has no boom to check"
    for name, boom in booms.items():
        (geom,) = ob.vsp.FindGeomsWithName(name)
        low, high = ob.vsp.GetGeomBBoxMin(geom, 0, True), ob.vsp.GetGeomBBoxMax(geom, 0, True)
        built = (high.x() - low.x(), high.y() - low.y(), high.z() - low.z())
        assert built == pytest.approx((boom.length_m, boom.diameter_m, boom.diameter_m), abs=BUILT_TOLERANCE_M), name
