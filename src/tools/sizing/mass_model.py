"""Geometry sizing and semi-empirical empty-mass build-up for Group 1-3 UAVs (SI).

Empty mass = structure + propulsion hardware + systems; it excludes payload, battery and fuel.
Propulsion hardware is the matched set's real parts (spec 6.5); before a set is matched (pass 0) the scaled
estimates, and the genset on every pass, carry MATCH_MARGIN (the COTS matcher's 15 % margin) so sized MTOW
tracks the discrete BOM.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.assumptions import Chemistry
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput, TailSurface
from src.tools.gear import (GearGeometry, GearInputs, PropellerDisc, cuts_nose_leg, gear_items, gear_mass_kg,
                            landing_gear)
from src.tools.sizing.epp_mass import (
    EppFoam, epp_block_mass_kg, epp_surface_mass_kg, epp_tail_spar_mass_kg, epp_wing_foam_mass_kg,
    epp_wing_spar_mass_kg, sizing_pad_end_m,
    wing_spar_inputs,
)
from src.tools.sizing.genset_mass import genset_mass_kg, in_window_genset
from src.tools.sizing.kit_structure import (KIT_POD_AREAL_DENSITY_KG_M2, KitStructure, kit_pod,
                                            kit_structure_items)
from src.tools.sizing.layouts import (
    DEFAULT_WING_STATION,
    HTAIL_ASPECT_RATIO,
    HTAIL_TAPER_RATIO,
    QUARTER_CHORD,
    VTAIL_ASPECT_RATIO,
    VTAIL_PAIR_ASPECT_RATIO,
    VTAIL_TAPER_RATIO,
    WING_TAPER_RATIO,
    BoomSet,
    LayoutSpec,
    has_tail_boom,
    lift_boom_geometry,
    pod_boom_diameter_m,
    pusher_mount_length_m,
    pusher_tail_gap_m,
    tail_arm_by_chord_m,
    tail_arm_m,
    tail_boom_root_m,
    boom_past_tail_m,
    tail_root_leading_edge_m,
    tail_sweep_deg,
    trapezoid_mac_m,
    trapezoid_root_chord_m,
)
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.topology import Airframe, LaunchMethod
from src.tools.tail_contact import tail_ground_m
from src.tools.structures.gust_loads import WingGustBasis, stall_cl_max
from src.units import G0


FUSELAGE_LENGTH_COEFF: Final[float] = 0.55  # m per kg^(1/3)
FUSELAGE_MIN_LENGTH_M: Final[float] = 0.6
FUSELAGE_FINENESS: Final[float] = 7.0

WING_AREAL_DENSITY_BASE: Final[float] = 0.9  # kg/m^2
WING_AREAL_DENSITY_PER_LOADING: Final[float] = 0.006  # kg/m^2 per N/m^2 of wing loading
WING_AR_REFERENCE: Final[float] = 10.0
WING_AR_EXPONENT: Final[float] = 0.6  # higher AR -> heavier spar
TAIL_DENSITY_FACTOR: Final[float] = 0.6
FUSELAGE_AREAL_DENSITY_BASE: Final[float] = 1.0  # kg/m^2 of wetted area
FUSELAGE_AREAL_DENSITY_PER_KG: Final[float] = 0.002

# Servos and miscellaneous (fasteners, mounts, connectors) as a fraction of MTOW, until control hardware is named.
# Spec 7.4: down from 0.05, which held the wiring, servos, harness and fasteners; the wiring and harness are now
# booked from the geometric wiring estimate (src/tools/electrical/wiring_estimate.py). (The GPS, radios and power
# module were in the retired avionics allowance, not here; they are now named parts.) Basis: a 4-6 servo set weighs
# about 1-2 % of MTOW at Group 1-2 masses and fasteners, mounts and connectors about 1 %. The reference designs'
# wiring estimate is 0.7-2.4 % of MTOW (mean about 1.4 %, 2026-12-01), so systems + wiring is about 4.4 % against
# the 5 % before.
SYSTEMS_FRACTION: Final[float] = 0.03
SYSTEMS_FRACTION_BASIS: Final[str] = (
    "servos and miscellaneous (fasteners, mounts, connectors), 3 % of MTOW: the 5 % it replaces also held the wiring "
    "and harness, now booked from the geometric wiring estimate (0.7-2.4 % of MTOW on the reference designs); a 4-6 "
    "servo set is about 1-2 % of MTOW at Group 1-2 masses, fasteners, mounts and connectors about 1 %")

MATCH_MARGIN: Final[float] = 1.15
CRUISE_PROPULSION_W_PER_KG: Final[float] = 3_000.0  # motor + ESC + prop
VTOL_THRUST_N_PER_KG: Final[float] = 280.0  # lift motor
VTOL_INSTALL_FACTOR: Final[float] = 1.3  # + props, ESCs, mounts
FUEL_SYSTEM_FRACTION: Final[float] = 0.15  # tank + lines + pump, of fuel mass
# Boom tube wall mass per area: 1 mm carbon at 1600 kg/m^3 (= aero_cad.structure.COMPOSITE_DENSITY_KG_M3).
CF_TUBE_WALL_KG_M2: Final[float] = 1.6
CF_TUBE_DENSITY_KG_M3: Final[float] = 1600.0
LIFT_BOOM_COUNT: Final[int] = 2  # two longitudinal booms, two lift rotors each
# Sizing's cruise-propeller diameter estimate (the propeller is not chosen until the BOM), as a multiple of the
# weight-based reference diameter (`prop_reference_diameter_m`, the round pod's sized diameter): the mean of
# real BOM propeller / sized fuselage diameter over the reference designs (fresh
# size_aircraft + select_bom on the seed catalog). Recalibrated 2026-12-17 (Task 11c, G1 on the NextVision Raptor):
# G1 0.2032/0.1156 = 1.759, G2 0.4572/0.2300 = 1.988, G3 1.2700/0.5201 = 2.442; mean 2.063, rounded to 2.06. (Was
# 2.04, 2026-11-23: G1 2.211, G2 1.909, G3 2.009.) No reference's sizing moved: it seeds pass 0 only.
# Used on sizing pass 0 only: every later pass takes the matched cruise propeller's diameter (spec 6.5).
PROP_TO_FUSELAGE_DIAMETER_RATIO: Final[float] = 2.06


@dataclass(frozen=True)
class Geometry:
    wing_area_m2: float
    aspect_ratio: float
    wingspan_m: float
    mean_chord_m: float
    pod: PodShape
    horizontal_tail_area_m2: float
    vertical_tail_area_m2: float
    tail_arm_m: float
    tail_surfaces: tuple[TailSurface, ...] = ()
    # what the propeller rules scale with (`prop_reference_diameter_m`); None for a geometry read back from a record
    prop_reference_m: Optional[float] = None
    tail_boom_tube_m: Optional[tuple[float, float]] = None  # the design's own, outside and inside (`boom_choice`)
    # Task 13r: the neutral point, MACs aft of the wing's AC at DEFAULT_WING_STATION, that sizing's CG is placed from
    # (`sizing_cg_x_m`; sizing sets it from its balance estimate, `balance`). 0, the neutral point at the wing's AC,
    # for a geometry built by hand.
    np_aft_of_wing_ac_mac: float = 0.0

    @property
    def fuselage_length_m(self) -> float:
        return self.pod.length_m

    @property
    def fuselage_diameter_m(self) -> float:
        """The pod's diameter; a flat-sided pod's equivalent one."""
        return self.pod.equivalent_diameter_m

    @property
    def tail_area_m2(self) -> float:
        return self.horizontal_tail_area_m2 + self.vertical_tail_area_m2


@dataclass(frozen=True)
class FlatPodSizes:
    """What a flat pod's geometry takes from outside the mass iteration (`pod_pass`): the pod, the tail's arm in mean
    wing chords and the tail boom's stock tube (outside, inside; None: the pod's own rule)."""

    pod: PodShape
    tail_arm_chords: float
    tail_boom_tube_m: Optional[tuple[float, float]] = None


@dataclass(frozen=True)
class MatchedHardware:
    """Masses and diameters of a matched propulsion set (spec 6.5), held fixed through one sizing pass.
    `vtol_kg` is the whole lift system: lift rotor count x `lift_unit_mass_kg`."""

    cruise_kg: float  # cruise motor + propeller + ESC
    vtol_kg: float
    cruise_propeller_diameter_m: float
    lift_rotor_diameter_m: Optional[float] = None
    cell_chemistry: Chemistry = "li_ion"  # the matched cell's: the energy store is sized with it
    # (end-of-reserve loaded, charged) voltage of the matched pack: a hybrid books the genset the BOM picks for it
    bus_window_v: Optional[tuple[float, float]] = None


@dataclass(frozen=True)
class PropulsionLoads:
    cruise_motor_power_w: float
    vtol_total_thrust_n: float = 0.0
    generator_power_w: float = 0.0
    fuel_mass_kg: float = 0.0
    matched: Optional[MatchedHardware] = None  # None: pass 0 (power- and thrust-scaled estimates)


def lift_unit_mass_kg(motor_kg: float, rotor_kg: float, esc_kg: float) -> float:
    """One installed lift rotor: motor + rotor with the mount allowance (never less than VTOL_INSTALL_FACTOR x the
    motor), plus the ESC, which is a real part the allowance no longer covers."""
    return max(VTOL_INSTALL_FACTOR * motor_kg, motor_kg + rotor_kg) + esc_kg


def required_wing_area_m2(mtow_kg: float, rho: float, speed_ms: float, cl_limit: float) -> float:
    """S >= 2*W / (rho * V^2 * CL_limit)."""
    return 2.0 * mtow_kg * G0 / (rho * speed_ms**2 * cl_limit)


def _weight_based_length_m(mtow_kg: float, length_factor: float) -> float:
    return max(FUSELAGE_MIN_LENGTH_M, FUSELAGE_LENGTH_COEFF * mtow_kg ** (1 / 3)) * length_factor


def prop_reference_diameter_m(mtow_kg: float, length_factor: float, min_width_m: float) -> float:
    """The diameter the propeller rules scale with (`PROP_TO_FUSELAGE_DIAMETER_RATIO`,
    `propulsion_loop.PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO`): the weight-based pod length over FUSELAGE_FINENESS, at
    least the design's minimum pod width. It follows the weight, not the pod, so a slimmer pod does not shrink the
    allowed propeller (pod shape plan, decision 4)."""
    return max(_weight_based_length_m(mtow_kg, length_factor) / FUSELAGE_FINENESS, min_width_m)


def propeller_reference_m(geom: Geometry) -> float:
    """The geometry's `prop_reference_diameter_m`; refused for one read back from a record, which has none."""
    if geom.prop_reference_m is None:
        raise ValueError("a geometry read back from a record has no weight-based reference diameter for the propeller "
                         "rules: give the matched propeller's diameter")
    return geom.prop_reference_m


