"""Tables, ratios and figures of the AeroSandbox in-loop check (research only; numpy and matplotlib only).

    <python> scripts/research/aerosandbox/compare.py <scratch_dir> <images_dir>

Reads `<scratch>/docker/<case>_pipeline.json` (the app, VSPAERO and AVL, from the Docker image) and the AeroSandbox
results `<scratch>/results/<case>_linux-4.6.1.json` (primary: the image's AeroSandbox 4.6.1 / NeuralFoil 0.4.9).
Writes `<scratch>/tables.md`, `<scratch>/ratios.json` (the polar ratios `mass_effect.py` applies) and one drag-polar
figure per design. Derived figures: static margin = (x_np - x_cg) / MAC; e from a least-squares fit
CD = CD0_fit + k CL^2 over the mission's lift coefficients; AVL's neutral point with the app's Nelson pod term added.
"""

import json
import math
import sys
from pathlib import Path
from typing import Any, Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

CASES: tuple[str, ...] = ("g1", "g1_epp_hand", "g2")
MISC_DRAG_FACTOR: float = 1.15  # src/tools/sizing/aero_model.py
FIT_BELOW_CRUISE: float = 0.15
FIT_ABOVE_LOITER: float = 0.10


def load(path: Path) -> Optional[dict[str, Any]]:
    return json.loads(path.read_text()) if path.exists() else None


def fit(polar: dict[str, list[float]], lo: float, hi: float, ar: float) -> dict[str, float]:
    pts = [(c, d) for c, d in zip(polar["CL"], polar["CD"]) if lo <= c <= hi]
    k, cd0 = np.polyfit([c**2 for c, _ in pts], [d for _, d in pts], 1)
    return {"cd0": float(cd0), "k": float(k), "e": 1.0 / (math.pi * ar * float(k)), "n": len(pts)}


def pct(value: Optional[float], ref: Optional[float]) -> str:
    if value is None or ref is None or ref == 0:
        return ""
    return f"{100.0 * (value / ref - 1.0):+.0f} %"


def fmt(value: Optional[float], digits: int = 4) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "-"
    return f"{value:.{digits}g}"


def avl_point(rec: dict[str, Any], name: str) -> Optional[dict[str, Any]]:
    avl = rec["cad"].get("avl")
    return None if avl is None else next((p for p in avl["points"] if p["name"] == name), None)


def references(rec: dict[str, Any]) -> dict[str, Any]:
    """Sizing's, VSPAERO's and AVL's figures for the design (read from the app's records; SM and NP derived)."""
    s, a, v, cad = rec["sizing"], rec["aero"], rec["vspaero"], rec["cad"]
    lay = rec["balanced_layout"]["wing"]
    mac, x_cg, ar = lay["mac_m"], rec["balanced_mass"]["cg_m"][0], s["aspect_ratio"]
    k_v = v["induced_drag_factor"]
    hb = rec["handbook_default_station"]
    out: dict[str, Any] = {
        "sizing": {"cd0": s["cd0"], "k": a["k"], "e": s["oswald_e"], "cl_max": s["cl_max"],
                   "cla": a["helmbold_cl_alpha"], "x_np": hb["sizing_cg_x_m"] + hb["band"]["target"] * s["mean_chord_m"]},
        "vspaero": {"cd0": v["cd0"], "k": k_v, "e": 1.0 / (math.pi * ar * k_v), "cla": v["cl_alpha_per_rad"],
                    "cma": v["cm_alpha_per_rad"], "x_np": v["x_np_m"], "sm": cad["static_margin"],
                    "clb": v["cl_beta_per_rad"], "cnb": v["cn_beta_per_rad"]}}
    p = avl_point(rec, "cruise")
    if p is not None:
        pod = rec["cad"]["avl"]["pod_cm_alpha_per_rad"]
        x_np_pod = x_cg - (p["cm_alpha"] + pod) / p["cl_alpha"] * mac
        out["avl"] = {"cla": p["cl_alpha"], "x_np_surfaces": p["x_np_m"], "x_np": x_np_pod,
                      "sm": (x_np_pod - x_cg) / mac, "sm_surfaces": (p["x_np_m"] - x_cg) / mac,
                      **{key: p[key] for key in ("cl_beta", "cn_beta", "cy_beta", "cl_p", "cn_p", "cl_r", "cn_r",
                                                 "cm_q", "cl_q", "cy_p", "cy_r")},
                      "pitch_trim_deg": p["pitch_trim_deg"], "pitch_trim_with_pod_deg": p["pitch_trim_with_pod_deg"]}
    out.update(mac=mac, x_cg=x_cg, ar=ar, x_ac=lay["x_ac_m"])
    return out


