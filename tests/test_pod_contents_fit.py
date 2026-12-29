"""The pod sized from its contents (`pod_contents`) against what judges it: the kit's fit check (`kit_pod.fits_kit`),
the packer's margin without a kit (`components.fits_section`) and the formers and crutch themselves, over the real
contents of the seven reference designs and over random boxes."""

import dataclasses
import itertools
import random
from typing import Final, Sequence

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.aero_cad.placed import PlacedComponent  # noqa: E402
from src.tools.database.seed_data import catalog_rows  # noqa: E402
from src.tools.electrical import placement  # noqa: E402
from src.tools.fabrication.build_kit import kit_eligible  # noqa: E402
from src.tools.fabrication.crutch import crutch_part  # noqa: E402
from src.tools.fabrication.formers import half_formers  # noqa: E402
from src.tools.fabrication.kit_pod import fits_kit, seat_low  # noqa: E402
from src.tools.sizing.pod_contents import (KIT_MARGINS, Box, PodContents, PodOption, best_pod,  # noqa: E402
                                           pack_arrangements, pod_for, pod_options)
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402
from tests.test_flat_pod_kit import _frame  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
RE_PER_M: Final[float] = 1.2e6
GAP_M: Final[float] = 0.010
FORMER_T_M: Final[float] = 0.003
CHECK_FORE_M: Final[float] = 0.010  # the fit check reads the pod 5 + 3 + 2 mm ahead of a box and 5 + 3 + 2 + 2 behind
CHECK_AFT_M: Final[float] = 0.012
EPS_M: Final[float] = 1e-9
FUEL_KG_M3: Final[float] = 720.0


def _options(design: Design) -> tuple[tuple[PodOption, ...], tuple[PodOption, ...]]:
    """(the ways to arrange the design's contents, those of its default pack box, which only set the width cap)."""
    sizing, bom = design
    pack, genset = bom.battery, bom.ice_generator
    cell = next(c for c in catalog_rows("cells") if c.name == pack.cell_name)
    own: Box = (pack.length_m, pack.width_m, pack.height_m)
    payload = components.internal_payload_box(bom)
    generator = None if genset is None else (genset.length_m, genset.width_m, genset.height_m)

    def paired(boxes: Sequence[Box]) -> tuple[PodOption, ...]:
        return pod_options(boxes, sizing.avionics_set, placement.pm_at_battery(sizing, bom),
                           None if payload is None else payload.size_m, generator, sizing.fuel_mass_kg / FUEL_KG_M3)
    return paired(pack_arrangements(cell, pack.series, pack.parallel, own)), paired((own,))


def _contents(design: Design) -> tuple[list[PodContents], list[PodContents]]:
    options, default = _options(design)
    return [o.contents for o in options], [o.contents for o in default]


def _on(g1_layout: AircraftLayout, pod: PodShape) -> AircraftLayout:
    return dataclasses.replace(g1_layout, pod=pod, tail_booms=())


def _tank(contents: PodContents, pod: PodShape) -> list[Box]:
    if contents.fuel_m3 == 0.0:
        return []
    width, height = 0.80 * pod.width_m, 0.80 * pod.height_m
    return [(1.10 * contents.fuel_m3 / (width * height), width, height)]


def _placed(contents: PodContents, pod: PodShape, is_kit: bool) -> list[PlacedComponent]:
    """Every part as the packer stands it: the battery and the bay as low as they go in a kit, the rest on the axis."""
    def item(name: str, box: Box) -> PlacedComponent:
        return PlacedComponent(name, "box", 1.0, box, (0.5 * pod.length_m, 0.0, 0.0))
    low = [item("battery", contents.battery_group), item("avionics_bay", contents.bay)]
    high = [item(f"part_{i}", box) for i, box in enumerate((*contents.on_the_axis, *_tank(contents, pod)))]
    return [*(seat_low(p, pod, S) for p in low), *high] if is_kit else [*low, *high]


def _in_a_row(parts: Sequence[PlacedComponent], pod: PodShape) -> list[PlacedComponent]:
    """The parts in this order from the front of the constant section, a gap ahead of each."""
    x, row = pod.constant_section_m[0], []
    for part in parts:
        row.append(part.at_x(x + GAP_M + part.size_m[0] / 2))
        x = row[-1].x_max
    return row


def _at_the_ends(part: PlacedComponent, pod: PodShape) -> list[PlacedComponent]:
    """The part at the foremost and aftmost places where all the check reads is the constant section."""
    fore, aft = pod.constant_section_m
    return [part.at_x(fore + CHECK_FORE_M + part.size_m[0] / 2), part.at_x(aft - CHECK_AFT_M - part.size_m[0] / 2)]


