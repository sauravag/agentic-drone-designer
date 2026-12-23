"""The sandbag test of a flat-sided kit's wing joint, for its build sheet (SI).

The wing's lift is spread elliptically along the half-span b, as the kit's own spar moments are (`tubes`). The bags put
it on in LOAD_PLACES equal lumps, each at the middle of its own share of the lift. The bending moment under them is
nowhere above the lift's: at the pod's middle and at every border between two shares it is the same, and in between,
where the lift's moment curves and the bags' runs straight, it is less.

The first loading has both wings at the limit, the second one wing at the limit and UNSYMMETRICAL_WING_LOAD_FRACTION on
the other: the design's own unsymmetrical case (`wing_joint_loads`) without its torque, so no part gets more than its
limit load.
"""

import math
from dataclasses import dataclass
from typing import Final, Sequence

from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.load_case_basis import UNSYMMETRICAL_WING_LOAD_FRACTION
from src.tools.fabrication.side_plate_tabs import TabGeometry
from src.tools.fabrication.tubes import BISECTION_ITERATIONS, PlateLoads, SparPlan
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase
from src.units import G0, MM_PER_M, PERCENT

LOAD_PLACES: Final[int] = 3
MID_CHORD_ARM: Final[float] = 0.25  # of the chord, from the spar to the middle
CASE: Final[str] = "sandbags"


def _lift_inside(share_of_span: float) -> float:
    """The part of an elliptical half-wing's lift that acts inside this share of its span."""
    x = share_of_span
    return 2.0 / math.pi * (x * math.sqrt(1.0 - x**2) + math.asin(x))


def _border(lift_share: float) -> float:
    low, high = 0.0, 1.0
    for _ in range(BISECTION_ITERATIONS):
        middle = 0.5 * (low + high)
        low, high = (middle, high) if _lift_inside(middle) < lift_share else (low, middle)
    return 0.5 * (low + high)


def bag_places(semi_span_m: float) -> tuple[float, ...]:
    """Where the equal bags go on one wing, from the pod's middle: the middle of each equal share of the lift."""
    borders = [0.0, *(_border(k / LOAD_PLACES) for k in range(1, LOAD_PLACES)), 1.0]

    def moment(x: float) -> float:  # of the lift outside x, about the middle, over the whole lift and the half-span
        return 4.0 / (3.0 * math.pi) * (1.0 - x**2) ** 1.5
    return tuple(LOAD_PLACES * (moment(a) - moment(b)) * semi_span_m for a, b in zip(borders, borders[1:]))


@dataclass(frozen=True)
class LoadTest:
    wing_n: float  # on one wing, at the limit
    places_m: tuple[float, ...]
    even_tab_share: float  # of the fore tab's greatest load, by both wings at the limit
    one_sided_tab_share: float
    even_spread_factor: float  # what the same weight spread evenly along the wing does to the centre moment
    mid_chord_factor: float  # the torque of bags at mid-chord over the design's root torque


def load_test(loads: PlateLoads, spar: SparPlan, layout: AircraftLayout, geometry: TabGeometry,
              cases: Sequence[JointCase]) -> LoadTest:
    wing, wing_n, span = layout.wing, loads.shear_n, geometry.plate_span_m

    def fore_tab_n(lift_n: float, roll_nm: float, torque_nm: float = 0.0) -> float:
        side_n = abs(lift_n) / WINGS + abs(roll_nm) / span
        return (side_n * (geometry.gap_m - geometry.socket_m) + abs(torque_nm) / WINGS) / geometry.gap_m
    worst_n = max(fore_tab_n(case.lift_n, case.roll_nm, case.torque_nm) for case in cases)
    other = UNSYMMETRICAL_WING_LOAD_FRACTION
    places = bag_places(wing.semi_span_m)
    moment_nm = wing_n * sum(places) / len(places)
    root, tip = wing.root_chord_m, wing.chord_at(wing.semi_span_m)
    mean_chord = 2.0 / 3.0 * (root + tip - root * tip / (root + tip))
    torque_nm = max(abs(case.torque_nm) for case in cases) / WINGS
    return LoadTest(wing_n, places, fore_tab_n(WINGS * wing_n, 0.0) / worst_n,
                    fore_tab_n((1.0 + other) * wing_n, (1.0 - other) * moment_nm) / worst_n,
                    0.5 * (spar.joint_y_m + wing.semi_span_m) * wing_n / moment_nm,
                    math.inf if torque_nm == 0.0 else wing_n * MID_CHORD_ARM * mean_chord / torque_nm)


def load_test_note(test: LoadTest, held_at: str) -> str:
    """`held_at`: the formers the pod is held at."""
    bag_kg = test.wing_n / G0 / len(test.places_m)
    places = [f"{y * MM_PER_M:.0f}" for y in test.places_m]
    count, off = len(places), 1.0 - UNSYMMETRICAL_WING_LOAD_FRACTION
    return (
        "The makers of comparable aircraft use two tubes; this wing has one tube and a pin, and the pod's side of it "
        "is unproven. Test it with sandbags before the first flight. They give the limit load, the most the wing "
        "should see in flight, without the safety factor: a pass shows no reserve. Hold the aircraft upside down by "
        f"its pod, resting on padding at {held_at}, on the pod's corners and not on a lid, so that it cannot roll or "
        "pitch and nothing presses on the wings. Lay every bag right over the spar, a quarter of the chord behind the "
        f"leading edge. Never lay one at mid-chord: that twists the wing {test.mid_chord_factor:.0f} times as hard as "
        f"its limit. (1) Both wings: {test.wing_n / G0:.1f} kg on each, {WINGS * test.wing_n / G0:.1f} kg in all, as "
        f"{count} bags of {bag_kg:.2f} kg on each wing, their middles {', '.join(places[:-1])} and {places[-1]} mm "
        "from the middle of the pod. Do not spread the weight evenly along the wing instead: that bends the joint in "
        f"the middle {test.even_spread_factor:.2f} times as hard as its limit. Put the bags on in pairs, one on each "
        "wing, the innermost pair first, and take them off the other way round. This loads the fore tabs of WM-R and "
        f"WM-L to only {test.even_tab_share * PERCENT:.0f} % of their limit, so it does not prove the case with one "
        f"wing loaded more. (2) One wing loaded more: from loading (1) take {off * PERCENT:.0f} % off every bag of one "
        f"wing, so that {(1.0 - off) * bag_kg:.2f} kg is left at each place. Then fill them up again and do the same "
        f"on the other wing. The fore tab under the full wing then has {test.one_sided_tab_share * PERCENT:.0f} % of "
        "its limit, and no part has more than its limit. Look at every glued joint of the wing box after each loading. "
        "Neither loading shows the wing's own twist, its download, a load along the pod or a hard landing")