def asb_figures(res: dict[str, Any], rec: dict[str, Any], ref: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per method at cruise: the polar fit, trimmed CD and derivatives, CL_max, NP and SM (from AeroSandbox)."""
    s = rec["sizing"]
    lo, hi = s["cl_cruise"] - FIT_BELOW_CRUISE, s["cl_loiter"] + FIT_ABOVE_LOITER
    bal = res["setups"]["balanced"]
    out: dict[str, dict[str, Any]] = {}
    for meth in ("AB", "AB_nofus", "VLM", "VLMp", "LL"):
        pt = bal["points"]["cruise"][meth]
        t = pt.get("trimmed", {})
        x_np = t.get("x_np")
        out[meth] = {**fit(bal["polars"][meth], lo, hi, ref["ar"]), "cd_untrimmed": pt["untrimmed"]["CD"],
                     "cd_trimmed": t.get("CD"), "pitch_trim_deg": (pt["trim"] or {}).get("pitch_deg"), "x_np": x_np,
                     "sm": None if x_np is None else (x_np - ref["x_cg"]) / ref["mac"],
                     **{k: t.get(k) for k in ("CLa", "Cma", "Clb", "Cnb", "CYb", "Clp", "Cnp", "Clr", "Cnr", "Cmq",
                                              "CLq", "CYp", "CYr")}}
    for meth in ("AB", "LL"):
        out[meth]["cl_max"] = bal["cl_max"][f"{meth}_aircraft"]["cl_max"]
        out[meth]["cl_max_wing"] = bal["cl_max"][f"{meth}_wing_only"]["cl_max"]
    return out


def ratios(rec: dict[str, Any], ab: dict[str, Any]) -> dict[str, float]:
    """AeroBuildup's polar in sizing's terms (derived): its fitted zero-lift part replaces sizing's wing, tail, pod
    friction and boom terms; sizing's blunt-nose, stopped-rotor, camera and gear terms and the misc factor stay, as
    AeroBuildup models none of them. r_k: AeroBuildup's fitted k over sizing's."""
    t, s = rec["drag_terms"], rec["sizing"]
    kept_in_factor = t["pod_blunt_nose"] + t["stopped_rotors"]
    cd0_equiv = MISC_DRAG_FACTOR * (ab["cd0"] + kept_in_factor) + t["camera"] + t["gear"]
    return {"r_cd0": cd0_equiv / s["cd0"], "r_k": ab["k"] / rec["aero"]["k"], "cd0_equiv": cd0_equiv,
            "ab_cd0_fit": ab["cd0"], "ab_k_fit": ab["k"]}


def design_table(case: str, rec: dict[str, Any], ref: dict[str, Any], asb: dict[str, dict[str, Any]]) -> list[str]:
    s = rec["sizing"]
    cl = s["cl_cruise"]
    sz, vs, av = ref["sizing"], ref["vspaero"], ref.get("avl", {})
    ab, vl, ll = asb["AB"], asb["VLM"], asb["LL"]
    cd_s, cd_v = sz["cd0"] + sz["k"] * cl**2, vs["cd0"] + vs["k"] * cl**2
    t = rec["drag_terms"]
    modelled = sum(v for k, v in t.items() if k in ("wing_profile", "tail_profile", "pod_friction")
                   or k.startswith("boom_"))
    equiv = ratios(rec, ab)["cd0_equiv"]
    vs_surf = vs["x_np"] + rec["handbook_balanced"]["pod_cm_alpha_per_rad"] / vs["cla"] * ref["mac"]
    abn = asb["AB_nofus"]
    rows: list[tuple[Any, ...]] = [
        ("CD0, all terms (AeroSandbox: fit, no gear, misc, camera, rotors)", sz["cd0"], ab["cd0"], vl["cd0"],
         ll["cd0"], vs["cd0"], None),
        ("CD0 of the parts AeroBuildup models (wing, tails, pod skin, booms)", modelled, ab["cd0"], None, ll["cd0"],
         None, None),
        ("CD0, AeroBuildup + sizing's other terms (derived)", sz["cd0"], equiv, None, None, vs["cd0"], None),
        ("CD at cruise CL, untrimmed", cd_s, ab["cd_untrimmed"], vl["cd_untrimmed"], ll["cd_untrimmed"], cd_v, None),
        ("CD at cruise CL, trimmed", None, ab["cd_trimmed"], vl["cd_trimmed"], ll["cd_trimmed"], None, None),
        ("CD at cruise CL, AeroBuildup + sizing's other terms (derived)", cd_s, equiv + ab["k"] * cl**2, None, None,
         cd_v, None),
        ("L/D at cruise CL, AeroBuildup + sizing's other terms (derived)", cl / cd_s, cl / (equiv + ab["k"] * cl**2),
         None, None, cl / cd_v, None),
        ("L/D at cruise CL, method alone", cl / cd_s, cl / ab["cd_untrimmed"], None, cl / ll["cd_untrimmed"],
         cl / cd_v, None),
        ("Oswald e (k fit)", sz["e"], ab["e"], vl["e"], ll["e"], vs["e"], None),
        ("CL_alpha /rad", sz["cla"], ab["CLa"], vl["CLa"], ll["CLa"], vs["cla"], av.get("cla")),
        ("CL_max (aircraft, untrimmed)", sz["cl_max"], ab["cl_max"], None, ll["cl_max"], None, None),
        ("CL_max (wing alone)", sz["cl_max"], ab["cl_max_wing"], None, ll["cl_max_wing"], None, None),
        ("x_np m (pod incl.; AVL + Nelson)", sz["x_np"], ab["x_np"], vl["x_np"], ll["x_np"], vs["x_np"],
         av.get("x_np")),
        ("static margin at CAD CG", None, ab["sm"], vl["sm"], ll["sm"], vs["sm"], av.get("sm")),
        ("x_np m, lifting surfaces only (AB without bodies)", None, abn["x_np"], vl["x_np"], None, vs_surf,
         av.get("x_np_surfaces")),
        ("static margin, surfaces only (AB without bodies)", None, abn["sm"], vl["sm"], None,
         (vs_surf - ref["x_cg"]) / ref["mac"], av.get("sm_surfaces")),
        ("pitch trim deg", 0.0, ab["pitch_trim_deg"], vl["pitch_trim_deg"], ll["pitch_trim_deg"], None,
         av.get("pitch_trim_with_pod_deg")),
        ("Cl_beta", None, ab["Clb"], vl["Clb"], ll["Clb"], vs["clb"], av.get("cl_beta")),
        ("Cn_beta", None, ab["Cnb"], vl["Cnb"], ll["Cnb"], vs["cnb"], av.get("cn_beta")),
        ("CY_beta", None, ab["CYb"], vl["CYb"], ll["CYb"], None, av.get("cy_beta")),
        ("Cl_p", None, ab["Clp"], vl["Clp"], ll["Clp"], None, av.get("cl_p")),
        ("Cn_p", None, ab["Cnp"], vl["Cnp"], ll["Cnp"], None, av.get("cn_p")),
        ("Cl_r", None, ab["Clr"], vl["Clr"], ll["Clr"], None, av.get("cl_r")),
        ("Cn_r", None, ab["Cnr"], vl["Cnr"], ll["Cnr"], None, av.get("cn_r")),
        ("Cm_q", None, ab["Cmq"], vl["Cmq"], ll["Cmq"], None, av.get("cm_q")),
        ("CY_r", None, ab["CYr"], vl["CYr"], ll["CYr"], None, av.get("cy_r")),
    ]
    head = (f"### {case} at cruise (CL {cl:.3f}, {s['v_cruise_ms']:.1f} m/s at "
            f"{rec['requirements']['service_ceiling_m']:.0f} m)")
    lines = [head, "", "| quantity | sizing | AeroBuildup | VLM | LiftingLine | VSPAERO | AVL | AB vs sizing | "
             "AB vs VLM | AB vs ref | VLM vs ref |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, sizing_v, ab_v, vlm_v, ll_v, vsp_v, avl_v in rows:
        ref_v = avl_v if avl_v is not None else vsp_v
        lines.append(f"| {name} | {fmt(sizing_v)} | {fmt(ab_v)} | {fmt(vlm_v)} | {fmt(ll_v)} | {fmt(vsp_v)} | "
                     f"{fmt(avl_v)} | {pct(ab_v, sizing_v)} | {pct(ab_v, vlm_v)} | {pct(ab_v, ref_v)} | "
                     f"{pct(vlm_v, ref_v)} |")
    return lines + [""]


def drag_split_table(case: str, rec: dict[str, Any], res: dict[str, Any]) -> list[str]:
    t = rec["drag_terms"]
    split = res["setups"]["balanced"]["points"]["cruise"]["AB"]["untrimmed"]["split"]
    lay = rec["balanced_layout"]
    names = ["wing", *[x["name"] for x in lay["tail_surfaces"]], "pod",
             *[f"boom{i}" for i in range(len(lay["tail_booms"]) + len(lay["vtol_booms"]))]]
    profiles = [v for k, v in split.items() if k.startswith("profile_")]
    cl = rec["sizing"]["cl_cruise"]
    lines = [f"#### {case}: drag at cruise CL by part (CD on the wing area)", "", "| part | sizing | AeroBuildup |",
             "|---|---|---|"]
    lines += [f"| sizing: {k} | {v:.5f} | |" for k, v in t.items()]
    lines.append(f"| sizing: induced k CL^2 | {rec['aero']['k'] * cl**2:.5f} | |")
    lines += [f"| AeroBuildup: {names[i] if i < len(names) else i} profile | | {v:.5f} |"
              for i, v in enumerate(profiles)]
    lines += [f"| AeroBuildup: induced | | {split['induced']:.5f} |",
              f"| total | {rec['sizing']['cd0'] + rec['aero']['k'] * cl**2:.5f} | {split['total']:.5f} |", ""]
    return lines


def points_table(case: str, rec: dict[str, Any], res: dict[str, Any], ref: dict[str, Any]) -> list[str]:
    """Each flight point: CL, sizing's CD, each method's CD (untrimmed / trimmed), pitch trim, static margin."""
    s, sz = rec["sizing"], ref["sizing"]
    bal = res["setups"]["balanced"]
    lines = [f"#### {case}: the three flight points (AeroSandbox on the balanced layout, as-built CG)", "",
             "| point | CL | sizing CD | method | CD untrimmed | CD trimmed | pitch trim deg | static margin |",
             "|---|---|---|---|---|---|---|---|"]
    cls = {"cruise": s["cl_cruise"], "loiter": s["cl_loiter"], "near_stall": s["cl_max"] / 1.21}
    for name, cl in cls.items():
        for meth in ("AB", "AB_nofus", "VLM", "VLMp", "LL"):
            p = bal["points"][name][meth]
            t = p.get("trimmed", {})
            sm = None if "x_np" not in t else (t["x_np"] - ref["x_cg"]) / ref["mac"]
            lines.append(f"| {name} | {cl:.3f} | {sz['cd0'] + sz['k'] * cl**2:.4f} | {meth} | "
                         f"{p['untrimmed']['CD']:.4f} | {fmt(t.get('CD'))} | {fmt((p['trim'] or {}).get('pitch_deg'), 3)} "
                         f"| {fmt(sm, 3)} |")
    return lines + [""]


def in_loop_table(case: str, rec: dict[str, Any], res: dict[str, Any], ref: dict[str, Any]) -> list[str]:
    """Neutral point aft of the wing's aerodynamic centre, in MAC: in loop (default station) and after CAD."""
    loop, bal = res["setups"]["in_loop_default_station"], res["setups"]["balanced"]

    def shift(setup: dict[str, Any], meth: str) -> Optional[float]:
        t = setup["points"]["cruise"][meth].get("trimmed", {})
        return None if "x_np" not in t else (t["x_np"] - setup["x_ac_wing_m"]) / setup["mac_m"]

    vs = (ref["vspaero"]["x_np"] - ref["x_ac"]) / ref["mac"]
    av = None if "avl" not in ref else (ref["avl"]["x_np"] - ref["x_ac"]) / ref["mac"]
    lines = [f"#### {case}: neutral point aft of the wing AC, in MAC", "",
             "| method | in loop (default station) | after CAD (balanced station) |", "|---|---|---|",
             "| sizing's assumption | 0 (CG put 0.11 mean chord ahead of the wing AC) | |"]
    lines += [f"| {meth} | {fmt(shift(loop, meth), 3)} | {fmt(shift(bal, meth), 3)} |"
              for meth in ("AB", "AB_nofus", "VLM", "LL")]
    lines += [f"| VSPAERO + Nelson pod | | {vs:.3f} |", f"| AVL + Nelson pod | | {fmt(av, 3)} |",
              f"| wing station | {rec['layout_default_station']['wing_station']:.3f} | "
              f"{rec['balanced_layout']['wing_station']:.3f} |", ""]
    return lines


def figure(case: str, rec: dict[str, Any], res: dict[str, Any], ref: dict[str, Any], path: Path) -> None:
    s = rec["sizing"]
    bal = res["setups"]["balanced"]
    cl = np.linspace(0.0, 1.3, 100)
    fig, ax = plt.subplots(figsize=(7.0, 4.6))
    ax.plot(ref["sizing"]["cd0"] + ref["sizing"]["k"] * cl**2, cl, "k--", label="sizing (CD0 + k CL^2)")
    ax.plot(ref["vspaero"]["cd0"] + ref["vspaero"]["k"] * cl**2, cl, color="tab:purple",
            label="VSPAERO record (CD0 + k CL^2)")
    styles = {"AB": ("tab:blue", "-", "AeroBuildup (pod, booms)"),
              "AB_nofus": ("tab:blue", ":", "AeroBuildup, no bodies"),
              "VLMp": ("tab:green", "-", "VLM + profile drag"), "VLM": ("tab:green", ":", "VLM (inviscid)"),
              "LL": ("tab:orange", "-", "LiftingLine")}
    for meth, (color, ls, label) in styles.items():
        p = bal["polars"][meth]
        ax.plot(p["CD"], p["CL"], color=color, linestyle=ls, label=label)
    lo, hi = s["cl_cruise"] - FIT_BELOW_CRUISE, s["cl_loiter"] + FIT_ABOVE_LOITER
    ab_fit = fit(bal["polars"]["AB"], lo, hi, ref["ar"])
    equiv = ratios(rec, ab_fit)["cd0_equiv"]
    ax.plot(equiv + ab_fit["k"] * cl**2, cl, color="tab:blue", linestyle="--",
            label="AeroBuildup fit + sizing's gear, misc, camera, rotor terms")
    for name, marker in (("cruise", "o"), ("loiter", "s")):
        t = bal["points"][name]["AB"].get("trimmed")
        if t:
            ax.plot(t["CD"], t["CL"], marker, color="tab:red", label=f"AeroBuildup trimmed, {name}")
        ax.axhline(s[f"cl_{name}"], color="grey", lw=0.6)
    ax.set_xlim(0.0, max(0.12, 1.2 * (ref["sizing"]["cd0"] + ref["sizing"]["k"])))
    ax.set_ylim(-0.2, 1.5)
    ax.set_xlabel("CD (wing reference area)")
    ax.set_ylabel("CL")
    ax.set_title(f"{case}: drag polar, cruise speed at ceiling (AeroSandbox 4.6.1, controls at zero)", fontsize=9)
    ax.legend(fontsize=7, loc="lower right")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main(argv: list[str]) -> None:
    if len(argv) != 2:
        raise SystemExit("usage: compare.py <scratch_dir> <images_dir>")
    scratch, images = Path(argv[0]), Path(argv[1])
    lines: list[str] = []
    all_ratios: dict[str, dict[str, float]] = {}
    for case in CASES:
        rec = load(scratch / "docker" / f"{case}_pipeline.json")
        res = load(scratch / "results" / f"{case}_linux-4.6.1.json")
        if rec is None or res is None or "balanced" not in res["setups"]:
            lines.append(f"### {case}: no pipeline record or AeroSandbox result\n")
            continue
        ref = references(rec)
        asb = asb_figures(res, rec, ref)
        all_ratios[case] = ratios(rec, asb["AB"])
        lines += design_table(case, rec, ref, asb) + drag_split_table(case, rec, res)
        lines += points_table(case, rec, res, ref)
        lines += in_loop_table(case, rec, res, ref)
        figure(case, rec, res, ref, images / f"2026-12-28-aerosandbox-{case}.png")
    (scratch / "ratios.json").write_text(json.dumps(all_ratios, indent=1) + "\n")
    (scratch / "tables.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(json.dumps(all_ratios, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
