"""The sandbag test of a flat-sided kit's wing joint, for its build sheet (SI).

**Where the bags go.** The wing's lift is spread elliptically along the half-span b, as the kit's own spar moments are
(`tubes`). The bags put it on at LOAD_PLACES places a wing, each the middle of its own share of the lift. The bending
moment under them is nowhere above the lift's: at the pod's middle and at every border between two shares it is the same,
and in between, where the lift's moment curves and the bags' runs straight, it is less. The wing's own weight hangs the
same way, so the bags are lighter by what it bends the joint.

**Every state counts,** not only the full load. One bag far out on one wing pushes much harder on its side plate than the
same bag on both wings, because the plates are only a pod's width apart. `states` lists every state one person passes
through, a bag at a time, on and off, in both loadings; `load_test` takes the fewest bags a place with which none
- pushes a side plate harder than the design's own unsymmetrical case (`wing_joint_loads`), without its torque, or
- rolls the pod by more than its stand holds, with STAND_FACTOR to spare.
Loading 1 is the full load on both wings; loading 2 has one bag less at every place of one wing.

**The stand** (`Stand`). Where a whole former clear of every hatch stands ahead of the wing and another behind it, the
pod lies in two boards cut to its outline. Where the wing's root covers them, there is no room for such boards. The pod
then rests with its flat top on a block from the fore former, which is always whole, to the back face of the next one. A
lid may start right there and stands proud of the top, so the block goes no further. Where that next former is cut open,
or lies under a lid that stays on, the build sheet says that the kit has no load test (`NoBlock`). Only weight keeps the
pod from rolling off the block: ballast on the belly helps, and loading 2 stays smaller. The post under the block passes
between the wings, so it is narrow and stands on a wide base (`Stand.base_m`).
"""

import math
import re
from dataclasses import dataclass
from typing import Final, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication.boom_mounts import CONE_MOUNT, FULL_MOUNT
from src.tools.fabrication.formers import Mount
from src.tools.fabrication.hatch import Hatch
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.side_plate_tabs import TabGeometry
from src.tools.fabrication.tubes import BISECTION_ITERATIONS, FIT_EPS_M, KitUnavailable, PlateLoads, SparPlan
from src.tools.fabrication.wing_joint_loads import WINGS, JointCase
from src.tools.fabrication.wing_stiffness import TIP_DEFLECTION_FRACTION
from src.units import G0, MM_PER_M, PERCENT

STAND_TITLE: Final[str] = "Load test, the stand"
NO_TEST_TITLE: Final[str] = "Load test: none on this sheet"
NO_TEST_WARNING: Final[str] = (  # a condition on flying, not on building (ruling, Task 13i review minor 5)
    "Note: this sheet has no sandbag test of the wing's joint. The kit can be built; test the joint another way "
    "before its first flight")
LOAD_PLACES: Final[int] = 3
BAGS_A_PLACE: Final[tuple[int, ...]] = (4, 8, 12, 16, 20, 24)
MID_CHORD_ARM: Final[float] = 0.25  # of the chord, from the spar to the middle
WHOLE_UPPER: Final[re.Pattern[str]] = re.compile(r"^F-\d+U$")
STAND_BASIS: Final[str] = (
    "stand-ins, 2026-12-23: the boards' and the base's sizes, the ballast, 5 mm between a board and the wing, and the "
    "factor of 1.5 against rolling, which is the kit's own safety factor. 2026-12-24: a post's base also takes a push "
    "of 40 N on the side of the pod, as from an elbow, by the weight on it alone; no source was looked up for it")
STAND_FACTOR: Final[float] = 1.5
COMES_OFF: Final[tuple[str, ...]] = ("gps", "gps_mast")  # what the sheet has taken off the pod's top for the test
BOARD_M: Final[float] = 0.018
BASE_WIDTH_M: Final[float] = 0.6  # holds the first bag, on the inner mark, by that bag's own weight
BESIDE_WING_M: Final[float] = 0.005
NO_FORMER: Final[str] = "the load test has no whole former to rest the pod on"
BASE_STEP_M: Final[float] = 0.05
PUSH_N: Final[float] = 40.0  # STAND_BASIS
BALLAST_KG: Final[float] = 15.0
HANGS_FREE_M: Final[float] = 0.1
HEIGHT_STEP_M: Final[float] = 0.05
BAG_STEP_KG: Final[float] = 0.01  # bags and places are rounded down to what a reader can weigh and mark
PLACE_STEP_M: Final[float] = 0.001
Bags = tuple[int, ...]  # at each place of one wing, inner first
State = tuple[Bags, Bags]  # on the wing loaded first, on the other


