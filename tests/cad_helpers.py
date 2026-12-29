"""Plain helpers shared by the CAD and fabrication tests (no fixtures here; those live in conftest.py)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import build123d as bd

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.knobs import GUST_RATING_KEY
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.aero_cad import build, cad_packer, components, stability
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import DEFAULT_WING_STATION, AircraftLayout, layout_from_sizing
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import Kit, KitPart, TubePart
from src.tools.fabrication.kit_gate import clear_payload
from src.tools.fabrication.fuselage_parts import socket_axis_m
from src.tools.fabrication.kit_pod import kit_pod
from src.tools.fabrication.tubes import PIN_CHORD_FRACTION  # the pin's aftmost station: clear of any chosen one
from src.tools.sizing.pod_record import built_pod
from src.tools.sizing.pod_shape import PodShape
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
# The same stand-in for the ladder's top rung (K-32's 3 mm sheet, whose inset ribs once failed the kerf). Task 17a
# (Task 16): measured on the synthetic flat g1_hand kit (`pod_fixtures`, its pinned inputs, at its balanced station;
# `dbox_3mm_stand_in_kit_inputs`), the factor takes the 1.5 mm sheet at 0.55, 2 mm at 0.50, 2.5 mm at 0.45 / 0.42 and
# the 3 mm sheet at 0.40 / 0.38 / 0.36 (then 2 mm at 0.34, the ladder restarting on a thicker root); the kit is cut at
# 0.38 with or without its contents. On g1's own flat wing no factor reaches 3 mm (0.535: 2.5 mm; 0.53: refused). The
# round g1_hand's 0.58 retired with the round kit. Test-scoped: the product's settings are unchanged.
DBOX_3MM_STAND_IN_SHEAR_MODULUS_FACTOR: float = 0.38
DBOX_3MM_STAND_IN_SETTINGS: FabricationSettings = DEFAULT_FABRICATION.model_copy(update={
    "carbon_shear_modulus_pa": DEFAULT_FABRICATION.carbon_shear_modulus_pa * DBOX_3MM_STAND_IN_SHEAR_MODULUS_FACTOR})


def _synthetic_aero(layout: AircraftLayout, np_offset_mac: float = 0.25) -> AeroStabilityOutput:
    """Stand-in for VSPAERO so packing can be tested without OpenVSP."""
    return AeroStabilityOutput(
        cl0=0.3, cl_alpha_per_rad=5.0, cd0=0.03, ld_cruise=15.0, cm_alpha_per_rad=-1.2, cn_beta_per_rad=0.08,
        cl_beta_per_rad=-0.05, cl_delta_a_per_rad=0.2, cm_delta_e_per_rad=-1.0, cn_delta_r_per_rad=-0.05,
        x_np_m=layout.wing.x_ac_m + np_offset_mac * layout.wing.mac_m,
    )


def _fitted_layout(sizing: SizingOutput, bom: SelectedBOM, station: float = 0.30,
                   with_propeller: bool = False) -> AircraftLayout:
    """The pod as build.py sizes it; `with_propeller` places the BOM's propeller (a boom-end pusher needs it). A flat
    pod is the kit pod search's own."""
    propeller: float = bom.cruise_propeller.diameter_m if with_propeller else 0.0
    closed = built_pod(sizing)
    if closed is not None and not closed.is_round and station == DEFAULT_WING_STATION:
        # Task 16: a flat design as the closure closed it: its built pod and the joint seated there, as its kit
        from src.tools.fabrication.kit_gate import default_station_layout  # noqa: PLC0415
        return default_station_layout(sizing, bom, closed)  # with the parts list's propeller, as the closure's kit
    found: PodShape = kit_pod(sizing, bom).pod
    if not found.is_round:
        return layout_from_sizing(sizing, station, found, propeller_diameter_m=propeller)
    diameter: float = max(sizing.fuselage_diameter_m, found.width_m)  # as build.py sizes it
    return layout_from_sizing(sizing, station,
                              PodShape.round_pod(diameter,
                                                 components.required_fuselage_length_m(sizing, bom, diameter)),
                              propeller_diameter_m=propeller)


def fitted_layout(sizing: SizingOutput, bom: SelectedBOM, with_propeller: bool = False) -> AircraftLayout:
    """The pod as the pipeline builds it (the kit-grown diameter) at the default test station: the public entry for
    tests that need the built pod."""
    return _fitted_layout(sizing, bom, with_propeller=with_propeller)


def _placed_with_battery(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                         settings: FabricationSettings,
                         keep_clear: tuple[PlacedComponent, ...] = ()) -> tuple[PlacedComponent, ...]:
    """(payload, cruise motor, test battery): the battery at the wing socket's station first, then the payload where
    the kit can take it, clear of that battery and of `keep_clear` (`kit_gate.clear_payload`)."""
    battery = _test_battery(layout).at_x(socket_axis_m(layout, 0.0)[0])
    motor = components.cruise_motor(bom, layout)
    others = (battery, *keep_clear)
    return clear_payload(sizing, bom, layout, (motor, *others), others, settings), motor, battery


