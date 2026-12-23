"""The plywood tabs that carry the wing's side plates in the pod's formers, and the plates themselves. Expected values
are worked by hand in the comments, not read back from the code. The round kits are the four Group 1 references as
closed on 2026-12-23 (tests/data/closed_designs/README.txt)."""

import dataclasses
import json
import math
import random
from pathlib import Path
from typing import Any, Final, Optional

import build123d as bd
import pytest

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.state import SizingOutput
from src.tools.aero_cad import cad_packer
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import build_kit as build_kit_module
from src.tools.fabrication import side_plate_geometry
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.kit import Kit, KitUnavailable
from src.tools.fabrication.kit_export import NOT_READY_BANNER, build_sheet_text
from src.tools.fabrication.kit_mass import kit_mass_items
from src.schemas.kit_readiness import kit_fault
from src.tools.fabrication.load_case_basis import PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.fabrication.side_plate_geometry import glue_patch, round_geometry
from src.tools.fabrication.side_plate_tabs import (NOT_CHECKED, TAB_OPTIONS, FormerWood, GluePatch, PlateHole,
                                                   SidePlate, TabGeometry, TabRefusal, choose_tabs, fore_tab_load_n,
                                                   pin_tab_load_n, plate_checks, side_load_n, tab_checks, tab_note,
                                                   tab_report, with_sheets)
from src.tools.fabrication.wing_joint_loads import JointCase, joint_cases
from tests.cad_helpers import fitted_layout, real_components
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


def test_extra_former_sheets_move_the_load_forward() -> None:
    thick = with_sheets(G, 2, 3, S)
    assert (thick.gap_m, thick.socket_m) == pytest.approx((0.103, 0.023))  # two 3 mm sheets on the front face
    assert with_sheets(thick, 2, 1, S) == G


def test_a_wider_slot_takes_wood_from_the_former() -> None:
    """A second tab sheet lies inboard, so the slot grows 3 mm that way: out of the post, and under another corner."""
    single = dataclasses.replace(G, tab_sheets=1)
    assert with_sheets(single, 2, 1, S).posts_m == pytest.approx(G.posts_m - 0.003)
    wider = FormerWood(wood_over_m=0.015, posts_m=0.012)  # as measured round the wider slot
    known = dataclasses.replace(single, fore_wood=(FormerWood(G.wood_over_m, G.posts_m), wider))
    two = with_sheets(known, 2, 2, S)
    assert (two.wood_over_m, two.posts_m) == (0.015, 0.012)
    back = with_sheets(two, 1, 1, S)
    assert (back.wood_over_m, back.posts_m) == (G.wood_over_m, G.posts_m)


def test_a_glue_patch_is_measured_from_its_face() -> None:
    # 10 x 16 mm, from 100 to 110 mm along the plate; the load line stands at 100
    face = bd.Pos(0.105, 0.050) * bd.Rectangle(0.010, 0.016)
    patch = glue_patch(face.faces(), 0.100)
    assert (patch.area_m2, patch.polar_m4) == pytest.approx((LAP.area_m2, LAP.polar_m4), rel=1e-4)
    assert (patch.reach_m, patch.arm_m) == pytest.approx((LAP.reach_m, LAP.arm_m), rel=1e-3)


# ------------------------------------------------------------------------------------------- the round kits ---
@dataclasses.dataclass(frozen=True)
class RoundKit:
    sizing: SizingOutput
    layout: AircraftLayout
    kit: Kit
    geometry: TabGeometry
    cases: tuple[JointCase, ...]


DATA: Final[Path] = Path(__file__).parent / "data" / "closed_designs"


@pytest.fixture(scope="module")
def round_kits() -> Any:
    """Each closed reference's round kit, built once, by case."""
    built: dict[str, RoundKit] = {}

    def get(case: str) -> RoundKit:
        if case not in built:
            sizing = SizingOutput.model_validate(json.loads((DATA / f"{case}_sizing.json").read_text()))
            bom = SelectedBOM.model_validate(json.loads((DATA / f"{case}_bom.json").read_text()))
            layout = fitted_layout(sizing, bom, with_propeller=sizing.airframe_layout != "pod_boom_tractor")
            kit = build_kit(sizing, layout, load_airfoil(layout.airfoil),
                            real_components({case: (sizing, bom)}, case, layout), S)
            built[case] = RoundKit(sizing, layout, kit, round_geometry(layout, kit.spar, S, kit.parts),
                                   joint_cases(sizing, layout, kit.spar, S))
        return built[case]
    return get


