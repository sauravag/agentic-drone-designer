"""Phase A payload placement: an internal payload sits on the axis in the constant section (centre first, keeping one
contiguous run free for the sliders) and sizes the pod; an external one keeps today's chin turret (Phase B seam)."""

import math
from pathlib import Path

import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.payload_mount import mount_of  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import build, cad_packer, components  # noqa: E402
from src.tools.aero_cad.components import (COMPONENT_GAP_M, RADIAL_FIT_MARGIN, PlacedComponent,  # noqa: E402
                                           chin_payload, slider_run_m)
from src.tools.aero_cad.layout import (CONSTANT_SECTION_FRACTION, FUSELAGE_CONSTANT_SECTION,  # noqa: E402
                                       AircraftLayout, layout_from_sizing)
from src.tools.electrical import placement  # noqa: E402
from src.tools.fabrication import kit_gate  # noqa: E402
from src.tools.fabrication.kit_pod import round_pod_for  # noqa: E402
from src.tools.sizing.pod_record import record_of  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]


# The internal nadir payload these tests place (a belly-window sensor; it stands in for the LiDAR, removed from the
# catalogue on 2026-12-17): 0.25 x 0.15 x 0.15 m, so it is longer and wider than the LiDAR was (0.15 x 0.10 x 0.10 m).
INTERNAL_WINDOW_MODEL: str = "Hyperspectral imager"


def _with_payload(design: Design, model: str) -> Design:
    sizing, bom = design
    return sizing, bom.model_copy(update={"payload": payload_spec(model), "payload_booked": None})


def _fitted(sizing: SizingOutput, bom: SelectedBOM) -> AircraftLayout:
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    length: float = components.required_fuselage_length_m(sizing, bom, diameter)
    return layout_from_sizing(sizing, 0.30, PodShape.round_pod(diameter, length))


def _section(layout: AircraftLayout) -> tuple[float, float]:
    x0, x1 = FUSELAGE_CONSTANT_SECTION
    return x0 * layout.fuselage_length_m, x1 * layout.fuselage_length_m


def _blocker(x_lo: float, x_hi: float) -> PlacedComponent:
    """A fixed internal part on the axis over [x_lo, x_hi] (a tank, say)."""
    return PlacedComponent("blocker", "box", 1.0, (x_hi - x_lo, 0.05, 0.05), ((x_lo + x_hi) / 2, 0.0, 0.0))


RUN_PROBE_STEP_M: float = 1e-3  # stations a probe part is tried at when looking for a free run


def _x_clear(a: PlacedComponent, b: PlacedComponent) -> bool:
    """`a` and `b` keep COMPONENT_GAP_M between them along x (the packer's rule between components)."""
    return a.x_max + COMPONENT_GAP_M <= b.x_min or b.x_max + COMPONENT_GAP_M <= a.x_min


def _a_run_fits(run_m: float, obstacles: tuple[PlacedComponent, ...], x0: float, x1: float) -> bool:
    """A part `run_m` long with its own end gaps (the sliders' run: `slider_run_m` counts a gap at each end) can be
    put somewhere in [x0, x1] x-clear of every obstacle."""
    probe = _blocker(x0, x0 + run_m - 2 * COMPONENT_GAP_M)
    starts = [x0 + COMPONENT_GAP_M + i * RUN_PROBE_STEP_M for i in range(int((x1 - x0) / RUN_PROBE_STEP_M) + 1)]
    return any(all(_x_clear(probe.at_x(s + probe.size_m[0] / 2), o) for o in obstacles)
               for s in starts if s + probe.size_m[0] + COMPONENT_GAP_M <= x1)


def test_internal_payload_sits_on_the_axis_in_the_constant_section(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], INTERNAL_WINDOW_MODEL)
    layout = _fitted(sizing, bom)
    item = components.payload(bom, layout)
    x0, x1 = _section(layout)
    assert item.is_internal and item.has_window
    assert item.center_m[1:] == (0.0, 0.0)
    assert x0 <= item.x_min and item.x_max <= x1
    assert item.center_m[0] == pytest.approx((x0 + x1) / 2)
    assert components.fits_section(item, layout)


def test_rf_payload_has_no_window(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], "Mini SAR")
    item = components.payload(bom, _fitted(sizing, bom))
    assert item.is_internal and not item.has_window


def test_external_payload_keeps_the_chin_turret_until_phase_b(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], "SIYI ZT30")
    layout = _fitted(sizing, bom)
    item = components.payload(bom, layout)
    p = bom.built_payload
    length, diameter = layout.fuselage_length_m, layout.fuselage_diameter_m
    assert not item.is_internal
    assert item.center_m == (0.04 * length + p.length_m / 2, 0.0, -diameter / 2 + p.height_m / 2)
    assert item == chin_payload(bom, layout)