def real_components(designs: dict, case: str, layout: AircraftLayout,
                    keep_clear: tuple[PlacedComponent, ...] = ()) -> tuple[PlacedComponent, ...]:
    """The reference design's payload and cruise motor, and the test battery at the wing socket's station (the
    payload kept clear of it and of a test's own `keep_clear` parts)."""
    sizing, bom = designs[case]
    if not layout.pod.is_round and not keep_clear:  # Task 16: a flat kit's parts as the closure places them
        from src.tools.fabrication.kit_gate import default_station_parts  # noqa: PLC0415
        return tuple(default_station_parts(sizing, bom, layout, DEFAULT_FABRICATION))
    return _placed_with_battery(sizing, bom, layout, DEFAULT_FABRICATION, keep_clear)


SLIVER_M: float = 0.004


def _synthetic_oml(layout: AircraftLayout, path: Path) -> Path:
    """A straight pod of the full section and a wing slab, exported in metres like OpenVSP's trimmed STEP. The tail
    panels and the tail boom are only slivers, enough for the loader to find them: whole ones would move the shell
    model's mass, which many tests rely on."""
    pod = layout.pod
    if pod.is_round:
        fus = bd.Pos(pod.length_m / 2, 0, 0) * bd.Rot(0, 90, 0) * bd.Cylinder(pod.width_m / 2, pod.length_m)
    else:
        box = bd.Pos(pod.length_m / 2, 0, 0) * bd.Box(pod.length_m, pod.width_m, pod.height_m)
        fus = bd.fillet(box.edges().filter_by(bd.Axis.X), pod.corner_radius_m)
    w = layout.wing
    wing = bd.Pos(w.x_le_root_m + w.root_chord_m / 2, 0, w.z_root_m) * bd.Box(
        w.root_chord_m, 2 * w.semi_span_m, 0.1 * w.root_chord_m)
    oml = fus + wing
    for body in (*_tail_slivers(layout), *_boom_slivers(layout)):
        oml = oml + body
    bd.export_step(oml, str(path), unit=bd.Unit.M)
    return path


def _tail_slivers(layout: AircraftLayout) -> list[bd.Shape]:
    """A narrow piece of each tail panel, round its mid-span and 30 % chord."""
    pieces = []
    for surface in layout.tail_surfaces:
        plan, half = surface.planform, surface.planform.semi_span_m / 2
        piece = bd.Pos(plan.x_le_at(half) + 0.30 * plan.chord_at(half), half, 0.0) * bd.Box(
            SLIVER_M, SLIVER_M, 0.1 * plan.chord_at(half))
        right = bd.Pos(0.0, 0.0, plan.z_root_m) * bd.Rot(surface.dihedral_deg, 0.0, 0.0) * piece
        pieces += [right, right.mirror(bd.Plane.XZ)] if plan.is_symmetric else [right]
    return pieces


def _boom_slivers(layout: AircraftLayout) -> list[bd.Shape]:
    """A short piece of the boom's underside, a tenth of its length behind the pod, or at the end of a shorter one."""
    boom = layout.tail_boom
    if boom is None:
        return []
    x = min(max(layout.pod.length_m, boom.x_start_m) + 0.10 * boom.length_m, boom.x_end_m - SLIVER_M / 2)
    return [bd.Pos(x, boom.y_m, boom.z_m - 0.85 * boom.diameter_m / 2) * bd.Box(SLIVER_M, SLIVER_M, SLIVER_M)]


def tail_slabs(layout: AircraftLayout) -> dict[str, bd.Shape]:
    """Each tail panel as a slab of its root chord, a tenth as thick, standing at its true dihedral."""
    slabs = {}
    for surface in layout.tail_surfaces:
        plan, name = surface.planform, surface.name.replace("_", " ")
        slab = bd.Pos(plan.x_le_root_m + plan.root_chord_m / 2, plan.semi_span_m / 2, 0.0) * bd.Box(
            plan.root_chord_m, plan.semi_span_m, 0.1 * plan.root_chord_m)
        right = bd.Pos(0.0, 0.0, plan.z_root_m) * bd.Rot(surface.dihedral_deg, 0.0, 0.0) * slab
        slabs[f"right {name}" if plan.is_symmetric else name] = right
        if plan.is_symmetric:
            slabs[f"left {name}"] = right.mirror(bd.Plane.XZ)
    return slabs


def boom_rods(layout: AircraftLayout) -> dict[str, bd.Shape]:
    boom = layout.tail_boom
    if boom is None:
        return {}
    middle = bd.Pos((boom.x_start_m + boom.x_end_m) / 2, boom.y_m, boom.z_m)
    return {"tail boom": middle * bd.Rot(0, 90, 0) * bd.Cylinder(boom.diameter_m / 2, boom.length_m)}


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
    from src.tools.fabrication.kit import KitUnavailable  # noqa: PLC0415
    from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: PLC0415

    req = epp_requirements(layout_name, **overrides)
    sizing = size_aircraft(req, None if gust_rating_ms is None else {GUST_RATING_KEY: gust_rating_ms})
    bom = select_bom(catalog, component_needs(sizing, req))
    layout = _fitted_layout(sizing, bom, with_propeller=True)  # the pod as built (widened for the components)
    placed = _placed_with_battery(sizing, bom, layout, settings)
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


