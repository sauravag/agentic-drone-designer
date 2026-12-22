"""Task 10 (Docker only: skipped where openvsp is absent): on real OpenVSP skins, an internal payload placed by the
Phase A rule and the sliders seated in the run it leaves them are all inside the OML (`containment_violations == 0`).
One case per window/no-window kind and per pod type: g1 with the Multispectral 5-band camera (tractor fixed-wing, belly
window; it replaced the LiDAR, removed from the catalogue 2026-12-17), g2 with the hyperspectral imager (tractor
quadplane, the widest internal payload: it sets the pod) and g1_vtail with the Mini SAR (pusher, no window)."""

from pathlib import Path
from typing import Final

import pytest

pytest.importorskip("openvsp")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.cad_packer import _load_oml  # noqa: E402
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent, slider_run_m  # noqa: E402
from src.tools.aero_cad.layout import (DEFAULT_WING_STATION, FUSELAGE_CONSTANT_SECTION, AircraftLayout,  # noqa: E402
                                       layout_from_sizing)
from src.tools.aero_cad.openvsp_builder import build_model, export_oml  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
ROOM_TOL_M: Final[float] = 1e-9  # a pod sized for exactly the payload and the sliders leaves the run with no slack
BUILT_CASES: Final[tuple[tuple[str, str], ...]] = (
    ("g1", "Multispectral 5-band camera"), ("g2", "Hyperspectral imager"), ("g1_vtail", "Mini SAR"),
)


@pytest.fixture(scope="module")
def built_designs(catalog: Path) -> dict[str, Design]:
    """Each built case sized and matched once per module."""
    out: dict[str, Design] = {}
    for case, _ in BUILT_CASES:
        sizing: SizingOutput = size_aircraft(CASES[case])
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


def _kit_layout(sizing: SizingOutput, bom: SelectedBOM) -> AircraftLayout:
    """The pod at the kit diameter (`kit_fuselage_diameter_m`) and the length its parts need, wing at the default
    station."""
    diameter: float = kit_fuselage_diameter_m(sizing, bom)
    length: float = components.required_fuselage_length_m(sizing, bom, diameter)
    return layout_from_sizing(sizing, DEFAULT_WING_STATION, PodShape.round_pod(diameter, length),
                              propeller_diameter_m=bom.cruise_propeller.diameter_m)


def _seated_sliders(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                    item: PlacedComponent) -> list[PlacedComponent]:
    """The battery group and the avionics bay end to end, a gap apart, at the start of the longer run of the constant
    section beside the payload (the run Phase A keeps for them): their default seat before the packer slides them."""
    x0, x1 = (f * layout.fuselage_length_m for f in FUSELAGE_CONSTANT_SECTION)
    fore, aft = (x0, item.x_min - COMPONENT_GAP_M), (item.x_max + COMPONENT_GAP_M, x1)
    start, end = max(fore, aft, key=lambda run: run[1] - run[0])
    assert end - start + ROOM_TOL_M >= slider_run_m(sizing, bom)  # the host invariant (test_payload_invariant)
    battery, bay = components.sliders(sizing, bom)
    battery = battery.at_x(start + COMPONENT_GAP_M + battery.size_m[0] / 2)
    return [battery, bay.at_x(battery.x_max + COMPONENT_GAP_M + bay.size_m[0] / 2)]


@pytest.mark.parametrize(("case", "name"), BUILT_CASES)
def test_built_skins_contain_the_internal_payload(built_designs: dict, tmp_path: Path, case: str, name: str) -> None:
    sizing, base = built_designs[case]
    bom = base.model_copy(update={"payload": payload_spec(name), "payload_booked": None})
    layout = _kit_layout(sizing, bom)
    item = components.payload(bom, layout, keep_clear=components.hybrid_parts(sizing, bom, layout, layout.wing.x_ac_m),
                              reserve_m=slider_run_m(sizing, bom))
    assert item.is_internal
    build_model(layout, tmp_path)
    _, step = export_oml(tmp_path)
    oml = _load_oml(step)
    parts = [item, *_seated_sliders(sizing, bom, layout, item)]
    assert components.count_collisions(parts) == 0
    assert components.containment_violations(parts, oml) == 0