def _cure_of(kit: RoundKit) -> Optional[tuple[int, int]]:
    cure = choose_tabs(lambda t, f: with_sheets(kit.geometry, t, f, S), kit.cases, S)
    return cure.tab_sheets, cure.former_sheets


# By hand (task-7b-report.md): V = lift/2 + roll/span, F = (V x (gap - socket) + torque/2) / gap, F / 9 mm2 / 10 MPa.
# The spar's axis is taken where it crosses the plate, not at the centreline, 1 to 2 mm further from the fore former
# than in the plan's table, which is why these are 0.02 to 0.04 above its 1.70, 1.98 and 2.87.
@pytest.mark.parametrize(("case", "today", "cure"), [("g1", 1.72, (2, 2)), ("g1_vtail", 2.02, (2, 2)),
                                                     ("g1_epp_hand", 2.90, (2, 2))])
def test_todays_round_kits_are_over_the_limit(round_kits: Any, case: str, today: float, cure: tuple[int, int]) -> None:
    kit = round_kits(case)
    ratios = _ratios(tab_checks(kit.geometry, kit.cases, S))
    assert ratios["fore tab bearing"] == pytest.approx(today, abs=0.03)
    assert _cure_of(kit) == cure
    # one former sheet is not enough: the wood over the tab
    assert _ratios(tab_checks(with_sheets(kit.geometry, 2, 1, S), kit.cases, S))["former over the tab"] > 1.0


def test_the_round_hand_launched_g1_has_no_cure_from_stock(round_kits: Any) -> None:
    kit = round_kits("g1_hand")
    with pytest.raises(TabRefusal, match="fore tab shear"):
        _cure_of(kit)
    assert _ratios(tab_checks(with_sheets(kit.geometry, 2, 2, S), kit.cases, S))["fore tab shear"] == pytest.approx(
        1.04, abs=0.01)
    note = tab_note(kit.geometry, kit.cases, S)
    assert "No number of sheets" in note and "Do not fly this kit" in note


@pytest.mark.parametrize(("case", "over"), [("g1", 0.84), ("g1_vtail", 1.10), ("g1_epp_hand", 1.33),
                                              ("g1_hand", 1.98)])
def test_the_wood_over_the_sleeve_is_checked_too(round_kits: Any, case: str, over: float) -> None:
    """The kit checks the wood under the sleeve (R32), for a load down. The lift pushes up, on the heavier side by
    177, 218, 276 and 419 N, and the torque's pair with the pin adds 10, 29, 21 and 24 N; against two planes of
    8 x 3 mm."""
    kit = round_kits(case)
    assert _ratios(plate_checks(kit.geometry, kit.cases, S))["plate over the sleeve"] == pytest.approx(over, abs=0.01)
    assert ("Do not fly this kit" in tab_note(kit.geometry, kit.cases, S)) == (over > 1.0)


@pytest.mark.parametrize(("case", "ratio"), [("g1", 0.64), ("g1_hand", 1.08)])
def test_the_plate_at_the_bolt_of_the_round_kits(round_kits: Any, case: str, ratio: float) -> None:
    """The torque held between bolt and pin, by the independent recalculation of 2026-12-23."""
    kit = round_kits(case)
    assert _ratios(plate_checks(kit.geometry, kit.cases, S))["plate across the wing bolt's hole"] == pytest.approx(
        ratio, abs=0.02)


def test_the_second_tab_sheets_lap_reaches_round_the_sleeve(round_kits: Any) -> None:
    """The sheet is as deep as the plate and one piece with the boss: its lap is all of both, less the sleeve's hole."""
    kit = round_kits("g1")
    lap = kit.geometry.plate.lap
    # 7.3 mm from the former to the hole x 18.4 mm deep is 135 mm2; with the boss's 298 mm2, less what both have
    assert 0.000298 < lap.area_m2 < 0.000298 + 0.000135
    cured = _ratios(tab_checks(with_sheets(kit.geometry, 2, 2, S), kit.cases, S))["second tab sheet's glue"]
    assert 0.2 < cured < 1.0


