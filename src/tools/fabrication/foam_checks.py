"""EPP foam checks (spec 6.6). New checks (ruling P2: the kit had no plywood bearing check on rib spar holes; the
root-rib pin and socket checks R27/R31-R33 stay as they are). Each returns a `FoamCheck`; `require` turns the first
failure into the readable no-kit (`KitUnavailable`) naming the part and the check. All SI; loads use the settings'
safety factor and limit load factor (`FabricationSettings.safety_factor`, `.n_limit`: 1.5 and 4 by default).

Per foam panel segment (the right-hand panels; the left ones are their mirrors):
- Crush: the limit lift per unit span w(s) bearing on the spar through the channel, over the local member OD d(s):
  SF x w(s) / d(s) <= `epp_panel_crush_allow_pa`, the worst station of the segment. The wing's w is the elliptic
  lift of n_limit x half the weight; a tail panel's the elliptic spread of its R35 load (`tail_panel_load_n`, already
  the limit tail lift: no extra n_limit, as for its spar).
- Bonded length: the segment's limit lift L and pitching moment T go into the spar by bond shear over the channel
  wall (perimeter pi d_ch x the bonded length): SF x (L / A + T / J) <= `epp_bond_shear_allow_pa`, with A the bonded
  area and J its integral times the channel radius (T / (r A) for a uniform channel). The two shears are added as
  magnitudes (conservative). T per unit span is q c^2 (|Cm0| + |Cm_delta| x the maximum control deflection over the
  control-surface span) plus the lift's offset from the spar, at the R30 flight pressure (`flight_q_pa`); Cm0 is the
  airfoil polar's (`aero_model.airfoil_cm0`), Cm_delta thin-airfoil flap theory on the section (2 pi lift slope,
  `wing_stiffness.flap_derivatives`), the deflections the flight model's surface limits (`control_channels`).

Blocks (block density; controller's calls, flagged estimates), the energy method: the kinetic energy 1/2 m v^2 must
be absorbed within the stroke over the contact area without exceeding `epp_block_crush_allow_pa`, i.e. the mean
crush stress E / (A x stroke) is at most the allowable:
- Belly pad: sink BELLY_SINK_MS at the MTOW, stroke PAD_STROKE_FRACTION of the pad thickness, the area the pad
  width x the pad length within that stroke at the belly-landing attitude (`belly_landing.pad_contact_length_m`).
- Nose block: nose-in at the stall speed, stroke NOSE_STROKE_FRACTION of the block's length, over its frontal area
  (taken as the block's mean section, volume / length: its cuts for the pod and the parts above it are in it).
Then the belly-landing clearance (`belly_landing.belly_landing_clearance`): the pad touches first.
"""

import math
from dataclasses import dataclass
from typing import Callable, Final, Iterable, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.belly_landing import (BellyContact, BellyGeometry, Point, belly_landing_clearance,
                                              pad_contact_length_m)
from src.tools.aero_cad.clearance import always_folds_propeller
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import (AILERON_CHORD_FRACTION, AILERON_ETA, FUSELAGE_PROFILE, TAIL_AIRFOIL_NAME,
                                       TAIL_CONTROL_CHORD_FRACTION, TAIL_CONTROL_ETA, AircraftLayout,
                                       PlacedTailSurface, fuselage_radius_at)
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.foam_parts import (BELLY_LABEL, NOSE_LABEL, PAYLOAD_NAME, WING_PANEL_NAME,
                                              channel_diameter_m, member_od_along, panel_spans, profile_stations,
                                              wing_panel_start_m)
from src.tools.fabrication.kit import FoamPart, KitUnavailable
from src.tools.fabrication.tubes import (AC_CHORD_FRACTION, ELLIPTIC_LIFT_FACTOR, HALF_WING_FRACTION, SparPlan,
                                         SparSegment, spar_member_at)
from src.tools.fabrication.wing_parts import panel_planform, panel_start_m, tail_panels
from src.tools.fabrication.wing_stiffness import flap_derivatives
from src.tools.flight_control.control_channels import (AILERON_MAX_RAD, ELEVATOR_MAX_RAD, RUDDER_MAX_RAD,
                                                       RUDDERVATOR_MAX_RAD)
