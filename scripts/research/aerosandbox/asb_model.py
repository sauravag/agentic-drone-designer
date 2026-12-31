"""An AeroSandbox `Airplane` from the app's dumped layout (`app_probe.py`), for AeroSandbox 4.2.10 and 4.6.x.

No app code is imported: the geometry comes from the JSON, so this runs in any environment with AeroSandbox (the
project's venv has 4.2.10, the Docker image and a scratch venv 4.6.1). Axes are the app's CAD axes (x aft from the
nose, y right, z up), which are AeroSandbox's geometry axes. What is modelled, as the app's AVL writer does
(`src/tools/avl/model.py`):
* the wing from the plane of symmetry to the tip (drawn through the pod, as AeroSandbox 4.6's AeroBuildup docstring
  asks: "Draw wings through the fuselage"), sections at the aileron's ends, the app's airfoil, dihedral, no twist;
  ailerons over AILERON_ETA with the hinge at 1 - AILERON_CHORD_FRACTION;
* the tail where the layout puts it, NACA 0010, the lifting tail turned nose-down by the app's tail-trim incidence;
  elevator / rudder / ruddervators over TAIL_CONTROL_ETA (hinge 0.65); a V-tail carries a symmetric "rv_pitch" and an
  antisymmetric "rv_yaw" surface;
* optionally the pod as a `Fuselage` (the app's profile; a flat pod as a superellipse of the same area) and the booms
  as thin bodies of revolution with pointed ends (so no base drag).
Not modelled: wheels and gear, stopped lift rotors, propellers, the camera, the blended wing root (scale != 1 noted).
"""

import math
from typing import Any

import aerosandbox as asb

AILERON_ETA: tuple[float, float] = (0.55, 0.95)  # src/tools/aero_cad/layout.py
AILERON_HINGE: float = 0.75
TAIL_ETA: tuple[float, float] = (0.05, 0.95)
TAIL_HINGE: float = 0.65
TAIL_AIRFOIL: str = "naca0010"
BOOM_TAPER_DIAMETERS: float = 1.0  # each boom end is pointed over one diameter
SHAPE_BISECT_STEPS: int = 60


def _new_api() -> bool:
    major, minor = (int(p) for p in asb.__version__.split(".")[:2])
    return (major, minor) >= (4, 3)


def control(name: str, symmetric: bool, hinge: float, deflection_deg: float = 0.0) -> asb.ControlSurface:
    key = "deflection_deg" if _new_api() else "deflection"
    return asb.ControlSurface(name=name, symmetric=symmetric, hinge_point=hinge, **{key: deflection_deg})


def xsec(xyz: list[float], chord: float, twist_deg: float, airfoil: asb.Airfoil,
         controls: list[asb.ControlSurface]) -> asb.WingXSec:
    key = "twist_deg" if _new_api() else "twist"
    return asb.WingXSec(xyz_le=xyz, chord=chord, airfoil=airfoil, control_surfaces=controls, **{key: twist_deg})


def op_point(atmosphere: asb.Atmosphere, speed_ms: float, alpha_deg: float, beta_deg: float = 0.0,
             p: float = 0.0, q: float = 0.0, r: float = 0.0) -> asb.OperatingPoint:
    angles = {"alpha_deg": alpha_deg, "beta_deg": beta_deg} if _new_api() else {"alpha": alpha_deg, "beta": beta_deg}
    return asb.OperatingPoint(atmosphere=atmosphere, velocity=speed_ms, p=p, q=q, r=r, **angles)


def _surface(name: str, plan: dict[str, Any], airfoil: asb.Airfoil, twist_deg: float, eta: tuple[float, float],
             controls: list[asb.ControlSurface], vertical: bool) -> asb.Wing:
    """A trapezoid from root to tip along its dihedral (a fin straight up), with sections at the control's ends."""
    dihedral = math.radians(90.0 if vertical else plan["dihedral_deg"])
    sweep = math.tan(math.radians(plan.get("sweep_deg", 0.0)))
    xsecs = []
    for e in (0.0, eta[0], eta[1], 1.0):
        s = e * plan["semi_span_m"]
        chord = plan["root_chord_m"] + (plan["tip_chord_m"] - plan["root_chord_m"]) * e
        xyz = [plan["x_le_root_m"] + s * sweep, s * math.cos(dihedral), plan["z_root_m"] + s * math.sin(dihedral)]
        on = eta[0] - 1e-9 <= e < eta[1] - 1e-9  # a control on xsec i acts on the section i -> i + 1
        xsecs.append(xsec(xyz, chord, twist_deg, airfoil, controls if on else []))
    return asb.Wing(name=name, symmetric=not vertical, xsecs=xsecs)


