"""Collision-free internal packaging solved for static margin, plus full-aircraft inertia (SRS 4.3).

Fixed stations come from `components` (tractor motor, an external payload's chin turret, tank on the neutral point so
fuel burn causes no CG shift, generator aft of the tank; the external avionics - GPS mast, pitot - from
`electrical.placement`). An internal payload's station in the constant section is solved jointly with the sliders
(`_solved_payload`: the first candidate, centre outwards and clear of the hybrid stack and the kit structure, where
they find slots with the margin in band). The battery and avionics bay (the named avionics boxes; a pre-avionics
BOM's lumped tray) slide along x independently - tray scanned, battery solved with scipy `minimize_scalar` inside
each free interval - until SM = (X_np - X_cg) / MAC is centred in the layout's static-margin band. A slot is free
only if the part clears every other part and boom and fits the local skin radius; the final OML-solid containment
check counts any skin interference as a collision.

Airframe mass comes from the laser-cut kit when one can be built (Group 1-2): kit parts, tubes, stock,
covering and glue plus the residual landing gear. Two passes: the kit is first built around the fixed parts
(estimate for the slider solve, and its socket tubes, wing-box plates and bulkheads become 3D obstacles kept
STRUCTURE_CLEARANCE_M away; the sliders sit as low as their former openings allow, R23), then
rebuilt around every placed part for exact openings and the final mass. When no kit can be built - in either
pass - packing falls back to the shell model with `kit_warning` saying why: the composite OML shell
(rho = 1600 kg/m^3, thickness derived) carries the sized airframe mass minus ribs and spars. Discrete parts use
their actual COTS masses, so the as-built mass exposes any catalog-snapping growth for the critic's
MTOW-convergence check.
"""

import logging
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Mapping, Optional, Sequence

import build123d as bd
import numpy as np
from scipy.optimize import minimize_scalar

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.requirements import EPP_WING
from src.schemas.state import NO_KIT_PREFIX, AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.aero_cad import components as parts
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.components import (  # noqa: F401  (re-exported for callers)
    COMPONENT_GAP_M,
    PlacedComponent,
    count_collisions,
    overlap_volume_m3,
)
from src.tools.aero_cad.clearance import PropClearance, prop_clearance
from src.tools.aero_cad.layout import AircraftLayout, PropellerStation
from src.tools.aero_cad.mesh_export import export_viewer_model
from src.tools.electrical import placement
from src.tools.electrical.rc_loss_script import BUILD_SHEET_NOTES
from src.tools.electrical.wiring import (WIRING_ITEM_PREFIX, WireRun, electrical_section, routed_wiring,
                                         wiring_mass_items, write_connections_csv)
from src.schemas.electrical_files import CONNECTIONS_FILE, ELECTRICAL_SUBDIR
from src.tools.aero_cad.structure import COMPOSITE_DENSITY_KG_M3, WingStructure, build_wing_structure
from src.tools.fabrication.build_kit import build_kit, kit_eligible
from src.tools.fabrication.kit import Kit, KitUnavailable, with_clearance_notes
from src.tools.fabrication.spar_insert_plan import CapacityRecord, refusal_capacity
from src.tools.fabrication.kit_export import KitFiles, KitSolids, export_kit, kit_solid_sets, remove_kit_files
from src.tools.as_built.ledger import ledger_from_entries
from src.tools.fabrication.kit_mass import GEAR_NAME, KitMassEntry, kit_mass_entries, residual_gear_item
from src.tools.fabrication.kit_pod import fits_kit, seat_low
from src.tools.fabrication.kit_structure import Box3, clear_payload_stations, clear_of_structure, structure_boxes
from src.tools.sizing import layouts
from src.tools.sizing.layouts import StaticMarginBand
from src.tools.gear import GearGeometry, PropellerDisc
from src.tools.sizing.mass_model import PropulsionLoads, airframe_mass_kg, as_built_gear, booked_systems_kg
from src.tools.sizing.mission_solver import VTOL_ROTOR_COUNT
from src.tools.sizing.propulsion_loop import matched_hardware

logger = logging.getLogger(__name__)

SLIDER_SCAN_POINTS: Final[int] = 400
WIRING_RESOLVE_MAX_PASSES: Final[int] = 3  # re-solves with the routed wiring held fixed (fixed-point iteration)
WIRING_RESOLVE_TOL_M: Final[float] = 1e-3  # converged when no slider moves more than this between solves
TRAY_SCAN_POINTS: Final[int] = 80
STEP_IMPORT_TO_M: Final[float] = 1e-3  # OCC's STEP reader always returns millimetres
# The trimmed STEP's skin may differ from OpenVSP's own measure by this much. OpenVSP measures a faceted mesh, 0.1-0.35 %
# low on the reference designs (2026-12-23); the smallest tail surface is 5.6 % of the skin or more (G3's H-tail), the
# tail boom 0.7-2 %.
OML_SKIN_TOLERANCE: Final[float] = 0.01
KIT_FILES_PREFIX: Final[str] = "kit files could not be written: "
KIT_SOLIDS_PREFIX: Final[str] = "kit solids could not be built: "
KIT_CLEANUP_PREFIX: Final[str] = "stale kit files could not be removed: "
WARNING_SEPARATOR: Final[str] = "; "

class CADPackingError(RuntimeError):
    """The aircraft cannot be packaged (e.g. no airframe mass left, or no collision-free slot)."""


class OmlNotWatertightError(CADPackingError):
    """OpenVSP's trimmed OML STEP holds no solid (it could not trim the surfaces into a closed shell)."""


class PackingSlotError(CADPackingError):
    """No collision-free, skin-contained fuselage slot for the battery or avionics bay."""


class OmlNotWatertightError(CADPackingError):
    """The OpenVSP OML's trimmed STEP holds no solid (OpenVSP's "STEP cutout lies in no face" trim failure) at this
    layout: the wing station decides it, so the balance search books the station infeasible (Task 18)."""