def size_geometry(
    mtow_kg: float,
    wing_area: float,
    aspect_ratio: float,
    tail_volume_h: float,
    tail_volume_v: float,
    fuselage_length_factor: float,
    spec: LayoutSpec,
    min_pod_width_m: float = 0.0,
    flat: Optional[FlatPodSizes] = None,
) -> Geometry:
    """Planform from wing area + AR; tail from volume coefficients. A round pod follows the MTOW, at least
    `min_pod_width_m` wide, and so does the tail's arm; a flat one (`flat`) and its arm are given."""
    span: float = math.sqrt(wing_area * aspect_ratio)
    chord: float = wing_area / span
    fus_length: float = _weight_based_length_m(mtow_kg, fuselage_length_factor)
    pod: PodShape = PodShape.round_pod(fus_length / FUSELAGE_FINENESS, fus_length).widened_to(min_pod_width_m)
    tail_arm: float = tail_arm_m(spec, fus_length)
    if flat is not None:
        pod, tail_arm = flat.pod, tail_arm_by_chord_m(spec, chord, flat.tail_arm_chords)
    h_area: float = tail_volume_h * wing_area * chord / tail_arm
    v_area: float = tail_volume_v * wing_area * span / tail_arm
    return Geometry(
        wing_area_m2=wing_area, aspect_ratio=aspect_ratio, wingspan_m=span, mean_chord_m=chord, pod=pod,
        horizontal_tail_area_m2=h_area, vertical_tail_area_m2=v_area, tail_arm_m=tail_arm,
        tail_surfaces=_tail_surfaces(spec, h_area, v_area, tail_arm),
        prop_reference_m=prop_reference_diameter_m(mtow_kg, fuselage_length_factor, min_pod_width_m),
        tail_boom_tube_m=None if flat is None else flat.tail_boom_tube_m,
    )


