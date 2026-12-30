"""Task 8b: structural checks — centreline overwrap (R24/R29), spar torsion (R25, q from V_A per R30), tail-boom
strength (R26), socket bearing bosses (R27) and the crutch rail minimum (R28)."""

import dataclasses
import math

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.schemas.state import NO_KIT_PREFIX
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.kit_structure import structure_boxes
from src.tools.fabrication.build_kit import stiffened_spar_plan
from src.tools.fabrication.spar_choice import kit_spar_plan, kit_spar_torsion
from src.tools.aero_cad import build, cad_packer
from src.tools.fabrication.fuselage_parts import fuselage_parts, socket_axis_m, wing_box_floor_m
from src.tools.fabrication.wing_box_bosses import (
    PIN_BOSS_LABELS,
    check_skirt_clears_crutch,
    pin_boss_blank,
    socket_boss_depth_m,
)
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.kit_mass import kit_mass_items, kit_mass_kg
from src.tools.fabrication.overwrap import size_overwrap
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_check, tail_boom_loads, tail_boom_ratio
from src.tools.fabrication.tubes import (
    MIN_WEB_M,
    NO_PLATE_LOADS,
    PlateLoads,
    SparTorsion,
    aero_torque_nm,
    boom_tube,
    flight_dynamic_pressure_pa,
    hover_pitch_torque_nm,
    interaction_ok,
    load_cases,
    manoeuvre_dynamic_pressure_pa,
    plan_spar,
    plate_loads,
    size_pin,
    torsion_stress_pa,
    tube_ratio,
)
from src.tools.sizing.aero_model import air_properties
from src.tools.sizing.pod_pass import ROUND_FOR_BOOMS
from src.tools.fabrication.round_pod_kit import round_pod_text, without_lead
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.fabrication.pin_holes import pin_boss_width_m
from src.tools.fabrication.wing_parts import wing_ribs
from tests.cad_helpers import _fitted_layout, _synthetic_oml
from tests.test_aero_cad import _synthetic_aero
from tests.cad_helpers import _build

SETTINGS = DEFAULT_FABRICATION
POD_D_TOL_M = 0.001  # regression tolerance on the kit-aware pod diameter
G2_LIKE_MOMENT_NM = 291.7  # g2's centreline moment (flight governs)
SOCKET_32 = TubeStock(od_m=0.032, id_m=0.028)
WIDE_GAP_M = 0.5


@pytest.fixture(scope="module")
def g1_kit(kit_designs, g1_kit_inputs):
    return _build(kit_designs, g1_kit_inputs, "g1")


# Task 7: saved g2's kit refuses at WR-01 (tests/test_fabrication_kit.py pins the reason), so the built-kit checks
# that ran on it run on g1's kit; the pin-boss checks cut g1's plates and root doubler with the bosses called for.
def _bossed(spar):
    return dataclasses.replace(spar, pin=dataclasses.replace(spar.pin, plate_boss=True, root_boss=True))


# ------------------------------------------------------------------------------------- formulas ---
def test_torsion_stress_thin_wall_formula():
    tube = TubeStock(od_m=0.025, id_m=0.023)
    polar = math.pi / 32.0 * (0.025**4 - 0.023**4)
    assert torsion_stress_pa(tube, 20.0) == pytest.approx(20.0 * 0.0125 / polar)
    assert torsion_stress_pa(tube, 20.0) == pytest.approx(23.0e6, rel=0.01)


def test_interaction_rejects_combined_load_each_alone_passes():
    sigma = 0.8 * SETTINGS.sigma_allow_pa / SETTINGS.safety_factor
    tau = 0.8 * SETTINGS.carbon_shear_allow_pa / SETTINGS.safety_factor
    assert interaction_ok(sigma, 0.0, SETTINGS)
    assert interaction_ok(0.0, tau, SETTINGS)
    assert not interaction_ok(sigma, tau, SETTINGS)


def test_manoeuvre_dynamic_pressure_uses_v_a():
    rho = air_properties(0.0)[0]
    v_a = 16.0 * math.sqrt(SETTINGS.n_limit)
    assert manoeuvre_dynamic_pressure_pa(16.0, SETTINGS) == pytest.approx(0.5 * rho * v_a**2)


def test_hover_pitch_torque_is_thrust_times_arm():
    assert hover_pitch_torque_nm(68.0, -0.7) == pytest.approx(68.0 * 0.7)


