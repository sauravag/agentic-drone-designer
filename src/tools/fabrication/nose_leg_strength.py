"""The spring and the wire of a blunt nose's wheel leg (SI), sized for the nose coming down on it (`nose_loads`).

The nose falls on its wheel at the sink rate. The spring takes all of that in the leg's travel, and what the nose weighs
on top. The spring is fitted a little pressed, by p: k ((x + p)^2 - p^2) / 2 = m v^2 / 2 + W x, and its peak is k (x +
p), nearly twice the mean. Friction in the bushings adds to what the leg passes on (`friction_rise`). The peak comes
with the leg all the way in. The wire then stands out of the lower block by its length less the travel. It bends there
under the wheel's push aft. Beside the tyre, past which it is cranked, it bends because it stands beside the push up,
and the push aft twists it. All three are taken together, at one place, which is on the safe side, and more so because
the wire also carries the peak along its length: 1 / (1 - P / P_cr) of it, P_cr a pole's that is held at one end. The
thinnest wire on the list that holds is taken, and the lightest spring that holds and fits. Where none does, the best of
them stands in the kit with its ratio over 1, and the kit is not ready.

**The coil (Task 13d).** For a given wire the coil's stress grows with its diameter, so on one fixed coil the wire
list's steps leave most springs well under their stress: g1's was at 0.80 on 3.8 mm wire, because 3.5 mm on a 45 mm
coil was just over. A spring stores about tau^2 / (4 G K^2) per volume of its wire, so one used to its stress is the
lightest. So the coil is chosen with the wire, from the least that keeps its ring off the steering pin
(`least_coil_m`) to the 45 mm that the gear has room for, COIL_STEP_M apart; the lightest spring with its seats and
rings that holds and fits is taken (`fitted_kg`). The coil goes over a centring ring with RING_SLACK_M to either side;
the rings are cut by the laser from the kit's plate sheet to fit any coil (`RING_PREFIX`), and are checked
(`ring_ratios`)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Sequence

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.tools.fabrication.load_case_basis import PLY_ROLLING_SHEAR_ALLOW_PA
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.main_leaf import LIFT_SHARE
from src.tools.gear import (NOSE_COIL_CLEAR_M, NOSE_COLLAR_M, NOSE_LEG_BEHIND_M, NOSE_LEG_TRAVEL_M, NOSE_LOWER_BLOCK_M,
                            NOSE_SEAT_HALF_M, NOSE_SEATS_M, NOSE_SPRING_ROOM_M, NOSE_TOP_PLATE_M)

if TYPE_CHECKING:  # the CAD kernel stays out of sizing, which counts the spring's drag (`gear_drag`)
    from src.tools.aero_cad.nose_gear import NoseLeg

UPPER_SEAT_M: Final[float] = NOSE_SEATS_M[0]  # `aero_cad.nose_gear.UPPER_SEAT_M`

MUSIC_WIRE_PA: Final[tuple[tuple[float, float], ...]] = ((0.0045, 1680e6), (0.005, 1650e6), (0.006, 1600e6),
                                                         (0.007, 1550e6))
MUSIC_WIRE_BASIS: Final[str] = (
    "ASTM A228/A228M-02, least tensile strength of 4.5, 5.0 and 6.0 mm music wire 1,680, 1,650 and 1,600 MPa; 7.0 mm "
    "1,550 MPa, A228/A228M-16. Read as search excerpts of the samples at cdn.standards.iteh.ai, 2026-12-24, not in the "
    "standard itself. Thinner wire is stronger (2.0 mm: 1,950); the figure for 4.5 mm counts for it")
LEG_WIRES_M: Final[tuple[float, ...]] = (0.005, 0.006, 0.007)  # those with a bushing in BUSHINGS
SPRING_WIRES_M: Final[tuple[float, ...]] = (0.003, 0.0035, 0.0038, 0.004, 0.0045)
SPRING_COIL_M: Final[float] = 0.045  # the widest coil, from wire middle to wire middle: what the gear makes room for
RING_SLACK_M: Final[float] = 0.0006  # the coil over its ring, and a seat past the coil's outside, to either side
SPRING_SHEAR: Final[float] = 0.45
SPRING_SHEAR_BASIS: Final[str] = (
    "stand-in: the usual share of a music wire's tensile strength that the coils of a pressed spring may take in "
    "shear, from textbooks, not read at a source")
END_TURNS: Final[float] = 1.5  # turns that lie flat at the two ends and give nothing
PRELOAD_M: Final[float] = 0.001  # so much shorter than free the spring is fitted: a few newtons keep it on its seats
RESERVE_M: Final[float] = 0.002  # left between the coils with the leg all the way in
STEEL_E_PA: Final[float] = 203e9
STEEL_G_PA: Final[float] = 79e9
STEEL_KG_M3: Final[float] = 7850.0
STEEL_BASIS: Final[str] = "stand-ins: usual textbook figures of carbon spring steel, not read at a source"
WHEEL_HALF_M: Final[float] = 0.0075  # stand-in: half the width of the wheel
AXLE_END_M: Final[float] = WHEEL_HALF_M + 0.006  # past the wheel's middle, room for a 5 mm collar
AXLE_GAP_M: Final[float] = 0.001  # from the wheel to the bend of its axle
BEND_WIRES: Final[float] = 2.0  # stand-in: the wire is bent round a radius of so many times its thickness
COLLAR_M: Final[float] = 0.007  # the radius of the collar that carries the lower seat
PIN_M: Final[float] = 0.0025  # the steering pin: 2.5 mm since review-17d C1 (2 mm bent at the servo's load torque)
PIN_AT_M: Final[float] = 0.008  # its middle from the wire's
ROD_AT_M: Final[float] = 0.012  # the rod's hole in the steering arm, and in the servo's horn, from their shafts
PIN_IN_CLAMP_M: Final[float] = 0.0055  # in the collar's nose, 0.5 mm short of its top (C1: 5 bore 0.80)
PIN_END_M: Final[float] = 0.002  # it still stands out under the arm with the leg all the way in
ARM_M: Final[tuple[float, float]] = (0.019, 0.023)  # the steering arm's slot, from the lower block's foot (Task 13f)
BELLY_HOLE_M: Final[float] = 0.022  # across the hole in the belly the wire and the swinging pin come out of
PIN_OUT_M: Final[float] = (NOSE_LEG_TRAVEL_M + PIN_END_M - ARM_M[0]
                           - DEFAULT_FABRICATION.fuselage_cover_thickness_m)  # the pin under the belly, the leg out
PIN_WIRE_PA: Final[float] = 1680e6  # MUSIC_WIRE_BASIS: no 2.5 mm figure read; the 4.5 mm one counts for it
SEAT_YIELD_PA: Final[float] = 130e6
COLLAR_YIELD_PA: Final[float] = 240e6
COLLAR_BASIS: Final[str] = (
    "AISI 1018 hot rolled, yield 240 MPa (makeitfrom.com, Hot-Rolled-1018-Carbon-Steel, read 2026-12-30); cold drawn "
    "is 370 (Elgin's data sheet for 1018): the lower counts. In shear its von Mises share, yield / sqrt 3")
SEAT_KG_M3: Final[float] = 2670.0  # stand-in, a textbook figure
SEAT_BASIS: Final[str] = (
    "EN AW-5754 H22 sheet, 0.2 % proof stress at least 130 MPa, a dealer's sheet that cites BS EN 485-2:2008 "
    "(toros-website.vercel.app, 5754-h22-aluminium-sheet-and-plate, a search excerpt of 2026-12-24)")
SOLDER_PA: Final[float] = 73.1e6 / 10.0
SOLDER_BASIS: Final[str] = (
    "Harris Stay-Brite, tin with 3.3 to 3.7 % of silver: 10,600 psi (73.1 MPa) in shear, a lap joint of copper, by the "
    "maker's data sheets (ch-delivery.lincolnelectric.com and others, search excerpts of 2026-12-24). They say it "
    "joins steel but give no figure for it. A tenth is used: a stand-in for steel, for a joint made by hand and for "
    "solder that creeps")
RING_WALL_M: Final[float] = 0.003  # design choice, at least the kit's MIN_WEB_M; its glue is checked
RING_PREFIX: Final[str] = "NR-"
RING_GLUE_SHARE: Final[float] = 0.25
RING_GLUE_BASIS: Final[str] = (
    "stand-in, 2026-12-25: the side push on a ring is taken as the wheel's whole landing drag (`nose_loads."
    "LANDING_DRAG`, 0.25 of the peak), as if the coil carried all of it to one ring. The ring's glue to the roughened "
    "aluminium is taken as no weaker than the plywood's face (`side_plate_tabs.ply_glue_pa`); no figure for epoxy on "
    "5754 was read")
COIL_STEP_M: Final[float] = 0.0001
PIN_CLEAR_M: Final[float] = 0.001  # from the upper ring's bore to the steering pin that hangs through it
PLAY_M: Final[float] = 0.0001  # stand-in: of the wire in a bushing and of the lower seat on the wire, to either side
FRICTION: Final[float] = 0.15
FRICTION_BASIS: Final[str] = (
    "igus iglidur G dry against steel: 0.08 to 0.15, the highest counts; with grease 0.09; the maker's page "
    "igus.co.uk/info/plain-bearings-iglidur-g-material-data, read 2026-12-24. It asks for a shaft ground to Ra 0.8 and "
    "of 50 HRC; music wire is as hard but drawn, not ground")
WALL_SAMPLES: Final[int] = 200  # points along the wall beside a bushing
NYLON_TENSILE_PA: Final[float] = 10_000 * 6894.76  # 68.9 MPa
NYLON_COMPRESSIVE_PA: Final[float] = 13_500 * 6894.76  # 93.1 MPa
NYLON_SHEAR_PA: Final[float] = 69e6  # `steering_rows.NYLON_SHEAR_BASIS`
NYLON_BASIS: Final[str] = (
    "cast nylon 6, NYCAST 6PA Natural and Black: tensile 10,000 to 13,500 psi (ASTM D638), compressive 13,500 to "
    "16,000 psi (D695), Curbell Plastics' copy of the Cast Nylons Ltd sheet 'NYCAST 6PA Standard Grades', read as a "
    "search excerpt on 2026-12-30; the lowest is taken, dry as tested")
BUSHING_PA: Final[float] = 60e6  # 'resistant to high loads (> 60 N/mm2)', the same page


@dataclass(frozen=True)
class Bushing:
    """An igus flange bushing: its code, across, long, and its flange across."""

    name: str
    across_m: float
    long_m: float
    flange_m: float


BUSHINGS: Final[dict[float, Bushing]] = {
    0.005: Bushing("GFM-0507-05", 0.007, 0.005, 0.012), 0.006: Bushing("GFM-0608-06", 0.008, 0.006, 0.012),
    0.007: Bushing("GFM-0709-06", 0.009, 0.006, 0.015)}
FLANGE_M: Final[float] = 0.001  # thick
BUSHING_BASIS: Final[str] = (
    "igus flange bushings by dealers' pages (conrad.com, rs-online.com, search excerpts of 2026-12-24): bore 5, 7 mm "
    "across, 5 long, flange 1 mm; bore 6, 8 mm across, 6 long. Their flange's 12 mm is a stand-in: igus gives it for "
    "other flange bushings of 6 mm bore. Bore 7 by the maker's own table, igus.co.uk/product/87, read 2026-12-25: 9 mm "
    "across, 6 long, flange 15 by 1 mm")


def bend_radius_m(wire_m: float) -> float:
    """Of the wire's middle, in every bend."""
    return BEND_WIRES * wire_m


