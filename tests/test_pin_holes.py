"""Anti-rotation pin hole checks (kit-fix Task 7): edge distance e/d (ANC-18), ply net-section tension and the pin boss
width scaled with the hole it clears."""

from pathlib import Path

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.load_case_basis import PIN_EDGE_DISTANCE_RATIO, PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.pin_holes import (
    PIN_BOSS_WIDTH_M,
    check_pin_hole,
    edge_distance_m,
    pin_boss_width_m,
    pin_tab,
    pin_tab_bottom_m,
)
from src.tools.fabrication import wing_parts
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.fabrication.tubes import KitUnavailable, PinPlan, pin_for_load
from tests.test_dbox_ladder import build_matched_kit

SETTINGS = DEFAULT_FABRICATION
PIN_ALLOW = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor
THINNEST_PIN_SHEET_M = min(SETTINGS.sheet_for("plate").thickness_m, SETTINGS.sheet_for("doubler").thickness_m)
# Too much for a plain 5 mm rod, enough for a plain 6 mm one (bearing F / (d t) <= allowable / FS).
FORCE_NEEDING_6MM_PLAIN = 0.95 * PIN_ALLOW * 0.006 * THINNEST_PIN_SHEET_M
# Task 7 (K-40/K-41/K-42): matched g1's 4 mm pin on master 1b5fc51 sat at 70 % chord, where its root doubler gives
# e/d 1.22. Its pin now passes at 40 % chord on the 3 mm rod, the load being the root torque (11.2525 N x 45 % chord)
# over the 7.5 % chord arm to the wing bolt.
G1_PIN = PinPlan(rod_m=0.003, load_n=pytest.approx(11.252450677 * 0.45 / 0.075, rel=1e-6), plate_boss=False,
                 root_boss=False, chord_fraction=0.40)


def square_face(side_m: float) -> bd.Face:
    half = side_m / 2.0
    return rect_face(-half, -half, half, half)


def test_pin_ladder_reaches_new_rods_plain_first():
    plan = pin_for_load(FORCE_NEEDING_6MM_PLAIN, DEFAULT_FABRICATION)
    assert plan.rod_m == 0.006 and not (plan.plate_boss or plan.root_boss)


def test_g1_pin_passes_at_its_chosen_station(designs):
    """Task 7 (K-40 rewrites "g1's pin unchanged"): g1's pin passes edge distance, net section and bearing at its
    chosen station."""
    kit = build_matched_kit(designs, "g1")
    assert kit.spar.pin == G1_PIN
    assert "WR-01" in {p.label for p in kit.parts}  # built, so its pin hole passed `check_pin_hole`


def test_a_pin_passes_at_its_chosen_station(designs):
    """Matched g1_epp_hand: 70 % chord is too shallow for even the 3 mm pin; at 65 % the root doubler takes it, its
    load the root torque (9.6227 N x 45 % chord) over the 17.5 % chord arm to the wing bolt."""
    pin = build_matched_kit(designs, "g1_epp_hand").spar.pin
    assert pin.chord_fraction == pytest.approx(0.65) and pin.rod_m == pytest.approx(0.003)
    assert pin.load_n == pytest.approx(9.6226891 * 0.45 / 0.175, rel=1e-6)
    assert not (pin.plate_boss or pin.root_boss)


def test_hole_too_near_edge_is_refused():
    with pytest.raises(KitUnavailable, match=r"WM-R.*edge distance .* < .* \(e/d"):
        check_pin_hole("WM-R", Hole(0.004, 0.0, 0.004), square_face(0.010), 100.0, 0.003, DEFAULT_FABRICATION)


def test_boss_width_scales_with_rod():
    assert pin_boss_width_m(0.008) > pin_boss_width_m(0.004) >= PIN_BOSS_WIDTH_M


def test_fuselage_parts_stays_under_800_lines():
    assert len(Path("src/tools/fabrication/fuselage_parts.py").read_text().splitlines()) <= 800


