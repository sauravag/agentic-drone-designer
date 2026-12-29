"""The wing box's report names what is wrong with the kit, and lets a programming error through (rb-faults (g),
2026-12-29): a missing cover doubler is named by the check that measures it, never hidden behind "could not be
checked"; and the steering servo's shelf on a pod too narrow for its outer tab is refused in words."""

import dataclasses
from types import SimpleNamespace

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad.nose_gear import SERVO_NAME  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.fabrication import flat_wing_box, nose_mount  # noqa: E402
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
    monkeypatch.setattr(flat_wing_box, "_checked", broken)
    with pytest.raises(type(error)):
        _again(flat_kit("g1"))


def test_a_kit_that_cannot_be_measured_is_still_reported(monkeypatch):
    def refused(*_args, **_kwargs):
        raise KitUnavailable("a plate has no room")
    monkeypatch.setattr(flat_wing_box, "_checked", refused)
    report = _again(flat_kit("g1")).side_plates
    assert report is not None and not report.is_ready and "a plate has no room" in (report.fault or "")


def test_a_firewall_too_narrow_for_the_shelfs_outer_tab_is_refused_in_words():
    """By hand: the servo spans y 26.5 to 49.5 mm, its hole in the shelf 0.2 mm more, to 49.7 mm; a firewall 49.5 mm
    from its middle to its edge keeps its outer tab MIN_WEB_M inside, ending at 47.5 mm, wholly beside the servo's
    hole: the tab would join the shelf nowhere (it "fell apart into 2 pieces")."""
    servo = PlacedComponent(SERVO_NAME, "box", 0.009, (0.0122, 0.023, 0.027), (0.054, 0.038, -0.016), False)
    frame = SimpleNamespace(settings=S, stations=(0.060,), components=(servo,),
                            layout=SimpleNamespace(propeller=SimpleNamespace(is_pusher=True)),
                            inner_section=lambda _x: SimpleNamespace(half_width_m=0.0495))
    with pytest.raises(KitUnavailable, match="outer tab") as refusal:
        nose_mount.shelf_tabs_y_m(frame)
    assert refusal.value.grows == "width"
    wide = SimpleNamespace(**{**vars(frame), "inner_section": lambda _x: SimpleNamespace(half_width_m=0.0535)})
    assert nose_mount.shelf_tabs_y_m(wide)[1] == pytest.approx((0.049, 0.0515))
