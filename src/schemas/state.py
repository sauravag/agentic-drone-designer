"""LangGraph DesignState and the tool-output schemas each node writes into it (all SI)."""

import math
from collections.abc import Sequence
from typing import Annotated, Final, Literal, NotRequired, Optional, TypedDict

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.aero_check import AeroCrossCheck, AsbVlmRates, SizingBalance
from src.schemas.assumptions import DesignAssumptions
from src.schemas.avionics_set import AvionicsSet
from src.schemas.avl import AvlResult
from src.schemas.changes import ChangeSet
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import FabricationSettings
from src.schemas.pack_draw import PackDraw
from src.schemas.pod import PodRecord, WingJointRecord
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import AirframeLayout, OperationalRequirements
from src.schemas.structure import StructureChecks

Positive = Annotated[float, Field(gt=0)]
NonNegative = Annotated[float, Field(ge=0)]
Finite = Annotated[float, Field(allow_inf_nan=False)]


FailureKind = Literal["mass_spiral", "beyond_group3", "neither_powertrain", "no_propulsion_match", "avionics_wiring",
                      "wing_capacity", "other"]  # why a stage failed, from the exception's type (never its message)


class WingCapacityFailure(TypedDict):
    """A stage failed because the wing spar is refused at the root (Task 6g): the refusal's cause, the bending
    multiplier of a strength refusal, the needed / available ratio of a geometric one, the width of the pod the spar was
    selected at and the mass it was selected for (None where the refusal names none), and whether the sizing's
    mass iteration diverged on it."""
    cause: Optional[str]
    multiplier: Optional[float]
    shortfall: Optional[float]
    pod_m: Optional[float]
    refused_at_kg: NotRequired[Optional[float]]
    diverged: NotRequired[bool]


class StageError(TypedDict):
    """A tool node that failed this iteration: the stage, the user-facing message and the kind of failure (with the
    wing spar refusal's record when the kind is "wing_capacity")."""
    stage: str
    message: str
    failure_kind: FailureKind
    wing_capacity: NotRequired[WingCapacityFailure]


NO_KIT_PREFIX: Final[str] = "No laser kit: "  # CADArtifacts.kit_warning when the packer could not build a kit
# Re-review N1 (K-74): a CAD re-size past the Group 2 line (K-71) is sized on the as-built (kit) ledger and the CAD's
# packed pod, but no kit is delivered: not the model estimate, whose breakdown is sizing's own (defined here, not in
# the closure, so payload_fit can name the pod that sizing flew without importing the closure)
AS_BUILT_LEDGER_SOURCE: Final[str] = "re-sized on the as-built ledger; no kit"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


MASS_CLOSURE_TOLERANCE: float = 1e-3


class PhaseResult(_Frozen):
    """Integrated result of one mission phase (time-stepped)."""

    name: Literal["VTOL_Takeoff", "Climb", "Ingress", "Loiter", "Egress", "VTOL_Land"]
    duration_s: Positive
    propulsive_power_w: NonNegative  # mean electrical power to propulsors
    total_power_w: NonNegative  # mean propulsion + payload + avionics
    energy_j: NonNegative  # electrical energy consumed
    fuel_burned_kg: NonNegative = 0.0


TAIL_AREA_REL_TOLERANCE: float = 1e-9


class TailSurface(_Frozen):
    """One tail surface as sizing defines it; the CAD layout and the flight model read it."""

    name: str  # "htail", "vtail"
    control: Literal["elevator", "rudder", "ruddervator"]
    area_m2: Positive  # whole surface (both panels if symmetric)
    span_m: Positive  # tip to tip if symmetric, else fin height
    taper_ratio: Positive
    dihedral_deg: float  # 0 horizontal, 90 vertical fin
    arm_m: Positive  # wing AC to surface AC
    is_symmetric: bool


ChoiceReason = Literal["electric_did_not_close", "outside_electric_envelope"]
TrippedLimit = Literal["mtow", "endurance", "both"]


class PropulsionChoice(_Frozen):
    """Why "auto" propulsion chose its powertrain, recorded at sizing time (None `reason`: auto kept electric)."""

    chosen: Literal["electric", "series_hybrid"]
    reason: Optional[ChoiceReason] = None
    limit_tripped: Optional[TrippedLimit] = None  # which electric limit the closed design broke; None otherwise
    electric_mtow_kg: Optional[Positive] = None  # the electric design's MTOW when it closed
    max_mtow_kg: Positive  # the electric MTOW limit at sizing time
    max_endurance_h: Positive  # the electric endurance limit at sizing time


