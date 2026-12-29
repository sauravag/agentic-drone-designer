"""Task 7 (gust-flutter plan): tail gust loads. Each tail panel takes the larger of its R35 load and its CS-VLA
425/443 gust increment over the two wing gust cases (V_C, V_Cmax; the design's gust rating when it has one), the
V-tail panels on their panel-normal components (|cos G| vertical, |sin G| lateral). The tail boom (R26), the built-up
tail spars and the EPP tail spars (sizing and kit alike) take that load. No trim balancing load is available, so the
gust increment stands alone and the report says so."""

import math

import pytest

from src.agent import report
from src.schemas.fabrication import DEFAULT_FABRICATION, UNCHECKED_KIT_LOAD_CASES
from src.schemas.knobs import GUST_RATING_KEY
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.fabrication import epp_kit, tail_boom
from src.tools.fabrication.load_case_basis import GUST_DERIVED_VELOCITY_MS, GUST_METHOD, GUST_METHOD_BASIS
from src.tools.fabrication.tail_boom import (
    r35_panel_load_n, tail_boom_loads, tail_panel_count, tail_panel_gust_load_n, tail_panel_load_n,
)
from src.tools.fabrication.yaw_inertia import yaw_gyration
from src.tools.fabrication.tubes import elliptic_root_moment_nm
from src.tools.fabrication.tail_spars import tail_spar_loads
from src.tools.fabrication.tail_parts import panel_start_m
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures import spar_tube
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS
from src.tools.structures.gust_loads import (
    KGT_UPPER_BOUND, WingGustCase, YawGyration, panel_gust_load_n, tail_lift_slope_per_rad, tail_surface_panel_gust_n,
    vertical_gust_alleviation, vtail_gust_increment_n, wing_gust_basis, wing_gust_cases,
)
from tests.cad_helpers import fitted_layout
from tests.reference_designs import (CASES, DESIGN_KNOBS, G1_EPP_HAND_GUST_RATING_MS, G1_HAND_REFERENCE_AR,
                                     saved_kit_design)

