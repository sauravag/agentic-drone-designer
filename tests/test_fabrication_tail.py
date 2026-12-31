"""R35: tail-surface loads q_A S CL_max (no n_limit factor) on the tail boom and on strength-sized tail spars."""

import dataclasses
import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.tail_boom import TAIL_CL_MAX, tail_boom_loads, tail_panel_load_n, tail_surface_load_n
from src.tools.fabrication.tubes import (
    elliptic_moment_nm, elliptic_root_moment_nm, flight_dynamic_pressure_pa, smallest_passing, tail_boom_tube,
    tube_ratio,
)
from src.tools.fabrication import structure_checks
from src.tools.fabrication.structure_checks import tail_flutter_accept
from src.tools.fabrication.tail_spars import tail_spar_loads, tail_spar_tubes
from src.tools.fabrication.tail_parts import fin_start_m, tail_root_radius_m
from src.tools.fabrication.wing_parts import spar_depth_at
from src.units import G0

SETTINGS = DEFAULT_FABRICATION
TAIL = load_airfoil(TAIL_AIRFOIL_NAME)
REL = 1e-9


# Task 16: the round g2's loads on its own round layout, without a kit (saved g2's kit inputs no longer build: a VTOL
# gets no kit). Since the tail gust (Task 6 / 10) each panel's design load is the larger of R35 and its gust load
# (`tail_panel_load_n`), and on g2 the gust governs, so the boom and spar formulas take that load.
@pytest.fixture(scope="module")
def g2_round(round_designs):
    from tests.cad_helpers import _fitted_layout  # noqa: PLC0415

    sizing, bom = round_designs["g2"]
    return sizing, _fitted_layout(sizing, bom)


def _panel(sizing, layout, name: str) -> float:
    return tail_panel_load_n(sizing, layout, next(t for t in layout.tail_surfaces if t.name == name), SETTINGS)


def _candidates() -> list[TubeStock]:
    rods = [TubeStock(od_m=r, id_m=0.0) for r in SETTINGS.rods_m]
    return sorted([*SETTINGS.tubes, *rods], key=lambda t: (t.od_m, t.area_m2))


def test_tail_surface_load_is_q_times_area_times_cl_max(kit_designs):
    sizing = kit_designs["g2"][0]
    q = flight_dynamic_pressure_pa(sizing, SETTINGS)
    assert tail_surface_load_n(sizing, 0.3, SETTINGS) == pytest.approx(q * 0.3 * TAIL_CL_MAX, rel=REL)


def test_elliptic_root_moment_matches_the_wing_formula():
    """The wing formula with n W / 2 = P is the same elliptic moment."""
    mtow, n, span, y = 10.0, 4.0, 1.2, 0.15
    half_lift = n * mtow * G0 / 2.0
    assert elliptic_root_moment_nm(half_lift, span, y) == pytest.approx(elliptic_moment_nm(mtow, n, span, y), rel=REL)


def test_tail_boom_carries_no_load_factor(g2_round):
    """R35 revises R26: M = |(L_h, L_v)| arm, with no extra n_limit (L the surfaces' design loads: two panels of the
    horizontal tail, the fin). Task 16 rewrite: was q_A CL_max |(S_h, S_v)| arm, R35's load, which the gust now
    exceeds."""
    sizing, layout = g2_round
    arm = max(layout.htail.x_ac_m, layout.vtail.x_ac_m) - layout.tail_boom.x_start_m
    expected = math.hypot(2.0 * _panel(sizing, layout, "htail"), _panel(sizing, layout, "vtail")) * arm
    assert tail_boom_loads(sizing, layout, SETTINGS)[0] == pytest.approx(expected, rel=REL)


@pytest.mark.parametrize("case", ["g1"])  # Task 16: g2 (lift booms, round pod) gets no kit
def test_each_tail_spar_passes_its_surface_load(case, kit_designs, request):
    """Regression (C1): every tail spar carries its surface's elliptic load at its root within the allowable."""
    sizing, layout = kit_designs[case][0], request.getfixturevalue(f"{case}_kit_inputs")[0]
    spars = tail_spar_tubes(sizing, layout, TAIL, SETTINGS)
    loads = tail_spar_loads(sizing, layout, SETTINGS)
    assert set(spars) == set(loads) == {"htail", "vtail"}
    for name, tube in spars.items():
        moment = loads[name]
        assert 0.0 < tube_ratio(tube, ((moment, 0.0),), SETTINGS) <= 1.0


