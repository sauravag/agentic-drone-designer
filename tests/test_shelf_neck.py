"""The steering servo shelf NV-1's tabs join the shelf through MIN_WEB_M of plywood, or through less that a passing row
on the neck as cut covers, which the sheet then tells (rb-faults review I2, 2026-12-29)."""

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.fabrication.side_plate_tabs import TabCheck  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402


def test_a_neck_of_a_millimetre_with_no_covering_row_is_refused():
    from src.tools.fabrication.shelf_neck import Neck, check_necks  # noqa: PLC0415

    with pytest.raises(KitUnavailable, match=r"NV-1.*1\.0 mm"):
        check_necks((Neck("outer", 0.001, None),))


def test_a_thin_neck_whose_row_fails_is_refused():
    from src.tools.fabrication.shelf_neck import Neck, check_necks  # noqa: PLC0415

    row = TabCheck("a row", 1.3, "a case", 1.0)
    with pytest.raises(KitUnavailable, match=r"NV-1.*1\.0 mm"):
        check_necks((Neck("outer", 0.001, row),))


def test_g1s_necks_as_cut_and_their_rows_by_hand(g1_kit):
    """g1, measured on the kit as cut (review B1): the servo moved 0.2 mm inboard (y 26.3 to 49.3 mm), its hole 26.1 to
    49.5 mm, the tabs at 24.0-27.5 and 49.0-51.5 mm: necks of 2.1 and 2.0 mm, no thin wood to tell.

    One stall is one event (review S2): its torque's couple on the ears, 0.157 N m over the hole's 23.4 mm, 6.71 N on
    each neck, and the rod's force at the same time. Pushed (P2), the servo tips about its ears onto the firewall above
    them: B = 19.6 x 18 / 7.33 = 48.1 N, the ears carry 19.6 + 48.1 = 67.7 N, 33.9 N a neck, with the couple 40.6 N:
    40.6 / (2.0 x 3 mm^2) = 6.77 MPa, x 1.5 = 0.43 of plywood's 23.44 MPa. Pulled, its back below the ears (16 mm,
    SHELF_UP_M) bears, its resultant 10.67 mm down: B = 19.6 x 18 / 10.67 = 33.1 N, and the ears carry 33.1 - 19.6 =
    13.5 N forward, 6.74 N a neck, with the couple 13.45 N: 2.24 MPa, 0.14."""
    assert not [n for n in g1_kit.notes if "NV-1" in n and "under the 2 mm" in n]
    from src.tools.fabrication.shelf_neck import CASE_PULL, CASE_PUSH, shelf_necks  # noqa: PLC0415

    necks = {n.side: n for n in shelf_necks(g1_kit, S)}
    assert necks["inner"].neck_m == pytest.approx(0.0021, abs=2e-5)
    assert necks["outer"].neck_m == pytest.approx(0.0020, abs=2e-5)
    rows = {r.case: r for r in necks["outer"].rows}
    push, pull = rows[CASE_PUSH], rows[CASE_PULL]
    assert push.load_n == pytest.approx(40.6, abs=0.1) and push.ratio == pytest.approx(0.43, abs=0.005)
    assert pull.load_n == pytest.approx(13.45, abs=0.1) and pull.ratio == pytest.approx(0.14, abs=0.005)
    assert necks["outer"].row is rows[CASE_PUSH]  # the worse, which a thin neck's line would quote
    names = [(r.name, r.case) for r in g1_kit.nose.checks]
    assert (rows[CASE_PULL].name, CASE_PULL) in names and (rows[CASE_PUSH].name, CASE_PUSH) in names
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready


def test_the_tabs_glue_carries_the_same_sum_by_hand(g1_kit):
    """S2 for the glue: the outer tab, 2.5 mm wide and 3 mm thick, glued all round through the firewall's three 3 mm
    sheets: 2 x (2.5 + 3) x 9 = 99 mm^2 under the neck's 40.6 N."""
    from src.tools.fabrication.shelf_neck import CASE_PUSH, shelf_necks  # noqa: PLC0415
    from src.tools.fabrication.side_plate_tabs import ply_glue_pa  # noqa: PLC0415

    outer = {n.side: n for n in shelf_necks(g1_kit, S)}["outer"]
    glue = {r.case: r for r in outer.glue}[CASE_PUSH]
    assert glue.load_n == pytest.approx(40.6, abs=0.1)
    assert glue.ratio == pytest.approx(1.5 * 40.6 / 99e-6 / ply_glue_pa(S), rel=0.01)