def effective_tail_areas(surfaces: Sequence[TailSurface]) -> tuple[float, float]:
    """(horizontal, vertical) projected areas: sum of S cos^2(dihedral) and S sin^2(dihedral)."""
    horizontal: float = sum(t.area_m2 * math.cos(math.radians(t.dihedral_deg)) ** 2 for t in surfaces)
    vertical: float = sum(t.area_m2 * math.sin(math.radians(t.dihedral_deg)) ** 2 for t in surfaces)
    return horizontal, vertical


class OverwrapPodGrowth(_Frozen):
    """The pod growth the centreline overwrap drives (Task 6f2): the kit pod search's pod with the overwrap's fit
    between the wing-box plates checked (`pod_m`, the built pod) and unchecked (`pod_without_m`), and what the growth
    costs: pod mass (the kit pod model's areal density over the wetted area the growth adds) and CD0 (sizing's
    fuselage drag term). Both pods are the default-station kit's (`as_built.pod_growth`)."""

    pod_without_m: Positive
    pod_m: Positive
    mass_kg: float = Field(ge=0.0)
    cd0_delta: float = Field(ge=0.0)
    # The wing joint's wrap length the pod was widened for, an upper bound over the spars its rounds tried
    # (`wing_joint.settled_joint`), and the wrap the kit cuts on its own spar on that pod; left out when not known, so
    # records without them are unchanged (rb-faults (f): reported, not optimised).
    wrap_bound_m: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    wrap_cut_m: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)

    @property
    def growth_m(self) -> float:
        """How much wider the overwrap made the pod (what 6g's critic reads)."""
        return self.pod_m - self.pod_without_m