def _under_the_top_margin(part: PlacedComponent, pod: PodShape) -> bool:
    return part.center_m[2] + part.size_m[2] / 2 + GAP_M / 2 <= pod.height_m / 2 - KIT_MARGINS.top_m + EPS_M


def _assert_builds(layout: AircraftLayout, parts: Sequence[PlacedComponent]) -> None:
    """The formers and the crutch round the parts, a former just touching both ends of every opening."""
    ends = [x for p in parts for x in (p.x_min - 0.005 - FORMER_T_M + 1e-5, p.x_max + 0.005 - 1e-5)]
    stations: list[float] = []
    for x in sorted(ends):  # two formers never share the same wood
        if not stations or x - stations[-1] > 4 * FORMER_T_M:
            stations.append(x)
    frame = _frame(layout, (0.03 * layout.pod.length_m, *stations), parts)
    half_formers(frame)
    crutch_part(frame)


def _assert_kit_takes(g1_layout: AircraftLayout, contents: PodContents, pod: PodShape) -> None:
    layout = _on(g1_layout, pod)
    for part in _placed(contents, pod, True):
        assert _under_the_top_margin(part, pod), part
        for place in _at_the_ends(part, pod):
            assert fits_kit(place, layout, S), place
            _assert_builds(layout, [place])


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_references_pod_takes_its_contents(g1_layout: AircraftLayout, designs: dict[str, Design], case: str) -> None:
    """The pod each reference would get, by the rule its own airframe is judged by; and the pod it would get as a
    kit, whatever its group."""
    options, default = _contents(designs[case])
    is_kit = kit_eligible(designs[case][0])
    index, pod = best_pod(options, default, is_kit, 1.0, 0.0, RE_PER_M, 1.54, 130.0)
    if not is_kit:
        row = _in_a_row(_placed(options[index], pod, False), pod)
        assert all(components.fits_section(part, _on(g1_layout, pod)) for part in row)
        spare = GAP_M if options[index].payload is not None else 0.0  # kept beside a payload
        assert row[-1].x_max + GAP_M + spare == pytest.approx(pod.constant_section_m[1], abs=1e-9)
    index, pod = best_pod(options, default, True, 1.0, 0.0, RE_PER_M, 1.54, 130.0)
    _assert_kit_takes(g1_layout, options[index], pod)


@pytest.mark.parametrize("case", sorted(CASES))
def test_a_references_contents_fit_in_every_order(g1_layout: AircraftLayout, designs: dict[str, Design],
                                                  case: str) -> None:
    """All of them in the constant section at once, as a kit: the battery ahead of the bay or behind it, for the first,
    the chosen and the longest arrangement."""
    options, default = _contents(designs[case])
    pods = [pod_for(o, True) for o in options]
    chosen = best_pod(options, default, True, 1.0, 0.0, RE_PER_M, 1.54, 130.0)[0]
    for index in {0, chosen, max(range(len(pods)), key=lambda k: pods[k].length_m)}:
        pod = pods[index]
        layout, parts = _on(g1_layout, pod), _placed(options[index], pod, True)
        for order in itertools.permutations(parts):
            row = _in_a_row(order, pod)
            assert all(fits_kit(part, layout, S) for part in row), [part.name for part in row]
            if [p.name for p in row if p.name in ("battery", "avionics_bay")] == [p.name for p in row][:2]:
                _assert_builds(layout, row)  # the battery and the bay in both orders, the rest behind them


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_options_are_the_boxes_the_packer_builds(designs: dict[str, Design], case: str) -> None:
    """Sizing's boxes and the packer's: the default box is the BOM's, and the packer takes either choice of lanes."""
    sizing, bom = designs[case]
    options, default = _options(designs[case])
    assert len(default) == 2
    for option in default:
        chosen = sizing.model_copy(update={"avionics_lanes": option.avionics_lanes})
        assert placement.battery_group(chosen, bom).envelope.size_m == option.contents.battery_group
        assert placement.avionics_bay(chosen, bom).envelope.size_m == option.contents.bay
    last = options[-1]
    pack = bom.battery.model_copy(update=dict(zip(("length_m", "width_m", "height_m"), last.battery_box_m)))
    assert placement.battery_group(sizing, bom.model_copy(update={"battery": pack})).envelope.size_m \
        == last.contents.battery_group


