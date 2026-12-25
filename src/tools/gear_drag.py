"""The drag of the landing gear in the open (SI): legs, wheels, and under a blunt flat nose the spring, its seats and
its collar (pod and boom plan, Task 13c; the user, 2026-12-25: "Landing gear drag should be counted."). One owner:
sizing books it (`sizing.aero_model.parasite_drag_coefficient`, outside the misc factor, which names no gear), and the
OpenVSP path adds the same area. Only an aircraft that takes off from a runway has wheels to count; a hand launch has
none, and a vertical one lands on its legs, which are not counted here.

Every term is an area (drag coefficient x the area it is taken on) with a low and a high end. The coil is mostly open
(about 65 % on g1's), so the leg's wire between the seats and the steering pin hanging under the lower block stand in
the stream and are counted; the steering arm, clamp and servo stand in the cowl. The axle's end is counted with the
wire below the collar. What is not counted: NOT_COUNTED_BASIS.

The coefficients: wires and round legs by Wieselsberger (WIRE_CD_BASIS), wheels by NACA Report 485 (WHEEL_CD_BASIS),
the joints of legs, wheels and pod by the same report's fitting-plus-interference share, as the high end only."""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.fabrication.nose_leg_strength import (AXLE_END_M, COLLAR_M, END_TURNS, LEG_WIRES_M, MUSIC_WIRE_PA,
                                                     PIN_IN_COIL_M, PIN_M, PRELOAD_M, WHEEL_HALF_M, LegSpring,
                                                     leg_spring, wire_tensile_pa)
from src.tools import main_leaf
from src.tools.gear import (NOSE_COLLAR_M, NOSE_CRANK_M, NOSE_LEG_SHARE, NOSE_SEATS_M, NOSE_WHEEL_DIAMETER_M,
                            GearGeometry)
from src.tools.sizing.pod_shape import PodShape
from src.units import G0

if TYPE_CHECKING:
    from src.schemas.state import SizingOutput
    from src.tools.aero_cad.layout import AircraftLayout

WIRE_CD: Final[tuple[tuple[float, float], ...]] = ((1e3, 0.95), (3e3, 0.95), (1e4, 1.10), (1.5e4, 1.20), (1.8e5, 1.20))
WIRE_CD_READ: Final[float] = 0.05  # how far a figure read off Fig. 1 may be out, either way
WIRE_CD_BASIS: Final[str] = (
    "C. Wieselsberger, 'New data on the laws of fluid resistance', NACA TN 84, March 1922 (NTRS 19930080855), read "
    "2026-12-25: drag of cylinders across the stream on their projected area, Fig. 1 read off to about 0.05: 0.95 from "
    "Re 1,000 to 3,000, 1.10 at 10,000; p. 7: 'From R = 15,000 to R = 180,000 ... c = 1.2'. Hoerner's Fluid-Dynamic "
    "Drag (1965) could not be read: no copy was reachable")
WHEEL_CD: Final[float] = 0.35
WHEEL_CD_HIGH: Final[float] = 1.20  # a cylinder across the stream (WIRE_CD_BASIS): the wheel as a bare short drum
WHEEL_CD_BASIS: Final[str] = (
    "Herrnstein and Biermann, 'The drag of airplane wheels, wheel fairings and landing gears I', NACA Report 485, "
    "1934 (NTRS 19930091559), read 2026-12-25, Fig. 2: a 30 by 5 disk wheel with its tyre, 5.9 lb at 80 m.p.h.; on "
    "its diameter times its width at standard air that is 0.35. An extrapolation: it was measured near Re 2e6 on the "
    "diameter, some 40 times ours. The high end is a cylinder across the stream, 1.2 (Wieselsberger). Hoerner's "
    "Fluid-Dynamic Drag (1965) could not be read: no copy was reachable")
JOINT_SHARE: Final[float] = 0.44
OUTER_BOUND_BASIS: Final[str] = (
    "an outer bound only, 2026-12-25 (Task 13f): every term at its high end, stacked, and the joints' share of NACA "
    "Report 485 (JOINT_BASIS) taken on top by dividing by 1 - 0.44. No source makes all of them happen together, so "
    "it is not a plausible high: nothing sizes or decides on it, and no plausible high is given beside it")
