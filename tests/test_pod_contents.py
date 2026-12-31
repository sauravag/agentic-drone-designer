"""The pod sized from what is inside it (pod and boom plan, Task 5): battery, avionics bay, internal payload, generator
and fuel, with the battery pack and the bay arranged for a light, slim pod. No design uses it before Task 13. Expected
sizes are worked out here from the boxes and the kit's own margins; `test_pod_contents_fit.py` has the kit's fit check
and parts judge the pods."""

import dataclasses
import inspect
import json
import math
import random
import subprocess
import sys
from typing import Final, Optional, Sequence

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.components import Cell, ComponentNeeds
from src.schemas.pack_draw import PackDraw
from src.schemas.state import SizingOutput
from src.tools import clearances
from src.tools.clearances import former_reach_m
from src.tools.database.errors import ComponentNotFoundError
from src.tools.database.matcher import match_battery
from src.tools.database.packs import PackBoxError, build_pack, pack_of
from src.tools.database.seed_data import catalog_rows
from src.tools.sizing.aero_model import air_properties, fuselage_drag_area_m2
from src.tools.sizing.matcher_needs import component_needs
from src.tools.sizing import pod_contents
from src.tools.sizing.pod_contents import (ARRANGEMENT_BASIS, KIT_MARGINS, SHELL_FIT_FRACTION, Box,
                                           NoPackArrangementError, PodContents, _grids, best_pod, pack_arrangements,
                                           pod_for, pod_options)
from src.tools.sizing.pod_shape import PodShape
from src.units import WH_TO_J
from tests.reference_designs import CASES

G1: Final[PodContents] = PodContents((0.1730, 0.0865, 0.0730), (0.172, 0.051, 0.040), None, None, 0.0)
RE_PER_M: Final[float] = 1.2e6  # about 18 m/s at sea level
CORNER: Final[float] = 0.125  # of the smaller side


# Cells of the geometry these tests were worked out on (the catalogue's estimate rows before Task 13j): the arrangement
# rules are geometry alone, so the tests keep their own cells rather than follow the catalogue's.
GEOMETRY_CELLS: Final[dict[str, Cell]] = {
    name: Cell(name=f"Test {name}", chemistry=chem, cell_class=kind, nominal_voltage_v=volts, max_voltage_v=4.2,
               capacity_wh=wh, max_current_a=amps, mass_kg=kg, length_m=length, width_m=width, height_m=height)
    for name, chem, kind, volts, wh, amps, kg, length, width, height in (
        ("18650 high-drain", "li_ion", "power", 3.6, 9.0, 30.0, 0.045, 0.065, 0.0185, 0.0185),
        ("21700 power", "li_ion", "power", 3.6, 15.1, 30.0, 0.070, 0.070, 0.021, 0.021),
        ("4680", "li_ion", "power", 3.6, 79.2, 100.0, 0.355, 0.080, 0.046, 0.046),
        ("LiPo pouch 5Ah", "lipo", "pack", 3.7, 18.5, 125.0, 0.105, 0.140, 0.045, 0.0075))}


def _cell(name: str) -> Cell:
    return GEOMETRY_CELLS[name]


# ----------------------------------------------------------------------------------------- the pod ---
def test_the_margins_are_the_parts_own() -> None:
    """Side: cover 1.5 and a former's tab beside the opening, 3 in + 6 wide + a 2 mm web. Bottom: cover, web, 3 mm
    stringer. Top: the same three."""
    assert KIT_MARGINS.side_m == pytest.approx(0.0125, abs=1e-12)
    assert KIT_MARGINS.bottom_m == pytest.approx(0.0065, abs=1e-12)
    assert KIT_MARGINS.top_m == KIT_MARGINS.bottom_m


def test_g1_pod_comes_from_its_contents() -> None:
    pod = pod_for(G1, kit_built=True)
    assert not pod.is_round
    assert pod.width_m == pytest.approx(0.0865 + 0.010 + 2 * 0.0125, abs=1e-9)  # 121.5 mm
    assert pod.height_m == pytest.approx(0.0730 + 0.010 + 2 * 0.0065, abs=1e-9)  # 96 mm
    assert pod.length_m == pytest.approx((0.173 + 0.172 + 3 * 0.010 + 0.002) / 0.55, abs=1e-9)  # 685.5 mm


