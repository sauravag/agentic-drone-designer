"""The motor's four screws in a blunt nose can be put in and turned with the cowl off (review I2 and the controller's
rulings of 2026-12-29): hexagon heads, a 5.5 mm open-ended spanner through the box's open top or bottom. The motor's
own pattern is not in its record, so for the kit the spanner's swing is a note, not checked; with a pattern known it
is a row. New names are reached through their module, so that on code without them a test fails on an assertion."""

import dataclasses
import importlib
import importlib.util
import math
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


@pytest.mark.parametrize("circle_mm, passes", [(19.0, True), (25.0, False)])
def test_a_known_pattern_is_a_row_that_passes_or_names_its_circle(circle_mm: float, passes: bool) -> None:
    """19 mm: 40 degrees of the 30 a bite needs; 25 mm: its jaw meets the box's side."""
    access = _of("screw_access")(_g1_pocket(), (0.016, 0.019, 0.025), (circle_mm / 1e3,))
    row = next(c for c in access.checks if f"on their {circle_mm:.0f} mm circle" in c.name)
    assert (row.ratio <= 1.0) == passes and access.note is None


def _toward_the_side_deg(y: float, z: float) -> float:
    """By hand: how far the spanner leans toward the box's side before its edge, where it leaves the box's top
    (26 mm), reaches the side (16 mm), the spanner taken 15 mm wide: y + (26 - z) tan t + 7.5 / cos t = 16, halved."""
    low, high = 0.0, 80.0
    for _ in range(60):
        mid = 0.5 * (low + high)
        t = math.radians(mid)
        edge = y + (26.0 - z) * math.tan(t) + 7.5 / math.cos(t)
        low, high = (mid, high) if edge <= 16.0 else (low, mid)
    return low


def test_the_16_mm_swing_is_what_a_hand_computation_gives() -> None:
    """16 mm circle: toward the other upper head the spanner stops when that head's corners (3.0 mm) come within half
    its width (7.5 mm) of its middle line: 11.31 cos t = 10.5, t = 21.8 degrees; toward the box's side, 7.5."""
    head = 8.0 / math.sqrt(2.0)
    toward_head = math.degrees(math.acos((7.5 + 3.005) / (2.0 * head)))
    hand = toward_head + _toward_the_side_deg(head, head)
    assert _of("swing_deg")(_g1_pocket(), 0.016) == pytest.approx(hand, abs=0.6)  # the code steps by 0.5 degree


def test_a_pocket_too_shallow_for_the_screw_or_the_jaw_fails_its_row() -> None:
    shallow = _of("Pocket")(0.050, 0.060, 0.016, 0.026)  # 10 mm: the M3 x 10 and its 2 mm head need 12
    rows = {c.name: c.ratio for c in _of("screw_access")(shallow, (0.019,), None).checks}
    assert rows["the motor's screws go in behind MB-F, head and all"] == pytest.approx(1.2)
    thin = _of("Pocket")(0.056, 0.060, 0.016, 0.026)  # 4 mm: the washer and the 4 mm jaw need 4.8
    rows = {c.name: c.ratio for c in _of("screw_access")(thin, (0.019,), None).checks}
    assert rows["the spanner's jaw on the motor's screw heads behind MB-F"] == pytest.approx(1.2)


def test_an_unknown_pattern_is_said_not_checked_with_each_circles_figure() -> None:
    access = _of("screw_access")(_g1_pocket(), (0.016, 0.019, 0.025), None)
    assert [round(c.ratio, 2) for c in access.checks] == [0.83, 0.33]  # in along the pod; the jaw behind the washer
    assert access.note.startswith("The motor's mounting pattern is not in its record: measure it before building")
    assert ("on a 16 mm circle it may not turn them (it swings 29 of the 30 degrees a bite needs with its handle taken "
            "as wide as the jaw: conservative, the shank's width was not read)") in access.note
    assert "on a 19 mm circle it swings 40 degrees" in access.note
    assert "on a 25 mm circle it cannot turn them (its jaw meets the box's side by 0.3 mm)" in access.note
    assert access.note.endswith("screwed on MB-F on the bench, from behind, before the box goes into the firewall, "
                                "but not changed afterwards without cutting the box")  # the sheet adds the full stop
    assert ". A motor whose screws stand" in access.note


def test_a_note_with_every_circle_turned_has_no_stray_stop() -> None:
    access = _of("screw_access")(_g1_pocket(), (0.019,), None)
    assert access.note.endswith("on a 19 mm circle it swings 40 degrees") and ".." not in access.note


def test_a_socket_head_key_would_not_fit_the_pocket() -> None:
    """Why hexagon heads: the HOLEX 2.5 mm L-key's short arm is longer than g1's pocket is deep."""
    assert _of("HEX_KEY_SHORT_ARM_M") > _g1_pocket().deep_m


def test_g1s_kit_says_the_screws_and_how_the_motor_comes_off(g1_kit: Kit) -> None:
    note = next(n for n in g1_kit.notes if n.startswith("The nose:"))
    for words in ("four M3 x 10 hexagon head screws (ISO 4017) and 9 mm washers (ISO 7093-1)",
                  "To change the motor: take the propeller and the spinner off, then the cowl",
                  "with a 5.5 mm open-ended spanner, from above for the upper pair and from below for the lower pair",
                  "if the motor's screws allow it (see the note on its mounting pattern)"):
        assert words in note, words
    assert any(n.startswith("The motor's mounting pattern is not in its record") for n in g1_kit.notes)
    bought = {e.label: e for e in g1_kit.extras}
    assert "motor screws" in bought and "4 M3 x 10 hexagon head screws, ISO 4017" in bought["motor screws"].words
    assert bought["motor screws"].mass_kg == pytest.approx(4 * (0.966e-3 + 0.349e-3), abs=2e-5)
    rows = {c.name: c.ratio for c in g1_kit.nose.checks}
    assert rows["the motor's screws go in behind MB-F, head and all"] == pytest.approx(12.0 / 14.4, abs=1e-3)
    assert g1_kit.side_plates is not None and g1_kit.side_plates.is_ready, g1_kit.side_plates.fault


def test_a_kit_without_the_box_or_the_firewall_says_the_screws_were_not_checked(g1_kit: Kit, g1_kit_inputs: tuple,
                                                                                 kit_designs: dict) -> None:
    from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: PLC0415
    from src.tools.fabrication import nose_checks  # noqa: PLC0415
    from tests.cad_helpers import _placed  # noqa: PLC0415
    bare = dataclasses.replace(g1_kit, parts=tuple(p for p in g1_kit.parts if p.label != "MB-F"))
    access = nose_checks._screw_access(bare, _placed(kit_designs, "g1", g1_kit_inputs[0]), S)
    assert access.checks == () and access.note is not None
    assert access.note.startswith("The motor's screws were not checked: the kit has no MB-F")