SETTINGS = DEFAULT_FABRICATION
REL = 1e-9
STUB_WING_SPAR_KG = 0.25  # a test stand-in, not a design figure
# Task 6 decision A: g1_epp_hand's product gust rating (Task 17: 9.4 -> 9.0 m/s with the stiffer V-tail spars and the
# kit pod density at its fixed point; a rating at which its kit builds, test_wing_gust_cases)
G1_EPP_HAND_RATING_MS = G1_EPP_HAND_GUST_RATING_MS


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout) of the saved g1 kit design (H-tail and fin) on its fitted pod."""
    _, sizing, bom = saved_kit_design("g1")
    return sizing, fitted_layout(sizing, bom)


@pytest.fixture(scope="module")
def vtail():
    """The hand-launched V-tail pusher at its gust rating (Task 13g: for the retired wheeled g1_vtail)."""
    sizing = size_aircraft(CASES["g1_epp_hand"], DESIGN_KNOBS["g1_epp_hand"])
    return sizing, layout_from_sizing(sizing)


def _surface(layout, *, vertical: bool):
    return next(t for t in layout.tail_surfaces if t.is_vertical == vertical)


def _span_m(surface) -> float:
    plan = surface.planform
    return plan.semi_span_m * (2.0 if plan.is_symmetric else 1.0)


def test_tail_panel_load_is_the_larger_of_r35_and_the_gust(g1):
    sizing, layout = g1
    htail = _surface(layout, vertical=False)
    plan = htail.planform
    slope = tail_lift_slope_per_rad(_span_m(htail), plan.area_m2, is_fin=False)
    expected_gust = max(panel_gust_load_n(case, htail.dihedral_deg, plan.area_m2 / 2.0, slope)
                        for case in wing_gust_cases(wing_gust_basis(sizing)))
    gust = tail_panel_gust_load_n(sizing, layout, htail)
    assert gust == pytest.approx(expected_gust, rel=REL) and gust > 0.0  # flat: pure 425, no K_gt
    r35 = r35_panel_load_n(sizing, htail, SETTINGS)
    assert r35 == pytest.approx(tail_boom.tail_surface_load_n(sizing, plan.area_m2 / 2.0, SETTINGS), rel=REL)
    assert tail_panel_load_n(sizing, layout, htail, SETTINGS) == max(r35, gust)


def test_a_record_without_a_cruise_speed_has_no_gust_load(g1):
    sizing, layout = g1
    legacy = sizing.model_copy(update={"v_cruise_ms": None})
    for surface in layout.tail_surfaces:
        assert tail_panel_gust_load_n(legacy, layout, surface) == 0.0


def _kgt(sizing, layout, surface, slope: float) -> float:
    """K_gt of one panel from the yaw gyration estimate (CS-VLA 443), as the code under test should form it."""
    plan = surface.planform
    count = tail_panel_count(surface)
    span = plan.semi_span_m * count
    return vertical_gust_alleviation(yaw_gyration(sizing, layout, surface), plan.area_m2 / count,
                                     plan.area_m2 / span, slope)


def test_vtail_panel_gust_uses_its_normal_components(vtail):
    sizing, layout = vtail
    (surface,) = layout.tail_surfaces
    assert surface.planform.is_symmetric and 0.0 < surface.dihedral_deg < 90.0
    plan = surface.planform
    slope = tail_lift_slope_per_rad(_span_m(surface), plan.area_m2, is_fin=False)
    kgt = _kgt(sizing, layout, surface, slope)
    assert 0.0 < kgt < KGT_UPPER_BOUND
    expected = max(panel_gust_load_n(case, surface.dihedral_deg, plan.area_m2 / 2.0, slope, kgt)
                   for case in wing_gust_cases(wing_gust_basis(sizing)))
    assert tail_panel_gust_load_n(sizing, layout, surface) == pytest.approx(expected, rel=REL)
    assert tail_panel_load_n(sizing, layout, surface, SETTINGS) == max(
        r35_panel_load_n(sizing, surface, SETTINGS), tail_panel_gust_load_n(sizing, layout, surface))


def test_fin_takes_the_lateral_gust_with_k_gt_from_the_yaw_gyration(g1):
    sizing, layout = g1
    fin = _surface(layout, vertical=True)
    assert fin.dihedral_deg == 90.0 and tail_panel_count(fin) == 1
    plan = fin.planform
    slope = tail_lift_slope_per_rad(plan.semi_span_m, plan.area_m2, is_fin=True)
    kgt = _kgt(sizing, layout, fin, slope)
    assert 0.0 < kgt < KGT_UPPER_BOUND
    cases = wing_gust_cases(wing_gust_basis(sizing))
    expected = max(vtail_gust_increment_n(case, slope, plan.area_m2, kgt=kgt) for case in cases)
    gust = tail_panel_gust_load_n(sizing, layout, fin)
    assert gust == pytest.approx(expected, rel=REL)
    assert gust < max(vtail_gust_increment_n(case, slope, plan.area_m2) for case in cases)  # below the 0.88 bound


def test_without_a_mass_breakdown_the_fin_falls_back_to_the_upper_bound(g1):
    sizing, layout = g1
    legacy = sizing.model_copy(update={"empty_mass_breakdown": {}})
    fin = _surface(layout, vertical=True)
    assert yaw_gyration(legacy, layout, fin) is None
    plan = fin.planform
    slope = tail_lift_slope_per_rad(plan.semi_span_m, plan.area_m2, is_fin=True)
    cases = wing_gust_cases(wing_gust_basis(legacy))
    expected = max(vtail_gust_increment_n(case, slope, plan.area_m2) for case in cases)
    assert tail_panel_gust_load_n(legacy, layout, fin) == pytest.approx(expected, rel=REL)


# CS-VLA 443: mu_gt = 2M/(rho0 c_t a_vt S_vt) (K/l_t)^2, K_gt = 0.88 mu_gt/(5.3 + mu_gt). Worked by hand for M 5 kg,
# K 0.5 m, l_t 1.0 m, S 0.05 m^2, c 0.2 m, a 3.0 /rad, rho0 1.2249991558877558 kg/m^3:
# mu_gt = 10 / (1.22499916 x 0.2 x 3.0 x 0.05) x 0.25 = 10 / 0.0367499747 x 0.25 = 68.0273; K_gt = 0.88 x 68.0273 /
# 73.3273 = 0.81639.
def test_k_gt_is_cs_vla_443_on_the_yaw_radius_of_gyration():
    yaw = YawGyration(mass_kg=5.0, radius_m=0.5, arm_m=1.0)
    assert vertical_gust_alleviation(yaw, 0.05, 0.2, 3.0) == pytest.approx(0.81639473, rel=1e-7)
    assert vertical_gust_alleviation(None, 0.05, 0.2, 3.0) == KGT_UPPER_BOUND
    with pytest.raises(ValueError, match="arm"):
        vertical_gust_alleviation(YawGyration(5.0, 0.5, 0.0), 0.05, 0.2, 3.0)


def _only(sizing, item: str):
    """The sizing with all its MTOW booked as one item (the rest of the estimate then holds no mass)."""
    return sizing.model_copy(update={"empty_mass_breakdown": {item: sizing.mtow_kg}, "empty_mass_kg": sizing.mtow_kg})


def test_the_yaw_estimate_spreads_the_wing_across_its_projected_span(g1):
    sizing, layout = g1
    fin = _surface(layout, vertical=True)
    yaw = yaw_gyration(_only(sizing, "wing"), layout, fin)
    span = 2.0 * layout.wing.semi_span_m * math.cos(math.radians(layout.wing.dihedral_deg))
    assert yaw.mass_kg == pytest.approx(sizing.mtow_kg, rel=REL)
    assert yaw.radius_m == pytest.approx(span / math.sqrt(12.0), rel=REL)  # a uniform strip about its centre
    assert yaw.arm_m == pytest.approx(abs(fin.planform.x_ac_m - layout.wing.x_ac_m), rel=REL)


def test_the_yaw_estimate_puts_the_pod_items_along_the_fuselage(g1):
    sizing, layout = g1
    fin = _surface(layout, vertical=True)
    yaw = yaw_gyration(_only(sizing, "avionics"), layout, fin)
    assert yaw.radius_m == pytest.approx(layout.fuselage_length_m / math.sqrt(12.0), rel=REL)
    assert yaw.arm_m == pytest.approx(abs(fin.planform.x_ac_m - layout.fuselage_length_m / 2.0), rel=REL)


def test_the_yaw_estimate_books_the_whole_mtow(g1):
    sizing, layout = g1
    yaw = yaw_gyration(sizing, layout, _surface(layout, vertical=True))
    assert yaw.mass_kg == pytest.approx(sizing.mtow_kg, rel=REL)
    assert 0.0 < yaw.radius_m < layout.wing.semi_span_m


def test_tail_gust_uses_the_designs_gust_rating(g1):
    sizing, layout = g1
    rated = sizing.model_copy(update={"gust_rating_ms": GUST_UDE_AT_VC_MS / 2.0})
    for surface in layout.tail_surfaces:
        # the increment is linear in U, and both cases' gusts scale by the same U / 15.2 (gust_velocities_ms)
        assert tail_panel_gust_load_n(rated, layout, surface) == pytest.approx(
            tail_panel_gust_load_n(sizing, layout, surface) / 2.0, rel=1e-12)


def test_tail_boom_moment_grows_with_the_gust_panel_load(g1, monkeypatch):
    sizing, layout = g1
    moment, torque = tail_boom_loads(sizing, layout, SETTINGS)
    gust_governs = any(tail_panel_gust_load_n(sizing, layout, t) > r35_panel_load_n(sizing, t, SETTINGS)
                       for t in layout.tail_surfaces)
    monkeypatch.setattr(tail_boom, "tail_panel_gust_load_n", lambda *_: 0.0)
    r35_moment, r35_torque = tail_boom_loads(sizing, layout, SETTINGS)
    assert moment >= r35_moment and torque >= r35_torque
    assert (moment > r35_moment) == gust_governs


def test_built_up_tail_spars_take_the_governing_panel_load(g1):
    sizing, layout = g1
    loads = tail_spar_loads(sizing, layout, SETTINGS)
    for t in layout.tail_surfaces:
        expected = elliptic_root_moment_nm(tail_panel_load_n(sizing, layout, t, SETTINGS), t.planform.semi_span_m,
                                           panel_start_m(layout, t, SETTINGS))
        assert loads[t.name] == pytest.approx(expected, rel=REL)


def test_spar_tube_tail_panel_load_is_the_larger_of_r35_and_the_gust():
    r35 = spar_tube.tail_panel_load_n(0.05, 9.0, 12.0, SETTINGS)
    assert spar_tube.tail_panel_load_n(0.05, 9.0, 12.0, SETTINGS, gust_load_n=0.0) == r35
    assert spar_tube.tail_panel_load_n(0.05, 9.0, 12.0, SETTINGS, gust_load_n=r35 + 1.0) == r35 + 1.0
    assert spar_tube.tail_panel_load_n(0.05, 9.0, 12.0, SETTINGS, gust_load_n=r35 - 1.0) == r35


def _record_tail_loads(monkeypatch) -> list[float]:
    """Spy on the shared EPP tail spar selection (sizing imports it lazily from spar_tube, the kit by name)."""
    seen: list[float] = []
    real = spar_tube.epp_tail_spar

    def spy(panel, settings):
        seen.append(panel.load_n)
        return real(panel, settings)

    monkeypatch.setattr(spar_tube, "epp_tail_spar", spy)
    monkeypatch.setattr(epp_kit, "epp_tail_spar", spy)
    return seen


def test_epp_tail_spar_sizing_and_kit_use_the_same_gust_load(monkeypatch):
    seen = _record_tail_loads(monkeypatch)
    sizing = size_aircraft(CASES["g1_epp_hand"], {GUST_RATING_KEY: G1_EPP_HAND_RATING_MS})
    assert sizing.gust_rating_ms == G1_EPP_HAND_RATING_MS
    booked = seen[-len(sizing.tail_surfaces):]  # the last sizing pass: one selection per surface
    seen.clear()
    epp_kit.epp_tail_spars(sizing, SETTINGS)
    assert seen == pytest.approx(booked, rel=1e-6)
    foam = epp_kit.kit_epp_foam(sizing)
    for surface, load in zip(sizing.tail_surfaces, seen):
        count = 2 if surface.is_symmetric else 1
        r35 = spar_tube.tail_panel_load_n(surface.area_m2 / count, foam.v_stall_ms, foam.v_loiter_ms, SETTINGS)
        slope = tail_lift_slope_per_rad(surface.span_m, surface.area_m2, is_fin=not surface.is_symmetric)
        # K_gt at its upper bound: sizing books the EPP tail spars before its mass breakdown exists (ruling I1)
        gust = max(panel_gust_load_n(case, surface.dihedral_deg, surface.area_m2 / count, slope)
                   for case in wing_gust_cases(wing_gust_basis(sizing)))
        assert gust > 0.0 and load == pytest.approx(max(r35, gust), rel=REL)


def test_tail_gust_is_no_longer_listed_as_unchecked():
    assert "tail gust" not in UNCHECKED_KIT_LOAD_CASES
    assert UNCHECKED_KIT_LOAD_CASES == ("cruise-speed torsion", "landing loads (gear attachment, battery retention)")


def test_tail_gust_note_is_taken_from_its_basis():
    body = report.TAIL_GUST_NOTE.removeprefix("Tail gust: ")
    assert body != report.TAIL_GUST_NOTE
    for sentence in body.split(". "):
        assert sentence.rstrip(".") in GUST_METHOD_BASIS
    assert "balancing" in body and "not included" in body
    assert "CS-VLA 425" in body and "443" in body
    assert not hasattr(report, "TAIL_GUST_SCOPE_NOTE")


def test_gust_method_is_cs_vla():
    assert GUST_METHOD == "CS-VLA 341 (Pratt), 425, 443"
    assert "Out of scope" not in GUST_METHOD_BASIS
    assert "AEP-83" in GUST_METHOD_BASIS and "CS-VLA" in GUST_METHOD_BASIS


def test_gust_figures_are_ed_a():
    assert GUST_DERIVED_VELOCITY_MS == 15.2
    assert math.isclose(GUST_DERIVED_VELOCITY_MS, GUST_UDE_AT_VC_MS)


def test_epp_sizing_books_its_tail_spars_with_the_runs_settings(monkeypatch):
    """Review I2: with a kit structure, the tail spars are selected with the run's settings, as the wing spar is."""
    from src.tools.sizing import mass_model  # noqa: PLC0415
    from src.tools.sizing.kit_structure import KitStructure  # noqa: PLC0415

    run_settings = SETTINGS.model_copy()  # equal values, a distinct object: identity tells which one was passed
    seen = []
    real = mass_model.epp_tail_spar_mass_kg

    def spy(surface, foam, wing, settings=SETTINGS):
        seen.append(settings)
        return real(surface, foam, wing, settings)

    monkeypatch.setattr(mass_model, "epp_tail_spar_mass_kg", spy)
    # the wing spar's own kit checks are not under test here: a fixed spar mass keeps sizing on the tail call
    monkeypatch.setattr(mass_model, "epp_wing_spar_mass_kg", lambda *_, **__: STUB_WING_SPAR_KG)
    size_aircraft(CASES["g1_epp_hand"], {GUST_RATING_KEY: G1_EPP_HAND_RATING_MS},
                  kit_structure=KitStructure(run_settings, 0.176))
    assert seen and all(s is run_settings for s in seen)


