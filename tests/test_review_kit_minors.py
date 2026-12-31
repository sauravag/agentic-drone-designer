"""The review's minor findings on the tail and the web check (rb-faults, after review-kit-r1, 2026-12-29)."""

import dataclasses
from types import SimpleNamespace

import pytest

pytest.importorskip("build123d")
import build123d as bd  # noqa: E402

from src.tools.fabrication.kit import KitPart  # noqa: E402
from src.tools.fabrication.rib_outline import rect_face  # noqa: E402
from src.tools.fabrication.slider_mounts import MountReport  # noqa: E402


def _surface(symmetric: bool, dihedral_deg: float) -> SimpleNamespace:
    return SimpleNamespace(planform=SimpleNamespace(is_symmetric=symmetric, dihedral_deg=dihedral_deg))


def test_the_notch_s_not_checked_line_is_said_only_where_a_notch_is_cut():
    """A-M2: a flat tailplane's root ribs have the notch; a fin or a V-tail alone has none, and no line about it."""
    from src.tools.fabrication.tail_words import NOTCH_NOT_CHECKED, _not_checked  # noqa: PLC0415

    flat = SimpleNamespace(surface=_surface(True, 0.0))
    fin, vee = SimpleNamespace(surface=_surface(False, 0.0)), SimpleNamespace(surface=_surface(True, 40.0))
    assert NOTCH_NOT_CHECKED in _not_checked((flat, fin))
    assert NOTCH_NOT_CHECKED not in _not_checked((fin,)) and NOTCH_NOT_CHECKED not in _not_checked((vee,))


def test_the_sheet_keeps_the_film_off_the_notch_s_mouth(g1_kit):
    """A-M5."""
    note = next(n for n in g1_kit.notes if n.startswith("The tail on the boom"))
    assert "Keep the covering film off the notch's mouth under each root rib" in note


def test_a_thin_web_left_to_the_tail_s_fault_is_named_beside_it(g1_kit):
    """N4: a tail with a fault, and a thin web in one of its ribs: the tail's report names the web too."""
    from src.tools.fabrication.kit_webs import with_deferred  # noqa: PLC0415

    face = rect_face(0.0, 0.0, 0.040, 0.040).cut(rect_face(0.033, 0.020, 0.039, 0.024))
    rib = KitPart("HR-09", "rib", face.faces()[0], bd.Location())
    kit = dataclasses.replace(g1_kit, parts=(rib,), web_covers=(), tail=MountReport((), ("HR-01 is missing",)))
    said = with_deferred(kit).tail.fault or ""
    assert "HR-01 is missing" in said and "also, once that is cured" in said and "HR-09" in said and "1.00 mm" in said