class SizingOutput(_Frozen):
    # --- SRS §4.1 fields ---
    mtow_kg: Positive
    empty_mass_kg: Positive  # everything except payload, battery and fuel
    # Itemised empty mass [kg] at the converged MTOW (structure incl. "tail_boom"/"lift_booms" tubes, propulsion,
    # gear, avionics, systems); sums to empty_mass_kg. Empty in records that predate it.
    empty_mass_breakdown: dict[str, NonNegative] = Field(default_factory=dict)
    fuel_mass_kg: NonNegative
    battery_mass_kg: NonNegative
    wing_area_m2: Positive
    wingspan_m: Positive
    mean_chord_m: Positive
    aspect_ratio: Positive
    fuselage_length_m: Positive
    fuselage_diameter_m: Positive
    cruise_power_w: Positive  # total electrical power at cruise (propulsion + hotel)
    hover_power_w: NonNegative  # peak electrical hover power; 0 for conventional fixed-wing
    v_stall_ms: Positive  # stall speed at MTOW as an equivalent (sea-level) airspeed, as ArduPilot reads airspeeds
    # True stall speed at the take-off site (altitude + ISA offset): the speed max_stall_speed_ms limits.
    # Optional so records sized before hot-and-high existed still load (they were sea-level sites).
    v_stall_takeoff_ms: Optional[Positive] = None
    v_loiter_ms: Positive
    v_cruise_ms: Optional[Positive] = None  # requested cruise speed; None in records that predate it
    # The requirement's service ceiling (m above sea level): the altitude of the TN 4197 flutter estimate (Task 9,
    # `structure_checks.flutter_altitude_m`). None in records that predate it (the requirement default applies).
    service_ceiling_m: Optional[Positive] = None
    # lift coefficients the sizing L/D assumed at cruise and loiter (the L/D gate evaluates VSPAERO at the same CLs)
    cl_cruise: Optional[Positive] = None  # None in records that predate the same-CL L/D gate
    cl_loiter: Optional[Positive] = None
    # --- extensions consumed by matcher / CAD / critic ---
    assumed_ld_cruise: Positive  # L/D the sizing loop assumed; critic compares to VSPAERO
    payload_mass_kg: Positive  # the booked payload's mass (datasheet for a named model)
    payload_name: Optional[str] = None  # the booked payload part; None in records that predate it
    dod_group: Literal[1, 2, 3]
    propulsion_type: Literal["electric", "series_hybrid"]
    airframe_topology: Literal["fixed_wing", "quadplane_vtol"]
    airfoil: str
    cl_max: Positive  # 3D wing CLmax used for the stall constraint
    cd0: Positive
    oswald_e: Positive
    horizontal_tail_area_m2: NonNegative  # 0 for a layout without a horizontal tail
    vertical_tail_area_m2: NonNegative
    tail_arm_m: NonNegative
    launch_method: Literal["runway", "hand", "vertical"] = "runway"  # records that predate hand launch used runways
    gear_kind: Literal["none", "tricycle"] = "tricycle"  # records that predate hand launch had gear
    airframe_layout: AirframeLayout = "pod_boom_tractor"  # records that predate layouts were all tractors
    tail_surfaces: tuple[TailSurface, ...] = ()  # empty in records that predate layouts
    battery_energy_j: Positive  # the energy the pack must deliver under load, its reserve included (Task 13j)
    battery_peak_power_w: Positive
    # What the pack was built for (`packs.build_pack`: segments, reserve, peak); None, and left out, before Task 13j.
    battery_draw: Optional[PackDraw] = Field(None, exclude_if=lambda value: value is None)
    generator_power_w: NonNegative  # 0 for pure electric
    cruise_motor_power_w: Positive  # peak forward-flight electrical propulsive power
    vtol_thrust_per_motor_n: NonNegative  # max (T/W-scaled) thrust per lift rotor; 0 for fixed-wing
    rotor_diameter_m: NonNegative
    energy_reserve_fraction: NonNegative  # electric: SoC reserve; hybrid: reserve fuel fraction
    phases: tuple[PhaseResult, ...]
    avionics_mass_kg: Positive  # what sizing used: the named avionics (records before them: the old allowance)
    avionics_power_w: Positive  # whole-flight avionics draw for energy (typical datalink draw where published;
    # incl. a fitted Jetson; excludes payload). The maximum draw is `avionics_set.power_w`.
    # The named avionics and the geometric wiring estimate sizing booked (rulings A1, A2); None in older records.
    avionics_set: Optional[AvionicsSet] = None
    estimated_wiring_kg: Optional[NonNegative] = None
    # Of `estimated_wiring_kg`, the builder-supplied regulators' mass estimate, and one readable line per regulated
    # rail (ruling F-1); None / () in older records.
    estimated_regulator_kg: Optional[NonNegative] = None
    regulated_rails: tuple[str, ...] = ()
    # The matched propulsion set the design was sized with (spec 6.5); None in records that predate matching.
    propulsion_match: Optional[PropulsionMatch] = None
    # Why "auto" picked this powertrain; None when propulsion was not "auto", or in records that predate it.
    propulsion_choice: Optional[PropulsionChoice] = None
    # The rounded pack sizing booked (kit-fix spec 5.1: the lightest whole-string pack at the energy sizing needs, in
    # the matched cell's voltage class and series count), the sizings it took, and the loop's notes (pass budget, any
    # pack cycle). None / () in records sized before the pack loop: the BOM then uses the match's cell and series.
    battery_pack_name: Optional[str] = None
    battery_cell_name: Optional[str] = None
    battery_series: Optional[int] = Field(None, ge=1)
    battery_parallel: Optional[int] = Field(None, ge=1)
    pack_passes: Optional[int] = Field(None, ge=1)
    sizing_notes: tuple[str, ...] = ()
    # The wing's construction and what the kit, VSPAERO and SITL need from the requirements (they see only this
    # record). Defaults load records that predate the EPP wing; throw speed is set for a hand launch only, and the
    # foam densities for an EPP wing only (the values sizing used).
    wing_material: Literal["built_up", "epp"] = "built_up"
    hand_launch_throw_speed_ms: Optional[Positive] = None
    epp_panel_density_kg_m3: Optional[Positive] = None
    epp_block_density_kg_m3: Optional[Positive] = None
    # The as-built mass sizing was closed on (kit-fix spec 5.2): the built pod whose diameter and length set the
    # fuselage drag (the geometry diameter above stays the sized one), the diameter its growth cap is anchored on, the
    # closure's passes, and where the structure mass came from ("kit": the as-built ledger; "kit (cycle-resolved; model
    # breakdown)": a kit/no-kit cycle resolved to the kit (K-57), whose breakdown is still the model's; "model
    # estimate": no kit, sizing's own estimate). None in records sized without it.
    built_pod_diameter_m: Optional[Positive] = None
    built_pod_length_m: Optional[Positive] = None
    kit_pod_anchor_m: Optional[Positive] = None
    built_mass_passes: Optional[int] = Field(None, ge=1)
    structure_source: Optional[Literal["kit", "kit (cycle-resolved; model breakdown)", "model estimate",
                                       "re-sized on the as-built ledger; no kit"]] = None
    # The wing root's thickness scale the design was sized with (`knobs.ROOT_THICKNESS_SCALE_KEY`; the blend law in
    # `aero_cad.root_blend`). 1.0, the base section everywhere, in records that predate it.
    root_thickness_scale: float = Field(1.0, ge=1.0)
    # The pod growth the centreline overwrap drove in the kit pod search, with its cost (Task 6f2; the closure sets it).
    # None, and left out of the record, when the overwrap did not widen the pod, so records without it are unchanged.
    overwrap_pod_growth: Optional[OverwrapPodGrowth] = Field(None, exclude_if=lambda value: value is None)
    # The V_C gust (m/s EAS) the design is rated to when it cannot carry AEP-83's 15.2 m/s within its limits (Task 6
    # fix round 1, user decision A; `knobs.GUST_RATING_KEY`). None, and left out of the record, for the full standard.
    gust_rating_ms: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    # The pod's shape as sized, and as built (the pod the closure flew). None, and left out of the record, in designs
    # sized before it existed: their pod is round, of the diameters and lengths above (`tools/sizing/pod_record.py`).
    pod: Optional[PodRecord] = Field(None, exclude_if=lambda value: value is None)
    built_pod: Optional[PodRecord] = Field(None, exclude_if=lambda value: value is None)
    # How a flat pod's contents were arranged for a light, slim pod (`tools/sizing/pod_contents.py`): the battery pack's
    # box (length, width, height) and the avionics bay's lanes. The BOM and the packer build the same ones. None, and
    # left out of the record, before it: the pack's 3 : 1.5 : 1 box, and the lanes `placement.avionics_bay` picks.
    battery_box_m: Optional[tuple[Positive, Positive, Positive]] = Field(None, exclude_if=lambda value: value is None)
    avionics_lanes: Optional[Literal[1, 2]] = Field(None, exclude_if=lambda value: value is None)
    # The width those contents ask for, before the wing's joint asked for more: what the wrap's growth is measured from.
    contents_pod_width_m: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    # The wing's joint, as the kit settled it (`tools/fabrication/wing_joint.py`): it sets the height of the wing's
    # tubes in a flat pod and the pod's least width. None, and left out of the record, for a round pod or without a kit.
    wing_joint: Optional[WingJointRecord] = Field(None, exclude_if=lambda value: value is None)
    # The tail's arm in mean wing chords, why it is not the default, and the stock tube of the tail boom, outside and
    # inside (`tools/fabrication/boom_choice.py`), which layout, kit model and kit build. None, and left out of the
    # record, before them: the arm by the pod's length, and the tube by its diameter (`layouts.pod_boom_diameter_m`).
    tail_arm_chords: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    tail_arm_note: Optional[str] = Field(None, exclude_if=lambda value: value is None)
    tail_boom_od_m: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    tail_boom_id_m: Optional[NonNegative] = Field(None, exclude_if=lambda value: value is None)
    # Task 13r: sizing's balance estimate (where it put the CG the gear and the battery station read) and AeroSandbox's
    # two cross-check notes (`schemas/aero_check.py`). None, and left out of the record, before them.
    balance: Optional[SizingBalance] = Field(None, exclude_if=lambda value: value is None)
    aero_check: Optional[AeroCrossCheck] = Field(None, exclude_if=lambda value: value is None)

    @property
    def tail_boom_tube_m(self) -> Optional[tuple[float, float]]:
        """(outside, inside) of the design's own tail-boom tube."""
        if self.tail_boom_od_m is None or self.tail_boom_id_m is None:
            return None
        return self.tail_boom_od_m, self.tail_boom_id_m

    @model_validator(mode="after")
    def _tail_boom_is_a_tube(self) -> "SizingOutput":
        od, bore = self.tail_boom_od_m, self.tail_boom_id_m
        if (od is None) != (bore is None) or (od is not None and bore is not None and bore >= od):
            raise ValueError(f"the tail boom's tube needs an outside over an inside diameter, got {od} and {bore}")
        return self

    @model_validator(mode="after")
    def _mass_closure(self) -> "SizingOutput":
        total: float = self.empty_mass_kg + self.payload_mass_kg + self.fuel_mass_kg + self.battery_mass_kg
        if abs(total - self.mtow_kg) > MASS_CLOSURE_TOLERANCE * self.mtow_kg:
            raise ValueError(f"mass closure failed: components sum to {total:.3f} kg vs mtow {self.mtow_kg:.3f} kg")
        return self

    @model_validator(mode="after")
    def _gear_matches_launch(self) -> "SizingOutput":
        """gear_kind is stored so saved records load, but it follows launch_method (the gear rule in
        src/tools/gear.py): a hand launch has no gear, a runway or vertical launch a tricycle."""
        expected: str = "none" if self.launch_method == "hand" else "tricycle"
        if self.gear_kind != expected:
            raise ValueError(f"gear_kind {self.gear_kind!r} does not match launch_method {self.launch_method!r} "
                             f"(expected {expected!r})")
        return self

    @model_validator(mode="after")
    def _tail_areas_match_surfaces(self) -> "SizingOutput":
        if not self.tail_surfaces:
            return self
        horizontal, vertical = effective_tail_areas(self.tail_surfaces)
        for name, legacy, effective in (("horizontal", self.horizontal_tail_area_m2, horizontal),
                                        ("vertical", self.vertical_tail_area_m2, vertical)):
            if not math.isclose(legacy, effective, rel_tol=TAIL_AREA_REL_TOLERANCE, abs_tol=0.0):
                raise ValueError(f"{name} tail area {legacy} does not match its tail surfaces ({effective})")
        return self