@dataclass(frozen=True)
class PackingResult:
    components: tuple[PlacedComponent, ...]
    mass: mp.MassProperties
    static_margin: float
    band: StaticMarginBand  # the layout's band the margin is judged against
    collision_count: int  # part-part and part-boom overlaps, external avionics in the OML, one for a prop strike
    containment_violations: int  # internal parts poking through the OML
    shell_areal_density_kg_m2: float  # 0.0 with a kit
    oml: bd.Shape
    structure: Optional[WingStructure]  # shell-model fallback only (None with a kit)
    propeller: PropellerStation  # the packed propeller station, with the BOM's diameter
    gear: GearGeometry  # the real gear: as-built CG and the layout's propeller
    clearance: PropClearance  # a tail or ground strike is counted in `collision_count`
    kit: Optional[Kit] = None
    kit_warning: Optional[str] = None  # why there is no kit, when there is none
    mass_items: tuple[mp.MassItem, ...] = ()  # the items combined into `mass`
    kit_items: tuple[mp.MassItem, ...] = ()  # the kit's own mass items (empty without a kit); exports reuse them
    settings: FabricationSettings = DEFAULT_FABRICATION  # what the kit was built with (its export uses them too)
    wiring: tuple[WireRun, ...] = ()  # the routed runs booked in `mass_items` (none: the estimate stays booked)
    pod_m: Optional[tuple[float, float]] = None  # the packed layout's pod (diameter, length): what is built
    as_built_ledger: Optional[Mapping[str, float]] = None  # `mass_items` under sizing's keys (None: shell model)
    capacity: Optional[CapacityRecord] = None  # the wing spar refusal that left it without a kit (Task 6g's gate)

    @property
    def interference_count(self) -> int:
        return self.collision_count + self.containment_violations

    @property
    def is_balanced(self) -> bool:
        return self.band.minimum <= self.static_margin <= self.band.maximum and self.interference_count == 0


# ------------------------------------------------------------------------------- slider solver ---
@dataclass(frozen=True)
class _Balance:
    """Mass and x-moment of everything already placed, plus the SM reference."""

    static_mass: float
    static_moment: float
    x_np: float
    mac: float
    target: float  # static margin the sliders aim for

    def sm_error(self, extra_mass: float, extra_moment: float) -> float:
        x_cg: float = (self.static_moment + extra_moment) / (self.static_mass + extra_mass)
        return ((self.x_np - x_cg) / self.mac - self.target) ** 2


@dataclass(frozen=True)
class _KitRules:
    """Slot rules when the airframe is a kit: structure boxes to clear, former openings and crutch rails to fit
    (R23, R28)."""

    boxes: tuple[Box3, ...]
    settings: FabricationSettings


def _is_clear(item: PlacedComponent, obstacles: Sequence[PlacedComponent], layout: AircraftLayout,
              kit: Optional[_KitRules] = None) -> bool:
    """x-clear of every other component; with a kit, also clear of its structure and inside its former openings
    with crutch rails to spare (R28; this replaces the shell model's radial margin), else inside that margin."""
    gap = COMPONENT_GAP_M
    clear_x: bool = all(item.x_max + gap <= o.x_min or item.x_min >= o.x_max + gap for o in obstacles)
    if kit is None:
        return clear_x and parts.fits_radially(item, layout)
    return clear_x and clear_of_structure(item, kit.boxes) and fits_kit(item, layout, kit.settings)


def _center_bounds(item: PlacedComponent, layout: AircraftLayout) -> tuple[float, float]:
    half: float = item.size_m[0] / 2
    lo, hi = COMPONENT_GAP_M + half, layout.fuselage_length_m - COMPONENT_GAP_M - half
    if hi <= lo:
        raise PackingSlotError(f"{item.name} ({item.size_m[0]:.2f} m) is longer than the fuselage")
    return lo, hi


def _clear_intervals(grid: np.ndarray, clear: np.ndarray) -> list[tuple[float, float]]:
    """Contiguous runs of free grid points as (first, last) positions."""
    intervals: list[tuple[float, float]] = []
    start: Optional[float] = None
    prev: float = float(grid[0])
    for x, ok in zip(grid, clear):
        if ok and start is None:
            start = float(x)
        if not ok and start is not None:
            intervals.append((start, prev))
            start = None
        prev = float(x)
    if start is not None:
        intervals.append((start, prev))
    return intervals


def _solve_slider(item: PlacedComponent, obstacles: Sequence[PlacedComponent], balance: _Balance,
                  layout: AircraftLayout, extra: tuple[float, float] = (0.0, 0.0),
                  kit: Optional[_KitRules] = None) -> float:
    """Centre x of `item` closest to the balance's target margin among free positions: scan for free intervals, then
    bounded Brent (`minimize_scalar`) inside each. `extra` = (mass, x-moment) of other placed sliders."""
    lo, hi = _center_bounds(item, layout)

    def err(x: float) -> float:
        return balance.sm_error(extra[0] + item.mass_kg, extra[1] + item.mass_kg * x)

    grid = np.linspace(lo, hi, SLIDER_SCAN_POINTS)
    free = np.array([_is_clear(item.at_x(float(x)), obstacles, layout, kit) for x in grid])
    intervals = _clear_intervals(grid, free)
    if not intervals:
        raise PackingSlotError(f"no free fuselage slot for the {item.name}")
    candidates = [a if b <= a else float(minimize_scalar(err, bounds=(a, b), method="bounded").x) for a, b in intervals]
    return min(candidates, key=err)