def test_the_last_part_keeps_the_room_the_fit_check_reads() -> None:
    """Behind a box the check reads half a gap, a former (3 mm) and a web on each side of it (2 mm): 12 mm, 2 more than
    the gap. Ahead of it only one web counts, which is the gap itself. Without a kit there is no former."""
    assert former_reach_m(0.003, 0.002) == pytest.approx((0.010, 0.012), abs=1e-12)
    kit, shell = pod_for(G1, True), pod_for(G1, False)
    row = 0.173 + 0.172 + 2 * 0.010  # a gap ahead and one between
    assert 0.55 * kit.length_m - row == pytest.approx(0.012, abs=1e-9)
    assert 0.55 * shell.length_m - row == pytest.approx(0.010, abs=1e-9)


def test_the_pod_does_not_depend_on_the_aircrafts_weight() -> None:
    """No mass reaches the pod (the two weight rates only rank the options), and the contents cannot change under it:
    equal calls give equal pods (H4)."""
    for function in (pod_for, best_pod):
        names = set(inspect.signature(function).parameters)
        assert names <= {"contents", "options", "default", "kit_built", "length_factor", "min_width_m",
                         "min_height_m", "reynolds_per_m", "shell_kg_per_m2", "drag_kg_per_m2"}
    assert not [f.name for f in dataclasses.fields(PodContents) if "mass" in f.name or f.name.endswith("_kg")]
    with pytest.raises(dataclasses.FrozenInstanceError):
        G1.fuel_m3 = 1.0  # type: ignore[misc]
    assert pod_for(G1, True) == pod_for(G1, True)


def test_a_wide_internal_payload_widens_only_the_pod() -> None:
    """Review Focus 3. The payload also takes its own length and three gaps' worth of room: one between, two of its
    own."""
    wide = dataclasses.replace(G1, payload=(0.100, 0.120, 0.040))
    base, pod = pod_for(G1, True), pod_for(wide, True)
    assert pod.width_m == pytest.approx(0.120 + 0.010 + 2 * 0.0125, abs=1e-9)
    assert pod.height_m == base.height_m
    assert pod.length_m == pytest.approx(base.length_m + (0.100 + 2 * 0.010) / 0.55, abs=1e-9)


def test_a_tall_internal_payload_makes_only_the_pod_taller() -> None:
    """It rides on the pod's axis, with the same margin on both sides of it."""
    pod = pod_for(dataclasses.replace(G1, payload=(0.100, 0.060, 0.110)), True)
    assert pod.width_m == pod_for(G1, True).width_m
    assert pod.height_m == pytest.approx(0.110 + 0.010 + 2 * 0.0065, abs=1e-9)


def test_height_grows_until_the_corners_clear_the_boxes() -> None:
    """A big pod's rounded corners reach past the side margin. By hand: the opening's corner touches the corner's arc
    of what the kit leaves, 6 mm in from its side, at the bottom; the top corner has the same arc above it."""
    pod = pod_for(dataclasses.replace(G1, battery_group=(0.379, 0.1895, 0.1534)), True)
    radius = CORNER * pod.height_m - 0.0065
    drop = radius - math.sqrt(radius**2 - (radius - 0.006) ** 2)
    assert drop > 0.002
    assert pod.height_m == pytest.approx(0.1534 + 0.010 + 2 * (0.0065 + drop), abs=1e-9)
    assert pod.width_m == pytest.approx(0.1895 + 0.035, abs=1e-9)


def test_a_shell_pod_keeps_todays_tenth() -> None:
    """Without a kit the boxes sit on the axis inside 0.90 of the section, corners included, with no gap beside them."""
    assert SHELL_FIT_FRACTION == 0.90
    pod = pod_for(G1, kit_built=False)
    assert pod.width_m == pytest.approx(0.0865 / 0.90, abs=1e-9)
    corner = CORNER * min(pod.width_m, pod.height_m)
    assert pod.height_m == pytest.approx(0.0730 / 0.90 + 2 * corner, abs=1e-9)  # the box is as wide as the room
    assert pod.full_section.scaled(0.90).holds_box(0.0, 0.0, 0.0865 / 2, 0.0730 / 2, 1e-9)


