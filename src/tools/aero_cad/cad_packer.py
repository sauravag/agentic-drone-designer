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

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.requirements import EPP_WING
from src.schemas.state import NO_KIT_PREFIX, AeroStabilityOutput, CADArtifacts, SizingOutput
from src.tools.fabrication.round_pod_kit import without_lead
from src.tools.aero_cad import components as parts
from src.tools.tail_contact import tail_point_of
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.components import (  # noqa: F401  (re-exported for callers)
    COMPONENT_GAP_M,
    PlacedComponent,
    count_collisions,
    overlap_volume_m3,
)
from src.tools.aero_cad.camera_fit import CameraFit, camera_fit, camera_note
from src.tools.aero_cad.clearance import PropClearance, prop_clearance
from src.tools.aero_cad.layout import AircraftLayout, PropellerStation
from src.tools.aero_cad.mesh_export import export_viewer_model
from src.tools.aero_cad.nose_gear import nose_fittings
from src.tools.aero_cad.oml import load_aircraft_oml
from src.tools.aero_cad.packing_errors import (  # noqa: F401  (re-exported for callers)
    CADPackingError,
    OmlNotWatertightError,
    PackingSlotError,
)
from src.tools.electrical import placement
from src.tools.electrical.rc_loss_script import BUILD_SHEET_NOTES
from src.tools.electrical.servo_masses import with_servos
from src.tools.electrical.wiring import (WIRING_ITEM_PREFIX, WireRun, electrical_section, routed_wiring,
                                         wiring_mass_items, write_connections_csv)
from src.schemas.electrical_files import CONNECTIONS_FILE, ELECTRICAL_SUBDIR
from src.tools.aero_cad.placed import HAND_LAUNCH
from src.tools.aero_cad.sliders import place_sliders, seated_sliders
from src.tools.aero_cad.structure import COMPOSITE_DENSITY_KG_M3, WingStructure, build_wing_structure
from src.tools.fabrication.balance_words import with_balance_note
from src.tools.fabrication.build_kit import build_kit, kit_eligible
from src.tools.fabrication.hatch import hatches
from src.tools.fabrication.kit import Kit, KitUnavailable, with_clearance_notes
from src.tools.fabrication.side_plate_tabs import TabReport
from src.tools.fabrication.spar_choice import spar_strength_worst
from src.tools.fabrication.spar_insert_plan import CapacityRecord, refusal_capacity
from src.tools.fabrication.kit_export import KitFiles, KitSolids, export_kit, kit_solid_sets, remove_kit_files
from src.tools.as_built.ledger import ledger_from_entries
from src.tools.fabrication.kit_mass import GEAR_NAME, KitMassEntry, kit_mass_entries, residual_gear_item
from src.tools.fabrication.kit_structure import (BatteryKeepouts, Box3, battery_keepouts, clear_payload_stations,
                                                 structure_boxes)
from src.tools.sizing import layouts
from src.tools.sizing.layouts import StaticMarginBand
from src.tools.gear import GearGeometry, PropellerDisc
from src.tools.sizing.mass_model import PropulsionLoads, airframe_mass_kg, as_built_gear, booked_systems_kg
from src.tools.sizing.mission_solver import VTOL_ROTOR_COUNT
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.propulsion_loop import matched_hardware

logger = logging.getLogger(__name__)