# ------------------------------------------------------------------------------------------ edge distance ---
def test_edge_distance_is_centre_to_nearest_edge_ignoring_the_hole_itself():
    hole = Hole(0.002, 0.0, 0.004)
    drilled = square_face(0.040).cut(circle_face(hole)).faces()[0]
    assert edge_distance_m(hole, drilled) == pytest.approx(0.018, abs=1e-9)  # 20 mm half side - 2 mm offset
    assert edge_distance_m(hole, square_face(0.040)) == pytest.approx(0.018, abs=1e-9)  # undrilled: the same


def test_edge_distance_counts_an_opening_as_an_edge():
    hole = Hole(0.0, 0.0, 0.004)
    with_opening = square_face(0.060).cut(rect_face(0.012, -0.005, 0.020, 0.005)).faces()[0]
    assert edge_distance_m(hole, with_opening) == pytest.approx(0.012, abs=1e-9)


def test_hole_exactly_at_the_sourced_edge_distance_passes():
    d = 0.004
    check_pin_hole("WR-01", Hole(0.0, 0.0, d), square_face(2.0 * PIN_EDGE_DISTANCE_RATIO * d), 1.0, 0.003, SETTINGS)


def test_edge_distance_refusal_names_the_part_and_its_e_over_d():
    with pytest.raises(KitUnavailable) as err:  # 6 mm from the hole centre to the edge, 4 mm hole: e/d 1.50
        check_pin_hole("WR-01", Hole(0.0, 0.0, 0.004), square_face(0.012), 1.0, 0.003, SETTINGS)
    assert str(err.value) == ("WR-01: anti-rotation pin hole edge distance 6.0 mm < 10.0 mm (e/d 1.50 < 2.5, "
                              "ANC-18 2.9050)")


# ------------------------------------------------------------------------------------------ net section ---
def test_net_section_tension_over_the_allowable_is_refused():
    d, e, t = 0.004, 0.010, 0.003  # e/d = 2.5: the ligament either side w - d = 2 e - d = 16 mm
    allow = PLY_TENSILE_ALLOW_PA / SETTINGS.safety_factor
    at_limit = allow * (2.0 * e - d) * t
    check_pin_hole("WM-R", Hole(0.0, 0.0, d), square_face(2.0 * e), at_limit, t, SETTINGS)
    with pytest.raises(KitUnavailable, match=r"^WM-R: anti-rotation pin net-section tension 15\.8 MPa > 15\.6 MPa"):
        check_pin_hole("WM-R", Hole(0.0, 0.0, d), square_face(2.0 * e), 1.01 * at_limit, t, SETTINGS)


def test_net_section_uses_the_stack_thickness():
    d, e, t = 0.004, 0.010, 0.003
    load = 1.5 * PLY_TENSILE_ALLOW_PA / SETTINGS.safety_factor * (2.0 * e - d) * t  # over on one sheet
    check_pin_hole("WR-01", Hole(0.0, 0.0, d), square_face(2.0 * e), load, 2.0 * t, SETTINGS)  # a boss doubles t


# ------------------------------------------------------------------------------------------ boss width ---
def test_boss_width_is_the_clear_edge_distance_of_the_hole_it_clears():
    d = 0.0065
    assert pin_boss_width_m(d) == pytest.approx((PIN_EDGE_DISTANCE_RATIO - 0.5) * d)
    assert pin_boss_width_m(0.001) == PIN_BOSS_WIDTH_M  # a small hole keeps the R31 minimum annulus


def test_a_boss_ring_of_the_scaled_width_meets_the_edge_distance():
    hole = Hole(0.0, 0.0, 0.0065)
    ring = circle_face(Hole(0.0, 0.0, hole.diameter_m + 2.0 * pin_boss_width_m(hole.diameter_m)))
    check_pin_hole("WR-PD", hole, ring, 1.0, 0.006, SETTINGS)


# ------------------------------------------------------------------------------- wing-box plate pin tab ---
PLATE_SHEET_M = SETTINGS.sheet_for("plate").thickness_m
CRUTCH_T_M = SETTINGS.sheet_for("crutch").thickness_m
TAB_PIN = Hole(0.100, 0.050, 0.0045)  # reach 2.5 d = 11.25 mm
BODY_X = (0.050, 0.114)  # the plate body ends 14 mm aft of the pin (the pin former's slot beyond)