JOINT_BASIS: Final[str] = (
    "NACA Report 485, summary: 'Fitting-plus-interference drag of ordinary type of landing gears average about 44 "
    "percent of the drag due to these gears'. Full-sized gears with fittings: taken at the high end only")
WHEEL_BASIS: Final[str] = main_leaf.WHEEL_BASIS
LEG_LOAD: Final[float] = 2.25
LEG_BASIS: Final[str] = (
    "stand-in, 2026-12-25: no load case for the main legs is in the code, so each is sized by the nose leg's rule "
    "(`fabrication.nose_loads`, 14 CFR 23.499: 2.25 times the static load at the axle, the kit's factor 1.5) on a "
    "straight music wire held at the pod, with half the weight on each main leg and the gear's third on the nose leg "
    "(`gear.NOSE_LEG_SHARE`), the push across its whole length. Thicker than the music wire table: its strength at "
    "7 mm, an extrapolation")
NOSE_MOVING_SHARE: Final[float] = 0.40
NOSE_STATIC_SHARE: Final[float] = 0.18
NOSE_SPRING_BASIS: Final[str] = (
    "stand-in, 2026-12-25: the spring that sizing counts is the kit's rule (`nose_leg_strength.leg_spring`) at the "
    "shares of g1's closure of Task 13d (1.472 of 3.650 kg moving with the nose, 6.49 N of its weight on the nose "
    "wheel); the kit chooses its own on the packed aircraft. Its wire is counted in two rows, the front and the back "
    "of each turn, at the wire's coefficient; the low end is the front row alone, the high end the whole coil as a "
    "solid cylinder (1.2). A turn is a ring of wire in a cross-stream: by the cross-flow principle (the push on each "
    "piece of wire goes with the square of the stream's share across it, sin^2 round the ring) a turn of diameter D "
    "takes pi D / 2 of wire at the full stream, pi / 4 of the 2 D its front and back show; a modelling rule, not a "
    "measurement, and no wake shielding is taken off")
SEAT_CD_BASIS: Final[str] = (
    "stand-in: a seat's edge counted as a cylinder across the stream, 1.2 (WIRE_CD_BASIS), as the high end and the "
    "middle; the low end is nothing")
SOLID_CD: Final[float] = 1.2  # WIRE_CD_BASIS, p. 7
NOSE_AXLE_END_M: Final[float] = AXLE_END_M
NOSE_WHEEL_WIDTH_M: Final[float] = 2.0 * WHEEL_HALF_M
COLLAR_ACROSS_M: Final[float] = 2.0 * COLLAR_M
NOSE_OPEN_WIRE_M: Final[float] = NOSE_CRANK_M + 0.5 * NOSE_WHEEL_DIAMETER_M + AXLE_END_M  # below the collar
NOSE_WIRE_BASIS: Final[str] = (
    "the kit's own leg wire (`nose_leg_strength.LEG_WIRES_M`, chosen by its check on the packed aircraft: 5 mm on g1, "
    "6 mm on g1_vtail): sizing counts the thinnest it can build, the high end the thickest")
NOT_COUNTED_BASIS: Final[str] = (
    "not counted, 2026-12-25: the propeller's slipstream over the nose parts of a tractor (faster air there); the "
    "interference where legs meet the pod and the wheels, which only the high end holds (JOINT_BASIS), not the "
    "middle; a tyre's coefficient at our Reynolds number, 0.35 being a full-sized wheel's and possibly low for a 40 mm "
    "one; the upper seat standing in the belly's boundary layer, which would make its figure high")


@dataclass(frozen=True)
class DragTerm:
    name: str
    area_m2: float
    low_m2: float
    high_m2: float


@dataclass(frozen=True)
class GearDrag:
    terms: tuple[DragTerm, ...]

    @property
    def area_m2(self) -> float:
        return sum(t.area_m2 for t in self.terms)

    @property
    def low_m2(self) -> float:
        return sum(t.low_m2 for t in self.terms)

    @property
    def outer_bound_m2(self) -> float:
        """OUTER_BOUND_BASIS: reported, never sized on."""
        return sum(t.high_m2 for t in self.terms) / (1.0 - JOINT_SHARE)