@pytest.mark.parametrize("case, out_of_reach", [("g1", False), ("g1", True)])  # Task 16: g2 gets no kit
def test_each_tail_spar_is_the_lightest_stock_that_passes_and_fits(case, out_of_reach, kit_designs, request,
                                                                   monkeypatch):
    """K-35 lightest stock: every lighter stock member (ties: smaller OD) that fits the root depth fails the load or,
    where the panel is gated, the flutter requirement (Task 10, `tail_flutter_accept`). `out_of_reach`: every
    estimate's requirement twice its flutter speed, so no tube closes it and the strength tube is kept."""
    if out_of_reach:
        real = structure_checks.tail_flutter

        def unreachable(*args, **kwargs):
            estimate = real(*args, **kwargs)
            return dataclasses.replace(estimate, required_ms=2.0 * estimate.flutter_speed_ms)
        monkeypatch.setattr(structure_checks, "tail_flutter", unreachable)
    sizing, layout = kit_designs[case][0], request.getfixturevalue(f"{case}_kit_inputs")[0]
    spars = tail_spar_tubes(sizing, layout, TAIL, SETTINGS)
    loads = tail_spar_loads(sizing, layout, SETTINGS)
    roots = (("htail", layout.htail, tail_root_radius_m(layout)),
             ("vtail", layout.vtail, fin_start_m(layout, SETTINGS)))
    placed = {t.name: t for t in layout.tail_surfaces}
    for name, surface, root in roots:
        tube, moment = spars[name], loads[name]
        depth = spar_depth_at(surface, TAIL, SETTINGS, root_doubler_m=None)(root)
        assert tube.od_m <= depth + 1e-9
        flutter_ok = tail_flutter_accept(sizing, layout, placed[name], TAIL, SETTINGS)
        strong = [t for t in _candidates()
                  if t.od_m <= depth + 1e-9 and tube_ratio(t, ((moment, 0.0),), SETTINGS) <= 1.0]
        if not flutter_ok(tube):  # no tube closes the flutter requirement: the strength tube is kept
            assert not any(flutter_ok(t) for t in strong)
            assert tube == smallest_passing(((moment, 0.0),), depth, SETTINGS)
        lighter = [t for t in _candidates()
                   if (t.area_m2, t.od_m) < (tube.area_m2, tube.od_m) and t.od_m <= depth + 1e-9]
        assert all(tube_ratio(t, ((moment, 0.0),), SETTINGS) > 1.0 or not flutter_ok(t) for t in lighter)


def test_tail_spar_moment_is_the_elliptic_root_moment(g2_round):
    """Task 16 rewrite: on the round g2's own layout, each panel with its design load (was R35's, which the gust now
    exceeds)."""
    sizing, layout = g2_round
    loads = tail_spar_loads(sizing, layout, SETTINGS)
    half_h, fin = _panel(sizing, layout, "htail"), _panel(sizing, layout, "vtail")
    assert loads["htail"] == pytest.approx(
        elliptic_root_moment_nm(half_h, layout.htail.semi_span_m, tail_root_radius_m(layout)), rel=REL)
    assert loads["vtail"] == pytest.approx(
        elliptic_root_moment_nm(fin, layout.vtail.semi_span_m, fin_start_m(layout, SETTINGS)), rel=REL)


def test_weak_stock_makes_the_tail_spar_unavailable_naming_surface_and_station(g2_round):
    sizing, layout = g2_round
    # Task 16: the design's own tail boom tube stays in stock (it is chosen by the design, `boom_choice`)
    boom = tail_boom_tube(layout.tail_boom, SETTINGS)
    weak = SETTINGS.model_copy(update={"tubes": (TubeStock(od_m=0.006, id_m=0.004), boom), "rods_m": (0.003,)})
    # Master merge: saved g2's pod is longer on the merged tree (1.490 -> 1.615 m: payload placement houses its payload in
    # the pod), its tail roots sit further aft over the tail cone and start further out and the 6x4 tube carries the horizontal tail (5.01 N·m, was 6.05), so the fin (12.6 N·m)
    # is the surface refused, named with its station (merge-logs/tail-weak-probe.log, tail-weak-probe-sides.log).
    # Task 16 re-pin: on the round g2 as sized, without a kit (saved g2's kit inputs no longer build), the tail panels'
    # design loads take the gust (above), and the horizontal tail is refused first: 8.2 N·m in its 23.4 mm root depth
    # at y = 0.072 m (measured 2026-12-29)
    with pytest.raises(KitUnavailable, match=r"tail spar: .*horizontal tail.* at y = \d+\.\d{3} m"):
        tail_spar_tubes(sizing, layout, TAIL, weak)


