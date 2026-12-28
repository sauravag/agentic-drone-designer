"""The one AVL run per design, after the CAD stage: three trimmed level-flight points and the derivatives there.

Points, all at the as-built mass in the flight model's air (sea level, `flight_model.SITL_ALTITUDE_M`):
* cruise at the requirement's cruise speed;
* near stall at 1.1 V_S (CL = CL_max / 1.1^2), the hand launch's and the approach's speed;
* at CL_max, the control demand there (AVL is linear: it cannot predict the stall itself).

AVL reports stability-axis derivatives (x along the air, rates p', r'); the flight model is in body axes. A rotation by
the point's trim alpha about y takes rates and moments across: [p_s, r_s] = R [p, r] and [L_b, N_b] = R^T [L_s, N_s]
with R = [[cos a, sin a], [-sin a, cos a]], so a rate-derivative block D_b = R^T D_s R and a beta or control column
becomes R^T times it. Side force, lift, pitch and q need no rotation. AVL's control derivatives are per degree; they
are turned per radian and into the app's command signs (AVL's aileron and rudder are the other way round).
"""

import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Mapping, Sequence

from src.schemas.avl import AvlApparentMass, AvlControl, AvlPoint, AvlResult
from src.tools.avl.model import (AILERON, CHORDWISE_VORTICES, ELEVATOR, MODEL_NAME, RUDDER, RV_PITCH, RV_YAW,
                                 SPANWISE_VORTICES, AvlInputs, is_v_tail, write_model)
from src.tools.avl.session import (AVL_VERSION, AvlRunError, TrimRequest, avl_command, parse_apparent,
                                   parse_control_values, parse_pairs, run_session)
from src.units import G0

NEAR_STALL_SPEED_FACTOR: Final[float] = 1.1  # 1.1 V_S, the brief's point (the hand launch's lowest throw)
PER_DEG_TO_PER_RAD: Final[float] = math.degrees(1.0)
# AVL's positive deflection of each control against the app's command convention (`stability` module docstring).
APP_SIGN: Final[dict[str, float]] = {AILERON: -1.0, ELEVATOR: 1.0, RUDDER: -1.0, RV_PITCH: 1.0, RV_YAW: 1.0}
TRACTOR_CONTROLS: Final[tuple[str, ...]] = (AILERON, ELEVATOR, RUDDER)
V_TAIL_CONTROLS: Final[tuple[str, ...]] = (AILERON, RV_PITCH, RV_YAW)


@dataclass(frozen=True)
class AvlRunInputs:
    model: AvlInputs
    cruise_speed_ms: float
    cl_max: float
    pod_cm_alpha_per_rad: float  # the app's handbook pod term (`stability.fuselage_cm_alpha_per_rad`)
    pitch_travel_deg: float  # what a full pitch command moves the pitch surface (elevator, or a panel via the mixer)


def avl_available() -> bool:
    return avl_command() is not None


def trim_requests(inputs: AvlRunInputs) -> tuple[TrimRequest, ...]:
    m = inputs.model
    weight = m.mass.mass_kg * G0

    def cl_at(speed: float) -> float:
        return 2.0 * weight / (m.rho_kgm3 * speed**2 * m.wing_area_m2)

    def speed_at(cl: float) -> float:
        return math.sqrt(2.0 * weight / (m.rho_kgm3 * m.wing_area_m2 * cl))

    near = inputs.cl_max / NEAR_STALL_SPEED_FACTOR**2
    return (TrimRequest("cruise", inputs.cruise_speed_ms, cl_at(inputs.cruise_speed_ms)),
            TrimRequest("near_stall", speed_at(near), near), TrimRequest("stall", speed_at(inputs.cl_max),
                                                                          inputs.cl_max))


def _rotation(alpha_rad: float) -> tuple[float, float]:
    return math.cos(alpha_rad), math.sin(alpha_rad)


def body_rate_block(st: Mapping[str, float], alpha_rad: float) -> dict[str, float]:
    """(Cl_p, Cl_r, Cn_p, Cn_r) in body axes from AVL's stability-axis block: D_b = R^T D_s R."""
    c, s = _rotation(alpha_rad)
    lp, lr, np_, nr = st["Clp"], st["Clr"], st["Cnp"], st["Cnr"]
    # D_s R: rows (l, n), columns (p, r)
    a11, a12 = lp * c - lr * s, lp * s + lr * c
    a21, a22 = np_ * c - nr * s, np_ * s + nr * c
    return {"cl_p": c * a11 - s * a21, "cl_r": c * a12 - s * a22, "cn_p": s * a11 + c * a21,
            "cn_r": s * a12 + c * a22}