def test_fuel_and_generator_take_their_room_in_the_constant_section() -> None:
    generator = (0.200, 0.150, 0.120)
    pod = pod_for(dataclasses.replace(G1, generator=generator, fuel_m3=0.004), kit_built=False)
    tank = 1.10 * 0.004 / (0.80 * pod.width_m * 0.80 * pod.height_m)
    assert pod.width_m == pytest.approx(0.150 / 0.90, abs=1e-9)
    assert pod.length_m == pytest.approx((0.173 + 0.172 + 0.200 + tank + 5 * 0.010) / 0.55, abs=1e-9)


def test_a_kit_pod_leaves_the_tank_its_openings_too() -> None:
    """The tank fills 0.80 of the pod, so a small pod has no room for a tab beside it."""
    pod = pod_for(dataclasses.replace(G1, fuel_m3=0.001), kit_built=True)
    assert (pod.width_m - 0.80 * pod.width_m - 0.010) / 2 == pytest.approx(0.0125, abs=1e-9)
    # over the tank's opening: the margin, and what the corner comes down to where the opening ends, 6 mm in
    radius = CORNER * pod.height_m - 0.0065
    drop = radius - math.sqrt(radius**2 - (radius - 0.006) ** 2)
    assert (pod.height_m - 0.80 * pod.height_m - 0.010) / 2 == pytest.approx(0.0065 + drop, abs=1e-9)


def test_length_factor_and_minimum_width() -> None:
    base = pod_for(G1, True)
    assert pod_for(G1, True, length_factor=1.5).length_m == pytest.approx(1.5 * base.length_m)
    assert pod_for(G1, True, length_factor=0.6) == base  # never shorter than what is inside
    wider = pod_for(G1, True, min_width_m=0.160)
    assert (wider.width_m, wider.height_m, wider.length_m) == (0.160, base.height_m, base.length_m)
    assert pod_for(G1, True, min_width_m=0.05) == base
    assert pod_for(G1, False, min_width_m=0.160).width_m == 0.160


@pytest.mark.parametrize("change", [{"battery_group": (0.0, 0.1, 0.1)}, {"bay": (0.1, math.nan, 0.1)},
                                    {"payload": (0.1, -0.1, 0.1)}, {"generator": (math.inf, 0.1, 0.1)},
                                    {"fuel_m3": -1.0}, {"fuel_m3": math.nan}])
def test_non_physical_contents_are_refused(change: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="pod's contents"):
        dataclasses.replace(G1, **change)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_a_non_physical_length_factor_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="length factor"):
        pod_for(G1, True, length_factor=bad)


# ------------------------------------------------------------------------------------ arrangements ---
PACK_BOX: Final[Box] = (0.1731, 0.0865, 0.0577)  # the G1's 3S8P as `pack_envelope` gives it


def _holds(cell: Cell, box: Box) -> int:
    """The most cells a plain grid fits in the box, over the cell's orientations."""
    sides = (cell.length_m, cell.width_m, cell.height_m)
    turns = {(sides[a], sides[b], sides[c]) for a, b, c in ((0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1),
                                                            (2, 1, 0))}
    return max(math.prod(int(side / cell_side + 1e-3) for side, cell_side in zip(box, turn)) for turn in turns)


@pytest.mark.parametrize(("name", "series", "parallel"), [("18650 high-drain", 3, 8), ("21700 power", 12, 7),
                                                          ("4680", 16, 2), ("LiPo pouch 5Ah", 6, 1)])
