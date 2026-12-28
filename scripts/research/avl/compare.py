"""Compare the app's stability and control figures with AVL's, one design at a time: markdown tables and one figure.

    <venv>/bin/python compare.py <app_json> <avl_json> <tables_md> <figure_png>

Needs numpy and matplotlib only (the project's venv has both; nothing of the app is imported). Conventions: every
derivative is per radian (AVL's control derivatives, per degree, are converted) in body / stability axes with x
forward and z down; control signs follow the app's command convention (`stability.py`): aileron positive rolls right
wing down, elevator and each ruddervator trailing edge down, rudder trailing edge left. AVL's own control variables are
aileron = right trailing edge down (so the app's sign is minus AVL's), elevator and rv_pitch = trailing edges down,
rudder = trailing edge right (minus), rv_yaw = right panel down and left panel up.
"""

import json
import math
import sys
from pathlib import Path
from typing import Any, Final

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from linear_modes import Airframe, body_inertia, modes, to_stability  # noqa: E402

DEG: Final[float] = 180.0 / math.pi
G: Final[float] = 9.80665
MIXING_GAIN: Final[float] = 0.5  # param_generator.MIXING_GAIN
# param_generator constants, for the roll and pitch rate feed-forward and P the app would write from AVL's figures
AP_FULL_SCALE_DEG: Final[float] = 45.0
RATE_BANDWIDTH_RAD_S: Final[float] = 5.0
RATE_BANDWIDTH_TO_DAMPING: Final[float] = 1.5
FF_BOUNDS: Final[tuple[float, float]] = (0.15, 1.5)
P_FLOOR_TO_FF: Final[float] = 0.25
# MIL-F-8785C (5 Nov 1980), Class I. Table IV short-period damping (Cat A&C, Cat B), 3.2.1.2 phugoid, Table VI Dutch
# roll (Class I: Cat A zeta 0.19, zeta*wn 0.35, wn 1.0; Cat B 0.08, 0.15, 0.4; Cat C 0.08, 0.15, 1.0; Level 2: 0.02,
# 0.05, 0.4), Table VII roll-mode time constant (Cat A&C 1.0 / 1.4 s; Cat B 1.4 / 3.0 / 10 s), Table VIII spiral
# time to double (Cat A&C 12 / 8 / 4 s; Cat B 20 / 8 / 4 s).
SPIRAL_T2_CAT_B: Final[tuple[float, float, float]] = (20.0, 8.0, 4.0)
SPIRAL_T2_CAT_AC: Final[tuple[float, float, float]] = (12.0, 8.0, 4.0)


def pct(new: float, ref: float) -> str:
    return "n/a" if ref == 0 else f"{100.0 * (new - ref) / abs(ref):+.1f} %"


def f(x: float | None, digits: int = 4) -> str:
    return "n/a" if x is None else f"{x:.{digits}g}"


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows]) + "\n"


# ------------------------------------------------------------------------------------------------ static margin ---
def static_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    mac, xcg = d["wing"]["mac_m"], d["mass"]["x_cg_m"]
    v, app = d["vspaero"], d["app_static"]
    cm_vlm = v["cm_alpha_per_rad"] - app["fuselage_cm_alpha_per_rad"]
    x_np_vlm = d["vspaero_x_ref_m"] - cm_vlm / v["cl_alpha_per_rad"] * mac

    def sm(x: float) -> float:
        return (x - xcg) / mac

    conv = {f"{r['options']['mesh']['n_chord']}x{r['options']['mesh']['n_span_wing']}": r["st"]["Xnp"]
            for r in a["convergence"]}
    body = a["variants"]["with_body"]["cruise"]["st"]["Xnp"]
    return [["app (as built: VSPAERO lifting surfaces + Nelson pod term)", f(v["x_np_m"]), f(sm(v["x_np_m"]), 3), "-"],
            ["VSPAERO lifting surfaces alone (stored fixture, pod term removed)", f(x_np_vlm), f(sm(x_np_vlm), 3),
             pct(sm(x_np_vlm), sm(v["x_np_m"]))],
            ["AVL lifting surfaces, 12x48 (base)", f(conv["12x48"]), f(sm(conv["12x48"]), 3),
             pct(sm(conv["12x48"]), sm(v["x_np_m"]))],
            ["AVL lifting surfaces, 16x72 (finest)", f(conv["16x72"]), f(sm(conv["16x72"]), 3),
             pct(sm(conv["16x72"]), sm(v["x_np_m"]))],
            ["AVL with the pod as slender body, 12x48", f(body), f(sm(body), 3), pct(sm(body), sm(v["x_np_m"]))]]