WEIGHED_PASSES: Final[int] = 2  # of a flat pod's sliders with the finished kit's weights; each builds a kit
WEIGHED_TOL_M: Final[float] = 0.002  # 2 mm of battery is under 0.004 of the static margin
WIRING_RESOLVE_MAX_PASSES: Final[int] = 3  # re-solves with the routed wiring held fixed (fixed-point iteration)
LID_PASSES: Final[int] = 3  # solves with the GPS mast moved off a flat pod's hatches, which follow the battery
WIRING_RESOLVE_TOL_M: Final[float] = 1e-3  # converged when no slider moves more than this between solves
KIT_FILES_PREFIX: Final[str] = "kit files could not be written: "
KIT_SOLIDS_PREFIX: Final[str] = "kit solids could not be built: "
KIT_CLEANUP_PREFIX: Final[str] = "stale kit files could not be removed: "
WARNING_SEPARATOR: Final[str] = "; "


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
    pod: PodShape  # the packed layout's pod: what is built
    kit: Optional[Kit] = None
    kit_warning: Optional[str] = None  # why there is no kit, when there is none
    mass_items: tuple[mp.MassItem, ...] = ()  # the items combined into `mass`
    kit_items: tuple[mp.MassItem, ...] = ()  # the kit's own mass items (empty without a kit); exports reuse them
    settings: FabricationSettings = DEFAULT_FABRICATION  # what the kit was built with (its export uses them too)
    wiring: tuple[WireRun, ...] = ()  # the routed runs booked in `mass_items` (none: the estimate stays booked)
    as_built_ledger: Optional[Mapping[str, float]] = None  # `mass_items` under sizing's keys (None: shell model)
    capacity: Optional[CapacityRecord] = None  # the wing spar refusal that left it without a kit (Task 6g's gate)
    kit_refusal: Optional[KitUnavailable] = None  # why there is no kit, as raised (`pod_length` reads its kind)
    camera: Optional[CameraFit] = None  # how far a camera outside a flat pod stands out
    tail_point: Optional[tuple[float, float]] = None  # what the gear keeps off the ground (`tail_contact`)

    @property
    def interference_count(self) -> int:
        return self.collision_count + self.containment_violations

    @property
    def is_balanced(self) -> bool:
        return self.band.minimum <= self.static_margin <= self.band.maximum and self.interference_count == 0


# ---------------------------------------------------------------------------------------- shell ---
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
    keepouts: BatteryKeepouts = BatteryKeepouts()
    kit: Optional[Kit] = None
    kit_warning: Optional[str] = None
    structure: Optional[WingStructure] = None
    shell_areal_density_kg_m2: float = 0.0
    kit_items: tuple[mp.MassItem, ...] = ()  # the kit's own items (in `items`, without the residual gear)
    kit_entries: tuple[KitMassEntry, ...] = ()  # `kit_items` with what each was cut from (the ledger maps them)
    capacity: Optional[CapacityRecord] = None  # the wing spar refusal behind the shell fallback (Task 6g's gate)
    kit_refusal: Optional[KitUnavailable] = None  # why the kit was refused (the shell model then stands in)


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
        warning = f"{NO_KIT_PREFIX}{without_lead(str(exc))}"
        expected: bool = not kit_eligible(sizing)
        logger.log(logging.INFO if expected else logging.WARNING, "%s - using the shell mass model", warning)
        exc.__traceback__, exc.__context__ = None, None  # kept with the design, without the frames it was raised in
        return replace(_shell_airframe(sizing, layout, airfoil, oml, warning), capacity=refusal_capacity(exc),
                       kit_refusal=exc)
    except Exception as exc:  # noqa: BLE001 - geometry-kernel errors must not fail the run either
        warning = f"{NO_KIT_PREFIX}unexpected error building the kit ({type(exc).__name__}: {exc})"
        logger.exception("%s - using the shell mass model", warning)
    return _shell_airframe(sizing, layout, airfoil, oml, warning)


# ------------------------------------------------------------------------------------- packing ---
def _with_bom_propeller(layout: AircraftLayout, bom: SelectedBOM) -> AircraftLayout:
    """The layout with the BOM's propeller diameter on its station (a layout built without the BOM has 0 there). A
    boom-end pusher's station depends on the diameter, so one placed for another propeller is refused."""
    diameter: float = bom.cruise_propeller.diameter_m
    station: PropellerStation = layout.propeller
    if station.is_pusher and not math.isclose(station.diameter_m, diameter):
        raise CADPackingError(f"the pusher station was placed for a {station.diameter_m:.3f} m propeller but the "
                              f"BOM's is {diameter:.3f} m: build the layout with propeller_diameter_m from the BOM")
    return parts.with_bom_propeller(layout, bom)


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
    cg = mp.combine(list(estimate)).cg_m
    gear: GearGeometry = as_built_gear(sizing, cg[0], _propeller_disc(layout),
                                       tail_point_of(layout, sizing.launch_method), cg[2])
    if final.kit is None:
        return estimate, gear
    return (*final.kit_items, *_gear_items(sizing, layout, gear), *placed), gear


