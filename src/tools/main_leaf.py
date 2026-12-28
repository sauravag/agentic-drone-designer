"""The main wheels' legs of a runway aircraft (SI): a leaf of unidirectional carbon strip a side, the leaf being the
spring (Task 13f, Fix 2; fix round 1).

Each leaf is straight: no bend (carbon will not take one). Its root is clamped in a slot at one end of a plywood
cross-beam that lies inside the belly from side to side, and it runs out and down from the pod's lower corner to its
wheel's axle, which a small block clamps on its tip, so no hole is drilled in the carbon. The beam carries the two legs'
moments through itself (MOUNT_BASIS), so nothing prys the belly. The leaf stands edge-on to the flight: its thickness
faces the stream, its width, strips of one stocked size glued side by side, runs along the flow.

**The landing** is 14 CFR 23 as written (CRITERION_BASIS): the sink speed of 23.473(d), wing lift of two-thirds the
weight through the impact (23.473(e)), half the mass on each leaf, all taken by the leaf. With it 23.479(b)'s drag,
0.25 of the peak; the side loads of 23.485; and the one-wheel landing of 23.483, which the mount must carry. The leaf is
brittle, so 1.5 times the limit stress must stay under its least strength with a knock-down (23.303, 23.305).

**The choice.** At a fixed gear the least drag is the thinnest edge, so among the stocked strips and their counts
side by side, the leaf of least drag whose give stays within the room and LINEAR_SHARE of its length, and whose mount
holds, is taken, then the lightest: the softest the mount takes."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, Optional

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS, PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.fabrication.wheel_loads_basis import LANDING_DRAG
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA, BIRCH_PLY_BENDING_PA
from src.units import G0

ULTIMATE: Final[float] = 1.5
LIFT_SHARE: Final[float] = 2.0 / 3.0
CRITERION_BASIS: Final[str] = (
    "14 CFR 23, 1-1-11 edition (historical), read 2026-12-26 at govinfo.gov: 23.473(d), the limit descent velocity, "
    "7 ft/s at least (LANDING_SINK_RATE_FLOOR_MS); 23.473(e), 'Wing lift not exceeding two-thirds of the weight of "
    "the airplane may be assumed to exist throughout the landing impact'; 23.303, 'a factor of safety of 1.5 must be "
    "used'; 23.305(a) limit loads 'without detrimental, permanent deformation', (b) ultimate loads 'without failure'. "
    "A brittle leaf has no yield: its stress at 1.5 x limit stays under its least strength")
LEAF_FLEX_MIN_PA: Final[float] = 1.83e9
LEAF_SHEAR_MIN_PA: Final[float] = 41.3e6
LEAF_E_PA: Final[float] = 1.94e7 * 6894.757
LEAF_KG_M3: Final[float] = 1500.0
LEAF_BASIS: Final[str] = (
    "Rock West Composites, 'Rod - Rectangle/Strip - Pultruded Unidirectional' (Toray T700S, 62 % fibre), pages "
    "R-REC-437-4 and R-REC-500-L96 read 2026-12-26: 'Minimum Properties': flexural strength 265 ksi (1.83 GPa), "
    "tensile 250 ksi, ultimate shear 6.0 ksi (41.3 MPa), density 1.5 g/cm3. Its modulus, EX 1.94e7 psi (134 GPa), is "
    "the page's lamination-theory figure, 'for reference only', not a minimum")
KNOCK_DOWN: Final[float] = 0.8
KNOCK_DOWN_BASIS: Final[str] = (
    "stand-in, 2026-12-26: the strip's least flexural strength is taken at 0.8 where it leaves its clamp, for the "
    "pressure of the clamp's edge on its faces and a glue line between strips; no hole is drilled in it. No source for "
    "the figure: searched 2026-12-26 (Important 4) for a clamped-bearing or environmental knock-down of unidirectional "
    "carbon (CMH-17 volumes, NIAR qualification reports, the supplier's notes); none read gives one")
LEAF_ALLOW_PA: Final[float] = LEAF_FLEX_MIN_PA * KNOCK_DOWN / ULTIMATE
STRIPS_IN: Final[tuple[tuple[float, float], ...]] = (
    (0.019, 0.118), (0.040, 0.166), (0.057, 0.177), (0.070, 0.437), (0.092, 0.220), (0.125, 0.325), (0.125, 0.500))
STRIPS_M: Final[tuple[tuple[float, float], ...]] = tuple((t * 0.0254, w * 0.0254) for t, w in STRIPS_IN)
MOST_STRIPS: Final[int] = 8
LEAF_STOCK_BASIS: Final[str] = (
    "Rock West Composites' pultruded unidirectional strips, thickness x width in inches, as their listing names them "
    "(R-REC-118, 166, 177, 437, 220, 325, 500; search of 2026-12-26), glued side by side for the width. Read and not "
    "used: Easy Composites' TDS 'Carbon Fibre Pultrusions' (v1.0, revised 20/09/2024) prints lengthways flexural "
    "strength 250 to 400 MPa and modulus 20 to 30 GPa for its tubes, rods and strips as one table, far under a "
    "unidirectional strip's, and gives no minimum; 7075-T6 (no design minimum read, and a bent root cracks); G10 (no "
    "modulus read)")
LINEAR_SHARE: Final[float] = 0.30
LINEAR_BASIS: Final[str] = (
    "stand-in, 2026-12-25: small-deflection beam theory, so the give is kept within 0.3 of the leaf's length. "
    "No source")
CLAMP_M: Final[float] = 0.060  # of the root held in the cross-beam's slot
MOST_BEAM_SHEETS: Final[int] = 12  # the cross-beam is the fewest of the kit's plate sheets glued up that hold
BEAM_MARGIN_M: Final[float] = 0.010  # of the beam past the leaf, either side along the flow
MOUNT_BASIS: Final[str] = (
    "design choice, 2026-12-26: the leaves are straight, no bend, clamped over CLAMP_M in slots at both ends of one "
    "plywood cross-beam inside the belly, its ends glued to the pod's sides. The beam carries both legs' moments "
    "through itself, so no bolt is pulled by prying; in a one-wheel landing (23.483) the moment of one leg goes into "
    "the sides as a couple across the beam. The clamp's pressure on the wood grows evenly from one end to the other "
    "under the moment (6 M / (b c^2)) on top of the push (P / (b c)). Its depth is the fewest plate sheets whose "
    "checks hold; its margin and the clamp's length are stand-ins")
BOLT_M: Final[float] = 0.005
BOLT_ROOT_M: Final[float] = 0.82 * BOLT_M
BOLT_PROOF_PA: Final[float] = 580e6
BOLT_BASIS: Final[str] = (
    "M5 bolts of property class 8.8: proof strength 580 MPa (M5 to M16), 'Mechanical Properties Per ISO 898-1', "
    "Fastenal, Rev 3-6-09, read 2026-12-25; one is each wheel's axle (DU-BRO's hub takes 5 mm, WHEEL_BASIS)")
AXLE_PAST_M: Final[float] = 0.002
HARDWARE_KG: Final[float] = 0.012
HARDWARE_BASIS: Final[str] = "stand-in: per leg, the axle bolt with its nuts and the clamp-on block at the tip"
WHEEL_REFERENCE: Final[tuple[float, float, float, float]] = (22.0, 0.102, 0.0292, 0.082)  # aircraft, across, wide, kg
WHEEL_EXPONENT: Final[float] = 0.5
WHEEL_BASIS: Final[str] = (
    "stand-in rule, 2026-12-25: a main wheel's diameter grows with the square root of the take-off mass, through the "
    "DU-BRO 400TL treaded wheel, 4.00 in (102 mm) across, 1.150 in (29.21 mm) wide, 82 g, axle 3/16 in (5 mm), "
    "'tested on aircraft weighing up to 50 pounds (22 kg)' (dubro.com, treaded-lightweight-wheels-4-8, the page as "
    "saved 2026-12-25); it gives about the kit's own 40 mm nose wheel at 3.5 kg. Its width is that wheel's share of "
    "its diameter, its mass that wheel's by its volume")
RANKING_PER_M: Final[float] = 1.0e6
RANKING_BASIS: Final[str] = (
    "stand-in: the leaves are ranked by their drag at 1e6 per metre of Reynolds number, about the loiter of the two "
    "aircraft at their ceiling; the drag sizing books is taken at the flight's own (`gear_drag`)")
EDGE_CD: Final[float] = 1.2
EDGE_BASIS: Final[str] = (
    "a bound, not a measurement: the leaf's edge is counted as a cylinder across the stream on its thickness, 1.2 "
    "(Wieselsberger, NACA TN 84). No figure was read for a flat strip with rounded edges at a Reynolds number on its "
    "thickness of about 1,000 to 5,000. NACA TN 3038 (Delany and Sorensen, November 1953, read 2026-12-25), table I, "
    "gives 0.4 on the thickness for a 2:1 rectangle with fully rounded corners at Re 1e5: out of range, not used. "
    "Searched again 2026-12-26 (Important 3): rounded-edge flat plates and streamline wires at low Reynolds number "
    "(NACA TN 480, Jacobs 1933, streamline wires; NACA Report 311, strut forms; Hoerner's Fluid-Dynamic Drag, not "
    "readable online; UIUC low-speed airfoil data for a thin lenticular section was not found at a chord Reynolds "
    "number of 2e4 to 4e4). None read covers a strip at a few thousand on its thickness: the bound stays")
BLASIUS: Final[float] = 1.328
FRICTION_BASIS: Final[str] = (
    "Blasius' laminar flat plate, Cf = 1.328 / sqrt(Re on the chord), on both faces, the leaf's width as its chord: "
    "the textbook formula, no copy of a textbook read for it here")
SIDE_VERTICAL: Final[float] = 1.33
SIDE_INBOARD: Final[float] = 0.5
LANDING: Final[str] = "a landing on the main wheels at the sink speed of 14 CFR 23.473"
SIDEWAYS: Final[str] = "the side loads of 14 CFR 23.485 (1.33 g, 0.5 W inboard at one wheel)"
ONE_WHEEL: Final[str] = "a landing on one main wheel (14 CFR 23.483)"
CLEARANCE_G: Final[float] = 1.5
CLEARANCE_G_BASIS: Final[str] = (
    "coordinator's ruling R6, 2026-12-26, after 14 CFR 23.925(a): with leaf-spring legs the clearances are checked "
    "with the leaves at the deflection of 1.5 g (a linear leaf: 1.5 times the standing sag), not at 1.0 g's sag")
MOUNT_NOT_CHECKED: Final[tuple[str, ...]] = (
    "how the pod's sides carry the cross-beam's push to the wing box",
    "the clamp-on axle block at each leaf's tip",
    "the leaves when they are used often, and a stone or a kerb on a leaf's edge")


@dataclass(frozen=True)
class MainLeaf:
    """One side's leaf: `strips` strips of size `strip` (an index into STRIPS_M) side by side, its length from the
    pod's corner to the axle, the lever across and the drop down, its give in the landing and standing, the landing's
    peak push and the worst of its strength ratios (1.5 times the limit over its allowable strength) with the case."""

    strip: int
    strips: int
    long_m: float
    lever_m: float
    drop_m: float
    give_m: float
    sag_m: float
    peak_n: float
    ratio: float
    case: str

    @property
    def clear_sag_m(self) -> float:
        """The leaves' deflection the clearances are checked at (CLEARANCE_G_BASIS)."""
        return CLEARANCE_G * self.sag_m

    @property
    def thick_m(self) -> float:
        return STRIPS_M[self.strip][0]

    @property
    def wide_m(self) -> float:
        return self.strips * STRIPS_M[self.strip][1]

    @property
    def mass_kg(self) -> float:
        return LEAF_KG_M3 * self.thick_m * self.wide_m * (self.long_m + CLAMP_M)


