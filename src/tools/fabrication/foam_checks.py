"""EPP foam checks (spec 6.6). New checks (ruling P2: the kit had no plywood bearing check on rib spar holes; the
root-rib pin and socket checks R27/R31-R33 stay as they are). Each returns a `FoamCheck`; `require` turns the first
failure into the readable no-kit (`KitUnavailable`) naming the part and the check. All SI; loads use the settings'
safety factor and limit load factor (`FabricationSettings.safety_factor`, `.n_limit`: 1.5 and 4 by default).

Per foam panel segment (the right-hand panels; the left ones are their mirrors), at each load case (`PanelLoad.case`;
Task 8 of the gust-flutter plan: the gust load goes to the structure that already carries the manoeuvre load):
- The wing at the manoeuvre case: the elliptic lift of n_limit x half the weight, the torque at the R30 flight q; and
  at each wing gust case (`tubes.design_gust_cases`: CS-VLA 341 at V_C and V_Cmax, at the design's gust rating when
  it has one): the elliptic lift of n_gust x half the weight, the torque at the case's own q with Cm0 at the case's
  speed (Cm0 and full aileron, as the manoeuvre case, which takes Cm0 at cruise). A failing check names its gust case
  ("... at the V_C gust").
- A tail panel once, at its spar's design load: the larger of R35 (already the limit tail lift: no extra n_limit) and
  its CS-VLA 425/443 gust load over the same wing gust cases, from the helper the spar is booked with
  (`epp_mass.tail_panel_case_loads`: sizing's tail surface, K_gt at its upper bound), named by the case that sets it
  (R35 on a tie); its pitching moment at that case's q and Cm0 at its speed (the R30 flight q and cruise for R35).
- Crush: the limit lift per unit span w(s) bearing on the spar through the channel, over the local member OD d(s):
  SF x w(s) / d(s) <= `epp_panel_crush_allow_pa`, the worst station of the segment.
- Bonded length: the segment's limit lift L and pitching moment T go into the spar by bond shear over the channel
  wall (perimeter pi d_ch x the bonded length): SF x (L / A + T / J) <= `epp_bond_shear_allow_pa`, with A the bonded
  area and J its integral times the channel radius (T / (r A) for a uniform channel). The two shears are added as
  magnitudes (conservative). T per unit span is q c^2 (|Cm0| + |Cm_delta| x the maximum control deflection over the
  control-surface span) plus the lift's offset from the spar, at the R30 flight pressure (`flight_q_pa`); Cm0 is the
  airfoil polar's (`aero_model.airfoil_cm0`), Cm_delta thin-airfoil flap theory on the section (2 pi lift slope,
  `wing_stiffness.flap_derivatives`), the deflections the flight model's surface limits (`control_channels`).

Blocks (block density; controller's calls, flagged estimates) by the energy method of `structures.foam_impact`,
which sizing books with too: the impact energy must be absorbed by crushing foam at no more than
`epp_block_crush_allow_pa`, so the mean crush stress E / V_crushed (V_crushed the integral of the contact area over
the stroke) is checked against it. The settings' pad thickness and nose length are minimums, stepped up until these
pass (to named caps; nothing passing is a readable no-kit naming the block, the cap and the limiting check):
- Belly pad (`pad_thickness_m`, analytic: its bottom line is the pod profile offset by the thickness): sink
  BELLY_SINK_MS at the MTOW, stroke PAD_STROKE_FRACTION of the thickness over the pad's real contact patch at
  the belly-landing attitude; and the belly-landing clearances taken with the pad crushed by that stroke (the pad
  touches first; an external payload's turret, the propeller tip unless it folds, the tail, the booms and the pod
  skin aft clear).
- Nose block (`nose_failure`, run on each built block by `foam_parts.foam_blocks`): nose-in at the stall speed as a
  true airspeed at the take-off site (`foam_impact.nose_speed_ms`), stroke NOSE_STROKE_FRACTION of the length
  built, V_crushed the block's own foam in that first stroke (`foam_parts.front_slice_volume_m3`).
"""

import math
from dataclasses import dataclass
from typing import Callable, Final, Iterable, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.belly_landing import (POD_NAME, TURRET_NAME, BellyContact, BellyGeometry, Hole, Point,
                                             belly_landing_clearance)