def wheel_beside_m(wire_m: float) -> float:
    """From the wheel's middle to the wire beside it: the axle's bend needs its radius outside the wheel."""
    return WHEEL_HALF_M + AXLE_GAP_M + bend_radius_m(wire_m)


@dataclass(frozen=True)
class LegSpring:
    wire_m: float
    turns: float  # that give
    rate_n_m: float
    peak_n: float
    free_m: float
    ratio: float  # its worst stress over what it may take, the safety factor in it; more than its room counts too
    coil_m: float = SPRING_COIL_M  # from wire middle to wire middle
    ring_high_m: float = DEFAULT_FABRICATION.sheet_for("plate").thickness_m  # the plate sheet its rings are cut from

    @property
    def mass_kg(self) -> float:
        long = math.pi * self.coil_m * (self.turns + END_TURNS)
        return long * 0.25 * math.pi * self.wire_m**2 * STEEL_KG_M3

    @property
    def seat_m(self) -> float:
        """Across the two discs it stands between."""
        return self.coil_m + self.wire_m + 2.0 * RING_SLACK_M

    @property
    def ring_m(self) -> tuple[float, float, float]:
        """Its rings, cut from the kit's plywood: across, bore, high."""
        across = self.coil_m - self.wire_m - 2.0 * RING_SLACK_M
        return across, across - 2.0 * RING_WALL_M, self.ring_high_m


