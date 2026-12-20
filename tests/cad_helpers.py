"""Plain helpers shared by the CAD and fabrication tests (no fixtures here; those live in conftest.py)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import build123d as bd

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.knobs import GUST_RATING_KEY
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import Kit, KitPart, TubePart
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m
from src.tools.fabrication.tubes import PIN_CHORD_FRACTION  # the pin's aftmost station: clear of any chosen one
from tests.reference_designs import RAPTOR_EPP_LIGHT_PUSHER_RATING_MS, RAPTOR_EPP_PUSHER_RATING_MS  # noqa: F401


# Task 17 group (d), coordinator ruling 2026-12-20 (option 2): a D-BOX STAND-IN, not a design figure. `stiffen_spar`
# adds the balsa D-box (R45) only when the bare spar fails aileron reversal; under the V_C wing gust (Task 6) every
# reference wing root is stiff enough bare (saved g1: inserts, no D-box; saved g1_hand: 28x24 root, no D-box; g1_hand
# at its lever end: 24x20 root, no D-box; task17-logs/d/live-1.log, d/dbox-standin-probe.log; notes Task 9 table). The
# D-box path is still live product behaviour for wings that fail reversal, so the D-box tests run on saved g1_hand with
# the carbon tube shear modulus scaled to 0.6 of the default: its bare spar then fails reversal and the ladder's 2.5 mm
# sheet cures it, and the kit builds (x0.4 and below: too flexible even with the 3 mm sheet). A stock-list cut cannot
# do it: without the 28x24 (or the 25x23 / 24x20) tubes no stock sleeve carries the 207 N·m socket moment
# (d/dbox-standin-probe.log). Test-scoped: the product's settings and stock are unchanged.
DBOX_STAND_IN_SHEAR_MODULUS_FACTOR: float = 0.6
DBOX_STAND_IN_SETTINGS: FabricationSettings = DEFAULT_FABRICATION.model_copy(update={
    "carbon_shear_modulus_pa": DEFAULT_FABRICATION.carbon_shear_modulus_pa * DBOX_STAND_IN_SHEAR_MODULUS_FACTOR})


def _synthetic_aero(layout: AircraftLayout, np_offset_mac: float = 0.25) -> AeroStabilityOutput:
    """Stand-in for VSPAERO so packing can be tested without OpenVSP."""
    return AeroStabilityOutput(
        cl0=0.3, cl_alpha_per_rad=5.0, cd0=0.03, ld_cruise=15.0, cm_alpha_per_rad=-1.2, cn_beta_per_rad=0.08,
        cl_beta_per_rad=-0.05, cl_delta_a_per_rad=0.2, cm_delta_e_per_rad=-1.0, cn_delta_r_per_rad=-0.05,
        x_np_m=layout.wing.x_ac_m + np_offset_mac * layout.wing.mac_m,
    )


def _fitted_layout(sizing: SizingOutput, bom: SelectedBOM, station: float = 0.30,
                   with_propeller: bool = False) -> AircraftLayout:
    """The pod as build.py sizes it; `with_propeller` places the BOM's propeller (a boom-end pusher needs it)."""
    diameter: float = max(sizing.fuselage_diameter_m, kit_fuselage_diameter_m(sizing, bom))  # as build.py sizes it
    propeller: float = bom.cruise_propeller.diameter_m if with_propeller else 0.0
    return layout_from_sizing(sizing, station, diameter, components.required_fuselage_length_m(sizing, bom, diameter),
                              propeller_diameter_m=propeller)


def fitted_layout(sizing: SizingOutput, bom: SelectedBOM, with_propeller: bool = False) -> AircraftLayout:
    """The pod as the pipeline builds it (the kit-grown diameter) at the default test station: the public entry for
    tests that need the built pod."""
    return _fitted_layout(sizing, bom, with_propeller=with_propeller)


def real_components(designs: dict, case: str, layout: AircraftLayout) -> tuple[PlacedComponent, ...]:
    """The reference design's payload and cruise motor, and the test battery at the wing socket's station."""
    bom = designs[case][1]
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    return components.payload(bom, layout), components.cruise_motor(bom, layout), battery