# ----------------------------------------------------------------------------------------------- the bags ---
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


def _down_to(value: float, step: float) -> float:
    return math.floor(value / step + FIT_EPS_M) * step


def bag_places(semi_span_m: float) -> tuple[float, ...]:
    """Where the bags go on one wing, from the pod's middle: the middle of each equal share of the lift, in whole mm."""
    borders = [0.0, *(_border(k / LOAD_PLACES) for k in range(1, LOAD_PLACES)), 1.0]

    def moment(x: float) -> float:  # of the lift outside x, about the middle, over the whole lift and the half-span
        return 4.0 / (3.0 * math.pi) * (1.0 - x**2) ** 1.5
    return tuple(_down_to(LOAD_PLACES * (moment(a) - moment(b)) * semi_span_m, PLACE_STEP_M)
                 for a, b in zip(borders, borders[1:]))


def _with(bags: Bags, place: int, change: int) -> Bags:
    return tuple(n + (change if k == place else 0) for k, n in enumerate(bags))


def states(a_place: int) -> tuple[State, ...]:
    """Every state in the order of the note: loading 1 a bag at a time, one wing then the other, from the inner place
    out; loading 2, a bag off every place of the other wing, from the inner place out. The way back passes through the
    same ones, and the other wing's turn mirrors them."""
    first = second = (0,) * LOAD_PLACES
    found: list[State] = [(first, second)]
    for place in range(LOAD_PLACES):
        for _ in range(a_place):
            first = _with(first, place, 1)
            found.append((first, second))
            second = _with(second, place, 1)
            found.append((first, second))
    for place in range(LOAD_PLACES):
        second = _with(second, place, -1)
        found.append((first, second))
    return tuple(found)


# ---------------------------------------------------------------------------------------------- the stand ---
class NoBlock(KitUnavailable):
    """No two whole formers next to each other carry a block, so the kit has no load test."""


@dataclass(frozen=True)
class Block:
    """The flat block under the pod's top: from the front of the former `fore` to the back face of `last`."""

    fore: str
    last: str
    from_nose_m: tuple[float, float]  # the front of `fore` and the back face of `last`
    width_m: float
    lid_behind: Optional[str]  # the first lid behind it that stays on


@dataclass(frozen=True)
class Stand:
    """What holds the pod, upside down. `block`: None when it lies in two boards cut to its outline."""

    fore: str
    aft: str
    lids_off: tuple[str, ...]
    lids_on: tuple[str, ...]
    block: Optional[Block]
    clear_m: float  # how much has to be free under the pod
    tips_bend_m: float
    aircraft_kg: float
    pod_middle_m: float  # from the pod's top to its middle, where a push on its side acts
    aft_x_m: float  # the front of the former `aft`, from the nose
    fore_x_m: float  # and of the former `fore`
    former_t_m: float

    @property
    def ballast_kg(self) -> float:
        return 0.0 if self.block is None else BALLAST_KG

    @property
    def base_m(self) -> float:
        """How wide the base is. Under a post, the weight W on it has to hold the bags' roll and PUSH_N on the side of
        the pod, at its middle, h up, with STAND_FACTOR. The block, b wide, is known to hold the roll that way (`holds_nm`),
        so b + 2 STAND_FACTOR PUSH_N h / W is enough. W is least with the ballast alone."""
        if self.block is None:
            return BASE_WIDTH_M
        up_m = self.clear_m + self.pod_middle_m
        needed: float = self.block.width_m + 2.0 * STAND_FACTOR * PUSH_N * up_m / (self.ballast_kg * G0)
        return max(BASE_WIDTH_M, math.ceil(needed / BASE_STEP_M - FIT_EPS_M) * BASE_STEP_M)

    def holds_nm(self, bags_kg: float) -> float:
        """The roll it may get: its lever is half the block, or half the boards' base."""
        lever = 0.5 * (self.base_m if self.block is None else self.block.width_m)
        return (bags_kg + self.ballast_kg) * G0 * lever / STAND_FACTOR