# (battery group, bay) as the packer placed them at 42f4038, before the arithmetic moved to `avionics_boxes`.
# Task 17b re-pin (battery model): the sourced cell table picks other packs (g1 Molicel M35A 4S5P, g1_epp_hand and g1_hand
# Samsung 50E 4S2P / 4S4P, g2 Molicel P50B 12S10P, g2_vtail Molicel M35A 12S16P, g3 Tattu G-Tech 50S5P), so the battery
# groups moved; g1_hand's bay is one lane now (pack choice: the pod picked for its new pack). Old -> new, mm:
# g1 173.1 x 86.5 x 72.7 -> 143.4 x 71.7 x 62.8; g2 372.9 x 186.4 x 151.4 -> 294.6 x 147.3 x 125.3;
# g3 555.0 x 277.5 x 185.0 -> 552.3 x 276.1 x 184.1; g2_vtail 389.5 x 194.8 x 156.9 -> 304.8 x 152.4 x 128.7;
# g1_hand 191.3 x 95.6 x 78.8 -> 149.6 x 74.8 x 64.9 (bay 95 x 106 x 40 -> 172 x 51 x 40);
# g1_epp_hand 146.0 x 73.0 x 63.7 -> 118.7 x 59.4 x 54.6. The bays of the others are as they were.
PLACED_M: Final[dict[str, tuple[Box, Box]]] = {
    "g1": ((0.1434, 0.0717, 0.0628), (0.172, 0.051, 0.04)),
    "g2": ((0.2946, 0.1473, 0.1253), (0.095, 0.106, 0.04)),
    "g3": ((0.5523, 0.2761, 0.1841), (0.254, 0.2775, 0.071)),
    "g2_vtail": ((0.3048, 0.1524, 0.1287), (0.095, 0.106, 0.04)),
    "g1_hand": ((0.1496, 0.0748, 0.0649), (0.172, 0.051, 0.04)),
    "g1_epp_hand": ((0.1187, 0.0594, 0.0546), (0.172, 0.051, 0.04)),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_placement_boxes_are_unchanged(round_designs: dict[str, Design], case: str) -> None:
    """On the round pods the boxes were pinned on (a flat pod's: `test_flat_packing`)."""
    group, bay = (item.size_m for item in components.sliders(*round_designs[case]))
    assert group == pytest.approx(PLACED_M[case][0], abs=1e-12)
    assert bay == pytest.approx(PLACED_M[case][1], abs=1e-12)


def _random_contents(rnd: random.Random) -> PodContents:
    def box(length: tuple[float, float], side: tuple[float, float]) -> Box:
        return rnd.uniform(*length), rnd.uniform(*side), rnd.uniform(*side)
    size = rnd.choice((1.0, 1.0, 2.0, 3.5))
    side = (0.03 * size, 0.12 * size)
    return PodContents(box((0.08 * size, 0.40 * size), side), box((0.08, 0.30), side),
                       box((0.05, 0.25), side) if rnd.random() < 0.5 else None,
                       box((0.10, 0.30), side) if rnd.random() < 0.25 else None,
                       rnd.uniform(0.0005, 0.005) * size**2 if rnd.random() < 0.25 else 0.0)


@pytest.mark.parametrize("seed", range(40))
def test_any_boxes_pod_passes_the_fit_check_and_builds(g1_layout: AircraftLayout, seed: int) -> None:
    contents = _random_contents(random.Random(seed))
    _assert_kit_takes(g1_layout, contents, pod_for(contents, True))
    shell = pod_for(contents, False)
    row = _in_a_row(_placed(contents, shell, False), shell)
    assert all(components.fits_section(part, _on(g1_layout, shell)) for part in row)


@pytest.mark.parametrize("seed", range(40))
def test_no_pod_is_larger_than_its_contents_need(g1_layout: AircraftLayout, seed: int) -> None:
    """Half a millimetre off the width or the height, and some part is refused, by the check or by the top margin."""
    contents = _random_contents(random.Random(seed))
    for is_kit in (True, False):
        pod = pod_for(contents, is_kit)
        for less in (PodShape.flat(pod.width_m - 5e-4, pod.height_m, pod.length_m),
                     PodShape.flat(pod.width_m, pod.height_m - 5e-4, pod.length_m)):
            layout, parts = _on(g1_layout, less), _placed(contents, less, is_kit)
            fits = (all(fits_kit(p, layout, S) and _under_the_top_margin(p, less) for p in parts) if is_kit
                    else all(components.fits_section(p, layout) for p in parts))
            assert not fits, (is_kit, pod, less)