def _synthetic_oml(layout: AircraftLayout, path: Path) -> Path:
    """Fuselage cylinder + wing slab exported in metres, like OpenVSP's trimmed STEP."""
    fus = bd.Pos(layout.fuselage_length_m / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(
        layout.fuselage_diameter_m / 2, layout.fuselage_length_m)
    w = layout.wing
    wing = bd.Pos(w.x_le_root_m + w.root_chord_m / 2, 0, w.z_root_m) * bd.Box(
        w.root_chord_m, 2 * w.semi_span_m, 0.1 * w.root_chord_m)
    bd.export_step(fus + wing, str(path), unit=bd.Unit.M)
    return path


def hole_centre(wire: bd.Wire) -> bd.Vector:
    """Centre of a circular hole wire."""
    return wire.edges()[0].arc_center


def hole_diameters(face: bd.Face) -> list[float]:
    """Diameters of the circular holes in `face`, ordered fore to aft (local x)."""
    holes = sorted(face.inner_wires(), key=lambda w: hole_centre(w).X)
    return [2.0 * w.edges()[0].radius for w in holes]


def ribs_by_label(parts: Iterable[KitPart]) -> dict[str, KitPart]:
    return {p.label: p for p in parts}


def part_solid(part: KitPart, settings: FabricationSettings) -> bd.Solid:
    """The part as built: outline extruded along local +Z by its sheet thickness, then moved by `location`."""
    thickness = settings.sheet_for(part.family).thickness_m
    return bd.extrude(part.outline, amount=thickness, dir=(0, 0, 1)).moved(part.location)


def tube_solid(tube: TubePart) -> bd.Solid:
    """The tube as built: a hollow (or, for a rod, solid) cylinder from `start_m` along `axis` for `length_m`."""
    plane = bd.Plane(origin=tube.start_m, z_dir=tube.axis)
    outer = bd.Solid.make_cylinder(tube.tube.od_m / 2.0, tube.length_m, plane)
    if tube.tube.id_m <= 0.0:
        return outer
    return outer.cut(bd.Solid.make_cylinder(tube.tube.id_m / 2.0, tube.length_m, plane)).solids()[0]


def _test_battery(layout, length_m: float = 0.10, width_frac: float = 0.5) -> PlacedComponent:
    """A battery on the axis just aft of the wing-mount plates (clear of the socket, pin and tail boom)."""
    wing = layout.wing
    x_min = wing.x_le_root_m + PIN_CHORD_FRACTION * wing.root_chord_m + 0.02
    size = (length_m, width_frac * layout.fuselage_diameter_m, 0.35 * layout.fuselage_diameter_m)
    return PlacedComponent("battery", "box", 0.5, size, (x_min + length_m / 2, 0.0, 0.0))


# ------------------------------------------------------------------------------------- EPP examples ---


@dataclass(frozen=True)
class EppCase:
    """An EPP example built as the kit builds it, foam checks live: `kit` is None and `refusal` says why when the kit
    is refused (the tractor example's nose block, Task 5)."""

    sizing: Any
    bom: Any
    layout: Any
    placed: tuple
    kit: Optional[Any]
    refusal: Optional[str] = None


def epp_requirements(layout_name: str, **overrides: Any) -> Any:
    """The EPP hand-launch mission as it flew the NextVision Raptor (`reference_designs.RAPTOR_EPP_HAND`: the foam kit
    tests were tuned on it before later-queue Task 13 swapped the example to the NightHawk2-UZ) on `layout_name`, with
    `overrides`."""
    from src.schemas.requirements import OperationalRequirements  # noqa: PLC0415
    from tests.reference_designs import RAPTOR_EPP_HAND  # noqa: PLC0415

    return OperationalRequirements.model_validate({**RAPTOR_EPP_HAND.model_dump(), "airframe_layout": layout_name,
                                                   **overrides})


def epp_case(catalog: Path, layout_name: str, settings: FabricationSettings, *,
             gust_rating_ms: Optional[float] = None, **overrides: Any) -> EppCase:
    """The EPP example on `layout_name` (with requirement `overrides`), sized at `gust_rating_ms` (None: the full
    standard gust): its BOM, the pod as built, the payload, motor and a test battery placed, and its kit (or the
    kit's refusal)."""
    from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: PLC0415
    from src.tools.database.matcher import select_bom  # noqa: PLC0415
    from src.tools.fabrication.build_kit import build_kit  # noqa: PLC0415
    from src.tools.fabrication.fuselage_parts import socket_axis_m  # noqa: PLC0415
    from src.tools.fabrication.kit import KitUnavailable  # noqa: PLC0415
    from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: PLC0415

    req = epp_requirements(layout_name, **overrides)
    sizing = size_aircraft(req, None if gust_rating_ms is None else {GUST_RATING_KEY: gust_rating_ms})
    bom = select_bom(catalog, component_needs(sizing, req))
    layout = _fitted_layout(sizing, bom, with_propeller=True)  # the pod as built (widened for the components)
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    placed = (components.payload(bom, layout), components.cruise_motor(bom, layout), battery)
    try:
        return EppCase(sizing, bom, layout, placed, build_kit(sizing, layout, load_airfoil(layout.airfoil), placed,
                                                              settings))
    except KitUnavailable as exc:
        return EppCase(sizing, bom, layout, placed, None, str(exc))


def build_matched_kit(designs: dict, case: str) -> Kit:
    """The kit of a matched-propulsion reference design at the default test station (the tests' shared kit builder;
    moved here from test_dbox_ladder, Task 13 review M5)."""
    sizing, bom = designs[case]
    layout = fitted_layout(sizing, bom, with_propeller=sizing.airframe_layout != "pod_boom_tractor")
    placed = (*real_components(designs, case, layout), *components.vtol_motors(bom, layout))
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, DEFAULT_FABRICATION)