def body_moment_pair(cl_s: float, cn_s: float, alpha_rad: float) -> tuple[float, float]:
    """A (roll, yaw) column from stability to body axes: R^T [l, n]."""
    c, s = _rotation(alpha_rad)
    return c * cl_s - s * cn_s, s * cl_s + c * cn_s


def _controls(st: Mapping[str, float], names: Sequence[str], alpha_rad: float) -> tuple[AvlControl, ...]:
    out: list[AvlControl] = []
    for i, name in enumerate(names, start=1):
        k = PER_DEG_TO_PER_RAD * APP_SIGN[name]
        roll, yaw = body_moment_pair(st[f"Cld{i:02d}"], st[f"Cnd{i:02d}"], alpha_rad)
        out.append(AvlControl(name=name, cl=k * st[f"CLd{i:02d}"], cy=k * st[f"CYd{i:02d}"], cl_roll=k * roll,
                              cm=k * st[f"Cmd{i:02d}"], cn=k * yaw))
    return tuple(out)


def point_record(request: TrimRequest, st_text: str, names: Sequence[str], pod_cm_alpha: float) -> AvlPoint:
    st = parse_pairs(st_text)
    deflections = parse_control_values(st_text)
    if tuple(deflections) != tuple(names):
        raise AvlRunError(f"AVL's controls are {tuple(deflections)}, the session expects {tuple(names)}")
    alpha = math.radians(st["Alpha"])
    controls = _controls(st, names, alpha)
    aileron, pitch, yaw = (deflections[n] for n in names)
    pitch_trim = APP_SIGN[names[1]] * pitch
    # The pod's moment (Cm_pod alpha, zero along the body axis) taken by the pitch control: d = -Cm_pod alpha / Cm_d
    pod_shift_deg = -math.degrees(pod_cm_alpha * alpha / controls[1].cm)
    clb, cnb = body_moment_pair(st["Clb"], st["Cnb"], alpha)
    return AvlPoint(
        name=request.name, speed_ms=request.speed_ms, cl_trim=request.cl, alpha_deg=st["Alpha"],
        pitch_trim_deg=pitch_trim, pitch_trim_with_pod_deg=pitch_trim + pod_shift_deg,
        aileron_trim_deg=APP_SIGN[AILERON] * aileron, yaw_trim_deg=APP_SIGN[names[2]] * yaw,
        cl_alpha=st["CLa"], cl_q=st["CLq"], cm_alpha=st["Cma"], cm_q=st["Cmq"], cy_beta=st["CYb"], cl_beta=clb,
        cn_beta=cnb, cy_p=st["CYp"] * math.cos(alpha) - st["CYr"] * math.sin(alpha),
        cy_r=st["CYp"] * math.sin(alpha) + st["CYr"] * math.cos(alpha), x_np_m=st["Xnp"], controls=controls,
        **body_rate_block(st, alpha))


def run_avl(inputs: AvlRunInputs, work_dir: Path) -> AvlResult:
    """Write the model, run AVL once for the three points and return the record; AvlRunError when AVL is missing or
    anything in the session is unexpected."""
    binary = avl_command()
    if binary is None:
        raise AvlRunError("AVL is not installed (it is built into the Docker image)")
    names = V_TAIL_CONTROLS if is_v_tail(inputs.model.layout) else TRACTOR_CONTROLS
    write_model(inputs.model, work_dir)
    requests = trim_requests(inputs)
    start = time.perf_counter()
    out = run_session(binary, work_dir, MODEL_NAME, requests, inputs.model.rho_kgm3, G0, names)
    seconds = time.perf_counter() - start
    points = tuple(point_record(r, out.st_files[r.name], names, inputs.pod_cm_alpha_per_rad) for r in requests)
    return AvlResult(version=AVL_VERSION, chordwise_vortices=CHORDWISE_VORTICES, spanwise_vortices=SPANWISE_VORTICES,
                     trailing_leg_forces=True, tail="v" if names is V_TAIL_CONTROLS else "conventional",
                     z_cg_m=inputs.model.mass.z_cg_m, pod_cm_alpha_per_rad=inputs.pod_cm_alpha_per_rad,
                     pitch_travel_deg=inputs.pitch_travel_deg, points=points,
                     apparent_mass=AvlApparentMass(**parse_apparent(out.stdout)), seconds=seconds)
