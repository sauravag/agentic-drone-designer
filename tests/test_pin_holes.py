"""Anti-rotation pin hole checks (kit-fix Task 7): edge distance e/d (ANC-18), ply net-section tension and the pin boss
width scaled with the hole it clears."""

from pathlib import Path

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.load_case_basis import (ANC18_BIRCH_FSWX_PSI, NYLON_BOLT_SHEAR_ALLOW_PA, PIN_EDGE_DISTANCE_RATIO,
                                                   PLY_TENSILE_ALLOW_PA, PSI_TO_PA)
from src.tools.fabrication.pin_holes import (
    PIN_BOSS_WIDTH_M,
    check_bolt_hole,
    check_bolt_shear,
    check_pin_hole,
    edge_distance_m,
    pin_boss_width_m,
    edge_keep_out,
    pin_tab,
    pin_tab_bottom_m,
)
from src.tools.fabrication import wing_parts
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face
from src.tools.fabrication.tubes import MIN_WEB_M, KitUnavailable, PinPlan, pin_for_load
from src.tools.fabrication.bolt_stock import M2_5, M3, M4, BoltPlan
from tests.cad_helpers import hole_centre
from tests.pod_fixtures import flat_kit

SETTINGS = DEFAULT_FABRICATION
PIN_ALLOW = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor
THINNEST_PIN_SHEET_M = min(SETTINGS.sheet_for("plate").thickness_m, SETTINGS.sheet_for("doubler").thickness_m)
# Too much for a plain 5 mm rod, enough for a plain 6 mm one (bearing F / (d t) <= allowable / FS).
FORCE_NEEDING_6MM_PLAIN = 0.95 * PIN_ALLOW * 0.006 * THINNEST_PIN_SHEET_M
# Task 7 (K-40..K-45): matched g1's 4 mm pin on master 1b5fc51 sat at 70 % chord, where its root doubler gives
# e/d 1.22. Its wing bolt is now an M3 at 37.5 % chord (the M5 at 47.5 % broke the sourced e/d) and its pin passes at
# 45 % on the 3 mm rod, the load being the root torque (11.2525 N x 45 % chord) over the 7.5 % chord lever to the bolt.
# Task 17 group (d): g1 at its capacity levers' end (root x1.06, LEVER_END_KNOBS; at the default knobs the V_C gust
# refuses its kit). Was M3 at 37.5 % and a 3 mm pin at 45 % carrying 11.252450677 x 0.45 / 0.075 N (67.51 N) on the
# default-knob g1; measured on the lever-end g1, task17-logs/d/g1-pin-probe.log (M3 at 47.5 %, 3 mm pin at 40 %,
# 67.45394108207121 N). Master's payload placement: Task 5 (wiring from the constant section) and Task 11c (G1 on the
# NextVision Raptor: on the default-knob g1 the WR-01 fallbacks, an M2.5 at 42.5 % and a 2 mm pin at 55 %, 29.946 N).
# Master merge: the Raptor g1 at its lever end (3.1812 kg) takes the M2.5 fallback bolt at 47.5 % and the stock 3 mm
# pin at 40 % (merge-logs/g1-kits-probe.log)
G1_BOLT = BoltPlan(M2_5, 0.475)
# Task 17b: g1's flat kit as the closure builds it (g1_kit): the same bolt and pin, the load 49.6112 -> 50.1971 N
# (closed design regenerated 2026-12-29; to be checked again on the final g1 references)
G1_PIN = PinPlan(rod_m=0.003, load_n=pytest.approx(50.290949243968825, rel=1e-6), plate_boss=False,
                 root_boss=False, chord_fraction=0.4)


def square_face(side_m: float) -> bd.Face:
    half = side_m / 2.0
    return rect_face(-half, -half, half, half)


def test_pin_ladder_reaches_new_rods_plain_first():
    plan = pin_for_load(FORCE_NEEDING_6MM_PLAIN, DEFAULT_FABRICATION)
    assert plan.rod_m == 0.006 and not (plan.plate_boss or plan.root_boss)