def test_the_geometry_is_the_parts_as_cut(round_kits: Any) -> None:
    """Measured another way, by the area of thin strips cut out of the parts themselves."""
    kit = round_kits("g1")
    g, mount = kit.geometry, wing_box_mount(kit.layout, kit.kit.spar, S)
    former = next(p for p in kit.kit.parts if p.label == g.fore_former).outline
    plate = next(p for p in kit.kit.parts if p.label == "WM-R").outline
    width, (low, high) = 1e-4, mount.tab_z_m

    def strip(face: bd.Face, x0: float, y0: float, x1: float, y1: float) -> float:
        box = bd.Face.make_rect(x1 - x0, y1 - y0).moved(bd.Location(((x0 + x1) / 2, (y0 + y1) / 2, 0.0)))
        cut = box.intersect(face)
        return sum(f.area for piece in (cut if isinstance(cut, list) else [cut]) for f in piece.faces())
    over = (strip(former, mount.y_inner_m - width, high, mount.y_inner_m, 0.12)
            + strip(former, mount.y_outer_m, high, mount.y_outer_m + width, 0.12)) / width
    assert g.wood_over_m == pytest.approx(over, abs=1.5e-4)
    assert g.tab_height_m == pytest.approx(high - low)
    sleeve = mount.holes.socket
    above = strip(plate, sleeve.x_m - width / 2, sleeve.y_m, sleeve.x_m + width / 2, 0.12) / width
    assert g.plate.over_m == pytest.approx(above, abs=2e-5) == pytest.approx(0.002, abs=2e-5)
    # the slot is where the check says: no wood inside it, wood right beside it
    assert former.is_inside(bd.Vector(mount.y_outer_m + 1e-4, (low + high) / 2, 0.0))
    assert not former.is_inside(bd.Vector((mount.y_inner_m + mount.y_outer_m) / 2, (low + high) / 2, 0.0))


def test_an_opening_beside_the_tab_leaves_less_wood(round_kits: Any) -> None:
    """A battery through the fore former's middle: the wood beside the tab ends at the opening."""
    kit = round_kits("g1")
    mount = wing_box_mount(kit.layout, kit.kit.spar, S)
    middle = 0.5 * sum(mount.tab_z_m)
    opening = bd.Pos(0.0, middle) * bd.Rectangle(2.0 * (mount.y_inner_m - 0.004), 0.030)
    parts = [dataclasses.replace(p, outline=(p.outline - opening).faces()[0]) if p.label == kit.geometry.fore_former
             else p for p in kit.kit.parts]
    cut = round_geometry(kit.layout, kit.kit.spar, S, parts)
    # 4 mm inboard, and outboard the rim at the tab's top, 59.1 - 52.2 mm (drawn to scale)
    assert cut.posts_m == pytest.approx(0.004 + 0.0069, abs=2e-4)
    assert cut.posts_m < 0.25 * kit.geometry.posts_m


# ------------------------------------------------------------------------------------------ the build sheet ---
def test_the_note_says_what_is_wrong_and_what_would_cure_it(round_kits: Any) -> None:
    kit = round_kits("g1")
    note = tab_note(kit.geometry, kit.cases, S)
    for words in ("Do not build this kit as drawn", "WM-L and WM-R", "unsymmetrical lift", "155 N", "1.7 times",
                  "fore tab bearing", "6 mm long", "inner face", "as deep as the plate", "in place of the boss",
                  "a second F-02U", "front face", "leave off its two bottom tabs", "crutch C-1 stays as it is",
                  "from 3 to 6 mm", "towards the middle of the pod"):
        assert words in note, words
    assert all(item in note for item in NOT_CHECKED)


def test_a_joint_that_passes_says_so_and_still_lists_what_is_not_checked() -> None:
    small = JointCase("lift", 20.0, 0.2, 0.0)
    report = tab_report(WITH_PLATE, (small,), S)
    note = tab_note(WITH_PLATE, (small,), S)
    assert report.is_ready and "every check passes" in note and "Do not" not in note
    assert all(item in note for item in NOT_CHECKED)


