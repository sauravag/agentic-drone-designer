"""Converged MTOW sizing for electric and series-hybrid Group 1-3 ISR UAVs (SRS §4.1).

  outer loop  - Reynolds-matched airfoil (NeuralFoil polar via AeroSandbox)
  inner loop  - damped fixed-point iteration on MTOW
  evaluation  - geometry -> drag polar -> time-stepped mission -> energy storage -> empty mass
Every number is deterministic physics; no LLM estimates (SRS rule 2).
"""

import logging
import math
from dataclasses import dataclass, replace
from typing import Final, Literal, Optional

from scipy.optimize import brentq

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, Chemistry, DesignAssumptions
from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import Battery, Payload
from src.schemas.knobs import (CD0_CORRECTION_KEY, GUST_RATING_KEY, MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS,
                               OVERRIDE_DEFAULTS, ROOT_THICKNESS_SCALE_KEY)
from src.schemas.payload_catalog import payload_spec
from src.schemas.payload_mount import is_internal_mount, requirement_mount
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import ChoiceReason, PropulsionChoice, SizingOutput, TrippedLimit
from src.tools.sizing.aero_model import (
    AirfoilPolar,
    air_properties,
    profile_drag_cd,
    airfoil_polar,
    induced_drag_factor,
    lift_to_drag,
    oswald_efficiency,
    parasite_drag_coefficient,
    reynolds_number,
    select_airfoil,
    surface_drag_factor,
    wing_profile_drag_delta,
)
from src.tools.electrical.avionics_set import avionics_for_pass, generator_share_w
from src.tools.electrical.supply_rails import rail_summary, supply_of
from src.tools.electrical.wiring_estimate import WiringGeometry, estimated_runs, estimated_wiring_kg, wiring_geometry
from src.tools.database.packs import PackLimitError, class_cells, lightest_pack, rounded_packs
from src.tools.gear import GearGeometry
from src.tools.propulsion.match_types import (MatchContext, NeitherPowertrainMatchError,
                                              PropulsionMatchError)
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.kit_structure import KitStructure, kit_pod
from src.tools.sizing.epp_mass import EppFoam, SparTubeError, airfoil_thickness_ratio
from src.tools.sizing.errors import BeyondGroup3Error, MassSpiralError, NeitherPowertrainError
from src.tools.sizing.errors import SizingDivergenceError  # re-exported: callers import it from here
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME, TRACTOR_PROPELLER, WING_TAPER_RATIO, BoomSet, layout_spec
from src.tools.sizing.matcher_needs import component_needs  # noqa: F401 (re-exported: callers import it here)
from src.tools.sizing.mass_model import (
    Geometry,
    MatchedHardware,
    PropulsionLoads,
    empty_mass_breakdown,
    propeller_reference_m,
    required_wing_area_m2,
    size_geometry,
    sizing_booms,
    sizing_gear,
)
from src.tools.sizing.pack_loop import PackSizing, pack_output_fields, size_with_pack
from src.tools.sizing.pod_pass import (MAX_POD_PASSES, PodPass, pack_for_pod, pod_for_pass, record_fields,
                                        round_pod_reason, same_pod)
from src.tools.sizing.pod_record import built_pod_fields
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.reserve import reserve_fraction  # noqa: F401  (re-exported: callers import it from here)
from src.tools.sizing.payload_booking import booked_payload, sizing_requirements
from src.tools.sizing.mission_profile import (
    GENERATOR_MARGIN,
    SPEED_MARGIN_OVER_STALL,
    VTOL_THRUST_TO_WEIGHT,
    AeroState,
    EnergyStorage,
    MissionTrace,
    PhaseSpec,
    PropulsionEfficiencies,
    disk_loading_n_m2,
    electric_storage,
    forward_power_w,
    hotel_energy_kg_per_w,
    hotel_power_w,
    hybrid_storage,
    loiter_speed,
    phase_plan,
    seed_efficiencies,
    simulate,
)
from src.tools.sizing.propulsion_loop import MatchedSizing, flight_points, match_context, matched_hardware, \
    size_with_matching
from src.tools.sizing import topology
from src.tools.sizing.topology import VTOL_ROTOR_COUNT  # re-exported: cad_packer and wiring_runs import it here
from src.tools.sizing.topology import (Airframe, HandLaunchLimits,
                                       GroupClassificationError, LaunchMethod, Propulsion, classify_group,
                                       effective_max_stall_speed_ms,
                                       hand_launch_limits, resolved_launch_method, select_airframe, select_propulsion,
                                       surface_laminar_fraction, tripped_electric_limit)
from src.units import G0, KWH_TO_J

logger = logging.getLogger(__name__)

RHO_SEA_LEVEL: Final[float] = air_properties(0.0)[0]  # SizingOutput.v_stall_ms is an equivalent (sea-level) speed
WIRING_KEY: Final[str] = "wiring"  # the empty-mass breakdown's wiring item (a routed one is tied to its set)
MTOW_REL_TOL: Final[float] = 1e-9
ROOT_ABS_TOL_KG: Final[float] = 1e-12  # brentq absolute tolerance on MTOW
MAX_ITERATIONS: Final[int] = 1_000
DAMPING: Final[float] = 0.5
MIN_DAMPING: Final[float] = 0.05
OSCILLATION_WINDOW: Final[int] = 6
BRACKET_FACTOR: Final[float] = 1.5
MIN_MTOW_KG: Final[float] = 0.1
MAX_BRACKET_STEPS: Final[int] = 60
DIVERGENCE_MTOW_KG: Final[float] = 3 * 599.0
MAX_AIRFOIL_PASSES: Final[int] = 5
RE_REFRESH_TOL: Final[float] = 0.10
INITIAL_AIRFOIL: Final[tuple[str, float]] = ("sd7037", 2e5)
SEED_FIXED_MASS_FACTOR: Final[float] = 4.0  # fixed mass is about a quarter of MTOW at the first guess
SEED_OFFSET_KG: Final[float] = 1.0
EXCESS_DECIMALS: Final[int] = 2  # a mass over a ceiling, in kg (K-74)
EPP_STRUCTURE_KEYS: Final[tuple[str, ...]] = ("wing", "tail", "foam_blocks")  # `mass_model._epp_structure_mass`



