"""A-M3 and A-M4 of review-kit-r1, tested (review-kit-r2, 2026-12-30): a fin on the pod's cover is told how its lead gets
in; the pin's room is checked in the root plate too, and its refusal names the plate."""

from types import SimpleNamespace

import pytest

pytest.importorskip("build123d")

from src.tools.fabrication.tubes import KitUnavailable  # noqa: E402


def test_a_fin_on_the_cover_is_told_to_drill_the_cover_for_its_lead():
    from src.tools.fabrication.tail_words import fin_on_skin_words  # noqa: PLC0415

    said = fin_on_skin_words(SimpleNamespace(name="V"))
    assert said.startswith("V-01 stands on the pod's cover") and "drill a 4 mm hole through the cover" in said


def test_a_pin_hole_that_leaves_the_root_plate_is_refused_naming_the_plate():
    from src.tools.fabrication.rib_outline import Hole, rect_face  # noqa: PLC0415
    from src.tools.fabrication.tail_joint import _check_pin_room  # noqa: PLC0415
    from src.tools.fabrication.tail_measure import ROOT_PLATE  # noqa: PLC0415

    section = rect_face(0.0, -0.003, 0.080, 0.003)
    with pytest.raises(KitUnavailable, match=f"does not fit in the root plate HR{ROOT_PLATE}") as refused:
        _check_pin_room("HR", Hole(0.040, -0.0025, 0.0032), section, 0.05, ROOT_PLATE)
    assert "break out of the rib's lower edge by 1.10 mm" in str(refused.value)


def test_a_refusal_that_says_no_side_grows_keeps_none():
    """Found by review-kit-r2's N1 test (2026-12-30): `grows=None` was read as 'not given', so the refusal asked for a
    wider pod anyway. Said None, it stays None, through a copy too; not said, it is the width."""
    import copy  # noqa: PLC0415
    import pickle  # noqa: PLC0415

    said = KitUnavailable("no pod cures this", grows=None)
    assert said.grows is None and copy.copy(said).grows is None and pickle.loads(pickle.dumps(said)).grows is None
    assert KitUnavailable("a wider pod cures this").grows == "width"
