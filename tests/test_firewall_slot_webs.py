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