@dataclass(frozen=True)
class LegWire:
    wire_m: float
    bent: float  # ratios, the safety factor in them
    buckled: float


def wire_tensile_pa(wire_m: float) -> float:
    """The least tensile strength of music wire at least as thick."""
    return next((pa for size, pa in MUSIC_WIRE_PA if wire_m <= size + 1e-9), 0.0)


def _second_m4(wire_m: float) -> float:
    return math.pi * wire_m**4 / 64.0


def _spring(wire_m: float, coil_m: float, moving_kg: float, speed_ms: float, weight_n: float,
            settings: FabricationSettings) -> LegSpring:
    travel = NOSE_LEG_TRAVEL_M
    falling = (1.0 - LIFT_SHARE) * weight_n  # 23.473(e): the wing's lift carries 2/3 of it, as the main legs'
    rate = (moving_kg * speed_ms**2 + 2.0 * falling * travel) / (travel**2 + 2.0 * PRELOAD_M * travel)
    peak = rate * (travel + PRELOAD_M)
    turns = STEEL_G_PA * wire_m**4 / (8.0 * coil_m**3 * rate)
    index = coil_m / wire_m
    curved = (4.0 * index - 1.0) / (4.0 * index - 4.0) + 0.615 / index  # Wahl's factor
    shear = curved * 8.0 * peak * coil_m / (math.pi * wire_m**3)
    free = (turns + END_TURNS) * wire_m + travel + PRELOAD_M + RESERVE_M
    ratio = settings.safety_factor * shear / (SPRING_SHEAR * wire_tensile_pa(wire_m))
    return LegSpring(wire_m, turns, rate, peak, free, max(ratio, (free - PRELOAD_M) / NOSE_SPRING_ROOM_M), coil_m,
                     settings.sheet_for("plate").thickness_m)