def _hangs_m(spar: SparPlan, layout: AircraftLayout, wing_n: float, weight_n: float) -> tuple[float, float]:
    """(what hangs lowest under the pod's top, how far the wing tips bend), upside down under the full load."""
    wing, top = layout.wing, 0.5 * layout.pod.height_m
    at_1g = (TIP_DEFLECTION_FRACTION * wing.semi_span_m if spar.stiffness is None else spar.stiffness.tip_deflection_m)
    bend = at_1g * WINGS * wing_n / weight_n
    tails = [t.planform.z_root_m + t.planform.semi_span_m * math.sin(math.radians(t.dihedral_deg)) - top
             for t in layout.tail_surfaces]
    return max(wing.z_at(wing.semi_span_m) - top + bend, *tails), bend


def _block(at: Mapping[str, float], hatches: Sequence[Hatch], off: Sequence[str], fore: str, mount: Mount,
           layout: AircraftLayout, former_t_m: float) -> Block:
    """From the fore former to the next one, `at`: where each whole former stands. `NoBlock` where a hatch's opening, or
    a lid that stays on, is over it."""
    last = next((n for n, x in at.items() if x > at[fore]), None)
    end = math.inf if last is None else at[last] + former_t_m
    behind = [h for h in hatches if h.lid_m[0] >= end - FIT_EPS_M]
    if last is None or any(h.x0_m < end and h.x1_m > at[fore] or h.label not in off and h not in behind
                           for h in hatches if h.lid_m[1] > at[fore]):
        raise NoBlock(f"{NO_FORMER} next to {fore}: the one behind it is cut open or lies under a lid")
    section = layout.pod.section_at(mount.x_min_m)
    width = _down_to(2.0 * (section.half_width_m - section.corner_radius_m), PLACE_STEP_M)
    return Block(fore, last, (at[fore], end), width,
                 min(behind, key=lambda h: h.lid_m[0]).label if behind else None)


def _named(label: str) -> str:
    """What the note calls it: the boom's mount in the full section stands in the last former's place."""
    return f"bulkhead {label}" if label in (FULL_MOUNT, CONE_MOUNT) else f"former {label}"


def stand(parts: Sequence[KitPart], hatches: Sequence[Hatch], spar: SparPlan, layout: AircraftLayout, mount: Mount,
          wing_n: float, weight_n: float, settings: FabricationSettings,
          components: Sequence[PlacedComponent] = ()) -> Stand:
    """Boards at the nearest whole formers, clear of every lid and of the wing's root, ahead of the wing box and behind
    it; without such a pair a block from the fore former to the next one (`_block`). The aircraft lies upside down in
    them, so what stands on its top comes off first when it can (COMES_OFF), and a board keeps clear of the rest."""
    t, wing = settings.sheet_for("former").thickness_m, layout.wing
    at = {p.label[:-1]: p.location.position.X for p in sorted(parts, key=lambda p: p.location.position.X)
          if WHOLE_UPPER.match(p.label)}
    # The boom's mounts: the last former of the full section, and the only one in the tail cone.
    mounts = {p.label: p.location.position.X for p in parts if p.label in (FULL_MOUNT, CONE_MOUNT)}
    at.update({label: x for label, x in mounts.items() if label == FULL_MOUNT})

    half_m = 0.5 * layout.pod.height_m
    on_top = [c for c in components if not c.is_internal and c.center_m[2] + 0.5 * c.size_m[2] > half_m + FIT_EPS_M
              and c.name not in COMES_OFF and c.x_max > 0.0 and abs(c.center_m[1]) - 0.5 * c.size_m[1] < half_m]

    def is_clear(x: float) -> bool:
        middle, half = x + 0.5 * t, 0.5 * BOARD_M
        if any(c.x_min < middle + half and c.x_max > middle - half for c in on_top):
            return False
        return all(x + t <= h.lid_m[0] + FIT_EPS_M or x >= h.lid_m[1] - FIT_EPS_M for h in hatches)
    reach = 0.5 * (BOARD_M - t) + BESIDE_WING_M
    ahead = [n for n, x in at.items() if x < mount.x_min_m - FIT_EPS_M and is_clear(x)
             and x + t + reach <= wing.x_le_root_m]
    behind = [n for n, x in at.items() if x > mount.x_max_m - FIT_EPS_M and is_clear(x)]
    boards = [n for n in behind if at[n] - reach >= wing.x_le_root_m + wing.root_chord_m]
    hangs, bend = _hangs_m(spar, layout, wing_n, weight_n)
    clear = math.ceil((hangs + HANGS_FREE_M) / HEIGHT_STEP_M) * HEIGHT_STEP_M
    lids = tuple(h.label for h in hatches)
    if ahead and boards:
        return Stand(_named(ahead[-1]), _named(boards[0]), (), lids, None, clear, bend, weight_n / G0,
                     0.5 * layout.pod.height_m, at[boards[0]], at[ahead[-1]], t)
    fore = next((n for n, x in at.items() if abs(x + t - mount.body_x_m[0]) <= FIT_EPS_M), None)
    last = behind[0] if behind else CONE_MOUNT if CONE_MOUNT in mounts else None
    if fore is None or last is None:
        raise KitUnavailable(NO_FORMER)
    off = tuple(h.label for h in hatches if h.lid_m[0] < mount.body_x_m[0] and h.lid_m[1] > mount.x_min_m)
    return Stand(f"former {fore}", _named(last), off, tuple(label for label in lids if label not in off),
                 _block(at, hatches, off, fore, mount, layout, t), clear, bend, weight_n / G0,
                 0.5 * layout.pod.height_m, {**mounts, **at}[last], at[fore], t)


