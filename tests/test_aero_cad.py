"""Milestone 3 acceptance tests: OpenVSP OML + VSPAERO derivatives, Build123d structure, CG packing, inertia.

Pure-Python / Build123d tests run anywhere. The end-to-end OpenVSP tests need the Docker toolchain:
    docker compose run --rm isr-forge xvfb-run -a pytest tests/test_aero_cad.py
"""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

build123d = pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.tools.aero_cad import (build, cad_packer, clearance, components, mass_properties, placed, stability,  # noqa: E402
                                sliders, structure)
from src.tools.aero_cad.airfoil_geometry import camber_at, load_airfoil, write_selig_dat  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.electrical.avionics_set import airspeed_allowance_kg  # noqa: E402
from src.tools.electrical import placement  # noqa: E402
from src.tools.electrical.placement import SYSTEMS_ITEM, WIRING_ITEM  # noqa: E402
from src.tools.electrical.wiring import WIRING_ITEM_PREFIX  # noqa: E402
from src.tools.fabrication.kit_mass import residual_gear_item  # noqa: E402
from src.tools.fabrication.kit_pod import kit_pod  # noqa: E402
from src.tools.gear import GearGeometry  # noqa: E402
from src.tools.sizing.layouts import TAILED_BAND  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import CASES, saved_kit_design  # noqa: E402
from tests.sizing_helpers import sizing_output_gear  # noqa: E402
from tests.cad_helpers import _cases, _coeffs, _synthetic_analyser  # noqa: E402
from src.schemas.state import NO_KIT_PREFIX  # noqa: E402
from src.tools.fabrication.round_pod_kit import round_pod_text, without_lead  # noqa: E402
from src.tools.sizing.pod_pass import ROUND_FOR_BOOMS  # noqa: E402

DEG: float = math.pi / 180.0


# ---------------------------------------------------------------------------------------- airfoils ---
def test_airfoil_thickness_and_camber() -> None:
    naca = load_airfoil("naca4415")
    assert naca.thickness_ratio == pytest.approx(0.15, abs=0.005)
    assert camber_at(naca, 0.4) == pytest.approx(0.04, abs=0.005)


def test_camber_is_memoised_per_airfoil_and_station() -> None:
    """K-46 (kit-fix Task 7): the mean line is looked up tens of thousands of times at a handful of stations per kit;
    each lookup used to rebuild the AeroSandbox airfoil. The answer is unchanged, the second ask is a cache hit."""
    naca = load_airfoil("naca4415")
    camber_at.cache_clear()
    first = camber_at(naca, 0.37)
    assert camber_at(naca, 0.37) == first == pytest.approx(float(naca.to_asb().local_camber(0.37)), abs=1e-15)
    assert camber_at.cache_info().hits == 1


def test_selig_dat_round_trip(tmp_path: Path) -> None:
    shape = load_airfoil("sd7037")
    path = write_selig_dat(shape, tmp_path / "sd7037.dat")
    lines = path.read_text().splitlines()
    assert lines[0] == "sd7037"
    assert len(lines) - 1 == len(shape.coordinates)
    assert tuple(map(float, lines[1].split())) == pytest.approx(shape.coordinates[0], abs=1e-6)


# ------------------------------------------------------------------------------------------ layout ---
@pytest.mark.parametrize("case", ["g1", "g2", "g3"])
def test_layout_reproduces_sizing_geometry(case: str, designs: dict) -> None:
    sizing, _ = designs[case]
    lay = layout_from_sizing(sizing)
    assert lay.wing.area_m2 == pytest.approx(sizing.wing_area_m2, rel=1e-9)
    assert 2 * lay.wing.semi_span_m == pytest.approx(sizing.wingspan_m, rel=1e-9)
    assert lay.htail.area_m2 == pytest.approx(sizing.horizontal_tail_area_m2, rel=1e-9)
    assert lay.vtail.area_m2 == pytest.approx(sizing.vertical_tail_area_m2, rel=1e-9)
    assert lay.htail.x_ac_m - lay.wing.x_ac_m == pytest.approx(sizing.tail_arm_m, rel=1e-9)
    assert lay.vtail.x_ac_m - lay.wing.x_ac_m == pytest.approx(sizing.tail_arm_m, rel=1e-9)


def test_tapered_mac_formula(designs: dict) -> None:
    lay = layout_from_sizing(designs["g1"][0])
    lam = lay.wing.taper_ratio
    assert lay.wing.mac_m == pytest.approx(2 / 3 * lay.wing.root_chord_m * (1 + lam + lam**2) / (1 + lam))


def test_quadplane_rotors_clear_fuselage_and_wing(designs: dict) -> None:
    sizing, _ = designs["g2"]
    lay = layout_from_sizing(sizing)
    r: float = lay.rotor_diameter_m / 2
    assert len(lay.rotor_positions) == 4 and len(lay.vtol_booms) == 2
    wing_te: float = lay.wing.x_le_root_m + lay.wing.root_chord_m
    for x, y, _ in lay.rotor_positions:
        assert abs(y) - r >= lay.fuselage_diameter_m / 2
        assert x + r <= lay.wing.x_le_root_m or x - r >= wing_te
    centroid_x = sum(p[0] for p in lay.rotor_positions) / 4
    assert centroid_x == pytest.approx(lay.wing.x_ac_m, rel=1e-9)  # hover thrust centred near the CG