class ControlSurfaceDerivatives(_Frozen):
    """Aerodynamic derivatives per rad of one servo-driven surface's own deflection (body axes, command convention)."""

    name: str  # "aileron", "elevator", "rudder", "ruddervator_left", "ruddervator_right"
    cl_per_rad: float
    cl_roll_per_rad: float
    cm_per_rad: float
    cn_per_rad: float
    # Side force per rad; VSPAERO's run does not measure it, so 0 (and left out of the record) unless AVL gave it.
    cy_per_rad: float = Field(0.0, exclude_if=lambda value: value == 0.0)


class AeroStabilityOutput(_Frozen):
    cl0: float
    cl_alpha_per_rad: float
    cd0: Positive
    ld_cruise: Positive  # at the sizing cruise CL
    # k in CD = CD0 + k*CL^2: VLM induced drag plus viscous lift-dependent drag; None in records that predate it
    induced_drag_factor: Optional[Positive] = None
    cm_alpha_per_rad: float
    cn_beta_per_rad: float
    cl_beta_per_rad: float
    cl_delta_a_per_rad: float
    cm_delta_e_per_rad: float
    cn_delta_r_per_rad: float
    x_np_m: Positive  # neutral point, metres aft of nose datum
    control_surfaces: tuple[ControlSurfaceDerivatives, ...] = ()  # one per servo-driven surface; empty in old records


