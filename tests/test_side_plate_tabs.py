"""The plywood tabs that carry the wing's side plates in the pod's formers, and the plates themselves. Expected values
are worked by hand in the comments, not read back from the code. The round kits' own figures went with the round kit
(Task 16); the flat wing box's are in tests/test_flat_wing_box.py."""

import dataclasses
import math
import random
from typing import Any, Final

import build123d as bd
import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.aero_cad import cad_packer
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.schemas.kit_readiness import kit_fault
from src.tools.fabrication.load_case_basis import PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.fabrication.side_plate_geometry import glue_patch
from src.tools.fabrication.side_plate_tabs import (NOT_CHECKED, TAB_OPTIONS, FormerWood, GluePatch, PlateHole,
                                                   SidePlate, TabGeometry, TabRefusal, choose_tabs, fore_tab_load_n,
                                                   pin_tab_load_n, plate_checks, side_load_n, tab_checks)
from src.tools.fabrication.wing_joint_loads import JointCase
from tests.gate_fixtures import cad_artifacts

S = DEFAULT_FABRICATION
SEED: Final[int] = 72
RANDOM_CASES: Final[int] = 300
G: Final[TabGeometry] = TabGeometry(tab_sheets=2, former_sheets=1, tab_height_m=0.012, wood_over_m=0.024, posts_m=0.020,
                                    gap_m=0.100, socket_m=0.020, plate_span_m=0.100)
CASE: Final[JointCase] = JointCase("unsymmetrical lift", lift_n=200.0, torque_nm=2.0, roll_nm=10.0)
# a 14 mm sleeve in an 18 mm deep plate, 2 mm of wood above and below its hole; a boss with 6 mm above and 8 below
BOLT: Final[PlateHole] = PlateHole("the wing bolt's hole", from_pin_tab_m=0.040, diameter_m=0.003, over_m=0.008,
                                   under_m=0.007)
# the second tab sheet's lap: 10 x 16 mm, its middle 5 mm behind the former. J = 160 x (100 + 256) / 12 = 4747 mm4
LAP: Final[GluePatch] = GluePatch(area_m2=160e-6, polar_m4=4746.7e-12, reach_m=0.009434, arm_m=0.005)
PLATE: Final[SidePlate] = SidePlate(
    depth_m=0.018, hole_m=0.0144, sleeve_od_m=0.014, over_m=0.002, under_m=0.002, boss_over_m=0.006, boss_under_m=0.008,
    boss_glue_m2=280e-6, lap=LAP, pin_from_pin_tab_m=0.015, bolt_from_pin_tab_m=0.040, holes=(BOLT,))
WITH_PLATE: Final[TabGeometry] = dataclasses.replace(G, plate=PLATE)


def _ratios(checks: tuple[tabs.TabCheck, ...]) -> dict[str, float]:
    return {check.name: check.ratio for check in checks}


# ------------------------------------------------------------------------------------------------ the loads ---
def test_the_fore_tab_takes_its_lever_share() -> None:
    # one side: 200/2 + 10/0.100 = 200 N; fore 200 x 80/100 + (2/2)/0.100 = 170 N; pin 200 x 20/100 + 10 = 50 N
    assert side_load_n(CASE, G) == pytest.approx(200.0)
    assert fore_tab_load_n(CASE, G) == pytest.approx(170.0)
    assert pin_tab_load_n(CASE, G) == pytest.approx(50.0)


@pytest.mark.parametrize("signs", [(-1, 1, 1), (1, -1, 1), (1, 1, -1), (-1, -1, -1)])
def test_which_way_a_load_acts_does_not_matter(signs: tuple[int, int, int]) -> None:
    lift, torque, roll = signs
    case = JointCase("x", 200.0 * lift, 2.0 * torque, 10.0 * roll)
    assert (fore_tab_load_n(case, G), pin_tab_load_n(case, G)) == pytest.approx((170.0, 50.0))


