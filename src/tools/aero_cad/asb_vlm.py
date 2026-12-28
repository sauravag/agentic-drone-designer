"""AeroSandbox's vortex lattice (`asb.VortexLatticeMethod`) on the app's lifting surfaces (Task 13r).

The AeroSandbox study (`docs/research/2026-12-28-aerosandbox-in-loop-check.md`, section 5.3-5.4) found its lattice,
lifting surfaces only, within 0.005-0.022 MAC of AVL's neutral point and within 0.1-6 % of AVL's Cl_p, Cm_q, Cl_r,
Cn_p and Cl_beta on g1, g1_epp_hand and g2. It is used twice: sizing's balance estimate (`sizing.balance`) and the
flight model's rate terms when AVL is absent (`avl.stage`).

The surfaces are built as the AVL model builds them (`avl.model.section_points`, `tail_incidence_deg`): the wing from
the plane of symmetry to the tip with sections at the aileron's ends, the tails where the layout puts them with
sections at their controls' ends, NACA 0010 on the tails, the app's own airfoil coordinates (AVL takes the same
camber line), the lifting tail turned by the tail-trim incidence. No control is deflected, so none is modelled; no pod
and no booms (the pod's pitch term is the app's handbook one, `stability.pod_cm_alpha_per_rad`).

AeroSandbox gives Cl and Cn in body axes and the rates p, q, r as body-axis rates, non-dimensional on b_ref / 2V and
c_ref / 2V (its `run_with_stability_derivatives` docstring, 4.6.1): with c_ref the MAC and b_ref the span these are the
axes and references the AVL path's figures are in after `avl.run.body_rate_block`, so no rotation is applied here.
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Optional

import aerosandbox as asb

from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AILERON_ETA, TAIL_CONTROL_ETA, PlacedTailSurface, SurfacePlanform
from src.tools.avl.model import section_points, tail_incidence_deg
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME

VLM_CHORDWISE_PANELS: Final[int] = 4
VLM_SPANWISE_PANELS: Final[int] = 4  # on each section of a surface (three sections a wing half)
VLM_MESH_BASIS: Final[str] = (
    "4 x 4 panels (chordwise x spanwise on each section): from 4 x 4 to 16 x 20 the AeroSandbox study's neutral point "
    "moved 0.7-0.8 mm (under 0.005 MAC) on g1, g1_epp_hand and g2, CL_alpha 0.15 %, Cl_p 0.3 %, Cn_beta 1.1 % "
    "(AeroSandbox 4.6.1, 2026-12-28)")
# The once-per-CAD fallback's mesh (review of Task 13r, M1): Cn_p is not converged at 4 x 4 (g1_epp_hand -0.0224;
# -0.0206 at 8 x 8 and at 12 x 12; AVL -0.0193), and 8 x 8 costs about 0.1 s once a CAD. The balance stays 4 x 4.
FALLBACK_PANELS: Final[tuple[int, int]] = (8, 8)  # chordwise, spanwise on each section
Panels = tuple[int, int]
VLM_SOURCE: Final[str] = "asb_vlm"
CACHE_SIZE: Final[int] = 4096  # distinct geometries and flight conditions kept per process
ALPHA_PROBE_DEG: Final[float] = 0.0  # the lattice is linear in alpha: one run here gives CL0 and CL_alpha
LIFT_LINE_CL_REL_TOL: Final[float] = 0.005
LIFT_LINE_BASIS: Final[str] = (
    "a run at the alpha a given lift line (CL0, CL_alpha) puts the CL at stands when its CL is within 0.5 % of the "
    "one asked: g1's lattice neutral point moves 0.0075 MAC a degree of alpha (2026-12-29, 0 to 5 deg), and 0.5 % of "
    "a cruise CL of 0.4-0.7 is 0.02-0.04 deg, under 0.0003 MAC; else the run's own slope corrects it once")


@dataclass(frozen=True)
class VlmModel:
    """The lifting surfaces and the reference: area, chord (the wing's MAC), span and moment reference (CAD axes)."""

    wing: SurfacePlanform
    tails: tuple[PlacedTailSurface, ...]
    wing_airfoil: str
    sref_m2: float
    cref_m: float
    bref_m: float
    x_ref_m: float
    z_ref_m: float = 0.0
    tail_nose_down_deg: float = 0.0


@dataclass(frozen=True)
class VlmLift:
    """The lattice at one alpha with every control at zero: its lift, lift slope and pitch slope (per rad, about the
    model's reference) and its neutral point (lifting surfaces only)."""

    alpha_deg: float
    cl: float
    cl_alpha: float
    cm_alpha: float
    x_np_m: float

    @property
    def lift_line(self) -> tuple[float, float]:
        """(CL0, CL_alpha per rad): where the next lattice on a nearly equal geometry starts (`vlm_at_cl`)."""
        return self.cl - self.cl_alpha * math.radians(self.alpha_deg), self.cl_alpha


@dataclass(frozen=True)
class VlmRates:
    """The lattice's sideslip and rate derivatives at one alpha (per rad, body axes, rates non-dimensional)."""

    alpha_deg: float
    cl_beta: float
    cn_beta: float
    cy_beta: float
    cl_p: float
    cn_p: float
    cl_r: float
    cn_r: float
    cl_q: float
    cm_q: float


def _surface(name: str, plan: SurfacePlanform, airfoil: asb.Airfoil, incidence_deg: float,
             control_eta: tuple[float, float], vertical: bool) -> asb.Wing:
    xsecs = [asb.WingXSec(xyz_le=[p.x_m, p.y_m, p.z_m], chord=p.chord_m, twist_deg=incidence_deg, airfoil=airfoil)
             for p in section_points(plan, control_eta, vertical)]
    return asb.Wing(name=name, symmetric=not vertical, xsecs=xsecs)


def _tail(tail: PlacedTailSurface, airfoil: asb.Airfoil, nose_down_deg: float) -> asb.Wing:
    incidence: float = tail_incidence_deg(tail, nose_down_deg)
    return _surface(tail.name, tail.planform, airfoil, incidence, TAIL_CONTROL_ETA, tail.is_vertical)


def airplane(model: VlmModel) -> asb.Airplane:
    """The model as an AeroSandbox airplane (module docstring)."""
    tail_foil: asb.Airfoil = load_airfoil(TAIL_AIRFOIL_NAME).to_asb()
    wing: asb.Wing = _surface("Wing", model.wing, load_airfoil(model.wing_airfoil).to_asb(), 0.0, AILERON_ETA, False)
    tails = [_tail(t, tail_foil, model.tail_nose_down_deg) for t in model.tails]
    return asb.Airplane(name=model.wing_airfoil, xyz_ref=[model.x_ref_m, 0.0, model.z_ref_m], wings=[wing, *tails],
                        s_ref=model.sref_m2, c_ref=model.cref_m, b_ref=model.bref_m)


def _run(plane: asb.Airplane, speed_ms: float, altitude_m: float, alpha_deg: float, rates: bool,
         panels: Panels = (VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS)) -> dict[str, Any]:
    """One lattice solution with its alpha derivatives, and with `rates` its sideslip and rate derivatives too."""
    point = asb.OperatingPoint(atmosphere=asb.Atmosphere(altitude=altitude_m), velocity=speed_ms, alpha_deg=alpha_deg)
    analysis = asb.VortexLatticeMethod(plane, point, spanwise_resolution=panels[1], chordwise_resolution=panels[0])
    return analysis.run_with_stability_derivatives(alpha=True, beta=rates, p=rates, q=rates, r=rates)


def _alpha_for(cl: float, lift_line: tuple[float, float]) -> float:
    return math.degrees((cl - lift_line[0]) / lift_line[1])


@lru_cache(maxsize=CACHE_SIZE)
def vlm_at_cl(model: VlmModel, speed_ms: float, altitude_m: float, cl: float,
              lift_line: Optional[tuple[float, float]] = None,
              panels: Panels = (VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS)) -> VlmLift:
    """The lattice at the alpha that gives `cl` (controls at zero). Without a lift line, one run at ALPHA_PROBE_DEG
    gives it; with one (the previous lattice of the same pass, `VlmLift.lift_line`), the run at the alpha it gives
    stands when within LIFT_LINE_CL_REL_TOL of `cl`, else its own slope corrects it once (LIFT_LINE_BASIS). Memoised
    on the exact inputs (each worker process has its own cache; the lattice is deterministic)."""
    plane = airplane(model)
    if lift_line is None:
        probe = _run(plane, speed_ms, altitude_m, ALPHA_PROBE_DEG, rates=False, panels=panels)
        lift_line = float(probe["CL"]) - float(probe["CLa"]) * math.radians(ALPHA_PROBE_DEG), float(probe["CLa"])
    alpha_deg: float = _alpha_for(cl, lift_line)
    out = _run(plane, speed_ms, altitude_m, alpha_deg, rates=False, panels=panels)
    if abs(float(out["CL"]) - cl) > LIFT_LINE_CL_REL_TOL * abs(cl):
        alpha_deg += math.degrees((cl - float(out["CL"])) / float(out["CLa"]))
        out = _run(plane, speed_ms, altitude_m, alpha_deg, rates=False, panels=panels)
    return VlmLift(alpha_deg=alpha_deg, cl=float(out["CL"]), cl_alpha=float(out["CLa"]), cm_alpha=float(out["Cma"]),
                   x_np_m=float(out["x_np"]))


@lru_cache(maxsize=CACHE_SIZE)
def vlm_rates_at_cl(model: VlmModel, speed_ms: float, altitude_m: float, cl: float,
                    panels: Panels = (VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS)) -> VlmRates:
    """The sideslip and rate derivatives at the alpha `vlm_at_cl` finds for `cl`, on `panels`."""
    alpha_deg: float = vlm_at_cl(model, speed_ms, altitude_m, cl, panels=panels).alpha_deg
    out = _run(airplane(model), speed_ms, altitude_m, alpha_deg, rates=True, panels=panels)
    return VlmRates(alpha_deg=alpha_deg, cl_beta=float(out["Clb"]), cn_beta=float(out["Cnb"]),
                    cy_beta=float(out["CYb"]), cl_p=float(out["Clp"]), cn_p=float(out["Cnp"]), cl_r=float(out["Clr"]),
                    cn_r=float(out["Cnr"]), cl_q=float(out["CLq"]), cm_q=float(out["Cmq"]))
