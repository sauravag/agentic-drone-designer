"""Write AVL input files (.avl geometry, .mass, body and airfoil files) from a design dumped by `dump_app_designs.py`.

Geometry (SI metres, AVL axes = the app's CAD axes: x aft from the nose, y right, z up):
  * wing: right half root to tip with YDUPLICATE, straight leading edge, the app's dihedral, chords and station; the
    app's wing airfoil (AFILE, camber line only) at every section, so the zero-lift angle and Cm0 are AVL's own;
    sections at the aileron ends (AILERON_ETA) so the aileron (hinge at 1 - chord fraction) starts and stops there;
  * tail: the app's tail surfaces where the layout puts them, NACA 0010 (symmetric) sections, control from
    TAIL_CONTROL_ETA with its hinge; each lifting tail turned nose-down by the app's own tail-trim incidence
    (`tail_trim`: the kit is built to it; OpenVSP's model has none);
  * V-tail: one YDUPLICATE surface with two control variables, rv_pitch (both trailing edges down) and rv_yaw (right
    down, left up). One panel alone is half their sum or difference.
  * CLAF 1 (thin-airfoil lift slope), as VSPAERO's vortex lattice has it.
  * the pod as AVL's slender body only when asked (a sensitivity case): BODY from the app's pod profile.
Python 3.11-safe, standard library only.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

POD_PROFILE: Final[tuple[tuple[float, float], ...]] = (
    (0.0, 0.0), (0.15, 0.90), (0.25, 1.00), (0.80, 1.00), (0.95, 0.50), (1.0, 0.0))  # app's pod_shape.POD_PROFILE
BODY_POINTS: Final[int] = 41
G_MS2: Final[float] = 9.80665  # the app's src.units.G0
MIN_INTERVAL_STRIPS: Final[int] = 2


@dataclass(frozen=True)
class Mesh:
    """Lattice density: chordwise vortices on every surface, spanwise vortices on one wing half."""
    n_chord: int
    n_span_wing: int

    def strips(self, length_m: float, wing_semi_m: float) -> int:
        return max(MIN_INTERVAL_STRIPS, round(self.n_span_wing * length_m / wing_semi_m))


@dataclass(frozen=True)
class Options:
    mesh: Mesh
    with_body: bool = False
    z_cg_m: float = 0.0
    tail_incidence: bool = True


def _section(x: float, y: float, z: float, chord: float, ainc: float, n_span: int, airfoil: str,
             controls: list[str]) -> str:
    lines = ["SECTION", f"{x:.6f} {y:.6f} {z:.6f} {chord:.6f} {ainc:.4f} {n_span} 1.0", "AFILE", airfoil, "CLAF", "1.0"]
    return "\n".join(lines + controls) + "\n"


def _control(name: str, hinge: float, sgn_dup: float) -> str:
    return f"CONTROL\n{name} 1.0 {hinge:.4f} 0. 0. 0. {sgn_dup:.1f}"


def _etas(control_eta: tuple[float, float]) -> list[float]:
    return [0.0, control_eta[0], control_eta[1], 1.0]


def _lifting_surface(name: str, p: dict[str, Any], dihedral_deg: float, airfoil: str, ainc: float, mesh: Mesh,
                     wing_semi: float, control_eta: tuple[float, float], controls: list[str], duplicate: bool) -> str:
    """A surface from its root (on the plane of symmetry or on the boom) to its tip along its dihedral; controls only at
    the sections bounding the control's span (AVL interpolates the hinge between them)."""
    etas = _etas(control_eta)
    head = [f"#{'=' * 60}", "SURFACE", name, f"{mesh.n_chord} 1.0"]
    if duplicate:
        head += ["YDUPLICATE", "0.0"]
    text = "\n".join(head) + "\n"
    cos_d, sin_d = math.cos(math.radians(dihedral_deg)), math.sin(math.radians(dihedral_deg))
    semi = p["semi_span_m"]
    for i, eta in enumerate(etas):
        s = eta * semi
        chord = p["root_chord_m"] + (p["tip_chord_m"] - p["root_chord_m"]) * eta
        x = p["x_le_root_m"] + s * math.tan(math.radians(p["sweep_deg"]))
        n_span = mesh.strips((etas[i + 1] - eta) * semi, wing_semi) if i + 1 < len(etas) else 0
        in_control = control_eta[0] - 1e-9 <= eta <= control_eta[1] + 1e-9
        text += _section(x, s * cos_d, p["z_root_m"] + s * sin_d, chord, ainc, n_span, airfoil,
                         controls if in_control else [])
    return text


def _fin(p: dict[str, Any], airfoil: str, mesh: Mesh, wing_semi: float, control_eta: tuple[float, float],
         hinge: float) -> str:
    """A fin standing on the axis: sections bottom to top (AVL: then a positive cl gives a positive Cn)."""
    etas = _etas(control_eta)
    text = "\n".join([f"#{'=' * 60}", "SURFACE", "Fin", f"{mesh.n_chord} 1.0"]) + "\n"
    for i, eta in enumerate(etas):
        s = eta * p["semi_span_m"]
        chord = p["root_chord_m"] + (p["tip_chord_m"] - p["root_chord_m"]) * eta
        x = p["x_le_root_m"] + s * math.tan(math.radians(p["sweep_deg"]))
        n_span = mesh.strips((etas[i + 1] - eta) * p["semi_span_m"], wing_semi) if i + 1 < len(etas) else 0
        in_control = control_eta[0] - 1e-9 <= eta <= control_eta[1] + 1e-9
        text += _section(x, 0.0, p["z_root_m"] + s, chord, 0.0, n_span, airfoil,
                         [_control("rudder", hinge, 1.0)] if in_control else [])
    return text