def test_aero_torque_integrates_tip_inboard():
    def chord(_y: float) -> float:
        return 0.3

    q, cm0 = 500.0, -0.1
    torque = aero_torque_nm(10.0, 1.5, chord, q, 0.5, SETTINGS, cm0=cm0, spar_fraction=0.25)
    assert torque == pytest.approx(q * 0.3**2 * 0.1 * 1.0, rel=1e-3)  # spar on the AC: q c^2 |Cm0| (b - y)
    assert aero_torque_nm(10.0, 1.5, chord, q, 1.5, SETTINGS, cm0=cm0) == pytest.approx(0.0)
    offset = aero_torque_nm(10.0, 1.5, chord, q, 0.0, SETTINGS, cm0=0.0, spar_fraction=0.35)
    lift = SETTINGS.n_limit * 10.0 * 9.80665 / 2.0  # the whole half-wing limit lift, 0.1 c off the spar
    assert offset == pytest.approx(lift * 0.1 * 0.3, rel=1e-3)


def test_torsion_steps_the_spar_up_through_the_same_selection_rule():
    bending_only = plan_spar(5.0, 1.4, 0.1, lambda y: 0.05, None, SETTINGS)
    twisted = SparTorsion(flight_torque_at=lambda y: 25.0, hover_torque_nm=0.0, hover_thrust_n=0.0)
    with_torsion = plan_spar(5.0, 1.4, 0.1, lambda y: 0.05, None, SETTINGS, torsion=twisted, pin_arm_m=0.5)
    root = with_torsion.segments[0].tube
    assert root.od_m > bending_only.segments[0].tube.od_m
    cases = load_cases(5.0, 1.4, 0.1, None, twisted, SETTINGS)
    assert tube_ratio(root, cases, SETTINGS) <= 1.0
    with pytest.raises(ValueError, match="pin_arm_m"):
        plan_spar(5.0, 1.4, 0.1, lambda y: 0.05, None, SETTINGS, torsion=twisted)


# ------------------------------------------------------------------------------------- overwrap ---
def test_overwrap_layers_grow_with_moment():
    t = SETTINGS.overwrap_layer_thickness_m
    wraps = [size_overwrap(m, SOCKET_32, WIDE_GAP_M, SETTINGS) for m in (40.0, 150.0, G2_LIKE_MOMENT_NM)]
    layers = [w.layers for w in wraps]
    assert layers == sorted(layers) and layers[0] < layers[-1]
    assert wraps[-1].layers == 9  # R29: g2 needs 9 layers
    for w in wraps:
        n, od = w.layers, SOCKET_32.od_m
        assert w.od_m == pytest.approx(od + 2 * n * t)
        assert w.lap_m >= 2 * od - 1e-12
        expected = math.pi * (od + n * t) * n * t * 2 * w.lap_m * SETTINGS.overwrap_density_kg_m3
        assert w.mass_kg == pytest.approx(expected)


def test_overwrap_lap_is_sized_on_the_1000_psi_composite_row():
    # Hand case (g2-like, 291.7 N·m on the 32x28 socket): 9 layers of 0.25 mm; wrap bending stress
    # sigma = M (D/2) / I_wrap = 149.3155 MPa; lap = sigma n t FS / tau = 149.3155e6 x 9 x 0.25e-3 x 1.5 / 6.894757e6
    # = 73.09 mm (> 2 OD = 64 mm), where the 15 MPa aluminium round-down gave 33.6 mm and left the 64 mm floor.
    wrap = size_overwrap(G2_LIKE_MOMENT_NM, SOCKET_32, WIDE_GAP_M, SETTINGS)
    assert wrap.layers == 9
    assert wrap.lap_m == pytest.approx(0.073090, rel=1e-4)
    assert wrap.lap_m == pytest.approx(149.3155e6 * 9 * 0.25e-3 * 1.5 / (1000.0 * 6894.757), rel=1e-5)
    assert SETTINGS.epoxy_lap_shear_pa == pytest.approx(1000.0 * 6894.757)


def test_a_user_epoxy_lap_shear_override_reaches_the_overwrap():
    # Hand case: the g2-like wrap (9 layers, sigma 149.3155 MPa) at a user 3 MPa instead of the 6.894757 MPa default:
    # lap = 149.3155e6 x 9 x 0.25e-3 x 1.5 / 3e6 = 167.97 mm, longer than the default's 73.09 mm by 6.894757 / 3.
    weak_glue = SETTINGS.model_copy(update={"epoxy_lap_shear_pa": 3e6})
    default = size_overwrap(G2_LIKE_MOMENT_NM, SOCKET_32, 10.0, SETTINGS)
    wrap = size_overwrap(G2_LIKE_MOMENT_NM, SOCKET_32, 10.0, weak_glue)
    assert wrap.lap_m == pytest.approx(149.3155e6 * 9 * 0.25e-3 * 1.5 / 3e6, rel=1e-5)
    assert wrap.lap_m / default.lap_m == pytest.approx(6.894757e6 / 3e6, rel=1e-6)