def pod_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    base, body = a["trims"]["cruise"]["st"], a["variants"]["with_body"]["cruise"]["st"]
    app = d["app_static"]
    return [["Cm_alpha of the pod (per rad)", f(app["fuselage_cm_alpha_per_rad"]), f(body["Cma"] - base["Cma"]),
             pct(body["Cma"] - base["Cma"], app["fuselage_cm_alpha_per_rad"])],
            ["Cn_beta of the pod (per rad)", f(app["fuselage_cn_beta_per_rad"]), f(body["Cnb"] - base["Cnb"]),
             pct(body["Cnb"] - base["Cnb"], app["fuselage_cn_beta_per_rad"])],
            ["CL_alpha added by the pod (per rad)", "0 (not modelled)", f(body["CLa"] - base["CLa"]), "n/a"]]


# ---------------------------------------------------------------------------------------------- derivatives ---
BASIS: Final[dict[str, str]] = {
    "cl_alpha": "VSPAERO (fit -4..4 deg)", "cl_q": "formula 2 eta a_h V_h", "cm_alpha": "-CL_alpha x as-built SM",
    "cm_q": "formula -2 eta a_h V_h (l/c) x 1.1", "cy_beta": "formula -eta a_v S_v/S (fin only)",
    "cl_beta": "VSPAERO (no pod)", "cn_beta": "VSPAERO + Raymer pod term", "cl_p": "strip theory -(a/12)(1+3l)/(1+l)",
    "cn_r": "formula (fin volume) - CD0/4", "cl_r": "assumed CL/4", "cn_p": "assumed -CL/8",
    "cl_delta_a": "VSPAERO", "cn_delta_a": "assumed -0.2 CL Cl_da", "cm_delta_e": "VSPAERO",
    "cl_delta_e": "derived -Cm_de c / l_t", "cn_delta_r": "VSPAERO"}
AVL_KEY: Final[dict[str, str]] = {"cl_alpha": "CLa", "cl_q": "CLq", "cm_alpha": "Cma", "cm_q": "Cmq", "cy_beta": "CYb",
                                  "cl_beta": "Clb", "cn_beta": "Cnb", "cl_p": "Clp", "cn_r": "Cnr", "cl_r": "Clr",
                                  "cn_p": "Cnp"}


def avl_controls(st: dict[str, float], vtail: bool) -> dict[str, float]:
    """Control derivatives per rad in the app's sign convention."""
    out = {"cl_delta_a": -st["Cld01"] * DEG, "cn_delta_a": -st["Cnd01"] * DEG}
    if vtail:
        e = {k: st[f"{k}d02"] * DEG for k in ("CL", "Cl", "Cm", "Cn")}
        y = {k: st[f"{k}d03"] * DEG for k in ("CL", "Cl", "Cm", "Cn")}
        out |= {"cm_delta_e": e["Cm"], "cl_delta_e": e["CL"], "cn_delta_r": -y["Cn"], "cl_delta_r": -y["Cl"]}
        for side, sign in (("right", 1.0), ("left", -1.0)):
            out |= {f"{side}_{k}": 0.5 * (e[k] + sign * y[k]) for k in ("CL", "Cl", "Cm", "Cn")}
        return out
    return out | {"cm_delta_e": st["Cmd02"] * DEG, "cl_delta_e": st["CLd02"] * DEG, "cn_delta_r": -st["Cnd03"] * DEG,
                  "cl_delta_r": -st["Cld03"] * DEG}