def test_fixed_wing_has_no_rotors(designs: dict) -> None:
    lay = layout_from_sizing(designs["g1"][0])
    assert lay.rotor_positions == () and lay.vtol_booms == ()
    assert lay.tail_boom is not None


@pytest.mark.parametrize("station", [0.0, 0.95])
def test_layout_rejects_unphysical_wing_station(station: float, designs: dict) -> None:
    with pytest.raises(ValueError, match="wing_station"):
        layout_from_sizing(designs["g1"][0], wing_station=station)


# --------------------------------------------------------------------------------- stability math ---

def test_derivatives_from_synthetic_vspaero(g1_layout: AircraftLayout) -> None:
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    out = stability.derive_stability(_cases(), ref, g1_layout, cd0=0.03, cl_cruise=0.6)
    fus_cm: float = stability.fuselage_cm_alpha_per_rad(g1_layout, ref)
    fus_cn: float = stability.fuselage_cn_beta_per_rad(g1_layout, ref)
    assert out.cl0 == pytest.approx(0.4)
    assert out.cl_alpha_per_rad == pytest.approx(0.09 / DEG)
    assert out.cm_alpha_per_rad == pytest.approx(-0.02 / DEG + fus_cm)
    # body axes: Cn = -CMz, Cl = -CMx (VSPAERO geometry axes are x-aft, z-up)
    assert out.cn_beta_per_rad == pytest.approx(0.01 / (5 * DEG) + fus_cn)
    assert out.cl_beta_per_rad == pytest.approx(-0.005 / (5 * DEG))
    assert out.cl_delta_a_per_rad == pytest.approx(0.04 / (10 * DEG))  # convention: right roll > 0
    assert out.cm_delta_e_per_rad == pytest.approx(-0.06 / (10 * DEG))
    assert out.cn_delta_r_per_rad == pytest.approx(-0.02 / (10 * DEG))  # convention: TE-left rudder < 0
    # VLM k = 0.04 plus Kroo's viscous lift-dependent drag 0.38 x CD0
    assert out.induced_drag_factor == pytest.approx(0.04 + 0.38 * 0.03)
    assert out.ld_cruise == pytest.approx(0.6 / (0.03 + (0.04 + 0.38 * 0.03) * 0.36))
    assert out.x_np_m == pytest.approx(0.6 - out.cm_alpha_per_rad / out.cl_alpha_per_rad * 0.3)


def test_tractor_control_surfaces_record_all_four_coefficients(g1_layout: AircraftLayout) -> None:
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    out = stability.derive_stability(_cases(), ref, g1_layout, cd0=0.03, cl_cruise=0.6)
    by_name = {s.name: s for s in out.control_surfaces}
    assert [s.name for s in out.control_surfaces] == ["aileron", "elevator", "rudder"]
    step = 10 * DEG
    assert by_name["aileron"].cl_roll_per_rad == pytest.approx(out.cl_delta_a_per_rad)
    assert by_name["elevator"].cm_per_rad == pytest.approx(out.cm_delta_e_per_rad)
    assert by_name["rudder"].cn_per_rad == pytest.approx(out.cn_delta_r_per_rad)
    assert by_name["elevator"].cl_per_rad == pytest.approx(0.01 / step)
    assert by_name["aileron"].cm_per_rad == pytest.approx(0.0) and by_name["rudder"].cl_roll_per_rad == pytest.approx(0.0)


def test_fuselage_is_destabilising(g1_layout: AircraftLayout) -> None:
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    assert stability.fuselage_cm_alpha_per_rad(g1_layout, ref) > 0
    assert stability.fuselage_cn_beta_per_rad(g1_layout, ref) < 0


def test_symmetric_aileron_deflection_is_rejected(g1_layout: AircraftLayout) -> None:
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    bad = _cases(aileron=_coeffs(0.0, d_cl=0.2, d_cmx=0.0001))  # flap-like response: mirror gain wrong
    with pytest.raises(stability.AeroAnalysisError, match="aileron"):
        stability.derive_stability(bad, ref, g1_layout, cd0=0.03, cl_cruise=0.6)


def test_non_lifting_geometry_is_rejected(g1_layout: AircraftLayout) -> None:
    ref = stability.ReferenceGeometry(sref_m2=0.8, cref_m=0.3, bref_m=2.0, x_ref_m=0.6)
    flat = tuple(stability.AeroCoefficients(a, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0) for a in (-4.0, 0.0, 4.0, 8.0, 12.0))
    with pytest.raises(stability.AeroAnalysisError, match="lift-curve slope"):
        stability.derive_stability(_cases(sweep=flat), ref, g1_layout, cd0=0.03, cl_cruise=0.6)