# ----------------------------------------------------------------------------------------------- the test ---
@dataclass(frozen=True)
class LoadTest:
    stand: Stand
    places_m: tuple[float, ...]
    bag_kg: float
    a_place: int
    own_kg: float  # one wing's own weight
    even_share: float  # the fore tab's load over its greatest in the design's cases: both wings full
    most_share: float  # in the hardest state, loading 2
    wrong_share: float  # with every outer bag of one wing on before the other's
    even_spread_factor: float  # what the same weight spread evenly along the wing does to the centre moment
    mid_chord_factor: float  # the torque of bags at mid-chord over the design's root torque


@dataclass(frozen=True)
class _Joint:
    """What a state does to the wing box."""

    geometry: TabGeometry
    places_m: tuple[float, ...]
    bag_n: float
    own_n: float

    def side_n(self, state: State) -> float:
        """What the harder pushed side plate gets."""
        total = sum(map(sum, state)) * self.bag_n + WINGS * self.own_n
        return total / WINGS + self.roll_nm(state) / self.geometry.plate_span_m

    def roll_nm(self, state: State) -> float:
        return abs(sum((a - b) * y for a, b, y in zip(*state, self.places_m))) * self.bag_n


def _own_moment_nm(own_n: float, layout: AircraftLayout) -> float:
    """One wing's own weight about the pod's middle, spread as its area is."""
    root, tip = layout.wing.root_chord_m, layout.wing.chord_at(layout.wing.semi_span_m)
    return own_n * layout.wing.semi_span_m / 3.0 * (root + 2.0 * tip) / (root + tip)


def load_test(loads: PlateLoads, spar: SparPlan, layout: AircraftLayout, geometry: TabGeometry,
              cases: Sequence[JointCase], held: Stand, wings_kg: float) -> LoadTest:
    """`wings_kg`: both wings' own weight."""
    wing, own_n, places = layout.wing, wings_kg * G0 / WINGS, bag_places(layout.wing.semi_span_m)
    mean = sum(places) / len(places)
    wing_n = min((spar.centre_moment_nm - _own_moment_nm(own_n, layout)) / mean, loads.shear_n - own_n)

    def side_of(case: JointCase) -> float:
        return abs(case.lift_n) / WINGS + abs(case.roll_nm) / geometry.plate_span_m
    lever = geometry.gap_m - geometry.socket_m
    worst_side = max(map(side_of, cases))
    worst_tab = max(side_of(c) * lever + abs(c.torque_nm) / WINGS for c in cases)

    def built(a_place: int) -> tuple[_Joint, tuple[State, ...]]:
        bag_kg = _down_to(wing_n / G0 / (LOAD_PLACES * a_place), BAG_STEP_KG)
        return _Joint(geometry, places, bag_kg * G0, own_n), states(a_place)

    def is_safe(a_place: int) -> bool:
        joint, passed = built(a_place)
        return all(joint.side_n(s) <= worst_side
                   and joint.roll_nm(s) <= held.holds_nm(sum(map(sum, s)) * joint.bag_n / G0) + FIT_EPS_M
                   for s in passed)
    a_place = next((n for n in BAGS_A_PLACE if is_safe(n)), None)
    if a_place is None:
        raise KitUnavailable("no way was found to load the wings with sandbags without tipping the pod")
    joint, passed = built(a_place)
    full, none_out = (a_place,) * LOAD_PLACES, (*(a_place,) * (LOAD_PLACES - 1), 0)

    def share(state: State) -> float:
        return joint.side_n(state) * lever / worst_tab
    root, tip = wing.root_chord_m, wing.chord_at(wing.semi_span_m)
    mean_chord = 2.0 / 3.0 * (root + tip - root * tip / (root + tip))
    torque_nm = max(abs(case.torque_nm) for case in cases) / WINGS
    return LoadTest(held, places, joint.bag_n / G0, a_place, own_n / G0, share((full, full)), max(map(share, passed)),
                    share((full, none_out)), 0.5 * (spar.joint_y_m + wing.semi_span_m) / mean,
                    math.inf if torque_nm == 0.0 else loads.shear_n * MID_CHORD_ARM * mean_chord / torque_nm)


