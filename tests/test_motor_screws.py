"""The motor's four screws in a blunt nose can be put in and turned with the cowl off (review I2 and the controller's
rulings of 2026-12-29): hexagon heads, a 5.5 mm open-ended spanner through the box's open top or bottom. The motor's
own pattern is not in its record, so for the kit the spanner's swing is a note, not checked; with a pattern known it
is a row. New names are reached through their module, so that on code without them a test fails on an assertion."""

import importlib
from typing import Any

import pytest

from src.tools.fabrication.kit import Kit

MODULE: str = "src.tools.fabrication.motor_screws"


def _of(name: str) -> Any:
    module = importlib.import_module(MODULE) if importlib.util.find_spec(MODULE) else None
    assert module is not None and hasattr(module, name), f"no {name} for the motor's screws"
    return getattr(module, name)


def _g1_pocket() -> Any:
    """g1: MB-F's back at 45.60 mm, the firewall's front at 60, the box's sides 16 mm each side of the axis, 26 high."""
    return _of("Pocket")(0.0456, 0.060, 0.016, 0.026)


@pytest.mark.parametrize("circle_mm, passes", [(19.0, True), (16.0, False), (25.0, False)])
def test_a_known_pattern_is_a_row_that_passes_or_names_its_circle(circle_mm: float, passes: bool) -> None:
    """16 mm: the other upper screw stops the spanner at 29 degrees (it is counted as wide as its jaw all along);
    25 mm: its jaw meets the box's side."""
    access = _of("screw_access")(_g1_pocket(), (0.016, 0.019, 0.025), (circle_mm / 1e3,))
    row = next(c for c in access.checks if f"on their {circle_mm:.0f} mm circle" in c.name)
    assert (row.ratio <= 1.0) == passes and access.note is None


def test_an_unknown_pattern_is_said_not_checked_with_each_circles_figure() -> None:
    access = _of("screw_access")(_g1_pocket(), (0.016, 0.019, 0.025), None)
    assert [round(c.ratio, 2) for c in access.checks] == [0.83, 0.33]  # in along the pod; the jaw behind the washer
    assert access.note.startswith("The motor's mounting pattern is not in its record: measure it before building")
    assert "on a 19 mm circle it swings 40 degrees" in access.note
    assert "on a 25 mm circle it cannot turn them (its jaw meets the box's side by 0.3 mm)" in access.note
    assert "screwed on MB-F on the bench, from behind, before the box goes into the firewall" in access.note


def test_a_socket_head_key_would_not_fit_the_pocket() -> None:
    """Why hexagon heads: the HOLEX 2.5 mm L-key's short arm is longer than g1's pocket is deep."""
    assert _of("HEX_KEY_SHORT_ARM_M") > _g1_pocket().deep_m


def test_g1s_kit_says_the_screws_and_how_the_motor_comes_off(g1_kit: Kit) -> None:
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    for words in ("four M3 x 10 hexagon head screws (ISO 4017) and 9 mm washers (ISO 7093-1)",
                  "To change the motor: take the propeller and the spinner off, then the cowl",
                  "with a 5.5 mm open-ended spanner, from above for the upper pair and from below for the lower pair"):
        assert words in note, words
    assert any(n.startswith("The motor's mounting pattern is not in its record") for n in g1_kit.notes)
    bought = {e.label: e for e in g1_kit.extras}
    assert "motor screws" in bought and "4 M3 x 10 hexagon head screws, ISO 4017" in bought["motor screws"].words
    assert bought["motor screws"].mass_kg == pytest.approx(4 * (0.966e-3 + 0.349e-3), abs=2e-5)
    rows = {c.name: c.ratio for c in g1_kit.nose.checks}
    assert rows["the motor's screws go in behind MB-F, head and all"] == pytest.approx(12.0 / 14.4, abs=1e-3)
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready, g1_kit.side_plates.fault