from src.tools.sizing.aero_model import air_properties, airfoil_cm0, reynolds_number
from src.tools.structures.spar_tube import flight_q_pa, tail_panel_load_n
from src.units import G0, MM_PER_M

BELLY_SINK_MS: Final[float] = 1.5  # belly-landing sink speed at the MTOW (controller's call, flagged)
PAD_STROKE_FRACTION: Final[float] = 0.5  # belly pad crush stroke, of its thickness
NOSE_STROKE_FRACTION: Final[float] = 0.5  # nose block crush stroke, of its length
SECTION_LIFT_SLOPE_PER_RAD: Final[float] = 2.0 * math.pi  # thin-airfoil section slope for the flap moment
TAIL_MAX_DEFLECTION_RAD: Final[dict[str, float]] = {"elevator": ELEVATOR_MAX_RAD, "rudder": RUDDER_MAX_RAD,
                                                    "ruddervator": RUDDERVATOR_MAX_RAD}
DEFAULT_TAIL_DEFLECTION_RAD: Final[float] = max(TAIL_MAX_DEFLECTION_RAD.values())  # an unlisted control: the largest
STATION_SAMPLES: Final[int] = 200  # crush: stations sampled per segment (ends included); bond: midpoint strips
PA_PER_MPA: Final[float] = 1e6
CM2_PER_M2: Final[float] = 1e4
SEA_LEVEL_M: Final[float] = 0.0
HALF: Final[float] = 0.5

SpanFunction = Callable[[float], float]


@dataclass(frozen=True)
class FoamCheck:
    """One check's computed value against its allowable (Pa); `where` says where or over what it was found."""

    part: str
    check: str
    value_pa: float
    allowable_pa: float
    where: str = ""

    @property
    def passes(self) -> bool:
        return self.value_pa <= self.allowable_pa

    @property
    def message(self) -> str:
        return (f"{self.part}: {self.check} exceeds {self.allowable_pa / PA_PER_MPA:.3g} MPa "
                f"({self.value_pa / PA_PER_MPA:.3g} MPa{self.where})")


@dataclass(frozen=True)
class PanelLoad:
    """One foam panel segment: its name for messages, the station symbol, its span (panel stations), and its limit
    lift and pitching moment per unit span and spar member OD along it."""

    part: str
    station: str
    ends: tuple[float, float]
    lift_per_span: SpanFunction
    torque_per_span: SpanFunction
    member_od: SpanFunction


@dataclass(frozen=True)
class FoamCheckReport:
    checks: tuple[FoamCheck, ...]
    belly: BellyContact


def require(checks: Iterable[FoamCheck]) -> None:
    """The readable no-kit for the first failing check."""
    failed = next((c for c in checks if not c.passes), None)
    if failed is not None:
        raise KitUnavailable(failed.message)


def require_belly_contact(contact: BellyContact) -> None:
    if contact.strike_message is not None:
        raise KitUnavailable(f"EPP belly landing: {contact.strike_message}")


# ------------------------------------------------------------------------------------------ panels ---
def panel_crush_check(panel: PanelLoad, settings: FabricationSettings) -> FoamCheck:
    """SF x w(s) / d(s) at the segment's worst station against the panel crush allowable."""
    s0, s1 = panel.ends
    stations = [s0 + (s1 - s0) * k / STATION_SAMPLES for k in range(STATION_SAMPLES + 1)]
    value, at = max((settings.safety_factor * panel.lift_per_span(s) / panel.member_od(s), s) for s in stations)
    return FoamCheck(panel.part, "foam crush at the spar channel", value, settings.epp_panel_crush_allow_pa,
                     f" at {panel.station} = {at:.2f} m")


