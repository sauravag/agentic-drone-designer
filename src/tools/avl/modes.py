"""Rigid-body natural motions of a linear-derivative aircraft in level powered flight (the AVL study's model).

The aerodynamics are linear in alpha, beta and the non-dimensional rates about a trimmed level-flight point, in body
axes (x forward, z down). Thrust acts along body x and balances drag at trim; away from the trim speed it changes at the
propulsor's own slope at the trim throttle (`thrust_slope_n_per_ms`, fix round 1; 0 holds it constant, as the study
did, which leaves the phugoid less damped than a real propeller does); gravity acts on the body mass, and
AVL's apparent air mass adds to the translational inertia along each axis. The 8-state nonlinear equations
(u v w p q r phi theta) are differentiated numerically about the trim and the eigenvalues of the Jacobian classified by
their eigenvectors (lateral: v, p, r, phi). Why this and not AVL's own MODE: AVL linearises about a glide (thrust zero,
the body axis level), which on the study's designs moves the spiral and the phugoid materially at the higher alphas;
this model reproduced AVL's MODE within 0.0-1.5 % when given AVL's glide trim (the study, `linear_modes.py`).
Adapted from the AVL study (`scripts/research/avl/linear_modes.py`, `compare.py`, research/avl-check, 75c8e2b2).
"""

import math
from dataclasses import dataclass, field
from typing import Final, Mapping

import numpy as np

STEP: Final[float] = 1e-6
LATERAL_STATES: Final[tuple[int, ...]] = (1, 3, 5, 6)  # v, p, r, phi
TRIM_PASSES: Final[int] = 50
REAL_TOL: Final[float] = 1e-9


@dataclass(frozen=True)
class LinearAirframe:
    mass_kg: float
    inertia: np.ndarray  # 3x3 body axes (x fwd, z down), products as -sum m x z off the diagonal
    rho: float
    s: float
    b: float
    c: float
    g: float
    speed: float
    alpha0: float  # trim alpha, rad
    d: Mapping[str, float] = field(default_factory=dict)  # CL0 at alpha0 is solved; derivatives per rad
    k_induced: float = 0.0  # drag CD0 + k CL^2
    added_mass: tuple[float, float, float] = (0.0, 0.0, 0.0)  # AVL's apparent air mass along x, y, z (kg)
    thrust_slope_n_per_ms: float = 0.0  # dT/dV at the trim throttle (N per m/s; a propeller's is negative)


@dataclass(frozen=True)
class Mode:
    re: float
    im: float

    @property
    def wn(self) -> float:
        return math.hypot(self.re, self.im)

    @property
    def zeta(self) -> float:
        return -self.re / self.wn if self.wn else 0.0

    @property
    def time_to_double_or_halve_s(self) -> float:
        return math.log(2.0) / abs(self.re) if self.re else math.inf


@dataclass(frozen=True)
class NaturalMotions:
    short_period: Mode
    phugoid: Mode
    dutch_roll: Mode
    roll: Mode
    spiral: Mode


def body_inertia(ixx: float, iyy: float, izz: float, ixz: float) -> np.ndarray:
    """Tensor with Ixz = +sum m x z (the app's and AVL's product convention)."""
    return np.array([[ixx, 0.0, -ixz], [0.0, iyy, 0.0], [-ixz, 0.0, izz]])


def trim_thrust_n(a: LinearAirframe) -> float:
    """The thrust that holds level flight at the airframe's trim point."""
    return _trim(a)[1]


def _trim(a: LinearAirframe) -> tuple[float, float]:
    """(CL at trim, thrust) in level flight at the trim attitude theta0 = alpha0."""
    qs = 0.5 * a.rho * a.speed**2 * a.s
    ca, sa = math.cos(a.alpha0), math.sin(a.alpha0)
    cl = a.mass_kg * a.g / qs
    for _ in range(TRIM_PASSES):  # z balance: CL ca + CD sa = W cos(theta0) / qS
        cl = (a.mass_kg * a.g * ca / qs - (a.d["CD0"] + a.k_induced * cl**2) * sa) / ca
    cd = a.d["CD0"] + a.k_induced * cl**2
    return cl, qs * (cd * ca - cl * sa) + a.mass_kg * a.g * sa


