"""AVL input files (.avl geometry, .mass, airfoil files) from the balanced layout and the as-built mass (SI metres).

AVL's geometry axes are the app's CAD axes (x aft from the nose, y right, z up), so the layout goes in as it is:
* the wing: the right half from the plane of symmetry to the tip, mirrored (YDUPLICATE), with the layout's dihedral,
  chords and station, and sections at the aileron's ends so the aileron (hinge at 1 - its chord fraction, the app's
  hinge line) starts and stops there; the wing's airfoil at every section (AVL takes its camber line, so the zero-lift
  angle and the section's own moment are AVL's);
* the tail where the layout puts it, NACA 0010 sections, the control over TAIL_CONTROL_ETA with its hinge, the lifting
  tail turned nose-down by the app's own tail-trim incidence (`tail_trim`: the kit is built to it); a V-tail is one
  mirrored surface with two control variables, rv_pitch (both trailing edges down) and rv_yaw (right down, left up);
  a fin stands on the axis, sections bottom to top;
* CLAF 1 (the thin-airfoil lift slope), as VSPAERO's lattice has it;
* no pod and no booms: the study found AVL's slender body no better authority on the pod than the app's handbook term
  (`AVL_POD_BASIS`), so the pod stays the handbook's and only its pitch term is added to the trims afterwards;
* Sref, Cref, Bref the app's wing area, MAC and span; Xref, Zref the as-built CG; CDp the app's CD0;
* the mass file: one item at the as-built CG with the as-built inertias about it (Ixz = +sum m x z, the app's and
  AVL's convention, checked in AVL's amass.f by the study).
Adapted from the AVL study's writer (`scripts/research/avl/avl_model.py`, branch research/avl-check, 75c8e2b2).
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional

from src.tools.aero_cad.airfoil_geometry import load_airfoil, write_selig_dat
from src.tools.aero_cad.layout import (AILERON_CHORD_FRACTION, AILERON_ETA, TAIL_CONTROL_CHORD_FRACTION,
                                       TAIL_CONTROL_ETA, AircraftLayout, PlacedTailSurface, SurfacePlanform)
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME
from src.units import G0

CHORDWISE_VORTICES: Final[int] = 12
SPANWISE_VORTICES: Final[int] = 48  # on one wing half; every other span is cut in proportion to its length
MESH_BASIS: Final[str] = (
    "12 x 48 vortices (chordwise x spanwise a wing half), from the AVL study's convergence runs on g1 and g1_epp_hand "
    "(2026-12-28): from 12 x 48 to 16 x 72 CL_alpha moved +0.2-0.3 %, the neutral point +0.7-0.8 mm (0.004-0.006 of "
    "the MAC), Cm_q, Cl_p and the spiral root under 0.7 %; g1's Cn_beta (+3.8 %) and cruise trim (-1.59 to -1.68 deg) "
    "converged slowest. 12 x 48 took 2.2-2.5 s a case, 16 x 72 10-12 s")
AVL_POD_BASIS: Final[str] = (
    "the pod is left out of AVL: on g1 and g1_epp_hand the AVL study found the static margin set by the pod's term, "
    "where AVL's slender body (which ignores the wing's induced flow) and the app's handbook term (Nelson) differ by "
    "4-57 %, so AVL is no better authority on it; the neutral point, lift slope and control powers stay VSPAERO's with "
    "the handbook pod term, and the trims add the handbook pod's pitch")
MIN_INTERVAL_STRIPS: Final[int] = 2
CLAF: Final[float] = 1.0
ETA_TOL: Final[float] = 1e-9
AILERON: Final[str] = "aileron"
ELEVATOR: Final[str] = "elevator"
RUDDER: Final[str] = "rudder"
RV_PITCH: Final[str] = "rv_pitch"
RV_YAW: Final[str] = "rv_yaw"
MODEL_NAME: Final[str] = "design"


@dataclass(frozen=True)
class AvlMass:
    """The as-built mass, CG (CAD axes) and inertias about it (kg m^2, Ixz = +sum m x z)."""

    mass_kg: float
    x_cg_m: float
    z_cg_m: float
    ixx: float
    iyy: float
    izz: float
    ixz: float


@dataclass(frozen=True)
class AvlInputs:
    layout: AircraftLayout
    wing_area_m2: float
    cd0: float
    mass: AvlMass
    rho_kgm3: float
    tail_nose_down_deg: float  # the app's tail-trim turn of the whole lifting tail (0 without one)


def _strips(length_m: float, wing_semi_m: float) -> int:
    return max(MIN_INTERVAL_STRIPS, round(SPANWISE_VORTICES * length_m / wing_semi_m))


def _control(name: str, hinge: float, sign_duplicate: float) -> list[str]:
    return ["CONTROL", f"{name} 1.0 {hinge:.4f} 0. 0. 0. {sign_duplicate:.1f}"]


def _section(x: float, y: float, z: float, chord: float, incidence_deg: float, n_span: int, airfoil: str,
             controls: list[str]) -> list[str]:
    return ["SECTION", f"{x:.6f} {y:.6f} {z:.6f} {chord:.6f} {incidence_deg:.4f} {n_span} 1.0", "AFILE",
            f"{airfoil}.dat", "CLAF", f"{CLAF}", *controls]


def _etas(control_eta: tuple[float, float]) -> tuple[float, ...]:
    return (0.0, control_eta[0], control_eta[1], 1.0)


@dataclass(frozen=True)
class SectionPoint:
    """One section of a surface: its leading edge (CAD axes), chord, and its eta along the span (0 root, 1 tip)."""

    x_m: float
    y_m: float
    z_m: float
    chord_m: float
    eta: float


def section_points(plan: SurfacePlanform, control_eta: tuple[float, float], vertical: bool) -> tuple[SectionPoint, ...]:
    """A surface's sections from its root to its tip along its dihedral (a fin straight up), at the ends of its
    control: the geometry the AVL model and AeroSandbox's lattice (`aero_cad.asb_vlm`) are both built on."""
    cos_d, sin_d = (0.0, 1.0) if vertical else (math.cos(math.radians(plan.dihedral_deg)),
                                                math.sin(math.radians(plan.dihedral_deg)))
    points: list[SectionPoint] = []
    for eta in _etas(control_eta):
        s = eta * plan.semi_span_m
        chord = plan.root_chord_m + (plan.tip_chord_m - plan.root_chord_m) * eta
        x = plan.x_le_root_m + s * math.tan(math.radians(plan.sweep_deg))
        points.append(SectionPoint(x, s * cos_d, plan.z_root_m + s * sin_d, chord, eta))
    return tuple(points)