def wheel_m(mtow_kg: float) -> tuple[float, float]:
    """(across, wide) of a main wheel (WHEEL_BASIS)."""
    mass, across, wide, _ = WHEEL_REFERENCE
    scale = (mtow_kg / mass) ** WHEEL_EXPONENT
    return across * scale, wide * scale


def wheel_kg(mtow_kg: float) -> float:
    _, across, wide, kg = WHEEL_REFERENCE
    a, w = wheel_m(mtow_kg)
    return kg * (a / across) ** 2 * (w / wide)


def _beam_wide_m(leaf: MainLeaf) -> float:
    return leaf.wide_m + 2.0 * BEAM_MARGIN_M


def beam_high_m(leaf: MainLeaf, mtow_kg: float, pod_width_m: float) -> float:
    """The cross-beam's depth: the fewest plate sheets glued up under which its own checks hold with the factor (the
    most there may be where none do)."""
    sheet = DEFAULT_FABRICATION.sheet_for("plate").thickness_m
    for sheets in range(1, MOST_BEAM_SHEETS + 1):
        high = sheets * sheet
        if max(r for _, r, _, _ in _beam_rows(leaf, mtow_kg, pod_width_m, high)) * ULTIMATE <= 1.0:
            return high
    return MOST_BEAM_SHEETS * sheet