def test_the_tabs_loads_are_the_beams_own_statics() -> None:
    """Statics, not the formula: a plate on two supports with the sleeve's and the pin's forces on it, both plates and
    both ways round. The largest reaction is the load the code gives, 300 random joints."""
    rnd = random.Random(SEED)
    for _ in range(RANDOM_CASES):
        gap, span = rnd.uniform(0.05, 0.4), rnd.uniform(0.06, 0.3)
        socket, pin = rnd.uniform(0.0, 0.5) * gap, rnd.uniform(0.6, 1.0) * gap
        lift, torque, roll = rnd.uniform(-900.0, 900.0), rnd.uniform(-20.0, 20.0), rnd.uniform(-60.0, 60.0)
        fore, aft = [], []
        for side in (1.0, -1.0):
            up = lift / 2.0 + side * roll / span
            for way in (1.0, -1.0):
                pair = way * torque / 2.0 / (pin - socket)  # up at the pin, down at the sleeve
                reaction = ((up - pair) * socket + pair * pin) / gap
                aft += [abs(reaction)]
                fore += [abs(up - reaction)]
        joint = dataclasses.replace(G, gap_m=gap, socket_m=socket, plate_span_m=span)
        case = JointCase("x", lift, torque, roll)
        assert fore_tab_load_n(case, joint) == pytest.approx(max(fore), rel=1e-9)
        assert pin_tab_load_n(case, joint) == pytest.approx(max(aft), rel=1e-9)


# --------------------------------------------------------------------------------- the tabs and the formers ---
def test_the_fore_tabs_checks_by_hand() -> None:
    r = _ratios(tab_checks(G, (CASE,), S))
    assert r["fore tab bearing"] == pytest.approx(170 / 18 / 10.0, rel=1e-3)                # 6 x 3 mm2; 15 MPa / 1.5
    assert r["fore tab shear"] == pytest.approx(1.5 * 170 / 72 / (7 / 1.5), rel=1e-3)       # 12 x 6 mm2
    assert r["former over the tab"] == pytest.approx(1.5 * 170 / 72 / (7 / 1.5), rel=1e-3)  # 24 x 3 mm2
    assert r["former beside the tab"] == pytest.approx(170 / 60 / (23.44 / 1.5), rel=1e-3)  # 20 x 3 mm2
    # 170 N 1.5 mm out on a 6 x 12 mm section: 255 / 144 = 1.771 MPa
    assert r["fore tab bending"] == pytest.approx(1.771 / (23.44 / 1.5), rel=1e-3)


def test_the_pin_tabs_checks_have_one_sheet_each_whatever_the_fore_tab_has() -> None:
    thick = dataclasses.replace(G, former_sheets=3)
    for geometry in (G, thick):
        r = _ratios(tab_checks(geometry, (CASE,), S))
        assert r["pin tab bearing"] == pytest.approx(50 / 9 / 10.0, rel=1e-3)                   # 3 x 3 mm2
        assert r["pin tab shear"] == pytest.approx(1.5 * 50 / 36 / (7 / 1.5), rel=1e-3)         # 12 x 3 mm2
        assert r["pin former over the tab"] == pytest.approx(1.5 * 50 / 72 / (7 / 1.5), rel=1e-3)
        assert r["pin former beside the tab"] == pytest.approx(50 / 60 / (23.44 / 1.5), rel=1e-3)


def test_the_pin_former_has_its_own_wood() -> None:
    cut = dataclasses.replace(G, pin_former=FormerWood(wood_over_m=0.012, posts_m=0.010))
    whole, less = _ratios(tab_checks(G, (CASE,), S)), _ratios(tab_checks(cut, (CASE,), S))
    for name in ("pin former over the tab", "pin former beside the tab"):
        assert less[name] == pytest.approx(2.0 * whole[name])
    assert less["former over the tab"] == whole["former over the tab"]


def test_the_plate_ahead_of_the_sleeve_by_hand() -> None:
    r = _ratios(tab_checks(WITH_PLATE, (CASE,), S))
    assert r["plate ahead of the sleeve"] == pytest.approx(1.5 * 170 / (18 * 6) / (7 / 1.5), rel=1e-3)
    # 170 N x 20 mm over a lever of 14.4 + 2 = 16.4 mm: 207.3 N on (2 + 6) x 3 mm2
    assert r["plate across the sleeve's hole"] == pytest.approx(207.3 / 24 / (23.44 / 1.5), rel=1e-3)
    # half the load, 85 N, on 160 mm2: 0.5313 MPa. It acts in the middle of the former, 1.5 + 5 mm from the lap's
    # middle: 552.5 N mm x 9.434 / 4746.7 = 1.0981 MPa at the far corner. The plies' 3.723 MPa give way before the epoxy
    assert r["second tab sheet's glue"] == pytest.approx((0.5313 + 1.0981) / (3.723 / 1.5), rel=1e-3)
    assert PLY_ROLLING_SHEAR_ALLOW_PA < S.epoxy_lap_shear_pa
    single = _ratios(tab_checks(dataclasses.replace(WITH_PLATE, tab_sheets=1), (CASE,), S))
    assert "second tab sheet's glue" not in single
    assert single["plate ahead of the sleeve"] == pytest.approx(2.0 * r["plate ahead of the sleeve"])