def _solve_battery_and_tray(battery: PlacedComponent, tray: PlacedComponent, obstacles: Sequence[PlacedComponent],
                            balance: _Balance, layout: AircraftLayout, kit: Optional[_KitRules] = None,
                            tray_cg_offset_m: float = 0.0,
                            battery_cg_offset_m: float = 0.0) -> tuple[PlacedComponent, PlacedComponent]:
    """Slide both independently: scan tray positions and, for each, solve the battery position. The tray's mass acts
    `tray_cg_offset_m` aft of its centre (the avionics bay's composite CG), the battery's `battery_cg_offset_m` (its
    group with an in-line power module)."""
    lo, hi = _center_bounds(tray, layout)
    best: Optional[tuple[float, PlacedComponent, PlacedComponent]] = None
    for x_tray in np.linspace(lo, hi, TRAY_SCAN_POINTS):
        placed_tray = tray.at_x(float(x_tray))
        if not _is_clear(placed_tray, obstacles, layout, kit):
            continue
        moment: float = tray.mass_kg * (float(x_tray) + tray_cg_offset_m) + battery.mass_kg * battery_cg_offset_m
        extra = (tray.mass_kg, moment)
        try:
            x_bat: float = _solve_slider(battery, [*obstacles, placed_tray], balance, layout, extra, kit)
        except PackingSlotError:
            continue
        error: float = balance.sm_error(extra[0] + battery.mass_kg, extra[1] + battery.mass_kg * x_bat)
        if best is None or error < best[0]:
            best = (error, battery.at_x(x_bat), placed_tray)
    if best is None:
        raise PackingSlotError(f"no free fuselage slots for the battery and {tray.name.replace('_', ' ')}")
    return best[1], best[2]


# ---------------------------------------------------------------------------------------- shell ---
def _load_oml(oml_step: Path) -> bd.Shape:
    if not oml_step.is_file():
        raise FileNotFoundError(f"OML STEP not found: {oml_step}")
    imported: bd.Shape = bd.import_step(str(oml_step)).scale(STEP_IMPORT_TO_M)
    solids = imported.solids()
    if not solids:
        raise OmlNotWatertightError(f"OML STEP {oml_step} has no solid: the surface is not watertight")
    # Solids only: OpenVSP's trimmed STEP also carries wire-edge compounds, and a boolean against the whole compound
    # returns the probe itself (every part would look inside the OML: interference and containment checks break).
    # Several solids are fused, so an overlap (an unfused wing root in the pod) is counted once, never summed.
    return solids[0] if len(solids) == 1 else solids[0].fuse(*solids[1:]).clean()


def fuse_booms(oml_step: Path, layout: AircraftLayout) -> None:
    """Rewrite the trimmed STEP of an aircraft without its booms with the layout's boom tubes fused on."""
    booms: list[bd.Shape] = [c.solid() for c in parts.boom_obstacles(layout)]
    whole: bd.Shape = booms[0].fuse(*booms[1:], *_load_oml(oml_step).solids())
    if not bd.export_step(bd.Compound(whole.solids()), str(oml_step), unit=bd.Unit.M):
        raise CADPackingError(f"STEP export failed: {oml_step}")


def check_oml_whole(oml_step: Path, openvsp_skin_m2: float) -> None:
    """Raise OmlNotWatertightError unless the trimmed STEP holds the whole aircraft in valid faces: OpenVSP can also
    leave a solid that is only a splinter of it, or one whose faces do not close, which would be packed and weighed as
    the aircraft."""
    oml: bd.Shape = _load_oml(oml_step)
    if not oml.is_valid:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid with invalid faces")
    skin: float = oml.area
    if abs(skin / openvsp_skin_m2 - 1.0) > OML_SKIN_TOLERANCE:
        raise OmlNotWatertightError(f"OML STEP {oml_step} holds a solid with {skin:.4f} m2 of the aircraft's "
                                    f"{openvsp_skin_m2:.4f} m2 of skin: the surface is not watertight")


def sized_airframe_mass_kg(sizing: SizingOutput) -> float:
    """Structure, booms and landing gear from the sizing build-up (no propulsion/avionics/systems/wiring). The propulsion
    taken out is what sizing booked: the matched set's parts, or the power-scaled estimate in a pre-matching record."""
    rotors: int = VTOL_ROTOR_COUNT if sizing.airframe_topology == "quadplane_vtol" else 0
    match = sizing.propulsion_match
    loads = PropulsionLoads(
        cruise_motor_power_w=sizing.cruise_motor_power_w,
        vtol_total_thrust_n=sizing.vtol_thrust_per_motor_n * VTOL_ROTOR_COUNT,
        generator_power_w=sizing.generator_power_w,
        fuel_mass_kg=sizing.fuel_mass_kg,
        matched=matched_hardware(match, rotors) if match is not None else None,
    )
    return airframe_mass_kg(sizing.empty_mass_kg, loads, sizing.avionics_mass_kg,
                            booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg))


def _shell_areal_density(airframe_kg: float, wing: WingStructure, oml: bd.Shape) -> float:
    structure_kg: float = wing.rib_mass_kg + wing.spar_mass_kg
    if airframe_kg <= structure_kg:
        raise CADPackingError(
            f"no mass left for the airframe shell: sized airframe {airframe_kg:.3f} kg <= "
            f"ribs/spars {structure_kg:.3f} kg"
        )
    return (airframe_kg - structure_kg) / oml.area


def _structure_items(oml: bd.Shape, wing: WingStructure, areal_density: float) -> list[mp.MassItem]:
    return [
        mp.shell_item("oml_shell", oml, areal_density),
        *(mp.solid_item(f"rib_{i}", r, COMPOSITE_DENSITY_KG_M3) for i, r in enumerate(wing.ribs)),
        *(mp.solid_item(f"spar_{i}", s, COMPOSITE_DENSITY_KG_M3) for i, s in enumerate(wing.spars)),
    ]


