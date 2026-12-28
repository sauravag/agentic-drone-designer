"""Rigid-body modes of a linear-derivative aircraft model, the form the app's JSBSim export uses.

The aerodynamic model is linear in alpha, beta and the non-dimensional rates about a trimmed level-flight point, given
in some frame (the app's body axes, or AVL's stability axes, where the trim alpha is 0). Thrust is constant along the
frame's x axis and balances drag at trim. The 8-state nonlinear equations (u v w p q r phi theta; x forward, z down)
are differentiated numerically about the trim and the eigenvalues of the Jacobian are classified by their
eigenvectors. Running it on AVL's own derivatives and comparing with AVL's MODE output checks this model; running it
on the app's flight-model derivatives gives the modes of the plant the app's SITL flies.
"""

import math
from dataclasses import dataclass, field
from typing import Final

import numpy as np

STEP: Final[float] = 1e-6
LATERAL_STATES: Final[tuple[int, ...]] = (1, 3, 5, 6)  # v, p, r, phi


@dataclass(frozen=True)
class Airframe:
    mass_kg: float
    inertia: np.ndarray  # 3x3 in the frame's axes (x fwd, z down), products as -sum m x z off the diagonal
    rho: float
    s: float
    b: float
    c: float
    g: float
    speed: float
    alpha0: float  # trim alpha in this frame, rad
    d: dict[str, float] = field(default_factory=dict)  # derivatives per rad / per non-dimensional rate
    k_induced: float | None = None  # drag as CD0 + k CL^2 when set, else CD_trim + CDa (alpha - alpha0)
    added_mass: tuple[float, float, float] = (0.0, 0.0, 0.0)  # AVL's apparent air mass along x, y, z (kg)
    gamma0: float = 0.0  # trim flight-path angle, rad (pitch attitude theta0 = alpha0 + gamma0)


def body_inertia(ixx: float, iyy: float, izz: float, ixz: float) -> np.ndarray:
    """Tensor with Ixz = +sum m x z (the app's and AVL's product convention)."""
    return np.array([[ixx, 0.0, -ixz], [0.0, iyy, 0.0], [-ixz, 0.0, izz]])


def to_stability(inertia: np.ndarray, alpha: float) -> np.ndarray:
    """Rotate a body-axis tensor into stability axes (x along the trim velocity)."""
    ca, sa = math.cos(alpha), math.sin(alpha)
    r = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]])
    return r @ inertia @ r.T


def _trim(a: Airframe) -> tuple[float, float, float]:
    """(CL at trim, CD at trim, thrust) at the trim attitude theta0 = alpha0 + gamma0."""
    qs = 0.5 * a.rho * a.speed**2 * a.s
    ca, sa = math.cos(a.alpha0), math.sin(a.alpha0)
    theta0 = a.alpha0 + a.gamma0
    cd_of = (lambda cl: a.d["CD0"] + a.k_induced * cl**2) if a.k_induced is not None else (lambda cl: a.d["CDtrim"])
    cl = a.mass_kg * a.g / qs
    for _ in range(50):  # z balance: CL ca + CD sa = W cos(theta0) / qS
        cl = (a.mass_kg * a.g * math.cos(theta0) / qs - cd_of(cl) * sa) / ca
    cd = cd_of(cl)
    thrust = qs * (cd * ca - cl * sa) + a.mass_kg * a.g * math.sin(theta0)
    return cl, cd, thrust


def _rates(a: Airframe, x: np.ndarray, cl0: float, cd0: float, thrust: float) -> np.ndarray:
    u, v, w, p, q, r, phi, theta = x
    d = a.d
    speed = math.sqrt(u * u + v * v + w * w)
    alpha, beta = math.atan2(w, u), math.asin(v / speed)
    da = alpha - a.alpha0
    ph, qh, rh = p * a.b / (2 * speed), q * a.c / (2 * speed), r * a.b / (2 * speed)
    cl = cl0 + d["CLa"] * da + d.get("CLq", 0.0) * qh
    cd = (d["CD0"] + a.k_induced * cl**2) if a.k_induced is not None else cd0 + d.get("CDa", 0.0) * da
    cy = d["CYb"] * beta + d.get("CYp", 0.0) * ph + d.get("CYr", 0.0) * rh
    c_roll = d["Clb"] * beta + d["Clp"] * ph + d["Clr"] * rh
    c_pitch = d["Cma"] * da + d["Cmq"] * qh
    c_yaw = d["Cnb"] * beta + d["Cnp"] * ph + d["Cnr"] * rh
    qs = 0.5 * a.rho * speed**2 * a.s
    fx = qs * (-cd * math.cos(alpha) + cl * math.sin(alpha)) + thrust
    fz = qs * (-cd * math.sin(alpha) - cl * math.cos(alpha))
    fy = qs * cy
    g, m = a.g, a.mass_kg
    mx, my, mz = (m / (m + added) for added in a.added_mass)  # gravity and kinematics act on the body mass alone
    du = mx * (r * v - q * w - g * math.sin(theta) + fx / m)
    dv = my * (p * w - r * u + g * math.sin(phi) * math.cos(theta) + fy / m)
    dw = mz * (q * u - p * v + g * math.cos(phi) * math.cos(theta) + fz / m)
    omega = np.array([p, q, r])
    moments = qs * np.array([a.b * c_roll, a.c * c_pitch, a.b * c_yaw])
    domega = np.linalg.solve(a.inertia, moments - np.cross(omega, a.inertia @ omega))
    dphi = p + (q * math.sin(phi) + r * math.cos(phi)) * math.tan(theta)
    dtheta = q * math.cos(phi) - r * math.sin(phi)
    return np.array([du, dv, dw, *domega, dphi, dtheta])


def modes(a: Airframe) -> list[dict[str, float | str]]:
    cl0, cd0, thrust = _trim(a)
    x0 = np.array([a.speed * math.cos(a.alpha0), 0.0, a.speed * math.sin(a.alpha0), 0.0, 0.0, 0.0, 0.0, a.alpha0 + a.gamma0])
    jac = np.zeros((8, 8))
    for j in range(8):
        h = np.zeros(8)
        h[j] = STEP * max(1.0, abs(x0[j]))
        jac[:, j] = (_rates(a, x0 + h, cl0, cd0, thrust) - _rates(a, x0 - h, cl0, cd0, thrust)) / (2 * h[j])
    values, vectors = np.linalg.eig(jac)
    out: list[dict[str, float | str]] = []
    scale = np.array([1.0 / a.speed] * 3 + [1.0] * 5)  # velocities as angles, so the vector compares like with like
    for lam, vec in zip(values, vectors.T):
        mag = np.abs(vec * scale)
        lateral = float(sum(mag[i] for i in LATERAL_STATES))
        out.append({"re": float(lam.real), "im": float(lam.imag),
                    "axis": "lateral" if lateral > float(mag.sum()) - lateral else "longitudinal"})
    return out