def test_a_plate_whose_bottom_is_far_enough_needs_no_tab():
    bottom = TAB_PIN.y_m - 0.0129
    assert pin_tab_bottom_m(TAB_PIN, bottom, PLATE_SHEET_M) == bottom
    assert pin_tab(TAB_PIN, BODY_X, bottom, PLATE_SHEET_M, CRUTCH_T_M, "WM-R") == []


def test_a_plate_too_shallow_under_its_pin_grows_a_tab_to_e_over_d_plus_a_sheet():
    bottom = TAB_PIN.y_m - 0.0094  # g1's plate: 9.4 mm under the pin, e/d 2.09
    expected = TAB_PIN.y_m - PIN_EDGE_DISTANCE_RATIO * TAB_PIN.diameter_m - PLATE_SHEET_M
    assert pin_tab_bottom_m(TAB_PIN, bottom, PLATE_SHEET_M) == pytest.approx(expected)
    (tab,) = pin_tab(TAB_PIN, BODY_X, bottom, PLATE_SHEET_M, CRUTCH_T_M, "WM-R")
    box = tab.bounding_box()
    assert (box.min.Y, box.max.Y) == pytest.approx((expected, bottom))
    assert (box.min.X, box.max.X) == pytest.approx((TAB_PIN.x_m - (TAB_PIN.y_m - expected), BODY_X[1]))  # in the body
    plate = rect_face(BODY_X[0], bottom, BODY_X[1], TAB_PIN.y_m + 0.020).fuse(tab).clean().faces()[0]
    check_pin_hole("WM-R", TAB_PIN, plate, 10.0, PLATE_SHEET_M, SETTINGS)  # the tab gives the plate its e/d


def test_a_pin_tab_that_would_reach_the_crutch_is_refused():
    low_pin = Hole(0.100, CRUTCH_T_M / 2.0 + 0.012, 0.0045)
    with pytest.raises(KitUnavailable, match=r"^WM-L: the tab the anti-rotation pin hole needs below the plate "
                                             r"\(\d+\.\d mm\) would reach down to the crutch$"):
        pin_tab(low_pin, BODY_X, low_pin.y_m - 0.008, PLATE_SHEET_M, CRUTCH_T_M, "WM-L")


# ---------------------------------------------------------------------- the build re-checks the root doubler ---
DBOX_LIKE_E_OVER_D = 2.0  # the inset left above the pin hole, in hole diameters


def test_a_root_doubler_shallower_at_build_than_the_station_search_saw_refuses(g1_kit_inputs, monkeypatch):
    """The pin station is chosen on the strength-only spar plan's root profile (no D-box); the kit cuts the root
    doubler from the stiffened plan's profile, whose skin a D-box insets (R45). The build re-checks the pin hole on the
    profile it cuts: a root doubler shallower at the pin than the search saw refuses with WR-01's edge distance
    instead of building a kit with a bad pin hole."""
    layout, airfoil, spar, settings = g1_kit_inputs
    assert wing_parts.wing_ribs(layout, airfoil, spar, settings)  # as planned, the root doubler takes the pin
    pin = wing_parts._root_hole(layout, airfoil, spar, settings, spar.pin.chord_fraction, spar.pin.rod_m)
    reach, root_chord = DBOX_LIKE_E_OVER_D * pin.diameter_m, layout.wing.chord_at(spar.joint_y_m)
    real = wing_parts._wing_rib_profile

    def inset_over_the_pin(airfoil_, chord, member, spar_, settings_):
        profile = real(airfoil_, chord, member, spar_, settings_)
        if abs(chord - root_chord) > 1e-12:
            return profile
        notch = rect_face(pin.x_m - 2.0 * reach, pin.y_m + reach, pin.x_m + 2.0 * reach, pin.y_m + 1.0)
        return profile.cut(notch).faces()[0]

    monkeypatch.setattr(wing_parts, "_wing_rib_profile", inset_over_the_pin)
    with pytest.raises(KitUnavailable, match=r"^WR-01: anti-rotation pin hole edge distance .* \(e/d 2\.00 < 2\.5"):
        wing_parts.wing_ribs(layout, airfoil, spar, settings)
