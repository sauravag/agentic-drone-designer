"""Mission phase physics: the 6-phase plan, time-stepped power/energy/fuel integration, and
battery / fuel storage sizing for electric and series-hybrid powertrains (SRS §4.1.2). All SI."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal, Optional, Sequence

from src.schemas.assumptions import Chemistry, DesignAssumptions
from src.schemas.pack_draw import PackDraw
from src.schemas.payload_catalog import booked_mass_power
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import PhaseResult
from src.schemas.components import Cell
from src.tools.database.packs import planning_mass_kg, planning_specific_energy_wh_kg
from src.tools.sizing.aero_model import MISC_DRAG_FACTOR, AirfoilPolar, ParasiteDrag, air_properties
from src.tools.sizing.layouts import LayoutSpec
from src.tools.sizing.genset_mass import GENSET_MARGINAL_KG_PER_W
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, MATCH_MARGIN, Geometry
from src.tools.sizing.topology import Airframe
from src.units import G0, KWH_TO_J, WH_TO_J

CLIMB_RATE_MS: Final[float] = 2.5
VTOL_PHASE_S: Final[float] = 60.0
VTOL_THRUST_TO_WEIGHT: Final[float] = 1.45
SPEED_MARGIN_OVER_STALL: Final[float] = 1.2

HYBRID_BUFFER_SOC_FLOOR: Final[float] = 0.20  # hybrid buffer-pack SoC floor (internal, not a designer assumption)
GENERATOR_MARGIN: Final[float] = 1.15
HOVER_BUFFER_S: Final[float] = 180.0
ABORT_RESERVE_S: Final[float] = 60.0
STEPS_PER_PHASE: Final[int] = 20

PhaseName = Literal["VTOL_Takeoff", "Climb", "Ingress", "Loiter", "Egress", "VTOL_Land"]
FORWARD_PHASES: Final[tuple[str, ...]] = ("Climb", "Ingress", "Loiter", "Egress")

# Pass-0 seeds only (spec 6.5): the first sizing pass uses the former fixed assumptions; every later pass uses the
# efficiencies of the matched propulsion set.
SEED_FORWARD_EFFICIENCY: Final[float] = 0.68  # cruise electrical-to-thrust-power (x the pusher factor for pushers)
SEED_HOVER_FIGURE_OF_MERIT: Final[float] = 0.72
SEED_LIFT_MOTOR_EFFICIENCY: Final[float] = 0.85


@dataclass(frozen=True)
class PropulsionEfficiencies:
    """Efficiencies one sizing pass holds fixed. `forward` per forward phase name: thrust power / electrical power.
    `hover` (T/W 1) and `hover_peak` (T/W VTOL_THRUST_TO_WEIGHT): ideal induced power / electrical power."""

    forward: Mapping[str, float]
    hover: float
    hover_peak: float

    def __post_init__(self) -> None:
        missing: list[str] = [name for name in FORWARD_PHASES if name not in self.forward]
        if missing:
            raise ValueError(f"forward efficiencies missing for {missing}")
        values: list[float] = [*self.forward.values(), self.hover, self.hover_peak]
        if not all(math.isfinite(v) and 0.0 < v <= 1.0 for v in values):
            raise ValueError(f"efficiencies must lie in (0, 1], got {values}")
        object.__setattr__(self, "forward", MappingProxyType(dict(self.forward)))  # read-only copy

    def forward_for(self, phase: str) -> float:
        return self.forward[phase]


def seed_efficiencies(spec: LayoutSpec, pusher_efficiency_factor: float) -> PropulsionEfficiencies:
    """Pass-0 efficiencies: SEED_FORWARD_EFFICIENCY (x the pusher installation factor for any pusher layout) and
    SEED_HOVER_FIGURE_OF_MERIT x SEED_LIFT_MOTOR_EFFICIENCY in hover."""
    factor: float = 1.0 if spec.propeller == "tractor_nose" else pusher_efficiency_factor
    hover: float = SEED_HOVER_FIGURE_OF_MERIT * SEED_LIFT_MOTOR_EFFICIENCY
    return PropulsionEfficiencies({name: SEED_FORWARD_EFFICIENCY * factor for name in FORWARD_PHASES},
                                  hover, hover)


@dataclass(frozen=True)
class AeroState:
    geom: Geometry
    cd0: float
    k: float
    rho_takeoff: float  # take-off site (altitude + ISA offset): hover, VTOL phases and the stall limit
    rho_cruise: float
    disk_area_m2: float  # total lift-rotor disk area; 0 for fixed-wing
    drag: Optional[ParasiteDrag] = None  # CD0 by term (Task 13r: the AeroSandbox cross-check reads it); None by hand


@dataclass(frozen=True)
class PhaseSpec:
    name: PhaseName
    duration_s: float
    is_hover: bool
    speed_ms: float
    rho: float
    climb_rate_ms: float = 0.0
    altitude_m: float = 0.0  # where the phase is flown (mid-climb for the climb), for viscosity and speed of sound


@dataclass(frozen=True)
class MissionTrace:
    phases: tuple[PhaseResult, ...]
    fuel_burned_kg: float
    peak_total_w: float  # installed peak electrical demand (hover at T/W 1.45 for VTOL)
    peak_hover_w: float  # installed peak hover demand incl. hotel
    sustained_hover_w: float  # T = W hover demand incl. hotel (energy basis)
    peak_deficit_w: float  # max demand the generator cannot cover
    non_hover_deficit_j: float
    max_forward_propulsive_w: float


@dataclass(frozen=True)
class EnergyStorage:
    battery_energy_j: float  # the energy the pack must deliver under load, its reserve included (`draw.delivered_j`)
    battery_mass_kg: float
    battery_peak_w: float
    fuel_mass_kg: float
    draw: PackDraw  # what the pack is built for (`packs.build_pack`)


# -------------------------------------------------------------- physics ---


def disk_loading_n_m2(mtow_kg: float) -> float:
    """Empirical lift-rotor disk loading: small quads ~100 N/m^2, Group 3 quadplanes ~500 N/m^2."""
    return min(max(60.0 * mtow_kg**0.35, 80.0), 600.0)


def generator_power_w(cruise_speed_power_w: float, hotel_w: float) -> float:
    """THE generator power a series hybrid sizes for: GENERATOR_MARGIN x (cruise-speed electrical power + hotel).
    Sizing's matched set (`avionics_set.generator_share_w`) and the hybrid bus ranking (`matching`) both call it."""
    return GENERATOR_MARGIN * (cruise_speed_power_w + hotel_w)