def test_external_payload_does_not_size_the_pod(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], "SIYI ZT30")
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    assert diameter == components.required_fuselage_diameter_m(sizing, bom, include_payload=False)
    assert components.required_fuselage_length_m(sizing, bom, diameter) == components.required_fuselage_length_m(
        sizing, bom, diameter, include_payload=False)


def test_internal_payload_sets_the_pod_when_it_is_the_widest_part(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], "Hyperspectral imager")  # 0.25 x 0.15 x 0.15 m
    diameter: float = components.required_fuselage_diameter_m(sizing, bom)
    assert diameter == pytest.approx(2 * math.hypot(0.15, 0.15) / 2 / RADIAL_FIT_MARGIN)
    grown: float = components.required_fuselage_length_m(sizing, bom, diameter)
    bare: float = components.required_fuselage_length_m(sizing, bom, diameter, include_payload=False)
    assert grown - bare == pytest.approx((0.25 + 2 * COMPONENT_GAP_M) / CONSTANT_SECTION_FRACTION)  # a gap each side


def test_untyped_heavy_custom_goes_inside_and_sets_the_pod(round_designs: dict) -> None:
    sizing, bom = round_designs["g3"]  # Custom 20 kg, matched to a 0.38 x 0.38 x 0.52 m turret envelope
    assert mount_of(bom.built_payload) == "internal_window"
    required: float = components.required_fuselage_diameter_m(sizing, bom)
    assert required == pytest.approx(2 * math.hypot(0.38, 0.52) / 2 / RADIAL_FIT_MARGIN)  # its 0.38 x 0.52 section
    assert required > components.required_fuselage_diameter_m(sizing, bom, include_payload=False)
    assert required > sizing.fuselage_diameter_m  # about x1.37 (plan Review Focus 1)


def test_slider_run_is_the_battery_and_bay_end_to_end(round_designs: dict) -> None:
    sizing, bom = round_designs["g1"]
    battery, bay = components.sliders(sizing, bom)
    assert slider_run_m(sizing, bom) == pytest.approx(battery.size_m[0] + bay.size_m[0] + 3 * COMPONENT_GAP_M)


CROWDED_POD_STRETCH: float = 1.5  # a third of the fitted pod's section is shorter than the payload and its gaps


def test_crowded_section_moves_the_payload_off_centre(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], INTERNAL_WINDOW_MODEL)
    fitted = _fitted(sizing, bom)
    stretched: float = CROWDED_POD_STRETCH * fitted.fuselage_length_m
    layout = layout_from_sizing(sizing, 0.30, PodShape.round_pod(fitted.fuselage_diameter_m, stretched))
    x0, x1 = _section(layout)
    third: float = (x1 - x0) / 3
    blocker = _blocker(x0 + third, x1 - third)
    reserve: float = third / 2
    item = components.payload(bom, layout, (blocker,), reserve)
    assert _x_clear(item, blocker)
    assert _a_run_fits(reserve, (blocker, item), x0, x1)
    assert item.center_m[0] != pytest.approx((x0 + x1) / 2)


def test_no_clear_station_is_left_to_the_collision_count(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], INTERNAL_WINDOW_MODEL)
    layout = _fitted(sizing, bom)
    x0, x1 = _section(layout)
    blocker = _blocker(x0, x1)
    item = components.payload(bom, layout, (blocker,), slider_run_m(sizing, bom))
    assert item.center_m[0] == pytest.approx((x0 + x1) / 2)
    assert components.count_collisions((item, blocker)) == 1


def test_clear_station_without_room_falls_back_to_the_clear_one_nearest_the_centre(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], INTERNAL_WINDOW_MODEL)
    fitted = _fitted(sizing, bom)
    stretched: float = CROWDED_POD_STRETCH * fitted.fuselage_length_m
    layout = layout_from_sizing(sizing, 0.30, PodShape.round_pod(fitted.fuselage_diameter_m, stretched))
    x0, x1 = _section(layout)
    third: float = (x1 - x0) / 3
    blocker = _blocker(x0 + third, x1 - third)
    whole_section: float = x1 - x0  # no station leaves this much room
    item = components.payload(bom, layout, (blocker,), whole_section)
    stations = components.internal_payload_stations(item.size_m[0], layout)
    clear = [x for x in stations if _x_clear(item.at_x(x), blocker)]
    assert clear and item.center_m[0] == clear[0]
    assert _x_clear(item, blocker)