def test_arrangements_keep_every_cell_and_the_packs_volume(name: str, series: int, parallel: int) -> None:
    cell = _cell(name)
    pack = pack_of(cell, series, parallel, DEFAULT_ASSUMPTIONS)
    box = (pack.length_m, pack.width_m, pack.height_m)
    arranged = pack_arrangements(cell, series, parallel, box)
    assert (arranged[0] == box) == (_holds(cell, box) >= series * parallel)  # its own box only where the cells fit it
    assert len(arranged) >= 3 and len(set(arranged)) == len(arranged)
    for option in arranged:
        assert _holds(cell, option) >= series * parallel, option
        assert math.prod(option) == pytest.approx(math.prod(box), rel=0.01), option


def test_no_arrangement_is_thinner_than_its_cells() -> None:
    for cell in catalog_rows("cells"):
        for series, parallel in ((3, 1), (6, 2), (14, 5)):
            pack = pack_of(cell, series, parallel, DEFAULT_ASSUMPTIONS)
            box = (pack.length_m, pack.width_m, pack.height_m)
            for option in pack_arrangements(cell, series, parallel, box):  # sides rounded to 0.1 mm
                assert min(option) >= min(cell.length_m, cell.width_m, cell.height_m) - pod_contents.PACK_ROUNDING_M


@pytest.mark.parametrize(("series", "parallel", "box", "held"), [
    (4, 8, (0.1905, 0.0952, 0.0635), 30),  # g1_hand's: 2 x 5 x 3 cells lying along the pod
    (4, 5, (0.1629, 0.0814, 0.0543), 16),  # g1_epp_hand's
    (3, 7, None, 14)])  # the cells' own volume (Task 13j): the 3 : 1.5 : 1 box holds 14 of 21
def test_a_default_box_that_cannot_hold_its_cells_is_no_arrangement(series: int, parallel: int, box: Optional[Box],
                                                                    held: int) -> None:
    """The 3 : 1.5 : 1 box has the pack's volume, not always room for its cells in a plain grid. Such a pack can't be
    built, so it is never offered."""
    cell = _cell("18650 high-drain")
    if box is None:
        pack = pack_of(cell, series, parallel, DEFAULT_ASSUMPTIONS)
        box = (pack.length_m, pack.width_m, pack.height_m)
    assert _holds(cell, box) == held < series * parallel
    arranged = pack_arrangements(cell, series, parallel, box)
    assert box not in arranged and arranged


def test_the_default_box_is_kept_where_its_cells_fit_it_only_when_turned() -> None:
    """2S7P: lying along the pod 12 of the 14 cells fit the box; lying across it all 14 do."""
    cell, box = _cell("18650 high-drain"), (0.1446, 0.0723, 0.0482)
    assert pack_arrangements(cell, 2, 7, box)[0] == box


def test_a_volume_too_small_for_the_cells_is_refused_in_words() -> None:
    """A box smaller than the cells' own leaves no box that could be built."""
    tight = tuple(0.8 * side for side in PACK_BOX)
    with pytest.raises(NoPackArrangementError, match="3S8P"):
        pack_arrangements(_cell("18650 high-drain"), 3, 8, tight)


def test_the_arrangements_basis_says_what_it_leaves_out() -> None:
    for gap in ("parallel groups may not line up", "no limit here", "no battery tray"):
        assert gap in ARRANGEMENT_BASIS


def test_pouches_stack_along_their_thickness_only() -> None:
    cell = _cell("LiPo pouch 5Ah")  # 140 x 45 x 7.5 mm
    box = (0.150, 0.075, 0.050)
    grown = (math.prod(box) / (6 * 0.140 * 0.045 * 0.0075)) ** (1 / 3)
    stack = sorted(grown * side for side in (0.140, 0.045, 6 * 0.0075))
    assert all(sorted(option) == pytest.approx(stack, abs=1e-4) for option in pack_arrangements(cell, 6, 1, box)[1:])


def test_a_pouch_packs_own_box_is_kept_only_where_one_stack_fits_it() -> None:
    """The same rule as for the boxes offered beside it: one stack, never several side by side. Six 5 Ah pouches are a
    45 mm stack; in 150 x 100 x 25 mm they fit only as two stacks of three."""
    cell = _cell("LiPo pouch 5Ah")  # 140 x 45 x 7.5 mm
    one_stack, two_stacks = (0.150, 0.050, 0.050), (0.150, 0.100, 0.025)
    assert _holds(cell, two_stacks) == 6
    assert pack_arrangements(cell, 6, 1, one_stack)[0] == one_stack
    assert two_stacks not in pack_arrangements(cell, 6, 1, two_stacks)