@dataclass(frozen=True)
class _Design:
    req: OperationalRequirements
    airframe: Airframe
    propulsion: Propulsion
    params: dict[str, float]  # validated overrides merged over defaults
    assumptions: DesignAssumptions  # technology constants (specific energy, reserves, flight-controller stack)
    cruise_polar: AirfoilPolar  # profile drag + high-altitude CLmax, at cruise Re
    stall_polar: AirfoilPolar  # CLmax for the stall constraint, at the take-off-site stall Re (same airfoil)
    efficiencies: PropulsionEfficiencies  # held fixed through the pass: the seed (pass 0) or the matched set's
    avionics: AvionicsSet  # held fixed through the pass: its power module follows the frozen set's bus (A1)
    match: Optional[PropulsionMatch] = None  # the frozen matched set (None on pass 0)
    hardware: Optional[MatchedHardware] = None  # its part masses and diameters
    pack: Optional[Battery] = None  # the rounded pack booked as the battery mass (None: the continuous estimate)
    built: Optional[BuiltMass] = None  # the fixed as-built mass and pod (kit-fix 5.2; None: the model estimate)
    kit_structure: Optional[KitStructure] = None  # the kit-structure model (later-queue A; None: the generic model)
    pod_pass: Optional[PodPass] = None  # the flat pod held through the mass iteration (None: round, by the weight)


@dataclass(frozen=True)
class _Evaluation:
    mtow_in: float
    mtow_out: float
    design: _Design
    aero: AeroState
    plan: tuple[PhaseSpec, ...]
    trace: MissionTrace
    storage: EnergyStorage
    generator_power_w: float
    cruise_total_w: float
    wing_reynolds: float
    stall_reynolds: float
    empty_breakdown: dict[str, float]
    gear: GearGeometry
    wiring: WiringGeometry  # the run lengths the wiring estimate was booked on
    pack_passes: Optional[int] = None  # sizings the pack loop took to settle `design.pack` (None without a pack)
    pack_notes: tuple[str, ...] = ()  # the pack loop's notes (a pack cycle)


def _validate_overrides(overrides: dict[str, float]) -> dict[str, float]:
    for key, value in overrides.items():
        if key not in OVERRIDE_BOUNDS:
            raise ValueError(f"Unknown sizing override {key!r}; allowed: {sorted(OVERRIDE_BOUNDS)}")
        low, high = OVERRIDE_BOUNDS[key]
        if not (isinstance(value, (int, float)) and math.isfinite(value) and low <= value <= high):
            raise ValueError(f"Sizing override {key}={value!r} outside physical bounds [{low}, {high}]")
    return {**OVERRIDE_DEFAULTS, **{k: float(v) for k, v in overrides.items()}}


def gust_rating_ms(params: dict[str, float]) -> Optional[float]:
    """The design's gust rating (`knobs.GUST_RATING_KEY`; Task 6 decision A), or None for the full standard gust."""
    rating = params.get(GUST_RATING_KEY, 0.0)
    return rating if rating > 0.0 else None


def _wing_area_m2(mtow: float, design: _Design, rho_to: float, rho_c: float) -> float:
    """Binding of two constraints: stall at max_stall_speed at the take-off site, and cruise at altitude flown
    no slower than SPEED_MARGIN_OVER_STALL x local stall (CL <= CLmax / margin^2)."""
    req = design.req
    by_stall: float = required_wing_area_m2(
        mtow, rho_to, effective_max_stall_speed_ms(req), design.stall_polar.cl_max_3d)
    cruise_cl_limit: float = design.cruise_polar.cl_max_3d / SPEED_MARGIN_OVER_STALL**2
    by_cruise: float = required_wing_area_m2(mtow, rho_c, req.cruise_speed_ms, cruise_cl_limit)
    return max(by_stall, by_cruise)


def _rotor_diameter_m(disk_area_m2: float) -> float:
    """Diameter of each of the VTOL_ROTOR_COUNT lift rotors sharing `disk_area_m2` (0 without rotors)."""
    return math.sqrt(4.0 * disk_area_m2 / VTOL_ROTOR_COUNT / math.pi)


def _disk_loading_rotor_diameter_m(mtow: float) -> float:
    """The lift-rotor diameter the empirical disk loading asks for at this MTOW (the matching's lower bound)."""
    return _rotor_diameter_m(mtow * G0 / disk_loading_n_m2(mtow))


def _lift_disk_area_m2(mtow: float, design: _Design) -> float:
    """Total lift-rotor disk area: the disk-loading area at this MTOW, never below the frozen matched rotors' area
    (fix ruling L3). Within a pass the root find then stays continuous: a heavier trial MTOW gets the bigger disk
    the next match would give it, instead of a fixed disk whose hover power grows as W^1.5. At the converged set the
    matched rotor is at least the disk-loading diameter, so the area is the matched one."""
    if design.airframe != "quadplane_vtol":
        return 0.0
    by_loading: float = mtow * G0 / disk_loading_n_m2(mtow)
    rotor_d: Optional[float] = design.hardware.lift_rotor_diameter_m if design.hardware else None
    if rotor_d is None:
        return by_loading
    return max(VTOL_ROTOR_COUNT * math.pi * rotor_d**2 / 4.0, by_loading)


def _propeller_diameter_m(design: _Design) -> Optional[float]:
    """The matched cruise propeller's diameter (None on pass 0: sizing's weight-based estimate)."""
    return design.hardware.cruise_propeller_diameter_m if design.hardware else None


def _drag_pod(geom: Geometry, built: Optional[BuiltMass], kit: Optional[KitStructure] = None) -> PodShape:
    """The pod the fuselage drag sees: the built pod when there is one (kit-fix 5.2: mass and drag only; `geom.pod`
    stays the sized one, so the gear does not move), else the kit-structure model's pod (the sized pod at the kit's
    floor width) when sized on it."""
    if built is not None:
        return built.pod
    if kit is not None:
        return kit_pod(geom.pod, kit)
    return geom.pod