def bond_length_check(panel: PanelLoad, settings: FabricationSettings) -> FoamCheck:
    """SF x (L / A + T / J) over the segment's channel wall against the bond shear allowable."""
    s0, s1 = panel.ends
    step = (s1 - s0) / STATION_SAMPLES
    lift = torque = area = polar = 0.0
    for k in range(STATION_SAMPLES):
        s = s0 + (k + HALF) * step
        d_ch = channel_diameter_m(panel.member_od(s), settings)
        lift += panel.lift_per_span(s) * step
        torque += panel.torque_per_span(s) * step
        area += math.pi * d_ch * step
        polar += math.pi * d_ch * HALF * d_ch * step
    value = settings.safety_factor * (lift / area + torque / polar)
    return FoamCheck(panel.part, "bond shear over the bonded length (lift and pitching moment)", value,
                     settings.epp_bond_shear_allow_pa, f" over {s1 - s0:.2f} m of channel")


def elliptic_lift(total_n: float, semi_span_m: float) -> SpanFunction:
    """Elliptic lift per unit span of `total_n` over a panel of `semi_span_m` from its root line."""
    def lift(s_m: float) -> float:
        return ELLIPTIC_LIFT_FACTOR * total_n / semi_span_m * math.sqrt(max(1.0 - (s_m / semi_span_m) ** 2, 0.0))
    return lift


def _cm0(airfoil: str, speed_ms: float, chord_m: float) -> float:
    rho, mu = air_properties(SEA_LEVEL_M)
    return airfoil_cm0(airfoil, reynolds_number(rho, speed_ms, chord_m, mu))


def _section_moment(q_pa: float, chord_at: SpanFunction, cm0: float, flap_chord_fraction: float,
                    deflection_rad: float, control_m: tuple[float, float]) -> SpanFunction:
    """q c^2 (|Cm0| + |Cm_delta| x deflection inside the control span) per unit span."""
    _, cm_delta = flap_derivatives(flap_chord_fraction, SECTION_LIFT_SLOPE_PER_RAD)

    def moment(s_m: float) -> float:
        flap = abs(cm_delta) * deflection_rad if control_m[0] <= s_m <= control_m[1] else 0.0
        return q_pa * chord_at(s_m) ** 2 * (abs(cm0) + flap)
    return moment


def _with_lift_offset(moment: SpanFunction, lift: SpanFunction, chord_at: SpanFunction) -> SpanFunction:
    """The pitching moment plus the lift's offset from the spar (zero with the spar on the aerodynamic centre)."""
    offset = abs(SPAR_CHORD_STATION - AC_CHORD_FRACTION)

    def torque(s_m: float) -> float:
        return moment(s_m) + lift(s_m) * offset * chord_at(s_m)
    return torque


def _speed_ms(sizing: SizingOutput) -> float:
    return sizing.v_cruise_ms if sizing.v_cruise_ms is not None else sizing.v_loiter_ms


def wing_pitching_moment(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                         with_deflection: bool = True) -> SpanFunction:
    """The wing's limit pitching moment per unit span about the quarter chord: Cm0 plus full aileron throw."""
    wing = layout.wing
    q = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, settings)
    cm0 = _cm0(sizing.airfoil, _speed_ms(sizing), wing.mac_m)
    aileron = (AILERON_ETA[0] * wing.semi_span_m, AILERON_ETA[1] * wing.semi_span_m)
    return _section_moment(q, wing.chord_at, cm0, AILERON_CHORD_FRACTION,
                           AILERON_MAX_RAD if with_deflection else 0.0, aileron)


def wing_panel_loads(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                     settings: FabricationSettings) -> list[PanelLoad]:
    """The right wing's foam segments (as `foam_parts` splits them) with their limit loads and spar member OD."""
    wing = layout.wing
    lift = elliptic_lift(settings.n_limit * sizing.mtow_kg * G0 * HALF_WING_FRACTION, wing.semi_span_m)
    torque = _with_lift_offset(wing_pitching_moment(sizing, layout, settings), lift, wing.chord_at)

    def member_od(y_m: float) -> float:
        return spar_member_at(spar, y_m).od_m
    spans = panel_spans(wing_panel_start_m(spar, settings), wing.semi_span_m, settings.epp_max_panel_length_m)
    return [PanelLoad(f"EPP wing panel FP-{WING_PANEL_NAME}{k + 1}", "y", ends, lift, torque, member_od)
            for k, ends in enumerate(spans)]