class CADArtifacts(_Frozen):
    oml_vsp3_path: str
    oml_step_path: str
    assembly_step_path: str
    x_cg_m: Positive
    static_margin: float
    collision_count: int = Field(..., ge=0)
    as_built_mass_kg: Positive  # sized airframe + actual COTS parts; critic checks it against sized MTOW
    ixx_kgm2: Positive
    iyy_kgm2: Positive
    izz_kgm2: Positive
    ixz_kgm2: float
    viewer_model_path: Optional[str] = None  # display mesh for the 3D viewer; None if export failed
    kit_dir: Optional[str] = None  # laser-cut kit folder (DXF sheets, build sheet, parts list); None without kit files
    build_sheet_path: Optional[str] = None
    kit_mass_kg: Optional[NonNegative] = None  # packed kit mass (tubes, overwrap, covering, glue); None without a kit
    kit_warning: Optional[str] = None  # why there is no kit, or why its files or solids could not be written
    # Wing stations the balance search could not judge: OpenVSP's trimmed STEP held no solid there, nor beside them
    stations_without_oml: tuple[float, ...] = ()
    # The booms OpenVSP could not trim into the OML, fused on by the CAD kernel instead; None: OpenVSP trimmed it all
    oml_fused_booms: Optional[str] = None
    # The balance search lengthened the flat pod (and why), or kept it after a longer one did no better
    # (`aero_cad.pod_length`); None when it tried none.
    pod_length_note: Optional[str] = None
    # The connection table (electrical/connections.csv, written for every packed design with routed wiring, kit or
    # not) and the routed wiring mass the packer booked (ruling A2; sizing's estimate is SizingOutput's). None in
    # records saved before them and for designs without named avionics or a matched set.
    connections_path: Optional[str] = None
    routed_wiring_kg: Optional[NonNegative] = None
    routed_regulator_kg: Optional[NonNegative] = None  # of `routed_wiring_kg`, the regulators' estimate (ruling F-1)
    # The pod as built (the packed layout's; the kit may grow it past sizing's analytic pod, ruling T4-4): the as-built
    # mass and the OML aerodynamics book it, sizing books its own. None in records saved before it.
    fuselage_diameter_m: Optional[Positive] = None
    fuselage_length_m: Optional[Positive] = None
    # The CAD ledger (plan Task 15): the final packed mass items under sizing's breakdown keys (`as_built.ledger`: the
    # kit at the balanced station, the residual gear and the wiring booked, routed when routed) and the packed pod
    # (diameter, length); the kit/mass closure re-runs on them when they differ from the host's. Ledger None without a
    # kit; both None in older records.
    as_built_ledger: Optional[dict[str, NonNegative]] = None
    built_pod_m: Optional[tuple[Positive, Positive]] = None
    # The packed pod's shape. None, and left out of the record, in records saved before it: round, of the sizes above.
    pod: Optional[PodRecord] = Field(None, exclude_if=lambda value: value is None)
    # sizing -> BOM -> CAD re-runs ATTEMPTED for this CAD (closure.MAX_CAD_RERUNS at most); one that was not kept (its
    # first CAD kept) still counts, and `cad_rerun_flag` then says why
    cad_reruns: int = Field(0, ge=0)
    cad_rerun_flag: Optional[str] = None  # a re-run skipped (cycle-resolved kit) or not kept (it lost the kit), K-60
    # Cruise-propeller hub of the packed layout (structural axes). None in records saved before it existed: those are
    # all nose tractors with the hub at the origin.
    propeller_x_m: Optional[Finite] = None
    propeller_z_m: Optional[Finite] = None
    # (x, z) of the tail's ground point (`tail_contact`: a runway aircraft's wear strip under the boom's end, else the
    # underside of the boom's end), for the landing gear's height (`gear.GearInputs.tail_point`).
    # None, and left out of the record, for a round pod, whose gear does not look at it.
    tail_point_m: Optional[tuple[Finite, Finite]] = Field(None, exclude_if=lambda value: value is None)
    # What the propeller strikes (tail or ground, with the gap), counted in collision_count; None when it clears and in
    # records saved before it existed. needs_folding_prop: shown with or without a kit (False in older records).
    prop_strike: Optional[str] = None
    needs_folding_prop: bool = False
    # How far a camera outside a flat-sided pod stands out of it, in words (`camera_fit`). None (left out of the record)
    # when it does not, for a round pod and in older records.
    camera_note: Optional[str] = Field(None, exclude_if=lambda value: value is None)
    # The kit's spar insert lines joined with "; " (`cad_packer.spar_insert_note`: bonding lines, an unverified-bond
    # warning, an EPP spar's insertion); None without a kit, without an insert or sleeve, and in older records.
    spar_insert_note: Optional[str] = None
    # The wing spar refusal that left the design without a kit (Task 6g's gate, `spar_insert_plan.refusal_capacity`):
    # the bending capacity the deepest fitting tube with its bonded inserts still needs (a strength refusal), the
    # refusal's cause, and the needed / available ratio of a geometric refusal. None (left out of the record) with a
    # kit, for any other refusal and in older records.
    wing_capacity_multiplier: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    wing_capacity_cause: Optional[str] = Field(None, exclude_if=lambda value: value is None)
    wing_capacity_shortfall: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    # The kit's wing gust cases, tail gust loads and flutter estimates (`Kit.structure`, Task 10). None (left out of
    # the record) without a kit and in records saved before it.
    structure_checks: Optional[StructureChecks] = Field(None, exclude_if=lambda value: value is None)
    # The check of the kit's side plates, whose tabs carry the wing (`side_plate_tabs`): why it must not be built as
    # drawn, None when they pass. Records saved before the check have neither field: `kit_readiness` reads both.
    side_plates_checked: bool = Field(False, exclude_if=lambda value: not value)
    side_plate_fault: Optional[str] = Field(None, exclude_if=lambda value: value is None)
    # The balanced layout's wing station and the as-built CG height (CAD axes, z up), which the AVL run uses; None (left
    # out of the record) in records saved before them.
    wing_station: Optional[Finite] = Field(None, exclude_if=lambda value: value is None)
    z_cg_m: Optional[Finite] = Field(None, exclude_if=lambda value: value is None)
    # The one AVL run after the CAD stage (`src.tools.avl`): the flight model's rate and cross derivatives, the trims
    # and the natural motions come from it. None (left out of the record) when AVL did not run.
    avl: Optional[AvlResult] = Field(None, exclude_if=lambda value: value is None)
    # Task 13r: without AVL, AeroSandbox's lattice on the same layout gives the flight model five of the rate terms
    # (`flight_control.aero_coefficients.VLM_TERMS`). None, and left out of the record, when AVL ran or before it.
    asb_vlm: Optional[AsbVlmRates] = Field(None, exclude_if=lambda value: value is None)