def mains_kg(leaf: MainLeaf, mtow_kg: float, pod_width_m: float) -> float:
    """Both sides' leaves, wheels and hardware, and the cross-beam between them."""
    sheet = DEFAULT_FABRICATION.sheet_for("plate")
    beam = sheet.density_kg_m3 * pod_width_m * _beam_wide_m(leaf) * beam_high_m(leaf, mtow_kg, pod_width_m)
    return 2.0 * (leaf.mass_kg + wheel_kg(mtow_kg) + HARDWARE_KG) + beam


def _compliance(thick_m: float, wide_m: float, long_m: float, cosine: float) -> float:
    """The wheel's give per newton up: a cantilever of one width, bent about its thin side, the push up at `cosine`
    across its length."""
    return 4.0 * cosine**2 * long_m**3 / (LEAF_E_PA * wide_m * thick_m**3)


def _landing(thick_m: float, wide_m: float, long_m: float, cosine: float, mtow_kg: float) -> tuple[float, float]:
    """(give, peak push) of one leaf: half the mass at the sink speed, half the weight less the lift through the
    give: k x^2 / 2 = m v^2 / 4 + W (1 - LIFT_SHARE) x / 2."""
    rate = 1.0 / _compliance(thick_m, wide_m, long_m, cosine)
    pushed, energy = 0.5 * mtow_kg * G0 * (1.0 - LIFT_SHARE), 0.25 * mtow_kg * LANDING_SINK_RATE_FLOOR_MS**2
    give = (pushed + math.sqrt(pushed**2 + 2.0 * rate * energy)) / rate
    return give, rate * give