def test_one_rule_counts_a_tail_surfaces_panels(g1):
    """Review minor 3: the panel count has one home (gust_loads.panel_count), used by the kit, EPP sizing and the
    gust maths alike."""
    from src.tools.sizing import epp_mass  # noqa: PLC0415
    from src.tools.structures.gust_loads import panel_count  # noqa: PLC0415

    assert (panel_count(True), panel_count(False)) == (2, 1)
    assert all(tail_panel_count(t) == panel_count(t.planform.is_symmetric) for t in g1[1].tail_surfaces)
    assert not hasattr(epp_mass, "TAIL_PANELS_MIRRORED")


# Review minor 4: g1_hand's tail gust inputs at AR 9.07 (task7-logs/g1_hand-inputs.log), fixed here so the pins do not
# move with the design. V_C 18.0 m/s at 15.2 m/s, V_Cmax 22.68 m/s at 7.6 m/s, wing K_g 0.38393434913138713.
G1_HAND_HTAIL = (0.39363908293572425, 1.2548132656865312)  # area m^2, tip-to-tip span m
G1_HAND_FIN = (0.28574179153374973, 0.6546851818245352)  # area m^2, height m
G1_HAND_CASES = (WingGustCase("V_C", 18.0, 15.2, 7.997036047984488, 0.38393434913138713),
                 WingGustCase("V_Cmax", 22.68, 7.6, 5.408132710230228, 0.38393434913138713))