def test_overwrap_too_long_for_plate_gap_falls_back():
    with pytest.raises(KitUnavailable, match="overwrap"):
        size_overwrap(G2_LIKE_MOMENT_NM, SOCKET_32, 0.05, SETTINGS)


def test_overwrap_beyond_the_layer_cap_falls_back():
    with pytest.raises(KitUnavailable, match="overwrap"):
        size_overwrap(5000.0, SOCKET_32, WIDE_GAP_M, SETTINGS)


def test_kit_has_an_overwrap_and_its_mass_counts(g1_kit):
    wrap = g1_kit.overwrap
    # Task 7: g1's kit (g2's refuses at WR-01; it took 9 layers). Task 6 (Task 17 re-pin): 4 -> 6 layers, the socket
    # and its overwrap carry the V_C gust's centreline moment. Master merge: saved g1 on the Raptor at root x1.06
    # (conftest `kit_designs`): 5 layers (merge-logs/g1-kits-probe.log). Task 16 re-pin (flat kit): 5 -> 4 layers on the
    # flat g1 as closed (16x14 socket)
    assert wrap is not None and wrap.layers == 4
    items = {i.name: i for i in kit_mass_items(g1_kit, SETTINGS)}
    assert items["OW-1"].mass_kg == pytest.approx(wrap.mass_kg)
    assert items["OW-1"].cg_m[1] == pytest.approx(0.0, abs=1e-9)
    plate = next(p for p in g1_kit.parts if p.label == "WM-R")
    gap = 2 * (plate.location.position.Y - SETTINGS.sheet_for("plate").thickness_m)
    assert 2 * wrap.lap_m <= gap


def test_overwrap_is_a_packing_obstacle_at_its_wrapped_od(g1_kit, g1_kit_inputs):
    layout, wrap = g1_kit_inputs[0], g1_kit.overwrap  # Task 7: g1's kit (g2's refuses at WR-01)
    centre_z = socket_axis_m(layout, 0.0)[1]
    lowest = min(lo[2] for lo, hi in structure_boxes(g1_kit, SETTINGS) if lo[1] < 0.0 < hi[1])
    assert lowest <= centre_z - wrap.od_m / 2 + 1e-9


def test_wing_box_floor_sits_under_the_wrap(kit_designs, g1_kit_inputs):
    layout, airfoil = g1_kit_inputs[0], g1_kit_inputs[1]
    # Task 16: on g1's flat kit (was saved g2's round kit, which no longer builds: a VTOL gets no kit)
    spar = kit_spar_plan(kit_designs["g1"][0], layout, airfoil, SETTINGS, strict_pin=False)
    wrap = size_overwrap(spar.centre_moment_nm, spar.socket, WIDE_GAP_M, SETTINGS)
    wrap_bottom = socket_axis_m(layout, 0.0)[1] - wrap.od_m / 2
    assert wing_box_floor_m(layout, spar, SETTINGS, NO_PLATE_LOADS) <= wrap_bottom + 1e-9


# Task 16: the hover pitch torque at the lift booms' station was checked on saved g2's round kit; a VTOL gets no kit


# ------------------------------------------------------------------------------------ tail boom ---
def test_tail_boom_too_weak_falls_back(kit_designs, g1_kit_inputs):
    # Task 11c: on saved g1_hand (saved g1 on the Raptor was light enough for even a 10x tail on the thinnest boom).
    # Task 16: on the flat g1 as closed (saved g1_hand's round kit no longer builds)
    sizing, layout = kit_designs["g1"][0], g1_kit_inputs[0]
    # Task 16 re-pin: x10 -> x20 on the flat g1 (its thinnest boom takes the x10 tail at 0.52 of its limit, x15 at 0.98,
    # x20 at 1.58; probe 2026-12-29)
    scale = 20.0  # each tail surface's chords: twenty times, the area and the load more
    big = tuple(dataclasses.replace(t, planform=dataclasses.replace(
        t.planform, root_chord_m=scale * t.planform.root_chord_m, tip_chord_m=scale * t.planform.tip_chord_m))
        for t in layout.tail_surfaces)
    big_tail = dataclasses.replace(layout, tail_surfaces=big)
    tiny = boom_tube(0.0, SETTINGS)
    with pytest.raises(KitUnavailable, match="tail boom"):
        tail_boom_check(tiny, sizing, big_tail, SETTINGS)