# ---------------------------------------------------------------------------------- airframe mass ---
@dataclass(frozen=True)
class _Airframe:
    """Airframe mass items (kit or shell model) and the kit structure the sliders must avoid."""

    items: tuple[mp.MassItem, ...]
    boxes: tuple[Box3, ...] = ()
    kit: Optional[Kit] = None
    kit_warning: Optional[str] = None
    structure: Optional[WingStructure] = None
    shell_areal_density_kg_m2: float = 0.0
    kit_items: tuple[mp.MassItem, ...] = ()  # the kit's own items (in `items`, without the residual gear)
    kit_entries: tuple[KitMassEntry, ...] = ()  # `kit_items` with what each was cut from (the ledger maps them)
    capacity: Optional[CapacityRecord] = None  # the wing spar refusal behind the shell fallback (Task 6g's gate)


def _shell_airframe(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, oml: bd.Shape,
                    warning: str) -> _Airframe:
    wing: WingStructure = build_wing_structure(layout, airfoil)
    areal: float = _shell_areal_density(sized_airframe_mass_kg(sizing), wing, oml)
    return _Airframe(tuple(_structure_items(oml, wing, areal)), kit_warning=warning, structure=wing,
                     shell_areal_density_kg_m2=areal)


def _gear_items(sizing: SizingOutput, layout: AircraftLayout, gear: GearGeometry) -> tuple[mp.MassItem, ...]:
    """The residual landing-gear item the kit does not cut (none for a gearless design)."""
    item = residual_gear_item(sizing, layout, gear)
    return () if item is None else (item,)


def _kit_airframe(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                  placed: Sequence[PlacedComponent], settings: FabricationSettings, gear: GearGeometry) -> _Airframe:
    """Raises KitUnavailable when the kit cannot be built around `placed`."""
    kit: Kit = build_kit(sizing, layout, airfoil, placed, settings)
    entries = tuple(kit_mass_entries(kit, settings))
    kit_items = tuple(e.item for e in entries)
    return _Airframe((*kit_items, *_gear_items(sizing, layout, gear)), structure_boxes(kit, settings),
                     kit=kit, kit_items=kit_items, kit_entries=entries)


def _airframe(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, oml: bd.Shape,
              placed: Sequence[PlacedComponent], settings: FabricationSettings, gear: GearGeometry) -> _Airframe:
    """The kit built around `placed`, or the shell model when no kit can be built: a kit failure never fails the
    run, whatever raised it. Group 3+ designs expect no kit (info); any other failure is a warning, and an
    unexpected error is logged with its traceback."""
    try:
        return _kit_airframe(sizing, layout, airfoil, placed, settings, gear)
    except KitUnavailable as exc:
        warning = f"{NO_KIT_PREFIX}{exc}"
        expected: bool = not kit_eligible(sizing)
        logger.log(logging.INFO if expected else logging.WARNING, "%s - using the shell mass model", warning)
        return replace(_shell_airframe(sizing, layout, airfoil, oml, warning), capacity=refusal_capacity(exc))
    except Exception as exc:  # noqa: BLE001 - geometry-kernel errors must not fail the run either
        warning = f"{NO_KIT_PREFIX}unexpected error building the kit ({type(exc).__name__}: {exc})"
        logger.exception("%s - using the shell mass model", warning)
    return _shell_airframe(sizing, layout, airfoil, oml, warning)


# ------------------------------------------------------------------------------------- packing ---
def _sliders(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
             kit: Optional[_KitRules]) -> tuple[PlacedComponent, PlacedComponent]:
    """Battery and avionics bay on the axis, or seated as low as their former openings allow when the airframe is a
    kit."""
    battery, tray = parts.sliders(sizing, bom)
    if kit is None:
        return battery, tray
    d = layout.fuselage_diameter_m
    return seat_low(battery, d, kit.settings), seat_low(tray, d, kit.settings)


def _place_sliders(sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput, layout: AircraftLayout,
                   fixed: Sequence[PlacedComponent], airframe: _Airframe, settings: FabricationSettings,
                   band: StaticMarginBand,
                   wiring: Sequence[mp.MassItem] = ()) -> tuple[PlacedComponent, PlacedComponent]:
    """Solve battery + bay for static margin against `airframe`'s mass, under its rules (kit or shell). Only fixed
    parts reaching into the pod's cross-section are slot obstacles (a GPS on its mast above the skin is not).
    `wiring`: routed runs held where an earlier solve routed them, replacing the estimate the bay carries."""
    static_items = [*airframe.items, *(c.mass_item() for c in fixed), *wiring]
    balance = _Balance(sum(i.mass_kg for i in static_items), sum(i.mass_kg * i.cg_m[0] for i in static_items),
                       aero.x_np_m, layout.wing.mac_m, band.target)
    booms = parts.boom_obstacles(layout)
    half: float = layout.fuselage_diameter_m / 2
    on_axis = [c for c in (*fixed, *booms) if abs(c.center_m[1]) < half and c.center_m[2] - c.size_m[2] / 2 < half]
    rules = None if airframe.kit is None else _KitRules(airframe.boxes, settings)
    bay = placement.avionics_bay(sizing, bom)
    battery, tray = _sliders(sizing, bom, layout, rules)
    offset: float = bay.cg_offset_m  # members at their own x (review M4)
    if wiring:  # the bay without its estimate: the members' moment about the centre is unchanged
        tray = replace(tray, mass_kg=tray.mass_kg - bay.wiring_kg)
        offset *= bay.envelope.mass_kg / tray.mass_kg
    return _solve_battery_and_tray(battery, tray, on_axis, balance, layout, rules, offset,
                                   placement.battery_group(sizing, bom).cg_offset_m)


def _with_bom_propeller(layout: AircraftLayout, bom: SelectedBOM) -> AircraftLayout:
    """The layout with the BOM's propeller diameter on its station (a layout built without the BOM has 0 there). A
    boom-end pusher's station depends on the diameter, so one placed for another propeller is refused."""
    diameter: float = bom.cruise_propeller.diameter_m
    station: PropellerStation = layout.propeller
    if station.is_pusher and not math.isclose(station.diameter_m, diameter):
        raise CADPackingError(f"the pusher station was placed for a {station.diameter_m:.3f} m propeller but the "
                              f"BOM's is {diameter:.3f} m: build the layout with propeller_diameter_m from the BOM")
    return replace(layout, propeller=replace(station, diameter_m=diameter))