def _tail_surfaces(spec: LayoutSpec, h_area: float, v_area: float, arm: float) -> tuple[TailSurface, ...]:
    """The tail surfaces of the layout's tail kind, carrying the sized horizontal and vertical areas."""
    if spec.tail == "conventional":
        return _conventional_tail(h_area, v_area, arm)
    if spec.tail == "v":
        return (_vtail_pair(h_area, v_area, arm),)
    raise ValueError(f"no tail sizing rule for a {spec.tail!r} tail yet")


# The tail surfaces sizing names (`_tail_surfaces`): the kit films and the as-built ledger key on these names.
HTAIL_NAME: Final[str] = "htail"
VTAIL_NAME: Final[str] = "vtail"
VTAIL_PAIR_NAME: Final[str] = "vtail_pair"
TAIL_SURFACE_NAMES: Final[tuple[str, ...]] = (HTAIL_NAME, VTAIL_NAME, VTAIL_PAIR_NAME)


def _vtail_pair(h_area: float, v_area: float, arm: float) -> TailSurface:
    """One mirrored V-tail surface (two panels) of area S_h + S_v at dihedral atan(sqrt(S_v / S_h)), so its
    projected areas (S cos^2, S sin^2) are exactly S_h and S_v; span = sqrt(VTAIL_PAIR_ASPECT_RATIO x area)."""
    area: float = h_area + v_area
    return TailSurface(name=VTAIL_PAIR_NAME, control="ruddervator", area_m2=area,
                       span_m=math.sqrt(VTAIL_PAIR_ASPECT_RATIO * area), taper_ratio=HTAIL_TAPER_RATIO,
                       dihedral_deg=math.degrees(math.atan(math.sqrt(v_area / h_area))), arm_m=arm,
                       is_symmetric=True)