@pytest.mark.parametrize("case", ["g1"])  # Task 16: g2 (lift booms, round pod) gets no kit
def test_reference_tail_booms_pass(case, kit_designs, request):
    layout = request.getfixturevalue(f"{case}_kit_inputs")[0]
    tube = boom_tube(layout.tail_boom.diameter_m, SETTINGS)
    tail_boom_check(tube, kit_designs[case][0], layout, SETTINGS)
    assert 0.0 < tail_boom_ratio(tube, kit_designs[case][0], layout, SETTINGS) <= 1.0


def test_no_tail_boom_needs_no_check(kit_designs, g1_kit_inputs):
    layout = dataclasses.replace(g1_kit_inputs[0], tail_booms=())
    tail_boom_check(boom_tube(0.0, SETTINGS), kit_designs["g1"][0], layout, SETTINGS)
    assert tail_boom_ratio(boom_tube(0.0, SETTINGS), kit_designs["g1"][0], layout, SETTINGS) == 0.0


# Task 16: the round kit's socket bosses WM-RD / WM-LD are not cut on a flat pod; the flat kit's socket boss is the
# fore tab's second sheet (WM-RT / WM-LT), checked with the flat box: test_flat_wing_box.py::test_the_ratios_by_hand,
# ::test_every_ratio_is_at_most_one


# --------------------------------------------------------------------------------- crutch rails ---
# Task 16: the crutch rails measured on a round skin; the rail rules:
# test_crutch_rails.py::test_a_rail_that_never_reaches_the_minimum_refuses, the flat pod's:
# test_flat_pod_kit.py::test_crutch_rails_leave_the_flat_pods_former_tabs_their_room


# Task 16: measured on a round skin; the rule (K-53):
# test_crutch_rails.py::test_an_open_slot_counts_against_the_rail_minimum,
# ::test_a_slot_filled_by_its_glued_tab_does_not_count


# Task 16: the round pod search's rail check; the flat pod's:
# test_kit_pod_flat.py::test_wider_rails_than_the_contents_pod_has_are_made_up_for


# ------------------------------------------------------------------------------------ the kits ---
def _synthetic_analyser(tmp_path):
    def analyse(layout):
        step = _synthetic_oml(layout, tmp_path / f"oml_{layout.wing_station:.4f}.step")
        return build.OmlAnalysis(_synthetic_aero(layout), tmp_path / "oml.vsp3", step)
    return analyse


@pytest.mark.parametrize("case", ["g1"])  # Task 7: g2's kit refuses at WR-01 (`test_g2_packs_no_kit_and_says_why`)
def test_g1_g2_still_build_kits_with_positive_margin(case, kit_designs, tmp_path):
    sizing, bom = kit_designs[case]
    # Payload placement Phase A: g1's LiDAR now rides inside the pod, so the wing no longer balances at the test
    # station 0.30 (the payload has to sit aft of the wing box there): the balance search's station is packed
    design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    layout, result = design.layout, design.packing
    assert result.kit is not None, result.kit_warning
    assert result.band.minimum <= result.static_margin <= result.band.maximum and result.static_margin > 0.0
    assert result.interference_count == 0
    # g1 was 5 before the 2026-11-23 boom re-baseline, 4 until Task 6's V_C gust moment on the socket (Task 17 re-pin)
    # master merge: 5 on saved g1 on the Raptor at root x1.06 (merge-logs/g1-kits-probe.log); Task 16 re-pin (flat kit):
    # 4 on the flat g1 as closed
    assert result.kit.overwrap.layers == {"g1": 4, "g2": 9}[case]
    # Task 6 (Task 17 re-pin): saved g1's kit pod widens 0.1658 -> 0.1809 m for its 6-layer gust overwrap
    # (task17-logs/d/saved-g1-kit-probe.log). Master merge: saved g1 on the Raptor at root x1.06: 0.1650 m
    # (merge-logs/rerun2). Task 16 re-pin (flat kit): the flat g1 as closed, 110 x 112 mm, 0.1650 -> 0.1244 m (the
    # flat pod's equivalent diameter)
    assert layout.fuselage_diameter_m == pytest.approx({"g1": 0.1244, "g2": 0.2701}[case], abs=POD_D_TOL_M)
    assert kit_mass_kg(result.kit, SETTINGS) > 0.0


