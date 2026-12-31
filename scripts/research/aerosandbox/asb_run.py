"""AeroSandbox's whole-aircraft methods on one design: evaluation, trim, derivatives, stall sweep (research only).

Methods (names used in the results):
* "AB"       AeroBuildup with the pod and booms; "AB_nofus" the same without any fuselage;
* "VLM"      VortexLatticeMethod (lifting surfaces only, inviscid) at a stated resolution;
* "VLMp"     the same with `include_profile_drag=True` (AeroSandbox >= 4.3 only);
* "LL"       LiftingLine (NeuralFoil sections, the wings' mutual downwash, fuselages as AeroBuildup has them).
Every number returned is AeroSandbox's own output, or a derived figure named as such (trim by Newton iteration on
alpha and the pitch control, static margin, a parabolic fit of CD on CL^2).
"""

import math
import time
from typing import Any, Callable, Optional

import aerosandbox as asb
import numpy as np

import asb_model as m

Plane = asb.Airplane
Result = dict[str, Any]
TRIM_STEP_ALPHA_DEG: float = 0.5
TRIM_STEP_CONTROL_DEG: float = 1.0
TRIM_ITERATIONS: int = 8
TRIM_TOL: float = 1e-6
DERIVATIVE_KEYS: tuple[str, ...] = ("CLa", "Cma", "CDa", "CYb", "Clb", "Cnb", "CYp", "Clp", "Cnp", "CLq", "Cmq",
                                    "CYr", "Clr", "Cnr", "x_np")


def _floats(out: dict[str, Any], keys: tuple[str, ...]) -> dict[str, float]:
    return {k: scalar(out[k]) for k in keys if k in out}


def analysis(method: str, plane: Plane, op: asb.OperatingPoint, opts: dict[str, Any]) -> Any:
    """The AeroSandbox analysis object for `method` (see the module docstring)."""
    if method in ("AB", "AB_nofus"):
        if method == "AB_nofus":
            plane = plane.deepcopy()
            plane.fuselages = []
        extra = {k: opts[k] for k in ("model_size", "xtr_upper", "xtr_lower") if k in opts} if m._new_api() else {}
        return asb.AeroBuildup(plane, op, **extra)
    if method in ("VLM", "VLMp"):
        extra = {"include_profile_drag": True} if method == "VLMp" else {}
        return asb.VortexLatticeMethod(plane, op, spanwise_resolution=opts.get("span_res", 10),
                                       chordwise_resolution=opts.get("chord_res", 10), **extra)
    if method == "LL":
        return asb.LiftingLine(plane, op, **({k: opts[k] for k in ("xtr_upper", "xtr_lower") if k in opts}
                                             if m._new_api() else {}))
    raise ValueError(f"unknown method {method!r}")


def scalar(value: Any) -> float:
    """A float from a number or a one-element array (4.2.10's LiftingLine returns arrays of shape (1,))."""
    return float(np.ravel(np.asarray(value, dtype=float))[0])


def _scalars(out: dict[str, Any]) -> dict[str, Any]:
    return {k: (scalar(v) if isinstance(v, np.ndarray) and v.size == 1 else v) for k, v in out.items()}


def run(method: str, plane: Plane, op: asb.OperatingPoint, opts: dict[str, Any]) -> dict[str, Any]:
    return _scalars(analysis(method, plane, op, opts).run())


def trim(method: str, plane: Plane, atm: asb.Atmosphere, speed: float, cl_target: float, pitch: str,
         opts: dict[str, Any]) -> Optional[dict[str, float]]:
    """Alpha and pitch-control deflection for CL = cl_target and Cm = 0 about the reference point (Newton with
    finite differences); None when the control has no pitch effect in this method or the iteration does not settle."""
    alpha, delta = 2.0, 0.0

    def at(a: float, d: float) -> np.ndarray:
        out = run(method, m.set_deflections(plane, {pitch: d}), m.op_point(atm, speed, a), opts)
        return np.array([float(out["CL"]) - cl_target, float(out["Cm"])])

    for _ in range(TRIM_ITERATIONS):
        f = at(alpha, delta)
        if np.max(np.abs(f)) < TRIM_TOL:
            return {"alpha_deg": alpha, "pitch_deg": delta}
        jac = np.column_stack([(at(alpha + TRIM_STEP_ALPHA_DEG, delta) - f) / TRIM_STEP_ALPHA_DEG,
                               (at(alpha, delta + TRIM_STEP_CONTROL_DEG) - f) / TRIM_STEP_CONTROL_DEG])
        if abs(jac[1, 1]) < 1e-9:
            return None
        step = np.linalg.solve(jac, -f)
        alpha, delta = alpha + float(step[0]), delta + float(step[1])
    return None