def _conventional_tail(h_area: float, v_area: float, arm: float) -> tuple[TailSurface, TailSurface]:
    """H-tail plus a single fin; span = sqrt(AR * area), the planform the CAD layout draws."""
    return (
        TailSurface(name=HTAIL_NAME, control="elevator", area_m2=h_area, span_m=math.sqrt(HTAIL_ASPECT_RATIO * h_area),
                    taper_ratio=HTAIL_TAPER_RATIO, dihedral_deg=0.0, arm_m=arm, is_symmetric=True),
        TailSurface(name=VTAIL_NAME, control="rudder", area_m2=v_area, span_m=math.sqrt(VTAIL_ASPECT_RATIO * v_area),
                    taper_ratio=VTAIL_TAPER_RATIO, dihedral_deg=90.0, arm_m=arm, is_symmetric=False),
    )


def _default_station_wing_m(geom: Geometry) -> tuple[float, float, float]:
    """(root chord, root LE, AC) of the CAD wing (taper WING_TAPER_RATIO) at the default wing station."""
    root: float = trapezoid_root_chord_m(geom.wing_area_m2, geom.wingspan_m, WING_TAPER_RATIO)
    x_le: float = DEFAULT_WING_STATION * geom.fuselage_length_m
    return root, x_le, x_le + QUARTER_CHORD * trapezoid_mac_m(root, WING_TAPER_RATIO)


def _surface_trailing_edge_m(surface: TailSurface, wing_x_ac_m: float, pod: PodShape) -> float:
    """Root trailing edge of a tail surface whose MAC quarter-chord sits its arm behind the wing AC, the way round that
    this pod's tails stand (`layouts.tail_sweep_deg`)."""
    root: float = trapezoid_root_chord_m(surface.area_m2, surface.span_m, surface.taper_ratio)
    length: float = surface.span_m / 2 if surface.is_symmetric else surface.span_m
    sweep: float = tail_sweep_deg(pod, surface.dihedral_deg, root, surface.taper_ratio * root, length)
    return tail_root_leading_edge_m(wing_x_ac_m + surface.arm_m, root, surface.taper_ratio, length, sweep) + root


def boom_mass_kg(boom: BoomSet) -> float:
    """count x length x tube wall mass per area x circumference; a chosen stock tube's by its own section."""
    if boom.bore_m is not None:
        section_m2 = math.pi / 4.0 * (boom.diameter_m**2 - boom.bore_m**2)
        return boom.count * boom.length_m * section_m2 * CF_TUBE_DENSITY_KG_M3
    return boom.count * boom.length_m * CF_TUBE_WALL_KG_M2 * math.pi * boom.diameter_m