def test_hand_worked_g1_hand_tail_gust_loads_at_the_upper_bound():
    # fin, CS-VLA 443 at K_gt 0.88 (no yaw estimate): a = Helmbold(1.55 x 0.65469^2 / 0.28574) = 2.8831284684 /rad;
    # L = 0.5 x 1.22499916 x 0.88 x 15.2 x 18.0 x 2.8831284684 x 0.2857417915 = 121.4905 N (V_C; V_Cmax gives
    # 0.5 x 1.22499916 x 0.88 x 7.6 x 22.68 x ... = 76.539 N)
    assert tail_lift_slope_per_rad(G1_HAND_FIN[1], G1_HAND_FIN[0], is_fin=True) == pytest.approx(2.8831284684, rel=1e-9)
    fin = tail_surface_panel_gust_n(G1_HAND_CASES, 90.0, *G1_HAND_FIN, is_symmetric=False)
    assert fin == pytest.approx(121.4905, abs=1e-4)
    # H-tail, CS-VLA 425 (wing K_g, downwash factor 1): a = Helmbold(1.25481^2 / 0.39364) = 3.8832220775 /rad; per
    # panel L = 0.5 x 1.22499916 x 0.383934349 x 15.2 x 18.0 x 3.8832220775 x 0.39363908 / 2 = 49.1744 N
    assert tail_lift_slope_per_rad(G1_HAND_HTAIL[1], G1_HAND_HTAIL[0], is_fin=False) == pytest.approx(
        3.8832220775, rel=1e-9)
    htail = tail_surface_panel_gust_n(G1_HAND_CASES, 0.0, *G1_HAND_HTAIL, is_symmetric=True)
    assert htail == pytest.approx(49.1744, abs=1e-4)