def tails(layout: dict[str, Any], nose_down_deg: float) -> list[asb.Wing]:
    foil = asb.Airfoil(TAIL_AIRFOIL)
    wings: list[asb.Wing] = []
    for tail in layout["tail_surfaces"]:
        plan, kind = tail["planform"], tail["control"]
        if tail["is_vertical"]:
            wings.append(_surface("Fin", plan, foil, 0.0, TAIL_ETA, [control("rudder", True, TAIL_HINGE)], True))
        elif kind == "ruddervator":
            panel = nose_down_deg * math.cos(math.radians(plan["dihedral_deg"]))  # `TailTrim.panel_deg`
            surfaces = [control("rv_pitch", True, TAIL_HINGE), control("rv_yaw", False, TAIL_HINGE)]
            wings.append(_surface("Vtail", plan, foil, -panel, TAIL_ETA, surfaces, False))
        elif kind == "elevator":
            wings.append(_surface("Htail", plan, foil, -nose_down_deg, TAIL_ETA,
                                  [control("elevator", True, TAIL_HINGE)], False))
        else:
            raise ValueError(f"no rule for a tail surface {tail['name']!r} with control {kind!r}")
    return wings


def _area_ratio(n: float) -> float:
    """Area of the superellipse |y/a|^n + |z/b|^n = 1 over 4ab."""
    return math.gamma(1.0 + 1.0 / n) ** 2 / math.gamma(1.0 + 2.0 / n)


def superellipse_shape(width: float, height: float, corner: float) -> float:
    """The exponent whose superellipse has the area of the app's rounded rectangle (2 for a circle)."""
    a, b = width / 2.0, height / 2.0
    if math.isclose(a, b) and math.isclose(corner, a):
        return 2.0
    target = (4.0 * a * b - (4.0 - math.pi) * corner**2) / (4.0 * a * b)
    lo, hi = 2.0, 50.0
    for _ in range(SHAPE_BISECT_STEPS):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if _area_ratio(mid) < target else (lo, mid)
    return 0.5 * (lo + hi)


def pod(layout: dict[str, Any]) -> asb.Fuselage:
    """The pod on its axis (z = 0): the full section scaled by the app's profile, pointed at both ends."""
    p = layout["pod"]
    shape = superellipse_shape(p["width_m"], p["height_m"], p["corner_radius_m"])
    stations = [(0.0, 0.0), *[(f, s) for f, s in p["profile"]], (1.0, 0.0)]
    xsecs = [asb.FuselageXSec(xyz_c=[f * p["length_m"], 0.0, 0.0], width=s * p["width_m"],
                              height=s * p["height_m"], shape=shape) for f, s in stations]
    return asb.Fuselage(name="Pod", xsecs=xsecs)


def booms(layout: dict[str, Any]) -> list[asb.Fuselage]:
    bodies: list[asb.Fuselage] = []
    for i, b in enumerate([*layout["tail_booms"], *layout["vtol_booms"]]):
        d, x0, x1 = b["diameter_m"], b["x_start_m"], b["x_start_m"] + b["length_m"]
        taper = min(BOOM_TAPER_DIAMETERS * d, 0.25 * b["length_m"])
        xs = [(x0, 0.0), (x0 + taper, d), (x1 - taper, d), (x1, 0.0)]
        bodies.append(asb.Fuselage(name=f"Boom{i}", xsecs=[
            asb.FuselageXSec(xyz_c=[x, b["y_m"], b["z_m"]], radius=r / 2.0) for x, r in xs]))
    return bodies


def airplane(layout: dict[str, Any], wing_airfoil: str, sref_m2: float, xyz_ref: list[float], nose_down_deg: float,
             with_pod: bool = True, with_booms: bool = True) -> asb.Airplane:
    """The design: wing, tails, and (by choice) the pod and the booms; reference area the app's, chord the MAC."""
    wing = layout["wing"]
    aileron = [control("aileron", False, AILERON_HINGE)]
    main = _surface("Wing", wing, asb.Airfoil(wing_airfoil), 0.0, AILERON_ETA, aileron, False)
    bodies = ([pod(layout)] if with_pod else []) + (booms(layout) if with_booms else [])
    return asb.Airplane(name=wing_airfoil, xyz_ref=xyz_ref, wings=[main, *tails(layout, nose_down_deg)],
                        fuselages=bodies, s_ref=sref_m2, c_ref=wing["mac_m"], b_ref=2.0 * wing["semi_span_m"])


def set_deflections(plane: asb.Airplane, deflections: dict[str, float]) -> asb.Airplane:
    """A copy of `plane` with the named control surfaces at the given deflections (deg, trailing edge down)."""
    new = plane.deepcopy()
    key = "deflection_deg" if _new_api() else "deflection"
    for w in new.wings:
        for xs in w.xsecs:
            for surf in xs.control_surfaces:
                if surf.name in deflections:
                    setattr(surf, key, deflections[surf.name])
    return new
