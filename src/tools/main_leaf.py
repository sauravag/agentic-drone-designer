"""The main wheels' legs of a runway aircraft (SI): one leaf of 7075-T6 sheet a side, the leaf being the spring
(Task 13f, Fix 2; the user, 2026-12-25: "Build all leg fixes").

A leaf runs from the pod's lower corner out and down to its wheel's axle. Its root lies flat under the belly, bolted
there through a plywood plate inside it. It stands edge-on to the flight: its thickness faces the stream, its width
runs along the flow, and it is narrowed from root to tip. Under the wheel's push up it bends about its thin side, as a
leaf spring does, and takes the landing in that give.

**The landing** is the nose leg's (`fabrication.nose_loads`): the sink speed of 14 CFR 23.473
(LANDING_SINK_RATE_FLOOR_MS). Half the aircraft's mass falls on each leaf, and half its weight pushes through the give.
No lift is taken, as for the nose leg, and nothing is taken off for the pitch the aircraft turns through. The leaf must
take the peak with the project's factor on its stress and stay elastic (LEAF_BASIS: no permanent set). It also takes
the nose wheel's two cases of 14 CFR 23.499, 2.25 times its static load with 0.8 of it aft or 0.7 of it across
(`wheel_loads_basis.NOSE_WHEEL_BASIS`, a stand-in for a main wheel), and the drag of 23.479(b), 0.25 of the landing's
peak (LANDING_DRAG_BASIS).

**The choice.** For every stock thickness (LEAF_THICK_M) the narrowest root that holds is found, no narrower than its
bolts need. Among those whose give stays within the room the caller gives and within LINEAR_SHARE of its length, the
one of least drag is taken (RANKING_BASIS), then the lightest."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Final, Optional

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.fabrication.wheel_loads_basis import LANDING_DRAG, NOSE_WHEEL_AFT, NOSE_WHEEL_SIDE, NOSE_WHEEL_VERTICAL
from src.tools.fabrication.wood_basis import BIRCH_FLAT_CRUSH_PA, BIRCH_PLY_PLANAR_SHEAR_PA
from src.units import G0

LEAF_FTY_PA: Final[float] = 503e6
LEAF_E_PA: Final[float] = 71.7e9
LEAF_KG_M3: Final[float] = 2810.0
LEAF_BASIS: Final[str] = (
    "ASM Material Data Sheet 'Aluminum 7075-T6; 7075-T651' (asm.matweb.com, bassnum ma7075t6), as printed 2023-05-12 "
    "(quickparts.com), read 2026-12-25: tensile yield 503 MPa, modulus 71.7 GPa (average of tension and compression), "
    "density 2.81 g/cc. They are the Aluminum Association's typical figures, which the sheet says are 'NOT FOR "
    "DESIGN': no minimum was read. The yield is the limit, so the leaf takes no permanent set")
LEAF_THICK_M: Final[tuple[float, ...]] = tuple(t * 0.0254 for t in (0.032, 0.040, 0.050, 0.063, 0.090, 0.125,
                                                                    0.160, 0.190, 0.250))
LEAF_STOCK_BASIS: Final[str] = (
    "McMaster-Carr, 7075 aluminium sheet, T6: 0.032, 0.040, 0.050, 0.063, 0.090, 1/8, 0.160 and 0.190 in thick, and "
    "T651 from 1/4 in, 1 to 48 in wide (mcmaster.com, aluminum-sheets, material 7075, read 2026-12-25). The leaf "
    "is cut from it and its edges rounded with a file. Carbon was looked at: Easy Composites' pultruded strip (TDS 'Carbon Fibre "
    "Pultrusions', v1.0, revised 20/09/2024, read 2026-12-25: flexural strength 250 to 400 MPa, modulus 20 to 30 GPa, "
    "1.30 to 1.50 g/cm3) comes 12 mm wide at most, and a leaf that narrow would face the stream broadside. G10 "
    "(Acculam data sheet, McMaster 8667K43, 2016-11-01: 448 MPa, 1.85 g/cm3) gives no modulus, so it is not used. "
    "No spring steel's figures were read")
TIP_M: Final[float] = 0.016  # stand-in: across the tip, round the axle's hole with a diameter of edge either side
LEAST_ROOT_M: Final[float] = 0.030  # two bolts side by side along the flow, three diameters apart and from the edges
WIDEST_ROOT_M: Final[float] = 0.5
LINEAR_SHARE: Final[float] = 0.30
LINEAR_BASIS: Final[str] = (
    "stand-in, 2026-12-25: the leaf is worked out by small-deflection beam theory, so its give is kept within 0.3 of "
    "its length; past that the theory is not trusted. No source for the limit")
ROOT_FLAT_M: Final[float] = 0.050  # the root lying flat under the belly: bolts 40 mm in, 10 mm past them
BOLT_LEVER_M: Final[float] = 0.040  # from the pod's corner, where the leaf turns down, to its two bolts
BOLT_M: Final[float] = 0.005
BOLT_ROOT_M: Final[float] = 0.82 * BOLT_M  # stand-in: the thread's root, for the axle bent
BOLT_AREA_M2: Final[float] = 14.2e-6
BOLT_PROOF_PA: Final[float] = 580e6
BOLT_BASIS: Final[str] = (
    "M5 bolts of property class 8.8: proof strength 580 MPa (M5 to M16), stress area 14.2 mm2, 'Mechanical "
    "Properties Per ISO 898-1', Fastenal, Rev 3-6-09 (crafter.fastenal.com), read 2026-12-25. Proof, not ultimate: "
    "no permanent set. Two hold each leaf, and one is each wheel's axle (DU-BRO's hub takes 5 mm, WHEEL_BASIS)")
BOLTS: Final[int] = 2
WASHER_M: Final[float] = 0.025  # stand-in: an M5 fender washer under each nut inside the pod
WASHER_HOLE_M: Final[float] = 0.0053
BEND_THICKNESSES: Final[float] = 5.0
CONTACT_BASIS: Final[str] = (
    "stand-in, 2026-12-25: the leaf presses on the belly's corner along its bend, whose radius the build sheet asks "
    "to be at least five thicknesses; that radius is taken as the width it presses on")
AXLE_PAST_M: Final[float] = 0.002  # from the wheel's side to the leaf
PLATE_M: Final[tuple[float, float]] = (0.020, 0.075)  # the plate past the root either way along the flow; across
HARDWARE_KG: Final[float] = 0.010
HARDWARE_BASIS: Final[str] = "stand-in: per leg, three M5 bolts with their nuts and washers (two at the root, the axle)"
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
    "gives 0.4 on the thickness for a 2:1 rectangle with fully rounded corners, its long side along the stream, at "
    "Re 1e5: thirty times ours and a fineness of 2 only, so out of range and not used")
BLASIUS: Final[float] = 1.328
FRICTION_BASIS: Final[str] = (
    "Blasius' laminar flat plate, Cf = 1.328 / sqrt(Re on the chord), on both faces, on the leaf's mean width as its "
    "chord. The textbook formula; no copy of a textbook was read for it here, so it stands as the usual figure, not as "
    "a source read")
LANDING: Final[str] = "a landing on the main wheels at the sink speed of 14 CFR 23.473"
DRAGGED: Final[str] = "the main wheel dragged (2.25 x static, 0.8 of it aft)"
SIDEWAYS: Final[str] = "the main wheel pushed sideways (2.25 x static, 0.7 of it across)"
MOUNT_NOT_CHECKED: Final[tuple[str, ...]] = (
    "how the belly and the pod's frame carry the main legs' push to the wing box",
    "the bend where each leaf turns down from the belly (7075-T6 cracks if bent tight: the sheet asks for a radius of "
    "at least five thicknesses, a stand-in)",
    "the leaves when they are used often, and a landing on one wheel")


@dataclass(frozen=True)
class MainLeaf:
    """One side's leaf: thickness, width at the root, length from the pod's corner to the axle, the lever across and
    the drop down that length makes, its give in the landing and standing, the landing's peak push and the worst of
    its strength ratios (the factor in it), with the case."""

    thick_m: float
    root_m: float
    long_m: float
    lever_m: float
    drop_m: float
    give_m: float
    sag_m: float
    peak_n: float
    ratio: float
    case: str
    tip_m: float = TIP_M

    @property
    def mean_m(self) -> float:
        return 0.5 * (self.root_m + self.tip_m)

    @property
    def mass_kg(self) -> float:
        return LEAF_KG_M3 * self.thick_m * (self.mean_m * self.long_m + self.root_m * ROOT_FLAT_M)


def wheel_m(mtow_kg: float) -> tuple[float, float]:
    """(across, wide) of a main wheel (WHEEL_BASIS)."""
    mass, across, wide, _ = WHEEL_REFERENCE
    scale = (mtow_kg / mass) ** WHEEL_EXPONENT
    return across * scale, wide * scale


def wheel_kg(mtow_kg: float) -> float:
    _, across, wide, kg = WHEEL_REFERENCE
    a, w = wheel_m(mtow_kg)
    return kg * (a / across) ** 2 * (w / wide)


def plate_kg(leaf: MainLeaf) -> float:
    sheet = DEFAULT_FABRICATION.sheet_for("plate")
    return sheet.density_kg_m3 * sheet.thickness_m * (leaf.root_m + 2.0 * PLATE_M[0]) * PLATE_M[1]


def side_kg(leaf: MainLeaf, mtow_kg: float) -> float:
    """One side: the leaf, its wheel, its bolts and its plate."""
    return leaf.mass_kg + wheel_kg(mtow_kg) + HARDWARE_KG + plate_kg(leaf)


def _compliance(thick_m: float, root_m: float, long_m: float, cosine: float) -> float:
    """The wheel's give per newton up: a cantilever narrowed linearly from `root_m` to TIP_M, bent about its thin
    side, the push up at `cosine` across its length."""
    beta, k = TIP_M, (root_m - TIP_M) / long_m
    if k <= 1e-12:
        swept = long_m**3 / (3.0 * beta)
    else:  # the integral of u^2 / (beta + k u) from the tip, u = 0, to the root, u = long_m
        end = beta + k * long_m
        swept = (0.5 * (end**2 - beta**2) - 2.0 * beta * (end - beta) + beta**2 * math.log(end / beta)) / k**3
    return 12.0 * cosine**2 * swept / (LEAF_E_PA * thick_m**3)


def _stress_pa(thick_m: float, root_m: float, long_m: float, cosine: float, up_n: float, aft_n: float) -> float:
    """The worst along the leaf of its bending about the thin side by `up_n` and about the wide side by `aft_n`."""
    k, worst = (root_m - TIP_M) / long_m, 0.0
    for share in (0.25, 0.5, 0.75, 1.0):
        from_tip = share * long_m
        wide = TIP_M + k * from_tip
        worst = max(worst, 6.0 * (up_n * cosine * from_tip / (wide * thick_m**2)
                                  + aft_n * from_tip / (thick_m * wide**2)))
    return worst


def _landing(thick_m: float, root_m: float, long_m: float, cosine: float, mtow_kg: float) -> tuple[float, float]:
    """(give, peak push) of one leaf in the landing: half the mass at the sink speed, half the weight through the
    give, all taken by the leaf: k x^2 / 2 = m v^2 / 4 + W x / 2."""
    rate = 1.0 / _compliance(thick_m, root_m, long_m, cosine)
    half_w, energy = 0.5 * mtow_kg * G0, 0.25 * mtow_kg * LANDING_SINK_RATE_FLOOR_MS**2
    give = (half_w + math.sqrt(half_w**2 + 2.0 * rate * energy)) / rate
    return give, rate * give


def _ratios(thick_m: float, root_m: float, long_m: float, lever_m: float, drop_m: float, mtow_kg: float,
            static_n: float) -> tuple[float, str, float, float]:
    """(worst ratio with the factor, its case, give, peak) of one leaf."""
    cosine = lever_m / long_m
    give, peak = _landing(thick_m, root_m, long_m, cosine, mtow_kg)
    up = NOSE_WHEEL_VERTICAL * static_n
    side_m = drop_m + 0.5 * wheel_m(mtow_kg)[0]
    cases = {LANDING: _stress_pa(thick_m, root_m, long_m, cosine, peak, LANDING_DRAG * peak),
             DRAGGED: _stress_pa(thick_m, root_m, long_m, cosine, up, NOSE_WHEEL_AFT * up),
             SIDEWAYS: 6.0 * (up * lever_m + NOSE_WHEEL_SIDE * up * side_m) / (root_m * thick_m**2)}
    case = max(cases, key=cases.__getitem__)
    return DEFAULT_FABRICATION.safety_factor * cases[case] / LEAF_FTY_PA, case, give, peak


def leaf_drag_m2(leaf: MainLeaf, per_m: float) -> tuple[float, float]:
    """(edge, friction) drag areas of one leaf in a stream of `per_m` Reynolds number per metre (EDGE_BASIS,
    FRICTION_BASIS)."""
    friction = 2.0 * BLASIUS / math.sqrt(per_m * leaf.mean_m) * leaf.mean_m * leaf.long_m
    return EDGE_CD * leaf.thick_m * leaf.long_m, friction


def _narrowest(thick_m: float, lever_m: float, drop_m: float, mtow_kg: float, static_n: float) -> Optional[MainLeaf]:
    """The narrowest root at `thick_m` that holds, to a hundredth of a millimetre; None when WIDEST_ROOT_M does not."""
    long_m = math.hypot(lever_m, drop_m)

    def ratio(root: float) -> float:
        return _ratios(thick_m, root, long_m, lever_m, drop_m, mtow_kg, static_n)[0]
    if ratio(WIDEST_ROOT_M) > 1.0:
        return None
    root = LEAST_ROOT_M
    if ratio(root) > 1.0:
        low, high = LEAST_ROOT_M, WIDEST_ROOT_M
        while high - low > 1e-5:
            middle = 0.5 * (low + high)
            low, high = (middle, high) if ratio(middle) > 1.0 else (low, middle)
        root = high
    worst, case, give, peak = _ratios(thick_m, root, long_m, lever_m, drop_m, mtow_kg, static_n)
    sag = static_n * _compliance(thick_m, root, long_m, lever_m / long_m)
    return MainLeaf(thick_m, root, long_m, lever_m, drop_m, give, sag, peak, worst, case)


@lru_cache(maxsize=4096)
def main_leaf(lever_m: float, drop_m: float, mtow_kg: float, static_n: float,
              most_give_m: float) -> Optional[MainLeaf]:
    """The leaf of least drag, then mass, that holds and whose give stays within `most_give_m` and LINEAR_SHARE of
    its length. Where none does, the one of least give: its give then says what fails. None where no stock thickness
    holds at all within WIDEST_ROOT_M."""
    leaves = [leaf for thick in LEAF_THICK_M if (leaf := _narrowest(thick, lever_m, drop_m, mtow_kg, static_n))]
    if not leaves:
        return None
    room = min(most_give_m, LINEAR_SHARE * leaves[0].long_m)
    fits = [leaf for leaf in leaves if leaf.give_m <= room]
    if fits:
        return min(fits, key=lambda leaf: (round(sum(leaf_drag_m2(leaf, RANKING_PER_M)), 9), leaf.mass_kg))
    return min(leaves, key=lambda leaf: leaf.give_m)


def is_within_room(leaf: MainLeaf, most_give_m: float) -> bool:
    return leaf.give_m <= min(most_give_m, LINEAR_SHARE * leaf.long_m) + 1e-12


def mount_rows(leaf: MainLeaf, mtow_kg: float, static_n: float) -> list[tuple[str, float, str, float]]:
    """What holds a leaf to the pod, without the factor: (what, stress over its limit, case, push). The leaf turns
    about the belly's corner and its two bolts, BOLT_LEVER_M in, hold the moment; the level push goes into the plate
    through their shanks."""
    sheet = DEFAULT_FABRICATION.sheet_for("plate")
    up = NOSE_WHEEL_VERTICAL * static_n
    across, wide = wheel_m(mtow_kg)
    pushes = ((LANDING, leaf.peak_n, LANDING_DRAG * leaf.peak_n, 0.0),
              (DRAGGED, up, NOSE_WHEEL_AFT * up, 0.0), (SIDEWAYS, up, 0.0, NOSE_WHEEL_SIDE * up))
    washer_m2 = 0.25 * math.pi * (WASHER_M**2 - WASHER_HOLE_M**2)
    rows = []
    for case, push, aft, side in pushes:
        pull = (push * leaf.lever_m + side * (leaf.drop_m + 0.5 * across)) / BOLT_LEVER_M / BOLTS
        level = math.hypot(aft, side) / BOLTS
        rows += [("the main legs' bolts pulled", pull / (BOLT_PROOF_PA * BOLT_AREA_M2), case, push),
                 ("the main legs' washers pressed into their plate", pull / washer_m2 / BIRCH_FLAT_CRUSH_PA, case,
                  push),
                 ("the main legs' bolts pulled through their plate",
                  pull / (math.pi * WASHER_M * sheet.thickness_m) / BIRCH_PLY_PLANAR_SHEAR_PA, case, push),
                 ("the main legs' bolts against their plate",
                  level / (BOLT_M * sheet.thickness_m) / DEFAULT_FABRICATION.ply_bearing_allow_pa, case, push),
                 ("the main legs pressed into the belly at its corner",
                  (push + BOLTS * pull) / (leaf.root_m * BEND_THICKNESSES * leaf.thick_m) / BIRCH_FLAT_CRUSH_PA,
                  case, push)]
    axle_m = 0.5 * wide + AXLE_PAST_M
    return rows + [
        ("the main wheels' axle bolts bent",
         32.0 * leaf.peak_n * axle_m / (math.pi * BOLT_ROOT_M**3) / BOLT_PROOF_PA, LANDING, leaf.peak_n),
        ("the main wheels' axles pressed into the leaf", leaf.peak_n / (BOLT_M * leaf.thick_m) / LEAF_FTY_PA,
         LANDING, leaf.peak_n)]