def _with_built(breakdown: dict[str, float], built: Optional[BuiltMass],
                match: Optional[PropulsionMatch]) -> dict[str, float]:
    """The model breakdown with the built items in place of those keys ("glue_hardware" is added by them). A routed
    wiring item stands only for the set it was routed for (`BuiltMass.wiring_set`); a design matched to another set
    keeps its own wiring estimate (gust-flutter diagnosis 2026-12-21)."""
    if built is None:
        return breakdown
    other_set = built.wiring_set is not None and match is not None and match.set_key != built.wiring_set
    return {**breakdown, **{key: mass for key, mass in built.items.items() if not (other_set and key == WIRING_KEY)}}


def _aero_state(mtow: float, design: _Design) -> tuple[AeroState, float, tuple[BoomSet, ...]]:
    """Geometry + drag polar at this MTOW. Returns (aero, mu at cruise altitude, the boom tubes): the booms are built
    once here and feed both the drag build-up and the empty mass."""
    req, p = design.req, design.params
    spec = layout_spec(req.airframe_layout)
    rho_to, _ = air_properties(req.takeoff_altitude_m, req.isa_temperature_offset_c)
    rho_c, mu_c = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    geom = size_geometry(mtow, _wing_area_m2(mtow, design, rho_to, rho_c), p["aspect_ratio"],
                         p["tail_volume_h"], p["tail_volume_v"], p["fuselage_length_factor"], spec,
                         min_pod_width_m=p[MIN_POD_DIAMETER_KEY],  # the rule-only minimum pod width (Task 6f2)
                         flat=None if design.pod_pass is None else design.pod_pass.sizes)
    is_quad: bool = design.airframe == "quadplane_vtol"
    disk: float = _lift_disk_area_m2(mtow, design)
    rotor_d: float = _rotor_diameter_m(disk)
    booms = sizing_booms(geom, spec, rotor_d, _propeller_diameter_m(design))
    laminar = surface_laminar_fraction(resolved_launch_method(req))
    profile_cd: float = (design.cruise_polar.cd_min if laminar is None
                         else profile_drag_cd(design.cruise_polar.name, design.cruise_polar.reynolds, laminar))
    finish: float = surface_drag_factor(req.wing_material)  # bare foam (EPP) vs film-covered built-up
    profile_cd *= finish
    # the blended root's profile drag (wing only; CL_max and the tails keep the base polar)
    root_delta: float = finish * wing_profile_drag_delta(design.cruise_polar.name, design.cruise_polar.reynolds,
                                                         laminar, p[ROOT_THICKNESS_SCALE_KEY], WING_TAPER_RATIO)
    pod: PodShape = _drag_pod(geom, design.built, design.kit_structure)
    cd0: float = parasite_drag_coefficient(
        geom.wing_area_m2, geom.tail_area_m2, profile_cd, pod,
        reynolds_number(rho_c, req.cruise_speed_ms, pod.length_m, mu_c),
        booms, VTOL_ROTOR_COUNT if is_quad else 0, rotor_d, wing_profile_delta=root_delta,
        camera_open_m2=0.0 if design.pod_pass is None else design.pod_pass.camera_open_m2,
    )
    cd0 += p[CD0_CORRECTION_KEY] / geom.wing_area_m2  # measured drag-area gap (0 unless VSPAERO booked one)
    return AeroState(geom, cd0, induced_drag_factor(p["aspect_ratio"]), rho_to, rho_c, disk), mu_c, booms


def _epp_foam(design: _Design, mtow: float, aero: AeroState) -> Optional[EppFoam]:
    """The EPP foam inputs of the mass build-up (densities, wing and tail t/c, and the speeds the spar tubes are
    selected at); None for a built-up wing."""
    if design.req.wing_material != EPP_WING:
        return None
    weight: float = mtow * G0
    v_stall: float = math.sqrt(2.0 * weight / (RHO_SEA_LEVEL * aero.geom.wing_area_m2 * design.stall_polar.cl_max_3d))
    return EppFoam(
        design.assumptions.epp_panel_density_kg_m3, design.assumptions.epp_block_density_kg_m3,
        airfoil_thickness_ratio(design.cruise_polar.name), airfoil_thickness_ratio(TAIL_AIRFOIL_NAME),
        v_cruise_ms=design.req.cruise_speed_ms, service_ceiling_m=design.req.service_ceiling_m, v_stall_ms=v_stall,
        v_loiter_ms=loiter_speed(weight, aero, design.cruise_polar.cl_max_3d), wing_airfoil=design.cruise_polar.name,
        v_stall_takeoff_ms=math.sqrt(2.0 * weight / (aero.rho_takeoff * aero.geom.wing_area_m2
                                                     * design.stall_polar.cl_max_3d)),
        is_pusher=layout_spec(design.req.airframe_layout).propeller != TRACTOR_PROPELLER,
        root_thickness_scale=design.params[ROOT_THICKNESS_SCALE_KEY],
        gust_rating_ms=gust_rating_ms(design.params))


def _model_epp_foam(design: _Design, mtow: float, aero: AeroState) -> Optional[EppFoam]:
    """The EPP inputs of the model breakdown, or None when a built mass carries every EPP structure item (K-56: the
    built kit's spar is then the truth; sizing's own spar selection, which could refuse a design whose kit built,
    would only produce items the built ones replace)."""
    if design.built is not None and all(key in design.built.items for key in EPP_STRUCTURE_KEYS):
        return None
    return _epp_foam(design, mtow, aero)


def ceiling_excess_text(mtow_kg: float, ceiling_kg: float) -> str:
    """How far `mtow_kg` is over a mass ceiling, to EXCESS_DECIMALS kg; "at the ceiling" when that rounds to zero (K-74:
    never "over by 0.00 kg")."""
    excess: float = mtow_kg - ceiling_kg
    return "at the ceiling" if round(excess, EXCESS_DECIMALS) == 0 else f"over by {excess:.{EXCESS_DECIMALS}f} kg"


def _epp_spar_failure(req: OperationalRequirements, mtow: float, exc: SparTubeError) -> SizingDivergenceError:
    """No stock spar works at the MTOW the search reached. For a hand launch above its mass limit, say that the
    design does not close within the limit (the search only went past it looking for a root)."""
    limits: Optional[HandLaunchLimits] = hand_launch_limits(req) if resolved_launch_method(req) == "hand" else None
    if limits is not None and mtow > limits.max_mtow_kg:
        return SizingDivergenceError(
            f"EPP foam wing does not close within the {limits.max_mtow_kg:g} kg hand-launch limit: the foam wing, "
            f"tail and carbon spar grow faster with MTOW than the lift they add, and the mass search climbed to "
            f"{mtow:.3f} kg (the hand-launch mass limit is {limits.max_mtow_kg:g} kg, "
            f"{ceiling_excess_text(mtow, limits.max_mtow_kg)}), where no stock spar works either ({exc})")
    return SizingDivergenceError(f"EPP foam wing does not close: at {mtow:.1f} kg no stock spar works ({exc})")