# ---------------------------------------------------------------------------- anti-rotation pin ---
PLATE_T = SETTINGS.sheet_for("plate").thickness_m
PIN_ALLOW = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor


def test_light_pin_load_takes_the_smallest_stock_rod():
    pin = size_pin(1.0, 0.1, SETTINGS)
    # Task 7: K-42 starts the pin ladder at the smallest stock rod (3 mm), not at 4 mm
    assert pin.rod_m == pytest.approx(0.003) and not pin.plate_boss and not pin.root_boss
    assert pin.load_n == pytest.approx(10.0)


def test_pin_steps_up_a_rod_before_adding_bosses():
    force = 0.95 * PIN_ALLOW * 0.005 * PLATE_T  # too much for 4 mm, enough for 5 mm
    pin = size_pin(force * 0.1, 0.1, SETTINGS)
    assert pin.rod_m == pytest.approx(0.005) and not pin.plate_boss and not pin.root_boss


def test_pin_gets_bosses_when_no_rod_bears_it():
    force = 1.8 * PIN_ALLOW * 0.005 * PLATE_T  # over the 5 mm rod plain, within it doubled
    pin = size_pin(force * 0.1, 0.1, SETTINGS)
    assert pin.rod_m == pytest.approx(0.004 if force <= 2 * PIN_ALLOW * 0.004 * PLATE_T else 0.005)
    assert pin.plate_boss and pin.root_boss


def test_pin_beyond_bosses_is_unavailable():
    with pytest.raises(KitUnavailable, match="anti-rotation pin"):
        size_pin(5.0 * PIN_ALLOW * 0.005 * PLATE_T * 0.1, 0.1, SETTINGS)


def test_kit_spar_plan_sizes_the_pin_for_the_root_torque(kit_designs, g1_kit_inputs):
    """Task 7 (K-41; on a design whose stock pin a station takes: saved g1_hand since Task 11c, saved g1 on the Raptor
    taking the fallbacks; Task 16: the flat g1 as closed, whose 3 mm stock rod a station takes): the pin reacts the
    root torque as a couple with the wing bolt, so its load is the torque over its arm to the bolt at its chosen
    station."""
    sizing, (layout, airfoil) = kit_designs["g1"][0], g1_kit_inputs[:2]
    spar = kit_spar_plan(sizing, layout, airfoil, SETTINGS)
    torsion = kit_spar_torsion(sizing, layout, SETTINGS)
    # Master merge: the gust-flutter branch's R31 pin also takes the V_C / V_Cmax gust torques (Task 6, `spar_gusts`),
    # which governed on saved g1_hand (the design master moved this test to)
    joint = spar.joint_y_m
    torque = max(torsion.hover_torque_nm, torsion.flight_torque_at(joint), *(g.torque_at(joint) for g in torsion.gusts))
    # Task 16 re-pin (flat kit): g1 takes its pin at 40 % chord, its lever to the M2.5 bolt at 47.5 % (saved g1_hand
    # took 70 %, the first station, and an M3 bolt at 47.5 %)
    station = spar.pin.chord_fraction
    arm = abs(station - spar.bolt.chord_fraction) * layout.wing.chord_at(spar.joint_y_m)
    assert (station, spar.bolt.chord_fraction, spar.bolt.size.name) == (pytest.approx(0.40), pytest.approx(0.475),
                                                                         "M2.5")
    assert spar.pin.load_n == pytest.approx(torque / arm)
    assert spar.pin == dataclasses.replace(size_pin(torque, arm, SETTINGS), chord_fraction=station)