def _sizing_propeller_diameter_m(geom: Geometry, matched_m: Optional[float] = None) -> float:
    """The matched cruise propeller's diameter; before a set is matched (pass 0), PROP_TO_FUSELAGE_DIAMETER_RATIO x
    the weight-based reference diameter (the CAD stage recomputes the gear and clearances from the BOM propeller)."""
    return PROP_TO_FUSELAGE_DIAMETER_RATIO * propeller_reference_m(geom) if matched_m is None else matched_m


def _tail_boom_end_m(geom: Geometry, spec: LayoutSpec, propeller_diameter_m: Optional[float] = None) -> float:
    """Aft end of the centre tail boom at DEFAULT_WING_STATION: the tail trailing edge, plus the propeller gap for a
    boom-end pusher (the motor sits beyond it)."""
    if not geom.tail_surfaces:
        raise ValueError("geometry has no tail surfaces to size a tail boom for")
    _, _, x_ac = _default_station_wing_m(geom)
    tail_end: float = max(_surface_trailing_edge_m(s, x_ac, geom.pod) for s in geom.tail_surfaces)
    if spec.propeller == "pusher_boom_end":
        return tail_end + pusher_tail_gap_m(_sizing_propeller_diameter_m(geom, propeller_diameter_m))
    return tail_end + boom_past_tail_m(geom.pod, spec.propeller)


def sizing_booms(geom: Geometry, spec: LayoutSpec, rotor_diameter_m: float,
                 propeller_diameter_m: Optional[float] = None) -> tuple[BoomSet, ...]:
    """The boom tubes the sizing books, estimated at DEFAULT_WING_STATION exactly as the CAD layout places them:
    a centre tail boom from its root (`tail_boom_root_m`) to `_tail_boom_end_m` (when `has_tail_boom`), and
    two lift booms when there are lift rotors (`rotor_diameter_m` > 0)."""
    if spec.booms != "centre":
        raise ValueError(f"no boom estimate for {spec.booms!r} booms yet")
    tail_end: float = _tail_boom_end_m(geom, spec, propeller_diameter_m)
    root, x_le, x_ac = _default_station_wing_m(geom)
    start: float = tail_boom_root_m(geom.pod)
    across, bore = geom.tail_boom_tube_m or (pod_boom_diameter_m(geom.pod), None)
    tail: tuple[BoomSet, ...] = (
        (BoomSet(1, tail_end - start, across, "tail_boom", bore),)
        if has_tail_boom(spec, start, tail_end, geom.fuselage_length_m) else ()
    )
    if rotor_diameter_m <= 0:
        return tail
    length, diameter = lift_boom_geometry(rotor_diameter_m, root, x_le, x_ac)
    return (*tail, BoomSet(LIFT_BOOM_COUNT, length, diameter, "lift_booms"))


def _sizing_propeller(geom: Geometry, spec: LayoutSpec, matched_m: Optional[float] = None) -> PropellerDisc:
    """Sizing's propeller disc: on the nose for a tractor; for a boom-end pusher, on the boom axis (z = 0, the
    centre boom's height) the motor-mount length behind the tail-boom end."""
    diameter: float = _sizing_propeller_diameter_m(geom, matched_m)
    if spec.propeller == "tractor_nose":
        return PropellerDisc(0.0, 0.0, diameter)
    if spec.propeller == "pusher_boom_end":
        return PropellerDisc(_tail_boom_end_m(geom, spec, matched_m) + pusher_mount_length_m(diameter), 0.0,
                             diameter)
    raise ValueError(f"no propeller-disc estimate for {spec.propeller!r} propellers: not built yet")


def sizing_cg_x_m(geom: Geometry, spec: LayoutSpec) -> float:
    """Sizing's CG station: the layout's target static margin ahead of the neutral point (`geom.np_aft_of_wing_ac_mac`
    aft of the wing AC at DEFAULT_WING_STATION), both in the wing's mean aerodynamic chord, as the CAD packer balances
    (Task 13r; before it, the margin was taken ahead of the wing AC in mean chords). The gear and the wiring
    estimate's battery station share it."""
    root, _, x_ac = _default_station_wing_m(geom)
    mac: float = trapezoid_mac_m(root, WING_TAPER_RATIO)
    return x_ac + (geom.np_aft_of_wing_ac_mac - spec.static_margin.target) * mac