def app_controls(d: dict[str, Any]) -> dict[str, float]:
    fm = d["flight_model"]["aero"]
    out = {k: fm[k] for k in ("cl_delta_a", "cn_delta_a", "cm_delta_e", "cl_delta_e", "cn_delta_r")}
    chans = {c["surface"]: c for c in d["flight_model"]["channels"]}
    if "ruddervator_left" in chans:
        left, right = chans["ruddervator_left"], chans["ruddervator_right"]
        out |= {"cl_delta_e": left["cl"] + right["cl"], "cn_delta_r": left["cn"] - right["cn"],
                "cl_delta_r": left["cl_roll"] - right["cl_roll"]}
        for side, c in (("right", right), ("left", left)):
            out |= {f"{side}_CL": c["cl"], f"{side}_Cl": c["cl_roll"], f"{side}_Cm": c["cm"], f"{side}_Cn": c["cn"]}
    else:
        out["cl_delta_r"] = 0.0
    return out


def derivative_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    fm = d["flight_model"]["aero"]
    st, body = a["trims"]["cruise"]["st"], a["variants"]["with_body"]["cruise"]["st"]
    rows = [[key, BASIS[key], f(fm[key]), f(st[avl]), pct(st[avl], fm[key]), f(body[avl]), pct(body[avl], fm[key])]
            for key, avl in AVL_KEY.items()]
    for name, avl in (("cy_p", "CYp"), ("cy_r", "CYr")):
        rows.append([name, "absent (0 in JSBSim)", "0", f(st[avl]), "n/a", f(body[avl]), "n/a"])
    vtail = "rv_pitch" in st
    av, avb, ap = avl_controls(st, vtail), avl_controls(body, vtail), app_controls(d)
    panel_keys = ("cm_delta_e", "cl_delta_e", "cn_delta_r", "cl_delta_r")
    for key in ("cm_delta_e", "cl_delta_e", "cl_delta_a", "cn_delta_a", "cn_delta_r", "cl_delta_r"):
        basis = "VSPAERO panels (L+R or L-R)" if vtail and key in panel_keys else BASIS.get(key, "absent (0)")
        rows.append([key, basis, f(ap[key]), f(av[key]), pct(av[key], ap[key]), f(avb[key]), pct(avb[key], ap[key])])
    if vtail:
        for side in ("right", "left"):
            for k in ("Cm", "Cn", "Cl", "CL"):
                key = f"{side}_{k}"
                rows.append([f"{side} panel {k} per rad", "VSPAERO panel case", f(ap[key]), f(av[key]),
                             pct(av[key], ap[key]), f(avb[key]), pct(avb[key], ap[key])])
    return rows


# ------------------------------------------------------------------------------------------------------ trim ---
def app_trim_deg(d: dict[str, Any], cl: float) -> float:
    """The flight model's own pitch-control deflection to trim at CL (linear in alpha and deflection)."""
    fm, ap = d["flight_model"]["aero"], app_controls(d)
    cla, cl_de, cma, cm_de = fm["cl_alpha"], ap["cl_delta_e"], fm["cm_alpha"], ap["cm_delta_e"]
    det = cla * cm_de - cl_de * cma
    return (cla * (-fm["cm0"]) - cma * (cl - fm["cl0"])) / det * DEG