def test_cruise_lift_coefficient() -> None:
    assert stability.cruise_lift_coefficient(10.0, 1.2, 20.0, 1.0) == pytest.approx(2 * 10 * 9.80665 / (1.2 * 400))


# ---------------------------------------------------------------------------------------- structure ---
def test_rib_stations_every_twenty_centimetres(g1_layout: AircraftLayout) -> None:
    stations = structure.rib_stations(g1_layout)
    assert stations[0] == pytest.approx(g1_layout.fuselage_diameter_m / 2)
    assert np.allclose(np.diff(stations), structure.RIB_PITCH_M)
    assert stations[-1] <= g1_layout.wing.semi_span_m


def test_spar_cutout_follows_srs_rule() -> None:
    assert structure.spar_diameter_m(chord_m=0.3, thickness_ratio=0.12) == pytest.approx(0.08 * 0.036)


def test_ribs_are_airfoil_profiles_pierced_by_spar(g1_layout: AircraftLayout) -> None:
    shape = load_airfoil(g1_layout.airfoil)
    wing = structure.build_wing_structure(g1_layout, shape)
    stations = structure.rib_stations(g1_layout)
    assert len(wing.ribs) == 2 * len(stations)
    assert len(wing.spars) == 2
    y: float = stations[0]
    chord: float = g1_layout.wing.chord_at(y)
    xs, zs = np.array(shape.coordinates).T * chord
    profile_area: float = 0.5 * abs(np.dot(xs, np.roll(zs, 1)) - np.dot(zs, np.roll(xs, 1)))
    hole: float = math.pi * (structure.spar_diameter_m(chord, shape.thickness_ratio) / 2) ** 2
    assert wing.ribs[0].volume == pytest.approx((profile_area - hole) * structure.RIB_THICKNESS_M, rel=1e-4)
    assert wing.rib_mass_kg > 0 and wing.spar_mass_kg > 0


def test_spar_fits_every_rib_cutout(g1_layout: AircraftLayout) -> None:
    wing = structure.build_wing_structure(g1_layout, load_airfoil(g1_layout.airfoil))
    for rib in wing.ribs:
        for spar in wing.spars:
            assert cad_packer.overlap_volume_m3(rib, spar) == pytest.approx(0.0, abs=1e-12)


# ------------------------------------------------------------------------------- mass properties ---
def test_box_inertia_matches_closed_form() -> None:
    item = mass_properties.box_item("b", 6.0, (0.0, 0.0, 0.0), (1.0, 2.0, 3.0))
    assert np.allclose(np.diag(item.inertia_kgm2), [0.5 * 13, 0.5 * 10, 0.5 * 5])


def test_occ_solid_inertia_matches_box_item() -> None:
    bd = build123d
    solid = bd.Pos(1.0, 2.0, 3.0) * bd.Box(0.4, 0.2, 0.1)
    occ = mass_properties.combine([mass_properties.solid_item("s", solid, density=1000.0)])
    ref = mass_properties.combine([mass_properties.box_item("b", 8.0, (1.0, 2.0, 3.0), (0.4, 0.2, 0.1))])
    assert occ.mass_kg == pytest.approx(8.0)
    assert np.allclose(occ.cg_m, (1.0, 2.0, 3.0))
    assert np.allclose(occ.inertia_kgm2, ref.inertia_kgm2)


def test_product_of_inertia_convention() -> None:
    items = [mass_properties.point_item("a", 1.0, (1.0, 0.0, 1.0)), mass_properties.point_item("b", 1.0, (-1.0, 0.0, -1.0))]
    props = mass_properties.combine(items)
    ixx, iyy, izz, ixz = mass_properties.body_inertia(props)
    assert (ixx, iyy, izz) == pytest.approx((2.0, 4.0, 2.0))
    assert ixz == pytest.approx(2.0)  # +sum(m x z); equal in CAD (x aft, z up) and body (x fwd, z down)
    assert props.inertia_kgm2[0][2] == pytest.approx(-2.0)  # tensor element


def test_shell_item_mass_is_area_times_areal_density() -> None:
    box = build123d.Box(1.0, 1.0, 1.0)
    item = mass_properties.shell_item("skin", box, areal_density=2.0)
    assert item.mass_kg == pytest.approx(12.0)


def test_positive_definite_check() -> None:
    assert mass_properties.is_positive_definite(np.diag([1.0, 2.0, 3.0]))
    assert not mass_properties.is_positive_definite(np.diag([1.0, 0.0, 3.0]))


# ------------------------------------------------------------------------------------- packaging ---
def test_collision_counter() -> None:
    a = cad_packer.PlacedComponent("a", "box", 1.0, (0.2, 0.1, 0.1), (0.0, 0.0, 0.0))
    overlapping = cad_packer.PlacedComponent("b", "box", 1.0, (0.2, 0.1, 0.1), (0.1, 0.0, 0.0))
    touching = cad_packer.PlacedComponent("c", "cylinder", 1.0, (0.2, 0.1, 0.1), (0.2, 0.0, 0.0))
    assert cad_packer.count_collisions((a, overlapping)) == 1
    assert cad_packer.count_collisions((a, touching)) == 0