def sizing_propeller_x_m(geom: Geometry, spec: LayoutSpec, matched_m: Optional[float] = None) -> float:
    """The station of sizing's cruise propeller disc (`_sizing_propeller`)."""
    return _sizing_propeller(geom, spec, matched_m).x_m


def _sizing_tail_point(geom: Geometry, spec: LayoutSpec, propeller_diameter_m: Optional[float],
                       launch: LaunchMethod) -> Optional[tuple[float, float]]:
    """The tail's ground point, as `tail_contact.tail_point_of`; None on a round pod or without a boom."""
    if geom.pod.is_round:
        return None
    boom = next((b for b in sizing_booms(geom, spec, 0.0, propeller_diameter_m) if b.name == "tail_boom"), None)
    end = None if boom is None else (_tail_boom_end_m(geom, spec, propeller_diameter_m), -0.5 * boom.diameter_m)
    return tail_ground_m(launch, end)


def sizing_gear(geom: Geometry, spec: LayoutSpec, launch: LaunchMethod,
                propeller_diameter_m: Optional[float] = None, mtow_kg: Optional[float] = None) -> GearGeometry:
    """Landing gear from sizing's own estimates: the wing at DEFAULT_WING_STATION, the CG at the layout's target
    static margin ahead of the neutral point (`sizing_cg_x_m`), and the propeller disc `_sizing_propeller` gives (the
    matched diameter when one is given). `mtow_kg`: a runway aircraft's main legs become leaves (`gear.GearInputs`)."""
    propeller: PropellerDisc = _sizing_propeller(geom, spec, propeller_diameter_m)
    x_cg: float = sizing_cg_x_m(geom, spec)
    return landing_gear(GearInputs(launch, geom.pod, geom.mean_chord_m, geom.wingspan_m, x_cg, propeller,
                                   _sizing_tail_point(geom, spec, propeller_diameter_m, launch), mtow_kg))


def as_built_gear(sizing: SizingOutput, x_cg_m: float, propeller: PropellerDisc,
                  tail_point: Optional[tuple[float, float]] = None, z_cg_m: Optional[float] = None) -> GearGeometry:
    """The gear of a packed design: the sized airframe with the as-built CG, the real propeller disc and the end of the
    tail's ground point (`tail_contact.tail_point_of`). The CAD packer (residual mass, propeller clearance) and the flight model
    (JSBSim contacts) both build it here."""
    return landing_gear(GearInputs(sizing.launch_method, sized_pod(sizing), sizing.mean_chord_m, sizing.wingspan_m,
                                   x_cg_m, propeller, tail_point, sizing.mtow_kg, z_cg_m))


@dataclass(frozen=True)
class EppStructure:
    """The EPP structure items (`items`: wing, tail, foam_blocks) and the spar tubes inside the wing and tail items
    (the glued share the kit-structure model books glue on)."""

    items: dict[str, float]
    wing_spar_kg: float
    tail_spar_kg: float