@pytest.mark.parametrize("count", [1, 7, 24, 60])
def test_no_grid_carries_a_spare_layer(count: int) -> None:
    """Every grid that holds the cells and would not without any one of its layers: 24 cells fill 5 x 5 x 1, but in
    5 x 6 x 1 a whole row is spare."""
    def is_tight(n: tuple[int, int, int]) -> bool:
        return math.prod(n) >= count and all(math.prod(n) * (k - 1) / k < count for k in n)
    sides = range(1, count + 1)
    expected = {(a, b, c) for a in sides for b in sides for c in sides if is_tight((a, b, c))}
    assert set(_grids(count)) == expected and len(list(_grids(count))) == len(expected)
    assert count != 24 or ((5, 5, 1) in expected and (5, 6, 1) not in expected)


# ---------------------------------------------------------------------------------------- the choice ---
KIT_KG_PER_M2: Final[float] = 1.54  # sizing's areal density of a kit pod (`mass_model.pod_shell_areal_kg_m2`)


def _g1_options() -> list[PodContents]:
    return [dataclasses.replace(G1, battery_group=(l, w, h + 0.015))
            for l, w, h in pack_arrangements(_cell("18650 high-drain"), 3, 8, PACK_BOX)]


G1_DEFAULT: Final[PodContents] = dataclasses.replace(G1, battery_group=(PACK_BOX[0], PACK_BOX[1], PACK_BOX[2] + 0.015))


def _weight_kg(pod: PodShape, drag_kg_per_m2: float) -> float:
    """Shell and stored energy by hand: sizing's wetted area is 0.75 of a straight tube of the section."""
    corner = CORNER * min(pod.width_m, pod.height_m)
    perimeter = 2 * (pod.width_m + pod.height_m) - 8 * corner + 2 * math.pi * corner
    drag = fuselage_drag_area_m2(pod, RE_PER_M * pod.length_m)
    return KIT_KG_PER_M2 * 0.75 * perimeter * pod.length_m + drag_kg_per_m2 * drag


@pytest.mark.parametrize("drag_kg_per_m2", [0.0, 20.0, 130.0, 2000.0])
def test_the_lightest_arrangement_no_wider_than_the_default_packs_is_chosen(drag_kg_per_m2: float) -> None:
    options = _g1_options()
    index, pod = best_pod(options, [G1_DEFAULT], True, 1.0, 0.0, RE_PER_M, KIT_KG_PER_M2, drag_kg_per_m2)
    pods = [pod_for(o, True) for o in options]
    allowed = [_weight_kg(p, drag_kg_per_m2) for p in pods if p.width_m <= 0.1215 + 1e-9]
    assert pod == pods[index] and 1 < len(allowed) < len(pods)
    assert _weight_kg(pod, drag_kg_per_m2) == pytest.approx(min(allowed), abs=1e-12)
    assert _weight_kg(pod, drag_kg_per_m2) < _weight_kg(pods[0], drag_kg_per_m2)


# The closed kit designs of the three G1s: cell, S, P, the pack's default box, drag's cost (kg/m2), today's preview (mm).
G1_BAYS: Final[tuple[Box, Box]] = ((0.172, 0.051, 0.040), (0.095, 0.106, 0.040))  # in one lane, in two
G1_KITS: Final[dict[str, tuple[str, int, int, Box, float, tuple[int, int, int]]]] = {
    "g1": ("18650 high-drain", 3, 8, (0.1731, 0.0865, 0.0577), 83.5, (111, 103, 687)),
    "g1_hand": ("18650 high-drain", 4, 8, (0.1905, 0.0952, 0.0635), 38.9, (122, 115, 687)),
    "g1_epp_hand": ("18650 high-drain", 4, 5, (0.1629, 0.0814, 0.0543), 29.1, (110, 102, 643)),
}