def _check_motor_mount(layout: AircraftLayout, bom: SelectedBOM) -> None:
    """A boom-end pusher's motor must fit between the boom end and the hub (the mount length), else it would run
    into the boom: refuse it with the two lengths rather than report an unexplained collision."""
    station: PropellerStation = layout.propeller
    boom = layout.tail_boom
    if not station.is_pusher or boom is None:
        return
    mount: float = station.x_m - boom.x_end_m
    motor: float = bom.cruise_motor.length_m
    if motor > mount:
        raise CADPackingError(f"the cruise motor ({motor:.3f} m long) does not fit the boom-end mount ({mount:.3f} m "
                              f"from the boom end to the propeller hub)")


def log_strike(clearance: PropClearance, level: int) -> None:
    """Log a propeller strike (a collision-class failure) at `level`; nothing when the propeller clears."""
    if clearance.strikes:
        ground: str = "n/a" if clearance.ground_m is None else f"{clearance.ground_m:.3f}"
        logger.log(level, "propeller strike: tail gap %.3f m, ground clearance %s m", clearance.tail_gap_m, ground)


def _propeller_disc(layout: AircraftLayout) -> PropellerDisc:
    p = layout.propeller
    return PropellerDisc(p.x_m, p.z_m, p.diameter_m)


def _final_mass(sizing: SizingOutput, layout: AircraftLayout, final: _Airframe, components: Sequence[PlacedComponent],
                extra: Sequence[mp.MassItem] = ()) -> tuple[tuple[mp.MassItem, ...], GearGeometry]:
    """Mass items with the real gear: built at the packed CG (the sliders solved for the target-CG gear), whose
    residual mass replaces the estimate's in a kit. The shell model's gear stays inside the sized airframe mass.
    `extra`: mass carried without a solid (the systems and wiring booked at the avionics bay)."""
    placed = (*(c.mass_item() for c in components), *extra)
    estimate = (*final.items, *placed)
    gear: GearGeometry = as_built_gear(sizing, mp.combine(list(estimate)).cg_m[0], _propeller_disc(layout))
    if final.kit is None:
        return estimate, gear
    return (*final.kit_items, *_gear_items(sizing, layout, gear), *placed), gear


def _noted_kit(kit: Optional[Kit], clearance: PropClearance) -> Optional[Kit]:
    """The kit with the folding-propeller build note when the packed propeller needs one (belly landing)."""
    return None if kit is None else with_clearance_notes(kit, clearance.needs_folding_prop)


@dataclass(frozen=True)
class _Packed:
    """The airframe the parts were finally placed against, every placed solid, and mass carried without a solid."""

    airframe: _Airframe
    components: tuple[PlacedComponent, ...]
    extra: tuple[mp.MassItem, ...]  # the systems and wiring booked at the avionics bay


def _expanded(groups: tuple[placement.AvionicsBay, placement.AvionicsBay],
              sliders: tuple[PlacedComponent, PlacedComponent]) -> tuple[tuple[PlacedComponent, ...],
                                                                         tuple[mp.MassItem, ...]]:
    """The battery group's members (the battery, and an in-line power module) and the bay's members where their
    envelopes were placed, and the mass booked at the bay."""
    (battery_group, bay), (battery, envelope) = groups, sliders
    return ((*battery_group.placed(battery.center_m), *bay.placed(envelope.center_m)),
            bay.systems_items(envelope.center_m))


# ------------------------------------------------------------------------------ payload station ---
_Others = tuple[PlacedComponent, Sequence[PlacedComponent], Sequence[PlacedComponent]]  # (motor, hybrid, lift motors)
_Design = tuple[SizingOutput, SelectedBOM, AeroStabilityOutput, AircraftLayout]


def _fixed_parts(bom: SelectedBOM, layout: AircraftLayout, item: PlacedComponent,
                 others: _Others) -> list[PlacedComponent]:
    """Every part at a fixed station with the payload `item` where it was placed (the GPS mast keeps clear of it)."""
    motor, hybrid, lift = others
    return [motor, item, *hybrid, *lift, *placement.external_avionics(bom, layout, item)]


def _screening_airframe(design: _Design, shape: tuple[bd.Shape, AirfoilShape, GearGeometry],
                        placed: Sequence[PlacedComponent], settings: FabricationSettings) -> _Airframe:
    """The airframe payload stations are screened against: the kit built around `placed` (every fixed part but the
    payload; its structure is the payload's keep-out), else the shell model. A kit refusal is quiet (pass 1 reports
    it); any other error is logged as an error with its traceback (final review M5) before the shell model is used,
    as `_airframe` never fails the run on it."""
    sizing, _, _, layout = design
    oml, airfoil, gear = shape
    try:
        return _kit_airframe(sizing, layout, airfoil, placed, settings, gear)
    except (KitUnavailable, layouts.PusherBoomClearanceError) as exc:
        logger.debug("payload stations screened without a kit (%s: %s)", type(exc).__name__, exc)
        warning = f"{NO_KIT_PREFIX}{exc}"
    except Exception as exc:  # noqa: BLE001 - geometry-kernel errors must not fail the run (`_airframe`)
        logger.exception("payload stations screened without a kit: unexpected error building the kit")
        warning = f"{NO_KIT_PREFIX}unexpected error building the kit ({type(exc).__name__}: {exc})"
    return _shell_airframe(sizing, layout, airfoil, oml, warning)