def test_the_servo_s_back_bears_on_the_firewall_both_ways_by_hand():
    """P1, P2: pushed, 48.1 N over its 23 mm width and the 11 mm above its ears, peaking at twice the mean: 0.380 MPa,
    x 1.5 / 4.1 MPa = 0.139; pulled, 33.1 N over the 16 mm below them: 0.180 MPa, 0.066."""
    from src.tools.fabrication.shelf_neck import CASE_PULL, CASE_PUSH, bearing_rows  # noqa: PLC0415

    rows = {r.case: r for r in bearing_rows(S)}
    push, pull = rows[CASE_PUSH], rows[CASE_PULL]
    assert push.load_n == pytest.approx(48.1, abs=0.1) and push.ratio == pytest.approx(0.139, abs=0.002)
    assert pull.load_n == pytest.approx(33.1, abs=0.1) and pull.ratio == pytest.approx(0.066, abs=0.002)


def test_the_ears_screws_bear_in_the_shelf_by_hand(g1_kit):
    """S3: each ear's screw takes what its neck does, 40.6 N pushed, on its shank in the shelf's 3 mm plywood: the
    screw 2 mm across (EAR_SCREW_M, a stand-in: the servo's record names none, and its maker's page says only that
    screws come with it), 40.6 / (2 x 3 mm^2) = 6.77 MPa, x 1.5 / 15 MPa = 0.68."""
    from src.tools.fabrication.shelf_neck import CASE_PUSH, EAR_SCREW_BASIS  # noqa: PLC0415

    rows = [r for r in g1_kit.nose.checks if r.name.startswith("the steering servo's ear screws")]
    push = next(r for r in rows if r.case == CASE_PUSH)
    assert push.load_n == pytest.approx(40.6, abs=0.1) and push.ratio == pytest.approx(0.68, abs=0.01)
    assert "stand-in" in EAR_SCREW_BASIS


def test_a_thin_inner_neck_asks_no_wider_pod_and_an_outer_one_does():
    """N1: the motor's box places the inner tab; the firewall's width the outer."""
    from src.tools.fabrication.shelf_neck import Neck, check_necks  # noqa: PLC0415

    for side, grows in (("inner", None), ("outer", "width")):
        with pytest.raises(KitUnavailable) as refused:
            check_necks((Neck(side, 0.001, None),))
        assert refused.value.grows == grows


def test_a_shelf_that_cannot_be_read_is_said_not_checked_and_no_lever_is_refused(g1_kit, monkeypatch):
    """N5: a kit without the firewall to read the shelf by is told, with the reason; a servo with no back above its
    ears has no lever to hold it by and is refused, asking no pod to grow."""
    import dataclasses  # noqa: PLC0415

    from src.tools.fabrication import shelf_neck  # noqa: PLC0415

    bare = dataclasses.replace(g1_kit, parts=tuple(p for p in g1_kit.parts if not p.label.startswith("FW-1")))
    said = shelf_neck.with_shelf_neck(bare, S).notes[-1]
    assert "NV-1" in said and "not checked, as the kit has no firewall FW-1a" in said
    monkeypatch.setattr(shelf_neck, "ABOVE_M", 0.0)
    with pytest.raises(KitUnavailable) as refused:
        shelf_neck.shelf_necks(g1_kit, S)
    assert refused.value.grows is None


def test_the_nose_says_what_of_the_steering_installation_is_not_checked(g1_kit):
    """S1 and S3 (review-kit-r2): no longer 'NV-1 carries only the servo': the rod's force across the pod and what it
    does out of the shelf's plane are not in these rows until the installation is redesigned (task 17d)."""
    note = next(n for n in g1_kit.notes if "Not checked:" in n and "firewall" in n).split("Not checked:")[1]
    assert "which carries only the servo" not in note
    assert "the steering rod's force across the pod" in note