# Kit-fix ruling K-17 (Task 4 fix round 1): g3 now places its 20 kg booked payload, not the 28 kg catalogue class, at
# the chin; the lighter nose leaves its synthetic search at a packing jump (SM 0.030 at wing station 0.425, 0.352 at
# 0.431; with the class payload it balanced at 0.425, SM 0.095). Recorded, not forced (ledger: G3 is experimental).
# Payload placement Phase A (Task 4): its untyped Custom payload now rides inside, its station solved with the sliders,
# and the synthetic search balances g3 again (SM 0.115): no reference case is left unbalanced.
SYNTHETIC_UNBALANCED_CASES: frozenset[str] = frozenset()
G3_JUMP_STATIONS: tuple[float, float] = (0.40, 0.45)  # g3 as a chin turret: the search ends between these


@pytest.mark.parametrize("case", ["g1", "g2", "g3"])
def test_balancing_hits_static_margin_without_collisions(case: str, kit_designs: dict, tmp_path: Path) -> None:
    sizing, bom = kit_designs[case]
    design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    result = design.packing
    in_band = TAILED_BAND.minimum <= result.static_margin <= TAILED_BAND.maximum
    assert in_band != (case in SYNTHETIC_UNBALANCED_CASES), result.static_margin
    assert result.collision_count == 0
    names = {c.name for c in result.components}
    assert {"payload", "battery", "cruise_motor"} <= names
    named = {"flight_controller", "power_module", "rc_receiver", "telemetry", "gps"}  # Task 4: the tray, itemised
    assert ("avionics_tray" in names) if bom.gps is None else (named <= names and "avionics_tray" not in names)
    assert (result.kit is not None) == (case == "g1"), result.kit_warning  # R23: no shell fallback
    if case == "g2":  # Task 16: g2 (lift booms) keeps a round pod, which gets no kit (was the WR-01 pin refusal, Task 7)
        assert result.kit_warning == NO_KIT_PREFIX + without_lead(round_pod_text(ROUND_FOR_BOOMS))
    assert ("fuel_tank" in names) == (sizing.propulsion_type == "series_hybrid")


def _as_chin_turret(bom: SelectedBOM) -> SelectedBOM:
    """The BOM with its payload stated external (a Custom stated eo / eo_ir keeps today's chin turret)."""
    turret = bom.built_payload.model_copy(update={"mount": "external"})
    return bom.model_copy(update={"payload_booked" if bom.payload_booked else "payload": turret})


def test_wing_slides_aft_when_battery_cannot_balance(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g3"]  # its 20 kg payload as a chin turret + conformal tank leave no forward battery slot
    # at 0.30 (payload placement Phase A: an untyped Custom rides inside, where g3 balances at 0.30)
    design = build.balance_design(sizing, _as_chin_turret(bom), _synthetic_analyser(tmp_path))
    assert design.iterations > 1
    assert design.layout.wing_station > layout_from_sizing(sizing).wing_station


def test_unbalanceable_design_is_returned_for_the_critic(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g1"]

    def nose_np(layout: AircraftLayout) -> build.OmlAnalysis:
        aero = _synthetic_aero(layout).model_copy(update={"x_np_m": 0.02})  # NP pinned at the nose
        return build.OmlAnalysis(aero, tmp_path / "oml.vsp3", _synthetic_oml(layout, tmp_path / "oml.step"))

    design = build.balance_design(sizing, bom, nose_np)
    assert not design.packing.is_balanced


def test_airframe_mass_round_trips_the_sizing_breakdown() -> None:
    from src.tools.sizing import mass_model as mm
    from src.tools.sizing.layouts import layout_spec

    mtow: float = 20.0
    geom = mm.size_geometry(mtow, 1.0, 12.0, 0.5, 0.04, 1.0, layout_spec("pod_boom_tractor"))
    loads = mm.PropulsionLoads(cruise_motor_power_w=800.0, vtol_total_thrust_n=280.0, generator_power_w=0.0)
    avionics: float = 0.3  # any named-avionics mass (the retired allowance formula is gone)
    booms = mm.sizing_booms(geom, layout_spec("pod_boom_tractor"), rotor_diameter_m=0.4)
    gear = mm.sizing_gear(geom, layout_spec("pod_boom_tractor"), "vertical")
    parts = mm.empty_mass_breakdown(mtow, geom, "quadplane_vtol", loads, avionics, booms, gear, wiring_kg=0.4)
    structural: float = (parts["wing"] + parts["tail"] + parts["fuselage"] + parts["landing_gear"]
                         + parts.get("tail_boom", 0.0) + parts["lift_booms"])
    systems: float = mm.booked_systems_kg(parts, mtow)
    assert systems == pytest.approx(mm.SYSTEMS_FRACTION * mtow + 0.4)
    assert mm.airframe_mass_kg(sum(parts.values()), loads, avionics, systems) == pytest.approx(structural)


def test_as_built_mass_counts_every_part(designs: dict, tmp_path: Path, no_kit: None) -> None:
    sizing, bom = designs["g2"]
    lay = _fitted_layout(sizing, bom)
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, tmp_path / "o.step"))
    airframe: float = cad_packer.sized_airframe_mass_kg(sizing)
    unplaced: float = sum(i.mass_kg for i in result.mass_items  # at the bay, and the routed wiring (Task 5)
                          if i.name in (SYSTEMS_ITEM, WIRING_ITEM) or i.name.startswith(WIRING_ITEM_PREFIX))
    assert unplaced > 0
    assert result.mass.mass_kg == pytest.approx(airframe + sum(c.mass_kg for c in result.components) + unplaced,
                                                rel=1e-9)
    vtol = [c for c in result.components if c.name.startswith("vtol_motor")]
    assert vtol and all(c.mass_kg > bom.vtol_motor.mass_kg + bom.vtol_propeller.mass_kg for c in vtol)  # ESC/mounts
    assert result.shell_areal_density_kg_m2 > 0