# Review minor 1: g1_hand at its Task 6 lever end (AR 9.07) is a kit/no-kit cycle. With the tail gust its pass 2
# (6.574 kg) is refused on the overwrap, so it resolves to pass 1 (task7-logs/g1_hand-limits.log).
G1_HAND_AR = G1_HAND_REFERENCE_AR  # held in tests/reference_designs.py (Task 13q)
# Master merge: g1_hand on the NextVision Raptor (payload placement Task 11c) at the same AR: pass 1 4.4168 kg, as
# built 4.6958 kg, pass 2 (4.829 kg) refused at its wing spar (merge-logs/g1-hand-closed-probe.log)
G1_HAND_RESOLVED_MTOW_KG = 4.4168
# Task 10 (Task 17 re-pin; notes, Task 10 table): the stiffer tail tubes move the as-built mass 6.3588 -> 6.3894 kg and
# the refused pass 2 6.574 -> 6.606 kg (task17-logs/e/g1-hand-cycle-probe.log)
G1_HAND_AS_BUILT_KG = 4.6958


@pytest.fixture(scope="module")
def g1_hand_closed(tmp_path_factory):
    from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: PLC0415
    from src.tools.as_built.closure import size_as_built  # noqa: PLC0415
    from src.tools.database.seed_data import seed_database  # noqa: PLC0415

    db = seed_database(tmp_path_factory.mktemp("g1-hand") / "cots_catalog.db")
    return size_as_built(CASES["g1_hand"], {"aspect_ratio": G1_HAND_AR}, DEFAULT_ASSUMPTIONS, SETTINGS, db)