def hotel_power_w(req: OperationalRequirements, avionics_power_w: float) -> float:
    """Payload + the named avionics' draw (`AvionicsSet.power_w`, incl. a fitted Jetson), for the whole flight."""
    return booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)[1] + avionics_power_w


def forward_power_w(
    weight_n: float, speed: float, rho: float, aero: AeroState, eta: float, climb_rate: float = 0.0
) -> float:
    """Electrical propulsive power: (D*V + W*ROC) / eta_drivetrain."""
    q: float = 0.5 * rho * speed**2
    cl: float = weight_n / (q * aero.geom.wing_area_m2)
    drag: float = q * aero.geom.wing_area_m2 * (aero.cd0 + aero.k * cl**2)
    return (drag * speed + weight_n * climb_rate) / eta


def hover_power_w(weight_n: float, aero: AeroState, efficiency: float, thrust_to_weight: float = 1.0) -> float:
    """Momentum theory: P = T^1.5 / sqrt(2*rho*A) / efficiency, where efficiency = ideal induced power / electrical
    power (figure of merit x motor and ESC efficiency). Sustained hover (energy) uses T/W = 1; installed peak (motor
    & C-rate sizing) uses T/W = 1.45."""
    thrust: float = thrust_to_weight * weight_n
    induced: float = thrust**1.5 / math.sqrt(2.0 * aero.rho_takeoff * aero.disk_area_m2)
    return induced / efficiency


def speed_for_cl(weight_n: float, rho: float, aero: AeroState, cl: float) -> float:
    return math.sqrt(2.0 * weight_n / (rho * aero.geom.wing_area_m2 * cl))


def _min_speed(weight_n: float, rho: float, aero: AeroState, cl_max: float) -> float:
    return SPEED_MARGIN_OVER_STALL * speed_for_cl(weight_n, rho, aero, cl_max)