# ----------------------------------------------------------------------------------- the plate at the sleeve ---
def test_the_plate_at_the_sleeve_by_hand() -> None:
    # 200 N of lift, and 1 N m a side of torque held between sleeve and pin, 65 mm apart: 15.38 N more on the sleeve
    r = _ratios(plate_checks(WITH_PLATE, (CASE,), S))
    assert r["plate bearing under the sleeve"] == pytest.approx(215.38 / (14 * 6) / 10.0, rel=1e-3)
    # two planes of 2 mm of plate and 6 mm of boss, 3 mm thick each, at the average as R32 has it
    assert r["plate over the sleeve"] == pytest.approx(215.38 / 48 / (7 / 1.5), rel=1e-3)
    assert r["sleeve boss's glue"] == pytest.approx(0.75 * 215.38 / 280 / (3.723 / 1.5), rel=1e-3)  # 6 of the 8 mm


def test_without_a_boss_the_plate_stands_alone() -> None:
    bare = dataclasses.replace(PLATE, boss_over_m=0.0, boss_under_m=0.0, boss_glue_m2=0.0)
    r = _ratios(plate_checks(dataclasses.replace(G, plate=bare), (CASE,), S))
    assert r["plate over the sleeve"] == pytest.approx(215.38 / 12 / (7 / 1.5), rel=1e-3)
    assert r["plate bearing under the sleeve"] == pytest.approx(215.38 / 42 / 10.0, rel=1e-3)
    assert "sleeve boss's glue" not in r


def test_the_plate_across_the_bolts_hole_by_hand() -> None:
    # Torque 1 N m a side. Held between sleeve and pin: 1/0.065 = 15.38 N at the pin, 25 mm behind the bolt; pin tab
    # 50 N: 50 x 40 - 15.38 x 25 = 1615 N mm, the other way round 30 x 40 + 385 = 1585. Held between bolt and pin, as
    # the kit's own rule has it (`pin_station`): the whole 1000 N mm acts behind the bolt: 50 x 40 - 1000 = 1000, the
    # other way round 30 x 40 + 1000 = 2200, the worst. Section 8 and 7 mm of wood round a 3 mm hole, 3 mm thick:
    # centre 9.1 mm up, I = 1448.6 mm4, Z = 159.2 mm3: 13.82 MPa
    r = _ratios(plate_checks(WITH_PLATE, (CASE,), S))
    assert r["plate across the wing bolt's hole"] == pytest.approx(13.82 / (23.44 / 1.5), rel=1e-3)


def test_the_sleeves_pair_counts_where_it_is_the_worse() -> None:
    # pin 65 mm and bolt 70 mm from the pin tab, the sleeve at 80. Sleeve and pin, 15 mm apart: 66.7 N, so at the bolt
    # 50 x 70 - 66.7 x 5 = 3167 N mm; bolt and pin give 30 x 70 + 1000 = 3100 at most. 3167 / 159.2 mm3 = 19.90 MPa
    hole = dataclasses.replace(BOLT, from_pin_tab_m=0.070)
    plate = dataclasses.replace(PLATE, pin_from_pin_tab_m=0.065, bolt_from_pin_tab_m=0.070, holes=(hole,))
    r = _ratios(plate_checks(dataclasses.replace(G, plate=plate), (CASE,), S))
    assert r["plate across the wing bolt's hole"] == pytest.approx(19.90 / (23.44 / 1.5), rel=1e-3)


def test_a_pin_ahead_of_the_bolt_bends_the_plate_at_its_own_hole() -> None:
    # pin 40 mm and bolt 15 mm from the pin tab: the pair 25 mm apart, 40 N. At the pin's hole 30 x 40 + 40 x 25 = 2200
    pin = dataclasses.replace(BOLT, name="the pin's hole")
    plate = dataclasses.replace(PLATE, pin_from_pin_tab_m=0.040, bolt_from_pin_tab_m=0.015, holes=(pin,))
    r = _ratios(plate_checks(dataclasses.replace(G, plate=plate), (CASE,), S))
    assert r["plate across the pin's hole"] == pytest.approx(13.82 / (23.44 / 1.5), rel=1e-3)