def _rates(a: LinearAirframe, x: np.ndarray, cl0: float, thrust: float) -> np.ndarray:
    u, v, w, p, q, r, phi, theta = x
    d = a.d
    speed = math.sqrt(u * u + v * v + w * w)
    alpha, beta = math.atan2(w, u), math.asin(v / speed)
    da = alpha - a.alpha0
    ph, qh, rh = p * a.b / (2 * speed), q * a.c / (2 * speed), r * a.b / (2 * speed)
    cl = cl0 + d["CLa"] * da + d["CLq"] * qh
    cd = d["CD0"] + a.k_induced * cl**2
    cy = d["CYb"] * beta + d["CYp"] * ph + d["CYr"] * rh
    c_roll = d["Clb"] * beta + d["Clp"] * ph + d["Clr"] * rh
    c_pitch = d["Cma"] * da + d["Cmq"] * qh
    c_yaw = d["Cnb"] * beta + d["Cnp"] * ph + d["Cnr"] * rh
    qs = 0.5 * a.rho * speed**2 * a.s
    fx = qs * (-cd * math.cos(alpha) + cl * math.sin(alpha)) + thrust + a.thrust_slope_n_per_ms * (speed - a.speed)
    fz = qs * (-cd * math.sin(alpha) - cl * math.cos(alpha))
    g, m = a.g, a.mass_kg
    mx, my, mz = (m / (m + added) for added in a.added_mass)
    du = mx * (r * v - q * w - g * math.sin(theta) + fx / m)
    dv = my * (p * w - r * u + g * math.sin(phi) * math.cos(theta) + qs * cy / m)
    dw = mz * (q * u - p * v + g * math.cos(phi) * math.cos(theta) + fz / m)
    omega = np.array([p, q, r])
    moments = qs * np.array([a.b * c_roll, a.c * c_pitch, a.b * c_yaw])
    domega = np.linalg.solve(a.inertia, moments - np.cross(omega, a.inertia @ omega))
    dphi = p + (q * math.sin(phi) + r * math.cos(phi)) * math.tan(theta)
    dtheta = q * math.cos(phi) - r * math.sin(phi)
    return np.array([du, dv, dw, *domega, dphi, dtheta])


def eigenvalues(a: LinearAirframe) -> list[tuple[complex, bool]]:
    """Every eigenvalue with whether its eigenvector is lateral."""
    cl0, thrust = _trim(a)
    x0 = np.array([a.speed * math.cos(a.alpha0), 0.0, a.speed * math.sin(a.alpha0), 0.0, 0.0, 0.0, 0.0, a.alpha0])
    jac = np.zeros((8, 8))
    for j in range(8):
        h = np.zeros(8)
        h[j] = STEP * max(1.0, abs(x0[j]))
        jac[:, j] = (_rates(a, x0 + h, cl0, thrust) - _rates(a, x0 - h, cl0, thrust)) / (2 * h[j])
    values, vectors = np.linalg.eig(jac)
    scale = np.array([1.0 / a.speed] * 3 + [1.0] * 5)  # velocities as angles, so the vector compares like with like
    out: list[tuple[complex, bool]] = []
    for lam, vec in zip(values, vectors.T):
        mag = np.abs(vec * scale)
        lateral = float(sum(mag[i] for i in LATERAL_STATES))
        out.append((complex(lam), lateral > float(mag.sum()) - lateral))
    return out


def natural_motions(a: LinearAirframe) -> NaturalMotions:
    """Roll (the fastest real lateral root), spiral (the slowest), Dutch roll (the lateral pair), short period and
    phugoid (the faster and slower longitudinal pairs). ValueError when the roots do not form that set."""
    roots = [(lam, lat) for lam, lat in eigenvalues(a) if lam.imag >= -REAL_TOL]
    lat_real = sorted((lam.real for lam, lat in roots if lat and abs(lam.imag) < REAL_TOL))
    lat_osc = [lam for lam, lat in roots if lat and lam.imag > REAL_TOL]
    lon_osc = sorted((lam for lam, lat in roots if not lat and lam.imag > REAL_TOL), key=abs)
    if len(lat_real) < 2 or not lat_osc or len(lon_osc) < 2:
        raise ValueError(f"the linear model's roots are not the five classic motions: {[r for r, _ in roots]}")
    return NaturalMotions(short_period=Mode(lon_osc[-1].real, lon_osc[-1].imag),
                          phugoid=Mode(lon_osc[0].real, lon_osc[0].imag),
                          dutch_roll=Mode(lat_osc[0].real, lat_osc[0].imag),
                          roll=Mode(lat_real[0], 0.0), spiral=Mode(lat_real[-1], 0.0))