# ---------------------------------------------------------------------------------------- the build sheet ---
def _and(words: Sequence[str]) -> str:
    return " and ".join(filter(None, (", ".join(words[:-1]), words[-1])))


def _boards_text(held: Stand, high: str) -> str:
    fore_mm, aft_mm = ((x + 0.5 * held.former_t_m) * MM_PER_M for x in (held.fore_x_m, held.aft_x_m))
    return (f"Stand it in two upright boards, {BOARD_M * MM_PER_M:.0f} mm thick, one at the {held.fore} and "
            f"one at the {held.aft}: both are whole, and clear of the hatch and of the wings. The cover hides them, "
            "so measure from the tip of the nose along the pod and mark the middle of each former on the cover: "
            f"{fore_mm:.0f} and {aft_mm:.0f} mm. The middle of each board goes on its mark. Cut each "
            "board to the pod's outline there, as deep as half the pod, and line the cut with 3 mm of rubber, so "
            "that the pod cannot turn in it. Strap the pod into both. Screw the boards to one base at least "
            f"{held.base_m * MM_PER_M:.0f} mm wide across the pod and clamp that down. The pod has to lie at "
            f"least {high} mm above the base")


def _block_text(held: Stand, block: Block, high: str, bags_kg: float) -> str:
    formers = f"the formers {block.fore} and {block.last}"
    proud = ("" if block.lid_behind is None else
             f" Neither block nor rubber may go further: {block.lid_behind} stands proud of the top right behind it, "
             "with bolt heads on it.")
    return (f"Rest the flat top on a hardwood block {block.width_m * MM_PER_M:.0f} mm wide, lined with 3 mm of rubber. "
            f"It starts under the front of the former {block.fore} and ends flush with the back face of the former "
            f"{block.last}: these two are whole. The cover hides them, so measure from the tip of the nose along the "
            f"pod and mark both lines on the cover: {block.from_nose_m[0] * MM_PER_M:.0f} and "
            f"{block.from_nose_m[1] * MM_PER_M:.0f} mm.{proud} Put nothing under a hatch. Pack the {held.aft}, "
            f"{held.aft_x_m * MM_PER_M:.0f} mm from the nose, up so that the pod lies level. Clamp the block on a post "
            "no wider than the pod, its top at least "
            f"{high} mm above the base. Only the post is narrow, because the wings hang down beside it: stand it on a "
            f"base at least {held.base_m * MM_PER_M:.0f} mm square and long enough for the packing too, brace the post "
            "to it lengthways and, below the wings, sideways, and clamp the base down. The base has to carry about "
            f"{bags_kg + held.ballast_kg + held.aircraft_kg:.0f} kg in all; this wide, it does not tip when the bags "
            f"are uneven and somebody pushes the pod with {PUSH_N:.0f} N. Lay a board on the belly across {formers}, "
            "so that it rests on them and not on the 1.5 mm balsa between them. "
            f"Put {held.ballast_kg:.0f} kg of ballast on it and strap ballast, board and pod to the stand before the "
            "first bag. Leave them there until the last bag is off: their weight keeps the pod from rolling off the "
            "block, so do not count on the strap for that. Tie the nose and the tail boom loosely to the stand, so "
            "that it cannot fall")