def wire_cd(reynolds: float) -> float:
    """A cylinder across the stream at `reynolds` on its diameter (WIRE_CD_BASIS), held at the table's ends."""
    res, cds = zip(*WIRE_CD)
    return float(np.interp(math.log10(max(reynolds, 1.0)), np.log10(res), cds))


def wire_strength_pa(wire_m: float) -> float:
    """Music wire's least tensile strength at that size; past the table, its thickest figure (LEG_BASIS)."""
    return wire_tensile_pa(wire_m) or MUSIC_WIRE_PA[-1][1]


def _leg_wire_m(load_n: float, long_m: float) -> float:
    moment = DEFAULT_FABRICATION.safety_factor * LEG_LOAD * load_n * long_m
    wire = 0.003
    for _ in range(60):  # the strength steps with the size: settle on it
        wire = (32.0 * moment / (math.pi * wire_strength_pa(wire))) ** (1.0 / 3.0)
    return wire


def main_leg_wire_m(weight_n: float, lever_m: float) -> float:
    """One main leg's music wire (LEG_BASIS): its share of the weight pushing up at the wheel, `lever_m` across from
    where the leg is held."""
    return _leg_wire_m(0.5 * weight_n, lever_m)


def main_wheel_m(mtow_kg: float) -> tuple[float, float]:
    """(across, wide) of a main wheel (WHEEL_BASIS)."""
    return main_leaf.wheel_m(mtow_kg)


def main_leg_m(gear: GearGeometry, pod: PodShape) -> float:
    """From the pod's lower corner to the main wheel's contact, across the stream."""
    track = max(abs(c.y_m) for c in gear.contacts if not c.steerable)
    return math.hypot(track - 0.5 * pod.width_m, gear.leg_height_m - 0.5 * pod.height_m)


def main_leg_lever_m(gear: GearGeometry, pod: PodShape) -> float:
    """How far across the pod the main wheel stands from the pod's lower corner: the push up's lever."""
    return max(abs(c.y_m) for c in gear.contacts if not c.steerable) - 0.5 * pod.width_m


def _wire_term(name: str, count: int, wire_m: float, long_m: float, reynolds_per_m: float) -> DragTerm:
    cd, area = wire_cd(reynolds_per_m * wire_m), count * wire_m * long_m
    return DragTerm(name, cd * area, (cd - WIRE_CD_READ) * area, (cd + WIRE_CD_READ) * area)


def _wheel_term(name: str, count: int, across_m: float, wide_m: float) -> DragTerm:
    area = count * across_m * wide_m
    return DragTerm(name, WHEEL_CD * area, WHEEL_CD * area, WHEEL_CD_HIGH * area)


def _spring_terms(spring: LegSpring, reynolds_per_m: float) -> list[DragTerm]:
    cd = wire_cd(reynolds_per_m * spring.wire_m)
    turns = spring.turns + END_TURNS
    rings = 0.5 * math.pi * cd * spring.coil_m * spring.wire_m * turns  # NOSE_SPRING_BASIS
    solid = SOLID_CD * (spring.coil_m + spring.wire_m) * spring.free_m
    seats = SOLID_CD * spring.seat_m * sum(NOSE_SEATS_M)
    collar = _wire_term("spring collar", 1, COLLAR_ACROSS_M, NOSE_COLLAR_M, reynolds_per_m)
    inside = _wire_term("leg wire", 1, LEG_WIRES_M[0], spring.free_m - PRELOAD_M, reynolds_per_m)
    thick = _wire_term("leg wire", 1, LEG_WIRES_M[-1], spring.free_m - PRELOAD_M, reynolds_per_m)  # NOSE_WIRE_BASIS
    pin = _wire_term("pin", 1, PIN_M, PIN_IN_COIL_M, reynolds_per_m)
    open_share = 1.0 - spring.wire_m * turns / spring.free_m
    in_coil = inside.area_m2 + pin.area_m2
    return [DragTerm("spring coil", min(rings, solid), min(0.5 * rings, solid), solid),
            DragTerm("spring seats", seats, 0.0, seats), collar,
            DragTerm("leg wire and pin in the coil", in_coil, open_share * (inside.low_m2 + pin.low_m2),
                     thick.high_m2 + pin.high_m2)]