def test_g1_pin_is_a_plain_rod_and_bossed_pins_cut_their_bosses(g1_kit, g1_kit_inputs):
    """Task 7 (was "g2's pin is a bossed 5 mm rod"; g2's kit refuses at WR-01): g1's pin is the plain 3 mm rod (K-42).
    A pin calling for bosses gets the plate bosses `WM-RPD`/`WM-LPD`, each one drilled hole; a root boss that crowds
    the nut plate is refused. Task 11c: saved g1 on the Raptor takes the plain 2 mm fallback rod (its root is too
    shallow for the 3 mm rod's hole at e/d 2.5). Task 16 re-pin (flat kit): the flat g1 as closed takes the 3 mm stock
    rod (was the 2 mm fallback)."""
    assert g1_kit.spar.pin.rod_m == pytest.approx(0.003) and not g1_kit.spar.pin.plate_boss
    assert not [p for p in g1_kit.parts if p.label in (*PIN_BOSS_LABELS, "WR-PD", "WL-PD")]
    assert [t.tube.od_m for t in g1_kit.tubes if t.role == "pin"] == pytest.approx([0.003, 0.003])
    layout, airfoil, spar, settings = g1_kit_inputs
    labels = {p.label: p for p in fuselage_parts(layout, _bossed(spar), (), settings, loads=NO_PLATE_LOADS)}
    for label in PIN_BOSS_LABELS:
        assert label in labels and len(labels[label].outline.inner_wires()) == 1
    # A root boss's ring, (e/d - 1/2) d wide, that crowds the nut plate is refused, never cut. Task 11c: g1's pin at
    # 50 % cleared its M2.5 nut plate at 40 %, so the ring was brought to it. Task 16 (flat kit): g1's own pin at 40 %,
    # 7.5 % chord ahead of its M2.5 bolt, already crowds it (5 % aft of the bolt the root doubler's e/d refuses first)
    with pytest.raises(KitUnavailable, match=r"^wing bolt: NP-R comes within 2 mm of the spar, the pin or its boss"):
        wing_ribs(layout, airfoil, _bossed(spar), settings)


# ------------------------------------------------------------------------- downward socket web ---
SHEAR_ALLOW = SETTINGS.ply_shear_allow_pa / SETTINGS.safety_factor


# Task 16: the round kit's socket bosses WM-RD / WM-LD are not cut on a flat pod; the flat kit's socket boss is the
# fore tab's second sheet (WM-RT / WM-LT), checked with the flat box: test_flat_wing_box.py::test_the_ratios_by_hand,
# ::test_every_ratio_is_at_most_one


def test_socket_web_shear_uses_the_shear_allowable_not_the_bearing_allowable(g1_kit_inputs):
    layout, _, spar, settings = g1_kit_inputs
    between = 0.5 * (SHEAR_ALLOW + PIN_ALLOW) * 2 * MIN_WEB_M * PLATE_T  # over the shear limit, under bearing
    assert SETTINGS.ply_shear_allow_pa < SETTINGS.ply_bearing_allow_pa
    assert socket_boss_depth_m(spar, settings, PlateLoads(0.0, between)) is not None
    lenient = settings.model_copy(update={"ply_shear_allow_pa": settings.ply_bearing_allow_pa})
    assert socket_boss_depth_m(spar, lenient, PlateLoads(0.0, between)) is None


# Task 16: the round kit's socket bosses WM-RD / WM-LD are not cut on a flat pod (the depth rule itself:
# test_socket_web_shear_uses_the_shear_allowable_not_the_bearing_allowable); the flat kit's socket boss is the fore
# tab's second sheet (WM-RT / WM-LT), checked with the flat box: test_flat_wing_box.py::test_the_ratios_by_hand,
# ::test_every_ratio_is_at_most_one


# Task 16: the round kit's socket-boss skirt (the skirt rule itself: test_socket_skirt_must_clear_the_crutch); a flat
# pod too low for the wood under its sleeve:
# test_flat_wing_box.py::test_a_pod_too_low_for_the_wood_under_the_sleeve_says_by_how_much


def test_socket_skirt_must_clear_the_crutch():
    crutch_t = SETTINGS.sheet_for("crutch").thickness_m
    depth, d = 0.010, 0.020
    clear = Hole(0.3, crutch_t / 2 + depth + d / 2 + 1e-4, d)  # skirt bottom 0.1 mm above the crutch
    check_skirt_clears_crutch(clear, depth, crutch_t)
    touching = Hole(0.3, crutch_t / 2 + depth + d / 2 - 1e-4, d)
    with pytest.raises(KitUnavailable, match="crutch"):
        check_skirt_clears_crutch(touching, depth, crutch_t)