def _screened_margin(design: _Design, fixed: Sequence[PlacedComponent], airframe: _Airframe,
                     settings: FabricationSettings, band: StaticMarginBand) -> float:
    """Static margin with battery + bay solved against `airframe` as the packing solves them (`_wired_sliders`) and
    the routed runs booked in place of sizing's wiring estimate, as `pack_layout` books them: the estimate sits at the
    avionics bay, and on a pusher whose bay is forward that misjudged the margin by about 0.1 (Tasks 11b, 11c).
    Differs from the packed margin by the kit's payload parts (the screening kit is built without the payload);
    raises PackingSlotError when the sliders find no slot."""
    sizing, bom, aero, layout = design
    placed, extra = _wired_sliders((sizing, bom, aero, layout, fixed), airframe, settings, band, logging.DEBUG)
    runs = routed_wiring(sizing, bom, layout, (*fixed, *placed))
    items = [*airframe.items, *(c.mass_item() for c in (*fixed, *placed)), *_with_routed_wiring(extra, runs)]
    return (aero.x_np_m - mp.combine(items).cg_m[0]) / layout.wing.mac_m


def _payload_stations(design: _Design, hybrid: Sequence[PlacedComponent], airframe: _Airframe) -> list[float]:
    """`clear_payload_stations` (centre outwards, clear of the hybrid stack and the kit structure), or the station
    rule's single fallback when none is clear (the collision count then reports the overlap)."""
    sizing, bom, _, layout = design
    stations = clear_payload_stations(bom, layout, hybrid, airframe.boxes)
    return stations or [parts.internal_payload_x_m(bom.built_payload.length_m, layout, hybrid,
                                                   parts.slider_run_m(sizing, bom))]


def _solved_payload(design: _Design, shape: tuple[bd.Shape, AirfoilShape, GearGeometry], others: _Others,
                    settings: FabricationSettings, band: StaticMarginBand) -> PlacedComponent:
    """The payload solved jointly with the sliders (ledger ruling, Task 3): an internal one at the first candidate
    station (`_payload_stations`) where the battery and avionics bay find slots with the static margin in band, else
    at the one whose margin comes nearest the band's target (the balance search moves the wing from there); an
    external one at the chin. Raises PackingSlotError when no station leaves the sliders a slot (the critic then
    lengthens the pod). The screened margin is taken against a kit built without the payload, so the packed margin can
    differ slightly from it."""
    _, bom, _, layout = design
    if parts.internal_payload_box(bom) is None:
        return parts.payload(bom, layout)
    motor, hybrid, lift = others
    screen = _screening_airframe(design, shape, [motor, *hybrid, *lift], settings)
    best: Optional[tuple[float, PlacedComponent]] = None
    for x in _payload_stations(design, hybrid, screen):
        item = parts.payload(bom, layout, x_m=x)
        try:
            margin = _screened_margin(design, _fixed_parts(bom, layout, item, others), screen, settings, band)
        except PackingSlotError:
            continue
        if band.minimum <= margin <= band.maximum:
            return item
        if best is None or abs(margin - band.target) < best[0]:
            best = (abs(margin - band.target), item)
    if best is None:
        raise PackingSlotError("no free fuselage slots for the battery and avionics bay at any payload station")
    return best[1]


def _pack_parts(sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput, layout: AircraftLayout,
                shape: tuple[bd.Shape, AirfoilShape, GearGeometry], settings: FabricationSettings,
                band: StaticMarginBand) -> _Packed:
    """Fixed parts (incl. the external avionics, the payload solved with the sliders: `_solved_payload`), then
    battery + avionics bay solved against the pass-1 airframe; pass 2 rebuilds a kit around every placed part, and
    the sliders are re-solved if it falls back to the shell. `shape` = (OML, airfoil, the residual gear at the target
    CG)."""
    oml, airfoil, target_gear = shape
    others: _Others = (parts.cruise_motor(bom, layout), parts.hybrid_parts(sizing, bom, layout, aero.x_np_m),
                       parts.vtol_motors(bom, layout))
    item = _solved_payload((sizing, bom, aero, layout), shape, others, settings, band)
    fixed = _fixed_parts(bom, layout, item, others)
    estimate: _Airframe = _airframe(sizing, layout, airfoil, oml, fixed, settings, target_gear)
    inputs = (sizing, bom, aero, layout, fixed)
    sliders, extra = _wired_sliders(inputs, estimate, settings, band)
    final = (estimate if estimate.kit is None
             else _airframe(sizing, layout, airfoil, oml, (*fixed, *sliders), settings, target_gear))
    if estimate.kit is not None and final.kit is None:
        sliders, extra = _wired_sliders(inputs, final, settings, band)
    return _Packed(final, (*fixed, *sliders), extra)


_SliderInputs = tuple[SizingOutput, SelectedBOM, AeroStabilityOutput, AircraftLayout, Sequence[PlacedComponent]]


def _wired_sliders(inputs: _SliderInputs, airframe: _Airframe, settings: FabricationSettings,
                   band: StaticMarginBand, cap_log_level: int = logging.WARNING,
                   ) -> tuple[tuple[PlacedComponent, ...], tuple[mp.MassItem, ...]]:
    """Battery + bay solved with the bay carrying sizing's wiring estimate, then (when the design routes its wiring)
    re-solved with the runs routed from the previous solve held as fixed masses until neither slider moves more than
    WIRING_RESOLVE_TOL_M (at most WIRING_RESOLVE_MAX_PASSES re-solves), so the routed wiring's CG is in the balance
    (rulings A2, M5). The final runs are routed again from the returned positions. A re-solve stopped at the cap is
    logged at `cap_log_level` (the payload-station screen runs it quietly: only the packing's own solve warns)."""
    sizing, bom, aero, layout, fixed = inputs
    groups = (placement.battery_group(sizing, bom), placement.avionics_bay(sizing, bom))
    sliders = _place_sliders(sizing, bom, aero, layout, fixed, airframe, settings, band)
    for _ in range(WIRING_RESOLVE_MAX_PASSES):
        runs = routed_wiring(sizing, bom, layout, (*fixed, *_expanded(groups, sliders)[0]))
        if not runs:
            break
        moved = _place_sliders(sizing, bom, aero, layout, fixed, airframe, settings, band, wiring_mass_items(runs))
        shift: float = max(abs(a.center_m[0] - b.center_m[0]) for a, b in zip(sliders, moved))
        sliders = moved
        if shift < WIRING_RESOLVE_TOL_M:
            break
    else:
        logger.log(cap_log_level, "routed-wiring re-solve stopped at its cap of %d passes without converging (last "
                   "slider shift %.4f m > %.4f m): the static margin carries the last solve", WIRING_RESOLVE_MAX_PASSES,
                   shift, WIRING_RESOLVE_TOL_M)
    return _expanded(groups, sliders)