def _wiring_geometry(design: _Design, aero: AeroState, booms: tuple[BoomSet, ...]) -> WiringGeometry:
    """The wiring estimate's run lengths at this geometry (A2)."""
    rotors: int = VTOL_ROTOR_COUNT if design.airframe == "quadplane_vtol" else 0
    pack_length_m: float = design.pack.length_m if design.pack is not None else 0.0
    if design.pack is not None and design.pod_pass is not None:
        pack_length_m = design.pod_pass.option.battery_box_m[0]  # as arranged in the flat pod
    return wiring_geometry(aero.geom, booms, layout_spec(design.req.airframe_layout), rotors,
                           _rotor_diameter_m(aero.disk_area_m2), _propeller_diameter_m(design),
                           pack_length_m, is_internal_mount(requirement_mount(design.req)))


def _rails(design: _Design, wiring: WiringGeometry) -> tuple[tuple[str, ...], float]:
    """The settled set's regulated rails (one line each) and the regulators' mass in its wiring estimate (F-1)."""
    runs = estimated_runs(wiring, design.match, design.avionics, design.req.payload_power_w,
                          design.propulsion == "series_hybrid", True, supply_of(payload_spec(design.req.payload_model)))
    return rail_summary(runs)


def _wiring_kg(design: _Design, wiring: WiringGeometry, strict: bool) -> float:
    """The wiring estimate on the routed wiring's run set (T5-1): the frozen set's currents, the named avionics'
    maximum draw and the payload's (electrical sizing), the hybrid's generator lead."""
    return estimated_wiring_kg(wiring, design.match, design.avionics, design.req.payload_power_w,
                               design.propulsion == "series_hybrid", strict,
                               supply_of(payload_spec(design.req.payload_model)))


def _evaluate(mtow: float, design: _Design) -> _Evaluation:
    req, assumptions = design.req, design.assumptions
    eta: float = design.efficiencies.forward_for("Ingress")  # the cruise-speed phase
    aero, mu_c, booms = _aero_state(mtow, design)
    _, mu_to = air_properties(req.takeoff_altitude_m, req.isa_temperature_offset_c)
    hotel: float = hotel_power_w(req, design.avionics.energy_power_w)  # mission energy: typical draws (T3-9)
    cruise_total: float = forward_power_w(mtow * G0, req.cruise_speed_ms, aero.rho_cruise, aero, eta) + hotel
    is_hybrid: bool = design.propulsion == "series_hybrid"
    gen_w: float = GENERATOR_MARGIN * cruise_total if is_hybrid else 0.0
    plan: tuple[PhaseSpec, ...] = phase_plan(req, design.airframe, design.cruise_polar, aero, mtow)
    trace = simulate(plan, mtow, aero, hotel, gen_w, assumptions.bsfc_kg_per_kwh / KWH_TO_J, design.efficiencies)
    reserve: float = reserve_fraction(design.params, design.propulsion, assumptions)
    chemistry: Chemistry = design.hardware.cell_chemistry if design.hardware else "li_ion"
    storage = (hybrid_storage(trace, gen_w, reserve, assumptions) if is_hybrid
               else electric_storage(trace, reserve, assumptions, chemistry))
    if design.pack is not None:  # book the rounded pack; the energy stays the need (the next pick's input)
        storage = replace(storage, battery_mass_kg=design.pack.mass_kg)
    vtol_thrust: float = VTOL_THRUST_TO_WEIGHT * mtow * G0 if design.airframe == "quadplane_vtol" else 0.0
    loads = PropulsionLoads(trace.max_forward_propulsive_w, vtol_thrust, gen_w, storage.fuel_mass_kg,
                            design.hardware)
    gear: GearGeometry = sizing_gear(
        aero.geom, layout_spec(req.airframe_layout), resolved_launch_method(req), _propeller_diameter_m(design))
    wiring: WiringGeometry = _wiring_geometry(design, aero, booms)
    try:  # wiring gauged leniently here: only the settled set is checked strictly (T3-7, `_check_settled`)
        breakdown: dict[str, float] = empty_mass_breakdown(
            mtow, aero.geom, design.airframe, loads, design.avionics.mass_kg, booms, gear,
            _model_epp_foam(design, mtow, aero), wiring_kg=_wiring_kg(design, wiring, strict=False),
            kit=design.kit_structure)
        breakdown = _with_built(breakdown, design.built, design.match)
    except SparTubeError as exc:  # no stock tube gives a passing foam-wing spar: the design cannot be built
        raise _epp_spar_failure(req, mtow, exc) from exc
    empty: float = sum(breakdown.values())
    return _Evaluation(
        mtow_in=mtow, mtow_out=empty + req.payload_mass_kg + storage.battery_mass_kg + storage.fuel_mass_kg,
        design=design, aero=aero, plan=plan, trace=trace, storage=storage, generator_power_w=gen_w,
        cruise_total_w=cruise_total,
        wing_reynolds=reynolds_number(aero.rho_cruise, req.cruise_speed_ms, aero.geom.mean_chord_m, mu_c),
        stall_reynolds=reynolds_number(aero.rho_takeoff, effective_max_stall_speed_ms(req), aero.geom.mean_chord_m,
                                       mu_to),
        empty_breakdown=breakdown, gear=gear, wiring=wiring,
    )


def _is_oscillating(signs: list[int]) -> bool:
    """True when the last OSCILLATION_WINDOW residual signs strictly alternate."""
    return len(signs) == OSCILLATION_WINDOW and all(a != b for a, b in zip(signs, signs[1:]))