def _noted_kit(kit: Optional[Kit], clearance: PropClearance, camera: Optional[str]) -> Optional[Kit]:
    """The kit with the folding-propeller build note when the packed propeller needs one (belly landing), and with how
    far the `camera` stands out of a flat pod."""
    if kit is None:
        return None
    noted = with_clearance_notes(kit, clearance.needs_folding_prop)
    return noted if camera is None else replace(noted, notes=(*noted.notes, camera))


@dataclass(frozen=True)
class _Packed:
    """The airframe the parts were finally placed against, every placed solid, and mass carried without a solid."""

    airframe: _Airframe
    components: tuple[PlacedComponent, ...]
    extra: tuple[mp.MassItem, ...]  # the systems and wiring booked at the avionics bay


def _expanded(groups: tuple[placement.AvionicsBay, placement.AvionicsBay],
              sliders: tuple[PlacedComponent, PlacedComponent],
              layout: AircraftLayout) -> tuple[tuple[PlacedComponent, ...], tuple[mp.MassItem, ...]]:
    """The battery group's members (the battery, and an in-line power module) and the bay's members where their
    envelopes were placed, and the mass booked at the bay (a flat pod's servos: where they sit)."""
    (battery_group, bay), (battery, envelope) = groups, sliders
    return ((*battery_group.placed(battery.center_m), *bay.placed(envelope.center_m)),
            with_servos(bay.systems_items(envelope.center_m), layout))


# ------------------------------------------------------------------------------ payload station ---
_Others = tuple[PlacedComponent, Sequence[PlacedComponent], Sequence[PlacedComponent]]  # (motor, hybrid, lift motors)
_Design = tuple[SizingOutput, SelectedBOM, AeroStabilityOutput, AircraftLayout]


def _fixed_parts(bom: SelectedBOM, layout: AircraftLayout, item: PlacedComponent,
                 others: _Others, lids: Sequence[placement.Band] = ()) -> list[PlacedComponent]:
    """Every part at a fixed station with the payload `item` where it was placed (the GPS mast keeps clear of it, and of
    a flat pod's hatch `lids`)."""
    motor, hybrid, lift = others
    return [motor, item, *hybrid, *lift, *nose_fittings(bom, layout),
            *placement.external_avionics(bom, layout, item, lids)]


def _with_keepouts(airframe: _Airframe, design: _Design, settings: FabricationSettings) -> _Airframe:
    """`airframe` with the bands that the battery keeps out of in a flat pod with its kit."""
    sizing, bom, _, layout = design
    if airframe.kit is None or layout.pod.is_round:
        return airframe
    battery, _ = seated_sliders(sizing, bom, layout, settings)
    return replace(airframe, keepouts=battery_keepouts(airframe.kit, layout, battery, settings))


