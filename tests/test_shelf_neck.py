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
    """g1, measured on the kit as cut: the firewall's face at x 60.0 mm, the servo's hole from y 26.3 to 49.7 mm, the
    tabs at 24.0-27.5 and 49.0-51.5 mm: necks of 2.3 and 1.8 mm. The servo's 0.157 N m on its ears 23.4 mm apart is
    6.71 N on each, 6.1 mm ahead of the firewall (the servo's middle at 53.9 mm): 0.0409 N m across a neck 1.8 mm wide
    and 3 mm thick, 6 M / (b t^2) = 15.2 MPa; with the 1.5 safety factor, 0.45 of birch plywood's 50.9 MPa."""
    lines = [n for n in g1_kit.notes if "NV-1" in n and "under the 2 mm" in n]
    assert len(lines) == 1 and "1.8 mm" in lines[0]
    from src.tools.fabrication.shelf_neck import shelf_necks  # noqa: PLC0415

    necks = {n.side: n for n in shelf_necks(g1_kit, S)}
    assert necks["inner"].neck_m == pytest.approx(0.0023, abs=2e-5)
    assert necks["outer"].neck_m == pytest.approx(0.0018, abs=2e-5)
    row = necks["outer"].row
    assert row is not None and row.ratio == pytest.approx(0.45, abs=0.02)
    assert any(r.name == row.name for r in g1_kit.nose.checks)
    assert f"{row.ratio:.2f}" in lines[0]
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready
