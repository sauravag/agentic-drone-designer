"""The kit's rules know the root ribs' notch for a servo's lead by its record, not by the shape of an arc (rb-faults, after
the tail lane's ca4898d7, 2026-12-29): the tail's report finds it, and the web check measures the wood round it."""

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import Hole, circle_face, rect_face  # noqa: E402


def test_g1s_tailplane_root_ribs_carry_their_lead_notch_and_the_fin_its_hole(g1_kit):
    parts = {p.label: p for p in g1_kit.parts}
    for label in ("HR-01", "HL-01"):
        notches = parts[label].notches
        assert [(n.purpose, round(n.width_m, 6)) for n in notches] == [("lead", 0.004)], label
    assert parts["V-01"].notches == ()
    assert g1_kit.tail is not None and g1_kit.tail.fault is None
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready


def _notched_sheet(top_y_m: float) -> KitPart:
    """By hand: a 30 x 12 mm sheet, a 4 mm notch from its lower edge (y 0) up to a round top at y `top_y_m`, x 15 mm,
    and a 3 mm hole at (22, 6) mm: the wood above the notch's top is 12 - top - 2 mm, and from the notch's wall
    (x 17 mm) to the hole's edge (x 20.5 mm) 3.5 mm."""
    from src.tools.fabrication.kit import Notch  # noqa: PLC0415
    from src.tools.fabrication.tail_lead_notch import notch_face  # noqa: PLC0415

    top = Hole(0.015, top_y_m, 0.004)
    face = rect_face(0.0, 0.0, 0.030, 0.012).cut(notch_face(top, 1.0, -0.002), circle_face(Hole(0.022, 0.006, 0.003)))
    return KitPart("T-N", "rib", face.faces()[0], bd.Location(),
                   notches=(Notch("lead", (0.015, top_y_m), 0.004, -1.0),))


def test_the_wood_above_a_notch_is_a_web_by_hand():
    from src.tools.fabrication.kit_webs import thin_webs  # noqa: PLC0415

    assert thin_webs(_notched_sheet(0.006)) == []  # 4 mm above, 3.5 mm to the hole
    found = thin_webs(_notched_sheet(0.009))  # 12 - 9 - 2 = 1.0 mm above
    assert [(round(w.web_m, 4), w.between[1]) for w in found] == [(0.001, "the sheet's edge above it")]
    assert found[0].between[0].startswith("the notch for the lead at (15.0, 9.0) mm")