def _with_routed_wiring(extra: Sequence[mp.MassItem], runs: Sequence[WireRun]) -> tuple[mp.MassItem, ...]:
    """The mass booked at the bay with sizing's wiring estimate replaced by the routed runs (ruling A2)."""
    if not runs:
        return tuple(extra)
    return (*(i for i in extra if i.name != placement.WIRING_ITEM), *wiring_mass_items(runs))


def _is_wiring(item: mp.MassItem) -> bool:
    """Sizing's wiring estimate booked at the bay, or a routed run."""
    return item.name == placement.WIRING_ITEM or item.name.startswith(WIRING_ITEM_PREFIX)


def _as_built_ledger(final: _Airframe, mass_items: Sequence[mp.MassItem]) -> Optional[dict[str, float]]:
    """The final mass items under sizing's breakdown keys (`ledger_from_entries`, plan Task 15): the kit's entries,
    the residual gear and the wiring booked (the routed runs, or sizing's estimate when nothing is routed). None for
    the shell model: it has no kit items to map."""
    if final.kit is None:
        return None
    gear = math.fsum(i.mass_kg for i in mass_items if i.name == GEAR_NAME)
    wiring = math.fsum(i.mass_kg for i in mass_items if _is_wiring(i))
    return ledger_from_entries(final.kit_entries, gear, wiring)


def pack_layout(sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput, layout: AircraftLayout,
                oml_step: Path, settings: FabricationSettings = DEFAULT_FABRICATION) -> PackingResult:
    """Place every part, slide battery + avionics bay for static margin, build the mass properties.

    Pass 1 builds the kit around the fixed parts (mass estimate + structure obstacles) and solves the sliders;
    pass 2 rebuilds it around every placed part for exact openings and the final mass. If that rebuild fails, the
    sliders are re-solved for the shell model it falls back to. Both passes carry the residual gear built at the
    target CG; the final mass carries the real gear (packed CG, the layout's propeller), which also sets the
    propeller clearances. The static margin and `is_balanced` use the final mass; a propeller tail or ground strike
    counts as a collision."""
    band: StaticMarginBand = layouts.static_margin_band(sizing.airframe_layout)
    layout = _with_bom_propeller(layout, bom)
    _check_motor_mount(layout, bom)
    oml: bd.Shape = _load_oml(oml_step)
    airfoil: AirfoilShape = load_airfoil(layout.airfoil)
    target_gear: GearGeometry = as_built_gear(sizing, aero.x_np_m - band.target * layout.wing.mac_m,
                                              _propeller_disc(layout))
    packed = _pack_parts(sizing, bom, aero, layout, (oml, airfoil, target_gear), settings, band)
    final, components = packed.airframe, packed.components
    runs = routed_wiring(sizing, bom, layout, components)
    mass_items, gear = _final_mass(sizing, layout, final, components, _with_routed_wiring(packed.extra, runs))
    mass = mp.combine(list(mass_items))
    clearance: PropClearance = prop_clearance(layout, gear, sizing.launch_method,
                                              epp_wing=sizing.wing_material == EPP_WING)
    strikes: int = 1 if clearance.strikes else 0
    log_strike(clearance, logging.DEBUG)  # every balance evaluation; the chosen design is warned about once
    result = PackingResult(
        components=components, mass=mass, static_margin=(aero.x_np_m - mass.cg_m[0]) / layout.wing.mac_m, band=band,
        collision_count=(count_collisions(components, parts.boom_obstacles(layout)) + strikes
                         + placement.external_interference(components, oml)),
        containment_violations=parts.containment_violations(components, oml),
        shell_areal_density_kg_m2=final.shell_areal_density_kg_m2, oml=oml, structure=final.structure,
        propeller=layout.propeller, gear=gear, clearance=clearance,
        kit=_noted_kit(final.kit, clearance), kit_warning=final.kit_warning, mass_items=mass_items, settings=settings,
        kit_items=final.kit_items, wiring=runs, pod_m=(layout.fuselage_diameter_m, layout.fuselage_length_m),
        as_built_ledger=_as_built_ledger(final, mass_items), capacity=final.capacity,
    )
    if not result.is_balanced:
        logger.warning("packing unbalanced: SM %.3f (band %.2f-%.2f), %d collisions, %d skin interferences",
                       result.static_margin, band.minimum, band.maximum, result.collision_count,
                       result.containment_violations)
    return result


def _kit_solids(result: PackingResult) -> tuple[Optional[KitSolids], Optional[str]]:
    """The kit's solids, built once per export for the assembly and the viewer (None without a kit). A failure never
    fails the run: it is logged, both go without kit structure (empty sets), and the warning says why."""
    if result.kit is None:
        return None, None
    try:
        return kit_solid_sets(result.kit, result.settings), None
    except Exception as exc:  # noqa: BLE001 - geometry-kernel errors must not fail the run
        warning = f"{KIT_SOLIDS_PREFIX}{exc}"
        logger.exception("%s - the assembly carries no kit structure", warning)
        return KitSolids(ply=(), carbon=()), warning


def _structure_solids(result: PackingResult, solids: Optional[KitSolids]) -> list[bd.Shape]:
    """The airframe structure for the assembly: the kit's solids (replacing the shell ribs and spars) when there is a
    kit, else the shell-model ribs and spars."""
    if solids is not None:
        return solids.all
    return [] if result.structure is None else [*result.structure.ribs, *result.structure.spars]


