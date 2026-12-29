"""A wrap too long for the room between the wing box's plates is a fault, however little too long (rb-faults (f),
2026-12-29)."""

import dataclasses

import pytest

pytest.importorskip("build123d")

from src.tools.fabrication.flat_wing_box import choose_box, with_box_report  # noqa: E402
from src.tools.fabrication.fuselage_parts import fuselage_parts  # noqa: E402
from src.tools.fabrication.kit import part_solid  # noqa: E402
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from tests.pod_fixtures import S, flat_kit  # noqa: E402


def _room_m(layout, spar, loads, box) -> float:
    parts = {p.label: p for p in fuselage_parts(layout, spar, (), S, loads=loads, box=box)}
    inner = [part_solid(parts[label], S).bounding_box() for label in ("WM-RT", "WM-LT")]
    return inner[0].min.Y - inner[1].max.Y


def test_a_wrap_a_millimetre_too_long_for_its_place_is_a_fault():
    """On the fixture's g1 (a 114 mm pod), each lap made as long as half the room between WM-RT and WM-LT and 1 mm
    more: the wrap stands 1 mm into each plate where it sits, and no millimetre along the way out finds it. The plate's
    own place is looked at too."""
    built = flat_kit("g1")
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    room = _room_m(built.layout, built.kit.spar, loads, chosen.box) - 2.0 * built.kit.overwrap.lap_m
    long = dataclasses.replace(built.kit.overwrap, lap_m=built.kit.overwrap.lap_m + room / 2 + 0.001)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None, overwrap=long)
    kit = with_box_report(bare, built.layout, chosen, (), loads, S)
    assert "WM-RT cannot get to its place: OW-1 is in the way" in (kit.side_plates.fault or "")