def test_part_poking_through_the_skin_is_counted(tmp_path: Path) -> None:
    oml = build123d.Pos(0.5, 0, 0) * build123d.Rot(0, 90, 0) * build123d.Cylinder(0.1, 1.0)
    inside = components.PlacedComponent("in", "box", 1.0, (0.2, 0.1, 0.1), (0.5, 0.0, 0.0))
    outside = components.PlacedComponent("out", "box", 1.0, (0.2, 0.3, 0.1), (0.5, 0.0, 0.0))
    external = components.PlacedComponent("ext", "box", 1.0, (0.2, 0.3, 0.1), (0.5, 0.0, 0.0), is_internal=False)
    assert components.containment_violations((inside, external), oml) == 0
    assert components.containment_violations((outside,), oml) == 1


def test_radial_fit_follows_the_pod_profile(designs: dict) -> None:
    sizing, bom = designs["g2"]
    lay = _fitted_layout(sizing, bom)
    battery, _ = components.sliders(sizing, bom)
    assert components.fits_section(battery.at_x(0.5 * lay.fuselage_length_m), lay)
    assert not components.fits_section(battery.at_x(battery.size_m[0] / 2 + 0.001), lay)  # nose cone


# ------------------------------------------------------------------------------------- a flat pod ---
FLAT_POD = PodShape.flat(0.116, 0.097, 0.680)


def _on_pod(layout: AircraftLayout, pod: PodShape) -> AircraftLayout:
    """`layout` with another pod; the wing, tail and propeller stay where they are."""
    return dataclasses.replace(layout, pod=pod)


def _box(size_m: tuple[float, float, float], center_m: tuple[float, float, float]) -> components.PlacedComponent:
    return components.PlacedComponent("part", "box", 1.0, size_m, center_m)


def test_a_flat_box_fits_a_flat_pod_it_would_not_fit_when_round(g1_layout: AircraftLayout) -> None:
    box = _box((0.10, 0.086, 0.083), (0.34, 0.0, 0.0))
    assert components.fits_section(box, _on_pod(g1_layout, FLAT_POD))
    assert not components.fits_section(box, _on_pod(g1_layout, PodShape.round_pod(0.106, 0.680)))


def test_a_flat_pod_takes_a_box_by_its_width_and_its_height(g1_layout: AircraftLayout) -> None:
    lay = _on_pod(g1_layout, FLAT_POD)
    assert components.fits_section(_box((0.10, 0.100, 0.060), (0.34, 0.0, 0.0)), lay)
    assert not components.fits_section(_box((0.10, 0.060, 0.100), (0.34, 0.0, 0.0)), lay)  # taller than 0.9 x 97 mm
    assert not components.fits_section(_box((0.10, 0.104, 0.087), (0.34, 0.0, 0.0)), lay)  # its corner, not its sides
    assert not components.fits_section(_box((0.10, 0.100, 0.060), (0.06, 0.0, 0.0)), lay)  # in the nose taper


def test_a_hand_launched_chin_turret_is_flush_with_a_flat_pods_belly(designs: dict) -> None:
    sizing, bom = designs["g1"]
    item = placed.chin_payload(bom, _on_pod(layout_from_sizing(sizing), FLAT_POD), hand_launched=True)
    assert item.center_m[2] - item.size_m[2] / 2 == pytest.approx(-0.097 / 2)