def _checked_eval(mtow: float, design: _Design) -> _Evaluation:
    """Evaluate at `mtow`, raising the mass-spiral error when the result is non-finite or runaway."""
    ev = _evaluate(mtow, design)
    if not math.isfinite(ev.mtow_out) or ev.mtow_out > DIVERGENCE_MTOW_KG:
        raise MassSpiralError(
            f"{design.propulsion} {design.airframe} mass spiral: MTOW exceeded {DIVERGENCE_MTOW_KG:.0f} kg"
        )
    return ev


def _bracket(mtow: float, design: _Design) -> tuple[float, float]:
    """Step geometrically from `mtow` in the direction of g = mtow_out - mtow until g changes sign."""
    g0: float = _checked_eval(mtow, design).mtow_out - mtow
    factor: float = BRACKET_FACTOR if g0 > 0 else 1.0 / BRACKET_FACTOR
    lo: float = mtow
    for _ in range(MAX_BRACKET_STEPS):
        hi: float = lo * factor
        if hi > DIVERGENCE_MTOW_KG:
            raise MassSpiralError(
                f"{design.propulsion} {design.airframe} mass spiral: no MTOW root below {DIVERGENCE_MTOW_KG:.0f} kg"
            )
        if hi < MIN_MTOW_KG:
            raise MassSpiralError(
                f"{design.propulsion} {design.airframe} mass collapse: no MTOW root above {MIN_MTOW_KG} kg"
            )
        g1: float = _checked_eval(hi, design).mtow_out - hi
        if g0 * g1 <= 0.0:
            return (min(lo, hi), max(lo, hi))
        lo = hi
    raise MassSpiralError(
        f"{design.propulsion} {design.airframe} no MTOW root bracketed in {MAX_BRACKET_STEPS} steps"
    )


def _root_find(mtow: float, design: _Design) -> _Evaluation:
    """Bracketed root find of g(m) = mtow_out(m) - m, used when the damped iteration is too slow."""
    lo, hi = _bracket(mtow, design)
    root, info = brentq(lambda m: _checked_eval(m, design).mtow_out - m, lo, hi, xtol=ROOT_ABS_TOL_KG,
                        rtol=MTOW_REL_TOL, maxiter=MAX_ITERATIONS, full_output=True, disp=False)
    if not info.converged:
        raise MassSpiralError(f"MTOW root find did not converge: {info.flag}")
    return _checked_eval(root, design)


def _seed_mtow_kg(design: _Design) -> float:
    """Start of the fixed point: SEED_FIXED_MASS_FACTOR x the fixed mass (payload + the named avionics, which a long
    range datalink can make the larger share) + SEED_OFFSET_KG. Seeding on the payload alone could start a hybrid
    below the fuel its hotel load burns (negative weight)."""
    return SEED_FIXED_MASS_FACTOR * (design.req.payload_mass_kg + design.avionics.mass_kg) + SEED_OFFSET_KG


def _converge(design: _Design) -> _Evaluation:
    """Damped fixed point MTOW_{k+1} = MTOW_k + damping * (f(MTOW_k) - MTOW_k). If the residual sign
    alternates over a whole window the iteration is overshooting, so damping is halved (floor MIN_DAMPING).
    If it still has not converged after MAX_ITERATIONS (slow contraction), fall back to a bracketed root find."""
    mtow: float = _seed_mtow_kg(design)
    damping: float = DAMPING
    signs: list[int] = []
    for _ in range(MAX_ITERATIONS):
        ev = _checked_eval(mtow, design)
        residual: float = ev.mtow_out - mtow
        if abs(residual) <= MTOW_REL_TOL * mtow:
            return ev
        signs = [*signs, 1 if residual > 0 else -1][-OSCILLATION_WINDOW:]
        if _is_oscillating(signs):
            damping = max(MIN_DAMPING, damping / 2.0)
            signs = []
        mtow += damping * residual
    return _root_find(mtow, design)


def _polar_at(name: str, reynolds: float) -> AirfoilPolar:
    # Rounding Re to 2 significant figures keeps results deterministic and lets the cache hit.
    return airfoil_polar(name, float(f"{reynolds:.2g}"))


def _is_self_consistent(ev: _Evaluation, name: str) -> bool:
    d = ev.design
    shifts = (abs(ev.wing_reynolds - d.cruise_polar.reynolds) / d.cruise_polar.reynolds,
              abs(ev.stall_reynolds - d.stall_polar.reynolds) / d.stall_polar.reynolds)
    return name == d.cruise_polar.name and max(shifts) <= RE_REFRESH_TOL


def _generator_operating_point_w(req: OperationalRequirements, propulsion: Propulsion,
                                 match: Optional[PropulsionMatch]) -> Optional[float]:
    """A matched hybrid's generator share without the avionics' own draw (the load being priced); it marks a matched
    pass for hotel pricing (ruling L-17). None for electric or before a match."""
    if propulsion != "series_hybrid" or match is None:
        return None
    return generator_share_w(match, hotel_power_w(req, 0.0))