class PlantCaseResult(_Frozen):
    """Roll/pitch step response of one SITL plant (nominal, hot or sluggish)."""

    case: str
    roll_overshoot: NonNegative
    roll_settling_s: NonNegative
    pitch_overshoot: NonNegative
    pitch_settling_s: NonNegative
    # fraction of the step; None on a record saved before the steady-state error was gated
    roll_steady_state_error: Optional[NonNegative] = None
    pitch_steady_state_error: Optional[NonNegative] = None
    error: Optional[str] = None  # set when the flight crashed; the metrics are then 0


# The error text of a gust case the flight never reached (`gust_flight`); the critic's gate text reads it.
NOT_FLOWN: Final[str] = "not flown"


class GustCaseResult(_Frozen):
    """One SITL gust case on one plant (gust_flight.GustCaseScore). It fails only on safety (user ruling
    2026-12-19): bank or pitch outside the flown limits, or a stall still there at the end of the window; the alpha
    peak and the recovery times are reported, never gated."""

    plant: str  # nominal, hot or sluggish
    case: str  # vertical_gust, lateral_gust or crosswind
    peak_bank_deg: float
    peak_pitch_deg: float
    min_pitch_deg: float
    max_alpha_deg: float  # in-pulse peak (reported)
    stalled: bool  # true alpha still above the stall alpha at the end of the window
    track_recovery_s: float  # reported
    altitude_recovery_s: float  # reported
    passed: bool
    error: Optional[str] = None  # not flown or not scoreable: the case fails and the metrics are 0
    detail: Optional[str] = Field(None, exclude_if=lambda value: value is None)  # a limit failure on a cut window
    # The limits this case was judged against (the plant's flown ROLL_LIMIT_DEG, PTCH_LIM_MAX/MIN_DEG and its lift
    # table's CL_max alpha); None on a record saved before they were kept.
    roll_limit_deg: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    pitch_max_deg: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    pitch_min_deg: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    stall_alpha_deg: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    # The characterisation gust_flight reports and never gates (AEP-83 UL47.4 "characterise"; GustCaseScore): the
    # alpha peak after the pulse and its time above the stall alpha, and whether the track and altitude settled within
    # the window with their residual excursions. None on a record saved before they were kept.
    post_pulse_peak_alpha_deg: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    time_above_stall_s: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    track_settled: Optional[bool] = Field(None, exclude_if=lambda value: value is None)
    track_residual_m: Optional[float] = Field(None, exclude_if=lambda value: value is None)
    altitude_settled: Optional[bool] = Field(None, exclude_if=lambda value: value is None)
    altitude_residual_m: Optional[float] = Field(None, exclude_if=lambda value: value is None)