def _stand_note(test: LoadTest, blocks: Sequence[str]) -> str:
    held = test.stand
    lids = "".join((f", take off {_and(held.lids_off)}" if held.lids_off else "",
                    f", bolt {_and(held.lids_on)} on" if held.lids_on else ""))
    high, tips = (f"{value * MM_PER_M:.0f}" for value in (held.clear_m, held.tips_bend_m))
    bags_kg = WINGS * LOAD_PLACES * test.a_place * test.bag_kg
    hold = _boards_text(held, high) if held.block is None else _block_text(held, held.block, high, bags_kg)
    first = ("" if not blocks else f" Do this test before {_and(blocks)} are glued on: the straps and the ballast have "
             "to bear on the pod itself.")
    return (f"{STAND_TITLE}. The makers of comparable aircraft use two tubes; this wing has one tube and a pin, "
            f"and the pod's side of it is unproven. Test it with sandbags before the first flight.{first} They give the "
            "limit load, the most the wing should see in flight, without the safety factor: a pass shows no reserve. "
            f"Take the battery out{lids}, take the GPS off the pod's top with its mast, and turn the aircraft upside "
            f"down. {hold}. "
            f"That height is for the tail, and for the wing tips: they bend down by about {tips} mm under the full "
            "load")


def _both_note(test: LoadTest) -> str:
    places = [f"{y * MM_PER_M:.0f}" for y in test.places_m]
    bags = test.a_place * len(places)
    return (f"Load test, loading 1: both wings. Fill {WINGS * bags} bags with {test.bag_kg:.2f} kg each. Mark "
            f"{len(places)} places on each wing, {_and(places)} mm from the middle of the pod, right over the spar, a "
            "quarter of the chord behind the leading edge. Never lay a bag at mid-chord: that twists the wing "
            f"{test.mid_chord_factor:.0f} times as hard as its limit. {test.a_place} bags go on each mark: "
            f"{bags * test.bag_kg:.1f} kg on each wing, {WINGS * bags * test.bag_kg:.1f} kg in all, which with the "
            f"wings' own weight ({test.own_kg:.2f} kg each) is the limit load. Do not spread the weight evenly along "
            f"the wing instead: that bends the joint in the middle {test.even_spread_factor:.2f} times as hard as its "
            "limit. Lay one bag at a time and tie it on: one on the right wing, then one on the left at the same "
            "mark, until both inner marks are full, then the middle marks, then the outer ones. In this loading "
            f"never let one wing have more than one bag more than the other: all {test.a_place} outer bags on one wing "
            f"first would load its fore tab to {test.wrong_share:.1f} times the limit. Take them off in exactly the "
            f"reverse order. The full load puts only {test.even_share * PERCENT:.0f} % of their limit on the fore tabs "
            "of WM-R and WM-L, so it does not prove the case with one wing loaded more")


def _one_sided_note(test: LoadTest) -> str:
    share = f"{test.most_share * PERCENT:.0f} %"
    shown = ("" if test.stand.block is None else
             " The block holds no greater difference between the wings, so on this pod the fore tab is not shown to "
             "its limit, and the balsa cover beside the former is not loaded, because the block stands right under it.")
    return ("Load test, loading 2: one wing loaded more. From the full loading 1 take one bag off each mark of the "
            f"left wing, the inner one first. The right fore tab then has {share} of its limit. That is the most in "
            "any step of this test, and no part of the wing box gets more than its limit. Put the three bags back, "
            f"the outer one first, and do the same on the right wing.{shown} Look at every glued joint of the wing box "
            "after each loading. Neither loading shows the wing's own twist, its download, a load along the pod or a "
            "hard landing")


def no_load_test_note(reason: NoBlock) -> str:
    return (f"{NO_TEST_TITLE}. This wing has one tube and a pin where the makers of comparable aircraft use two tubes, "
            f"and the pod's side of it is unproven. This sheet has no sandbag test for this kit, because {reason}. Do "
            "not rest the pod on a former that a hatch cuts open. The kit can be built; test the joint another way "
            "before its first flight")


def load_test_notes(test: LoadTest, blocks: Sequence[str] = ()) -> tuple[str, str, str]:
    """The stand, the loading of both wings, and the loading with one wing loaded more. `blocks`: the foam blocks,
    which go on the pod after the test."""
    return _stand_note(test, blocks), _both_note(test), _one_sided_note(test)