def _lids(kit: Kit, layout: AircraftLayout, sliders: Sequence[PlacedComponent],
          settings: FabricationSettings) -> tuple[placement.Band, ...]:
    return tuple((f"hatch {h.label}", *h.lid_m) for h in hatches(layout, kit.spar, sliders, settings))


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
        warning = f"{NO_KIT_PREFIX}{without_lead(str(exc))}"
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
        return parts.payload(bom, layout, hand_launched=design[0].launch_method == HAND_LAUNCH)
    motor, hybrid, lift = others
    screen = _with_keepouts(_screening_airframe(design, shape, [motor, *hybrid, *lift], settings), design, settings)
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
    the sliders are re-solved if it falls back to the shell. A flat pod's kit gets the battery group and the bay as one
    part each, so that each has one tray, and its GPS mast stands off the hatches (`_off_the_lids`); its sliders are
    solved again with the finished kit's weights, whose trays, lids and straps pass 1 does not have. `shape` = (OML,
    airfoil, the residual gear at the target CG)."""
    oml, airfoil, target_gear = shape
    design: _Design = (sizing, bom, aero, layout)
    others: _Others = (parts.cruise_motor(bom, layout), parts.hybrid_parts(sizing, bom, layout, aero.x_np_m),
                       parts.vtol_motors(bom, layout))
    item = _solved_payload(design, shape, others, settings, band)
    fixed = _fixed_parts(bom, layout, item, others)
    estimate: _Airframe = _with_keepouts(_airframe(sizing, layout, airfoil, oml, fixed, settings, target_gear), design,
                                         settings)
    sliders = _solved_sliders((*design, fixed), estimate, settings, band)
    if estimate.kit is not None and not layout.pod.is_round:
        fixed, sliders = _off_the_lids(design, item, others, (fixed, sliders), estimate, settings, band)

    def finished(parts_there: Sequence[PlacedComponent]) -> _Airframe:
        return _airframe(sizing, layout, airfoil, oml, parts_there, settings, target_gear)
    placed, extra = _expanded(_groups(sizing, bom), sliders, layout)
    held = placed if layout.pod.is_round else sliders
    final = estimate if estimate.kit is None else finished((*fixed, *held))
    if final.kit is not None and not layout.pod.is_round:
        for _ in range(WEIGHED_PASSES):  # once more with the trays, lids and straps, which only this kit has
            weighed = replace(estimate, items=final.items)
            solved = _solved_sliders((*design, fixed), weighed, settings, band)
            moved = _off_the_lids(design, item, others, (fixed, solved), weighed, settings, band)
            shift = max(abs(a.center_m[0] - b.center_m[0]) for a, b in zip(sliders, moved[1]))
            again = finished((*moved[0], *moved[1])) if shift > WEIGHED_TOL_M else final
            if again is final or again.kit is None:
                break
            (fixed, sliders), final = moved, again
        placed, extra = _expanded(_groups(sizing, bom), sliders, layout)
    if estimate.kit is not None and final.kit is None:
        placed, extra = _wired_sliders((*design, fixed), final, settings, band)
    return _Packed(final, (*fixed, *placed), extra)


_Sliders = tuple[PlacedComponent, PlacedComponent]  # (the battery group's envelope, the avionics bay's)
_SliderInputs = tuple[SizingOutput, SelectedBOM, AeroStabilityOutput, AircraftLayout, Sequence[PlacedComponent]]


def _off_the_lids(design: _Design, item: PlacedComponent, others: _Others,
                  first: tuple[list[PlacedComponent], _Sliders], airframe: _Airframe, settings: FabricationSettings,
                  band: StaticMarginBand) -> tuple[list[PlacedComponent], _Sliders]:
    """The fixed parts with the GPS mast off the hatches, which follow the battery, and the sliders balanced with the
    mast there. Raises AvionicsPlacementError where the pod's top has no place left for the mast."""
    _, bom, _, layout = design
    fixed, sliders = first
    assert airframe.kit is not None
    for _ in range(LID_PASSES):
        moved = _fixed_parts(bom, layout, item, others, _lids(airframe.kit, layout, sliders, settings))
        if moved == fixed:
            return fixed, sliders
        fixed, sliders = moved, _solved_sliders((*design, moved), airframe, settings, band)
    # The mast weighs little: it goes where the last hatches leave it a place, and the balance is judged as it is.
    return _fixed_parts(bom, layout, item, others, _lids(airframe.kit, layout, sliders, settings)), sliders


def _groups(sizing: SizingOutput, bom: SelectedBOM) -> tuple[placement.AvionicsBay, placement.AvionicsBay]:
    return placement.battery_group(sizing, bom), placement.avionics_bay(sizing, bom)


def _wired_sliders(inputs: _SliderInputs, airframe: _Airframe, settings: FabricationSettings,
                   band: StaticMarginBand, cap_log_level: int = logging.WARNING,
                   ) -> tuple[tuple[PlacedComponent, ...], tuple[mp.MassItem, ...]]:
    """The members of the solved battery group and bay (`_solved_sliders`), and the mass booked at the bay."""
    return _expanded(_groups(inputs[0], inputs[1]), _solved_sliders(inputs, airframe, settings, band, cap_log_level),
                     inputs[3])