def trim_rows(d: dict[str, Any], a: dict[str, Any]) -> tuple[list[list[str]], dict[str, Any]]:
    vtail = d["layout_name"] == "single_boom_vtail_pusher"
    key = "rv_pitch" if vtail else "elevator"
    limit = next(c["max_deflection_deg"] for c in d["flight_model"]["channels"] if c["surface"] != "aileron")
    pitch_limit = MIXING_GAIN * limit if vtail else limit
    rows, data = [], {}
    for name, r in a["trims"].items():
        c = r["case"]
        avl, body = r["st"][key], a["variants"]["with_body"].get(name, {}).get("st", {}).get(key)
        app = app_trim_deg(d, c["cl"])
        rows.append([name, f"{c['speed_ms']:.2f}", f"{c['cl']:.3f}", f"{r['st']['Alpha']:.2f}", f(app, 3), f(avl, 3),
                     f(body, 3), f"{pitch_limit:.0f}", f"{100 * abs(avl) / pitch_limit:.0f} %"])
        data[name] = {"cl": c["cl"], "app": app, "avl": avl, "body": body}
    no_inc = a["variants"]["no_tail_incidence"]
    data["no_incidence"] = {n: no_inc[n]["st"][key] for n in no_inc}
    data["pitch_limit"] = pitch_limit
    return rows, data