def _size_airfoil(req: OperationalRequirements, airframe: Airframe, propulsion: Propulsion,
                  params: dict[str, float], assumptions: DesignAssumptions, efficiencies: PropulsionEfficiencies,
                  match: Optional[PropulsionMatch], pack: Optional[Battery] = None,
                  built: Optional[BuiltMass] = None, kit_structure: Optional[KitStructure] = None,
                  is_flat: bool = False) -> _Evaluation:
    """One sizing pass with the propulsion frozen: re-pick the Reynolds-matched airfoil and re-evaluate its
    cruise/stall polars until airfoil and Re are self-consistent. If it never settles (e.g. flip-flopping across the
    Re = 3e5 boundary), fall back to the visited design with the lowest stall CLmax - the conservative wing.
    With `is_flat` the pod follows its contents in the same loop (`pod_pass`): the first comes from what the seed
    weight would need, each next one from the pass before, until it repeats."""
    initial: AirfoilPolar = airfoil_polar(*INITIAL_AIRFOIL)
    rotors: int = VTOL_ROTOR_COUNT if airframe == "quadplane_vtol" else 0
    hardware: Optional[MatchedHardware] = matched_hardware(match, rotors) if match is not None else None
    chemistry: Chemistry = hardware.cell_chemistry if hardware is not None else "li_ion"
    price: float = hotel_energy_kg_per_w(req, airframe, propulsion, reserve_fraction(params, propulsion, assumptions),
                                         assumptions, chemistry, _generator_operating_point_w(req, propulsion, match))
    # ^ the link's draw priced as sizing books it
    avionics: AvionicsSet = avionics_for_pass(req, assumptions, match, rotors, propulsion == "series_hybrid", price)
    design = _Design(req, airframe, propulsion, params, assumptions, initial, initial, efficiencies, avionics, match,
                     hardware, pack, built, kit_structure)
    if is_flat:
        design = replace(design, pod_pass=pod_for_pass(_checked_eval(_seed_mtow_kg(design), design), pack))
    visited: list[_Design] = []
    passes: int = MAX_POD_PASSES if is_flat else MAX_AIRFOIL_PASSES
    for _ in range(passes):
        visited.append(design)
        ev = _converge(design)
        name: str = select_airfoil(ev.wing_reynolds)
        pod: Optional[PodPass] = pod_for_pass(ev, pack) if is_flat else None
        if _is_self_consistent(ev, name):
            if same_pod(pod, design.pod_pass):
                return ev
            design = replace(design, pod_pass=pod)  # the polars stay: their rounded Re would keep the pod swinging
            continue
        design = replace(design, pod_pass=pod, cruise_polar=_polar_at(name, ev.wing_reynolds),
                         stall_polar=_polar_at(name, ev.stall_reynolds))
    conservative = min(visited, key=lambda d: d.stall_polar.cl_max_3d)
    logger.warning("Airfoil selection did not settle in %d passes; using conservative %s (CLmax %.3f)",
                   passes, conservative.stall_polar.name, conservative.stall_polar.cl_max_3d)
    return _converge(conservative)


def _match_context(ev: _Evaluation) -> MatchContext:
    """What the propulsion matching needs from one converged pass (flight points, limits, hotel load; on a flat pod
    the wire each set needs, `MatchContext.wiring_kg`)."""
    design, req = ev.design, ev.design.req
    is_quad: bool = design.airframe == "quadplane_vtol"
    rotors: int = VTOL_ROTOR_COUNT if is_quad else 0
    points = flight_points(ev.plan, ev.trace.phases, design.efficiencies, ev.mtow_out, rotors,
                           req.isa_temperature_offset_c)
    context = match_context(
        points, is_hybrid=design.propulsion == "series_hybrid", lift_rotor_count=rotors,
        rotor_diameter_m=_disk_loading_rotor_diameter_m(ev.mtow_out) if is_quad else 0.0,
        prop_reference_m=propeller_reference_m(ev.aero.geom),
        is_hand_launch=resolved_launch_method(req) == "hand",
        spec=layout_spec(req.airframe_layout), hotel_w=hotel_power_w(req, design.avionics.energy_power_w),
        assumptions=design.assumptions, generator_w=ev.generator_power_w or None,
        energy_reserve=reserve_fraction(design.params, design.propulsion, design.assumptions),
    )
    return context if design.pod_pass is None else replace(
        context, wiring_kg=lambda match: _wiring_kg(replace(design, match=match), ev.wiring, strict=False))


def _size_powertrain(req: OperationalRequirements, airframe: Airframe, propulsion: Propulsion,
                     params: dict[str, float], assumptions: DesignAssumptions,
                     built: Optional[BuiltMass] = None, kit_structure: Optional[KitStructure] = None) -> _Evaluation:
    """`_size_on` the pod this aircraft gets (`pod_pass.round_pod_reason`): the built mass's kind when there is one, so
    that one closure never mixes the two; else flat, and round again when the flat design sizes past Group 1. A wheeled
    aircraft that closes on the round pod alone keeps it, and its record says why."""
    def on(is_flat: bool) -> _Evaluation:
        return _size_on(req, airframe, propulsion, params, assumptions, built, kit_structure, is_flat)

    if built is not None:
        return on(not built.pod.is_round)
    if round_pod_reason(req) is not None:
        return on(False)
    try:
        flat: _Evaluation = on(True)
    except SizingDivergenceError as exc:
        logger.warning("no flat pod for this %s design: %s", propulsion, exc)
        kept: _Evaluation = on(False)
        if round_pod_reason(req, kept.mtow_out) is not None:
            return kept
        return replace(kept, pack_notes=(*kept.pack_notes, f"round pod kept: with a flat one the design does not close "
                                                           f"({exc})"))
    return flat if round_pod_reason(req, flat.mtow_out) is None else on(False)


def _size_on(req: OperationalRequirements, airframe: Airframe, propulsion: Propulsion,
             params: dict[str, float], assumptions: DesignAssumptions, built: Optional[BuiltMass],
             kit_structure: Optional[KitStructure], is_flat: bool) -> _Evaluation:
    """Size with the propulsion matched (spec 6.5): `size_with_matching` re-sizes with each matched record frozen
    until the re-match repeats it within OPERATING_POINT_REL_TOL (rulings K-38/K-39: matched at its own MTOW); the
    evaluation's design carries the record it was sized with."""
    def size_pass(efficiencies: PropulsionEfficiencies, match: Optional[PropulsionMatch]) -> _Evaluation:
        if match is None:  # pass 0 has no matched cell to round (ruling K2)
            return _size_airfoil(req, airframe, propulsion, params, assumptions, efficiencies, None, built=built,
                                 kit_structure=kit_structure, is_flat=is_flat)
        result: PackSizing[_Evaluation] = size_with_pack(
            lambda pack: _size_airfoil(req, airframe, propulsion, params, assumptions, efficiencies, match, pack,
                                       built, kit_structure, is_flat),
            _pick_pack, lambda ev: ev.mtow_out)
        return replace(result.evaluation, pack_passes=result.passes, pack_notes=result.notes)

    seed: PropulsionEfficiencies = seed_efficiencies(layout_spec(req.airframe_layout),
                                                     assumptions.pusher_efficiency_factor)
    result: MatchedSizing[_Evaluation] = size_with_matching(size_pass, _match_context, seed,
                                                            mtow_of=lambda ev: ev.mtow_out)
    logger.info("%s %s: propulsion set settled after %d matched pass(es)", propulsion, airframe, result.passes)
    _check_settled(result.evaluation)
    # the same set; result.match may carry a note the loop added
    return replace(result.evaluation, design=replace(result.evaluation.design, match=result.match))