from src.tools.aero_cad.clearance import always_folds_propeller
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import (AILERON_CHORD_FRACTION, AILERON_ETA, TAIL_AIRFOIL_NAME,
                                       TAIL_CONTROL_CHORD_FRACTION, TAIL_CONTROL_ETA, AircraftLayout,
                                       PlacedTailSurface)
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.foam_parts import (BELLY_LABEL, NOSE_LABEL, WING_PANEL_NAME, NoseFailure, belly_pad_span_m,
                                              channel_diameter_m, external_payload_of, front_slice_volume_m3,
                                              member_od_along, nose_bay_m, panel_spans, wing_panel_start_m)
from src.tools.fabrication.belly_window import belly_windows, pad_holes
from src.tools.fabrication.kit import FoamPart, KitPart, KitUnavailable, TubePart, part_solid, tube_solid
from src.tools.fabrication.tubes import (AC_CHORD_FRACTION, ELLIPTIC_LIFT_FACTOR, HALF_WING_FRACTION, SparPlan,
                                         SparSegment, design_gust_cases, spar_member_at)
from src.tools.fabrication.tail_parts import panel_planform, panel_start_m, tail_panels
from src.tools.fabrication.aileron_load import wing_aileron_load
from src.tools.fabrication.manoeuvre_speed import V_D_DEFLECTION_FRACTION, dynamic_pressure_pa
from src.tools.fabrication.wing_stiffness import SECTION_LIFT_SLOPE_PER_RAD, flap_derivatives  # noqa: F401
from src.tools.flight_control.control_channels import (AILERON_MAX_RAD, ELEVATOR_MAX_RAD, RUDDER_MAX_RAD,
                                                       RUDDERVATOR_MAX_RAD)
from src.tools.sizing.aero_model import air_properties, airfoil_cm0, reynolds_number
from src.tools.structures.foam_impact import (  # noqa: F401 (BELLY_SINK_MS re-exported for the checks' readers)
    BELLY_SINK_MS, NOSE_STROKE_FRACTION, PAD_MAX_THICKNESS_M, PAD_STROKE_FRACTION, PAD_THICKNESS_STEP_M,
    belly_pad_cap_m, crush_stress_pa, flat_runner_length_m, impact_energy_j, nose_speed_ms, pad_crush_stress_pa,
    pad_width_m, pod_bottom, runner_crush_stress_pa, runner_line, stepped_size)
from src.tools.sizing.epp_mass import tail_panel_case_loads
from src.tools.structures.gust_basis import design_speeds
from src.tools.structures.gust_loads import WingGustCase
from src.tools.structures.spar_tube import flight_q_pa
from src.units import G0, MM_PER_M

TAIL_MAX_DEFLECTION_RAD: Final[dict[str, float]] = {"elevator": ELEVATOR_MAX_RAD, "rudder": RUDDER_MAX_RAD,
                                                    "ruddervator": RUDDERVATOR_MAX_RAD}
DEFAULT_TAIL_DEFLECTION_RAD: Final[float] = max(TAIL_MAX_DEFLECTION_RAD.values())  # an unlisted control: the largest
BREAK_OFFSET_M: Final[float] = 1e-6  # past FIT_EPS_M, so the outboard member is the one read at a step
STATION_SAMPLES: Final[int] = 200  # crush: stations sampled per segment (ends included); bond: midpoint strips
PA_PER_MPA: Final[float] = 1e6
CM3_PER_M3: Final[float] = 1e6
MANOEUVRE_CASE: Final[str] = "manoeuvre"  # n_limit at the R30 flight q: the checks as they were before the gust

Hanging = tuple[tuple[str, tuple[Point, ...]], ...]  # by label, their lowest edges in the side view
UNDER_THE_POD: Final[frozenset[str]] = frozenset({TURRET_NAME, POD_NAME})


