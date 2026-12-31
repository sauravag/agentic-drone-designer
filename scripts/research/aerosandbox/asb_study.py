"""Run AeroSandbox's whole-aircraft methods on the dumped designs and save every figure (research only).

    <python with aerosandbox> scripts/research/aerosandbox/asb_study.py <results_dir> <record.json> [...]

`<record.json>` is an `app_probe.py` dump. A pipeline dump is run twice: on the balanced layout at the as-built CG
(the post-CAD comparison) and on the in-loop layout at sizing's default wing station and sizing's CG (what an in-loop
call would see); a local dump only on the in-loop layout. Runs in the Docker image and a scratch venv (AeroSandbox
4.6.1 / NeuralFoil 0.4.9, the primary results) and in the project's venv (4.2.10 / 0.3.3, the version check); the
environment is recorded with each result.
"""

import json
import os
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import aerosandbox as asb
import numpy as np

import asb_model as m
import asb_run as r

POLAR_ALPHAS: np.ndarray = np.arange(-4.0, 14.01, 1.0)
STALL_ALPHAS: np.ndarray = np.arange(0.0, 22.01, 0.5)
VLM_RESOLUTIONS: tuple[tuple[int, int], ...] = ((4, 4), (8, 8), (12, 12), (16, 20))  # (chordwise, spanwise/section)
VLM_STUDY_RESOLUTION: tuple[int, int] = (12, 12)
TIMING_REPEATS: int = 5
NEAR_STALL_FACTOR: float = 1.1
SMOOTH_ALPHA_SPAN_DEG: float = 0.5
SMOOTH_STEPS: int = 101
SMOOTH_SPEED_SPAN: float = 0.02


def _environment() -> dict[str, str]:
    return {"python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
            **{n: version(n) for n in ("aerosandbox", "neuralfoil", "numpy", "casadi")},
            "load_average": " ".join(f"{x:.2f}" for x in os.getloadavg())}


def setups(record: dict[str, Any]) -> list[dict[str, Any]]:
    s = record["sizing"]
    out = [{"name": "in_loop_default_station", "layout": record["layout_default_station"],
            "xyz_ref": [record["handbook_default_station"]["sizing_cg_x_m"], 0.0, 0.0],
            "nose_down": record["handbook_default_station"]["tail_nose_down_deg"] or 0.0}]
    if "balanced_layout" in record:
        cg = record["balanced_mass"]["cg_m"]
        out.insert(0, {"name": "balanced", "layout": record["balanced_layout"], "xyz_ref": [cg[0], 0.0, cg[2]],
                       "nose_down": record["handbook_balanced"]["tail_nose_down_deg"] or 0.0})
    for setup in out:
        setup["plane"] = m.airplane(setup["layout"], s["airfoil"], s["wing_area_m2"], setup["xyz_ref"],
                                    setup["nose_down"])
        setup["pitch"] = ("rv_pitch" if any(t["control"] == "ruddervator" for t in setup["layout"]["tail_surfaces"])
                          else "elevator")
    return out