def _pick_pack(ev: _Evaluation) -> Battery:
    """The lightest rounded pack at the energy and peak power this sizing needs, over the matched cell's voltage class
    at the matched series count (ruling K3: the bus voltage, and so the matched set, stays valid). For a flat pod the
    lightest together with its pod (`pod_pass.pack_for_pod`)."""
    match: Optional[PropulsionMatch] = ev.design.match
    if match is None:
        raise ValueError("internal: the pack is picked only in a matched pass")
    try:
        needs = (class_cells(match.cell_name), match.series, ev.storage.battery_energy_j, ev.storage.battery_peak_w,
                 ev.design.assumptions)
        if ev.design.pod_pass is None:
            return lightest_pack(*needs)[1]
        return pack_for_pod(ev, rounded_packs(*needs))
    except PackLimitError as exc:  # no pack of the class holds this energy within the part limit
        raise SizingDivergenceError(str(exc)) from exc


def _check_settled(ev: _Evaluation) -> None:
    """Ruling T3-7: the electrical checks that can refuse run on the settled set only (a WiringError when a run's
    current exceeds every gauge); intermediate passes booked the largest gauge instead."""
    _wiring_kg(ev.design, ev.wiring, strict=True)


def _to_output(ev: _Evaluation) -> SizingOutput:
    req, design, aero, storage = ev.design.req, ev.design, ev.aero, ev.storage
    geom = aero.geom
    mtow: float = ev.mtow_out
    group = _group(mtow)
    launch: LaunchMethod = resolved_launch_method(req)
    material_and_launch = _material_and_launch_fields(req, design.assumptions, launch, mtow)
    rails, regulator_kg = _rails(design, ev.wiring)
    weight: float = mtow * G0
    cl_max: float = design.stall_polar.cl_max_3d
    v_loiter: float = loiter_speed(weight, aero, design.cruise_polar.cl_max_3d)
    cl_cruise: float = weight / (0.5 * aero.rho_cruise * req.cruise_speed_ms**2 * geom.wing_area_m2)
    cl_loiter: float = weight / (0.5 * aero.rho_cruise * v_loiter**2 * geom.wing_area_m2)
    is_quad: bool = design.airframe == "quadplane_vtol"
    return SizingOutput(
        mtow_kg=mtow,
        empty_mass_kg=mtow - req.payload_mass_kg - storage.battery_mass_kg - storage.fuel_mass_kg,
        empty_mass_breakdown=ev.empty_breakdown,
        payload_mass_kg=req.payload_mass_kg, fuel_mass_kg=storage.fuel_mass_kg,
        battery_mass_kg=storage.battery_mass_kg,
        wing_area_m2=geom.wing_area_m2, wingspan_m=geom.wingspan_m, mean_chord_m=geom.mean_chord_m,
        aspect_ratio=geom.aspect_ratio, fuselage_length_m=geom.fuselage_length_m,
        fuselage_diameter_m=geom.fuselage_diameter_m, horizontal_tail_area_m2=geom.horizontal_tail_area_m2,
        vertical_tail_area_m2=geom.vertical_tail_area_m2, tail_arm_m=geom.tail_arm_m,
        launch_method=launch, gear_kind=ev.gear.kind, airframe_layout=req.airframe_layout,
        tail_surfaces=geom.tail_surfaces,
        cruise_power_w=ev.cruise_total_w, hover_power_w=ev.trace.peak_hover_w,
        v_stall_ms=math.sqrt(2.0 * weight / (RHO_SEA_LEVEL * geom.wing_area_m2 * cl_max)),
        v_stall_takeoff_ms=math.sqrt(2.0 * weight / (aero.rho_takeoff * geom.wing_area_m2 * cl_max)),
        v_cruise_ms=req.cruise_speed_ms, service_ceiling_m=req.service_ceiling_m, cl_cruise=cl_cruise,
        cl_loiter=cl_loiter,
        v_loiter_ms=v_loiter,
        assumed_ld_cruise=lift_to_drag(cl_cruise, aero.cd0, aero.k),
        dod_group=group, propulsion_type=design.propulsion, airframe_topology=design.airframe,
        airfoil=design.cruise_polar.name, cl_max=cl_max, cd0=aero.cd0, oswald_e=oswald_efficiency(geom.aspect_ratio),
        battery_energy_j=storage.battery_energy_j, battery_peak_power_w=storage.battery_peak_w,
        generator_power_w=ev.generator_power_w, cruise_motor_power_w=ev.trace.max_forward_propulsive_w,
        vtol_thrust_per_motor_n=VTOL_THRUST_TO_WEIGHT * weight / VTOL_ROTOR_COUNT if is_quad else 0.0,
        rotor_diameter_m=_rotor_diameter_m(aero.disk_area_m2),
        energy_reserve_fraction=reserve_fraction(design.params, design.propulsion, design.assumptions),
        root_thickness_scale=design.params[ROOT_THICKNESS_SCALE_KEY],
        gust_rating_ms=gust_rating_ms(design.params),
        phases=ev.trace.phases,
        avionics_mass_kg=design.avionics.mass_kg, avionics_power_w=design.avionics.energy_power_w,
        avionics_set=design.avionics, estimated_wiring_kg=ev.empty_breakdown["wiring"],
        regulated_rails=rails, estimated_regulator_kg=regulator_kg,
        propulsion_match=design.match,
        **pack_output_fields(design.pack, ev.pack_passes, ev.pack_notes,
                             design.match.cell_name if design.match is not None else None),
        **material_and_launch,
        **record_fields(design.pod_pass),
        **_built_fields(design.built),
    )


def _built_fields(built: Optional[BuiltMass]) -> dict[str, object]:
    """The as-built pod and the structure source of a design sized on a built mass (none without one; the closure
    sets the passes and "model estimate")."""
    if built is None:
        return {}
    return {**built_pod_fields(built.pod), "kit_pod_anchor_m": built.pod_anchor_m, "structure_source": "kit"}


def _group(mtow_kg: float) -> Literal[1, 2, 3]:
    try:
        return classify_group(mtow_kg)
    except GroupClassificationError as exc:
        raise BeyondGroup3Error(str(exc)) from exc
    except ValueError as exc:  # a non-physical mass
        raise SizingDivergenceError(str(exc)) from exc