def _tail_surface_loads(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                        members: Sequence[SparSegment], settings: FabricationSettings) -> list[PanelLoad]:
    plan, panels = panel_planform(surface), tail_panels(surface)
    lift = elliptic_lift(tail_panel_load_n(plan.area_m2 / len(panels), sizing.v_stall_ms, sizing.v_loiter_ms,
                                           settings), plan.semi_span_m)
    q = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, settings)
    cm0 = _cm0(TAIL_AIRFOIL_NAME, _speed_ms(sizing), HALF * (plan.root_chord_m + plan.tip_chord_m))
    deflection = TAIL_MAX_DEFLECTION_RAD.get(surface.control, DEFAULT_TAIL_DEFLECTION_RAD)
    control = (TAIL_CONTROL_ETA[0] * plan.semi_span_m, TAIL_CONTROL_ETA[1] * plan.semi_span_m)
    moment = _section_moment(q, plan.chord_at, cm0, TAIL_CONTROL_CHORD_FRACTION, deflection, control)
    torque = _with_lift_offset(moment, lift, plan.chord_at)
    spans = panel_spans(panel_start_m(layout, surface, settings), plan.semi_span_m, settings.epp_max_panel_length_m)
    name = panels[0][1]
    return [PanelLoad(f"EPP tail panel FP-{name}{k + 1}", "s", ends, lift, torque, member_od_along(members))
            for k, ends in enumerate(spans)]


def tail_panel_loads(sizing: SizingOutput, layout: AircraftLayout, tail_members: Mapping[str, Sequence[SparSegment]],
                     settings: FabricationSettings) -> list[PanelLoad]:
    """Each tail surface's right (or only) foam segments with their limit loads and spar member OD."""
    return [load for surface in layout.tail_surfaces
            for load in _tail_surface_loads(sizing, layout, surface, tail_members[surface.name], settings)]


# ------------------------------------------------------------------------------------------ blocks ---
def _energy_stress_pa(mass_kg: float, speed_ms: float, area_m2: float, stroke_m: float) -> float:
    return HALF * mass_kg * speed_ms**2 / (area_m2 * stroke_m)


def _energy_where(area_m2: float, stroke_m: float) -> str:
    return f" over {area_m2 * CM2_PER_M2:.0f} cm² and a {stroke_m * MM_PER_M:.1f} mm stroke"


def belly_pad_energy_check(mass_kg: float, pad_line: Sequence[Point], pad_width_m: float, thickness_m: float,
                           settings: FabricationSettings) -> FoamCheck:
    """1/2 m BELLY_SINK_MS^2 over the contact patch within the stroke, at the belly-landing attitude."""
    stroke = PAD_STROKE_FRACTION * thickness_m
    area = pad_width_m * pad_contact_length_m(pad_line, stroke)
    return FoamCheck(f"EPP belly pad {BELLY_LABEL}", "belly-landing crush",
                     _energy_stress_pa(mass_kg, BELLY_SINK_MS, area, stroke), settings.epp_block_crush_allow_pa,
                     _energy_where(area, stroke))


def nose_block_energy_check(mass_kg: float, stall_speed_ms: float, frontal_area_m2: float, length_m: float,
                            settings: FabricationSettings) -> FoamCheck:
    """1/2 m V_stall^2 over the frontal area within NOSE_STROKE_FRACTION of the block's length."""
    stroke = NOSE_STROKE_FRACTION * length_m
    return FoamCheck(f"EPP nose block {NOSE_LABEL}", "nose-in crush at the stall speed",
                     _energy_stress_pa(mass_kg, stall_speed_ms, frontal_area_m2, stroke),
                     settings.epp_block_crush_allow_pa, _energy_where(frontal_area_m2, stroke))


def _foam_part(foam: Sequence[FoamPart], label: str) -> FoamPart:
    part = next((p for p in foam if p.label == label), None)
    if part is None:
        raise KitUnavailable(f"EPP foam checks: the kit has no {label}")
    return part