def least_coil_m(wire_m: float) -> float:
    """The smallest coil whose upper ring's bore keeps PIN_CLEAR_M off the steering pin hanging through it."""
    bore = 2.0 * (PIN_AT_M + 0.5 * PIN_M + PIN_CLEAR_M)
    return bore + 2.0 * RING_WALL_M + wire_m + 2.0 * RING_SLACK_M


def coils_m(wire_m: float) -> list[float]:
    """The coils tried on `wire_m`: SPRING_COIL_M and down, COIL_STEP_M apart, to `least_coil_m`."""
    steps = int((SPRING_COIL_M - least_coil_m(wire_m)) / COIL_STEP_M + 1e-6)
    return [SPRING_COIL_M - k * COIL_STEP_M for k in range(max(steps, 0) + 1)]


def fitted_kg(spring: LegSpring, settings: FabricationSettings) -> float:
    """The spring, its two seats as whole discs and its two plywood rings."""
    seats = 0.25 * math.pi * spring.seat_m**2 * (NOSE_SEATS_M[0] + NOSE_SEATS_M[1])
    across, bore, high = spring.ring_m
    rings = 2.0 * 0.25 * math.pi * (across**2 - bore**2) * high
    return spring.mass_kg + SEAT_KG_M3 * seats + settings.sheet_for("plate").density_kg_m3 * rings


def ring_ratios(spring: LegSpring, settings: FabricationSettings) -> tuple[float, float, float, float]:
    """(fit, lip, glue, bearing) of its rings, over their limits. Fit: the ring as cut, as much as the laser's kerf
    larger, over the coil's inside, which it must go into. Bearing: the coil's wire pushed sideways on the ring's edge,
    the same push as the glue's. Lip: the coil's end wire bears on the ring below its own middle, so the ring holds
    it. Glue: RING_GLUE_BASIS, with the factor."""
    across, bore, high = spring.ring_m
    face = 0.25 * math.pi * (across**2 - bore**2)
    glue = min(settings.epoxy_lap_shear_pa, PLY_ROLLING_SHEAR_ALLOW_PA)
    pushed = settings.safety_factor * RING_GLUE_SHARE * spring.peak_n
    fit = (across + settings.kerf_m) / (spring.coil_m - spring.wire_m)
    bearing = pushed / (high * spring.wire_m) / settings.ply_bearing_allow_pa
    return fit, 0.5 * spring.wire_m / high, pushed / face / glue, bearing