def _main_legs(gear: GearGeometry, pod: PodShape, weight_n: float, per_m: float) -> DragTerm:
    """The two leaves (`main_leaf`: the edge's bound and both faces' friction, no lower figure read) or, on a gear
    without them, the wire stand-in (LEG_BASIS)."""
    leaf = gear.main_leaf
    if leaf is None:
        wire = main_leg_wire_m(weight_n, main_leg_lever_m(gear, pod))
        return _wire_term("main legs", 2, wire, main_leg_m(gear, pod), per_m)
    area = 2.0 * sum(main_leaf.leaf_drag_m2(leaf, per_m))
    return DragTerm("main legs", area, area, area)


def gear_drag(gear: GearGeometry, pod: PodShape, mtow_kg: float, speed_ms: float, rho: float,
              mu: float) -> GearDrag:
    """The gear's drag in the open at `speed_ms` in air of `rho` and `mu`; nothing for a gear of kind "none"."""
    if gear.kind == "none":
        return GearDrag(())
    per_m, weight = rho * speed_ms / mu, mtow_kg * G0
    terms = [_main_legs(gear, pod, weight, per_m),
             _wheel_term("main wheels", 2, *main_wheel_m(mtow_kg)),
             _wheel_term("nose wheel", 1, NOSE_WHEEL_DIAMETER_M, NOSE_WHEEL_WIDTH_M)]
    if pod.has_blunt_nose and not pod.is_round:  # the kit's sprung leg (NOSE_WIRE_BASIS), its wire below the collar
        spring = leg_spring(NOSE_MOVING_SHARE * mtow_kg, LANDING_SINK_RATE_FLOOR_MS, NOSE_STATIC_SHARE * weight,
                            DEFAULT_FABRICATION)
        thin = _wire_term("nose leg wire", 1, LEG_WIRES_M[0], NOSE_OPEN_WIRE_M, per_m)
        thick = _wire_term("nose leg wire", 1, LEG_WIRES_M[-1], NOSE_OPEN_WIRE_M, per_m)
        nose = DragTerm("nose leg wire", thin.area_m2, thin.low_m2, thick.high_m2)
        return GearDrag((*terms, nose, *_spring_terms(spring, per_m)))
    nose_m = gear.leg_height_m - 0.5 * pod.height_m + NOSE_AXLE_END_M
    nose = _wire_term("nose leg wire", 1, _leg_wire_m(NOSE_LEG_SHARE * weight, nose_m), nose_m, per_m)
    return GearDrag((*terms, nose))


def sizing_gear_drag_m2(launch: str, gear: GearGeometry, pod: PodShape, mtow_kg: float, speed_ms: float, rho: float,
                        mu: float) -> float:
    """What sizing books: the gear's drag area on a runway aircraft, 0 on any other."""
    return gear_drag(gear, pod, mtow_kg, speed_ms, rho, mu).area_m2 if launch == "runway" else 0.0


def layout_gear_drag_m2(layout: "AircraftLayout", sizing: "SizingOutput", speed_ms: float, rho: float,
                        mu: float) -> float:
    """The same for a laid-out aircraft (the OpenVSP path): the gear of the sized airframe with the layout's own
    propeller and tail, the centre of gravity where sizing puts it, the layout's target static margin ahead of the
    wing's aerodynamic centre (`mass_model.sizing_cg_x_m`): the leaves' stock steps make the gear's drag sensitive to
    it (Task 13f)."""
    from src.tools.sizing.layouts import layout_spec
    from src.tools.gear import PropellerDisc
    from src.tools.sizing.mass_model import as_built_gear
    prop, wing = layout.propeller, layout.wing
    x_cg = wing.x_ac_m - layout_spec(sizing.airframe_layout).static_margin.target * wing.mac_m
    gear = as_built_gear(sizing, x_cg, PropellerDisc(prop.x_m, prop.z_m, prop.diameter_m), layout.tail_point)
    return sizing_gear_drag_m2(sizing.launch_method, gear, layout.pod, sizing.mtow_kg, speed_ms, rho, mu)