class BellyTailStrike(KitUnavailable):
    """What a flat pod carries behind it touches the ground before the belly pad has crushed. The pod search must not
    answer that with a fatter pod: the tail arm is too long for this pod."""

    grows = None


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
    """One foam panel segment at one load case: its name for messages, the station symbol, its span (panel stations),
    and its limit lift and pitching moment per unit span and spar member OD along it."""

    part: str
    station: str
    ends: tuple[float, float]
    lift_per_span: SpanFunction
    torque_per_span: SpanFunction
    member_od: SpanFunction
    member_breaks: tuple[float, ...] = ()  # stations where the spar member steps down (its OD drops outboard)
    case: str = MANOEUVRE_CASE  # the load case (`gust_case_name` for a gust case)

    @property
    def case_note(self) -> str:
        """The case for a check's message: empty at the manoeuvre case (its messages read as before)."""
        return "" if self.case == MANOEUVRE_CASE else f" at the {self.case}"


@dataclass(frozen=True)
class FoamCheckReport:
    """Every check, the belly-landing contact with the pad crushed by its stroke, and the block sizes chosen."""

    checks: tuple[FoamCheck, ...]
    belly: BellyContact
    pad_thickness_m: float
    nose_length_m: float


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
    # The peak sits just outboard of a member step (smaller OD), which uniform samples can miss.
    stations += [b + BREAK_OFFSET_M for b in panel.member_breaks if s0 <= b + BREAK_OFFSET_M <= s1]
    value, at = max((settings.safety_factor * panel.lift_per_span(s) / panel.member_od(s), s) for s in stations)
    return FoamCheck(panel.part, "foam crush at the spar channel", value, settings.epp_panel_crush_allow_pa,
                     f" at {panel.station} = {at:.2f} m{panel.case_note}")


def bond_length_check(panel: PanelLoad, settings: FabricationSettings) -> FoamCheck:
    """SF x (L / A + T / J) over the segment's channel wall against the bond shear allowable."""
    s0, s1 = panel.ends
    step = (s1 - s0) / STATION_SAMPLES
    lift = torque = area = polar = 0.0
    for k in range(STATION_SAMPLES):
        s = s0 + (k + 0.5) * step
        d_ch = channel_diameter_m(panel.member_od(s), settings)
        lift += panel.lift_per_span(s) * step
        torque += panel.torque_per_span(s) * step
        area += math.pi * d_ch * step
        polar += math.pi * d_ch * d_ch / 2.0 * step
    value = settings.safety_factor * (lift / area + torque / polar)
    return FoamCheck(panel.part, "bond shear over the bonded length (lift and pitching moment)", value,
                     settings.epp_bond_shear_allow_pa, f" over {s1 - s0:.2f} m of channel{panel.case_note}")


def elliptic_lift(total_n: float, semi_span_m: float) -> SpanFunction:
    """Elliptic lift per unit span of `total_n` over a panel of `semi_span_m` from its root line."""
    def lift(s_m: float) -> float:
        return ELLIPTIC_LIFT_FACTOR * total_n / semi_span_m * math.sqrt(max(1.0 - (s_m / semi_span_m) ** 2, 0.0))
    return lift


def _cm0(airfoil: str, speed_ms: float, chord_m: float) -> float:
    rho, mu = air_properties(0.0)  # sea level
    return airfoil_cm0(airfoil, reynolds_number(rho, speed_ms, chord_m, mu))


def _section_moment(q_pa: float, chord_at: SpanFunction, cm0: float, flap_chord_fraction: float,
                    deflection_rad: float, control_m: tuple[float, float],
                    control_q_pa: Optional[float] = None) -> SpanFunction:
    """q c^2 |Cm0| + q_control c^2 |Cm_delta| x deflection inside the control span, per unit span (`control_q_pa`
    None: `q_pa`)."""
    _, cm_delta = flap_derivatives(flap_chord_fraction, SECTION_LIFT_SLOPE_PER_RAD)
    flap_q = q_pa if control_q_pa is None else control_q_pa

    def moment(s_m: float) -> float:
        flap = flap_q * abs(cm_delta) * deflection_rad if control_m[0] <= s_m <= control_m[1] else 0.0
        return chord_at(s_m) ** 2 * (q_pa * abs(cm0) + flap)
    return moment