def _side(mtow_kg: float) -> tuple[float, float]:
    """(up, inboard) at the worse wheel in 23.485."""
    weight = mtow_kg * G0
    return 0.5 * SIDE_VERTICAL * weight, SIDE_INBOARD * weight


def _ratios(thick_m: float, wide_m: float, long_m: float, lever_m: float, drop_m: float,
            mtow_kg: float) -> tuple[float, str, float, float]:
    """(worst of 1.5 x limit stress over the allowable, its case, give, peak) of one leaf."""
    cosine = lever_m / long_m
    give, peak = _landing(thick_m, wide_m, long_m, cosine, mtow_kg)
    up, inboard = _side(mtow_kg)
    under = drop_m + 0.5 * wheel_m(mtow_kg)[0]
    landing = (6.0 * peak * lever_m / (wide_m * thick_m**2)
               + 6.0 * LANDING_DRAG * peak * long_m / (thick_m * wide_m**2)) / LEAF_ALLOW_PA
    sideways = 6.0 * (up * lever_m + inboard * under) / (wide_m * thick_m**2) / LEAF_ALLOW_PA
    sheared = 1.5 * max(peak, up) / (wide_m * thick_m) * ULTIMATE / LEAF_SHEAR_MIN_PA
    cases = {LANDING: max(landing, sheared), SIDEWAYS: sideways}
    case = max(cases, key=cases.__getitem__)
    return cases[case], case, give, peak


def leaf_drag_m2(leaf: MainLeaf, per_m: float) -> tuple[float, float]:
    """(edge, friction) drag areas of one leaf in a stream of `per_m` Reynolds number per metre (EDGE_BASIS,
    FRICTION_BASIS)."""
    friction = 2.0 * BLASIUS / math.sqrt(per_m * leaf.wide_m) * leaf.wide_m * leaf.long_m
    return EDGE_CD * leaf.thick_m * leaf.long_m, friction


def _leaf(strip: int, strips: int, lever_m: float, drop_m: float, mtow_kg: float, static_n: float) -> MainLeaf:
    thick, wide = STRIPS_M[strip][0], strips * STRIPS_M[strip][1]
    long_m = math.hypot(lever_m, drop_m)
    ratio, case, give, peak = _ratios(thick, wide, long_m, lever_m, drop_m, mtow_kg)
    sag = static_n * _compliance(thick, wide, long_m, lever_m / long_m)
    return MainLeaf(strip, strips, long_m, lever_m, drop_m, give, sag, peak, ratio, case)


