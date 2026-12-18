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
from src.tools.fabrication.tubes import elliptic_root_moment_nm
from src.tools.fabrication.wing_parts import panel_start_m, tail_spar_loads
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.structures import spar_tube
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS
from src.tools.structures.gust_loads import (
    panel_gust_load_n, tail_lift_slope_per_rad, vtail_gust_increment_n, wing_gust_basis, wing_gust_cases,
)
from tests.cad_helpers import fitted_layout
from tests.reference_designs import CASES, saved_kit_design

SETTINGS = DEFAULT_FABRICATION
REL = 1e-9
G1_EPP_HAND_RATING_MS = 9.4  # Task 6 decision A: the largest V_C gust g1_epp_hand closes at (test_wing_gust_cases)


@pytest.fixture(scope="module")
def g1():
    """(sizing, layout) of the saved g1 kit design (H-tail and fin) on its fitted pod."""
    _, sizing, bom = saved_kit_design("g1")
    return sizing, fitted_layout(sizing, bom)


@pytest.fixture(scope="module")
def g1_vtail():
    sizing = size_aircraft(CASES["g1_vtail"])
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
    gust = tail_panel_gust_load_n(sizing, htail)
    assert gust == pytest.approx(expected_gust, rel=REL) and gust > 0.0
    r35 = r35_panel_load_n(sizing, htail, SETTINGS)
    assert r35 == pytest.approx(tail_boom.tail_surface_load_n(sizing, plan.area_m2 / 2.0, SETTINGS), rel=REL)
    assert tail_panel_load_n(sizing, htail, SETTINGS) == max(r35, gust)


def test_a_record_without_a_cruise_speed_has_no_gust_load(g1):
    sizing, layout = g1
    legacy = sizing.model_copy(update={"v_cruise_ms": None})
    for surface in layout.tail_surfaces:
        assert tail_panel_gust_load_n(legacy, surface) == 0.0


def test_vtail_panel_gust_uses_its_normal_components(g1_vtail):
    sizing, layout = g1_vtail
    (surface,) = layout.tail_surfaces
    assert surface.planform.is_symmetric and 0.0 < surface.dihedral_deg < 90.0
    plan = surface.planform
    slope = tail_lift_slope_per_rad(_span_m(surface), plan.area_m2, is_fin=False)
    expected = max(panel_gust_load_n(case, surface.dihedral_deg, plan.area_m2 / 2.0, slope)
                   for case in wing_gust_cases(wing_gust_basis(sizing)))
    assert tail_panel_gust_load_n(sizing, surface) == pytest.approx(expected, rel=REL)
    assert tail_panel_load_n(sizing, surface, SETTINGS) == max(r35_panel_load_n(sizing, surface, SETTINGS),
                                                                tail_panel_gust_load_n(sizing, surface))


def test_fin_takes_the_lateral_gust(g1):
    sizing, layout = g1
    fin = _surface(layout, vertical=True)
    assert fin.dihedral_deg == 90.0 and tail_panel_count(fin) == 1
    plan = fin.planform
    slope = tail_lift_slope_per_rad(plan.semi_span_m, plan.area_m2, is_fin=True)
    expected = max(vtail_gust_increment_n(case, slope, plan.area_m2)
                   for case in wing_gust_cases(wing_gust_basis(sizing)))
    assert tail_panel_gust_load_n(sizing, fin) == pytest.approx(expected, rel=REL)


def test_tail_gust_uses_the_designs_gust_rating(g1):
    sizing, layout = g1
    rated = sizing.model_copy(update={"gust_rating_ms": GUST_UDE_AT_VC_MS / 2.0})
    for surface in layout.tail_surfaces:
        # the increment is linear in U, and both cases' gusts scale by the same U / 15.2 (gust_velocities_ms)
        assert tail_panel_gust_load_n(rated, surface) == pytest.approx(
            tail_panel_gust_load_n(sizing, surface) / 2.0, rel=1e-12)


def test_tail_boom_moment_grows_with_the_gust_panel_load(g1, monkeypatch):
    sizing, layout = g1
    moment, torque = tail_boom_loads(sizing, layout, SETTINGS)
    gust_governs = any(tail_panel_gust_load_n(sizing, t) > r35_panel_load_n(sizing, t, SETTINGS)
                       for t in layout.tail_surfaces)
    monkeypatch.setattr(tail_boom, "tail_panel_gust_load_n", lambda *_: 0.0)
    r35_moment, r35_torque = tail_boom_loads(sizing, layout, SETTINGS)
    assert moment >= r35_moment and torque >= r35_torque
    assert (moment > r35_moment) == gust_governs


def test_built_up_tail_spars_take_the_governing_panel_load(g1):
    sizing, layout = g1
    loads = tail_spar_loads(sizing, layout, SETTINGS)
    for t in layout.tail_surfaces:
        expected = elliptic_root_moment_nm(tail_panel_load_n(sizing, t, SETTINGS), t.planform.semi_span_m,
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
