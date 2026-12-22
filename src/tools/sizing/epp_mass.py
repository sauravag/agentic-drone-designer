"""EPP foam wing and tail structure mass for sizing (spec 6.4).

A foam surface is its foam volume times the panel density, plus its carbon spar tube(s); there is no film, rib,
stringer or D-box share. Foam volume per unit planform area is `FOAM_VOLUME_FACTOR` x t/c x mean chord (research
6.1: the section area of a thin cambered airfoil is about 0.68 of the t x c rectangle). The wing foam is booked over
the gross planform, the pod's share included, as the EPP spec's formula has it (2026-11-24-epp-foam-wing-design.md,
6.4 Sizing); the kit's panels start at the root rib, so it builds about 0.87 x the booked foam (g1_epp_hand at scale
1.0: 215.6 g against 249.0 g, Task 6f). The spar tubes come from the
SAME selection the kit uses (`structures.spar_tube`: strength + tube-alone stiffness for the wing, strength for the
tails), with the fabrication default stock and carbon properties. The belly pad and nose block (60 kg/m^3 blocks)
are booked as one `foam_blocks` item, sized with the kit's own impact rules (`structures.foam_impact`: the default
pad thickness and nose length are minimums, stepped up until the belly-landing and nose-in checks pass) on sizing's
analytic pod, so the kit's as-built mass can agree with the sizing mass (the as-built vs sizing gate,
`pipeline.MASS_CONVERGENCE_TOLERANCE`).
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Final, Optional, Sequence

import aerosandbox as asb

from src.schemas.fabrication import (DEFAULT_EPP_BELLY_PAD_THICKNESS_M, DEFAULT_EPP_BLOCK_CRUSH_ALLOW_PA,
                                     DEFAULT_EPP_NOSE_BLOCK_LENGTH_M, DEFAULT_FABRICATION, FabricationSettings)
from src.schemas.state import TailSurface
from src.tools.aero_cad.root_blend import blend_volume_weight, check_root_scale
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import (DEFAULT_WING_STATION, TAIL_AIRFOIL_NAME, WING_TAPER_RATIO, WING_Z_FRACTION,
                                      trapezoid_root_chord_m)
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures.foam_impact import (BELLY_PAD_LENGTH_FRACTION, BLOCK_WIDTH_FRACTION, nose_frontal_area_m2,
                                              nose_speed_ms, sizing_nose_length_m, sizing_pad_thickness_m)
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.gust_loads import (WingGustBasis, WingGustCase, panel_count, tail_surface_panel_gust_n,
                                             wing_gust_cases)

if TYPE_CHECKING:  # the spar selection imports the kit's tube checks (and so the CAD stack): loaded lazily below
    from src.tools.structures.spar_tube import TailPanelInputs, WingSparInputs

FOAM_VOLUME_FACTOR: Final[float] = 0.68  # airfoil section area / (t x c)

# Block minimums and allowable, the fabrication defaults (sizing cannot see FabricationSettings): pad 15 mm, nose
# 40 mm, block crush 0.30 MPa. The pad runs under the pod to the wing root's trailing edge (estimated at the default
# wing station) for about half the pod, BLOCK_WIDTH_FRACTION of its diameter wide.
BELLY_PAD_MIN_THICKNESS_M: Final[float] = DEFAULT_EPP_BELLY_PAD_THICKNESS_M
NOSE_BLOCK_MIN_LENGTH_M: Final[float] = DEFAULT_EPP_NOSE_BLOCK_LENGTH_M
BLOCK_CRUSH_ALLOW_PA: Final[float] = DEFAULT_EPP_BLOCK_CRUSH_ALLOW_PA
POD_WIDEST_RADIUS_FRACTION: Final[float] = 0.5  # the wing station sits on the pod's constant section: r = D / 2


@dataclass(frozen=True)
class EppFoam:
    """What sizing needs to mass an EPP airframe: both foam densities [kg/m^3], the wing and tail airfoils' t/c (foam
    volume), the speeds the spar tubes are selected at ([m/s]: cruise for the reversal check, the design stall and
    the loiter speed for the torque and tail loads) and the airfoils' names (the spar's foam depth)."""

    panel_density_kg_m3: float
    block_density_kg_m3: float
    thickness_ratio: float
    tail_thickness_ratio: float
    v_cruise_ms: float
    v_stall_ms: float
    v_loiter_ms: float
    wing_airfoil: str
    tail_airfoil: str = TAIL_AIRFOIL_NAME
    v_stall_takeoff_ms: Optional[float] = None  # the stall true airspeed at the take-off site (the nose-in speed)
    is_pusher: bool = False  # the nose block's shape: a pusher's nose cap, a tractor's chin bumper
    root_thickness_scale: float = 1.0  # the blended root (`aero_cad.root_blend`): the wing spar's foam depth envelope
    gust_rating_ms: Optional[float] = None  # the design's V_C gust rating (Task 6 decision A): the wing spar's gusts
    service_ceiling_m: float = default_service_ceiling_m()  # the wing spar's TN 4197 flutter altitude (Task 9)


@lru_cache(maxsize=64)
def airfoil_thickness_ratio(name: str) -> float:
    """Maximum thickness / chord of the named airfoil."""
    return float(asb.Airfoil(name).max_thickness())


def epp_surface_mass_kg(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float) -> float:
    """Foam mass of a planform [kg]: 0.68 x t/c x mean chord x area x density."""
    return FOAM_VOLUME_FACTOR * thickness_ratio * mean_chord_m * area_m2 * density_kg_m3


def epp_wing_foam_mass_kg(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float,
                          root_thickness_scale: float = 1.0) -> float:
    """The wing's foam mass [kg] on its blended section (`aero_cad.root_blend`): `epp_surface_mass_kg` of the base
    section, plus (s_root - 1) times the blend's share of the volume (`blend_volume_weight` at the wing's taper),
    the foam the kit's thicker root panels carry. Exactly `epp_surface_mass_kg` at a scale of 1. Booked over the
    gross planform like the base foam (module docstring), so the blend's share inside the pod is booked too: the kit
    builds about 0.8 x the booked addition (g1_epp_hand: 4.7 g of 5.7 g at x1.06, 12.4 g of 15.4 g at x1.15)."""
    base: float = epp_surface_mass_kg(area_m2, mean_chord_m, thickness_ratio, density_kg_m3)
    if root_thickness_scale == 1.0:
        return base
    check_root_scale(root_thickness_scale)
    return base * (1.0 + (root_thickness_scale - 1.0) * blend_volume_weight(WING_TAPER_RATIO))


@dataclass(frozen=True)
class BlockSizes:
    pad_thickness_m: float
    nose_length_m: float


def sizing_pad_end_m(fuselage_length_m: float, wing_area_m2: float, wingspan_m: float) -> float:
    """Where sizing puts the belly pad's aft end: the wing root's trailing edge at the default wing station."""
    return DEFAULT_WING_STATION * fuselage_length_m + trapezoid_root_chord_m(wing_area_m2, wingspan_m,
                                                                             WING_TAPER_RATIO)


def epp_block_sizes(mtow_kg: float, pod: PodShape, pad_end_m: float, foam: EppFoam) -> BlockSizes:
    """Belly pad thickness, then nose block length (it reaches down to the pad line), by the kit's impact rules. Those
    rules know round pods only: a flat one enters them at its equivalent diameter."""
    diameter = pod.equivalent_diameter_m
    thickness = sizing_pad_thickness_m(mtow_kg, pod.length_m, diameter, pad_end_m,
                                       BELLY_PAD_MIN_THICKNESS_M, BLOCK_CRUSH_ALLOW_PA)
    speed = nose_speed_ms(foam.v_stall_takeoff_ms, foam.v_stall_ms)
    nose = sizing_nose_length_m(mtow_kg, speed, diameter, thickness, foam.is_pusher,
                                NOSE_BLOCK_MIN_LENGTH_M, BLOCK_CRUSH_ALLOW_PA)
    return BlockSizes(thickness, nose)


def epp_block_mass_kg(mtow_kg: float, pod: PodShape, pad_end_m: float, foam: EppFoam) -> float:
    """Belly pad plus nose block mass [kg] on a pod of this size, the blocks sized by `epp_block_sizes`."""
    sizes = epp_block_sizes(mtow_kg, pod, pad_end_m, foam)
    diameter = pod.equivalent_diameter_m
    pad: float = (BELLY_PAD_LENGTH_FRACTION * pod.length_m * BLOCK_WIDTH_FRACTION * diameter
                  * sizes.pad_thickness_m)
    nose: float = (nose_frontal_area_m2(diameter, sizes.pad_thickness_m, foam.is_pusher)
                   * sizes.nose_length_m)
    return (pad + nose) * foam.block_density_kg_m3


def wing_spar_inputs(mtow_kg: float, wing_area_m2: float, wingspan_m: float, aspect_ratio: float,
                     fuselage_diameter_m: float, v_cruise_ms: float, airfoil_name: str, *, v_stall_ms: float,
                     v_loiter_ms: float, settings: FabricationSettings = DEFAULT_FABRICATION,
                     root_thickness_scale: float = 1.0, gust_rating_ms: Optional[float] = None,
                     altitude_m: float = default_service_ceiling_m()) -> "WingSparInputs":
    """The wing's spar-selection inputs from sizing geometry: the CAD wing's taper and root chord, the joint where the
    spar meets a pod of this diameter at wing height (`tubes.joint_y_m`), the airfoil's thickness at the spar station
    (the foam depth bound, blended by `root_thickness_scale`), the R30 dynamic pressure of the aerodynamic torque, and
    the airfoil and `altitude_m` (the service ceiling) of the TN 4197 flutter estimate. Sizing and the kit both build
    the inputs here, so they select the same spar."""
    from src.tools.fabrication.tubes import joint_y_m  # noqa: PLC0415 (lazy: the CAD stack is optional for sizing)
    from src.tools.structures.spar_tube import (  # noqa: PLC0415
        WingSparInputs, flight_q_pa, spar_station_thickness_ratio)

    radius = POD_WIDEST_RADIUS_FRACTION * fuselage_diameter_m
    return WingSparInputs(
        mtow_kg=mtow_kg, semi_span_m=wingspan_m / 2.0,
        joint_y_m=joint_y_m(radius, WING_Z_FRACTION * fuselage_diameter_m),
        root_chord_m=trapezoid_root_chord_m(wing_area_m2, wingspan_m, WING_TAPER_RATIO), aspect_ratio=aspect_ratio,
        v_cruise_ms=v_cruise_ms, spar_thickness_ratio=spar_station_thickness_ratio(airfoil_name),
        flight_q_pa=flight_q_pa(v_stall_ms, v_loiter_ms, settings), root_thickness_scale=root_thickness_scale,
        gust_rating_ms=gust_rating_ms, airfoil_name=airfoil_name, altitude_m=altitude_m)


def pod_diameter_for_joint_m(joint_m: float) -> float:
    """The pod whose spar joint (`wing_spar_inputs`, linear in the diameter) is `joint_m`: Task 6g's critic reads the
    pod an EPP spar refusal was selected at from the refusal's joint."""
    from src.tools.fabrication.tubes import joint_y_m  # noqa: PLC0415 (lazy, as `wing_spar_inputs`)

    return joint_m / joint_y_m(POD_WIDEST_RADIUS_FRACTION, WING_Z_FRACTION)