def test_g1_pin_passes_at_its_chosen_station(g1_kit):
    """Task 7 (K-40 rewrites "g1's pin unchanged"): g1's pin passes edge distance, net section and bearing at its
    chosen station. Task 16: on g1's flat kit (it was the lever-end g1's round kit)."""
    kit = g1_kit
    assert (kit.spar.bolt, kit.spar.pin) == (G1_BOLT, G1_PIN)
    _assert_built_pin_holes_meet_the_edge_distance(kit)  # fix round 1 (I1): measured on the built parts


def test_a_pin_passes_at_its_chosen_station():
    """Matched g1_epp_hand: the 3 mm pin at its chosen chord station, its load the root torque over the chord arm to
    the wing bolt. Later-queue Task 13 (d9f3a60, found at Task 15): the example flies the NightHawk2-UZ, so the
    standalone design is lighter (2.324 kg) and the pin moves from 65 % (load 9.6227 N x 45 % / 17.5 %) to 55 % chord
    (37.73 N over the 7.5 % chord arm), measured."""
    # Task 16: g1_epp_hand gets no kit from the app (round); its synthetic flat kit (pod_fixtures, pinned inputs) has
    # the rule. Re-pinned (flat kit, Task 16; gust cap): 55 -> 60 % chord, 72.895 -> 55.877 N
    kit = flat_kit("g1_epp_hand").kit
    pin = kit.spar.pin
    assert kit.spar.bolt == BoltPlan(M3, 0.475)  # Task 7 (K-45): the smallest stock bolt at R36's station
    assert pin.chord_fraction == pytest.approx(0.6) and pin.rod_m == pytest.approx(0.003)
    # Task 17: g1_epp_hand at its gust rating (conftest `designs`) and the pin loaded by the rated V_C gust torque too
    # (Task 6): 37.730686 -> 72.870584 N at 9.1 m/s (task17-logs/b3/dep1.log) -> 72.895334 N at 9.0 m/s (density at its
    # fixed point; task17-logs/density/), at the same 55 % station
    assert pin.load_n == pytest.approx(55.876922328990005, rel=1e-6)
    assert not (pin.plate_boss or pin.root_boss)
    _assert_built_pin_holes_meet_the_edge_distance(kit)  # fix round 1 (I1/C1): was e/d 1.08 by a lightening hole


# Largest oblique growth of a pin hole over its rod plus the fit clearance (a rod crossing a slab at the dihedral).
PIN_HOLE_OBLIQUE_ALLOWANCE_M = 0.0012


def _built_pin_and_bolt_holes(part, spar) -> tuple[Hole, Hole]:
    """The pin's and the wing bolt's round holes in a built part (its own outline frame): the two small round holes,
    told apart by their chord order (x runs aft in both the rib and the plate frames)."""
    lo = min(spar.pin.rod_m, spar.bolt.size.clearance_hole_m)
    hi = max(spar.pin.rod_m, spar.bolt.size.clearance_hole_m) + PIN_HOLE_OBLIQUE_ALLOWANCE_M
    small = sorted((Hole(c.X, c.Y, d) for c, d in ((hole_centre(w), 2.0 * w.edges()[0].radius)
                                                   for w in part.outline.inner_wires() if len(w.edges()) == 1)
                    if lo - 1e-6 <= d < hi), key=lambda h: h.x_m)
    assert len(small) == 2, part.label
    fore, aft = small
    return (aft, fore) if spar.pin.chord_fraction > spar.bolt.chord_fraction else (fore, aft)


def _assert_built_pin_holes_meet_the_edge_distance(kit) -> None:
    """I1/K-45: the pin's and the wing bolt's e/d on the FINISHED root doubler and both plates, every hole an edge."""
    for label in ("WR-01", "WM-R", "WM-L"):
        part = next(p for p in kit.parts if p.label == label)
        for hole in _built_pin_and_bolt_holes(part, kit.spar):
            assert edge_distance_m(hole, part.outline) / hole.diameter_m >= PIN_EDGE_DISTANCE_RATIO - 1e-6, label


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
    # Task 7 (m5): tear-out (the lower shear allowable on the same ligament) refuses below this load; the net-section
    # refusal is checked first, so it names a load over the tension limit
    with pytest.raises(KitUnavailable, match=r"^WM-R: anti-rotation pin net-section tension 15\.8 MPa > 15\.6 MPa"):
        check_pin_hole("WM-R", Hole(0.0, 0.0, d), square_face(2.0 * e), 1.01 * at_limit, t, SETTINGS)