def _solved_sliders(inputs: _SliderInputs, airframe: _Airframe, settings: FabricationSettings,
                    band: StaticMarginBand, cap_log_level: int = logging.WARNING) -> _Sliders:
    """Battery + bay solved with the bay carrying sizing's wiring estimate, then (when the design routes its wiring)
    re-solved with the runs routed from the previous solve held as fixed masses until neither slider moves more than
    WIRING_RESOLVE_TOL_M (at most WIRING_RESOLVE_MAX_PASSES re-solves), so the routed wiring's CG is in the balance
    (rulings A2, M5). The final runs are routed again from the returned positions. A re-solve stopped at the cap is
    logged at `cap_log_level` (the payload-station screen runs it quietly: only the packing's own solve warns)."""
    sizing, bom, aero, layout, fixed = inputs
    groups = _groups(sizing, bom)
    sliders = place_sliders(sizing, bom, aero, layout, fixed, airframe, settings, band)
    for _ in range(WIRING_RESOLVE_MAX_PASSES):
        runs = routed_wiring(sizing, bom, layout, (*fixed, *_expanded(groups, sliders, layout)[0]))
        if not runs:
            break
        moved = place_sliders(sizing, bom, aero, layout, fixed, airframe, settings, band, wiring_mass_items(runs))
        shift: float = max(abs(a.center_m[0] - b.center_m[0]) for a, b in zip(sliders, moved))
        sliders = moved
        if shift < WIRING_RESOLVE_TOL_M:
            break
    else:
        logger.log(cap_log_level, "routed-wiring re-solve stopped at its cap of %d passes without converging (last "
                   "slider shift %.4f m > %.4f m): the static margin carries the last solve", WIRING_RESOLVE_MAX_PASSES,
                   shift, WIRING_RESOLVE_TOL_M)
    return sliders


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


SIDE_PLATES_NOT_CHECKED: Final[str] = "side plates: not checked (the kit has no side-plate report)"


def as_built_wing_box(kit: Kit, sizing_kg: float, as_built_kg: float) -> Kit:
    """Review 13p-b, M1: the plates that carry the wing are checked at sizing's take-off mass (`tubes.plate_loads`); the
    nose and the strap weigh the placed parts. When the as-built mass is the larger, their worst ratio is taken at it:
    the wing's loads are n m g / 2, so the ratio scales with the mass. Above 1 the kit is not ready (its side-plate
    report says why); else a note gives the ratio at both masses. The kit as cut is not changed."""
    report = kit.side_plates
    if report is None or report.worst is None or as_built_kg <= sizing_kg:
        return kit
    worst = report.worst
    at_built: float = worst.ratio * as_built_kg / sizing_kg
    said = (f"the wing box's worst check, {worst.name}, is {worst.ratio:.3f} at sizing's {sizing_kg:.3f} kg and "
            f"{at_built:.3f} at the as-built {as_built_kg:.3f} kg")
    if at_built <= 1.0 or report.fault is not None:
        return replace(kit, notes=(*kit.notes, said))
    return replace(kit, side_plates=replace(report, fault=f"Do not build this kit as drawn: {said}"),
                   notes=(*kit.notes, said))


