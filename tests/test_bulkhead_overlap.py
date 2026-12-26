"""A part across a solid bulkhead says by how much (Task 13e, fix round 1, evidence E1: the brief asked for the hatch
column's overlap with BM-C1 in millimetres, which the check only named)."""

from types import SimpleNamespace

import pytest

from src.tools.fabrication import fuselage_parts
from src.tools.fabrication.kit import KitUnavailable


def test_the_refusal_gives_how_far_the_part_must_move_to_clear(monkeypatch: pytest.MonkeyPatch) -> None:
    column = SimpleNamespace(name="hatch_column_1", x_min=0.540, x_max=0.6012)
    monkeypatch.setattr(fuselage_parts, "crossing", lambda frame, x0, x1: [column])
    monkeypatch.setattr(fuselage_parts, "yz_opening", lambda c: "opening")
    monkeypatch.setattr(fuselage_parts, "common", lambda a, b: "common")
    monkeypatch.setattr(fuselage_parts, "shape_area", lambda face: 1.0)
    frame = SimpleNamespace(bulkhead_t_m=0.003)
    with pytest.raises(KitUnavailable, match=r"BM-C1: the hatch_column_1 crosses this bulkhead \(x 597\.0 to 600\.0 "
                                             r"mm\) over 3\.0 mm: it clears it 4\.2 mm further forward or 60\.0 mm further aft"):
        fuselage_parts._assert_clear(frame, "BM-C1", 0.597, "outline")