def loiter_speed(weight_n: float, aero: AeroState, cl_max: float) -> float:
    """Max-L/D speed (CL* = sqrt(CD0/k)), floored at 1.2 x local stall speed."""
    v_ld: float = speed_for_cl(weight_n, aero.rho_cruise, aero, math.sqrt(aero.cd0 / aero.k))
    return max(v_ld, _min_speed(weight_n, aero.rho_cruise, aero, cl_max))


# ------------------------------------------------------------ mission ---


def climb_duration_s(req: OperationalRequirements) -> float:
    """The climb from the take-off site to the service ceiling at CLIMB_RATE_MS."""
    return (req.service_ceiling_m - req.takeoff_altitude_m) / CLIMB_RATE_MS


def transit_duration_s(req: OperationalRequirements) -> float:
    """One transit leg (ingress or egress), flown into the design wind both ways."""
    return req.combat_radius_m / (req.cruise_speed_ms - req.design_wind_ms)


def mission_duration_s(req: OperationalRequirements, airframe: Airframe) -> float:
    """The phase plan's total time (`phase_plan` uses the same durations): climb, both transits, the endurance on
    station, and the VTOL take-off and landing for a quadplane."""
    vtol: float = 2.0 * VTOL_PHASE_S if airframe == "quadplane_vtol" else 0.0
    return climb_duration_s(req) + 2.0 * transit_duration_s(req) + req.endurance_s + vtol


def hotel_energy_kg_per_w(req: OperationalRequirements, airframe: Airframe, propulsion: str, reserve: float,
                          assumptions: DesignAssumptions, chemistry: Chemistry,
                          generator_power_w: Optional[float] = None) -> float:
    """The mass sizing books per watt of whole-flight hotel load (what a powered part's draw costs; ruling T3-9):
    electric - the pack energy over the mission kept above `reserve` (`electric_storage`); series hybrid - the fuel
    the generator burns for it with the fuel reserve and the fuel system (`hybrid_storage`, mass_model), plus the
    genset grown by GENERATOR_MARGIN for the extra load at the curve's least-squares slope in sizing pass 0 (no
    `generator_power_w` yet). A matched pass (`generator_power_w` given) books the BOM's catalogue genset (ruling L-17,
    superseding L-11's local slope), which one more watt does not grow, so it prices the fuel side only.
    Second-order effects (fuel burn lightening the aircraft, the buffer pack's hover deficit) are left out."""
    duration: float = mission_duration_s(req, airframe)
    if propulsion != "series_hybrid":
        return duration / ((1.0 - reserve) * planning_specific_energy_wh_kg(chemistry, assumptions) * WH_TO_J)
    fuel_kg_per_w: float = duration * assumptions.bsfc_kg_per_kwh / KWH_TO_J
    # pass 0: the curve's marginal mass; a matched pass books a catalogue genset that one watt does not grow (L-17)
    slope: float = GENSET_MARGINAL_KG_PER_W if generator_power_w is None else 0.0
    genset_kg_per_w: float = MATCH_MARGIN * GENERATOR_MARGIN * slope
    return fuel_kg_per_w * (1.0 + reserve) * (1.0 + FUEL_SYSTEM_FRACTION) + genset_kg_per_w


DRAG_AREA_KG_BASIS: Final[str] = (
    "sizing's own mission arithmetic, no new figure: each forward phase's dynamic pressure x speed x time over its "
    "propulsive efficiency, at MISC_DRAG_FACTOR, priced per joule as hotel_energy_kg_per_w prices a watt")