def as_built_spar(kit: Kit, worst: tuple[str, float], sizing_kg: float, as_built_kg: float) -> Kit:
    """Review of Task 13r (M1's minor): the spar's worst strength check (`spar_choice.spar_strength_worst`, at sizing's
    take-off mass) taken at the as-built mass when that is the larger, as `as_built_wing_box` takes the wing box's.
    Scaling by mass is conservative: the flight case is n m g / 2, and since Task 13k caps the up-gust at the wing's
    lift, the gust cases grow less than in proportion to mass. The insertion needs a length in spar diameters, which
    no mass changes. Above 1 the kit is not ready and the spar is named in the side plates' fault, after any fault
    they already carry (review 13q, M3); a kit without a side-plate report gets one that carries the spar's fault and
    says the plates were not checked. Within 1, a note gives the ratio at both masses."""
    report = kit.side_plates
    name, ratio = worst
    if as_built_kg <= sizing_kg:
        return kit
    at_built: float = ratio * as_built_kg / sizing_kg
    said = (f"the spar's worst check, {name}, is {ratio:.3f} at sizing's {sizing_kg:.3f} kg and {at_built:.3f} at the "
            f"as-built {as_built_kg:.3f} kg")
    if report is None:
        said += f"; the {SIDE_PLATES_NOT_CHECKED}"
    notes = (*kit.notes, said)
    if at_built <= 1.0:
        return replace(kit, notes=notes)
    if report is None:
        return replace(kit, side_plates=TabReport(None, f"Do not build this kit as drawn: {said}"), notes=notes)
    fault = (f"Do not build this kit as drawn: {said}" if report.fault is None else f"{report.fault}; also {said}")
    return replace(kit, side_plates=replace(report, fault=fault), notes=notes)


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
    oml: bd.Shape = load_aircraft_oml(oml_step, layout)
    airfoil: AirfoilShape = load_airfoil(layout.airfoil)
    target_gear: GearGeometry = as_built_gear(sizing, aero.x_np_m - band.target * layout.wing.mac_m,
                                              _propeller_disc(layout), tail_point_of(layout, sizing.launch_method))
    packed = _pack_parts(sizing, bom, aero, layout, (oml, airfoil, target_gear), settings, band)
    final, components = packed.airframe, packed.components
    runs = routed_wiring(sizing, bom, layout, components)
    mass_items, gear = _final_mass(sizing, layout, final, components, _with_routed_wiring(packed.extra, runs))
    mass = mp.combine(list(mass_items))
    if final.kit is not None:  # M1: the wing box's worst check at the as-built mass too
        final = replace(final, kit=as_built_wing_box(final.kit, sizing.mtow_kg, mass.mass_kg))
        worst = spar_strength_worst(sizing, layout, final.kit.spar, settings)
        final = replace(final, kit=as_built_spar(final.kit, worst, sizing.mtow_kg, mass.mass_kg))
    clearance: PropClearance = prop_clearance(layout, gear, sizing.launch_method,
                                              epp_wing=sizing.wing_material == EPP_WING)
    strikes: int = 1 if clearance.strikes else 0
    camera: Optional[CameraFit] = camera_fit(components, layout, gear)
    strikes += 0 if camera is None else camera.hits_the_ground + camera.leg_inside
    log_strike(clearance, logging.DEBUG)  # every balance evaluation; the chosen design is warned about once
    result = PackingResult(
        components=components, mass=mass, static_margin=(aero.x_np_m - mass.cg_m[0]) / layout.wing.mac_m, band=band,
        collision_count=(count_collisions(components, parts.boom_obstacles(layout)) + strikes
                         + placement.external_interference(components, oml)),
        containment_violations=parts.containment_violations(components, oml),
        shell_areal_density_kg_m2=final.shell_areal_density_kg_m2, oml=oml, structure=final.structure,
        propeller=layout.propeller, gear=gear, clearance=clearance,
        kit=_noted_kit(final.kit, clearance, camera_note(camera)), kit_warning=final.kit_warning,
        mass_items=mass_items, settings=settings,
        kit_items=final.kit_items, wiring=runs, pod=layout.pod,
        as_built_ledger=_as_built_ledger(final, mass_items), capacity=final.capacity, kit_refusal=final.kit_refusal,
        camera=camera,
        tail_point=tail_point_of(layout, sizing.launch_method),
    )
    result = with_balance_note(result, layout.wing.x_le_root_m, layout.wing.mac_m)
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
        propeller_x_m=result.propeller.x_m, propeller_z_m=result.propeller.z_m, tail_point_m=result.tail_point,
        prop_strike=result.clearance.strike_description, needs_folding_prop=result.clearance.needs_folding_prop,
        spar_insert_note=spar_insert_note(result.kit),
        connections_path=str(connections) if connections else None,
        routed_wiring_kg=sum(r.mass_kg for r in result.wiring) if result.wiring else None,
        routed_regulator_kg=sum(r.device_kg for r in result.wiring) if result.wiring else None,
        camera_note=camera_note(result.camera), **_pod_fields(result.pod),
        as_built_ledger=None if result.as_built_ledger is None else dict(result.as_built_ledger),
        structure_checks=result.kit.structure if result.kit is not None else None, **_side_plate_fields(result.kit),
        **_capacity_fields(result.capacity),
    )


def _pod_fields(pod: PodShape) -> dict[str, object]:
    """The CAD record's pod: its diameter (a flat pod's equivalent one) and length, and a flat pod's own shape, which
    those two cannot hold. A round pod's record keeps its old form."""
    diameter, length = pod.equivalent_diameter_m, pod.length_m
    fields = {"fuselage_diameter_m": diameter, "fuselage_length_m": length, "built_pod_m": (diameter, length)}
    return fields if pod.is_round else {**fields, "pod": record_of(pod)}


def _side_plate_fields(kit: Optional[Kit]) -> dict[str, object]:
    """The CAD record's side plate check (`kit_readiness` reads it); none without a kit or for one never checked."""
    if kit is None or kit.side_plates is None:
        return {}
    return {"side_plates_checked": True, "side_plate_fault": kit.side_plates.fault}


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
