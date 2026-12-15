"""Phase A payload placement: an internal payload sits on the axis in the constant section (centre first, keeping one
contiguous run free for the sliders) and sizes the pod; an external one keeps today's chin turret (Phase B seam)."""

import math

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.payload_mount import mount_of  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.components import (COMPONENT_GAP_M, RADIAL_FIT_MARGIN, PlacedComponent,  # noqa: E402
                                           chin_payload, slider_run_m)
from src.tools.aero_cad.layout import (CONSTANT_SECTION_FRACTION, FUSELAGE_CONSTANT_SECTION,  # noqa: E402
                                       AircraftLayout, layout_from_sizing)
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]


def _with_payload(design: Design, model: str) -> Design:
    sizing, bom = design
    return sizing, bom.model_copy(update={"payload": payload_spec(model), "payload_booked": None})


def _fitted(sizing: SizingOutput, bom: SelectedBOM) -> AircraftLayout:
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    length: float = components.required_fuselage_length_m(sizing, bom, diameter)
    return layout_from_sizing(sizing, 0.30, diameter, length)


def _section(layout: AircraftLayout) -> tuple[float, float]:
    x0, x1 = FUSELAGE_CONSTANT_SECTION
    return x0 * layout.fuselage_length_m, x1 * layout.fuselage_length_m


def _blocker(x_lo: float, x_hi: float) -> PlacedComponent:
    """A fixed internal part on the axis over [x_lo, x_hi] (a tank, say)."""
    return PlacedComponent("blocker", "box", 1.0, (x_hi - x_lo, 0.05, 0.05), ((x_lo + x_hi) / 2, 0.0, 0.0))


def _longest_free_run_m(blocked: list[tuple[float, float]], x0: float, x1: float) -> float:
    best, cursor = 0.0, x0
    for lo, hi in sorted(blocked):
        best = max(best, min(lo, x1) - cursor)
        cursor = max(cursor, hi)
    return max(best, x1 - cursor)


def test_internal_payload_sits_on_the_axis_in_the_constant_section(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "LiDAR mapping unit")
    layout = _fitted(sizing, bom)
    item = components.payload(bom, layout)
    x0, x1 = _section(layout)
    assert item.is_internal and item.has_window
    assert item.center_m[1:] == (0.0, 0.0)
    assert x0 <= item.x_min and item.x_max <= x1
    assert item.center_m[0] == pytest.approx((x0 + x1) / 2)
    assert components.fits_radially(item, layout)


def test_rf_payload_has_no_window(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "Mini SAR")
    item = components.payload(bom, _fitted(sizing, bom))
    assert item.is_internal and not item.has_window


def test_external_payload_keeps_the_chin_turret_until_phase_b(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "SIYI ZT30")
    layout = _fitted(sizing, bom)
    item = components.payload(bom, layout)
    p = bom.built_payload
    length, diameter = layout.fuselage_length_m, layout.fuselage_diameter_m
    assert not item.is_internal
    assert item.center_m == (0.04 * length + p.length_m / 2, 0.0, -diameter / 2 + p.height_m / 2)
    assert item == chin_payload(bom, layout)


def test_external_payload_does_not_size_the_pod(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "SIYI ZT30")
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    assert diameter == components.required_fuselage_diameter_m(sizing, bom, include_payload=False)
    assert components.required_fuselage_length_m(sizing, bom, diameter) == components.required_fuselage_length_m(
        sizing, bom, diameter, include_payload=False)


def test_internal_payload_sets_the_pod_when_it_is_the_widest_part(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "Hyperspectral imager")  # 0.25 x 0.15 x 0.15 m
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    assert diameter == pytest.approx(2 * math.hypot(0.15, 0.15) / 2 / RADIAL_FIT_MARGIN)
    grown: float = components.required_fuselage_length_m(sizing, bom, diameter)
    bare: float = components.required_fuselage_length_m(sizing, bom, diameter, include_payload=False)
    assert grown - bare == pytest.approx((0.25 + COMPONENT_GAP_M) / CONSTANT_SECTION_FRACTION)


def test_untyped_heavy_custom_goes_inside_and_sets_the_pod(designs: dict) -> None:
    sizing, bom = designs["g3"]  # Custom 20 kg, matched to a 0.38 x 0.38 x 0.52 m turret envelope
    assert mount_of(bom.built_payload) == "internal_window"
    required: float = components.required_fuselage_diameter_m(sizing, bom)
    assert required == pytest.approx(2 * math.hypot(0.38, 0.52) / 2 / RADIAL_FIT_MARGIN)  # its 0.38 x 0.52 section
    assert required > components.required_fuselage_diameter_m(sizing, bom, include_payload=False)
    assert required > sizing.fuselage_diameter_m  # about x1.37 (plan Review Focus 1), inside MAX_POD_GROWTH
    assert required < sizing.fuselage_diameter_m * MAX_POD_GROWTH


def test_slider_run_is_the_battery_and_bay_end_to_end(designs: dict) -> None:
    sizing, bom = designs["g1"]
    battery, bay = components.sliders(sizing, bom)
    assert slider_run_m(sizing, bom) == pytest.approx(battery.size_m[0] + bay.size_m[0] + 3 * COMPONENT_GAP_M)


CROWDED_POD_STRETCH: float = 1.5  # a third of the fitted pod's section is shorter than the LiDAR and its gaps


def test_crowded_section_moves_the_payload_off_centre(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "LiDAR mapping unit")
    fitted = _fitted(sizing, bom)
    stretched: float = CROWDED_POD_STRETCH * fitted.fuselage_length_m
    layout = layout_from_sizing(sizing, 0.30, fitted.fuselage_diameter_m, stretched)
    x0, x1 = _section(layout)
    third: float = (x1 - x0) / 3
    blocker = _blocker(x0 + third, x1 - third)
    reserve: float = third / 2
    item = components.payload(bom, layout, (blocker,), reserve)
    gap = COMPONENT_GAP_M
    band = (blocker.x_min - gap, blocker.x_max + gap)
    assert item.x_max <= band[0] or item.x_min >= band[1]
    assert _longest_free_run_m([band, (item.x_min - gap, item.x_max + gap)], x0, x1) >= reserve
    assert item.center_m[0] != pytest.approx((x0 + x1) / 2)


def test_no_clear_station_is_left_to_the_collision_count(designs: dict) -> None:
    sizing, bom = _with_payload(designs["g1"], "LiDAR mapping unit")
    layout = _fitted(sizing, bom)
    x0, x1 = _section(layout)
    blocker = _blocker(x0, x1)
    item = components.payload(bom, layout, (blocker,), slider_run_m(sizing, bom))
    assert item.center_m[0] == pytest.approx((x0 + x1) / 2)
    assert components.count_collisions((item, blocker)) == 1
