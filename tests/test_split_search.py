"""Bed-split joint search (ruling K-50): when no clear joint lies within SPLIT_SEARCH_M of an equal-pitch cut, the
search runs over the whole piece (nearest the equal-pitch cut first). Parts the old window split are unchanged."""

import pytest

pytest.importorskip("build123d")

import build123d as bd  # noqa: E402

from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.tools.fabrication import fittings  # noqa: E402
from src.tools.fabrication.fittings import split_to_bed  # noqa: E402
from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402

SETTINGS = DEFAULT_FABRICATION
USABLE_LONG_M, USABLE_SHORT_M = sorted(SETTINGS.usable_bed_m, reverse=True)
AREA_TOL_M2 = 1e-9
# A 0.7 m plate with an untagged 0.4 m slot over its middle: every equal-pitch cut window (2..8 pieces) meets the
# slot, but a joint clear of it exists near either end.
PLATE_LENGTH_M, PLATE_HALF_WIDTH_M = 0.70, 0.05
SLOT_X_M, SLOT_HALF_WIDTH_M = (0.15, 0.55), 0.01


def _slotted_plate() -> KitPart:
    face = rect_face(0.0, -PLATE_HALF_WIDTH_M, PLATE_LENGTH_M, PLATE_HALF_WIDTH_M)
    face = face.cut(rect_face(SLOT_X_M[0], -SLOT_HALF_WIDTH_M, SLOT_X_M[1], SLOT_HALF_WIDTH_M)).faces()[0]
    return KitPart("C-9", "crutch", face, bd.Location())


def _fits_bed(face: bd.Face) -> bool:
    box = face.bounding_box()
    w, h = box.max.X - box.min.X, box.max.Y - box.min.Y
    return max(w, h) <= USABLE_LONG_M + 1e-9 and min(w, h) <= USABLE_SHORT_M + 1e-9


def _no_wide_search(*_args: object, **_kwargs: object) -> None:
    raise AssertionError("the whole-piece joint search ran for a part the equal-pitch window splits")


def test_joint_outside_the_equal_pitch_window_is_found() -> None:
    part = _slotted_plate()
    parts = split_to_bed(part, SETTINGS)
    pieces = [p for p in parts if "-D" not in p.label]
    assert len(pieces) == 2 and all(_fits_bed(p.outline) for p in parts)
    assert sum(len(p.outline.inner_wires()) for p in pieces) == 1  # the slot is never cut open
    assert sum(p.area_m2 for p in pieces) == pytest.approx(part.area_m2, abs=AREA_TOL_M2)


def test_whole_piece_search_is_deterministic() -> None:
    first = [p.outline.bounding_box().max.X for p in split_to_bed(_slotted_plate(), SETTINGS)]
    again = [p.outline.bounding_box().max.X for p in split_to_bed(_slotted_plate(), SETTINGS)]
    assert first == again


@pytest.mark.parametrize("opening", [(0.40, 0.75, 0.12), (0.2, 0.7, 0.11)])
def test_parts_the_old_window_splits_never_reach_the_whole_piece_search(opening, monkeypatch) -> None:
    """Byte-identical kits: a part the equal-pitch window splits never runs the K-50 fallback."""
    x0, x1, w = opening
    face = rect_face(0.0, -0.08, 1.2, 0.08).cut(rect_face(x0, -w / 2, x1, w / 2)).faces()[0]
    part = KitPart("C-9", "crutch", face, bd.Location(), openings=((x0, -w / 2, x1, w / 2),))
    monkeypatch.setattr(fittings, "_whole_piece_joints", _no_wide_search, raising=False)
    assert len(split_to_bed(part, SETTINGS)) > 1