def _with_lift_offset(moment: SpanFunction, lift: SpanFunction, chord_at: SpanFunction) -> SpanFunction:
    """The pitching moment plus the lift's offset from the spar (zero with the spar on the aerodynamic centre)."""
    offset = abs(SPAR_CHORD_STATION - AC_CHORD_FRACTION)

    def torque(s_m: float) -> float:
        return moment(s_m) + lift(s_m) * offset * chord_at(s_m)
    return torque


def _speed_ms(sizing: SizingOutput) -> float:
    return sizing.v_cruise_ms if sizing.v_cruise_ms is not None else sizing.v_loiter_ms


def gust_case_name(case: WingGustCase) -> str:
    """A gust case's name in `PanelLoad.case` and the checks' messages: "V_C gust", "V_Cmax gust"."""
    return f"{case.label} gust"


def _wing_moment(sizing: SizingOutput, layout: AircraftLayout, q_pa: float, with_deflection: bool,
                 speed_ms: Optional[float] = None, control_q_pa: Optional[float] = None) -> SpanFunction:
    """The wing's pitching moment per unit span at `q_pa` (the aileron's at `control_q_pa`, None: `q_pa`), Cm0 at
    `speed_ms`'s Reynolds number (None: cruise)."""
    wing = layout.wing
    cm0 = _cm0(sizing.airfoil, _speed_ms(sizing) if speed_ms is None else speed_ms, wing.mac_m)
    aileron = (AILERON_ETA[0] * wing.semi_span_m, AILERON_ETA[1] * wing.semi_span_m)
    return _section_moment(q_pa, wing.chord_at, cm0, AILERON_CHORD_FRACTION,
                           AILERON_MAX_RAD if with_deflection else 0.0, aileron, control_q_pa)


def wing_pitching_moment(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                         with_deflection: bool = True) -> SpanFunction:
    """The wing's limit pitching moment per unit span about the quarter chord: Cm0 at the R30 flight q, plus the
    aileron's full throw at its control pressure (`aileron_load`: the flight q, or a third of the throw at V_D)."""
    aileron_q = wing_aileron_load(layout.wing.semi_span_m, sizing.v_stall_ms, sizing.v_loiter_ms, settings,
                                  sizing.v_cruise_ms).q_pa
    return _wing_moment(sizing, layout, flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, settings,
                                                    sizing.v_cruise_ms), with_deflection, control_q_pa=aileron_q)


def _wing_case_loads(sizing: SizingOutput, layout: AircraftLayout,
                     settings: FabricationSettings) -> list[tuple[str, SpanFunction, SpanFunction]]:
    """(case, lift, torque) per unit span of the wing: the manoeuvre case, then each wing gust case (the elliptic lift
    of n_gust x W / 2, the pitching moment at the case's q with Cm0 at its speed; none for a record without a cruise
    speed)."""
    wing, half_weight = layout.wing, sizing.mtow_kg * G0 * HALF_WING_FRACTION
    lift = elliptic_lift(settings.n_limit * half_weight, wing.semi_span_m)
    loads = [(MANOEUVRE_CASE, lift,
              _with_lift_offset(wing_pitching_moment(sizing, layout, settings), lift, wing.chord_at))]
    for case in design_gust_cases(sizing):
        gust_lift = elliptic_lift(case.bending_load_factor * half_weight, wing.semi_span_m)  # up or down, larger
        moment = _wing_moment(sizing, layout, case.q_pa, with_deflection=True, speed_ms=case.speed_ms)
        loads.append((gust_case_name(case), gust_lift, _with_lift_offset(moment, gust_lift, wing.chord_at)))
    return loads


def wing_panel_loads(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                     settings: FabricationSettings) -> list[PanelLoad]:
    """The right wing's foam segments (as `foam_parts` splits them) with their limit loads and spar member OD: every
    segment at the manoeuvre case, then every segment at each wing gust case."""
    def member_od(y_m: float) -> float:
        return spar_member_at(spar, y_m).od_m
    spans = panel_spans(wing_panel_start_m(spar, settings), layout.wing.semi_span_m, settings.epp_max_panel_length_m)
    breaks = tuple(seg.y_end_m for seg in spar.segments[:-1])
    return [PanelLoad(f"EPP wing panel FP-{WING_PANEL_NAME}{k + 1}", "y", ends, lift, torque, member_od, breaks, case)
            for case, lift, torque in _wing_case_loads(sizing, layout, settings) for k, ends in enumerate(spans)]