def _export_assembly(result: PackingResult, path: Path, structure: Sequence[bd.Shape]) -> Path:
    solids = [result.oml, *structure, *(c.solid() for c in result.components)]
    path.parent.mkdir(parents=True, exist_ok=True)
    if not bd.export_step(bd.Compound(solids), str(path), unit=bd.Unit.M):
        raise CADPackingError(f"STEP export failed: {path}")
    return path


def _export_kit_files(result: PackingResult, out_dir: Path) -> tuple[Optional[KitFiles], Optional[str]]:
    """The kit's DXF sheets, build sheet and parts list (none, and an earlier run's removed, without a kit). Any
    failure is logged and returned as a warning: the run goes on with the kit as packed."""
    prefix = KIT_CLEANUP_PREFIX if result.kit is None else KIT_FILES_PREFIX
    try:
        if result.kit is None:
            remove_kit_files(out_dir)
            return None, None
        return export_kit(result.kit, result.settings, out_dir, result.kit_items,
                          [*electrical_section(result.wiring), *BUILD_SHEET_NOTES]), None
    except Exception as exc:  # noqa: BLE001 - nesting, DXF or file errors must not fail the run
        warning = f"{prefix}{exc}"
        logger.exception("%s - the run continues", warning)
        return None, warning


def _export_connections(result: PackingResult, out_dir: Path) -> Optional[Path]:
    """`electrical/connections.csv` for every design with routed wiring, kit or not (ruling A3); an earlier run's
    table is removed when there is none."""
    path: Path = out_dir / ELECTRICAL_SUBDIR / CONNECTIONS_FILE
    if not result.wiring:
        path.unlink(missing_ok=True)
        return None
    return write_connections_csv(result.wiring, path)


def spar_insert_note(kit: Optional[Kit]) -> Optional[str]:
    """The kit's spar insert lines (`Kit.spar_insert_notes`) joined for the CAD record; None without a kit or
    without an insert or sleeve."""
    if kit is None or not kit.spar_insert_notes:
        return None
    return WARNING_SEPARATOR.join(kit.spar_insert_notes)


def _kit_warning(*warnings: Optional[str]) -> Optional[str]:
    present = [w for w in warnings if w]
    return WARNING_SEPARATOR.join(present) if present else None


def export_artifacts(result: PackingResult, oml_vsp3: Path, oml_step: Path, out_dir: Path) -> CADArtifacts:
    """Write `assembly.step` (with the kit's solids when there is a kit), the viewer model and the kit files, and
    report CG, static margin, interference, as-built mass and inertia. `collision_count` covers part-part, part-boom
    and part-skin interference. No kit-file or kit-solid failure fails the run: `kit_warning` says what went wrong."""
    kit_files, files_warning = _export_kit_files(result, out_dir)
    solids, solids_warning = _kit_solids(result)
    assembly: Path = _export_assembly(result, out_dir / "assembly.step", _structure_solids(result, solids))
    viewer_model: Optional[Path] = export_viewer_model(result, out_dir, solids)
    connections: Optional[Path] = _export_connections(result, out_dir)
    ixx, iyy, izz, ixz = mp.body_inertia(result.mass)
    return CADArtifacts(
        oml_vsp3_path=str(oml_vsp3), oml_step_path=str(oml_step), assembly_step_path=str(assembly),
        x_cg_m=result.mass.cg_m[0], static_margin=result.static_margin, collision_count=result.interference_count,
        as_built_mass_kg=result.mass.mass_kg, ixx_kgm2=ixx, iyy_kgm2=iyy, izz_kgm2=izz, ixz_kgm2=ixz,
        viewer_model_path=str(viewer_model) if viewer_model else None,
        kit_dir=str(kit_files.kit_dir) if kit_files else None,
        build_sheet_path=str(kit_files.build_sheet) if kit_files else None,
        kit_mass_kg=sum(i.mass_kg for i in result.kit_items) if result.kit is not None else None,
        kit_warning=_kit_warning(result.kit_warning, files_warning, solids_warning),
        propeller_x_m=result.propeller.x_m, propeller_z_m=result.propeller.z_m,
        prop_strike=result.clearance.strike_description, needs_folding_prop=result.clearance.needs_folding_prop,
        spar_insert_note=spar_insert_note(result.kit),
        connections_path=str(connections) if connections else None,
        routed_wiring_kg=sum(r.mass_kg for r in result.wiring) if result.wiring else None,
        routed_regulator_kg=sum(r.device_kg for r in result.wiring) if result.wiring else None,
        fuselage_diameter_m=result.pod_m[0] if result.pod_m else None,
        fuselage_length_m=result.pod_m[1] if result.pod_m else None,
        as_built_ledger=None if result.as_built_ledger is None else dict(result.as_built_ledger),
        built_pod_m=result.pod_m, structure_checks=result.kit.structure if result.kit is not None else None,
        **_capacity_fields(result.capacity),
    )


def _capacity_fields(capacity: Optional[CapacityRecord]) -> dict[str, object]:
    """The CAD record's wing-capacity fields (Task 6g's gate); none without a wing spar refusal."""
    if capacity is None:
        return {}
    return {"wing_capacity_multiplier": capacity.multiplier, "wing_capacity_cause": capacity.cause,
            "wing_capacity_shortfall": capacity.shortfall}


def pack_aircraft(sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput, layout: AircraftLayout,
                  oml_vsp3: Path, oml_step: Path, out_dir: Path,
                  settings: FabricationSettings = DEFAULT_FABRICATION) -> CADArtifacts:
    """Pack for a fixed layout and export the assembly (a propeller strike is warned about once, as for the balanced
    design)."""
    result: PackingResult = pack_layout(sizing, bom, aero, layout, oml_step, settings)
    log_strike(result.clearance, logging.WARNING)
    return export_artifacts(result, oml_vsp3, oml_step, out_dir)