def flight_points(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Cruise and loiter at the service ceiling (sizing's CLs); 1.1 V_S at sea level at CL_max / 1.21."""
    s, req = record["sizing"], record["requirements"]
    ceiling = asb.Atmosphere(altitude=req["service_ceiling_m"], temperature_deviation=req["isa_temperature_offset_c"])
    sea = asb.Atmosphere(altitude=0.0)
    return {"cruise": {"atm": ceiling, "speed": s["v_cruise_ms"], "cl": s["cl_cruise"]},
            "loiter": {"atm": ceiling, "speed": s["v_loiter_ms"], "cl": s["cl_loiter"]},
            "near_stall": {"atm": sea, "speed": NEAR_STALL_FACTOR * s["v_stall_ms"],
                           "cl": s["cl_max"] / NEAR_STALL_FACTOR**2}}


def base_opts(record: dict[str, Any]) -> dict[str, Any]:
    laminar = record["aero"]["laminar_fraction"]
    return {} if laminar is None else {"xtr_upper": laminar, "xtr_lower": laminar}


def methods() -> list[str]:
    return ["AB", "AB_nofus", "VLM", "LL"] + (["VLMp"] if m._new_api() else [])


def vlm_opts(base: dict[str, Any], res: tuple[int, int]) -> dict[str, Any]:
    return {**base, "chord_res": res[0], "span_res": res[1]}


def convergence(plane: asb.Airplane, pt: dict[str, Any], base: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for res in VLM_RESOLUTIONS:
        opts = vlm_opts(base, res)
        alpha = r.alpha_for_cl("VLM", plane, pt["atm"], pt["speed"], pt["cl"], opts)
        cost = r.timed(lambda: r.run("VLM", plane, m.op_point(pt["atm"], pt["speed"], alpha), opts), 1)
        out = r.analysis("VLM", plane, m.op_point(pt["atm"], pt["speed"], alpha), opts).run_with_stability_derivatives()
        rows.append({"resolution": list(res), "alpha_deg": alpha, "CD": r.scalar(out["CD"]), "seconds": cost,
                     **r._floats(out, r.DERIVATIVE_KEYS)})
    return rows


def smoothness(plane: asb.Airplane, pt: dict[str, Any], alpha: float, opts: dict[str, Any]) -> dict[str, Any]:
    """AeroBuildup's CD over a fine alpha sweep and a fine speed (Reynolds) sweep: the largest second difference
    against the typical one (a jump would stand out as a ratio far above the rest)."""
    out: dict[str, Any] = {}
    sweeps = (("alpha", alpha + np.linspace(-SMOOTH_ALPHA_SPAN_DEG, SMOOTH_ALPHA_SPAN_DEG, SMOOTH_STEPS)),
              ("speed", pt["speed"] * (1 + np.linspace(-SMOOTH_SPEED_SPAN, SMOOTH_SPEED_SPAN, SMOOTH_STEPS))))
    for name, values in sweeps:
        cds = np.array([float(r.run("AB", plane, m.op_point(pt["atm"], v if name == "speed" else pt["speed"],
                                                             v if name == "alpha" else alpha), opts)["CD"])
                        for v in values])
        d1, d2 = np.diff(cds), np.diff(cds, 2)
        out[name] = {"cd_min": float(cds.min()), "cd_max": float(cds.max()), "max_abs_d1": float(np.abs(d1).max()),
                     "median_abs_d1": float(np.median(np.abs(d1))), "max_abs_d2": float(np.abs(d2).max()),
                     "median_abs_d2": float(np.median(np.abs(d2)))}
    return out


def timing(plane: asb.Airplane, pt: dict[str, Any], alpha: float, base: dict[str, Any]) -> dict[str, Any]:
    op = m.op_point(pt["atm"], pt["speed"], alpha)
    out: dict[str, Any] = {}
    for meth in ("AB", "VLM", "LL"):
        opts = vlm_opts(base, VLM_STUDY_RESOLUTION) if meth == "VLM" else base
        out[f"{meth}_run"] = r.timed(lambda: r.analysis(meth, plane, op, opts).run(), TIMING_REPEATS)
        out[f"{meth}_derivatives"] = r.timed(
            lambda: r.analysis(meth, plane, op, opts).run_with_stability_derivatives(), TIMING_REPEATS)
    return out


def study_setup(record: dict[str, Any], setup: dict[str, Any]) -> dict[str, Any]:
    plane, pitch, base = setup["plane"], setup["pitch"], base_opts(record)
    points = flight_points(record)
    res: dict[str, Any] = {"xyz_ref": setup["xyz_ref"], "nose_down_deg": setup["nose_down"], "pitch": pitch,
                           "mac_m": setup["layout"]["wing"]["mac_m"], "x_ac_wing_m": setup["layout"]["wing"]["x_ac_m"],
                           "points": {}}
    res["timing"] = timing(plane, points["cruise"], 2.0, base)  # first: the first call is the cold one
    for name, pt in points.items():
        res["points"][name] = {}
        for meth in methods():
            opts = vlm_opts(base, VLM_STUDY_RESOLUTION) if meth.startswith("VLM") else base
            res["points"][name][meth] = r.point(meth, plane, pt["atm"], pt["speed"], pt["cl"], pitch, opts)
        print(f"[Tool] asb_study: {record['case']} {setup['name']} {name} done", flush=True)
    cruise = points["cruise"]
    res["polars"] = {meth: r.polar(meth, plane, cruise["atm"], cruise["speed"], POLAR_ALPHAS,
                                   vlm_opts(base, VLM_STUDY_RESOLUTION) if meth.startswith("VLM") else base)
                     for meth in methods()}
    stall = {**points["near_stall"], "speed": record["sizing"]["v_stall_ms"]}
    wing_only = plane.deepcopy()
    wing_only.wings, wing_only.fuselages = wing_only.wings[:1], []
    res["cl_max"] = {f"{meth}_{label}": r.cl_max_sweep(meth, p, stall["atm"], stall["speed"], STALL_ALPHAS, base)
                     for meth in ("AB", "LL") for label, p in (("aircraft", plane), ("wing_only", wing_only))}
    res["vlm_convergence"] = convergence(plane, cruise, base)
    alpha_c = res["points"]["cruise"]["AB"]["untrimmed"]["alpha_deg"]
    res["smoothness"] = smoothness(plane, cruise, alpha_c, base)
    if m._new_api():
        big = {**base, "model_size": "large"}
        res["ab_large_model_cruise"] = r.point("AB", plane, cruise["atm"], cruise["speed"], cruise["cl"], pitch, big)
    return res


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        raise SystemExit("usage: asb_study.py <results_dir> <record.json> [...]")
    out_dir = Path(argv[0])
    out_dir.mkdir(parents=True, exist_ok=True)
    env = _environment()
    tag = f"{env['system'].lower()}-{env['aerosandbox']}"
    for path in argv[1:]:
        record = json.loads(Path(path).read_text())
        result = {"case": record["case"], "record": Path(path).name, "environment": env,
                  "setups": {s["name"]: study_setup(record, s) for s in setups(record)}}
        target = out_dir / f"{record['case']}_{tag}.json"
        target.write_text(json.dumps(result, indent=1) + "\n")
        print(f"[Tool] asb_study: wrote {target}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