def test_pin_boss_is_clipped_to_the_plate_material_not_its_box():
    pin = Hole(0.050, 0.020, 0.0052)
    plate = rect_face(0.0, 0.0, 0.100, 0.040)
    opening = rect_face(0.050 + 0.0026 + 0.0021, 0.010, 0.080, 0.030)  # beside the pin, inside the ring's reach
    plate = plate.cut(opening, circle_face(pin)).faces()[0]
    blank = pin_boss_blank(plate, pin, pin, "WM-RPD")
    overlap = blank.intersect(opening)
    pieces = overlap if isinstance(overlap, list) else ([] if overlap is None else [overlap])
    assert sum(f.area for p in pieces for f in p.faces()) == pytest.approx(0.0, abs=1e-12)
    ring_area = math.pi * ((pin.diameter_m / 2 + pin_boss_width_m(pin.diameter_m)) ** 2)  # Task 7: scaled width
    assert 0.0 < blank.area < ring_area  # clipped by the opening, and the hole is not yet drilled


def test_pin_boss_ring_is_centred_on_the_hole_it_is_drilled_at():
    """An oblique pin crosses the plate mid-plane and the boss slab at different points: the ring must be concentric
    with the boss's own (inner-face) hole, not the plate's, or the annulus is off-centre."""
    plate_pin = Hole(0.050, 0.020, 0.0052)
    boss_pin = Hole(0.0515, 0.0205, 0.0052)
    plate = rect_face(0.0, 0.0, 0.100, 0.040).cut(circle_face(plate_pin)).faces()[0]
    blank = pin_boss_blank(plate, plate_pin, boss_pin, "WM-RPD")
    centre = blank.center()
    assert (centre.X, centre.Y) == pytest.approx((boss_pin.x_m, boss_pin.y_m), abs=1e-9)
    width = pin_boss_width_m(boss_pin.diameter_m)  # Task 7: (e/d - 1/2) d, 10.4 mm here (was PIN_BOSS_WIDTH_M, 3 mm)
    assert blank.area == pytest.approx(math.pi * (boss_pin.diameter_m / 2 + width) ** 2, rel=1e-9)
    assert not blank.inner_wires()  # the plate's own hole counts as material: no sliver void


def test_pin_bosses_are_concentric_with_their_holes(g1_kit_inputs):
    layout, _, spar, settings = g1_kit_inputs  # Task 7: g1's plates with the bosses called for (g2's kit refuses)
    parts = {p.label: p for p in fuselage_parts(layout, _bossed(spar), (), settings, loads=NO_PLATE_LOADS)}
    for label in PIN_BOSS_LABELS:
        outline = parts[label].outline
        (hole,) = outline.inner_wires()
        centre = hole.edges()[0].arc_center
        arcs = [e for e in outline.outer_wire().edges() if e.geom_type == bd.GeomType.CIRCLE]
        assert arcs and all((e.arc_center - centre).length < 1e-9 for e in arcs), label


def test_pin_bosses_lie_on_their_plates(g1_kit_inputs):
    layout, _, spar, settings = g1_kit_inputs  # Task 7: g1's plates with the bosses called for (g2's kit refuses)
    parts = {p.label: p for p in fuselage_parts(layout, _bossed(spar), (), settings, loads=NO_PLATE_LOADS)}
    for boss, plate in zip(PIN_BOSS_LABELS, ("WM-R", "WM-L")):
        outline = parts[plate].outline
        filled = outline.fuse(*(bd.Face(w) for w in outline.inner_wires())).clean()  # holes count as material here
        assert parts[boss].outline.cut(filled).area == pytest.approx(0.0, abs=1e-10)


# Task 16: the round kit's socket bosses WM-RD / WM-LD are not cut on a flat pod; the flat kit's socket boss is the
# fore tab's second sheet (WM-RT / WM-LT), checked with the flat box: test_flat_wing_box.py::test_the_ratios_by_hand,
# ::test_every_ratio_is_at_most_one


def test_plate_loads_are_the_wing_shear_and_the_limit_lift(kit_designs):
    sizing = kit_designs["g2"][0]
    loads = plate_loads(sizing, SETTINGS)
    assert loads.down_n == pytest.approx(SETTINGS.n_limit * sizing.mtow_kg * 9.80665 / 2)
    # Task 6: R27's shear takes the wing's up load factor, n_limit or the V_C/V_Cmax up-gust n, whichever is larger;
    # on saved g2 the V_C gust governed (389.898 -> 511.499 N, task17-logs/full2/shard_ak.log), the down load does not.
    # Re-pin (gust cap, cbee9ada: the up-gust capped by the wing's lift): saved g2's gust n is now 3.676, under n_limit
    # 4.0, so n_limit governs again: 511.499 -> 389.898 N (measured 2026-12-29)
    from src.tools.fabrication.tubes import design_gust_cases  # noqa: PLC0415
    up_n = max(case.load_factor for case in design_gust_cases(sizing))
    assert up_n < SETTINGS.n_limit
    n = max(up_n, SETTINGS.n_limit)
    assert loads.shear_n == pytest.approx(max(n * sizing.mtow_kg * 9.80665 / 2, 2 * sizing.vtol_thrust_per_motor_n))
    assert loads.shear_n == pytest.approx(389.8976544706383, rel=1e-8)