def _material_and_launch_fields(req: OperationalRequirements, assumptions: DesignAssumptions, launch: LaunchMethod,
                                mtow_kg: float) -> dict[str, object]:
    """The wing material with the foam densities it was sized with (EPP only), and the hand-launch throw speed
    (hand launch only; a design over the hand-launch mass limit diverges)."""
    hand_limits: Optional[HandLaunchLimits] = hand_launch_limits(req) if launch == "hand" else None
    if hand_limits is not None and mtow_kg > hand_limits.max_mtow_kg:
        raise SizingDivergenceError(f"hand launch needs MTOW <= {hand_limits.max_mtow_kg:g} kg (the hand-launch "
                                    f"mass limit, at most the Group 1 ceiling); this design sizes to {mtow_kg:.3f} kg, "
                                    f"{ceiling_excess_text(mtow_kg, hand_limits.max_mtow_kg)}")
    return {"wing_material": req.wing_material,
            "hand_launch_throw_speed_ms": None if hand_limits is None else hand_limits.throw_speed_ms,
            **_foam_densities(req, assumptions)}


def _foam_densities(req: OperationalRequirements, assumptions: DesignAssumptions) -> dict[str, Optional[float]]:
    """The foam densities sizing used, carried on the output so the kit builds with the same ones (EPP only)."""
    if req.wing_material != EPP_WING:
        return {"epp_panel_density_kg_m3": None, "epp_block_density_kg_m3": None}
    return {"epp_panel_density_kg_m3": assumptions.epp_panel_density_kg_m3,
            "epp_block_density_kg_m3": assumptions.epp_block_density_kg_m3}


def size_aircraft(
    req: OperationalRequirements,
    overrides: Optional[dict[str, float]] = None,
    assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS,
    built: Optional[BuiltMass] = None,
    kit_structure: Optional[KitStructure] = None,
) -> SizingOutput:
    """Converge a design for `req`, with its payload booked once: a named model at its datasheet mass and power,
    Custom at the stated mass and power. `built` (kit-fix 5.2) fixes the as-built structure items and the pod the
    fuselage drag sees; the design is still matched at its own MTOW (K-38). `kit_structure` (later-queue A) books the
    kit-structure model's pod, tail boom and glue (`kit_structure`) instead of the generic estimate."""
    payload: Optional[Payload] = booked_payload(req)
    sizing: SizingOutput = _size_booked(sizing_requirements(req, payload), overrides, assumptions, built,
                                        kit_structure)
    return sizing if payload is None else sizing.model_copy(update={"payload_name": payload.name})


def _size_booked(
    req: OperationalRequirements,
    overrides: Optional[dict[str, float]],
    assumptions: DesignAssumptions,
    built: Optional[BuiltMass] = None,
    kit_structure: Optional[KitStructure] = None,
) -> SizingOutput:
    """Size `req` as given. With propulsion "auto", size battery-electric first and fall back
    to series-hybrid when electric diverges or breaks the SRS electric envelope (MTOW/endurance)."""
    params: dict[str, float] = _validate_overrides(overrides or {})
    airframe: Airframe = select_airframe(req)
    if req.propulsion_type != "auto":
        return _to_output(_size_powertrain(req, airframe, req.propulsion_type, params, assumptions, built,
                                           kit_structure))
    electric_failure: Optional[SizingDivergenceError] = None
    reason: ChoiceReason = "electric_did_not_close"
    electric_mtow_kg: Optional[float] = None
    tripped: Optional[TrippedLimit] = None
    try:
        electric = _to_output(_size_powertrain(req, airframe, "electric", params, assumptions, built, kit_structure))
        electric_mtow_kg = electric.mtow_kg
        if select_propulsion(req, electric.mtow_kg) == "electric":
            return _with_choice(electric, _choice("electric", None, electric_mtow_kg, None))
        reason = "outside_electric_envelope"
        tripped = tripped_electric_limit(req, electric.mtow_kg)
        logger.info("Electric design (%.1f kg) is outside the electric envelope; sizing series-hybrid",
                    electric.mtow_kg)
    except SizingDivergenceError as exc:
        electric_failure = exc
        logger.info("electric sizing failed (%s); falling back to series-hybrid", exc)
    try:
        hybrid = _to_output(_size_powertrain(req, airframe, "series_hybrid", params, assumptions, built, kit_structure))
    except SizingDivergenceError as exc:
        raise _neither_closes(electric_failure, exc) from (electric_failure or exc)
    return _with_choice(hybrid, _choice("series_hybrid", reason, electric_mtow_kg, tripped))


def _choice(chosen: Propulsion, reason: Optional[ChoiceReason], electric_mtow_kg: Optional[float],
            limit_tripped: Optional[TrippedLimit]) -> PropulsionChoice:
    """The record of an auto choice, with the electric limits as they stand at sizing time. Read through `topology`
    as `select_propulsion` reads them, so the record holds the limits the decision used (final review M5)."""
    return PropulsionChoice(chosen=chosen, reason=reason, electric_mtow_kg=electric_mtow_kg,
                            limit_tripped=limit_tripped, max_mtow_kg=topology.ELECTRIC_MAX_MTOW_KG,
                            max_endurance_h=topology.ELECTRIC_MAX_ENDURANCE_H)


def _with_choice(sizing: SizingOutput, choice: PropulsionChoice) -> SizingOutput:
    """`sizing` carrying the record of why auto picked its powertrain."""
    return sizing.model_copy(update={"propulsion_choice": choice})


def _neither_closes(electric: Optional[SizingDivergenceError],
                    hybrid: SizingDivergenceError) -> SizingDivergenceError:
    """The auto-propulsion failure, carrying both powertrains' reasons when electric failed too (later-queue Task 15:
    since small hybrids match real gensets, the hybrid can fail on a mass limit, and the message must still name the
    electric design's own mass). When the hybrid fallback failed on propulsion matching it stays a
    PropulsionMatchError (so the critic can point at the propulsion stage)."""
    reasons: str = f"electric: {electric}; series hybrid: {hybrid}" if electric is not None else str(hybrid)
    kind = NeitherPowertrainMatchError if isinstance(hybrid, PropulsionMatchError) else NeitherPowertrainError
    return kind(f"Neither powertrain closes the mission: {reasons}")