def test_tear_out_toward_the_near_edge_over_the_shear_allowable_is_refused():
    """m5: the couple loads the pin toward its near edge; the two shear-out planes 2 (e - d/2) t carry it against the
    sourced ANC-18 F_swx (1,800 psi = 12.41 MPa) over FS."""
    d, e, t = 0.004, 0.010, 0.003
    allow = ANC18_BIRCH_FSWX_PSI * PSI_TO_PA / SETTINGS.safety_factor
    at_limit = allow * 2.0 * (e - d / 2.0) * t
    check_pin_hole("WM-R", Hole(0.0, 0.0, d), square_face(2.0 * e), at_limit, t, SETTINGS)
    with pytest.raises(KitUnavailable, match=r"^WM-R: anti-rotation pin tear-out shear 8\.4 MPa > 8\.3 MPa"):
        check_pin_hole("WM-R", Hole(0.0, 0.0, d), square_face(2.0 * e), 1.01 * at_limit, t, SETTINGS)


def test_net_section_and_tear_out_use_the_stack_thickness():
    d, e, t = 0.004, 0.010, 0.003
    load = 1.5 * ANC18_BIRCH_FSWX_PSI * PSI_TO_PA / SETTINGS.safety_factor * 2.0 * (e - d / 2.0) * t  # over on one
    check_pin_hole("WR-01", Hole(0.0, 0.0, d), square_face(2.0 * e), load, 2.0 * t, SETTINGS)  # a boss doubles t


# ----------------------------------------------------------------------------------- keep-out and bolt ---
def test_edge_keep_out_puts_every_hole_kept_a_web_clear_at_the_sourced_edge_distance():
    """C1: wiring and lightening holes keep MIN_WEB_M from the keep-out circle, so their edges sit e/d x d from the
    pin's centre (holes count as edges)."""
    pin = Hole(0.010, 0.002, 0.0034)
    ring = edge_keep_out(pin)
    assert (ring.x_m, ring.y_m) == (pin.x_m, pin.y_m)
    assert ring.diameter_m / 2.0 + MIN_WEB_M == pytest.approx(PIN_EDGE_DISTANCE_RATIO * pin.diameter_m)
    assert edge_keep_out(Hole(0.0, 0.0, 0.0005)).diameter_m == pytest.approx(0.0005)  # never smaller than the hole


def test_bolt_hole_bearing_under_the_couple_load_is_checked():
    """m3: the wing bolt reacts the pin's couple: bearing F / (d t) <= ply_bearing_allow_pa / FS."""
    d, t = 0.0055, 0.003
    allow = SETTINGS.ply_bearing_allow_pa / SETTINGS.safety_factor
    at_limit = allow * d * t
    check_bolt_hole("WR-01", Hole(0.0, 0.0, d), square_face(0.040), at_limit, t, SETTINGS)
    with pytest.raises(KitUnavailable, match=r"^WR-01: wing bolt hole bearing 10\.1 MPa > 10\.0 MPa under the pin's "
                                             r"couple load \(167 N\)$"):
        check_bolt_hole("WR-01", Hole(0.0, 0.0, d), square_face(0.040), 1.01 * at_limit, t, SETTINGS)


def test_bolt_hole_tear_out_under_the_couple_load_is_checked():
    """Task 7 (K-45): with the bolt hole at e/d >= 2.5 bearing governs at the default allowables, so a higher bearing
    allowable lets the tear-out check be reached."""
    d, t, e = 0.0055, 0.003, 0.014
    strong = SETTINGS.model_copy(update={"ply_bearing_allow_pa": 100e6})
    allow = ANC18_BIRCH_FSWX_PSI * PSI_TO_PA / strong.safety_factor
    load = 1.01 * allow * 2.0 * (e - d / 2.0) * t  # under bearing, over tear-out
    with pytest.raises(KitUnavailable, match=r"^WR-01: wing bolt hole tear-out shear 8\.4 MPa > 8\.3 MPa"):
        check_bolt_hole("WR-01", Hole(0.0, 0.0, d), square_face(2.0 * e), load, t, strong)