def _epp_structure_mass(mtow_kg: float, geom: Geometry, epp: EppFoam,
                        kit: Optional[KitStructure] = None) -> EppStructure:
    """Foam wing and tail with their spar tubes (+ the wing socket) and the foam blocks: replaces the built-up wing
    and tail. With `kit`, the wing spar is selected as the kit selects it: at the kit pod's joint, with the R14
    insertion checked there, and with the run's fabrication settings."""
    tails: Sequence[TailSurface] = geom.tail_surfaces
    pod: PodShape = geom.pod if kit is None else kit_pod(geom.pod, kit)
    settings: FabricationSettings = DEFAULT_FABRICATION if kit is None else kit.settings
    wing_spar: float = epp_wing_spar_mass_kg(wing_spar_inputs(
        mtow_kg, geom.wing_area_m2, geom.wingspan_m, geom.aspect_ratio, pod, epp.v_cruise_ms,
        epp.wing_airfoil, v_stall_ms=epp.v_stall_ms, v_loiter_ms=epp.v_loiter_ms, settings=settings,
        root_thickness_scale=epp.root_thickness_scale, gust_rating_ms=epp.gust_rating_ms,
        altitude_m=epp.service_ceiling_m),
        settings, insertion=kit is not None)
    tail_foam: float = sum(
        epp_surface_mass_kg(t.area_m2, t.area_m2 / t.span_m, epp.tail_thickness_ratio, epp.panel_density_kg_m3)
        for t in tails)
    gust_wing = WingGustBasis(mtow_kg, geom.wing_area_m2, geom.mean_chord_m, geom.aspect_ratio, epp.v_cruise_ms,
                              epp.gust_rating_ms,  # the kit's `wing_gust_basis(sizing)` on the closed design
                              cl_max=stall_cl_max(mtow_kg, geom.wing_area_m2, epp.v_stall_ms))
    tail_spar: float = sum(epp_tail_spar_mass_kg(t, epp, gust_wing, settings) for t in tails)  # as the wing spar
    wing_foam: float = epp_wing_foam_mass_kg(geom.wing_area_m2, geom.mean_chord_m, epp.thickness_ratio,
                                             epp.panel_density_kg_m3, epp.root_thickness_scale)
    items: dict[str, float] = {
        "wing": wing_foam + wing_spar,
        "tail": tail_foam + tail_spar,
        "foam_blocks": epp_block_mass_kg(  # on the kit's pod with the kit model, as the pod is booked (Task 13q)
            mtow_kg, pod, sizing_pad_end_m(geom.fuselage_length_m, geom.wing_area_m2, geom.wingspan_m), epp),
    }
    return EppStructure(items, wing_spar, tail_spar)


def _kit_items(geom: Geometry, booms: Sequence[BoomSet], epp: Optional[EppStructure],
               kit: KitStructure) -> dict[str, float]:
    """The kit-structure model's fuselage, tail boom and glue (`kit_structure.kit_structure_items`), the glued wing
    and tail being the foam surfaces' spar tubes. EPP designs only (ruling L-13): a built-up design keeps the generic
    model, whose wing and tail estimates are not the kit's."""
    if epp is None:
        raise ValueError("the kit-structure model covers EPP (foam) designs only (ruling L-13)")
    return kit_structure_items(geom, booms, epp.items["wing"], epp.items["tail"], epp.wing_spar_kg,
                               epp.tail_spar_kg, kit)


def pod_shell_areal_kg_m2(mtow_kg: float, kit_built: bool) -> float:
    """The pod shell's mass per wetted area: the kit's own (at any weight) or the generic model's."""
    return (KIT_POD_AREAL_DENSITY_KG_M2 if kit_built
            else FUSELAGE_AREAL_DENSITY_BASE + FUSELAGE_AREAL_DENSITY_PER_KG * mtow_kg)


def pod_shell_kg(mtow_kg: float, pod: PodShape, kit_built: bool) -> float:
    """The pod shell's mass: the generic model's `fuselage` item, or the kit's pod areal density for a kit-built pod
    (`kit_structure_items`, before its pod-width adjustment)."""
    return pod_shell_areal_kg_m2(mtow_kg, kit_built) * pod.wetted_area_m2


def _structure_mass(mtow_kg: float, geom: Geometry, booms: Sequence[BoomSet],
                    epp: Optional[EppFoam] = None, kit: Optional[KitStructure] = None) -> dict[str, float]:
    """The structure items: the built-up estimate, with the EPP wing, tail and blocks for a foam wing (`epp`) and
    the kit-structure model's fuselage, tail boom and glue for a kit-built EPP design (`kit`)."""
    wing_loading: float = mtow_kg * G0 / geom.wing_area_m2
    sigma_wing: float = (WING_AREAL_DENSITY_BASE + WING_AREAL_DENSITY_PER_LOADING * wing_loading) * (
        geom.aspect_ratio / WING_AR_REFERENCE
    ) ** WING_AR_EXPONENT
    built_up: dict[str, float] = {
        "wing": sigma_wing * geom.wing_area_m2,
        "tail": TAIL_DENSITY_FACTOR * sigma_wing * geom.tail_area_m2,
        "fuselage": pod_shell_kg(mtow_kg, geom.pod, kit_built=False),
        **{boom.name: boom_mass_kg(boom) for boom in booms},
    }
    foam: Optional[EppStructure] = None if epp is None else _epp_structure_mass(mtow_kg, geom, epp, kit)
    items: dict[str, float] = built_up if foam is None else {**built_up, **foam.items}
    return items if kit is None else {**items, **_kit_items(geom, booms, foam, kit)}