def test_candidate_stations_run_from_the_centre_outwards(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], INTERNAL_WINDOW_MODEL)
    layout = _fitted(sizing, bom)
    x0, x1 = _section(layout)
    length: float = bom.built_payload.length_m
    stations = components.internal_payload_stations(length, layout)
    centre: float = (x0 + x1) / 2
    distances = [abs(x - centre) for x in stations]
    assert stations[0] == pytest.approx(centre) and distances == sorted(distances)
    assert all(x0 + COMPONENT_GAP_M + length / 2 <= x + 1e-12 and x - 1e-12 <= x1 - COMPONENT_GAP_M - length / 2
               for x in stations)
    placed = components.payload(bom, layout, x_m=stations[5])
    assert placed.center_m == (stations[5], 0.0, 0.0) and placed.is_internal


def test_external_payload_ignores_a_station(round_designs: dict) -> None:
    sizing, bom = _with_payload(round_designs["g1"], "SIYI ZT30")
    layout = _fitted(sizing, bom)
    assert components.payload(bom, layout, x_m=0.5) == chin_payload(bom, layout)


def _synthetic_analyser(tmp_path: Path):
    def analyse(layout: AircraftLayout) -> build.OmlAnalysis:
        step = _synthetic_oml(layout, tmp_path / f"oml_{layout.wing_station:.4f}.step")
        return build.OmlAnalysis(_synthetic_aero(layout), tmp_path / "oml.vsp3", step)
    return analyse


def _slider_names(sizing: SizingOutput, bom: SelectedBOM) -> set[str]:
    """Every solid the battery group and the avionics bay expand into."""
    groups = (placement.battery_group(sizing, bom), placement.avionics_bay(sizing, bom))
    return {m.name for g in groups for m in g.members}


def test_packed_internal_payload_is_inside_and_contained(kit_designs: dict, tmp_path: Path) -> None:
    sizing, bom = _with_payload(kit_designs["g1"], "Multispectral 5-band camera")  # an internal window payload
    assert mount_of(bom.built_payload) == "internal_window"
    result = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path)).packing
    by_name = {c.name: c for c in result.components}
    item = by_name["payload"]
    assert item.is_internal
    assert result.containment_violations == 0 and result.collision_count == 0
    assert result.is_balanced and result.kit is not None, result.kit_warning  # g1 keeps its kit (R23)
    sliders = [by_name[n] for n in _slider_names(sizing, bom)]
    assert sliders and all(_x_clear(item, s) for s in sliders)


def test_packer_refuses_when_no_payload_station_leaves_the_sliders_a_slot(kit_designs: dict, tmp_path: Path) -> None:
    sizing, bom = _with_payload(kit_designs["g1"], "Multispectral 5-band camera")  # an internal payload in g1
    roomy = _fitted_layout(sizing, bom)
    bare: float = components.required_fuselage_length_m(sizing, bom, roomy.fuselage_diameter_m, include_payload=False)
    # Task 17b: g1 is on its flat pod (it was saved g1's round one): the flat pod as wide and high, as short
    pod = PodShape.flat(roomy.pod.width_m, roomy.pod.height_m, bare, roomy.pod.nose_length_m)
    short = layout_from_sizing(sizing.model_copy(update={"fuselage_length_m": bare, "pod": record_of(pod)}), 0.30,
                               pod)  # room for the sliders only
    with pytest.raises(cad_packer.PackingSlotError):
        cad_packer.pack_layout(sizing, bom, _synthetic_aero(short), short, _synthetic_oml(short, tmp_path / "s.step"))


def test_kit_gate_places_the_payload_clear_of_the_hybrid_stack(round_designs: dict) -> None:
    sizing, bom = round_designs["g3"]
    layout = kit_gate.default_station_layout(sizing, bom, round_pod_for(sizing, bom, sizing.fuselage_diameter_m))
    by_name = {c.name: c for c in kit_gate._fixed_parts(sizing, bom, layout)}
    item = by_name["payload"]
    assert item.is_internal
    assert _x_clear(item, by_name["fuel_tank"]) and _x_clear(item, by_name["generator"])


def test_a_pod_sized_exactly_for_the_payload_leaves_the_sliders_their_run(round_designs: dict) -> None:
    """Task 11c: `required_fuselage_length_m` sizes the section to the payload, the sliders' run and their gaps with no
    slack, so the station at a section end leaves exactly `slider_run_m`. Float rounding (1e-16 short on g1 + the SIGINT
    receiver) made it fail the run check, and the payload fell back to the centre, splitting the run in two halves."""
    sizing, bom = _with_payload(round_designs["g1"], "SIGINT receiver")
    layout = _fitted(sizing, bom)
    x0, x1 = _section(layout)
    reserve: float = slider_run_m(sizing, bom)
    item = components.payload(bom, layout, (), reserve)
    beside: float = max(item.x_min - x0, x1 - item.x_max) - COMPONENT_GAP_M  # the run left beside it, its gap off
    assert beside == pytest.approx(reserve, abs=1e-9)  # exactly the sliders' run (was: 0.198 m of 0.375 m)