def test_what_is_not_checked_covers_the_rest_of_the_load_path() -> None:
    text = "; ".join(NOT_CHECKED)
    for words in ("ribs", "glue of the sleeves", "along and across the pod", "just behind the sleeve",
                  "bending of the formers", "formers' glue to the pod's shell", "crutch", "hatch", "fatigue",
                  "23.349(b)", "nose-first"):
        assert words in text, words


# Before the check (71c724a0): sheet parts, tubes; m2 of sheet, m of tube, kg of kit, and notes.
BEFORE: Final[dict[str, tuple[int, int, float, float, float, int]]] = {
    "g1": (49, 22, 0.206684531, 3.226285297, 0.872484194, 2),
    "g1_vtail": (55, 21, 0.227093943, 3.369745647, 0.938843184, 3),
    "g1_epp_hand": (34, 17, 0.244041791, 5.000396509, 2.038323111, 4)}


@pytest.mark.parametrize("case", list(BEFORE))
def test_a_round_kits_parts_and_mass_do_not_change(round_kits: Any, case: str) -> None:
    kit = round_kits(case).kit
    parts, tubes, sheet_m2, tube_m, kg, notes = BEFORE[case]
    assert (len(kit.parts), len(kit.tubes)) == (parts, tubes)
    assert sum(p.quantity * p.outline.area for p in kit.parts) == pytest.approx(sheet_m2, rel=1e-8)
    assert sum(t.length_m for t in kit.tubes) == pytest.approx(tube_m, rel=1e-8)
    assert sum(item.mass_kg for item in kit_mass_items(kit, S)) == pytest.approx(kg, rel=1e-8)
    assert len(kit.notes) == notes + 1
    fault = tab_report(round_kits(case).geometry, round_kits(case).cases, S).fault
    assert fault is not None and kit.side_plates.fault == fault and kit.notes[0].startswith(fault)


@pytest.mark.parametrize("error", [KitUnavailable("no former at x = 0.272 m"), ValueError("positive distances"),
                                   RuntimeError("kernel")])
def test_a_check_that_fails_to_run_never_stops_the_kit(round_kits: Any, monkeypatch: pytest.MonkeyPatch,
                                                       error: Exception) -> None:
    """The check only reports: the kit still builds, and says that its tabs could not be checked."""
    def broken(*_args: object) -> TabGeometry:
        raise error
    monkeypatch.setattr(side_plate_geometry, "round_geometry", broken)
    good = round_kits("g1")
    bom = SelectedBOM.model_validate(json.loads((DATA / "g1_bom.json").read_text()))
    kit = build_kit_module.build_kit(good.sizing, good.layout, load_airfoil(good.layout.airfoil),
                                     real_components({"g1": (good.sizing, bom)}, "g1", good.layout), S)
    assert len(kit.parts) == len(good.kit.parts)
    assert not kit.side_plates.is_ready and "could not be checked" in kit.side_plates.fault
    assert str(error) in kit.notes[0] and all(item in kit.notes[0] for item in NOT_CHECKED)
    assert kit_fault(cad_artifacts(kit_mass_kg=0.9, **cad_packer._side_plate_fields(kit))) == kit.side_plates.fault


def test_the_build_sheet_opens_with_it(round_kits: Any) -> None:
    kit = round_kits("g1").kit
    weak = build_sheet_text(kit, S, {})
    assert weak.index(NOT_READY_BANNER) < weak.index("## Summary") < weak.index("**Note:** Do not build this kit")
    sound = dataclasses.replace(kit, side_plates=tabs.TabReport(kit.side_plates.worst, None))
    assert NOT_READY_BANNER not in build_sheet_text(sound, S, {})


def test_the_cad_record_carries_it(round_kits: Any) -> None:
    kit = round_kits("g1").kit
    fields = cad_packer._side_plate_fields(kit)
    assert fields == {"side_plates_checked": True, "side_plate_fault": kit.side_plates.fault}
    assert kit_fault(cad_artifacts(kit_mass_kg=0.9, **fields)) == kit.side_plates.fault
    assert cad_packer._side_plate_fields(None) == {} == cad_packer._side_plate_fields(
        dataclasses.replace(kit, side_plates=None))