class RollSensitivityPlant(_Frozen):
    """The written roll gains flown on one roll plant (`roll_sensitivity`): its Cl_p and Cl_da and the rate step's
    result."""

    plant: str
    cl_p: float
    cl_delta_a: float
    overshoot: NonNegative  # of the commanded roll rate, fraction
    rise_s: NonNegative  # to 90 % of it
    passed: bool
    counted: bool  # whether the check's verdict counts this plant (a sensitivity is reported only)


class RollSensitivity(_Frozen):
    """The roll gain sensitivity (`roll_sensitivity`): the gains' own plant (reference), AVL's aileron power and a
    Cl_p 30 % off either way (counted); `passed` is the counted plants'."""

    plants: tuple[RollSensitivityPlant, ...]
    passed: bool
    overshoot_limit: NonNegative
    rise_limit_s: Positive


class FCSArtifacts(_Frozen):
    param_path: str
    sitl_report_path: str
    rc_loss_script_path: Optional[str] = None  # None: a record written before the RC-loss script existed
    passed: bool
    roll_overshoot: NonNegative  # fraction, 0.2 == 20 %; worst over the plants that completed a flight
    pitch_overshoot: NonNegative
    roll_settling_s: NonNegative
    pitch_settling_s: NonNegative
    # |final value - command| / step, worst over the plants; None on a record saved before it was gated
    roll_steady_state_error: Optional[NonNegative] = None
    pitch_steady_state_error: Optional[NonNegative] = None
    max_transition_altitude_loss_m: NonNegative
    gain_scale: Positive = 1.0
    attempts: int = Field(default=1, ge=1)
    # worst over the plants that completed a flight; a crashed plant governs and is listed with its error
    governing_case: str = "nominal"
    perturbation_cases: tuple[PlantCaseResult, ...] = ()
    # The shipped attempt's gust cases, every plant x case; empty and None when the gusts were not flown (a record
    # saved before them, or a run with them off). Left out of the record then, so older outputs are unchanged.
    gust_cases: tuple[GustCaseResult, ...] = Field((), exclude_if=lambda value: not value)
    gust_passed: Optional[bool] = Field(None, exclude_if=lambda value: value is None)
    # The V_C gust a gust-rated design flew instead of AEP-83 UL5.3's (its `SizingOutput.gust_rating_ms`, user ruling
    # 2026-12-20). None, and left out of the record, for the standard's gust and in records saved before it.
    gust_rating_flown_ms: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)
    # The roll gain sensitivity (`roll_sensitivity`); None, and left out of the record, without AVL or in older
    # records.
    roll_sensitivity: Optional[RollSensitivity] = Field(None, exclude_if=lambda value: value is None)
    # The cut the written RLL_RATE_FF took for the weak-damping end (`roll_step.ff_factor`, Task 13p); None, and left
    # out of the record, without AVL or in older records.
    roll_ff_factor: Optional[Positive] = Field(None, exclude_if=lambda value: value is None)