def tail_incidence_deg(tail: PlacedTailSurface, nose_down_deg: float) -> float:
    """A tail surface's incidence: a fin none, a V-tail panel the tail-trim turn about its own hinge line
    (`TailTrim.panel_deg`), a horizontal tail the whole turn, nose down. ValueError for a surface with no rule."""
    if tail.is_vertical:
        return 0.0
    if tail.control == "ruddervator":
        return -nose_down_deg * math.cos(math.radians(tail.planform.dihedral_deg))
    if tail.control == ELEVATOR:
        return -nose_down_deg
    raise ValueError(f"AVL model: no rule for a tail surface {tail.name!r} with control {tail.control!r}")


def _surface(name: str, plan: SurfacePlanform, airfoil: str, incidence_deg: float, wing_semi_m: float,
             control_eta: tuple[float, float], controls: list[str], vertical: bool) -> list[str]:
    """A surface's sections (`section_points`), the control on the sections that bound it (AVL interpolates the
    hinge between them)."""
    lines = [f"#{'=' * 60}", "SURFACE", name, f"{CHORDWISE_VORTICES} 1.0"]
    if not vertical:
        lines += ["YDUPLICATE", "0.0"]
    points = section_points(plan, control_eta, vertical)
    for i, point in enumerate(points):
        eta = point.eta
        n_span = _strips((points[i + 1].eta - eta) * plan.semi_span_m, wing_semi_m) if i + 1 < len(points) else 0
        in_control = control_eta[0] - ETA_TOL <= eta <= control_eta[1] + ETA_TOL
        lines += _section(point.x_m, point.y_m, point.z_m, point.chord_m, incidence_deg, n_span, airfoil,
                          controls if in_control else [])
    return lines


