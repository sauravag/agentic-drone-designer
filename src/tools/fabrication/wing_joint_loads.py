"""The wing's limit loads where it meets the pod (SI), for the side plates' check (`side_plate_tabs`).

A `JointCase` holds both wings' load on the spar's axis at the centreline. The spar's sleeve crosses the pod there and
gives the load to the two side plates. The cases (`joint_cases`), all of them limit loads:
- lift and download: both wings at the loads the wing box takes (`tubes.plate_loads`: manoeuvre, gust, hover), with both
  wings' root torque. At the angle of attack of the stall the lift leans forward along the pod; the wing's drag points
  the other way and is smaller;
- unsymmetrical lift: 100 % of one wing's lift and UNSYMMETRICAL_WING_LOAD_FRACTION of the other's, so a quarter of the
  wing's centre moment rolls the joint, and its forward lean yaws it. The rule asks for this in the manoeuvre
  (condition A) alone; taking it on the gust's moment as well is deliberately conservative;
- lateral gust: the tail's side load, larger of its gust and its full deflection (`tail_boom`), in level flight. The
  joint passes on the wing's share of the sideways and the yawing inertia (`yaw_inertia`);
- wingtip touching, a stand-in (WINGTIP_BASIS);
- belly landing, for EPP designs: the wing's inertia while the belly pad crushes (`foam_impact`), with friction. A flat
  pod's at the peak times WING_RESPONSE; a round pod's at the mean over the booked stroke, as it always was;
- hover, with lift rotors: a rotor out while the other three give full thrust, and full roll and full pitch command (two
  rotors at full thrust, two at none), from the rotors' own positions. No kit design carries a cruise motor on its wing;
  one that does needs its thrust here.
"""

import math
from dataclasses import dataclass
from typing import Final, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import epp_kit
from src.tools.fabrication.load_case_basis import (GROUND_FRICTION_COEFFICIENT, LANDING_WING_LIFT_FRACTION,
                                                   UNSYMMETRICAL_WING_LOAD_FRACTION)
from src.tools.fabrication.spar_choice import kit_spar_torsion
from src.tools.fabrication.tail_boom import tail_panel_count, tail_panel_load_n
from src.tools.fabrication.tubes import SparPlan, plate_loads, root_torque_nm
from src.tools.fabrication.wing_parts import socket_axis_m
from src.tools.fabrication.yaw_inertia import wing_shares, yaw_gyration
from src.tools.sizing.aero_model import helmbold_lift_slope
from src.tools.structures.foam_impact import BELLY_SINK_MS, PAD_STROKE_FRACTION, flat_peak_ms2
from src.units import G0

WINGS: Final[int] = 2
WING_RESPONSE: Final[float] = 0.5
WING_RESPONSE_BASIS: Final[str] = (
    "our own estimate, 2026-12-24, from no source: how much of a belly landing's peak a bending wing passes on to its "
    "joint. The review's beam model of g1_epp_hand's wing has its first bending at about 7 Hz; against a push of about 9 "
    "ms it gave 0.3 to 0.5 of the load of a stiff wing. The upper figure is used")
WINGTIP_BASIS: Final[str] = (
    "stand-in, 2026-12-23: the app has no wingtip landing case and no source for one was found. With two thirds of the "
    "weight still on the wing (LANDING_WING_LIFT_FRACTION, 14 CFR 23.473(e)), the other third rests on one wingtip, "
    "which drags at GROUND_FRICTION_COEFFICIENT. Both figures are sourced; putting them together at the tip is ours")


@dataclass(frozen=True)
class JointCase:
    """One limit load of both wings on the joint: the lift (negative: down), the loads along and across the pod, and the
    moments about the spar's axis (torque) and about the pod's axis (roll) and the vertical (yaw) at the centreline."""

    name: str
    lift_n: float
    torque_nm: float
    roll_nm: float
    fore_aft_n: float = 0.0
    side_n: float = 0.0
    yaw_nm: float = 0.0

    def __post_init__(self) -> None:
        if not all(map(math.isfinite, (self.lift_n, self.torque_nm, self.roll_nm, self.fore_aft_n, self.side_n,
                                       self.yaw_nm))):
            raise ValueError(f"the wing joint's {self.name} case needs finite loads: {self}")