# ---- moved from tests/test_aero_cad.py when it was split (Task 17 review; shared by its three parts) ---
def _coeffs(alpha: float, beta: float = 0.0, d_cmx: float = 0.0, d_cmy: float = 0.0, d_cmz: float = 0.0,
            d_cl: float = 0.0) -> stability.AeroCoefficients:
    cl: float = 0.4 + 0.09 * alpha + d_cl
    return stability.AeroCoefficients(
        alpha_deg=alpha, beta_deg=beta, cl=cl, cdi=0.04 * cl**2,
        cmx=0.001 + d_cmx, cmy=0.05 - 0.02 * alpha + d_cmy, cmz=0.0 + d_cmz,
    )


def _cases(**overrides: stability.AeroCoefficients) -> stability.VspaeroCases:
    base = dict(
        sweep=tuple(_coeffs(a) for a in (-4.0, 0.0, 4.0, 8.0, 12.0)),
        beta=_coeffs(0.0, beta=5.0, d_cmx=0.005, d_cmz=-0.01),
        aileron=_coeffs(0.0, d_cmx=0.04),
        elevator=_coeffs(0.0, d_cmy=-0.06, d_cl=0.01),
        rudder=_coeffs(0.0, d_cmz=-0.02),
        deflection_deg=10.0,
    )
    return stability.VspaeroCases(**{**base, **overrides})



def _synthetic_analyser(tmp_path: Path, np_offset_mac: float = 0.25):
    def analyse(layout: AircraftLayout) -> build.OmlAnalysis:
        step = _synthetic_oml(layout, tmp_path / f"oml_{layout.wing_station:.4f}.step")
        return build.OmlAnalysis(_synthetic_aero(layout, np_offset_mac), tmp_path / "oml.vsp3", step)
    return analyse



# Task 7 (K-40..K-42): the packer's warnings wrap the kit's own refusals (tests/test_fabrication_kit.py).
# Fix round 2 (K-45): the wing bolt is searched with the pin; no pair passes in g2's or the g2 V-tail's root doubler.
# Task 7 (K-47): the refusal flattened to "WR-01: <bolt reason>; pin: <pin reason>".
G2_BALANCED_REFUSAL = "No laser kit: " + (
    "WR-01: the best wing bolt, M3 at 35 % chord (M3 to M5, then M2.5 at 27.5 to 50 % searched), passes; pin: no "
    "station from 70 % to 20 % chord passes, the best, 70 % chord, gives e/d 1.49 (anti-rotation pin hole edge "
    "distance 9.7 mm < 16.3 mm (e/d 1.49 < 2.5, ANC-18 2.9050)); the 2 mm fallback pin rod was tried too")
# Task 6 (Task 17 re-pin): e/d 1.50 -> 1.49, the R31 pin takes the gust; master merge: Task 11c's wording (the M2.5
# fallback bolt searched, the 2 mm fallback pin rod tried) with the gust's e/d
# Task 7 (K-47): the refusal flattened to "WR-01: <bolt reason>; pin: <pin reason>".
# Task 6 (Task 17 re-pin): under the V_C gust saved g2_vtail is refused at its socket before WR-01's
# pin
# The kit's own socket refusal (tests/test_fabrication_kit_vtail.py); the packer wraps it. Task 18 (pod rule): the pod
# search now settles where the socket check starts, where only the 28x24 root is tried; was the 24x20 lead with the
# "other roots tried" wrapper, read on the near-cap pod
G2_VTAIL_SOCKET_REFUSAL = (
    "no stock tube can sleeve the 28 mm spar tube as a fuselage socket and carry the 445 N·m centreline moment (the "
    "28 mm root carries bonded inserts)")
G2_VTAIL_PACK_REFUSAL = "No laser kit: " + G2_VTAIL_SOCKET_REFUSAL


def _pack(designs: dict, case: str, out_dir: Path) -> cad_packer.PackingResult:
    sizing, bom = designs[case]
    lay = _fitted_layout(sizing, bom)
    return cad_packer.pack_layout(sizing, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, out_dir / "oml.step"))


# ---- moved from tests/test_fabrication_kit.py when it was split (Task 17 review; shared by its parts and others) ---
def _placed(kit_designs, case: str, layout):
    return (*real_components(kit_designs, case, layout), *components.vtol_motors(kit_designs[case][1], layout))


def _build(kit_designs, inputs, case: str):
    layout, airfoil = inputs[0], inputs[1]
    return build_kit(kit_designs[case][0], layout, airfoil, _placed(kit_designs, case, layout), DEFAULT_FABRICATION)
