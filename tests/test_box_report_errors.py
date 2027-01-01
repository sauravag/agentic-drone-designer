"""The wing box's report names what is wrong with the kit, and lets a programming error through (rb-faults (g),
2026-12-29): a missing cover doubler is named by the check that measures it, never hidden behind "could not be
checked". (The steering servo shelf's outer-tab refusal left with the shelf, task 17d.)"""

import dataclasses

import pytest

pytest.importorskip("build123d")

from src.tools.fabrication import flat_wing_box  # noqa: E402
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report  # noqa: E402
from src.tools.fabrication.tubes import KitUnavailable, plate_loads  # noqa: E402
from tests.pod_fixtures import S, flat_kit  # noqa: E402


def _again(built, **changes):
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, **changes)
    return with_box_report(bare, built.layout, chosen, (), loads, S)


def test_a_missing_sleeve_doubler_is_named_by_the_cover_check():
    """g1_hand without CD-L2, the cover doubler with the sleeve's hole: the order of assembly no longer stops on it,
    so the cover's check names what is missing, and the kit is not to be built."""
    built = flat_kit("g1_hand")
    report = _again(built, parts=tuple(p for p in built.kit.parts if p.label != "CD-L2")).side_plates
    assert report is not None and "could not be checked" not in (report.fault or "")
    assert "cover doubler past the crutch" in (report.fault or "")


@pytest.mark.parametrize("error", [AttributeError("a field"), StopIteration(), ZeroDivisionError(), KeyError("x"),
                                   TypeError("x")])
def test_a_programming_error_is_not_swallowed(monkeypatch, error):
    def broken(*_args, **_kwargs):
        raise error
    built = flat_kit("g1")  # before the patch: the kit is cached for every test file, and must be the real one
    monkeypatch.setattr(flat_wing_box, "_checked", broken)
    with pytest.raises(type(error)):
        _again(built)


def test_a_kit_that_cannot_be_measured_is_still_reported(monkeypatch):
    def refused(*_args, **_kwargs):
        raise KitUnavailable("a plate has no room")
    built = flat_kit("g1")  # before the patch: built under it, the cached kit would have no wing box for anyone
    monkeypatch.setattr(flat_wing_box, "_checked", refused)
    report = _again(built).side_plates
    assert report is not None and not report.is_ready and "a plate has no room" in (report.fault or "")