def tail_design_load_n(sizing: SizingOutput, name: str,
                       settings: FabricationSettings) -> tuple[float, Optional[WingGustCase]]:
    """(load, case) of one panel of the tail surface `name`: its spar's design load, the largest of
    `epp_mass.tail_panel_case_loads` (the helper `tail_panel_inputs` books the spar with: R35 or its gust load over the
    wing gust cases, K_gt at its upper bound, on sizing's tail surface), and the gust case that sets it (None: R35, the
    manoeuvre case; R35 also wins a tie)."""
    surface = next((s for s in sizing.tail_surfaces if s.name == name), None)
    if surface is None:
        raise KitUnavailable(f"EPP foam checks: the sizing record has no tail surface {name}")
    loads = tail_panel_case_loads(surface, design_gust_cases(sizing), sizing.v_stall_ms, sizing.v_loiter_ms, settings,
                                  sizing.v_cruise_ms)
    case, load = max(loads, key=lambda item: (item[1], item[0] is None))
    return load, case


def tail_moment_case(sizing: SizingOutput, settings: FabricationSettings) -> tuple[float, float]:
    """(q, fraction of the full throw) of the tail's manoeuvre case (R35): the full throw at the flight pressure, or
    one third of it at V_D where that case governs (`manoeuvre_speed.control_q_pa`, Task 13k fix round 2)."""
    flight = flight_q_pa(sizing.v_stall_ms, sizing.v_loiter_ms, settings, sizing.v_cruise_ms)
    if sizing.v_cruise_ms is None:
        return flight, 1.0
    q_d = dynamic_pressure_pa(design_speeds(sizing.v_cruise_ms).v_d_ms)
    return (q_d, V_D_DEFLECTION_FRACTION) if V_D_DEFLECTION_FRACTION * q_d > flight else (flight, 1.0)


def _tail_surface_loads(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                        members: Sequence[SparSegment], settings: FabricationSettings) -> list[PanelLoad]:
    """The surface's foam segments at its spar's design load; the pitching moment at the governing case's q and Cm0
    at its speed (when R35 governs: the R30 flight q with the full throw, or q_D with a third of it,
    `tail_moment_case`; the cruise speed)."""
    plan, panels = panel_planform(surface), tail_panels(surface)
    load_n, gust = tail_design_load_n(sizing, surface.name, settings)
    lift = elliptic_lift(load_n, plan.semi_span_m)
    throw = 1.0
    if gust is None:
        q, throw = tail_moment_case(sizing, settings)
        case, speed = MANOEUVRE_CASE, _speed_ms(sizing)
    else:
        case, q, speed = gust_case_name(gust), gust.q_pa, gust.speed_ms
    cm0 = _cm0(TAIL_AIRFOIL_NAME, speed, (plan.root_chord_m + plan.tip_chord_m) / 2.0)
    deflection = throw * TAIL_MAX_DEFLECTION_RAD.get(surface.control, DEFAULT_TAIL_DEFLECTION_RAD)
    control = (TAIL_CONTROL_ETA[0] * plan.semi_span_m, TAIL_CONTROL_ETA[1] * plan.semi_span_m)
    moment = _section_moment(q, plan.chord_at, cm0, TAIL_CONTROL_CHORD_FRACTION, deflection, control)
    torque = _with_lift_offset(moment, lift, plan.chord_at)
    spans = panel_spans(panel_start_m(layout, surface, settings), plan.semi_span_m, settings.epp_max_panel_length_m)
    name = panels[0][1]
    breaks = tuple(seg.y_end_m for seg in members[:-1])
    return [PanelLoad(f"EPP tail panel FP-{name}{k + 1}", "s", ends, lift, torque, member_od_along(members), breaks,
                      case) for k, ends in enumerate(spans)]


def tail_panel_loads(sizing: SizingOutput, layout: AircraftLayout, tail_members: Mapping[str, Sequence[SparSegment]],
                     settings: FabricationSettings) -> list[PanelLoad]:
    """Each tail surface's right (or only) foam segments with their limit loads and spar member OD."""
    return [load for surface in layout.tail_surfaces
            for load in _tail_surface_loads(sizing, layout, surface, tail_members[surface.name], settings)]