def test_a_flat_pods_tank_is_a_box_holding_the_same_fuel(designs: dict) -> None:
    sizing, bom = designs["g3"]
    round_lay = layout_from_sizing(sizing)
    flat = PodShape.flat(0.60, 0.45, round_lay.pod.length_m)
    cylinder, _ = components.hybrid_parts(sizing, bom, round_lay, 1.5)
    tank, generator = components.hybrid_parts(sizing, bom, _on_pod(round_lay, flat), 1.5)
    assert (cylinder.kind, tank.kind) == ("cylinder", "box")
    assert tank.size_m[1:] == pytest.approx((0.80 * 0.60, 0.80 * 0.45))
    assert tank.solid().volume == pytest.approx(cylinder.solid().volume)
    assert tank.mass_kg == cylinder.mass_kg and tank.center_m[0] == 1.5
    assert generator.x_min == pytest.approx(tank.x_max + components.COMPONENT_GAP_M)


def test_only_parts_inside_a_flat_pods_width_and_height_block_the_sliders(g1_layout: AircraftLayout) -> None:
    lay = _on_pod(g1_layout, FLAT_POD)  # half width 58 mm, half height 48.5 mm; equivalent radius 59.6 mm
    side, size = 0.010, (0.02, 0.02, 0.02)
    assert sliders.reaches_into_pod(_box(size, (0.34, 0.0, 0.0485 + side - 0.001)), lay)
    assert not sliders.reaches_into_pod(_box(size, (0.34, 0.0, 0.0485 + side + 0.001)), lay)  # stands on the top
    assert sliders.reaches_into_pod(_box(size, (0.34, 0.057, 0.0)), lay)
    assert not sliders.reaches_into_pod(_box(size, (0.34, 0.059, 0.0)), lay)


def test_ribs_start_at_a_flat_pods_side(g1_layout: AircraftLayout) -> None:
    assert structure.rib_stations(_on_pod(g1_layout, FLAT_POD))[0] == 0.116 / 2


def test_the_belly_line_is_a_flat_pods_underside(g1_layout: AircraftLayout) -> None:
    """At equal length and width, a pod 20 mm shallower has its underside 10 mm higher, so the tip is that much less
    above it (the lowest belly point is on the constant section; the pitch scales it by its cosine)."""
    gearless = GearGeometry("none", (), 0.0)
    pod = g1_layout.pod
    deep, shallow = (PodShape.flat(pod.width_m, pod.width_m - cut, pod.length_m) for cut in (0.0, 0.020))
    tip = [clearance.prop_clearance(dataclasses.replace(_on_pod(g1_layout, p), tail_booms=()), gearless, "hand").belly_m
           for p in (deep, shallow)]
    assert tip[0] - tip[1] == pytest.approx(0.010 * math.cos(math.radians(clearance.BELLY_LANDING_PITCH_DEG)))


def test_a_flat_pods_residual_gear_is_spread_over_a_box(round_designs: dict) -> None:
    sizing, _ = round_designs["g1"]
    gear, lay = sizing_output_gear(sizing), layout_from_sizing(sizing)
    round_item, item = (residual_gear_item(sizing, layout, gear) for layout in (lay, _on_pod(lay, FLAT_POD)))
    assert item.mass_kg == round_item.mass_kg and item.cg_m == (0.34, 0.0, 0.0)
    assert item == mass_properties.box_item(item.name, item.mass_kg, item.cg_m, (0.680, 0.116, 0.097))


def test_pod_is_widened_to_house_the_cots_parts(round_designs: dict) -> None:
    """A round pod widened past its fineness ratio (a flat one is sized on its contents: `test_pod_contents`). Task 16:
    on g2, whose parts need 235.7 mm against its 223.0 mm fineness-ratio pod (round g1 at its levers' end, the case
    before, now needs less than its pod: 105.9 against 115.3 mm). A round pod gets no kit, so nothing widens it further
    for one: the R23 widening so the battery passes under the round kit's wing box went with the round kit."""
    sizing, bom = round_designs["g2"]
    required: float = components.required_fuselage_diameter_m(sizing, bom)
    assert required > sizing.fuselage_diameter_m
    built_m: float = kit_pod(sizing, bom).pod.width_m
    assert built_m == pytest.approx(required)
    assert _fitted_layout(sizing, bom).fuselage_diameter_m == pytest.approx(built_m)


def test_pod_is_lengthened_to_hold_the_hybrid_stack(designs: dict) -> None:
    sizing, bom = designs["g3"]  # battery + tray + tank + generator overflow the sized 3.1 m pod
    lay = _fitted_layout(sizing, bom)
    assert lay.fuselage_length_m > sizing.fuselage_length_m
    assert layout_from_sizing(sizing).fuselage_length_m == pytest.approx(sizing.fuselage_length_m)


def test_part_through_a_boom_is_a_collision(designs: dict) -> None:
    sizing, bom = designs["g1"]
    lay = _fitted_layout(sizing, bom)
    booms = components.boom_obstacles(lay)
    boom = booms[0]
    blocking = components.PlacedComponent("x", "box", 1.0, (0.05, 0.05, 0.05), boom.center_m)
    assert components.count_collisions((blocking,), booms) == 1