def _generator_kg(loads: PropulsionLoads) -> float:
    """Pass 0 (no matched bus): the genset mass curve. A matched pass: the genset the BOM picks for the matched bus,
    at its catalogue mass (ruling L-17), so the sized genset is never lighter than the one the design carries.
    Final review M3: the bus was ranked at the previous pass's generator power; when this pass's power has grown
    past every genset in the bus's window, the pass books the curve, as pass 0 does, and the next re-match ranks at
    the new power and moves to a bus that carries it (or refuses there, when no bus does). A settled design never
    keeps such a pass: the re-match leaves out the bus, and the BOM checks the booking (GensetBookingMismatchError)."""
    window: Optional[tuple[float, float]] = None if loads.matched is None else loads.matched.bus_window_v
    genset = None if loads.generator_power_w == 0.0 or window is None else in_window_genset(
        loads.generator_power_w, window)
    return genset_mass_kg(MATCH_MARGIN * loads.generator_power_w) if genset is None else genset.mass_kg


def _propulsion_mass(loads: PropulsionLoads) -> dict[str, float]:
    """Cruise propulsor and lift motors with their props/ESCs/mounts: the matched set's real parts when there is one,
    else the power- and thrust-scaled estimates (pass 0). The lift booms are structure (`sizing_booms`)."""
    matched: Optional[MatchedHardware] = loads.matched
    if matched is None:
        cruise: float = MATCH_MARGIN * loads.cruise_motor_power_w / CRUISE_PROPULSION_W_PER_KG
        vtol: float = MATCH_MARGIN * loads.vtol_total_thrust_n / VTOL_THRUST_N_PER_KG * VTOL_INSTALL_FACTOR
    else:
        cruise, vtol = matched.cruise_kg, matched.vtol_kg
    return {
        "cruise_propulsion": cruise,
        "vtol_system": vtol,
        "generator": _generator_kg(loads),
        "fuel_system": FUEL_SYSTEM_FRACTION * loads.fuel_mass_kg,
    }


def booked_systems_kg(breakdown: Mapping[str, float], mtow_kg: float) -> float:
    """Systems + wiring as a sizing breakdown booked them (a record without a "systems" entry: today's fraction;
    without "wiring": none, since its systems fraction still held the wiring)."""
    return breakdown.get("systems", SYSTEMS_FRACTION * mtow_kg) + breakdown.get("wiring", 0.0)


def airframe_mass_kg(empty_mass_kg: float, loads: PropulsionLoads, avionics_mass_kg: float,
                     systems_kg: float) -> float:
    """Structure (incl. the tail and lift boom tubes) + landing gear of a converged design: empty mass minus
    propulsion hardware, avionics and `systems_kg` (systems + wiring, `booked_systems_kg`). The CAD shell carries this
    mass; the booms are part of the OML and already sit in the structure breakdown, so their share stays in the
    airframe."""
    return empty_mass_kg - (sum(_propulsion_mass(loads).values()) + avionics_mass_kg + systems_kg)


def empty_mass_breakdown(
    mtow_kg: float, geom: Geometry, airframe: Airframe, loads: PropulsionLoads, avionics_mass_kg: float,
    booms: Sequence[BoomSet], gear: GearGeometry, epp: Optional[EppFoam] = None, wiring_kg: float = 0.0,
    kit: Optional[KitStructure] = None,
) -> dict[str, float]:
    """Itemised empty mass [kg]. `avionics_mass_kg` is the named avionics' (`AvionicsSet.mass_kg`) and `wiring_kg`
    the geometric wiring estimate (`estimated_wiring_kg`); `booms` from
    `sizing_booms` (booked under their names, e.g. "tail_boom" and "lift_booms"); `gear` from `sizing_gear`.
    `epp` (EPP wing and tail, `epp_mass`) swaps the wing and tail items for foam + spar and adds "foam_blocks";
    `kit` (`kit_structure`) books the kit's fuselage, tail boom and "glue_hardware"."""
    return {
        **_structure_mass(mtow_kg, geom, booms, epp, kit),
        **_propulsion_mass(loads),
        **gear_items(gear, airframe, mtow_kg, cuts_nose_leg(geom.pod)),
        "avionics": avionics_mass_kg,
        "systems": SYSTEMS_FRACTION * mtow_kg,
        "wiring": wiring_kg,
    }
