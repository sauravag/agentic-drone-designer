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
                                             r"mm\) over 3\.0 mm: it clears it 9\.3 mm further forward or 65\.1 mm further aft"):
        fuselage_parts._assert_clear(frame, "BM-C1", 0.597, "outline")


def _column(x_min: float, x_max: float) -> SimpleNamespace:
    return SimpleNamespace(name="hatch_column_1", x_min=x_min, x_max=x_max, center_m=(0.5 * (x_min + x_max), 0.0, 0.0),
                           size_m=(x_max - x_min, 0.02, 0.02))


def test_the_distances_said_are_the_ones_that_clear_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix round 2 (review minor on E1): `crossing` keeps half the component gap off the bulkhead, so the move that
    clears the check is the overlap and that half gap: moved by the figures said the part no longer crosses, by 0.11 mm
    less it still does."""
    # Arrange: the real crossing, with a solid bulkhead 3 mm thick at 597 mm
    import re

    monkeypatch.setattr(fuselage_parts, "yz_opening", lambda c: "opening")
    monkeypatch.setattr(fuselage_parts, "common", lambda a, b: "common")
    monkeypatch.setattr(fuselage_parts, "shape_area", lambda face: 1.0)
    x0, t, column = 0.597, 0.003, _column(0.540, 0.6012)
    # Act
    with pytest.raises(KitUnavailable) as refused:
        fuselage_parts._assert_clear(SimpleNamespace(bulkhead_t_m=t, components=[column]), "BM-C1", x0, "outline")
    fore_mm, aft_mm = (float(v) for v in re.search(r"clears it ([\d.]+) mm further forward or ([\d.]+) mm further aft",
                                                    str(refused.value)).groups())
    # Assert
    for back_mm, is_clear in ((0.0, True), (0.11, False)):
        fore = _column(column.x_min - (fore_mm - back_mm) / 1e3, column.x_max - (fore_mm - back_mm) / 1e3)
        aft = _column(column.x_min + (aft_mm - back_mm) / 1e3, column.x_max + (aft_mm - back_mm) / 1e3)
        for moved in (fore, aft):
            frame = SimpleNamespace(bulkhead_t_m=t, components=[moved])
            assert (fuselage_parts.crossing(frame, x0, x0 + t) == []) == is_clear, (back_mm, moved)
