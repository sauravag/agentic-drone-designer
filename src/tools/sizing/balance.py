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
from src.tools.sizing.mass_model import Geometry
from src.tools.sizing.wing_seat import WingJoint

BALANCE_REFRESH_TOL_MAC: Final[float] = 0.005
BALANCE_REFRESH_BASIS: Final[str] = (
    "a pass is sized again when its neutral point moved by more than 0.005 MAC: the lattice's own spread from its "
    "4 x 4 mesh to 16 x 20 (AeroSandbox study, 2026-12-28: 0.7-0.8 mm, under 0.005 MAC)")


@dataclass(frozen=True)
class BalanceEstimate:
    """The neutral point, with and without the pod's term, in MACs aft of the wing's AC; the lift slope it rests on."""

    np_aft_of_wing_ac_mac: float
    surfaces_np_aft_of_wing_ac_mac: float
    pod_cm_alpha_per_rad: float
    cl_alpha_per_rad: float
    alpha_deg: float
    lift_line: tuple[float, float]  # the lattice's (CL0, CL_alpha): where the pass's next estimate starts


def sizing_vlm_model(geom: Geometry, airfoil: str, root_thickness_scale: float, joint: Optional[WingJoint]
                     ) -> VlmModel:
    """The lifting surfaces as the CAD layout would place them at DEFAULT_WING_STATION on this geometry's pod: the
    wing's root on its seat (`layout.wing_root_z_m`), each tail surface its arm behind the wing's AC."""
    root: float = trapezoid_root_chord_m(geom.wing_area_m2, geom.wingspan_m, WING_TAPER_RATIO)
    z_root: float = wing_root_z_m(geom.pod, airfoil, root_thickness_scale, root, joint)
    wing = wing_planform(geom.wing_area_m2, geom.wingspan_m, DEFAULT_WING_STATION, geom.pod, z_root)
    return VlmModel(wing=wing, tails=place_tail_surfaces(geom.tail_surfaces, wing, geom.pod), wing_airfoil=airfoil,
                    sref_m2=geom.wing_area_m2, cref_m=wing.mac_m, bref_m=geom.wingspan_m, x_ref_m=wing.x_ac_m)


def sizing_balance(geom: Geometry, airfoil: str, root_thickness_scale: float, joint: Optional[WingJoint],
                   speed_ms: float, altitude_m: float, cl: float,
                   lift_line: Optional[tuple[float, float]] = None) -> BalanceEstimate:
    """The neutral point of this geometry (module docstring) at `cl`, `speed_ms` and `altitude_m`; `lift_line`: the
    pass's previous estimate's, where the lattice starts (`asb_vlm.vlm_at_cl`)."""
    model: VlmModel = sizing_vlm_model(geom, airfoil, root_thickness_scale, joint)
    point = vlm_at_cl(model, speed_ms, altitude_m, cl, lift_line)
    pod: float = pod_cm_alpha_per_rad(geom.pod, model.wing, model.sref_m2, model.cref_m)
    surfaces: float = (point.x_np_m - model.wing.x_ac_m) / model.cref_m
    total: float = (model.x_ref_m - model.wing.x_ac_m) / model.cref_m - (point.cm_alpha + pod) / point.cl_alpha
    return BalanceEstimate(total, surfaces, pod, point.cl_alpha, point.alpha_deg, point.lift_line)


def is_same_balance(sized_on: float, found: float) -> bool:
    """Whether a pass sized on the neutral point `sized_on` stands: the one found on its geometry is within
    BALANCE_REFRESH_TOL_MAC of it."""
    return abs(found - sized_on) <= BALANCE_REFRESH_TOL_MAC


def balance_record(found: BalanceEstimate, sized_on: float, target: float) -> SizingBalance:
    """The record: the neutral point found on the settled geometry, the CG the pass placed (the target margin ahead of
    the neutral point it was sized on), and the static margin between them."""
    cg: float = sized_on - target
    return SizingBalance(np_aft_of_wing_ac_mac=found.np_aft_of_wing_ac_mac,
                         surfaces_np_aft_of_wing_ac_mac=found.surfaces_np_aft_of_wing_ac_mac,
                         pod_cm_alpha_per_rad=found.pod_cm_alpha_per_rad, sized_on_np_aft_of_wing_ac_mac=sized_on,
                         cg_aft_of_wing_ac_mac=cg,
                         static_margin=found.np_aft_of_wing_ac_mac - cg, target_static_margin=target,
                         alpha_deg=found.alpha_deg)
