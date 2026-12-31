"""AeroSandbox's two cross-checks on a settled sizing (Task 13r): they inform, never gate, and change no figure.

The AeroSandbox study (2026-12-28, sections 5.1-5.2) found its `AeroBuildup` no better founded than sizing's own drag
and CL_max (the same NeuralFoil and Götten basis), so it replaces nothing; but a large disagreement is worth a note:
(a) drag at the cruise and loiter lift coefficients, like with like (Task 13q): AeroBuildup's on the parts it models
    (DRAG_COMPARED: the bare wing and tails, the pod less its blunt nose, the centre tail boom) against sizing's for the
    same parts, with every term AeroBuildup does not model (DRAG_NOT_COMPARED: the lift booms, the bare-foam factor,
    the nose, the stopped rotors, the camera, the gear, the misc factor, any booked VSPAERO correction) on sizing's
    side of both figures: AeroBuildup's figure is sizing's CD0 + k CL^2 with sizing's part of it replaced. Each point is
    taken at its own CL (the study fitted a polar over the mission's CLs instead);
(b) the wing alone's CL_max, untrimmed at sizing's stall speed at sea level: AeroBuildup's below sizing's (sizing's
    stall speed would then be optimistic) or far above it.
The model is the lifting surfaces sizing's balance uses (`balance.sizing_vlm_model`), with the pod as a body of its own
profile (a flat pod as the superellipse of the same section area: the study's model) and the centre tail boom as a thin
body with pointed ends. Laminar flow is tripped where sizing trips it (a hand launch's surfaces).
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Final, Optional

import aerosandbox as asb

from src.schemas.aero_check import AeroCrossCheck
from src.tools.aero_cad.asb_vlm import VlmModel, airplane
from src.tools.sizing.aero_model import MISC_DRAG_FACTOR, ParasiteDrag
from src.tools.sizing.layouts import BoomSet
from src.tools.sizing.pod_shape import PodShape

DRAG_NOTE_REL: Final[float] = 0.10
DRAG_NOTE_BASIS: Final[str] = (
    "a stand-in: on g1, g1_epp_hand and g2 AeroBuildup with sizing's other terms gave 6-8 % less drag than sizing at "
    "cruise (AeroSandbox study, 2026-12-28, section 5.1), so a 10 % band is silent on the references and speaks when "
    "a design is further apart than they are")
CL_MAX_ABOVE_NOTE_REL: Final[float] = 0.15
CL_MAX_NOTE_BASIS: Final[str] = (
    "a stand-in: AeroBuildup's wing-alone CL_max ran 6-10 % above sizing's 0.90 x the 2D maximum on g1, g1_epp_hand "
    "and g2 (study, section 5.2); below sizing's, sizing's stall speed would not be the conservative one, and more "
    "than 15 % above it is outside the spread measured")
DRAG_COMPARED: Final[str] = (
    "the profile drag of the bare wing and tails, the pod less its blunt nose and the centre tail boom (AeroBuildup's "
    "own, against sizing's), each at the flight point's CL with the induced drag")
DRAG_NOT_COMPARED: Final[str] = (
    "the lift booms, the bare-foam (EPP) surface factor's share, the blended root, the blunt nose, the "
    "stopped lift rotors, the camera, the gear, the misc factor and any booked VSPAERO correction")
STALL_SWEEP_DEG: Final[tuple[float, float, float]] = (0.0, 22.0, 1.0)  # the study's range, coarse steps first
STALL_REFINE_DEG: Final[float] = 0.25  # then this step within one coarse step of the best
SECANT_STEPS: Final[int] = 16
SECANT_TOL: Final[float] = 1e-6
SHAPE_BISECT_STEPS: Final[int] = 60
BOOM_TAPER_DIAMETERS: Final[float] = 1.0  # each boom end is pointed over one diameter


@dataclass(frozen=True)
class FlightPoint:
    cl: float
    speed_ms: float


@dataclass(frozen=True)
class CrossCheckInputs:
    """What the cross-checks read from a settled sizing."""

    surfaces: VlmModel
    pod: PodShape
    booms: tuple[BoomSet, ...]
    tail_boom_x_m: float  # where the centre tail boom starts (`layouts.tail_boom_root_m`)
    laminar_fraction: Optional[float]
    drag: ParasiteDrag  # sizing's CD0 by term
    cd0: float  # sizing's CD0 with any booked correction
    k: float
    cruise: FlightPoint
    loiter: FlightPoint
    ceiling_m: float
    cl_max: float
    v_stall_ms: float  # equivalent (sea-level) stall speed
    surface_factor: float = 1.0  # sizing's bare-foam profile factor (`aero_model.surface_drag_factor`)


def modelled_cd0(drag: ParasiteDrag, surface_factor: float) -> float:
    """Sizing's CD0 for the parts AeroBuildup models, before the misc factor (DRAG_COMPARED): the wing and tails'
    profile drag at the base finish without the blended root's delta (the bare-foam factor `surface_factor`, 1.0 on a
    film-covered wing, multiplies both), the pod less its blunt nose, and the centre tail boom (the boom terms less
    the lift booms')."""
    return ((drag.lifting - drag.root_delta) / surface_factor + drag.fuselage - drag.nose + drag.booms
            - drag.lift_booms)


def unmodelled_cd0(drag: ParasiteDrag, cd0: float, surface_factor: float) -> float:
    """Every term of sizing's CD0 that AeroBuildup does not model (DRAG_NOT_COMPARED), as sizing books it: what stays
    on sizing's side of both figures."""
    return cd0 - MISC_DRAG_FACTOR * modelled_cd0(drag, surface_factor)


def cd_with_sizing_terms(out: dict[str, Any], cd0: float, drag: ParasiteDrag, surface_factor: float,
                         q_s: float) -> float:
    """AeroBuildup's CD on the parts it models, taken through the misc factor as sizing's own parts are (its induced
    drag outside it), plus sizing's terms for everything else (`unmodelled_cd0`): when AeroBuildup gives exactly
    sizing's figure for its parts, this is sizing's CD."""
    induced: float = float(out["D_induced"]) / q_s
    return MISC_DRAG_FACTOR * (float(out["CD"]) - induced) + induced + unmodelled_cd0(drag, cd0, surface_factor)


def drag_note(point: str, cd_sizing: float, cd_asb: float) -> Optional[str]:
    """The drag note at one flight point, or None within DRAG_NOTE_REL (DRAG_NOTE_BASIS)."""
    gap: float = cd_asb / cd_sizing - 1.0
    if abs(gap) <= DRAG_NOTE_REL:
        return None
    side: str = "above" if gap > 0 else "below"
    return (f"AeroSandbox's drag at {point} ({cd_asb:.4f}, AeroBuildup on the wing, tails, pod and boom with sizing's "
            f"own terms for the rest) is {abs(gap):.0%} {side} sizing's ({cd_sizing:.4f}); sizing's figure is kept. "
            f"Compared: {DRAG_COMPARED}; on sizing's side of both figures: {DRAG_NOT_COMPARED}. The band is "
            f"{DRAG_NOTE_REL:.0%}, {DRAG_NOTE_BASIS}")


def cl_max_note(cl_max_sizing: float, cl_max_asb: float) -> Optional[str]:
    """The wing-alone CL_max note, or None from sizing's figure to CL_MAX_ABOVE_NOTE_REL above it."""
    if cl_max_asb < cl_max_sizing:
        return (f"AeroSandbox's CL_max of the wing alone ({cl_max_asb:.3f}) is below sizing's ({cl_max_sizing:.3f}): "
                f"sizing's stall speed may be optimistic; sizing's figure is kept ({CL_MAX_NOTE_BASIS})")
    if cl_max_asb > (1.0 + CL_MAX_ABOVE_NOTE_REL) * cl_max_sizing:
        return (f"AeroSandbox's CL_max of the wing alone ({cl_max_asb:.3f}) is {cl_max_asb / cl_max_sizing - 1.0:.0%} "
                f"above sizing's ({cl_max_sizing:.3f}); sizing's figure is kept ({CL_MAX_NOTE_BASIS})")
    return None


def _area_ratio(n: float) -> float:
    """Area of the superellipse |y/a|^n + |z/b|^n = 1 over 4ab."""
    return math.gamma(1.0 + 1.0 / n) ** 2 / math.gamma(1.0 + 2.0 / n)


def _superellipse_shape(pod: PodShape) -> float:
    """The exponent whose superellipse has the area of the pod's full section (2 for a round pod)."""
    if pod.is_round:
        return 2.0
    target: float = pod.full_section.area_m2 / (pod.width_m * pod.height_m)
    lo, hi = 2.0, 50.0
    for _ in range(SHAPE_BISECT_STEPS):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if _area_ratio(mid) < target else (lo, mid)
    return 0.5 * (lo + hi)


def _bodies(inputs: CrossCheckInputs) -> list[asb.Fuselage]:
    """The pod on its axis, pointed at both ends, and the centre tail boom (lift booms are off the axis and left out,
    as AeroBuildup's own docstring leaves their interference out)."""
    pod = inputs.pod
    shape: float = _superellipse_shape(pod)
    stations = [(0.0, 0.0), *pod.profile, (1.0, 0.0)]
    bodies = [asb.Fuselage(name="Pod", xsecs=[
        asb.FuselageXSec(xyz_c=[f * pod.length_m, 0.0, 0.0], width=s * pod.width_m, height=s * pod.height_m,
                         shape=shape) for f, s in stations])]
    for boom in (b for b in inputs.booms if b.name == "tail_boom"):
        d, x0 = boom.diameter_m, inputs.tail_boom_x_m
        x1, taper = x0 + boom.length_m, min(BOOM_TAPER_DIAMETERS * d, 0.25 * boom.length_m)
        bodies.append(asb.Fuselage(name="Boom", xsecs=[asb.FuselageXSec(xyz_c=[x, 0.0, 0.0], radius=r / 2.0)
                                                       for x, r in ((x0, 0.0), (x0 + taper, d), (x1 - taper, d),
                                                                    (x1, 0.0))]))
    return bodies


def _run(plane: asb.Airplane, speed_ms: float, altitude_m: float, alpha_deg: float,
         laminar_fraction: Optional[float]) -> dict[str, Any]:
    trip = {} if laminar_fraction is None else {"xtr_upper": laminar_fraction, "xtr_lower": laminar_fraction}
    point = asb.OperatingPoint(atmosphere=asb.Atmosphere(altitude=altitude_m), velocity=speed_ms, alpha_deg=alpha_deg)
    return asb.AeroBuildup(plane, point, **trip).run()


def _at_cl(plane: asb.Airplane, point: FlightPoint, altitude_m: float, laminar: Optional[float]) -> dict[str, Any]:
    """AeroBuildup at the alpha that gives the point's CL, controls at zero (secant)."""
    a0, a1 = 0.0, 4.0
    out0 = _run(plane, point.speed_ms, altitude_m, a0, laminar)
    out1 = _run(plane, point.speed_ms, altitude_m, a1, laminar)
    for _ in range(SECANT_STEPS):
        c0, c1 = float(out0["CL"]) - point.cl, float(out1["CL"]) - point.cl
        if abs(c1) < SECANT_TOL or c1 == c0:
            break
        a0, a1, out0 = a1, a1 - c1 * (a1 - a0) / (c1 - c0), out1
        out1 = _run(plane, point.speed_ms, altitude_m, a1, laminar)
    return out1


def _wing_cl_max(plane: asb.Airplane, inputs: CrossCheckInputs) -> float:
    """The largest CL of the wing alone over STALL_SWEEP_DEG, refined to STALL_REFINE_DEG around the best; untripped,
    as sizing's CL_max comes from the free-transition stall polar (review of Task 13r, M2)."""
    wing = plane.deepcopy()
    wing.wings, wing.fuselages = wing.wings[:1], []
    lo, hi, step = STALL_SWEEP_DEG
    alphas = [lo + i * step for i in range(int(round((hi - lo) / step)) + 1)]
    lift = {a: float(_run(wing, inputs.v_stall_ms, 0.0, a, None)["CL"]) for a in alphas}
    best = max(lift, key=lambda a: lift[a])
    fine = [best + i * STALL_REFINE_DEG for i in range(-3, 4) if lo <= best + i * STALL_REFINE_DEG <= hi]
    lift.update({a: float(_run(wing, inputs.v_stall_ms, 0.0, a, None)["CL"]) for a in fine
                 if a not in lift})
    return max(lift.values())


@lru_cache(maxsize=256)
def aero_cross_check(inputs: CrossCheckInputs) -> AeroCrossCheck:
    """The two cross-checks (module docstring) on a settled sizing; memoised on its exact inputs."""
    plane = airplane(inputs.surfaces)
    plane.fuselages = _bodies(inputs)
    rho: float = float(asb.Atmosphere(altitude=inputs.ceiling_m).density())
    figures: dict[str, tuple[float, float]] = {}
    for name, point in (("cruise", inputs.cruise), ("loiter", inputs.loiter)):
        q_s = 0.5 * rho * point.speed_ms**2 * inputs.surfaces.sref_m2
        out = _at_cl(plane, point, inputs.ceiling_m, inputs.laminar_fraction)
        figures[name] = (inputs.cd0 + inputs.k * point.cl**2,
                         cd_with_sizing_terms(out, inputs.cd0, inputs.drag, inputs.surface_factor, q_s))
    cl_max_asb: float = _wing_cl_max(plane, inputs)
    notes = [drag_note(name, *figures[name]) for name in ("cruise", "loiter")]
    notes.append(cl_max_note(inputs.cl_max, cl_max_asb))
    return AeroCrossCheck(cd_sizing_cruise=figures["cruise"][0], cd_asb_cruise=figures["cruise"][1],
                          cd_sizing_loiter=figures["loiter"][0], cd_asb_loiter=figures["loiter"][1],
                          cl_max_sizing=inputs.cl_max, cl_max_asb_wing=cl_max_asb,
                          notes=tuple(n for n in notes if n is not None))