def _in_both_bays(boxes: Sequence[Box], payload: Optional[Box]) -> list[PodContents]:
    """Each pack box with its 5 mm power module on top, with the G1's bay in one lane and in two."""
    return [PodContents((l, w, h + 0.015), bay, payload, None, 0.0) for l, w, h in boxes for bay in G1_BAYS]


def _options_of(case: str, payload: Optional[Box] = None) -> tuple[list[PodContents], list[PodContents]]:
    """(the case's options, its default pack's)."""
    cell, series, parallel, box, _, _ = G1_KITS[case]
    return (_in_both_bays(pack_arrangements(_cell(cell), series, parallel, box), payload),
            _in_both_bays([box], payload))


def _pick(options: Sequence[PodContents], default: Sequence[PodContents], case: str,
          min_width_m: float = 0.0) -> PodShape:
    req = CASES[case]
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    return best_pod(options, default, True, 1.0, min_width_m, rho * req.cruise_speed_ms / mu, KIT_KG_PER_M2,
                    G1_KITS[case][4])[1]


@pytest.mark.parametrize("case", sorted(G1_KITS))
def test_a_g1_gets_a_slim_pod(case: str) -> None:
    """No wider than the default pack in one lane asks for, though two lanes in a shorter, wider pod are lighter."""
    _, _, _, box, _, expected = G1_KITS[case]
    pod = _pick(*_options_of(case), case)
    assert tuple(round(1e3 * side) for side in (pod.width_m, pod.height_m, pod.length_m)) == expected
    assert pod.width_m <= box[1] + 0.010 + 2 * 0.0125 + 1e-9


@pytest.mark.parametrize("case", sorted(G1_KITS))
def test_the_order_of_the_options_does_not_change_the_pod(case: str) -> None:
    """The cap comes from the default pack's own options, named as such, and two lanes there cannot raise it."""
    options, default = _options_of(case)
    expected, rnd = _pick(options, default, case), random.Random(6)
    for _ in range(75):  # 300 orders over the four cases
        assert _pick(rnd.sample(options, len(options)), rnd.sample(default, len(default)), case) == expected


@pytest.mark.parametrize("drag_kg_per_m2", [0.0, 38.9, 2000.0])
def test_a_default_pack_that_cannot_be_built_sets_the_cap_and_is_never_picked(drag_kg_per_m2: float) -> None:
    options, default = _options_of("g1_hand")
    index, pod = best_pod(options, default, True, 1.0, 0.0, RE_PER_M, KIT_KG_PER_M2, drag_kg_per_m2)
    assert options[index].battery_group != default[0].battery_group
    widths = [pod_for(o, True).width_m for o in options]
    cap = 0.0952 + 0.010 + 2 * 0.0125
    assert pod.width_m <= cap + 1e-9 < max(widths)


def test_with_every_option_over_the_cap_the_narrowest_pod_is_taken() -> None:
    """The cap is about looks, not feasibility. The narrowest wins here though a wider pod would weigh less; two of the
    same width are ranked by weight as usual."""
    slim, wide, longer = (dataclasses.replace(G1, battery_group=group) for group in (
        (0.260, 0.130, 0.060), (0.120, 0.150, 0.060), (0.300, 0.130, 0.060)))
    for options, best in (([wide, slim], 1), ([longer, slim, wide], 1), ([wide], 0)):
        index, pod = best_pod(options, [G1], True, 1.0, 0.0, RE_PER_M, KIT_KG_PER_M2, 0.0)
        assert index == best and pod == pod_for(options[best], True)
        assert pod.width_m > pod_for(G1, True).width_m
    assert pod_for(wide, True).wetted_area_m2 < pod_for(slim, True).wetted_area_m2


def test_a_wide_payload_sets_the_cap_for_every_arrangement() -> None:
    """150 mm of payload makes every pod 185 mm wide, so the lightest of them all is allowed: the two-lane bay fits."""
    options, default = _options_of("g1", payload=(0.100, 0.150, 0.040))
    pod = _pick(options, default, "g1")
    assert pod.width_m == pytest.approx(0.185, abs=1e-9)
    assert pod.length_m < pod_for(options[0], True).length_m  # two lanes, shorter
    assert _pick(*_options_of("g1"), "g1").width_m < 0.1215