def leg_spring(moving_kg: float, speed_ms: float, weight_n: float, settings: FabricationSettings,
               wires_m: Sequence[float] = SPRING_WIRES_M) -> LegSpring:
    """The lightest with its seats and rings that holds and fits, else the best there is: each wire on each coil."""
    tried = [_spring(wire, coil, moving_kg, speed_ms, weight_n, settings) for wire in wires_m
             for coil in coils_m(wire)]
    holding = [s for s in tried if s.ratio <= 1.0]
    return min(holding, key=lambda s: fitted_kg(s, settings)) if holding else min(tried, key=lambda s: s.ratio)


def _wire(wire_m: float, leg: NoseLeg, up_n: float, level_n: float, settings: FabricationSettings) -> LegWire:
    factor, below = settings.safety_factor, leg.bearings_z_m[0] - leg.axle_z_m - leg.travel_m
    pole = math.pi**2 * STEEL_E_PA * _second_m4(wire_m) / (4.0 * below**2)
    pressed = factor * up_n
    if pressed >= pole:
        return LegWire(wire_m, math.inf, pressed / pole)
    beside = wheel_beside_m(wire_m)
    turned = math.sqrt((level_n * below) ** 2 + (up_n * beside) ** 2 + 0.75 * (level_n * beside) ** 2)
    moment = factor * turned / (1.0 - pressed / pole)
    stress = 32.0 * moment / (math.pi * wire_m**3) + pressed / (0.25 * math.pi * wire_m**2)
    return LegWire(wire_m, stress / wire_tensile_pa(wire_m), pressed / pole)


def leg_wire(leg: NoseLeg, up_n: float, level_n: float, settings: FabricationSettings,
             wires_m: Sequence[float] = LEG_WIRES_M) -> LegWire:
    """The first that holds, else the best there is, under a push `up_n` along it and `level_n` across it."""
    tried = [_wire(wire, leg, up_n, level_n, settings) for wire in wires_m]
    return next((w for w in tried if max(w.bent, w.buckled) <= 1.0), min(tried, key=lambda w: max(w.bent, w.buckled)))


def _ring_bent_pa(push_n: float, coil_m: float, over_m: float, thick_m: float) -> float:
    """A disc under the coil's push that rests on a middle of the radius `over_m`, taken as strips that hang over its
    edge; that the ring also holds itself together is left out."""
    hung_m = 0.5 * coil_m - over_m
    return 6.0 * push_n * hung_m / (2.0 * math.pi * over_m) / thick_m**2


def seat_ratios(spring: LegSpring, block_half_m: float, seats_m: tuple[float, float],
                settings: FabricationSettings) -> tuple[float, float]:
    """(upper, lower) seat bent, over what it may take. The upper hangs over the block's front edge, the lower over the
    collar."""
    push = settings.safety_factor * spring.peak_n
    upper, lower = seats_m
    return (_ring_bent_pa(push, spring.coil_m, block_half_m, upper) / SEAT_YIELD_PA,
            _ring_bent_pa(push, spring.coil_m, COLLAR_M, lower) / SEAT_YIELD_PA)


def solder_ratio(spring: LegSpring, wire_m: float, settings: FabricationSettings) -> float:
    """The collar's solder all round the wire, under the spring's peak."""
    return settings.safety_factor * spring.peak_n / (math.pi * wire_m * NOSE_COLLAR_M) / SOLDER_PA


def pin_ratio(torque_nm: float, free_m: float, settings: FabricationSettings) -> float:
    """The steering pin, held in its clamp, under the servo's whole torque `free_m` further down."""
    moment = settings.safety_factor * torque_nm / PIN_AT_M * free_m
    return 32.0 * moment / (math.pi * PIN_M**3) / PIN_WIRE_PA


def collar_nose_ratios(torque_nm: float, free_m: float, lug_half_m: float,
                       settings: FabricationSettings) -> tuple[float, float]:
    """(bearing, shear-out) of the collar's nose round the steering pin: the pin's couple, its force at PIN_AT_M times
    `free_m`, bears on the socket PIN_IN_CLAMP_M deep linearly, 6 M / (d L^2) at its ends; each half's resultant,
    1.5 M / L, shears the wall beside the pin out over two planes `lug_half_m` long, each over half the socket."""
    moment = settings.safety_factor * torque_nm / PIN_AT_M * free_m
    bearing = 6.0 * moment / (PIN_M * PIN_IN_CLAMP_M**2) / COLLAR_YIELD_PA
    side = 1.5 * moment / PIN_IN_CLAMP_M / (2.0 * lug_half_m * 0.5 * PIN_IN_CLAMP_M)
    return bearing, side / (COLLAR_YIELD_PA / math.sqrt(3.0))