def alpha_for_cl(method: str, plane: Plane, atm: asb.Atmosphere, speed: float, cl_target: float,
                 opts: dict[str, Any]) -> float:
    """Alpha giving CL = cl_target with every control at zero (secant iteration)."""
    a0, a1 = 0.0, 4.0
    c0 = float(run(method, plane, m.op_point(atm, speed, a0), opts)["CL"]) - cl_target
    for _ in range(TRIM_ITERATIONS * 2):
        c1 = float(run(method, plane, m.op_point(atm, speed, a1), opts)["CL"]) - cl_target
        if abs(c1) < TRIM_TOL:
            return a1
        a0, a1, c0 = a1, a1 - c1 * (a1 - a0) / (c1 - c0), c1
    return a1


def drag_split(method: str, out: dict[str, Any], q_s: float) -> dict[str, float]:
    """CD by part, as the method reports it: AeroBuildup gives each wing's and fuselage's profile drag and the total
    induced drag; the VLM and the lifting line give a total."""
    split: dict[str, float] = {"total": float(out["CD"])}
    if method.startswith("AB"):
        parts = [*out["wing_aero_components"], *out["fuselage_aero_components"]]
        for i, comp in enumerate(parts):
            split[f"profile_{i}"] = scalar(comp.D) / q_s
        split["induced"] = scalar(out["D_induced"]) / q_s
        if "D_wave" in out:
            split["wave"] = scalar(out["D_wave"]) / q_s
    return split


def point(method: str, plane: Plane, atm: asb.Atmosphere, speed: float, cl_target: float, pitch: str,
          opts: dict[str, Any], derivatives: bool = True) -> Result:
    """One flight point: untrimmed (controls at zero) CL, CD and split at cl_target; then trimmed, with derivatives."""
    q_s = 0.5 * float(atm.density()) * speed**2 * plane.s_ref
    a0 = alpha_for_cl(method, plane, atm, speed, cl_target, opts)
    out0 = run(method, plane, m.op_point(atm, speed, a0), opts)
    result: Result = {"untrimmed": {"alpha_deg": a0, "CL": float(out0["CL"]), "CD": float(out0["CD"]),
                                    "Cm": float(out0["Cm"]), "split": drag_split(method, out0, q_s)}}
    t = trim(method, plane, atm, speed, cl_target, pitch, opts)
    result["trim"] = t
    if t is None:
        return result
    trimmed = m.set_deflections(plane, {pitch: t["pitch_deg"]})
    ana = analysis(method, trimmed, m.op_point(atm, speed, t["alpha_deg"]), opts)
    out = _scalars(ana.run_with_stability_derivatives() if derivatives else ana.run())
    result["trimmed"] = {"CL": float(out["CL"]), "CD": float(out["CD"]), "Cm": float(out["Cm"]),
                         "split": drag_split(method, out, q_s), **_floats(out, DERIVATIVE_KEYS)}
    return result


def polar(method: str, plane: Plane, atm: asb.Atmosphere, speed: float, alphas: np.ndarray,
          opts: dict[str, Any]) -> dict[str, list[float]]:
    """CL, CD, Cm over `alphas` with every control at zero (one point at a time: every method accepts that)."""
    rows = [run(method, plane, m.op_point(atm, speed, float(a)), opts) for a in alphas]
    return {"alpha_deg": [float(a) for a in alphas], **{k: [float(r[k]) for r in rows] for k in ("CL", "CD", "Cm")}}


def parabolic_fit(cl: list[float], cd: list[float], lo: float, hi: float, aspect_ratio: float) -> dict[str, Any]:
    """Least squares CD = CD0_fit + k CL^2 over lo <= CL <= hi (derived); e = 1 / (pi AR k)."""
    pts = [(c, d) for c, d in zip(cl, cd) if lo <= c <= hi]
    if len(pts) < 3:
        return {}
    k, cd0 = np.polyfit(np.array([c**2 for c, _ in pts]), np.array([d for _, d in pts]), 1)
    return {"cd0_fit": float(cd0), "k_fit": float(k), "e_fit": 1.0 / (math.pi * aspect_ratio * float(k)),
            "n_points": len(pts), "cl_range": [lo, hi]}


def cl_max_sweep(method: str, plane: Plane, atm: asb.Atmosphere, speed: float, alphas: np.ndarray,
                 opts: dict[str, Any]) -> dict[str, Any]:
    """The largest CL over the sweep, controls at zero (untrimmed), and the alpha where it falls."""
    p = polar(method, plane, atm, speed, alphas, opts)
    i = int(np.argmax(p["CL"]))
    return {"cl_max": p["CL"][i], "alpha_deg": p["alpha_deg"][i], "at_sweep_end": i == len(alphas) - 1,
            "polar": p}


def timed(call: Callable[[], Any], repeats: int) -> dict[str, float]:
    """First-call and median repeat wall time of `call` (seconds)."""
    start = time.perf_counter()
    call()
    first = time.perf_counter() - start
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return {"first_s": first, "median_s": float(np.median(times)), "repeats": repeats}