def test_a_minimum_width_above_the_cap_wins() -> None:
    options, default = _options_of("g1")
    pod = _pick(options, default, "g1", min_width_m=0.160)
    assert pod.width_m == 0.160
    assert pod.length_m < pod_for(options[0], True).length_m  # the two-lane bay fits it, so it is allowed again


def test_more_drag_cost_makes_the_pod_slimmer_and_longer() -> None:
    """Where every gram of battery counts the shell's extra skin is worth it; where drag is free it is not."""
    options = _g1_options()
    short, long = (best_pod(options, [G1_DEFAULT], True, 1.0, 0.0, RE_PER_M, KIT_KG_PER_M2, k)[1]
                   for k in (20.0, 2000.0))
    assert long.length_m > short.length_m and long.full_section.area_m2 < short.full_section.area_m2
    assert long.wetted_area_m2 > short.wetted_area_m2


def test_equal_weight_goes_to_the_shorter_pod_and_then_to_the_first_option() -> None:
    long, short = dataclasses.replace(G1, bay=(0.300, 0.051, 0.040)), G1
    for options, expected in (([long, short, short], 1), ([short, long], 0)):
        assert best_pod(options, [short], True, 1.0, 0.0, RE_PER_M, 0.0, 0.0) == (expected, pod_for(short, True))


@pytest.mark.parametrize(("options", "default"), [([], [G1]), ([G1], [])])
def test_best_pod_needs_an_option_and_the_default_pack(options: list[PodContents],
                                                       default: list[PodContents]) -> None:
    with pytest.raises(ValueError, match="no contents"):
        best_pod(options, default, True, 1.0, 0.0, RE_PER_M, KIT_KG_PER_M2, 100.0)


@pytest.mark.parametrize("rates", [(-1.0, 1.0), (1.0, -1.0), (math.nan, 1.0), (1.0, math.inf)])
def test_non_physical_weight_rates_are_refused(rates: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match="weight rates"):
        best_pod([G1], [G1], True, 1.0, 0.0, RE_PER_M, *rates)


# ------------------------------------------------------------------------------- the stored choices ---
def test_the_choices_stay_out_of_records_that_lack_them(round_designs: dict) -> None:
    """A round pod's record has no flat pod's choices."""
    sizing, _ = round_designs["g1"]
    record = json.loads(sizing.model_dump_json())
    assert "battery_box_m" not in record and "avionics_lanes" not in record
    chosen = sizing.model_copy(update={"battery_box_m": (0.26, 0.075, 0.045), "avionics_lanes": 2})
    assert SizingOutput.model_validate_json(chosen.model_dump_json()) == chosen
    needs = component_needs(sizing, CASES["g1"])
    assert needs.battery_box_m is None and "battery_box_m" not in needs.model_dump()
    assert component_needs(chosen, CASES["g1"]).battery_box_m == (0.26, 0.075, 0.045)


def test_the_bom_builds_the_pack_in_the_chosen_box(catalog, designs: dict) -> None:
    from src.tools.database.matcher import select_bom  # noqa: PLC0415

    sizing, bom = designs["g1"]
    needs = component_needs(sizing, CASES["g1"])
    plain = bom.battery
    cell = next(c for c in catalog_rows("cells") if c.name == plain.cell_name)
    box = pack_arrangements(cell, plain.series, plain.parallel, (plain.length_m, plain.width_m, plain.height_m))[3]
    arranged = select_bom(catalog, needs.model_copy(update={"battery_box_m": box})).battery
    assert (arranged.length_m, arranged.width_m, arranged.height_m) == box
    assert arranged == plain.model_copy(update=dict(zip(("length_m", "width_m", "height_m"), box)))