def friction_rise(leg: NoseLeg, drag_share: float) -> tuple[float, float]:
    """(how much more than the spring's own the leg's peak push gets by FRICTION in its blocks, the friction at which
    it cannot slide). The drag presses the wire on both blocks, most with the leg out. Friction takes part of the push
    and of the energy, so the peak grows by 1 / sqrt(1 - FRICTION x the mean of that pressing over the travel)."""
    arm = leg.bearings_z_m[0] - leg.axle_z_m
    out, pushed_in = (drag_share * (2.0 * (arm - up) / leg.bearing_m + 1.0) for up in (0.0, leg.travel_m))
    held = 1.0 - FRICTION * 0.5 * (out + pushed_in)
    return (math.inf if held <= 0.0 else 1.0 / math.sqrt(held)), 1.0 / out


def bushing_push_n(leg: NoseLeg, level_n: float) -> float:
    """How hard the lower bushing is pushed by the drag `level_n` on the wheel, with the leg out."""
    return level_n * ((leg.bearings_z_m[0] - leg.axle_z_m) / leg.bearing_m + 1.0)


def bushing_ratio(leg: NoseLeg, wire_m: float, level_n: float, settings: FabricationSettings) -> float:
    """The lower bushing pressed by the drag on the wheel, with the leg out."""
    return settings.safety_factor * bushing_push_n(leg, level_n) / (wire_m * BUSHINGS[wire_m].long_m) / BUSHING_PA


def bushing_reactions_n(leg: NoseLeg, level_n: float, rod_n: float, arm_z_m: float) -> tuple[float, float]:
    """(lower, upper) bushing's push toward the pin's notch at worst: the wire a beam on its two bushings, the level
    load `level_n` at the axle pointing whichever way pushes each there, and the steering rod's `rod_n` at the arm's
    height `arm_z_m` shared by the two (review-17d C1, the controller's ruling of 2026-12-31)."""
    z0, z1 = leg.bearings_z_m
    lever, span = z0 - leg.axle_z_m, leg.bearing_m
    return (level_n * (lever + span) / span + rod_n * (z1 - arm_z_m) / span,
            level_n * lever / span + rod_n * (arm_z_m - z0) / span)


def _ligament_bent(push_n: float, radius_m: float, notch_m: float, long_m: float) -> float:
    """The most stress in the nylon left between a bushing's bore and the notch: a beam fixed where the bore stops
    cutting it (2 r long), loaded evenly by the bushing, as deep at each point as the bore leaves it. Its depth grows
    toward its ends, which draws moment to them, so its end moments lie between a uniform beam's (q L^2 / 12) and two
    cantilevers' (q L^2 / 8); each point is taken at the worse of the two."""
    span = 2.0 * radius_m
    q = push_n / span
    worst = 0.0
    for k in range(WALL_SAMPLES + 1):
        y = span * k / WALL_SAMPLES
        depth = notch_m - math.sqrt(max(radius_m**2 - (y - radius_m) ** 2, 0.0))
        simple = 0.5 * q * y * (span - y)
        moment = max(abs(simple - q * span**2 / 12.0), abs(simple - q * span**2 / 8.0))
        worst = max(worst, 6.0 * moment / (long_m * depth**2))
    return worst


def block_wall_ratios(push_n: float, wire_m: float, notch_m: float,
                      settings: FabricationSettings) -> tuple[float, float, float]:
    """(bearing, bent, sheared at its ends) of the nylon block beside a bushing pushed by `push_n` toward the pin's
    notch `notch_m` from the wire's middle (NYLON_BASIS)."""
    bushing, sf = BUSHINGS[wire_m], settings.safety_factor
    radius = 0.5 * bushing.across_m
    bearing = sf * push_n / (bushing.across_m * bushing.long_m) / NYLON_COMPRESSIVE_PA
    bent = sf * _ligament_bent(push_n, radius, notch_m, bushing.long_m) / NYLON_TENSILE_PA
    sheared = sf * 1.5 * 0.5 * push_n / (notch_m * bushing.long_m) / NYLON_SHEAR_PA
    return bearing, bent, sheared