def lifting_tail(layout: AircraftLayout) -> Optional[PlacedTailSurface]:
    return next((t for t in layout.tail_surfaces if t.planform.is_symmetric), None)


def is_v_tail(layout: AircraftLayout) -> bool:
    tail = lifting_tail(layout)
    return tail is not None and tail.control == "ruddervator"


def _tail_lines(layout: AircraftLayout, nose_down_deg: float) -> list[str]:
    hinge = 1.0 - TAIL_CONTROL_CHORD_FRACTION
    semi = layout.wing.semi_span_m
    lines: list[str] = []
    for tail in layout.tail_surfaces:
        plan, incidence = tail.planform, tail_incidence_deg(tail, nose_down_deg)
        if tail.is_vertical:
            lines += _surface("Fin", plan, TAIL_AIRFOIL_NAME, incidence, semi, TAIL_CONTROL_ETA,
                              _control(RUDDER, hinge, 1.0), vertical=True)
        elif tail.control == "ruddervator":
            lines += _surface("Vtail", plan, TAIL_AIRFOIL_NAME, incidence, semi, TAIL_CONTROL_ETA,
                              [*_control(RV_PITCH, hinge, 1.0), *_control(RV_YAW, hinge, -1.0)], vertical=False)
        else:
            lines += _surface("Htail", plan, TAIL_AIRFOIL_NAME, incidence, semi, TAIL_CONTROL_ETA,
                              _control(ELEVATOR, hinge, 1.0), vertical=False)
    return lines


def avl_text(inputs: AvlInputs) -> str:
    layout, mass = inputs.layout, inputs.mass
    wing = layout.wing
    header = [f"ISR-Forge {layout.airfoil} design", "#Mach", "0.0", "#IYsym IZsym Zsym", "0 0 0.0",
              "#Sref Cref Bref", f"{inputs.wing_area_m2:.6f} {wing.mac_m:.6f} {2 * wing.semi_span_m:.6f}",
              "#Xref Yref Zref", f"{mass.x_cg_m:.6f} 0.0 {mass.z_cg_m:.6f}", "#CDp (the app's CD0)",
              f"{inputs.cd0:.6f}"]
    aileron = _control(AILERON, 1.0 - AILERON_CHORD_FRACTION, -1.0)
    lines = header + _surface("Wing", wing, layout.airfoil, 0.0, wing.semi_span_m, AILERON_ETA, aileron,
                              vertical=False)
    return "\n".join(lines + _tail_lines(layout, inputs.tail_nose_down_deg)) + "\n"


def mass_text(inputs: AvlInputs) -> str:
    m = inputs.mass
    return "\n".join([
        "# the app's as-built mass, CG and inertias", "Lunit = 1.0 m", "Munit = 1.0 kg", "Tunit = 1.0 s",
        f"g = {G0}", f"rho = {inputs.rho_kgm3:.6f}", "#  mass x y z Ixx Iyy Izz Ixy Ixz Iyz",
        f"{m.mass_kg:.6f} {m.x_cg_m:.6f} 0.0 {m.z_cg_m:.6f} {m.ixx:.6f} {m.iyy:.6f} {m.izz:.6f} 0.0 {m.ixz:.6f} 0.0",
    ]) + "\n"


def write_model(inputs: AvlInputs, work_dir: Path) -> Path:
    """Write <MODEL_NAME>.avl and .mass and the airfoil files into `work_dir`; returns the .avl path."""
    work_dir.mkdir(parents=True, exist_ok=True)
    for name in {inputs.layout.airfoil, TAIL_AIRFOIL_NAME}:
        write_selig_dat(load_airfoil(name), work_dir / f"{name}.dat")
    (work_dir / f"{MODEL_NAME}.mass").write_text(mass_text(inputs))
    path = work_dir / f"{MODEL_NAME}.avl"
    path.write_text(avl_text(inputs))
    return path
