"""g1's firewall keeps MIN_WEB_M of plywood round every slot (rb-faults (c), 2026-12-29): the steering servo shelf's tabs
stand MIN_WEB_M clear of the motor box's tab slots and of the firewall's edge."""

import itertools

import pytest

pytest.importorskip("build123d")

from src.tools.clearances import MIN_WEB_M  # noqa: E402
from src.tools.fabrication.nose_mount import FIREWALL_LABELS  # noqa: E402

FIT_EPS_M = 1e-6


def _webs(part) -> list[float]:
    """Every web of the part: each hole to the outline and to every other hole."""
    outer, inner = part.outline.outer_wire(), part.outline.inner_wires()
    return ([w.distance_to(outer) for w in inner]
            + [a.distance_to(b) for a, b in itertools.combinations(inner, 2)])


def test_every_slot_of_g1s_firewall_keeps_its_web(g1_kit):
    """Each of FW-1a, FW-1b and FW-1c: no web under MIN_WEB_M (was 0.71 mm between the shelf's inner tab slot and the
    box's lower tab slot, and 1.0 mm from the shelf's outer tab slot to the firewall's edge)."""
    parts = {p.label: p for p in g1_kit.parts}
    for label in FIREWALL_LABELS:
        assert min(_webs(parts[label])) >= MIN_WEB_M - FIT_EPS_M, label


def test_the_shelfs_tab_slots_by_hand(g1_kit):
    """By hand, g1: the motor box's sides are two 3 mm sheets from 16 mm out, so their outer face is at 22.0 mm; the
    shelf's inner tab starts MIN_WEB_M beyond it, at 24.0 mm, and keeps its 3.5 mm: to 27.5 mm. The firewall is 53.5 mm
    from its middle to its edge; the outer tab ends MIN_WEB_M inside it, at 51.5 mm, and keeps its 2.5 mm: from 49.0
    mm. The firewall's slots for them (z -13.5 to -10.5 mm) are where the tabs are."""
    firewall = next(p for p in g1_kit.parts if p.label == FIREWALL_LABELS[0])
    assert firewall.outline.bounding_box().max.X == pytest.approx(0.0535, abs=1e-6)
    boxes = [w.bounding_box() for w in firewall.outline.inner_wires()]
    shelf = sorted((round(b.min.X, 6), round(b.max.X, 6)) for b in boxes if b.min.Y < -0.012 < b.max.Y and b.min.X > 0)
    assert shelf == [(0.024, 0.0275), (0.049, 0.0515)]