def ring_slack_m(spring: LegSpring) -> float:
    """How far the coil can stand aside before it lies against its rings."""
    return 0.5 * (spring.coil_m - spring.wire_m - spring.ring_m[0])


def seat_shift_m(leg: NoseLeg, spring: LegSpring, wire_m: float, up_m: float, drag_share: float) -> float:
    """How far aside the lower seat goes with the leg pushed in by `up_m` (Task 13f: it rides on the collar, above the
    upper bushing). The wire is a beam on its two bushings with the drag on its lower end: the moment there falls to
    nothing at the upper bushing, where the wire leaves at a slope M span / (6 E I) and runs straight up to the collar;
    more so by the push along it. It has play in both bushings and the seat on it."""
    risen, _ = friction_rise(leg, drag_share)
    push, span = risen * spring.rate_n_m * (PRELOAD_M + up_m), leg.bearing_m
    end = leg.bearings_z_m[0] - leg.axle_z_m - up_m
    over = leg.collar_m + NOSE_COLLAR_M - leg.bearings_z_m[1] + up_m
    stiff = STEEL_E_PA * _second_m4(wire_m)
    bent = drag_share * push * end * span * over / (6.0 * stiff)
    along = push * 4.0 * end**2 / (math.pi**2 * stiff)
    return bent / (1.0 - along) + PLAY_M * (1.0 + 2.0 * over / span) + PLAY_M


NOSE_WHEEL_KG: Final[float] = 0.0043
NOSE_WHEEL_BASIS: Final[str] = (
    "stand-in, 2026-12-25: a wheel of 40 x 7 mm sold for small robots weighs 4.3 g (Pololu, its listing at RobotShop); "
    "no maker's figure for a model aircraft's nose wheel of 40 mm was found")
NYLON_KG_M3: Final[float] = 1150.0  # stand-in, a textbook figure
STEERING_KG: Final[float] = 0.008  # stand-in: arm, pin, rod, a clevis (it held two)
BLOCK_AFT_M: Final[float] = 0.010  # `aero_cad.nose_gear.BLOCK_AFT_M`
BLOCK_WIDE_M: Final[float] = 0.030  # `aero_cad.nose_gear.BLOCK_WIDTH_M`


def nose_leg_items(moving_kg: float, static_n: float, below_m: float, pod_width_m: float,
                   settings: FabricationSettings = DEFAULT_FABRICATION) -> dict[str, float]:
    """A flat blunt nose's leg as the kit builds it, before it is packed (`gear._nose_kg`), part by part: the spring
    the kit's rule takes with its seats and rings, its thinnest wire from the axle to the collar, its wheel, the block,
    the collar, the plate NT-1 and the steering. `below_m`: the gear under the pod."""
    spring = leg_spring(moving_kg, LANDING_SINK_RATE_FLOOR_MS, static_n, settings)
    wire = LEG_WIRES_M[0]
    long_m = below_m + NOSE_LOWER_BLOCK_M + NOSE_COLLAR_M + 2.0 * wheel_beside_m(wire) + AXLE_END_M
    sheet = settings.sheet_for("plate")
    return {
        "spring, seats and rings": fitted_kg(spring, settings),
        "leg wire": STEEL_KG_M3 * 0.25 * math.pi * wire**2 * long_m,
        "wheel": NOSE_WHEEL_KG,
        "nylon block": NYLON_KG_M3 * (NOSE_LEG_BEHIND_M + BLOCK_AFT_M) * BLOCK_WIDE_M * NOSE_LOWER_BLOCK_M,
        "collar": STEEL_KG_M3 * math.pi * (COLLAR_M**2 - 0.25 * wire**2) * NOSE_COLLAR_M,
        "plate NT-1": sheet.density_kg_m3 * (NOSE_LEG_BEHIND_M + NOSE_SEAT_HALF_M + NOSE_COIL_CLEAR_M) * pod_width_m
        * NOSE_TOP_PLATE_M,
        "steering": STEERING_KG,
    }


def nose_leg_kg(moving_kg: float, static_n: float, below_m: float, pod_width_m: float,
                settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """`nose_leg_items` summed."""
    return sum(nose_leg_items(moving_kg, static_n, below_m, pod_width_m, settings).values())