def _tails(d: dict[str, Any], opts: Options) -> str:
    ctl = d["controls"]
    hinge = 1.0 - ctl["tail_chord_fraction"]
    eta = tuple(ctl["tail_eta"])
    wing_semi = d["wing"]["semi_span_m"]
    trim = d["tail_trim"] if opts.tail_incidence else None
    text = ""
    for t in d["tails"]:
        if t["is_vertical"]:
            text += _fin(t, d["tail_airfoil_dat"], opts.mesh, wing_semi, eta, hinge)
        elif t["name"] == "vtail_pair":
            ainc = -trim["panel_deg"][0] if trim else 0.0
            controls = [_control("rv_pitch", hinge, 1.0), _control("rv_yaw", hinge, -1.0)]
            text += _lifting_surface("Vtail", t, t["true_dihedral_deg"], d["tail_airfoil_dat"], ainc, opts.mesh,
                                     wing_semi, eta, controls, True)
        else:
            ainc = -trim["nose_down_deg"] if trim else 0.0
            text += _lifting_surface("Htail", t, 0.0, d["tail_airfoil_dat"], ainc, opts.mesh, wing_semi, eta,
                                     [_control("elevator", hinge, 1.0)], True)
    return text


def _pod_radius(d: dict[str, Any], frac: float) -> float:
    xs, ss = zip(*POD_PROFILE)
    for i in range(len(xs) - 1):
        if xs[i] <= frac <= xs[i + 1]:
            share = ss[i] + (ss[i + 1] - ss[i]) * (frac - xs[i]) / (xs[i + 1] - xs[i])
            return 0.5 * d["pod"]["width_m"] * share
    return 0.0


def write_body_file(d: dict[str, Any], path: Path) -> None:
    """The pod's side view as an 'airfoil' (top TE->LE, then bottom LE->TE), thickness = the round pod's diameter."""
    length = d["pod"]["length_m"]
    fracs = [0.5 * (1 - math.cos(math.pi * i / (BODY_POINTS - 1))) for i in range(BODY_POINTS)]
    top = [(f * length, _pod_radius(d, f)) for f in reversed(fracs)]
    bottom = [(f * length, -_pod_radius(d, f)) for f in fracs[1:]]
    path.write_text("pod\n" + "\n".join(f"{x:.6f} {z:.6f}" for x, z in top + bottom) + "\n")


def avl_text(d: dict[str, Any], opts: Options, name: str) -> str:
    w, ctl, m = d["wing"], d["controls"], d["mass"]
    header = [d["case"], "#Mach", "0.0", "#IYsym IZsym Zsym", "0 0 0.0", "#Sref Cref Bref",
              f"{w['area_m2']:.6f} {w['mac_m']:.6f} {2 * w['semi_span_m']:.6f}", "#Xref Yref Zref",
              f"{m['x_cg_m']:.6f} 0.0 {opts.z_cg_m:.6f}", "#CDp (the app's CD0)", f"{d['vspaero']['cd0']:.6f}"]
    text = "\n".join(header) + "\n"
    aileron = [_control("aileron", 1.0 - ctl["aileron_chord_fraction"], -1.0)]
    text += _lifting_surface("Wing", w, w["dihedral_deg"], d["wing_airfoil_dat"], 0.0, opts.mesh, w["semi_span_m"],
                             tuple(ctl["aileron_eta"]), aileron, True)
    text += _tails(d, opts)
    if opts.with_body:
        text += "\n".join([f"#{'=' * 60}", "BODY", "Pod", f"{BODY_POINTS} 1.0", "BFILE", f"{name}.body"]) + "\n"
    return text


def mass_text(d: dict[str, Any], opts: Options) -> str:
    """One lumped item at the app's CG with the app's inertias about it (Ixz = +sum m x z, the app's and AVL's sign)."""
    m, s = d["mass"], d["speeds"]
    return "\n".join([
        f"# {d['case']}: the app's as-built mass, CG and inertias", "Lunit = 1.0 m", "Munit = 1.0 kg", "Tunit = 1.0 s",
        f"g = {G_MS2}", f"rho = {s['rho']:.6f}", "#  mass x y z Ixx Iyy Izz Ixy Ixz Iyz",
        f"{m['mass_kg']:.6f} {m['x_cg_m']:.6f} 0.0 {opts.z_cg_m:.6f} {m['ixx']:.6f} {m['iyy']:.6f} {m['izz']:.6f} "
        f"0.0 {m['ixz']:.6f} 0.0"]) + "\n"


def write_model(design_json: Path, work_dir: Path, name: str, opts: Options) -> Path:
    """Write <name>.avl, <name>.mass (and <name>.body) into work_dir, with the airfoil files next to them."""
    d = json.loads(design_json.read_text())
    work_dir.mkdir(parents=True, exist_ok=True)
    for dat in (d["wing_airfoil_dat"], d["tail_airfoil_dat"]):
        (work_dir / dat).write_text((design_json.parent / dat).read_text())
    if opts.with_body:
        write_body_file(d, work_dir / f"{name}.body")
    (work_dir / f"{name}.avl").write_text(avl_text(d, opts, name))
    (work_dir / f"{name}.mass").write_text(mass_text(d, opts))
    return work_dir / f"{name}.avl"