def pad_line(layout: AircraftLayout, pad: FoamPart, thickness_m: float) -> tuple[Point, ...]:
    """The belly pad's bottom line (side view): the pod skin's bottom offset by the pad thickness, fore to aft."""
    box = pad.solid.bounding_box()
    xs = profile_stations(layout, box.min.X, box.max.X)
    return tuple((x, -(fuselage_radius_at(layout, x) + thickness_m)) for x in xs)


def _tail_points(surface: PlacedTailSurface) -> list[Point]:
    """Root and tip, leading and trailing edge, of a tail surface (a fin's tip is above its root)."""
    plan = surface.planform
    z_tip = plan.z_root_m + plan.semi_span_m * math.sin(math.radians(surface.dihedral_deg))
    x_tip = plan.x_le_root_m + plan.semi_span_m * math.tan(math.radians(plan.sweep_deg))
    return [(plan.x_le_root_m, plan.z_root_m), (plan.x_le_root_m + plan.root_chord_m, plan.z_root_m),
            (x_tip, z_tip), (x_tip + plan.tip_chord_m, z_tip)]


def _turret(components: Sequence[PlacedComponent]) -> tuple[Point, ...]:
    gimbal = next((c for c in components if c.name == PAYLOAD_NAME), None)
    if gimbal is None:
        raise KitUnavailable("EPP belly landing: no gimbal payload placed")
    low = gimbal.center_m[2] - HALF * gimbal.size_m[2]
    return ((gimbal.x_min, low), (gimbal.x_max, low))


def belly_geometry(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   line: tuple[Point, ...]) -> BellyGeometry:
    """The side-view strike candidates of the layout (`belly_landing.BellyGeometry`) around the pad line."""
    length, radius, pad_end = layout.fuselage_length_m, HALF * layout.fuselage_diameter_m, line[-1][0]
    pod = [(f * length, -d * radius) for f, d in FUSELAGE_PROFILE if f * length > pad_end] + [(length, 0.0)]
    booms = [(x, b.z_m - HALF * b.diameter_m) for b in layout.tail_booms for x in (b.x_start_m, b.x_end_m)]
    prop = layout.propeller
    tip: Optional[Point] = (prop.x_m, prop.z_m - HALF * prop.diameter_m) if prop.diameter_m > 0.0 else None
    return BellyGeometry(pad=line, turret=_turret(components),
                         tail=tuple(p for s in layout.tail_surfaces for p in _tail_points(s)),
                         tail_booms=tuple(booms), pod=tuple(pod), prop_tip=tip,
                         prop_folds=always_folds_propeller(prop, sizing.launch_method, epp_wing=True))


def foam_check_report(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                      tail_members: Mapping[str, Sequence[SparSegment]], foam: Sequence[FoamPart],
                      components: Sequence[PlacedComponent], settings: FabricationSettings) -> FoamCheckReport:
    """Every foam check of an EPP kit and its belly-landing contact (module docstring)."""
    panels = [*wing_panel_loads(sizing, layout, spar, settings),
              *tail_panel_loads(sizing, layout, tail_members, settings)]
    pad, nose = _foam_part(foam, BELLY_LABEL), _foam_part(foam, NOSE_LABEL)
    thickness = settings.epp_belly_pad_thickness_m
    line = pad_line(layout, pad, thickness)
    nose_length = nose.solid.bounding_box().size.X
    checks = (*(panel_crush_check(p, settings) for p in panels), *(bond_length_check(p, settings) for p in panels),
              belly_pad_energy_check(sizing.mtow_kg, line, pad.root_chord_m, thickness, settings),
              nose_block_energy_check(sizing.mtow_kg, sizing.v_stall_ms, nose.solid.volume / nose_length, nose_length,
                                      settings))
    return FoamCheckReport(checks, belly_landing_clearance(belly_geometry(sizing, layout, components, line)))


def check_foam(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
               tail_members: Mapping[str, Sequence[SparSegment]], foam: Sequence[FoamPart],
               components: Sequence[PlacedComponent], settings: FabricationSettings) -> FoamCheckReport:
    """`foam_check_report`, refused readably (`KitUnavailable`) at the first failing check or belly strike."""
    report = foam_check_report(sizing, layout, spar, tail_members, foam, components, settings)
    require(report.checks)
    require_belly_contact(report.belly)
    return report