def test_a_tail_too_thin_for_any_stock_is_unavailable(kit_designs, g1_kit_inputs):
    sizing, layout = kit_designs["g1"][0], g1_kit_inputs[0]
    # Task 16: the flat g1's own 25x23 mm tail boom stays in stock (it is chosen by the design, `boom_choice`); without
    # it the boom is refused before any tail spar is tried
    boom = tail_boom_tube(layout.tail_boom, SETTINGS)
    thick_only = SETTINGS.model_copy(update={"tubes": (SETTINGS.tubes[-1], boom), "rods_m": (0.030,)})
    with pytest.raises(KitUnavailable, match="tail spar"):
        tail_spar_tubes(sizing, layout, TAIL, thick_only)


# --------------------------------------------------------------------------------------- V-tail (Task 8) ---
@pytest.fixture(scope="module")
def vtail_round(round_designs):
    """The V-tail pusher g1_epp_hand sized on the round pod (`round_pods`): these rows hand-work the spar's moment from
    the panel's root rib, as on a round pod. Since 2026-12-31 the app sizes it flat, where the spar is held at the
    boom's wall instead (`tail_spars.tail_spar_loads`; its V-tail spars through the boom: the plan's Task 5)."""
    return round_designs["g1_epp_hand"]


@pytest.fixture(scope="module")
def vtail_layout(vtail_round):
    """The V-tail of saved g2_vtail at its balanced station (Task 13g: the built-up g1_vtail is retired). Task 16: the
    V-tail pusher g1_epp_hand as sized, on its own round layout without a kit (saved g2_vtail's kit inputs no longer
    build), at the V-tail kit's station 0.45 (test_fabrication_kit_vtail)."""
    from tests.cad_helpers import _fitted_layout

    return _fitted_layout(*vtail_round, station=0.45, with_propeller=True)


def test_vtail_panel_spar_moment_is_its_own_elliptic_root_moment(vtail_round, vtail_layout):
    """Per panel: each V-tail panel lifts its design load (the larger of R35's q S_panel CL_max and its gust load;
    Task 16 rewrite: R35's alone before, which the gust now exceeds) normal to its plane, elliptically along the panel
    from its root (the root block's face)."""
    from src.tools.fabrication.tail_parts import panel_start_m

    sizing, surface = vtail_round[0], vtail_layout.tail_surfaces[0]
    loads = tail_spar_loads(sizing, vtail_layout, SETTINGS)
    panel = tail_panel_load_n(sizing, vtail_layout, surface, SETTINGS)
    start = panel_start_m(vtail_layout, surface, SETTINGS)
    assert set(loads) == {"vtail_pair"}
    assert loads["vtail_pair"] == pytest.approx(
        elliptic_root_moment_nm(panel, surface.planform.semi_span_m, start), rel=REL)
    spars = tail_spar_tubes(sizing, vtail_layout, TAIL, SETTINGS)
    assert 0.0 < tube_ratio(spars["vtail_pair"], ((loads["vtail_pair"], 0.0),), SETTINGS) <= 1.0


def test_vtail_boom_loads_project_each_panel(vtail_round, vtail_layout):
    """R26 per surface: each panel's load L (normal to it; its design load, Task 16 rewrite as above) bends the boom
    through its components, L cos G (pitch) and L sin G (side); in the antisymmetric (yaw) case each panel twists it
    by its full L at its MAC station's lever."""
    sizing, surface = vtail_round[0], vtail_layout.tail_surfaces[0]
    g = math.radians(surface.dihedral_deg)
    panel = tail_panel_load_n(sizing, vtail_layout, surface, SETTINGS)
    arm = surface.planform.x_ac_m - vtail_layout.tail_boom.x_start_m
    moment, torque = tail_boom_loads(sizing, vtail_layout, SETTINGS)
    assert moment == pytest.approx(math.hypot(2.0 * panel * math.cos(g), 2.0 * panel * math.sin(g)) * arm, rel=REL)
    assert torque == pytest.approx(2.0 * panel * surface.planform.y_mac_m, rel=REL)


def test_tractor_boom_torque_is_the_fin_load_at_its_mac_height(g2_round):
    """The fin (90 deg) twists the boom by its full load at its MAC height; the flat H-tail adds no torque. Task 16
    rewrite: on the round g2's own layout, the fin's design load (was R35's, which the gust now exceeds)."""
    sizing, layout = g2_round
    fin = _panel(sizing, layout, "vtail")
    height = layout.vtail.z_root_m + layout.vtail.y_mac_m - layout.tail_boom.z_m
    assert tail_boom_loads(sizing, layout, SETTINGS)[1] == pytest.approx(fin * height, rel=REL)