def _hover_cases(layout: AircraftLayout, thrust_n: float, axis_x_m: float) -> tuple[JointCase, ...]:
    """The hover cases from the rotors that give full thrust; none without lift rotors."""
    rotors = layout.rotor_positions
    if not rotors:
        return ()

    def case(name: str, running: Sequence[tuple[float, float, float]]) -> JointCase:
        return JointCase(f"hover, {name}", thrust_n * len(running),
                         thrust_n * abs(sum(x - axis_x_m for x, _, _ in running)),
                         thrust_n * abs(sum(y for _, y, _ in running)))
    centre_x = sum(x for x, _, _ in rotors) / len(rotors)
    fore, aft = [r for r in rotors if r[0] < centre_x], [r for r in rotors if r[0] >= centre_x]
    one_out = [case("one rotor out", [r for r in rotors if r is not lost]) for lost in rotors]
    pitching = [case("full pitch", pair) for pair in (fore, aft)]
    return (max(one_out, key=lambda c: c.torque_nm), case("full roll", [r for r in rotors if r[1] > 0.0]),
            max(pitching, key=lambda c: c.torque_nm))


def _lateral_gust(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> tuple[float, float]:
    """(sideways force, yawing moment) the joint passes on to the wing's inertia when the tail takes its side load."""
    side_n, yaw_nm = 0.0, 0.0
    for surface in layout.tail_surfaces:
        lateral: float = abs(math.sin(math.radians(surface.dihedral_deg)))
        load_n: float = tail_panel_count(surface) * tail_panel_load_n(sizing, layout, surface, settings) * lateral
        gyration = yaw_gyration(sizing, layout, surface)
        arm_m: float = sizing.tail_arm_m if gyration is None else gyration.arm_m
        side_n, yaw_nm = side_n + load_n, yaw_nm + load_n * arm_m
    mass_share, inertia_share = wing_shares(sizing, layout)
    return side_n * mass_share, yaw_nm * inertia_share


def _belly_deceleration_ms2(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> float:
    """A round pod: the mean deceleration while the booked belly pad crushes by its stroke, gravity added. A flat one:
    the peak on its runners, as far as the wing passes it on."""
    if not layout.pod.is_round:
        return WING_RESPONSE * flat_peak_ms2(sizing.mtow_kg, settings.epp_block_crush_allow_pa) + G0
    stroke_m: float = PAD_STROKE_FRACTION * epp_kit.booked_block_sizes(sizing).pad_thickness_m
    return BELLY_SINK_MS**2 / (2.0 * stroke_m) + G0


def joint_cases(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                settings: FabricationSettings) -> tuple[JointCase, ...]:
    """The joint's limit load cases (module docstring). `torque_nm` is both wings' root torque alone; in hover it is the
    rotors' own moment about the spar's axis."""
    loads, weight_n = plate_loads(sizing, settings), sizing.mtow_kg * G0
    torque_nm: float = WINGS * root_torque_nm(  # in flight: no boom station, so no hover torque on top of a gust
        sizing.mtow_kg, layout.wing.semi_span_m, spar.joint_y_m, None, kit_spar_torsion(sizing, layout, settings),
        settings)
    lean: float = math.sin(sizing.cl_max / helmbold_lift_slope(sizing.aspect_ratio))  # from the zero-lift angle

    def flight(name: str, lift_n: float, roll_nm: float = 0.0) -> JointCase:
        return JointCase(name, lift_n, torque_nm, roll_nm, fore_aft_n=abs(lift_n) * lean, yaw_nm=roll_nm * lean)

    def lateral_gust() -> JointCase:
        side_n, yaw_nm = _lateral_gust(sizing, layout, settings)
        return JointCase("lateral gust", weight_n, torque_nm, 0.0, side_n=side_n, yaw_nm=yaw_nm)

    def wingtip() -> JointCase:
        on_tip_n: float = (1.0 - LANDING_WING_LIFT_FRACTION) * weight_n
        drag_n: float = GROUND_FRICTION_COEFFICIENT * on_tip_n
        return JointCase("wingtip touching", weight_n, torque_nm, on_tip_n * layout.wing.semi_span_m,
                         fore_aft_n=drag_n, yaw_nm=drag_n * layout.wing.semi_span_m)

    def belly_landing() -> tuple[JointCase, ...]:
        if not epp_kit.is_epp(sizing):
            return ()
        wings_kg: float = wing_shares(sizing, layout)[0] * sizing.mtow_kg
        down_n: float = wings_kg * _belly_deceleration_ms2(sizing, layout, settings)
        return (JointCase("belly landing", -down_n, 0.0, 0.0, fore_aft_n=GROUND_FRICTION_COEFFICIENT * down_n),)
    return (flight("lift", WINGS * loads.shear_n), flight("download", -WINGS * loads.down_n),
            flight("unsymmetrical lift", (1.0 + UNSYMMETRICAL_WING_LOAD_FRACTION) * loads.shear_n,
                   (1.0 - UNSYMMETRICAL_WING_LOAD_FRACTION) * spar.centre_moment_nm),
            lateral_gust(), wingtip(), *belly_landing(),
            *_hover_cases(layout, sizing.vtol_thrust_per_motor_n, socket_axis_m(layout, 0.0)[0]))