def test_open_oml_surface_is_rejected(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g1"]
    lay = _fitted_layout(sizing, bom)
    open_shell = tmp_path / "open.step"
    build123d.export_step(build123d.Box(1, 1, 1).faces()[0], str(open_shell), unit=build123d.Unit.M)
    with pytest.raises(cad_packer.CADPackingError, match="not watertight"):
        cad_packer.pack_layout(sizing, bom, _synthetic_aero(lay), lay, open_shell)


def test_search_does_not_extrapolate_across_a_packing_jump(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g3"]  # battery flips fore/aft of the tank as the wing moves
    # K-17: with its payload as the chin turret (Phase A puts an untyped Custom inside, where g3 balances) the jump
    # straddles the band; the search brackets it instead of extrapolating past it, stays within its budget and
    # reports the design unbalanced
    design = build.balance_design(sizing, _as_chin_turret(bom), _synthetic_analyser(tmp_path))
    assert not design.packing.is_balanced
    assert G3_JUMP_STATIONS[0] < design.layout.wing_station < G3_JUMP_STATIONS[1]
    assert design.total_iterations <= build.MAX_BALANCE_ITERATIONS

def test_fuel_tank_centroid_sits_on_neutral_point(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g3"]
    lay = _fitted_layout(sizing, bom)
    aero = _synthetic_aero(lay)
    result = cad_packer.pack_layout(sizing, bom, aero, lay, _synthetic_oml(lay, tmp_path / "oml.step"))
    tank = next(c for c in result.components if c.name == "fuel_tank")
    assert tank.center_m[0] == pytest.approx(aero.x_np_m)


def test_unreachable_margin_is_reported_not_hidden(designs: dict, tmp_path: Path) -> None:
    sizing, bom = designs["g1"]
    lay = _fitted_layout(sizing, bom)
    aero = _synthetic_aero(lay, np_offset_mac=-1.0)  # NP ahead of anything the battery can balance
    result = cad_packer.pack_layout(sizing, bom, aero, lay, _synthetic_oml(lay, tmp_path / "oml.step"))
    assert result.static_margin < TAILED_BAND.minimum
    assert not result.is_balanced


def test_sized_airframe_excludes_propulsion_and_systems(designs: dict) -> None:
    sizing, _ = designs["g2"]
    airframe: float = cad_packer.sized_airframe_mass_kg(sizing)
    assert 0 < airframe < sizing.empty_mass_kg


def test_airframe_lighter_than_ribs_and_spars_raises(designs: dict, tmp_path: Path, no_kit: None) -> None:
    sizing, bom = designs["g1"]
    lay = _fitted_layout(sizing, bom)
    starved = sizing.model_copy(update={"empty_mass_kg": 0.01})
    with pytest.raises(cad_packer.CADPackingError, match="no mass left for the airframe"):
        cad_packer.pack_layout(starved, bom, _synthetic_aero(lay), lay, _synthetic_oml(lay, tmp_path / "oml.step"))


def test_pack_aircraft_exports_assembly(round_designs: dict, tmp_path: Path, no_kit: None) -> None:
    """On the round g1, whose packed propeller is the layout's (a blunt nose's stands 7 mm ahead of its layout's: the
    plan's notes, Task 13b)."""
    sizing, bom = round_designs["g1"]
    lay = _fitted_layout(sizing, bom)
    oml = _synthetic_oml(lay, tmp_path / "oml.step")
    art = cad_packer.pack_aircraft(sizing, bom, _synthetic_aero(lay), lay, tmp_path / "oml.vsp3", oml, tmp_path)
    assembly = Path(art.assembly_step_path)
    assert assembly.exists() and assembly.stat().st_size > 0
    assert art.viewer_model_path is not None and Path(art.viewer_model_path).name == "viewer_model.json"
    assert Path(art.viewer_model_path).stat().st_size > 0
    reloaded = build123d.import_step(str(assembly))
    assert len(reloaded.solids()) >= 2 * len(structure.rib_stations(lay)) + 4
    tensor = np.array([[art.ixx_kgm2, 0, -art.ixz_kgm2], [0, art.iyy_kgm2, 0], [-art.ixz_kgm2, 0, art.izz_kgm2]])
    assert mass_properties.is_positive_definite(tensor)
    assert (art.propeller_x_m, art.propeller_z_m) == (lay.propeller.x_m, lay.propeller.z_m)  # the flight model's


# ------------------------------------------------------------------ end-to-end (Docker toolchain) ---
@pytest.fixture(scope="module", params=["g1", "g2", "g3"])
def built(request: pytest.FixtureRequest, lever_end_designs: dict, tmp_path_factory: pytest.TempPathFactory):
    """Task 18 (coordinator ruling): g1 at its capacity levers' end (root x1.06, `LEVER_END_KNOBS`), where its kit
    builds under the V_C gust; at its default knobs it has no kit (task18-logs/trail_probe_head.log)."""
    pytest.importorskip("openvsp")
    from src.tools.aero_cad.build import build_aero_cad

    sizing, bom = lever_end_designs[request.param]
    out_dir: Path = tmp_path_factory.mktemp(f"aero_cad_{request.param}")
    altitude: float = CASES[request.param].service_ceiling_m
    aero, cad = build_aero_cad(sizing, bom, altitude, out_dir)
    return sizing, aero, cad


def test_e2e_artifacts_are_valid_step(built) -> None:
    _, _, cad = built
    for path in (cad.oml_vsp3_path, cad.oml_step_path, cad.assembly_step_path):
        assert Path(path).exists() and Path(path).stat().st_size > 0
    oml = build123d.import_step(cad.oml_step_path)
    assert len(oml.solids()) >= 1  # trimmed, watertight surface intersection


# Matched G3 (290.1 kg, 2026-12-23): at default settings VSPAERO's L/D is +22 % over the sizing L/D (band +-15 %). The
# sizing CD0 keeps the parked-rotor drag scaled from G2's rotors (user, 2026-11-25: G3 models unchanged), which VSPAERO
# does not see; the critic reports it as unfixable, as it did for G3 on master after the reserve change.
LD_HIGH_SIDE_CASES: frozenset[str] = frozenset({"g3"})


def test_e2e_vspaero_derivatives_are_physical(built, request: pytest.FixtureRequest) -> None:
    sizing, aero, _ = built
    assert aero.cl_alpha_per_rad > 2.0
    assert aero.cm_alpha_per_rad < 0
    assert aero.cn_beta_per_rad > 0
    assert aero.cl_beta_per_rad < 0
    assert aero.cl_delta_a_per_rad > 1e-4
    assert aero.cm_delta_e_per_rad < -1e-4
    assert aero.cn_delta_r_per_rad < -1e-4
    deviations = [p.deviation for p in stability.ld_deviations(sizing, aero)]
    if request.node.callspec.params["built"] in LD_HIGH_SIDE_CASES:
        assert all(d > stability.LD_DEVIATION_TOLERANCE for d in deviations), deviations
        return
    assert all(abs(d) <= stability.LD_DEVIATION_TOLERANCE for d in deviations), deviations


# The experimental G3 balances only next to a packing jump on the real OML since the electrical re-baseline
# (2026-12-02; ledger: "record; do not force"). This describes the `built` fixture's single balance search at the
# default settings (real OML, no critic iterations): its SM lands outside the band (0.035 then), the run reports it
# and the critic's static-margin gate fails. The full pipeline differs: after its critic iteration (tail volume and
# reserve changed) g3 balances (SM 0.136, kit-fix Step 1 runs) and stops at the L/D gate instead.
# docs/superpowers/plans/2026-12-01-electrical-rebaseline-notes.md
# Payload placement Phase A (Task 4): g3's untyped Custom payload rides inside, its station solved with the sliders,
# and g3 balances on the real OML at default settings (SM 0.110, Docker 2026-12-16): no case is left unbalanced.
UNBALANCED_CASES: frozenset[str] = frozenset()


def test_e2e_balanced_collision_free_and_inertia(built, request: pytest.FixtureRequest) -> None:
    _, _, cad = built
    in_band = TAILED_BAND.minimum <= cad.static_margin <= TAILED_BAND.maximum
    assert in_band != (request.node.callspec.params["built"] in UNBALANCED_CASES), cad.static_margin
    assert cad.collision_count == 0
    tensor = np.array([[cad.ixx_kgm2, 0, -cad.ixz_kgm2], [0, cad.iyy_kgm2, 0], [-cad.ixz_kgm2, 0, cad.izz_kgm2]])
    assert mass_properties.is_positive_definite(tensor)


def test_tray_mass_follows_sized_avionics(designs: dict) -> None:
    """The bay slider carries what sizing booked: the named bay parts plus systems and wiring (Task 4); a
    pre-avionics BOM's lumped tray follows the sized avionics mass."""
    sizing, bom = designs["g1"]
    bay = components.sliders(sizing, bom)[1]
    wiring: float = sizing.empty_mass_breakdown.get("wiring", 0.0)  # the avionics, systems and wiring sizing booked
    sensor = bom.airspeed_sensor
    external: float = bom.gps.mass_kg + sensor.mass_kg + airspeed_allowance_kg(sensor)  # GPS and pitot sit outside
    if placement.pm_at_battery(sizing, bom):  # T5-5: the in-line power module rides in the battery group
        external += bom.power_module.mass_kg
    assert bay.mass_kg + external == pytest.approx(
        sizing.avionics_mass_kg + mm_systems_fraction() * sizing.mtow_kg + wiring)
    _, saved, legacy_bom = saved_kit_design("g1")
    tray = components.sliders(saved, legacy_bom)[1]
    heavier = saved.model_copy(update={"avionics_mass_kg": saved.avionics_mass_kg + 1.0})
    assert components.sliders(heavier, legacy_bom)[1].mass_kg == pytest.approx(tray.mass_kg + 1.0)


def mm_systems_fraction() -> float:
    from src.tools.sizing.mass_model import SYSTEMS_FRACTION
    return SYSTEMS_FRACTION