class RunLineage(_Frozen):
    """Which run a re-run was derived from, and the change that was applied to it."""

    parent_run_id: str
    change_set: ChangeSet
    change_source: Literal["option", "chat", "manual"]
    fabrication_changes: tuple[str, ...] = ()  # R37: kit settings that differ from the parent's (field names)


class DesignState(TypedDict):
    user_prompt: str
    requirements: Optional[OperationalRequirements]
    clarification_needed: Optional[str]
    iteration_count: int  # hard cap: 8
    sizing_overrides: dict[str, float]
    propulsion_pinned: Optional[str]  # the powertrain an "auto" run is sized on once a drag correction is booked
    # why "auto" chose the pinned powertrain (the booking sizing's record): a pinned sizing has no choice of its own
    propulsion_choice_pinned: Optional[PropulsionChoice]
    sizing_results: Optional[SizingOutput]
    selected_bom: Optional[SelectedBOM]
    aero_stability: Optional[AeroStabilityOutput]
    cad_artifacts: Optional[CADArtifacts]
    fcs_artifacts: Optional[FCSArtifacts]
    validation_errors: list[str]
    final_report_path: Optional[str]
    # orchestration bookkeeping (beyond the SRS minimum)
    run_id: Optional[str]
    out_dir: Optional[str]
    assumptions: list[str]  # defaults the parser applied, reported verbatim
    design_assumptions: DesignAssumptions  # the designer's technology constants for this run
    fabrication: FabricationSettings  # laser-cut kit settings for this run (never sent to or changed by the LLM)
    gate_results: list[dict]  # latest critic gates: {name, passed, detail, status, gated, warned, failure_kind} (+ side, driver)
    critic_log: list[dict]  # one entry per critic pass
    stage_error: Optional[StageError]  # the tool node that failed this iteration
    converged: bool  # every critic gate passed
    critic_exhausted: bool  # iteration cap reached, or no knob could move
    fatal_error: Optional[str]  # the run cannot continue (e.g. the LLM parser is unavailable)
    closure_notes: list[str]  # the closed design's warning notes (cycle resolution, CAD re-run), run warnings
    sitl_error: Optional[str]  # the SITL stage could not complete (distinct from completed-but-failed)
    explorer_mode: str  # closure | airframe | improvement | none, set when the report is compiled
    explore_options: list[dict]  # ExploreOption.to_json() of the closure options (empty otherwise)
    options_explanation: Optional[str]  # LLM prose about the options (audited, defanged in the report)
    explorer_note: Optional[str]  # set when a failed design closes unchanged with sizing + catalog
    lineage: Optional[RunLineage]  # set on a linked re-run
    viewer_error: Optional[str]  # why viewer.html was not built (a run warning, never a failed run)
    cost_estimate: Optional[CostEstimate]  # the cost.json snapshot written when the report is compiled
    cost_error: Optional[str]  # why the design was not priced (a run warning, never a failed run)