def test_g1_hand_resolves_its_kit_cycle_to_pass_one(g1_hand_closed):
    from src.tools.as_built.limits import as_built_limit_failures  # noqa: PLC0415

    closed = g1_hand_closed
    sizing = closed.sizing
    assert closed.built is not None and sizing.structure_source == "kit (cycle-resolved; model breakdown)"
    assert sizing.mtow_kg == pytest.approx(G1_HAND_RESOLVED_MTOW_KG, abs=5e-4)
    assert any("pass 2: 4.829 kg, kit no" in note for note in closed.warning_notes)
    as_built = sizing.mtow_kg + math.fsum(mass - sizing.empty_mass_breakdown.get(key, 0.0)
                                          for key, mass in closed.built.items.items())
    assert as_built == pytest.approx(G1_HAND_AS_BUILT_KG, abs=5e-4)
    # K-70 at the as-built mass: hand-launch mass (9.07 kg), kit cap (Group 1) and reserve (17 % >= 15 %) hold; the
    # stall does not: sized on the 8.33 m/s hand-launch stall cap, any heavier as-built mass breaks it (8.61 m/s; 8.59
    # before Task 10's tail tubes; master merge, on the Raptor: 8.59 m/s at 4.696 kg)
    (failure,) = as_built_limit_failures(CASES["g1_hand"], sizing, closed.bom, as_built)
    assert "hand-launch stall cap" in failure and "8.59 m/s" in failure


def test_g1_hand_stall_failure_says_why_and_what_to_change(g1_hand_closed):
    """Task 18 (user ruling): a run that ends on the hand-launch stall says plainly that the gust-sized structure made
    the as-built aircraft stall above the limit, with the run's own figures, and what the user could change; the web
    form and API read the same failure (`gate_text`)."""
    from src.tools.as_built.limits import as_built_limit_failures  # noqa: PLC0415
    from src.ui import gate_text  # noqa: PLC0415

    sizing = g1_hand_closed.sizing
    as_built = sizing.mtow_kg + math.fsum(mass - sizing.empty_mass_breakdown.get(key, 0.0)
                                          for key, mass in g1_hand_closed.built.items.items())
    (failure,) = as_built_limit_failures(CASES["g1_hand"], sizing, g1_hand_closed.bom, as_built)
    assert "sized for the gust cases" in failure and "stalls at 8.59 m/s" in failure  # 8.61 before the master merge
    assert "above the 8.33 m/s hand-launch stall cap" in failure
    assert all(fix in failure for fix in ("a bigger wing", "a lighter payload"))
    assert "gust rating" not in failure  # the rating is rule-only (knobs.py): no user path sets it
    assert failure in gate_text._agreement_failure((failure,), True)