def test_flight_dynamic_pressure_never_below_the_loiter_speed(kit_designs):
    sizing = kit_designs["g1"][0]
    slow_stall = sizing.model_copy(update={"v_stall_ms": 1.0})
    rho = air_properties(0.0)[0]
    assert flight_dynamic_pressure_pa(slow_stall, SETTINGS) == pytest.approx(0.5 * rho * sizing.v_loiter_ms**2)
    assert flight_dynamic_pressure_pa(sizing, SETTINGS) == pytest.approx(  # V_A not above V_C (Task 13k)
        max(manoeuvre_dynamic_pressure_pa(sizing.v_stall_ms, SETTINGS, sizing.v_cruise_ms),
            0.5 * rho * sizing.v_loiter_ms**2))


def _stiffened(kit_designs, case):
    sizing, bom = kit_designs[case]
    layout = _fitted_layout(sizing, bom)
    # Task 7: the stiffness checks do not depend on the pin; g2's, which no station takes, sits at its best station
    return stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), SETTINGS, strict_pin=False)


@pytest.mark.parametrize("case", ["g1"])  # Task 16: g2 (lift booms, round pod) gets no kit
def test_reference_kits_pass_both_stiffness_checks(case, kit_designs):
    assert _stiffened(kit_designs, case).stiffness.passes


# Task 16: saved g2's round kit (lift booms) no longer builds; a wing that fails reversal takes the ladder's D-box:
# test_dbox_ladder.py::test_a_wing_failing_reversal_bare_builds_with_a_ladder_dbox


# ------------------------------------------------------------------- V-tail boom-end motor (Task 8) ---
def test_vtail_boom_check_includes_motor_mass():
    """The boom-end motor (with its propeller) at n_limit g adds its moment about the boom root to the tail loads'
    bending; the torque is unchanged; the reference V-tail boom still passes with it (Task 13g: saved g2_vtail at its
    balanced station, for the retired g1_vtail; Task 16: the V-tail pusher g1_epp_hand on its flat test pod,
    `pod_fixtures.flat_kit`, as the round V-tail pusher kit is gone)."""
    from src.tools.aero_cad import components
    from src.units import G0
    from tests.pod_fixtures import closed_design, flat_kit

    built = flat_kit("g1_epp_hand")
    sizing, layout = built.sizing, built.layout
    motor = components.cruise_motor(closed_design("g1_epp_hand")[1], layout)
    tip = BoomTipMass(mass_kg=motor.mass_kg, x_m=motor.center_m[0])
    bare, loaded = tail_boom_loads(sizing, layout, SETTINGS), tail_boom_loads(sizing, layout, SETTINGS, tip)
    arm = motor.center_m[0] - layout.tail_boom.x_start_m
    assert loaded[0] - bare[0] == pytest.approx(motor.mass_kg * G0 * SETTINGS.n_limit * arm, rel=1e-9)
    assert loaded[1] == bare[1]
    tube = boom_tube(layout.tail_boom.diameter_m, SETTINGS)
    tail_boom_check(tube, sizing, layout, SETTINGS, tip)
    assert tail_boom_ratio(tube, sizing, layout, SETTINGS) < tail_boom_ratio(tube, sizing, layout, SETTINGS, tip) <= 1.0


# Task 7: the packer's warning wraps the kit's own refusal. Task 16: g2 (lift booms) is on a round pod, which gets no
# kit, before any wing bolt or pin is tried (was the WR-01 pin refusal)
G2_PACK_REFUSAL = NO_KIT_PREFIX + without_lead(round_pod_text(ROUND_FOR_BOOMS))


def test_g2_packs_no_kit_and_says_why(kit_designs, tmp_path):
    """Task 7 (was the g2 case of `test_g1_g2_still_build_kits_with_positive_margin`): the packer falls back to the
    shell model and says why. Task 16: the reason is its round pod (it has lift booms)."""
    sizing, bom = kit_designs["g2"]
    layout = _fitted_layout(sizing, bom)
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    assert result.kit is None and result.kit_warning == G2_PACK_REFUSAL