def drag_area_kg_per_m2(req: OperationalRequirements, airframe: Airframe, propulsion: str, reserve: float,
                        assumptions: DesignAssumptions, chemistry: Chemistry, plan: Sequence[PhaseSpec],
                        efficiencies: PropulsionEfficiencies) -> float:
    """The mass the mission stores per m2 of a body's drag area (as `aero_model.fuselage_drag_area_m2` gives it, before
    MISC_DRAG_FACTOR): DRAG_AREA_KG_BASIS. The climb counts too; a hover costs a body no forward drag.
    - Electric: pack mass, at the chemistry's planning specific energy (`packs`) and kept above `reserve`.
    - Series hybrid: fuel, with its reserve (the caller passes the fuel reserve fraction) and its fuel system. The genset
      is a catalogue part that a little drag does not grow, and the buffer pack is sized by the hover.
    Left out: the speeds are the plan's, so a loiter speed does not move with the drag; fuel burn lightening a hybrid,
    and its buffer pack covering part of the climb (together about 11 % less on the Group 3 reference); a pack sized by
    its peak power, or by a whole string of cells, which a little drag may not grow at all."""
    # any generator power marks a matched genset, priced at no growth (ruling L-17)
    kg_per_j: float = hotel_energy_kg_per_w(req, airframe, propulsion, reserve, assumptions, chemistry,
                                            generator_power_w=0.0) / mission_duration_s(req, airframe)
    joules_per_m2: float = sum(0.5 * phase.rho * phase.speed_ms**3 * phase.duration_s
                               / efficiencies.forward_for(phase.name) for phase in plan if not phase.is_hover)
    return kg_per_j * MISC_DRAG_FACTOR * joules_per_m2


def phase_plan(
    req: OperationalRequirements, airframe: Airframe, polar: AirfoilPolar, aero: AeroState, mtow_kg: float
) -> tuple[PhaseSpec, ...]:
    weight: float = mtow_kg * G0
    climb_height_m: float = req.service_ceiling_m - req.takeoff_altitude_m
    rho_climb, _ = air_properties(req.takeoff_altitude_m + climb_height_m / 2.0, req.isa_temperature_offset_c)
    # Best rate of climb for a prop aircraft ~ minimum-power CL = sqrt(3*CD0/k).
    v_climb: float = max(speed_for_cl(weight, rho_climb, aero, math.sqrt(3.0 * aero.cd0 / aero.k)),
                         _min_speed(weight, rho_climb, aero, polar.cl_max_3d))
    transit_s: float = transit_duration_s(req)  # headwind both ways
    climb_alt: float = req.takeoff_altitude_m + climb_height_m / 2.0
    ceiling: float = req.service_ceiling_m
    plan: list[PhaseSpec] = [
        PhaseSpec("Climb", climb_duration_s(req), False, v_climb, rho_climb, CLIMB_RATE_MS, climb_alt),
        PhaseSpec("Ingress", transit_s, False, req.cruise_speed_ms, aero.rho_cruise, altitude_m=ceiling),
        PhaseSpec("Loiter", req.endurance_s, False, loiter_speed(weight, aero, polar.cl_max_3d), aero.rho_cruise,
                  altitude_m=ceiling),
        PhaseSpec("Egress", transit_s, False, req.cruise_speed_ms, aero.rho_cruise, altitude_m=ceiling),
    ]
    if airframe == "quadplane_vtol":
        site: float = req.takeoff_altitude_m
        plan.insert(0, PhaseSpec("VTOL_Takeoff", VTOL_PHASE_S, True, 0.0, aero.rho_takeoff, altitude_m=site))
        plan.append(PhaseSpec("VTOL_Land", VTOL_PHASE_S, True, 0.0, aero.rho_takeoff, altitude_m=site))
    return tuple(plan)


def _step_power_w(
    spec: PhaseSpec, weight_n: float, aero: AeroState, efficiencies: PropulsionEfficiencies
) -> tuple[float, float]:
    """(sustained propulsive power for energy, installed peak propulsive power for sizing)."""
    if spec.is_hover:
        sustained: float = hover_power_w(weight_n, aero, efficiencies.hover)
        peak: float = hover_power_w(weight_n, aero, efficiencies.hover_peak, VTOL_THRUST_TO_WEIGHT)
        return sustained, peak
    power: float = forward_power_w(
        weight_n, spec.speed_ms, spec.rho, aero, efficiencies.forward_for(spec.name), spec.climb_rate_ms
    )
    return power, power