def test_a_box_of_another_pack_is_refused(catalog) -> None:
    cell = next(c for c in catalog_rows("cells") if c.name == "Molicel INR-18650-P30B")
    # 3S strings of 32.4 Wh at 1 W (0.96 x 0.97 delivered): 7.5 strings' worth needs 8
    draw = PackDraw.single(1.0, 7.5 * 3 * cell.capacity_wh * 0.96 * 0.97 * WH_TO_J, 0.0)
    with pytest.raises(PackBoxError, match="3S8P"):
        build_pack(cell, 3, draw, DEFAULT_ASSUMPTIONS, box_m=(0.3, 0.2, 0.1))
    with pytest.raises(ComponentNotFoundError, match="3S8P"):
        match_battery(catalog, cell.name, 3, draw, box_m=(0.3, 0.2, 0.1))


@pytest.mark.parametrize("bad", [(0.0, 0.1, 0.1), (0.1, -0.1, 0.1), (0.1, 0.1, math.nan)])
def test_a_non_physical_battery_box_is_refused(designs: dict, bad: Box) -> None:
    needs = component_needs(designs["g1"][0], CASES["g1"])
    with pytest.raises(ValueError):
        ComponentNeeds.model_validate({**needs.model_dump(), "battery_box_m": bad})


# ---------------------------------------------------------------------------------- where it may live ---
def test_sizing_does_not_load_the_cad_kernel() -> None:
    """M3: the constants the pod is sized with live in a module without build123d, and their old homes give the same."""
    code = ("import sys, src.tools.sizing.mission_solver, src.tools.sizing.pod_contents; "
            "sys.exit('build123d' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_the_fit_constants_have_one_home() -> None:
    pytest.importorskip("build123d")
    from src.tools.aero_cad import components, placed  # noqa: PLC0415
    from src.tools.fabrication import formers, tubes, wing_retention  # noqa: PLC0415

    assert placed.COMPONENT_GAP_M is clearances.COMPONENT_GAP_M
    assert tubes.MIN_WEB_M is clearances.MIN_WEB_M
    assert formers.TAB_ROOM_M is clearances.TAB_ROOM_M
    assert wing_retention.BOLT_THREAD_MARGIN_M is clearances.BOLT_THREAD_MARGIN_M
    assert components.RADIAL_FIT_MARGIN is clearances.SHELL_FIT_FRACTION is SHELL_FIT_FRACTION
    assert components.TANK_DIAMETER_FRACTION is clearances.TANK_SECTION_FRACTION


def test_options_pair_every_pack_with_both_bay_layouts(designs: dict) -> None:
    sizing, _ = designs["g1"]
    boxes = (PACK_BOX, (0.26, 0.075, 0.0443))
    options = pod_options(boxes, sizing.avionics_set, True, None, None, 0.0)
    assert [(o.battery_box_m, o.avionics_lanes) for o in options] == [(b, n) for b in boxes for n in (1, 2)]
    one, two = options[0].contents, options[1].contents
    assert one.battery_group == pytest.approx((0.1731, 0.0865, 0.0577 + 0.010 + 0.005), abs=1e-9)
    assert one.bay == pytest.approx((0.172, 0.051, 0.040), abs=1e-9)
    assert two.bay == pytest.approx((0.095, 0.106, 0.040), abs=1e-9)
    bare = pod_options(boxes[:1], sizing.avionics_set, False, None, None, 0.0)[0].contents
    assert bare.battery_group == PACK_BOX and bare.bay[0] > one.bay[0]  # the module then rides in the bay


def test_pods_are_flat(designs: dict) -> None:
    assert isinstance(pod_for(G1, True), PodShape) and not pod_for(G1, False).is_round


def test_the_pod_for_some_contents_is_worked_out_once() -> None:
    """Sizing asks for the pod of the same contents thousands of times a run (Task 13a review: 24 thousand calls)."""
    contents = PodContents((0.10, 0.07, 0.05), (0.09, 0.05, 0.03), None, None, 0.0)
    pod_contents.pod_for.cache_clear()
    first = pod_contents.pod_for(contents, True)
    assert pod_contents.pod_for(contents, True) is first and pod_contents.pod_for.cache_info().hits == 1