def epp_wing_spar_mass_kg(wing: "WingSparInputs", settings: FabricationSettings = DEFAULT_FABRICATION, *,
                          insertion: bool = False) -> float:
    """Both wing panels' spar members and socket tubes as the kit cuts them [kg], from the shared selection
    (`insertion`: also checking the R14 insertion at the wing's joint, as the kit does at its pod's)."""
    from src.tools.structures.spar_tube import epp_wing_spar  # noqa: PLC0415 (lazy, see above)

    return epp_wing_spar(wing, settings, insertion=insertion).mass_kg(settings)


def tail_panel_case_loads(surface: TailSurface, cases: Sequence[WingGustCase], v_stall_ms: float, v_loiter_ms: float,
                          settings: FabricationSettings = DEFAULT_FABRICATION
                          ) -> tuple[tuple[Optional[WingGustCase], float], ...]:
    """One panel's candidate design loads (N, normal to it): (None, its R35 load, q_max S_panel CL_max), then
    (case, its CS-VLA 425/443 gust load) per wing gust case in `cases`, K_gt at its upper bound. The EPP tail spar
    (`tail_panel_inputs`) takes the largest; the foam checks take it too, with the case that sets it."""
    from src.tools.structures.spar_tube import tail_panel_load_n  # noqa: PLC0415 (lazy)

    r35 = tail_panel_load_n(surface.area_m2 / panel_count(surface.is_symmetric), v_stall_ms, v_loiter_ms, settings)
    gusts = tuple((case, tail_surface_panel_gust_n((case,), surface.dihedral_deg, surface.area_m2, surface.span_m,
                                                   surface.is_symmetric)) for case in cases)
    return ((None, r35), *gusts)


