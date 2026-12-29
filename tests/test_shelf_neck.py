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


def test_g1s_necks_as_cut_and_their_row_by_hand(g1_kit):
    """g1, measured on the kit as cut (review B1): the servo moved 0.2 mm inboard (y 26.3 to 49.3 mm), its hole 26.1 to
    49.5 mm, the tabs at 24.0-27.5 and 49.0-51.5 mm: necks of 2.1 and 2.0 mm, no thin wood to tell.

    The loads, in the shelf's plane (the servo's shaft is upright; it hangs from its ears with its output and arm down):
    A, its stall torque 0.157 N m as a couple on its ears 23.4 mm apart: 6.71 N along each neck. B, the steering rod at
    its arm, 0.157 / 0.008 = 19.6 N (`nose_leg_strength.PIN_AT_M`) and 18 mm below the ears (SHELF_UP_M 16 mm, a
    stand-in, and SERVO_FOOT_M 2 mm): pushed forward, the servo tips about its ears and its upper back, 11 mm above them,
    bears on the firewall, at 2/3 of that, 7.33 mm: B = 19.6 x 18 / 7.33 = 48.2 N, and the ears carry 19.6 + 48.2 = 67.8
    N, 33.9 N along each neck: 33.9 / (2.0 x 3 mm^2) = 5.65 MPa, with the 1.5 safety factor 0.36 of plywood's 23.4 MPa
    in tension."""
    assert not [n for n in g1_kit.notes if "NV-1" in n and "under the 2 mm" in n]
    from src.tools.fabrication.shelf_neck import shelf_necks  # noqa: PLC0415

    necks = {n.side: n for n in shelf_necks(g1_kit, S)}
    assert necks["inner"].neck_m == pytest.approx(0.0021, abs=2e-5)
    assert necks["outer"].neck_m == pytest.approx(0.0020, abs=2e-5)
    row = necks["outer"].row
    assert row is not None and row.ratio == pytest.approx(0.36, abs=0.01)
    assert "in the shelf's plane" in row.name and row.case.startswith("the steering rod pushing")
    names = [r.name for r in g1_kit.nose.checks]
    assert row.name in names and any("bears on the firewall" in n for n in names)
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready
