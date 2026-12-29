"""Sizing's balance estimate (Task 13r): where the neutral point is, so sizing's CG sits the target margin ahead of it.

Before Task 13r sizing placed its CG the target static margin ahead of the wing's aerodynamic centre: it took the
neutral point to be there, ignoring the tail. The AeroSandbox study (2026-12-28, section 5.3) found the lifting
surfaces' margin at that CG 0.33-0.37 against the 0.11 target on g1, g1_epp_hand and g2: the CG that places the gear and
the battery was about 0.2 MAC too far forward. It also found AeroSandbox's vortex lattice on the lifting surfaces
within 0.005-0.022 MAC of AVL's neutral point.

So, once a sizing pass has settled, its neutral point is estimated on its own geometry at sizing's wing station
(DEFAULT_WING_STATION): the lattice's (`aero_cad.asb_vlm`, at the cruise lift coefficient at the service ceiling,
where the study ran it) plus the app's handbook pod term, the one the post-CAD path adds to VSPAERO's
(`stability.pod_cm_alpha_per_rad`). The pass is sized again on it when it moved by more than BALANCE_REFRESH_TOL_MAC
from the one the pass was sized on, as the airfoil and the flat pod are (`mission_solver._size_airfoil`).
"""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.aero_check import SizingBalance
from src.tools.aero_cad.asb_vlm import VlmModel, vlm_at_cl
from src.tools.aero_cad.layout import place_tail_surfaces, wing_planform, wing_root_z_m
from src.tools.aero_cad.stability import pod_cm_alpha_per_rad
from src.tools.sizing.layouts import DEFAULT_WING_STATION, WING_TAPER_RATIO, trapezoid_root_chord_m
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.kit_structure import KitStructure, kit_pod
from src.tools.sizing.mass_model import Geometry
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint

BALANCE_REFRESH_TOL_MAC: Final[float] = 0.005
BALANCE_REFRESH_BASIS: Final[str] = (
    "a pass is sized again when its neutral point moved by more than 0.005 MAC: the lattice's own spread from its "
    "4 x 4 mesh to 16 x 20 (AeroSandbox study, 2026-12-28: 0.7-0.8 mm, under 0.005 MAC)")
# The lattice plus the pod term against the packer's own reference (VSPAERO plus the same pod term, `cad_packer`):
# a known one-sided bias, stated and not corrected (review of Task 13r, I2).
LATTICE_BIAS_MAC: Final[tuple[float, float]] = (0.02, 0.06)
LATTICE_BIAS_BASIS: Final[str] = (
    "a known bias, stated and not subtracted (ruling of 2026-12-29: unstable, median 0.035 +- 0.02 MAC; a constant "
    "would absorb the parts below, and the CAD packer re-balances on the packed CG, from which the kit's gear, the "
    "JSBSim contacts and the tail-touch note come): on the five references the lattice's neutral point (plus the pod "
    "term) stands 0.017-0.059 MAC aft of VSPAERO's with the same pod term, the packer's reference. That is not the "
    "whole gap to the post-CAD figure: the rest is the wing station (the CAD balanced g1_epp_hand at 0.50 where "
    "sizing uses 0.30, with no CAD re-run to learn it) and the pod the CAD grows from its components (g2, "
    "g2_vtail); and VSPAERO plus the pod term itself sits 0.008-0.031 MAC forward of AVL plus the pod term "
    "(reviews of Task 13r)")


def drag_pod(geom: Geometry, built: Optional[BuiltMass], kit: Optional[KitStructure] = None) -> PodShape:
    """The pod the fuselage drag sees: the built pod when there is one (kit-fix 5.2: mass and drag only; `geom.pod`
    stays the sized one, so the gear does not move), else the kit-structure model's pod (the sized pod at the kit's
    floor width) when sized on it."""
    if built is not None:
        return built.pod
    if kit is not None:
        return kit_pod(geom.pod, kit)
    return geom.pod


def balance_station(built: Optional[BuiltMass]) -> float:
    """The wing station the balance runs at: the CAD's on a CAD re-run (its ledger carries it), else
    DEFAULT_WING_STATION. The CAD's station reaches only the balance: sizing's own wing and gear stay at
    DEFAULT_WING_STATION on a CAD re-run too."""
    return DEFAULT_WING_STATION if built is None or built.wing_station is None else built.wing_station


@dataclass(frozen=True)
class BalanceEstimate:
    """The neutral point, with and without the pod's term, in MACs aft of the wing's AC; the lift slope it rests on."""

    np_aft_of_wing_ac_mac: float
    surfaces_np_aft_of_wing_ac_mac: float
    pod_cm_alpha_per_rad: float
    cl_alpha_per_rad: float
    alpha_deg: float
    lift_line: tuple[float, float]  # the lattice's (CL0, CL_alpha): where the pass's next estimate starts


def sizing_vlm_model(geom: Geometry, airfoil: str, root_thickness_scale: float, joint: Optional[WingJoint],
                     pod: Optional[PodShape] = None, station: float = DEFAULT_WING_STATION) -> VlmModel:
    """The lifting surfaces as the CAD layout would place them at `station` on `pod` (the pod the drag sees, the
    built one when there is one; else the geometry's): the wing's root on its seat (`layout.wing_root_z_m`), each tail
    surface its arm behind the wing's AC."""
    pod = geom.pod if pod is None else pod
    root: float = trapezoid_root_chord_m(geom.wing_area_m2, geom.wingspan_m, WING_TAPER_RATIO)
    z_root: float = wing_root_z_m(pod, airfoil, root_thickness_scale, root, joint)
    wing = wing_planform(geom.wing_area_m2, geom.wingspan_m, station, pod, z_root)
    return VlmModel(wing=wing, tails=place_tail_surfaces(geom.tail_surfaces, wing, pod), wing_airfoil=airfoil,
                    sref_m2=geom.wing_area_m2, cref_m=wing.mac_m, bref_m=geom.wingspan_m, x_ref_m=wing.x_ac_m)


def sizing_balance(geom: Geometry, airfoil: str, root_thickness_scale: float, joint: Optional[WingJoint],
                   speed_ms: float, altitude_m: float, cl: float,
                   lift_line: Optional[tuple[float, float]] = None, pod: Optional[PodShape] = None,
                   station: float = DEFAULT_WING_STATION) -> BalanceEstimate:
    """The neutral point of this geometry (module docstring) at `cl`, `speed_ms` and `altitude_m`, on `pod` at
    `station` (`sizing_vlm_model`); `lift_line`: the pass's previous estimate's, where the lattice starts
    (`asb_vlm.vlm_at_cl`)."""
    body: PodShape = geom.pod if pod is None else pod
    model: VlmModel = sizing_vlm_model(geom, airfoil, root_thickness_scale, joint, body, station)
    point = vlm_at_cl(model, speed_ms, altitude_m, cl, lift_line)
    pod_term: float = pod_cm_alpha_per_rad(body, model.wing, model.sref_m2, model.cref_m)
    surfaces: float = (point.x_np_m - model.wing.x_ac_m) / model.cref_m
    total: float = (model.x_ref_m - model.wing.x_ac_m) / model.cref_m - (point.cm_alpha + pod_term) / point.cl_alpha
    return BalanceEstimate(total, surfaces, pod_term, point.cl_alpha, point.alpha_deg, point.lift_line)


def is_same_balance(sized_on: float, found: float) -> bool:
    """Whether a pass sized on the neutral point `sized_on` stands: the one found on its geometry is within
    BALANCE_REFRESH_TOL_MAC of it."""
    return abs(found - sized_on) <= BALANCE_REFRESH_TOL_MAC


def balance_record(found: BalanceEstimate, sized_on: float, target: float, *, pod_width_m: float = 0.0,
                   wing_station: float = DEFAULT_WING_STATION) -> SizingBalance:
    """The record: the neutral point found on the settled geometry, the CG the pass placed (the target margin ahead of
    the neutral point it was sized on), and the static margin between them."""
    cg: float = sized_on - target
    return SizingBalance(np_aft_of_wing_ac_mac=found.np_aft_of_wing_ac_mac,
                         surfaces_np_aft_of_wing_ac_mac=found.surfaces_np_aft_of_wing_ac_mac,
                         pod_cm_alpha_per_rad=found.pod_cm_alpha_per_rad, sized_on_np_aft_of_wing_ac_mac=sized_on,
                         cg_aft_of_wing_ac_mac=cg,
                         static_margin=found.np_aft_of_wing_ac_mac - cg, target_static_margin=target,
                         alpha_deg=found.alpha_deg, pod_width_m=pod_width_m, wing_station=wing_station,
                         lattice_bias_mac=LATTICE_BIAS_MAC, lattice_bias_basis=LATTICE_BIAS_BASIS)