# ------------------------------------------------------------------------------------------ blocks ---
def _energy_where(stroke_m: float, crushed_m3: float) -> str:
    return f" over a {stroke_m * MM_PER_M:.1f} mm stroke, {crushed_m3 * CM3_PER_M3:.0f} cm³ crushed"


def belly_pad_energy_check(mass_kg: float, line: Sequence[Point], width_m: float, thickness_m: float,
                           settings: FabricationSettings, holes: Sequence[Hole] = ()) -> FoamCheck:
    """1/2 m BELLY_SINK_MS^2 over the round pad's crushed volume within the stroke, at the belly-landing attitude,
    net of `holes` (the belly windows cut through it)."""
    stress = pad_crush_stress_pa(mass_kg, line, width_m, thickness_m, holes)
    energy = impact_energy_j(mass_kg, BELLY_SINK_MS)
    return FoamCheck(f"EPP belly pad {BELLY_LABEL}", "belly-landing crush", stress, settings.epp_block_crush_allow_pa,
                     _energy_where(PAD_STROKE_FRACTION * thickness_m, energy / stress))


def nose_block_energy_check(mass_kg: float, speed_ms: float, crushed_volume_m3: float, length_m: float,
                            settings: FabricationSettings) -> FoamCheck:
    """1/2 m V^2 over the foam crushed in the first NOSE_STROKE_FRACTION of the block's length."""
    return FoamCheck(f"EPP nose block {NOSE_LABEL}", "nose-in crush at the stall speed",
                     crush_stress_pa(impact_energy_j(mass_kg, speed_ms), crushed_volume_m3),
                     settings.epp_block_crush_allow_pa, _energy_where(NOSE_STROKE_FRACTION * length_m,
                                                                      crushed_volume_m3))


def built_nose_check(sizing: SizingOutput, nose: FoamPart, settings: FabricationSettings) -> FoamCheck:
    """The nose-in check of a built block: its length as built, its own foam in the first stroke."""
    length = nose.solid.bounding_box().size.X
    crushed = front_slice_volume_m3(nose, NOSE_STROKE_FRACTION * length)
    return nose_block_energy_check(sizing.mtow_kg, nose_speed_ms(sizing.v_stall_takeoff_ms, sizing.v_stall_ms),
                                   crushed, length, settings)


def nose_failure(sizing: SizingOutput, settings: FabricationSettings) -> NoseFailure:
    """`foam_parts.foam_blocks`'s nose check: the failure message of a built block, None when it holds."""
    def failure(nose: FoamPart) -> Optional[str]:
        check = built_nose_check(sizing, nose, settings)
        return None if check.passes else check.message
    return failure


def pad_line(layout: AircraftLayout, span_m: tuple[float, float], thickness_m: float) -> tuple[Point, ...]:
    """The belly pad's bottom line (side view): the pod skin's bottom offset by the thickness, fore to aft (the
    bottom is the pad's outer skin, which the cuts for the components and parts never reach)."""
    pod = layout.pod
    return tuple((x, -(pod.section_at(x).half_height_m + thickness_m)) for x in pod.stations(*span_m))


def _tail_points(surface: PlacedTailSurface) -> list[Point]:
    """Root and tip, leading and trailing edge, of a tail surface. `dihedral_deg` is the true dihedral (90 for a
    fin), so a fin's tip is its height above the root, a V-tail's tip rises with sin G and a flat tail's stays."""
    plan = surface.planform
    z_tip = plan.z_root_m + plan.semi_span_m * math.sin(math.radians(surface.dihedral_deg))
    x_tip = plan.x_le_at(plan.semi_span_m)
    return [(plan.x_le_root_m, plan.z_root_m), (plan.x_le_root_m + plan.root_chord_m, plan.z_root_m),
            (x_tip, z_tip), (x_tip + plan.tip_chord_m, z_tip)]


def _turret(components: Sequence[PlacedComponent]) -> tuple[Point, ...]:
    """The external gimbal's bottom edge, fore and aft; none for a payload inside the pod (the pad and the skin are
    below it)."""
    gimbal = external_payload_of(components)
    if gimbal is None:
        return ()
    low = gimbal.center_m[2] - gimbal.size_m[2] / 2.0
    return ((gimbal.x_min, low), (gimbal.x_max, low))