def is_within_room(leaf: MainLeaf, most_give_m: float) -> bool:
    return leaf.give_m <= min(most_give_m, LINEAR_SHARE * leaf.long_m) + 1e-12


@lru_cache(maxsize=4096)
def main_leaf(lever_m: float, drop_m: float, mtow_kg: float, static_n: float, most_give_m: float,
              pod_width_m: float = 0.0) -> Optional[MainLeaf]:
    """The leaf of least drag, then mass, that holds, whose give stays within `most_give_m` and LINEAR_SHARE of its
    length and, given the pod's width, whose mount holds. Where none fits, the one of least give that holds, whose give
    then says what fails; None where no stocked leaf holds."""
    holding = [leaf for strip in range(len(STRIPS_M)) for n in range(1, MOST_STRIPS + 1)
               if (leaf := _leaf(strip, n, lever_m, drop_m, mtow_kg, static_n)).ratio <= 1.0]
    if not holding:
        return None
    mounted = [leaf for leaf in holding if pod_width_m <= 0.0 or _mount_holds(leaf, mtow_kg, pod_width_m)]
    fits = [leaf for leaf in mounted if is_within_room(leaf, most_give_m)]
    if fits:
        return min(fits, key=lambda leaf: (round(sum(leaf_drag_m2(leaf, RANKING_PER_M)), 9), leaf.mass_kg))
    return min(mounted or holding, key=lambda leaf: leaf.give_m)


def _mount_holds(leaf: MainLeaf, mtow_kg: float, pod_width_m: float) -> bool:
    """Whether `mount_rows` all hold with the factor, checked at the deepest cross-beam only (Task 13n, exact): the
    bending and glue rows fall as the beam deepens and the clamp and axle rows do not depend on it, so they all hold at
    the depth `beam_high_m` finds exactly when they all hold at MOST_BEAM_SHEETS (where none does, `beam_high_m`
    returns that depth itself). tests/test_closure_speed.py keeps the old rule as the reference."""
    deepest = MOST_BEAM_SHEETS * DEFAULT_FABRICATION.sheet_for("plate").thickness_m
    return max(r for _, r, _, _ in _beam_rows(leaf, mtow_kg, pod_width_m, deepest)) * ULTIMATE <= 1.0


def mount_rows(leaf: MainLeaf, mtow_kg: float, static_n: float,
               pod_width_m: float) -> list[tuple[str, float, str, float]]:
    """What holds the leaves to the pod, without the factor: (what, stress over its limit, case, push). MOUNT_BASIS."""
    del static_n  # the side loads are 23.485's own
    return _beam_rows(leaf, mtow_kg, pod_width_m, beam_high_m(leaf, mtow_kg, pod_width_m))


def _beam_rows(leaf: MainLeaf, mtow_kg: float, pod_width_m: float,
               high_m: float) -> list[tuple[str, float, str, float]]:
    up, inboard = _side(mtow_kg)
    across, wide = wheel_m(mtow_kg)
    under = leaf.drop_m + 0.5 * across
    glue = min(DEFAULT_FABRICATION.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    beam_wide = _beam_wide_m(leaf)
    pushes = ((LANDING, leaf.peak_n, leaf.peak_n * leaf.lever_m),
              (SIDEWAYS, up, up * leaf.lever_m + inboard * under),
              (ONE_WHEEL, leaf.peak_n, leaf.peak_n * leaf.lever_m))
    rows = []
    for case, push, moment in pushes:
        clamp = 6.0 * moment / (leaf.wide_m * CLAMP_M**2) + push / (leaf.wide_m * CLAMP_M)
        rows += [("the main legs pressed in their clamps", clamp / BIRCH_FLAT_CRUSH_PA, case, push),
                 ("the main legs' cross-beam bent",
                  6.0 * moment / (beam_wide * high_m**2) / BIRCH_PLY_BENDING_PA, case, push)]
        ends = push + (moment / pod_width_m if case == ONE_WHEEL else 0.0)  # the one leg's moment as a couple
        rows += [("glue of the main legs' cross-beam to the pod's sides",
                  ends / (high_m * beam_wide) / glue, case, push)]
    axle_m = 0.5 * wide + AXLE_PAST_M
    return rows + [("the main wheels' axle bolts bent",
                    32.0 * leaf.peak_n * axle_m / (math.pi * BOLT_ROOT_M**3) / BOLT_PROOF_PA, LANDING, leaf.peak_n)]