def test_more_tab_sheets_change_nothing_at_the_sleeve() -> None:
    one, two = (plate_checks(dataclasses.replace(WITH_PLATE, tab_sheets=n), (CASE,), S) for n in (1, 2))
    assert one == two


def test_no_wood_is_infinitely_over_the_limit() -> None:
    gone = dataclasses.replace(G, wood_over_m=0.0)
    assert _ratios(tab_checks(gone, (CASE,), S))["former over the tab"] == math.inf
    split = dataclasses.replace(PLATE, holes=(dataclasses.replace(BOLT, over_m=0.0),))
    checks = _ratios(plate_checks(dataclasses.replace(G, plate=split), (CASE,), S))
    assert checks["plate across the wing bolt's hole"] == math.inf


def test_each_check_names_its_worst_case() -> None:
    light = JointCase("lift", 100.0, 2.0, 0.0)
    for check in tab_checks(WITH_PLATE, (light, CASE), S):
        assert check.case == "unsymmetrical lift"
        assert check.load_n == pytest.approx(50.0 if check.name.startswith("pin") else 170.0)


@pytest.mark.parametrize("change", [{"tab_sheets": 0}, {"gap_m": 0.0}, {"socket_m": 0.2}, {"tab_height_m": math.nan}])
def test_a_joint_that_cannot_exist_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        dataclasses.replace(G, **change)


# ------------------------------------------------------------------------------------------------- the cure ---
def _cure(load_n: float) -> TabGeometry:
    """The sheets for `load_n` on the fore tab where bearing decides: 90 N for each tab sheet through a former sheet."""
    deep = dataclasses.replace(G, tab_height_m=0.030, wood_over_m=0.060, socket_m=0.0)  # all of it on the fore tab
    case = JointCase("unsymmetrical lift", 2.0 * load_n, 0.0, 0.0)
    return choose_tabs(lambda t, f: dataclasses.replace(deep, tab_sheets=t, former_sheets=f), (case,), S)


def test_the_cure_is_the_first_that_passes() -> None:
    assert TAB_OPTIONS == ((1, 1), (2, 1), (2, 2), (2, 3))
    picks = [_cure(load_n) for load_n in (80.0, 170.0, 350.0, 500.0)]
    assert [(p.tab_sheets, p.former_sheets) for p in picks] == list(TAB_OPTIONS)
    with pytest.raises(TabRefusal) as caught:
        _cure(600.0)  # 54 mm2 x 10 MPa = 540 N at most
    assert caught.value.cause == "side_plate_tabs" and isinstance(caught.value, KitUnavailable)
    for words in ("fore tab bearing", "1.11 times", "unsymmetrical lift", "600 N"):
        assert words in str(caught.value), words


def test_a_glue_patch_is_measured_from_its_face() -> None:
    # 10 x 16 mm, from 100 to 110 mm along the plate; the load line stands at 100
    face = bd.Pos(0.105, 0.050) * bd.Rectangle(0.010, 0.016)
    patch = glue_patch(face.faces(), 0.100)
    assert (patch.area_m2, patch.polar_m4) == pytest.approx((LAP.area_m2, LAP.polar_m4), rel=1e-4)
    assert (patch.reach_m, patch.arm_m) == pytest.approx((LAP.reach_m, LAP.arm_m), rel=1e-3)


# Task 16 (the round kit retired): the round kits' tab and plate figures, their build-sheet note and the round
# geometry's measurement went with the round kit; the flat wing box's own are in tests/test_flat_wing_box.py.
def test_what_is_not_checked_covers_the_rest_of_the_load_path() -> None:
    text = "; ".join(NOT_CHECKED)
    for words in ("ribs", "glue of the sleeves", "along and across the pod", "just behind the sleeve",
                  "bending of the formers", "formers' glue to the pod's shell", "crutch", "hatch", "fatigue",
                  "23.349(b)", "nose-first"):
        assert words in text, words


def test_the_cad_record_carries_it(g1_kit: Kit) -> None:
    """Task 16: on g1's flat kit (was the round g1's kit)."""
    kit = g1_kit
    fields = cad_packer._side_plate_fields(kit)
    assert fields == {"side_plates_checked": True, "side_plate_fault": kit.side_plates.fault}
    assert kit_fault(cad_artifacts(kit_mass_kg=0.9, **fields)) == kit.side_plates.fault
    assert cad_packer._side_plate_fields(None) == {} == cad_packer._side_plate_fields(
        dataclasses.replace(kit, side_plates=None))