def hanging_behind(layout: AircraftLayout, parts: Sequence[KitPart], tubes: Sequence[TubePart],
                   components: Sequence[PlacedComponent], settings: FabricationSettings) -> Hanging:
    """Everything of the kit that reaches behind a flat pod, as it is cut: the boom, the motor and its plates, the tail's
    root and its tubes. Each counts as its box, fore and aft. A round pod's landing goes on without them."""
    if layout.pod.is_round:
        return ()
    solids = ((p.label, part_solid(p, settings)) for p in parts)
    boxes = [(label, solid.bounding_box()) for label, solid in (*solids, *((t.label, tube_solid(t)) for t in tubes),
                                                               *((c.name, c.solid()) for c in components))]
    return tuple((label, ((b.min.X, b.min.Z), (b.max.X, b.min.Z))) for label, b in boxes
                 if b.max.X > layout.pod.length_m)


def belly_geometry(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   line: tuple[Point, ...], hanging: Hanging = ()) -> BellyGeometry:
    """The side-view strike candidates of the layout (`belly_landing.BellyGeometry`) around the pad line."""
    pod = [p for p in pod_bottom(layout.pod) if p[0] > line[-1][0]] + [(layout.fuselage_length_m, 0.0)]
    booms = [(x, b.z_m - b.diameter_m / 2.0) for b in layout.tail_booms for x in (b.x_start_m, b.x_end_m)]
    prop = layout.propeller
    tip: Optional[Point] = (prop.x_m, prop.z_m - prop.diameter_m / 2.0) if prop.diameter_m > 0.0 else None
    return BellyGeometry(pad=line, turret=_turret(components),
                         tail=tuple(p for s in layout.tail_surfaces for p in _tail_points(s)),
                         tail_booms=tuple(booms), pod=tuple(pod), prop_tip=tip,
                         prop_folds=always_folds_propeller(prop, sizing.launch_method, epp_wing=True),
                         hanging=hanging)


@dataclass(frozen=True)
class PadResult:
    """The belly pad at one thickness: its line, energy check and crushed-pad contact."""

    thickness_m: float
    line: tuple[Point, ...]
    energy: FoamCheck
    contact: BellyContact

    @property
    def failure(self) -> Optional[str]:
        if not self.energy.passes:
            return self.energy.message
        return None if self.contact.strike_message is None else f"EPP belly landing: {self.contact.strike_message}"


def _runner_result(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   thickness_m: float, settings: FabricationSettings, hanging: Hanging) -> PadResult:
    """A flat pod's two runners at one thickness: stopped within the stroke at every attitude of `flat_landing`, and
    clear of everything at the belly-landing attitude."""
    length = flat_runner_length_m(sizing.mtow_kg, settings.epp_block_crush_allow_pa)
    line = runner_line(layout.pod, length, thickness_m)
    stress = runner_crush_stress_pa(sizing.mtow_kg, length, thickness_m)
    energy = FoamCheck(f"EPP belly pad {BELLY_LABEL}", "belly-landing crush of its runners", stress,
                       settings.epp_block_crush_allow_pa,
                       _energy_where(PAD_STROKE_FRACTION * thickness_m, impact_energy_j(sizing.mtow_kg, BELLY_SINK_MS)
                                     / stress))
    contact = belly_landing_clearance(belly_geometry(sizing, layout, components, line, hanging),
                                      crush_m=PAD_STROKE_FRACTION * thickness_m)
    return PadResult(thickness_m, line, energy, contact)


def pad_result(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
               thickness_m: float, settings: FabricationSettings, hanging: Hanging = ()) -> PadResult:
    if not layout.pod.is_round:
        return _runner_result(sizing, layout, components, thickness_m, settings, hanging)
    # A window splitting the pad leaves the pod skin (and the window) inside the gap t above the pad line, and the
    # pieces either side carry the ground there: crushed by PAD_STROKE_FRACTION (< 1) of t, the line never reaches it.
    windows = belly_windows(components)
    line = pad_line(layout, belly_pad_span_m(layout, nose_bay_m(components, layout), windows), thickness_m)
    contact = belly_landing_clearance(belly_geometry(sizing, layout, components, line),
                                      crush_m=PAD_STROKE_FRACTION * thickness_m)
    energy = belly_pad_energy_check(sizing.mtow_kg, line, pad_width_m(layout.pod), thickness_m, settings,
                                    pad_holes(windows))
    return PadResult(thickness_m, line, energy, contact)