# ----------------------------------------------------------------------------------------------------- modes ---
def classify(ms: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    """(re, im) of roll, spiral, Dutch roll, short period and phugoid from tagged eigenvalues."""
    lat = [m for m in ms if m["axis"] == "lateral" and m["im"] >= 0]
    lon = [m for m in ms if m["axis"] == "longitudinal" and m["im"] >= 0]
    lat_real = sorted((m for m in lat if abs(m["im"]) < 1e-9), key=lambda m: m["re"])
    osc = [m for m in lat if m["im"] > 1e-9]
    lon_osc = sorted((m for m in lon if m["im"] > 1e-9), key=lambda m: math.hypot(m["re"], m["im"]))
    out = {"roll": lat_real[0], "spiral": lat_real[-1], "dutch_roll": osc[0], "phugoid": lon_osc[0],
           "short_period": lon_osc[-1]}
    return {k: (v["re"], v["im"]) for k, v in out.items()}


def describe(name: str, re: float, im: float) -> dict[str, float]:
    wn = math.hypot(re, im)
    out = {"re": re, "im": im, "wn": wn, "zeta": -re / wn if wn else 0.0,
           "t_half_or_double": math.log(2) / abs(re) if re else math.inf}
    if name == "roll":
        out["tau"] = -1.0 / re
    return out


def app_airframe(d: dict[str, Any], speed: float, cl: float) -> Airframe:
    fm, m, fmw = d["flight_model"]["aero"], d["mass"], d["flight_model"]
    dd = {"CLa": fm["cl_alpha"], "CLq": fm["cl_q"], "CD0": fm["cd0"], "CYb": fm["cy_beta"], "Clb": fm["cl_beta"],
          "Clp": fm["cl_p"], "Clr": fm["cl_r"], "Cma": fm["cm_alpha"], "Cmq": fm["cm_q"], "Cnb": fm["cn_beta"],
          "Cnp": fm["cn_p"], "Cnr": fm["cn_r"]}
    alpha0 = (cl - fm["cl0"]) / fm["cl_alpha"]
    return Airframe(m["mass_kg"], body_inertia(m["ixx"], m["iyy"], m["izz"], m["ixz"]), d["speeds"]["rho"],
                    fmw["wing_area_m2"], fmw["wingspan_m"], fmw["mean_chord_m"], G, speed, alpha0, dd,
                    k_induced=fm["k_induced"])


def avl_airframe(d: dict[str, Any], r: dict[str, Any]) -> Airframe:
    """AVL's derivatives (stability axes) with AVL's apparent mass, in level powered flight (gamma 0)."""
    st, m, w, ap = r["st"], d["mass"], d["wing"], r["apparent"]
    inertia = to_stability(body_inertia(m["ixx"] + ap["ixx"], m["iyy"] + ap["iyy"], m["izz"] + ap["izz"],
                                        m["ixz"] + ap["ixz"]), math.radians(st["Alpha"]))
    keys = ("CLa", "CLq", "CDa", "CYb", "CYp", "CYr", "Clb", "Clp", "Clr", "Cma", "Cmq", "Cnb", "Cnp", "Cnr")
    dd = {k: st[k] for k in keys} | {"CDtrim": st["CDtot"]}
    return Airframe(m["mass_kg"], inertia, d["speeds"]["rho"], w["area_m2"], 2 * w["semi_span_m"], w["mac_m"], G,
                    r["case"]["speed_ms"], 0.0, dd, added_mass=(ap["mxx"], ap["myy"], ap["mzz"]))


def mode_sets(d: dict[str, Any], a: dict[str, Any], case: str) -> dict[str, dict[str, dict[str, float]]]:
    r = a["trims"][case]
    sets = {"AVL MODE (body level, glide)": classify(r["modes"]),
            "AVL derivatives, level flight": classify(modes(avl_airframe(d, r))),
            "AVL + pod body, level flight": classify(modes(avl_airframe(d, a["variants"]["with_body"][case]))),
            "app JSBSim plant": classify(modes(app_airframe(d, r["case"]["speed_ms"], r["case"]["cl"])))}
    return {s: {k: describe(k, *v) for k, v in ms.items()} for s, ms in sets.items()}


def spiral_level(t2: float, re: float, limits: tuple[float, float, float]) -> str:
    if re <= 0:
        return "1 (convergent)"
    for level, need in zip((1, 2, 3), limits):
        if t2 >= need:
            return str(level)
    return "worse than 3"


def mode_rows(sets: dict[str, dict[str, dict[str, float]]]) -> list[list[str]]:
    rows = []
    for source, ms in sets.items():
        sp, ph, dr, ro, spi = (ms[k] for k in ("short_period", "phugoid", "dutch_roll", "roll", "spiral"))
        t = spi["t_half_or_double"]
        rows.append([source, f"{sp['wn']:.2f} / {sp['zeta']:.2f}", f"{ph['wn']:.3f} / {ph['zeta']:.3f}",
                     f"{dr['wn']:.2f} / {dr['zeta']:.3f} / {dr['zeta'] * dr['wn']:.2f}", f"{ro['tau']:.3f}",
                     f"{spi['re']:+.4f}: {'T2' if spi['re'] > 0 else 'T1/2'} {t:.1f} s",
                     f"B {spiral_level(t, spi['re'], SPIRAL_T2_CAT_B)}, A/C {spiral_level(t, spi['re'], SPIRAL_T2_CAT_AC)}"])
    return rows


# ------------------------------------------------------------------------------------- gains, strips, misc ---
def gain_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    """Roll FF and P as param_generator computes them, with the app's Cl_p, Cl_da and with AVL's."""
    fm, fmw = d["flight_model"]["aero"], d["flight_model"]
    v, rho, s, b, ixx = fmw["v_cruise_ms"], fmw["rho_kgm3"], fmw["wing_area_m2"], fmw["wingspan_m"], d["mass"]["ixx"]
    qs = 0.5 * rho * v**2 * s
    to_ap = AP_FULL_SCALE_DEG / next(c["max_deflection_deg"] for c in fmw["channels"] if c["surface"] == "aileron")

    def gains(clp: float, clda: float) -> tuple[float, float, float, float]:
        l_da, l_p = qs * b * clda / ixx, qs * b**2 * clp / (2 * v * ixx)
        ff = min(max(-l_p / l_da * to_ap, FF_BOUNDS[0]), FF_BOUNDS[1])
        bw = max(RATE_BANDWIDTH_RAD_S, RATE_BANDWIDTH_TO_DAMPING * abs(l_p))
        return l_p, l_da, ff, max((bw + l_p) / l_da * to_ap, P_FLOOR_TO_FF * ff)

    st = a["trims"]["cruise"]["st"]
    app, avl = gains(fm["cl_p"], fm["cl_delta_a"]), gains(st["Clp"], -st["Cld01"] * DEG)
    names = ("L_p roll damping (1/s)", "L_da roll power (1/s^2 per rad)", "RLL_RATE_FF", "RLL_RATE_P")
    return [[n, f(x), f(y), pct(y, x)] for n, x, y in zip(names, app, avl)] + [
        ["RLL_RATE_FF the app writes (check)", f(d["ardupilot"]["RLL_RATE_FF"]), "", ""]]


def strip_rows(a: dict[str, Any]) -> list[list[str]]:
    rows = []
    for case in ("cruise", "near_stall", "stall"):
        for surf, strips in a["trims"][case]["strips"].items():
            if "YDUP" in surf or not strips:
                continue
            peak = max(strips, key=lambda s: abs(s["cl"]))
            rows.append([case, surf, f"{peak['cl']:.3f}", f"y {peak['y']:.3f} z {peak['z']:.3f}"])
    return rows


def convergence_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    mac, xcg = d["wing"]["mac_m"], d["mass"]["x_cg_m"]
    key = "rv_pitch" if "rv_pitch" in a["trims"]["cruise"]["st"] else "elevator"
    rows = []
    for r in a["convergence"]:
        st, mesh, cm = r["st"], r["options"]["mesh"], classify(r["modes"])
        rows.append([f"{mesh['n_chord']} x {mesh['n_span_wing']}", f"{st['CLa']:.4f}", f"{st['Xnp']:.4f}",
                     f"{(st['Xnp'] - xcg) / mac:.4f}", f"{st['Cmq']:.3f}", f"{st['Clp']:.4f}", f"{st['Cnb']:.4f}",
                     f"{st[key]:+.3f}", f"{cm['spiral'][0]:+.4f}", f"{r['seconds']:.2f}"])
    return rows


def sensitivity_rows(d: dict[str, Any], a: dict[str, Any]) -> list[list[str]]:
    mac, xcg = d["wing"]["mac_m"], d["mass"]["x_cg_m"]
    key = "rv_pitch" if "rv_pitch" in a["trims"]["cruise"]["st"] else "elevator"
    runs = [("base", {"cruise": a["trims"]["cruise"], "near_stall": a["trims"]["near_stall"]}), *a["variants"].items()]
    rows = []
    for name, cases in runs:
        for case, r in cases.items():
            st, cm = r["st"], classify(r["modes"])
            rows.append([name, case, f"{(st['Xnp'] - xcg) / mac:.3f}", f"{st['Clb']:.4f}", f"{st['Cnb']:.4f}",
                         f"{st[key]:+.2f}", f"{cm['spiral'][0]:+.4f}",
                         f"{cm['dutch_roll'][0]:+.3f} {cm['dutch_roll'][1]:.3f}"])
    return rows


# ----------------------------------------------------------------------------------------------------- figure ---
def figure(d: dict[str, Any], sets: dict[str, dict[str, Any]], trims: dict[str, Any], path: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    markers = {"AVL derivatives, level flight": ("o", "C0"), "AVL + pod body, level flight": ("s", "C2"),
               "app JSBSim plant": ("x", "C3"), "AVL MODE (body level, glide)": ("+", "C7")}
    for source, ms in sets["cruise"].items():
        mk, col = markers[source]
        for name, m in ms.items():
            if name == "roll":
                continue
            ax1.scatter(m["re"], m["im"], marker=mk, color=col, label=source if name == "short_period" else None)
            if source == "AVL derivatives, level flight":
                ax1.annotate(name.replace("_", " "), (m["re"], m["im"]), fontsize=7, alpha=0.7,
                             xytext=(4, 4), textcoords="offset points")
    ax1.axvline(0, color="k", lw=0.8)
    for zeta in (0.08, 0.19, 0.35):
        th = math.acos(zeta)
        ax1.plot([0, -12 * math.cos(th)], [0, 12 * math.sin(th)], ls=":", color="grey", lw=0.8)
        ax1.annotate(f"zeta {zeta}", (-9.5 * math.cos(th), 9.5 * math.sin(th)), fontsize=7, color="grey")
    ax1.set_xlim(-9, 0.4)
    ax1.set_ylim(-0.3, 10)
    ax1.set_xlabel("real part (1/s)")
    ax1.set_ylabel("imaginary part (rad/s)")
    ax1.set_title(f"{d['case']}: modes at cruise (roll mode off scale)")
    ax1.legend(fontsize=7, loc="upper left")
    cases = ("cruise", "near_stall", "stall")
    cl = [trims[c]["cl"] for c in cases]
    ax2.plot(cl, [trims[c]["avl"] for c in cases], "o-", label="AVL, app's tail incidence")
    ax2.plot(cl[:2], [trims["no_incidence"][c] for c in cases[:2]], "s--", label="AVL, no tail incidence")
    ax2.plot(cl, [trims[c]["app"] for c in cases], "x-", label="app flight model (JSBSim)")
    body = [(trims[c]["cl"], trims[c]["body"]) for c in cases if trims[c]["body"] is not None]
    ax2.plot(*zip(*body), "d:", label="AVL with pod body")
    lim = trims["pitch_limit"]
    for y in (-lim, lim):
        ax2.axhline(y, color="r", lw=0.8)
    ax2.annotate(f"pitch authority +-{lim:.0f} deg", (cl[0], -lim + 0.5), color="r", fontsize=8)
    ax2.set_xlabel("trim CL")
    ax2.set_ylabel("pitch control to trim (deg, + trailing edge down)")
    ax2.set_title("pitch trim")
    ax2.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        raise SystemExit("usage: compare.py <app_json> <avl_json> <tables_md> <figure_png>")
    d, a = (json.loads(Path(p).read_text()) for p in argv[:2])
    trows, trims = trim_rows(d, a)
    sets = {c: mode_sets(d, a, c) for c in ("cruise", "near_stall")}
    md = [f"## {d['case']}\n", "### Neutral point and static margin (x aft of nose, m; SM of MAC)\n",
          table(["source", "x_np", "SM", "diff vs app"], static_rows(d, a)),
          "### Pod terms: app handbook vs AVL slender body (with minus without)\n",
          table(["term", "app", "AVL body", "diff"], pod_rows(d, a)),
          "### Derivatives at cruise: JSBSim export vs AVL\n",
          table(["derivative", "app basis", "JSBSim", "AVL", "diff", "AVL+pod", "diff"], derivative_rows(d, a)),
          "### Pitch trim (deg, + trailing edge down)\n",
          table(["case", "V m/s", "CL", "alpha AVL", "app model", "AVL", "AVL+pod", "authority", "AVL used"], trows),
          "### Modes (wn rad/s / zeta; Dutch roll also zeta*wn; roll tau s)\n"]
    for case, ms in sets.items():
        md += [f"{case}\n", table(["source", "short period", "phugoid", "Dutch roll", "roll tau", "spiral",
                                   "spiral level"], mode_rows(ms))]
    md += ["### Roll-rate gains (param_generator formulas)\n", table(["", "app", "with AVL", "diff"], gain_rows(d, a)),
           "### Peak local cl per surface (AVL strips)\n", table(["case", "surface", "peak cl", "at"], strip_rows(a)),
           "### Lattice convergence (cruise)\n",
           table(["mesh", "CLa", "Xnp", "SM", "Cmq", "Clp", "Cnb", "pitch trim", "spiral re", "s"],
                 convergence_rows(d, a)),
           "### Sensitivities (12x48)\n",
           table(["variant", "case", "SM", "Clb", "Cnb", "pitch trim", "spiral re (MODE)", "Dutch roll (MODE)"],
                 sensitivity_rows(d, a))]
    Path(argv[2]).write_text("\n".join(md))
    Path(argv[2]).with_suffix(".json").write_text(json.dumps({"modes": sets, "trims": trims}, indent=1))
    figure(d, sets, trims, Path(argv[3]))
    print(f"[Tool] compare: wrote {argv[2]} and {argv[3]}")


if __name__ == "__main__":
    main(sys.argv[1:])