def simulate(
    plan: tuple[PhaseSpec, ...], mtow_kg: float, aero: AeroState, hotel_w: float, gen_w: float,
    bsfc_kg_per_j: float, efficiencies: PropulsionEfficiencies,
) -> MissionTrace:
    """Integrate each phase in STEPS_PER_PHASE steps. The generator (if any) supplies demand up to
    its rating and burns fuel, lightening the aircraft; the battery covers any deficit."""
    fuel = peak_total = peak_hover = sustained_hover = peak_deficit = peak_forward = non_hover_deficit_j = 0.0
    results: list[PhaseResult] = []
    for spec in plan:
        dt: float = spec.duration_s / STEPS_PER_PHASE
        prop_sum = total_sum = energy = phase_fuel = 0.0
        for _ in range(STEPS_PER_PHASE):
            prop, prop_peak = _step_power_w(spec, (mtow_kg - fuel) * G0, aero, efficiencies)
            total, total_peak = prop + hotel_w, prop_peak + hotel_w
            from_gen: float = min(total, gen_w)
            burned: float = bsfc_kg_per_j * from_gen * dt
            fuel += burned
            phase_fuel += burned
            prop_sum += prop
            total_sum += total
            energy += total * dt
            peak_total = max(peak_total, total_peak)
            peak_deficit = max(peak_deficit, total_peak - min(total_peak, gen_w))
            if spec.is_hover:
                peak_hover, sustained_hover = max(peak_hover, total_peak), max(sustained_hover, total)
            else:
                peak_forward = max(peak_forward, prop)
                non_hover_deficit_j += (total - from_gen) * dt
        results.append(PhaseResult(
            name=spec.name, duration_s=spec.duration_s, propulsive_power_w=prop_sum / STEPS_PER_PHASE,
            total_power_w=total_sum / STEPS_PER_PHASE, energy_j=energy, fuel_burned_kg=phase_fuel,
        ))
    return MissionTrace(tuple(results), fuel, peak_total, peak_hover, sustained_hover, peak_deficit,
                        non_hover_deficit_j, peak_forward)


# ------------------------------------------------------ energy storage ---


def mission_draw(trace: MissionTrace, reserve: float) -> PackDraw:
    """The pack's draw: each phase's average total power and its energy (the delivered-energy factor is taken per phase
    at its own current, `pack_rules.rated_wh_needed`), the reserve, and the installed peak."""
    return PackDraw(segments=tuple((p.total_power_w, p.energy_j) for p in trace.phases), reserve=reserve,
                    peak_power_w=trace.peak_total_w)


def electric_storage(trace: MissionTrace, reserve: float, assumptions: DesignAssumptions,
                     chemistry: Chemistry = "li_ion", cells: Optional[Sequence[Cell]] = None,
                     series: Optional[int] = None) -> EnergyStorage:
    """Pack of `chemistry` (Li-ion on pass 0, the matched cell's after): it delivers the mission energy with `reserve`
    of that kept unused. Its mass until a pack is picked (`packs.planning_mass_kg`): matched (`cells` of the matched
    class, `series`), the lightest real pack of them; before, the lightest continuous one of the offered cells."""
    draw: PackDraw = mission_draw(trace, reserve)
    mass: float = planning_mass_kg(draw, assumptions, chemistry, cells, series)
    return EnergyStorage(draw.delivered_j, mass, trace.peak_total_w, 0.0, draw)


def hybrid_storage(trace: MissionTrace, gen_w: float, fuel_reserve: float, assumptions: DesignAssumptions,
                   chemistry: Chemistry = "lipo", cells: Optional[Sequence[Cell]] = None,
                   series: Optional[int] = None) -> EnergyStorage:
    """Buffer pack (LiPo unless the user asked for another chemistry): energy for the sustained-hover deficit
    (P_hover - P_gen) over 180 s + 60 s abort reserve plus any forward-flight deficit (e.g. climb), kept above
    HYBRID_BUFFER_SOC_FLOOR, drawn at the installed-peak deficit (one segment); the current ceiling covers that peak.
    Fuel = burned fuel + `fuel_reserve`."""
    hover_deficit_w: float = max(trace.sustained_hover_w - gen_w, 0.0)
    needed_j: float = hover_deficit_w * (HOVER_BUFFER_S + ABORT_RESERVE_S) + trace.non_hover_deficit_j
    peak_w: float = max(trace.peak_deficit_w, 1.0)
    draw: PackDraw = PackDraw.single(peak_w, max(needed_j, WH_TO_J), HYBRID_BUFFER_SOC_FLOOR)  # floor: 1 Wh backup
    mass: float = planning_mass_kg(draw, assumptions, chemistry, cells, series)
    return EnergyStorage(draw.delivered_j, mass, peak_w, trace.fuel_burned_kg * (1.0 + fuel_reserve), draw)