def pad_thickness_m(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                    settings: FabricationSettings, hanging: Hanging = ()) -> float:
    """The thinnest belly pad (stepped from `epp_belly_pad_thickness_m` to PAD_MAX_THICKNESS_M) whose energy check
    and crushed clearances pass; a readable no-kit naming the limiting check at the cap otherwise."""
    def passes(t: float) -> bool:
        return pad_result(sizing, layout, components, t, settings, hanging).failure is None
    thickness = stepped_size(settings.epp_belly_pad_thickness_m, PAD_THICKNESS_STEP_M, PAD_MAX_THICKNESS_M, passes)
    if thickness is not None:
        return thickness
    cap = belly_pad_cap_m(settings.epp_belly_pad_thickness_m)
    result = pad_result(sizing, layout, components, cap, settings, hanging)
    is_behind = result.energy.passes and result.contact.struck not in UNDER_THE_POD
    refusal = BellyTailStrike if is_behind and not layout.pod.is_round else KitUnavailable
    raise refusal(f"{result.failure}; no belly pad {BELLY_LABEL} up to the {cap * MM_PER_M:.1f} mm cap passes")


def _foam_part(foam: Sequence[FoamPart], label: str) -> FoamPart:
    part = next((p for p in foam if p.label == label), None)
    if part is None:
        raise KitUnavailable(f"EPP foam checks: the kit has no {label}")
    return part


def foam_check_report(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
                      tail_members: Mapping[str, Sequence[SparSegment]], foam: Sequence[FoamPart],
                      components: Sequence[PlacedComponent], pad_thickness: float,
                      settings: FabricationSettings, hanging: Hanging = ()) -> FoamCheckReport:
    """Every foam check of an EPP kit at its pad thickness, and the crushed-pad belly contact (module docstring)."""
    panels = [*wing_panel_loads(sizing, layout, spar, settings),
              *tail_panel_loads(sizing, layout, tail_members, settings)]
    pad = pad_result(sizing, layout, components, pad_thickness, settings, hanging)
    nose = _foam_part(foam, NOSE_LABEL)
    _foam_part(foam, BELLY_LABEL)
    checks = (*(panel_crush_check(p, settings) for p in panels), *(bond_length_check(p, settings) for p in panels),
              pad.energy, built_nose_check(sizing, nose, settings))
    return FoamCheckReport(checks, pad.contact, pad_thickness, nose.solid.bounding_box().size.X)


def belly_margin_note(report: FoamCheckReport) -> str:
    """The build-sheet note on the binding belly-landing clearance (the margin left with the pad crushed)."""
    name, gap = min(report.belly.clearances, key=lambda item: item[1])
    stroke = PAD_STROKE_FRACTION * report.pad_thickness_m
    return (f"EPP belly pad {BELLY_LABEL} {report.pad_thickness_m * MM_PER_M:.1f} mm thick: the {name} clears by "
            f"{gap * MM_PER_M:.1f} mm with the pad crushed by its {stroke * MM_PER_M:.1f} mm stroke at "
            f"{report.belly.attitude_deg:.0f}° nose-up (the tightest belly-landing margin)")


def check_foam(sizing: SizingOutput, layout: AircraftLayout, spar: SparPlan,
               tail_members: Mapping[str, Sequence[SparSegment]], foam: Sequence[FoamPart],
               components: Sequence[PlacedComponent], pad_thickness: float,
               settings: FabricationSettings, hanging: Hanging = ()) -> FoamCheckReport:
    """`foam_check_report`, refused readably (`KitUnavailable`) at the first failing check or belly strike."""
    report = foam_check_report(sizing, layout, spar, tail_members, foam, components, pad_thickness, settings, hanging)
    require(report.checks)
    require_belly_contact(report.belly)
    return report
