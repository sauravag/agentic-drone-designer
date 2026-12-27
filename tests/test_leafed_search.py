"""The leaved gear's height search (`gear._leafed`) made cheap without changing a result (Task 13i, item 1): it is
memoised on its exact inputs, and the nose leg's own mass, which no step of the search reads, is weighed once on the
gear it returns rather than at every height it tries. The search as it was before is kept here as the reference."""
import dataclasses
import itertools
import math
from typing import Optional

import pytest

from src.tools import gear as g
from src.tools.gear import GearGeometry, GearInputs, PropellerDisc
from src.tools.main_leaf import LINEAR_SHARE, mains_kg
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

G1_POD = PodShape.flat(0.1122, 0.112, 0.771, NOSE_LENGTH_M)
# a 20 kg runway option the agent's explorer probes (captured from the description run of tests/test_ui.py): leaves
# hold, none clears, so the old search ran its every step to HIGHEST_M
BIG_POD = PodShape(0.2033, 0.2734880681876588, 0.0254125, 1.7088051863333586, 0.06)
BIG = GearInputs("runway", BIG_POD, 0.29935243797393957, 3.5922292556872746, 0.5573226790494512,
                 PropellerDisc(0.0, 0.0, 0.381), (2.0152222965499726, -0.030137230101842126), 19.802204420808984)
MASSES_KG = (1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0, 20.0, 25.0, 30.0, 40.0, 60.0, 300.0)


def _geometries(mtow_kg: float) -> tuple[GearInputs, ...]:
    """g1's blunt flat pod (with and without its packed CG height), the explorer's big blunt pod, a round pod with no
    tail point, and a flat pointed pod."""
    g1 = GearInputs("runway", G1_POD, 0.157, 1.875, 0.3155, PropellerDisc(0.0, 0.0, 0.2032), (0.94, -0.0125), mtow_kg)
    return (g1, dataclasses.replace(g1, z_cg_m=0.02), dataclasses.replace(BIG, mtow_kg=mtow_kg),
            GearInputs("runway", PodShape.round_pod(0.16, 1.1), 0.2, 2.4, 0.42, PropellerDisc(0.0, 0.0, 0.28),
                       None, mtow_kg),
            GearInputs("runway", PodShape.flat(0.14, 0.13, 0.9), 0.18, 2.2, 0.36, PropellerDisc(-0.01, 0.0, 0.25),
                       (1.2, -0.02), mtow_kg))


def _reference(inputs: GearInputs, base: float, x_main_min: float) -> GearGeometry:
    """`gear._leafed` as it was at 6cf6e571, line for line (its nose leg weighed at every height tried)."""
    def tried(height: float) -> tuple[GearGeometry, float]:
        gear = g._tricycle(inputs, height, x_main_min)
        leaf = g._leaf(inputs, gear)
        if leaf is None:
            return gear, math.inf
        short = g._needed_m(inputs, base, x_main_min, leaf.clear_sag_m, leaf.clear_sag_m) - height
        over = leaf.give_m - min(height - 0.5 * inputs.pod.height_m, LINEAR_SHARE * leaf.long_m)
        weighed = dataclasses.replace(gear, main_leaf=leaf, main_kg=mains_kg(leaf, inputs.mtow_kg, inputs.pod.width_m))
        return dataclasses.replace(weighed, nose_kg=g._nose_kg(inputs, weighed)), max(short, over)
    low = g._needed_m(inputs, base, x_main_min, 0.0, 0.0)
    nearest, height = tried(low), low
    if nearest[1] <= 0.0:
        return nearest[0]
    while height < g.HIGHEST_M:
        height += g.HEIGHT_STEP_M
        found = tried(height)
        if found[1] == math.inf:
            break
        if found[1] <= 0.0:
            below = height - g.HEIGHT_STEP_M
            while height - below > g.SETTLED_M:
                middle = 0.5 * (below + height)
                below, height = (middle, height) if tried(middle)[1] > 0.0 else (below, middle)
            return tried(height)[0]
        nearest = min(nearest, found, key=lambda one: one[1])
    gear, short = nearest
    if gear.main_leaf is None:
        return dataclasses.replace(gear, faults=(*gear.faults, "no leaf of the stock list holds the landing"))
    leaf = gear.main_leaf
    tail = g._tail_leg_height_m(inputs, x_main_min, leaf.clear_sag_m)
    rotation = g._rotation_leg_height_m(inputs, x_main_min) + leaf.clear_sag_m
    what = ("the tail, 12 degrees nose-up with the leaves sagging" if tail >= rotation
            else "the propeller at rotation with the leaves sagging")
    return dataclasses.replace(gear, faults=(*gear.faults,
        f"no main legs hold: the nearest gear, {gear.leg_height_m * 1e3:.0f} mm tall, is {short * 1e3:.0f} mm short "
        f"for {what} (give {leaf.give_m * 1e3:.0f} mm) at any height to {g.HIGHEST_M * 1e3:.0f} mm",))


def _search_args(inputs: GearInputs) -> tuple[GearInputs, float, float]:
    """`landing_gear`'s own base height and least main-gear station."""
    base = max(inputs.pod.height_m, inputs.propeller.diameter_m) / 2 * (1 + g.GEAR_CLEARANCE_FRACTION)
    return inputs, base, inputs.x_cg_m + g.MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m


@pytest.mark.parametrize("mtow_kg", MASSES_KG)
def test_the_search_gives_what_the_old_search_gave(mtow_kg: float) -> None:
    """Identical gear (height, contacts, leaf, masses) and fault text, on every geometry, from 1 to 300 kg."""
    for inputs in _geometries(mtow_kg):
        # Arrange
        args = _search_args(inputs)
        g._leafed.cache_clear()
        # Act
        found = g._leafed(*args)
        # Assert
        assert found == _reference(*args), (mtow_kg, inputs.pod)


def test_the_grid_meets_every_way_the_search_ends() -> None:
    """The grid holds a gear that clears, one where leaves hold and none clears, and one where no leaf holds."""
    ends = {("clears" if not found.faults else "none clears" if found.main_leaf is not None else "no leaf")
            for found in (g._leafed(*_search_args(inputs))
                          for inputs in itertools.chain.from_iterable(map(_geometries, MASSES_KG)))}
    assert ends == {"clears", "none clears", "no leaf"}


def test_the_same_inputs_are_searched_once() -> None:
    # Arrange
    args = _search_args(BIG)
    g._leafed.cache_clear()
    # Act
    first, second = g._leafed(*args), g._leafed(*args)
    # Assert: the second is the first, not searched again
    assert second is first


def test_the_nose_leg_is_weighed_once_a_search(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nose leg's parts are weighed on the gear the search returns, not at each of the ~340 heights it tries."""
    # Arrange
    weighed: list[float] = []
    real = g._nose_kg

    def counted(inputs: GearInputs, gear: GearGeometry) -> float:
        weighed.append(gear.leg_height_m)
        return real(inputs, gear)
    monkeypatch.setattr(g, "_nose_kg", counted)
    g._leafed.cache_clear()
    # Act
    found: Optional[GearGeometry] = g._leafed(*_search_args(BIG))
    # Assert
    assert found is not None and found.nose_kg is not None and found.faults
    assert weighed == [found.leg_height_m]