def test_bolt_hole_too_near_an_edge_is_refused():
    """K-45: the wing bolt's hole meets the sourced edge distance like the pin's."""
    with pytest.raises(KitUnavailable, match=r"^WM-R: wing bolt hole edge distance 6\.0 mm < 13\.7 mm \(e/d 1\.09"):
        check_bolt_hole("WM-R", Hole(0.0, 0.0, 0.0055), square_face(0.012), 1.0, 0.003, SETTINGS)


def test_the_nylon_bolt_shear_on_its_thread_root_is_checked():
    """K-47: the bolt itself, one shear plane at the plate/doubler interface, on its thread root area, against the
    sourced PA66 50 % RH yield over sqrt(3) and FS: an M3 bears 91.3 N."""
    allow = NYLON_BOLT_SHEAR_ALLOW_PA / SETTINGS.safety_factor
    at_limit = allow * M3.thread_root_area_m2
    assert at_limit == pytest.approx(91.26, abs=0.01)
    check_bolt_shear("WR-01", M3, at_limit, SETTINGS)
    with pytest.raises(KitUnavailable, match=r"^WR-01: M3 nylon wing bolt shear 20\.6 MPa on its thread root "
                                             r"\(4\.47 mm²\) > 20\.4 MPa \(PA66 at 50 % RH: yield 53 MPa / √3 / FS "
                                             r"1\.5\) under the pin's couple load \(92 N\)$"):
        check_bolt_shear("WR-01", M3, 1.01 * at_limit, SETTINGS)
    check_bolt_shear("WR-01", M4, 1.01 * at_limit, SETTINGS)  # the next size bears it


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
    wing_parts.clear_wing_rib_cache()  # Task 13n: the ribs are reused by their inputs; this test changes the code
    with pytest.raises(KitUnavailable, match=r"^WR-01: anti-rotation pin hole edge distance .* \(e/d 2\.00 < 2\.5"):
        wing_parts.wing_ribs(layout, airfoil, spar, settings)


def test_edge_distance_skips_the_hole_s_own_arcs_without_a_boolean(monkeypatch):
    """K-46: the hole's own circle (whole, or split into arcs by the kernel) is skipped edge by edge, so no fuse is
    needed: a boolean here ran tens of thousands of times in a pod search."""
    hole = Hole(0.002, 0.0, 0.004)
    drilled = square_face(0.040).cut(circle_face(hole)).faces()[0]
    monkeypatch.setattr(bd.Face, "fuse", lambda *a, **k: pytest.fail("edge_distance_m must not fuse"))
    assert edge_distance_m(hole, drilled) == pytest.approx(0.018, abs=1e-9)
    assert edge_distance_m(hole, square_face(0.040)) == pytest.approx(0.018, abs=1e-9)
    near = square_face(0.040).cut(circle_face(Hole(0.012, 0.0, 0.004))).faces()[0]  # another hole is an edge
    assert edge_distance_m(hole, near) == pytest.approx(0.008, abs=1e-9)


def test_the_finished_root_doubler_refuses_a_bolt_its_couple_load_shears(g1_kit_inputs):
    """K-47: the root doubler's finished checks shear the nylon bolt first, so a pin load the M3 cannot bear refuses
    `WR-01` naming the bolt (and the station search skips that station, then that size)."""
    import dataclasses

    layout, airfoil, spar, settings = g1_kit_inputs
    m3 = dataclasses.replace(spar, bolt=dataclasses.replace(spar.bolt, size=M3),
                             pin=dataclasses.replace(spar.pin, load_n=150.0))
    with pytest.raises(KitUnavailable, match=r"^WR-01: M3 nylon wing bolt shear 33\.5 MPa"):
        wing_parts._root_rib(layout, airfoil, m3, settings)
