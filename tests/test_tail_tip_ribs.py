"""A flat kit's tail panels are ribbed to their tips (rb-faults review B-I1, 2026-12-29): ribs without the spar carry
on outboard of where the spar ends, at the tail's rib pitch, to a tip rib, and a rule refuses a panel left with a longer
unribbed stretch. And the build sheet says how far each rod goes through the boom (review A-I1)."""

from typing import Final

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.aero_cad.airfoil_geometry import load_airfoil  # noqa: E402
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME  # noqa: E402
from src.tools.fabrication import tail_joint  # noqa: E402
from src.tools.fabrication.tail_spars import tail_spar_tubes  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402
from tests.pod_fixtures import closed_design  # noqa: E402

T_RIB: Final[float] = 0.0015  # g1's rib sheet


def _seats(layout) -> dict[str, tail_joint.PanelSeat]:
    sizing, _ = closed_design("g1")
    tail = load_airfoil(TAIL_AIRFOIL_NAME)
    return {s.name: s for s in tail_joint.seats(sizing, layout, tail, tail_spar_tubes(sizing, layout, tail, S), S)}


# ------------------------------------------------------------------------------------------- the rule ---
def test_the_rule_measures_each_unribbed_stretch_by_hand():
    """A tailplane half (ribs centred on their stations, the root rib outboard of its own), 1.5 mm ribs at 12.5, 75.9
    and 139.3 mm of a 197.5 mm half-span: faces 12.5-14.0, 75.15-76.65, 138.55-140.05; stretches 61.15 and 61.9 mm
    between them and 57.45 mm past the last to the tip. A fin's ribs stand up from their stations."""
    from src.tools.fabrication.tail_rib_rule import unribbed_m  # noqa: PLC0415

    between, tip = unribbed_m((0.0125, 0.0759, 0.1393), 0.1975, T_RIB, is_centred=True)
    assert between == pytest.approx((0.06115, 0.0619), abs=1e-9)
    assert tip == pytest.approx(0.05745, abs=1e-9)
    between, tip = unribbed_m((0.0155, 0.0885), 0.0910, T_RIB, is_centred=False)
    assert between == pytest.approx((0.0715,), abs=1e-9)
    assert tip == pytest.approx(0.0010, abs=1e-9)


def test_a_panel_without_a_tip_rib_is_refused_naming_it_and_its_length():
    """The tip may be unribbed by no more than `tip_allowance_m` (5 mm for 1.5 mm ribs: the spar's end a rib and PAST_M
    past its last rib, and a tip rib's room beyond it); between ribs no more than the rib pitch, RIB_GAP_M (100 mm).
    By hand: 197.5 - (139.3 + 0.75) = 57.45 mm at the tip; (132.5 - 0.75) - (12.5 + 1.5) = 117.75 mm between."""
    from src.tools.fabrication.tail_rib_rule import check_ribbed, tip_allowance_m  # noqa: PLC0415

    assert tip_allowance_m(T_RIB) == pytest.approx(2.0 * (T_RIB + tail_joint.PAST_M))
    check_ribbed("HR", (0.0125, 0.0759, 0.1393, 0.1950), 0.1975, T_RIB, is_centred=True)
    with pytest.raises(KitUnavailable, match=r"HR has 57\.[45] mm unribbed at its tip"):
        check_ribbed("HR", (0.0125, 0.0759, 0.1393), 0.1975, T_RIB, is_centred=True)
    with pytest.raises(KitUnavailable, match=r"HL has 117\.[78] mm unribbed between"):
        check_ribbed("HL", (0.0125, 0.1325, 0.1950), 0.1975, T_RIB, is_centred=True)


# ----------------------------------------------------------------------------------------------- g1 ---
def test_g1s_tailplane_halves_end_in_a_tip_rib(g1_kit_inputs):
    """By hand, g1: the spar ribs stay where they were (HR to 139.29 mm, where its moved spar still keeps a web; HL to
    the depth end, 158.29 mm); one rib without the spar follows on each at the tip, at the 197.5 mm half-span less a
    rib and PAST_M, 195.0 mm: one bay each, 55.7 and 36.7 mm, under the 100 mm pitch. The fin's spar already reaches its
    tip rib (234.5 of 237.0 mm). The greatest unribbed stretch is HL's middle bay, 158.29 - 85.39 - 1.5 = 71.4 mm."""
    from src.tools.fabrication.tail_rib_rule import unribbed_m  # noqa: PLC0415

    layout = g1_kit_inputs[0]
    seats = _seats(layout)
    hr, hl, fin = seats["HR"].ribs, seats["HL"].ribs, seats["V"].ribs
    assert hr.stations == pytest.approx((0.0125, 0.07612, 0.13974, 0.19517), abs=1e-5)  # g1 regenerated (Task 17a)
    assert hl.stations == pytest.approx((0.0125, 0.08562, 0.15874, 0.19517), abs=1e-5)
    assert (hr.carried, hl.carried, fin.carried) == (3, 3, 4)
    assert fin.stations[-1] == pytest.approx(0.2347, abs=1e-4)
    worst = max(max(unribbed_m(seat.ribs.stations, 0.19749, T_RIB, is_centred=True)[0]) for seat in (seats["HR"],
                                                                                                     seats["HL"]))
    assert worst == pytest.approx(0.0716, abs=1e-4)  # g1 regenerated (Task 17a; was 0.0714)


def test_g1s_tip_ribs_are_cut_parts_without_the_spar(g1_kit):
    """HR-04 and HL-04 are in the kit with their mass, and the spar of each half ends short of its tip rib."""
    from src.tools.fabrication.kit_mass import kit_mass_items  # noqa: PLC0415

    labels = {p.label for p in g1_kit.parts}
    assert {"HR-04", "HL-04"} <= labels and not {"HR-05", "HL-05"} & labels
    masses = {i.name: i.mass_kg for i in kit_mass_items(g1_kit, S)}
    assert masses["HR-04"] > 0.0 and masses["HL-04"] > 0.0
    tubes = {t.label: t for t in g1_kit.tubes}
    for label, side in (("TS-HR", 1.0), ("TS-HL", -1.0)):
        rod = tubes[label]
        end = side * (rod.start_m[1] + rod.length_m * rod.axis[1])
        assert end < 0.19499 - 0.5 * T_RIB, label


# ------------------------------------------------------------------------------------- the sheet ---
def _tail_note(kit) -> str:
    return next(n for n in kit.notes if n.startswith("The tail on the boom"))


def test_the_sheet_pushes_the_tailplane_spars_flush_and_the_rest_a_millimetre_out(g1_kit):
    """Review A-I1: each tailplane spar ends on the other half's root rib, so the sheet has the builder push it until
    it is flush with the far wall and file the 0.12 mm its slanting end stands proud; the fin's spar and the pins still
    stand out a millimetre."""
    note = _tail_note(g1_kit)
    assert "push the spars TS-HR and TS-HL through the boom until each end is flush with its far wall" in note
    assert "file it flush" in note and "0.12 mm" in note
    assert "TS-V, TP-H and TP-V until they stand out a millimetre on the far side" in note
    assert "until they stand out a millimetre on the far side, with slow epoxy" not in note.split("TS-V")[0]


def test_the_sheet_says_how_to_place_the_ribs_without_the_spar(g1_kit):
    note = _tail_note(g1_kit)
    assert "HR-04 and HL-04 lie outboard of the spars' ends and carry no spar" in note