def tail_panel_inputs(surface: TailSurface, foam: EppFoam, wing: WingGustBasis,
                      settings: FabricationSettings = DEFAULT_FABRICATION) -> "TailPanelInputs":
    """One panel of a tail surface as the spar selection sees it: its design load (the larger of R35 and its gust
    load over `wing`'s gust cases, CS-VLA 425/443 on the panel-normal components; K_gt at its upper bound, since
    sizing books these spars before its mass breakdown, and so any yaw inertia estimate, exists), length from the
    axis, the CAD planform's root chord and taper, and the tail airfoil's thickness at the spar station; its flutter
    panel from the axis (`spar_tube.tail_flutter_panel`) at `wing`'s cruise speed and the foam's service ceiling
    (Task 10). Sizing and the kit pass the same `wing` (sizing builds it from its geometry, the kit
    `gust_loads.wing_gust_basis(sizing)`)."""
    from src.tools.structures.spar_tube import (  # noqa: PLC0415 (lazy)
        TailPanelInputs, spar_station_thickness_ratio, tail_flutter_panel)

    panels = panel_count(surface.is_symmetric)
    loads = tail_panel_case_loads(surface, wing_gust_cases(wing), foam.v_stall_ms, foam.v_loiter_ms, settings)
    semi_span_m = surface.span_m / panels
    root_chord_m = trapezoid_root_chord_m(surface.area_m2, surface.span_m, surface.taper_ratio)
    return TailPanelInputs(
        load_n=max(load for _, load in loads), semi_span_m=semi_span_m, root_chord_m=root_chord_m,
        taper_ratio=surface.taper_ratio, spar_thickness_ratio=spar_station_thickness_ratio(foam.tail_airfoil),
        surface=surface.name,
        panel=tail_flutter_panel(semi_span_m, root_chord_m, surface.taper_ratio, foam.tail_airfoil),
        v_cruise_ms=wing.v_cruise_ms, altitude_m=foam.service_ceiling_m)


def epp_tail_spar_mass_kg(surface: TailSurface, foam: EppFoam, wing: WingGustBasis,
                          settings: FabricationSettings = DEFAULT_FABRICATION) -> float:
    """Spar tubes of one tail surface [kg]: one spar per panel (two for a mirrored surface, one for a fin), each
    strength-sized for its panel's design load (`tail_panel_inputs`, the gust from `wing`), fitting the foam
    (telescoping down where needed) and running the whole panel from the axis."""
    from src.tools.structures.spar_tube import epp_tail_spar, tail_spar_mass_kg  # noqa: PLC0415 (lazy)

    panels = panel_count(surface.is_symmetric)
    spar = epp_tail_spar(tail_panel_inputs(surface, foam, wing, settings), settings)
    return panels * tail_spar_mass_kg(spar, settings)


__all__ = ["BlockSizes", "EppFoam", "SparTubeError", "airfoil_thickness_ratio", "epp_block_mass_kg", "epp_block_sizes",
           "epp_surface_mass_kg", "epp_wing_foam_mass_kg", "sizing_pad_end_m",
           "epp_tail_spar_mass_kg", "epp_wing_spar_mass_kg", "tail_panel_case_loads", "tail_panel_inputs",
           "wing_spar_inputs"]
