"""ArduPilot Plane / QuadPlane parameter file from the flight model (SRS 4.4 Module D.1).

Names follow ArduPilot Plane 4.7 (the SITL binary in the Docker image). The SRS uses older names;
they map as: ARSPD_FBW_MIN/MAX -> AIRSPEED_MIN/MAX, TRIM_ARSPD_CM (cm/s) -> AIRSPEED_CRUISE (m/s),
RLL2SRV_P/I/D/FF -> RLL_RATE_P/I/D/FF, PTCH2SRV_* -> PTCH_RATE_* (the *2SRV_TCONST names remain).

Gain design (all at the cruise speed, which becomes SCALING_SPEED so ArduPilot's speed scaler is 1):
* Roll feed-forward = steady-state aileron per unit roll rate = -L_p / L_delta_a, with
  L_delta_a = q S b Cl_delta_a / Ixx (SRS) and K_ff = -L_p the roll-damping rate. Pitch likewise from
  M_delta_e = q S c Cm_delta_e / Iyy, including the alpha change a steady pull-up needs.
  ArduPilot's rate-loop output is +-45 "degrees" for full surface throw, so FF[1/(deg/s)] =
  deflection-per-rate * 45 / max_deflection_deg.
* Rate P places the closed-loop rate pole at w = max(5 rad/s, 1.5 |L_p|): P = (w + L_p) / L_delta_a, so
  it scales inversely with the control-power-to-inertia ratio. In a steady hold the angle loop acts like
  an angle PI controller with proportional gain (FF + P) / tau and integral gain I / tau, so
  I = (FF + P) / (3 tau) puts the PI zero at a third of the angle bandwidth: it removes trim and
  speed-change (ramp) disturbances without adding overshoot. D = P * servo lag, capped so the D path's
  high-frequency loop gain D x control power stays below D_LOOP_GAIN_MAX (a fast bare roll mode, from a light roll
  inertia, would otherwise ring the 50 Hz rate loop).
* QuadPlane rate P = w_q * Ixx / (2 L_arm T_max) (SRS: proportional to Ixx / (L_arm T_max)); the
  factor 2 is ArduPilot's normalised X-frame mix (4 motors x 0.5 factor).
* V-tail: ArduPilot mixes elevator and rudder into the two ruddervator outputs (SERVOn_FUNCTION 79/80), each output
  = MIXING_GAIN x (elevator +- rudder). A full elevator demand therefore moves both panels MIXING_GAIN of their throw,
  so the pitch gains use the mixed control power MIXING_GAIN x (Cm_L + Cm_R) over the ruddervator throw. ArduPilot
  writes no yaw rate gains for any layout here (its yaw damper stays at the defaults, as on the tractor), so the mixed
  yaw power MIXING_GAIN x |Cn_L - Cn_R| has no gain to set. Each panel's SERVOn_REVERSED is chosen from its own
  measured pitch sign so a nose-up demand gives a nose-up moment through the bridge sign.
* Propulsion (spec 6.6): Q_M_THST_EXPO is the least-squares fit of ArduPilot's curve T/Tmax = (1-e) u + e u^2 to the
  lift propulsor's static thrust curve, and Q_M_THST_HOVER = W / sum(Tmax) with Tmax that propulsor at full throttle.
  TRIM_THROTTLE is the lowest throttle at which the cruise propulsor's thrust meets the cruise drag.
* Battery failsafes: BATT_CRT_VOLT = the chemistry's loaded minimum cell voltage x the series count (the
  end-of-reserve voltage the matching checked the sagged points at), BATT_LOW_VOLT = BATT_LOW_VOLT_MARGIN x that.
  ArduPilot compares them against the raw (loaded) voltage (BATT_FS_VOLTSRC 0). They belong in the hardware file;
  SITL keeps BATT_MONITOR 0 (the JSON backend reports no battery), so they never trigger there.
* QuadPlane thrust voltage compensation: Q_M_BAT_VOLT_MAX = series x the charged cell voltage, Q_M_BAT_VOLT_MIN =
  series x the loaded minimum cell voltage (ArduPilot recommends ~4.2 V and ~3.3 V per cell; 0 disables). ArduPilot
  scales the lift-motor output by the measured voltage between them; with no battery reading (SITL, BATT_MONITOR 0)
  the compensation stays off (lift_max = 1), matching the unsagged SITL plant.
"""

import math
from pathlib import Path
from typing import Final, Mapping, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.schemas.state import SizingOutput
from src.tools.database.packs import loaded_min_voltage_v
from src.tools.flight_control.avionics_params import avionics_comments, avionics_params, sitl_avionics_overrides
from src.tools.flight_control.control_channels import (ELEVATOR_SURFACE, LIFT_MOTOR_SERVOS, MIXING_GAIN,  # noqa: F401
                                                       RUDDERVATOR_SURFACES,
                                                       STEERING_SURFACE, THROTTLE_SERVO, THROTTLE_SERVO_FUNCTION,
                                                       ControlChannel, servo_outputs)
from src.tools.flight_control.flight_model import (ROTOR_TORQUE_PER_THRUST_DIAMETER, SERVO_TIME_CONSTANT_S,
                                                   FlightModel, transition_time_s)
from src.tools.flight_control import roll_step
from src.tools.flight_control.propulsion_plant import charged_cell_voltage_v, pack_series

ParamSet = dict[str, float]

AP_FULL_SCALE_DEG: Final[float] = 45.0  # rate-controller output for full surface deflection
STALL_TO_MIN_AIRSPEED: Final[float] = 1.25  # SRS
NE_TO_MAX_AIRSPEED: Final[float] = 0.85  # SRS
ASSIST_TO_STALL: Final[float] = 1.15  # SRS Q_ASSIST_SPEED
ROTATE_TO_STALL: Final[float] = 1.1  # take-off rotation speed
ANGLE_TIME_CONSTANT_S: Final[float] = 0.35  # RLL2SRV/PTCH2SRV_TCONST
RATE_BANDWIDTH_RAD_S: Final[float] = 5.0  # minimum closed-loop rate bandwidth, ~1/(4 servo lags)
RATE_BANDWIDTH_TO_DAMPING: Final[float] = 1.5  # rate pole at 1.5x the axis's natural damping rate
FF_BOUNDS: Final[tuple[float, float]] = (0.15, 1.5)  # SRS clamp on RLL/PTCH feed-forward
P_FLOOR_TO_FF: Final[float] = 0.25  # minimum rate P as a fraction of FF (ArduPilot defaults ~0.23)
# Rate D's high-frequency loop gain D_phys x control power (D = P x servo lag gives 0.5 |L_p| x servo lag), at most.
# Anchored on the reference tractors, which fly the hot corner cleanly: G1 roll 0.728, G2 0.626 (G1 ~3 % under the
# cap); the V-tail kit's light roll inertia (|L_p| ~ 80 1/s) gives ~2.0 and rings the rate loop at ~13 Hz. A value
# derived with more headroom (e.g. from the servo bandwidth, 1/lag = 20 rad/s) would cap G1 itself, changing the
# reference tractors' gains: that shows as a golden params change (tests/data/golden/propulsion_matching/*/params.json).
D_LOOP_GAIN_MAX: Final[float] = 0.75
INTEGRAL_CORNER_FRACTION: Final[float] = 1.0 / 3.0  # PI zero at 1/3 of the angle-loop bandwidth 1/tau
Q_BANDWIDTH_MAX_RAD_S: Final[float] = 18.0
Q_BANDWIDTH_LAG_FACTOR: Final[float] = 0.4  # rate bandwidth <= 0.4 / motor lag
Q_YAW_BANDWIDTH_FRACTION: Final[float] = 0.25
Q_D_TO_P: Final[float] = 0.015
Q_YAW_I_TO_P: Final[float] = 0.1
Q_RATE_P_BOUNDS: Final[tuple[float, float]] = (0.01, 1.0)
Q_ACCEL_AUTHORITY: Final[float] = 0.25  # fraction of the full differential-thrust angular acceleration
Q_ACCEL_BOUNDS_CDEG: Final[tuple[float, float]] = (3_000.0, 180_000.0)
Q_HOVER_BOUNDS: Final[tuple[float, float]] = (0.125, 0.6875)  # ArduPilot Q_M_THST_HOVER range
MOTOR_SPIN_MIN: Final[float] = 0.15  # Q_M_SPIN_MIN / MAX; the SITL plant uses the same mapping
MOTOR_SPIN_MAX: Final[float] = 0.95
TRIM_THROTTLE_BOUNDS: Final[tuple[float, float]] = (10.0, 90.0)
ROLL_LIMIT_DEG: Final[float] = 45.0
PITCH_LIMIT_MAX_DEG: Final[float] = 20.0
PITCH_LIMIT_MIN_DEG: Final[float] = -20.0
ELECTRIC_CRITICAL_TO_LOW: Final[float] = 0.5  # BATT_CRT_MAH = half the low-battery reserve
HYBRID_BUFFER_LOW_FRACTION: Final[float] = 0.30  # hybrid: keep enough buffer for a VTOL landing
HYBRID_BUFFER_CRITICAL_FRACTION: Final[float] = 0.15
MAH_PER_AH: Final[float] = 1000.0
BATT_LOW_VOLT_MARGIN: Final[float] = 1.05  # low-voltage failsafe 5 % above the end-of-reserve loaded voltage
BATT_FS_VOLTSRC_RAW: Final[int] = 0  # failsafe on the raw (loaded) voltage, which the loaded minimum describes
VOLT_DIGITS: Final[int] = 2
EXPO_DIGITS: Final[int] = 3
SITL_TAKEOFF_ALT_M: Final[float] = 60.0
QUAD_SERVO_NUMBERS: Final[tuple[int, ...]] = LIFT_MOTOR_SERVOS  # outputs reserved for lift motors 1-4
QUAD_MOTOR_FIRST_FUNCTION: Final[int] = 33
QUAD_SERVO_FUNCTIONS: Final[dict[str, int]] = {
    f"SERVO{servo}_FUNCTION": QUAD_MOTOR_FIRST_FUNCTION + i for i, servo in enumerate(QUAD_SERVO_NUMBERS)}


class ParamGenerationError(ValueError):
    """The flight model gives an inconsistent envelope (e.g. cruise below the minimum airspeed)."""


def _to_ap_units(deflection_per_rate: float, max_deflection_rad: float) -> float:
    return deflection_per_rate * AP_FULL_SCALE_DEG / math.degrees(max_deflection_rad)


def _rate_gains(prefix: str, ff_phys: float, damping: float, control_power: float, max_defl: float,
                gain_scale: float) -> ParamSet:
    """FF/P/I/D for one fixed-wing axis. damping (1/s, <0) and control_power (rad/s^2 per rad).
    gain_scale multiplies P and I; D follows it down but never rises above its model value: on the high-control-power
    corner a raised D drives a ~13 Hz rate-loop oscillation through the 50 Hz loop and the servo lag."""
    lo, hi = FF_BOUNDS
    ff: float = min(max(_to_ap_units(ff_phys, max_defl), lo), hi)
    bandwidth: float = max(RATE_BANDWIDTH_RAD_S, RATE_BANDWIDTH_TO_DAMPING * abs(damping))
    p_phys: float = (bandwidth + damping) / control_power
    p: float = max(_to_ap_units(p_phys, max_defl), P_FLOOR_TO_FF * ff)
    i: float = (ff + p) * INTEGRAL_CORNER_FRACTION / ANGLE_TIME_CONSTANT_S
    d_cap: float = _to_ap_units(D_LOOP_GAIN_MAX / control_power, max_defl)  # D_phys x control power <= the max
    d: float = min(min(gain_scale, 1.0) * p * SERVO_TIME_CONSTANT_S, d_cap)
    return {f"{prefix}_FF": ff, f"{prefix}_P": gain_scale * p, f"{prefix}_I": gain_scale * i, f"{prefix}_D": d}


def _ruddervators(model: FlightModel) -> Optional[tuple[ControlChannel, ControlChannel]]:
    """The (left, right) ruddervator channels of a V-tail, else None."""
    by_name: dict[str, ControlChannel] = {c.surface: c for c in model.channels}
    if not all(name in by_name for name in RUDDERVATOR_SURFACES):
        return None
    left, right = (by_name[name] for name in RUDDERVATOR_SURFACES)
    return left, right


def pitch_effector(model: FlightModel) -> tuple[float, float]:
    """(Cm per rad of an equivalent elevator, its full-scale deflection in rad) behind ArduPilot's pitch output: the
    elevator, or a V-tail's ruddervator pair through the mixer (MIXING_GAIN x (Cm_L + Cm_R) over the panel throw)."""
    by_name: dict[str, ControlChannel] = {c.surface: c for c in model.channels}
    if ELEVATOR_SURFACE in by_name:
        return model.aero.cm_delta_e, by_name[ELEVATOR_SURFACE].max_deflection_rad
    panels = _ruddervators(model)
    if panels is None:
        missing: list[str] = [n for n in (ELEVATOR_SURFACE, *RUDDERVATOR_SURFACES) if n not in by_name]
        raise ParamGenerationError(f"pitch rate gains need an elevator or a ruddervator pair; missing {missing}")
    left, right = panels
    return (MIXING_GAIN * (left.derivatives.cm + right.derivatives.cm),
            min(left.max_deflection_rad, right.max_deflection_rad))


def roll_ff_factor(model: FlightModel, gain_scale: float = 1.0) -> float:
    """The cut the written RLL_RATE_FF takes (`roll_step.ff_factor`), at this gain scale."""
    full = fixed_wing_gains(model, gain_scale, roll_ff=1.0)
    gains = roll_step.RollGains(full["RLL_RATE_FF"], full["RLL_RATE_P"], full["RLL_RATE_I"])
    return roll_step.ff_factor(model, gains, AP_FULL_SCALE_DEG)


def fixed_wing_gains(model: FlightModel, gain_scale: float = 1.0, roll_ff: Optional[float] = None) -> ParamSet:
    """The rate gains of both axes; RLL_RATE_FF cut by `roll_ff`, by default `roll_ff_factor`'s."""
    a, v = model.aero, model.v_cruise_ms
    qs: float = model.dynamic_pressure(v) * model.wing_area_m2
    b, c = model.wingspan_m, model.reference_chord_m  # the MAC (`aero_coefficients.REFERENCE_CHORD_BASIS`)
    max_defl: dict[str, float] = {c.surface: c.max_deflection_rad for c in model.channels}  # the JSBSim limits
    if "aileron" not in max_defl:
        raise ParamGenerationError("roll rate gains need an aileron channel")
    cm_pitch, max_pitch_defl = pitch_effector(model)
    l_da: float = qs * b * a.cl_delta_a / model.ixx_kgm2
    l_p: float = qs * b**2 * a.cl_p / (2 * v * model.ixx_kgm2)
    m_de: float = abs(qs * c * cm_pitch / model.iyy_kgm2)
    m_q: float = qs * c**2 * a.cm_q / (2 * v * model.iyy_kgm2)
    alpha_per_q: float = model.mass_kg * v / (qs * a.cl_alpha)  # steady pull-up: dn = V q / g
    ff_pitch: float = abs((a.cm_alpha * alpha_per_q + a.cm_q * c / (2 * v)) / cm_pitch)
    gains: ParamSet = {"RLL2SRV_TCONST": ANGLE_TIME_CONSTANT_S, "PTCH2SRV_TCONST": ANGLE_TIME_CONSTANT_S}
    gains |= _rate_gains("RLL_RATE", -l_p / l_da, l_p, l_da, max_defl["aileron"], gain_scale)
    gains |= _rate_gains("PTCH_RATE", ff_pitch, m_q, m_de, max_pitch_defl, gain_scale)
    if roll_ff is None:
        roll_ff = roll_step.ff_factor(model, roll_step.RollGains(gains["RLL_RATE_FF"], gains["RLL_RATE_P"],
                                                                 gains["RLL_RATE_I"]), AP_FULL_SCALE_DEG)
    return gains | {"RLL_RATE_FF": roll_ff * gains["RLL_RATE_FF"]}


def ruddervator_params(model: FlightModel) -> ParamSet:
    """V-tail mixing: MIXING_GAIN, and each panel's SERVOn_REVERSED chosen so a nose-up (positive) ArduPilot output
    gives a nose-up moment: PWM above trim deflects the panel by bridge_sign, which pitches by bridge_sign x Cm.
    Records from VSPAERO are normalised to trailing edge down (Cm < 0), so with the -1 bridge signs they always give 0;
    the rule stays as a guard for records built any other way (hand-built or a changed convention). Empty for a layout
    without ruddervators."""
    panels = _ruddervators(model)
    if panels is None:
        return {}
    params: ParamSet = {"MIXING_GAIN": MIXING_GAIN}
    for panel in panels:
        nose_up_without_reversal: bool = panel.bridge_sign * panel.derivatives.cm > 0
        params[f"SERVO{panel.servo}_REVERSED"] = 0 if nose_up_without_reversal else 1
    return params


def fit_thrust_expo(throttles: Sequence[float], thrust_fraction: Sequence[float]) -> float:
    """Least-squares e in ArduPilot's T/Tmax = (1-e) u + e u^2 over the samples, clamped to [0, 1]. The model is
    linear in e: y - u = e (u^2 - u)."""
    if len(throttles) != len(thrust_fraction):
        raise ValueError(f"{len(throttles)} throttles but {len(thrust_fraction)} thrust fractions")
    basis: list[float] = [u * u - u for u in throttles]
    denominator: float = sum(b * b for b in basis)
    if denominator <= 0.0:
        raise ValueError("the thrust expo needs at least one throttle strictly between 0 and 1")
    expo: float = sum(b * (y - u) for b, u, y in zip(basis, throttles, thrust_fraction)) / denominator
    return min(max(expo, 0.0), 1.0)


def lift_thrust_expo(model: FlightModel) -> float:
    """Q_M_THST_EXPO fitted to the lift propulsor's static thrust curve."""
    return round(fit_thrust_expo(*model.lift_thrust_fractions()), EXPO_DIGITS)


def hover_throttle(model: FlightModel) -> float:
    """Q_M_THST_HOVER is in ArduPilot's linearised-thrust units (MOT_THST_EXPO is applied afterwards),
    so it is simply the hover thrust fraction W / sum(T_max)."""
    fraction: float = model.weight_n / sum(r.max_thrust_n for r in model.lift_rotors)
    lo, hi = Q_HOVER_BOUNDS
    return min(max(fraction, lo), hi)


def _q_axis(name: str, inertia: float, torque_per_unit: float, bandwidth: float, gain_scale: float) -> ParamSet:
    lo, hi = Q_RATE_P_BOUNDS
    p: float = min(max(gain_scale * bandwidth * inertia / torque_per_unit, lo), hi)  # clamp after scaling
    accel_cdeg: float = Q_ACCEL_AUTHORITY * torque_per_unit / inertia * math.degrees(1) * 100
    a_lo, a_hi = Q_ACCEL_BOUNDS_CDEG
    is_yaw: bool = name == "YAW"
    gains: ParamSet = {f"Q_A_RAT_{name}_P": p, f"Q_A_RAT_{name}_I": p * (Q_YAW_I_TO_P if is_yaw else 1.0),
                       f"Q_A_RAT_{name}_D": 0.0 if is_yaw else p * Q_D_TO_P}
    gains[f"Q_A_ACC_{name[0]}_MAX"] = min(max(accel_cdeg, a_lo), a_hi)
    return gains


def quadplane_params(model: FlightModel, gain_scale: float = 1.0) -> ParamSet:
    rotors = model.lift_rotors
    t_max: float = rotors[0].max_thrust_n
    arm_roll: float = sum(abs(r.y_m) for r in rotors) / len(rotors)
    arm_pitch: float = sum(abs(r.x_m - model.x_cg_m) for r in rotors) / len(rotors)
    yaw_arm: float = ROTOR_TORQUE_PER_THRUST_DIAMETER * rotors[0].diameter_m
    bandwidth: float = min(Q_BANDWIDTH_MAX_RAD_S, Q_BANDWIDTH_LAG_FACTOR / model.lift_motor_lag_s)
    params: ParamSet = {
        "Q_ENABLE": 1, "Q_FRAME_CLASS": 1, "Q_FRAME_TYPE": 1,
        "Q_ASSIST_SPEED": round(ASSIST_TO_STALL * model.v_stall_ms, 1),
        "Q_TRANSITION_MS": int(round(1000 * transition_time_s(model))),
        "Q_M_THST_EXPO": lift_thrust_expo(model), "Q_M_THST_HOVER": round(hover_throttle(model), 4),
        "Q_M_SPIN_MIN": MOTOR_SPIN_MIN, "Q_M_SPIN_MAX": MOTOR_SPIN_MAX, **QUAD_SERVO_FUNCTIONS,
    }
    params |= _q_axis("RLL", model.ixx_kgm2, 2 * arm_roll * t_max, bandwidth, gain_scale)
    params |= _q_axis("PIT", model.iyy_kgm2, 2 * arm_pitch * t_max, bandwidth, gain_scale)
    params |= _q_axis("YAW", model.izz_kgm2, 2 * yaw_arm * t_max, Q_YAW_BANDWIDTH_FRACTION * bandwidth, gain_scale)
    return params


def envelope_params(model: FlightModel) -> ParamSet:
    a_min: float = round(STALL_TO_MIN_AIRSPEED * model.v_stall_ms, 1)
    a_max: float = round(NE_TO_MAX_AIRSPEED * model.v_ne_ms, 1)
    if not a_min < model.v_cruise_ms < a_max:
        raise ParamGenerationError(f"cruise {model.v_cruise_ms} m/s outside [{a_min}, {a_max}] (1.25 Vs, 0.85 VNE)")
    trim_pct: float = 100 * trim_throttle(model)
    lo, hi = TRIM_THROTTLE_BOUNDS
    params: ParamSet = {
        "AIRSPEED_MIN": a_min, "AIRSPEED_MAX": a_max, "AIRSPEED_CRUISE": round(model.v_cruise_ms, 1),
        "AIRSPEED_STALL": round(model.v_stall_ms, 1), "SCALING_SPEED": round(model.v_cruise_ms, 1),
        "TRIM_THROTTLE": int(round(min(max(trim_pct, lo), hi))), "THR_MAX": 100,
        "ROLL_LIMIT_DEG": ROLL_LIMIT_DEG, "PTCH_LIM_MAX_DEG": PITCH_LIMIT_MAX_DEG,
        "PTCH_LIM_MIN_DEG": PITCH_LIMIT_MIN_DEG, **fw_servo_functions(model),
    }
    if model.launch != "hand":  # a hand-launched aircraft has no take-off roll to configure
        params |= {"TKOFF_ROTATE_SPD": round(ROTATE_TO_STALL * model.v_stall_ms, 1), "TKOFF_THR_MAX": 100}
    return params


def trim_throttle(model: FlightModel) -> float:
    """The lowest cruise throttle (0..1) whose thrust meets the drag at the cruise speed."""
    speed: float = model.v_cruise_ms
    drag: float = model.drag_n(speed, model.cruise_lift_coefficient(speed))
    throttle: Optional[float] = model.cruise_throttle_for(drag, speed)
    if throttle is None:
        raise ParamGenerationError(f"the cruise propeller cannot reach the {speed} m/s cruise: {drag:.1f} N drag, "
                                   f"{model.cruise_thrust_n(1.0, speed):.1f} N at full throttle")
    return throttle


def fw_servo_functions(model: FlightModel) -> ParamSet:
    """SERVOn_FUNCTION for every surface channel plus the cruise throttle, in servo order. Every output number
    must be unique across the surfaces, the throttle and, only when the model has lift motors, the QuadPlane motor
    outputs 5-8, or one function would silently overwrite another."""
    reserved: tuple[int, ...] = QUAD_SERVO_NUMBERS if model.is_quadplane else ()
    servos: list[int] = [*(c.servo for c in model.channels), THROTTLE_SERVO, *reserved]
    clashes: list[int] = sorted({servo for servo in servos if servos.count(servo) > 1})
    if clashes:
        raise ValueError(f"servo output(s) {clashes} are assigned to more than one function")
    functions: dict[int, int] = {c.servo: c.servo_function for c in model.channels}
    if not model.pod.is_round:  # each moving half has its own servo there, and each servo its own output
        surfaces = [c.surface for c in model.channels if c.surface != STEERING_SURFACE]
        functions |= dict(servo_outputs(surfaces, model.is_quadplane, model.gear.kind != "none").values())
    functions[THROTTLE_SERVO] = THROTTLE_SERVO_FUNCTION
    return {f"SERVO{servo}_FUNCTION": functions[servo] for servo in sorted(functions)}


def battery_params(sizing: SizingOutput, bom: SelectedBOM, is_quadplane: bool) -> ParamSet:
    capacity_mah: float = bom.battery.capacity_wh / bom.battery.voltage_v * MAH_PER_AH
    if sizing.propulsion_type == "series_hybrid":
        low, critical = HYBRID_BUFFER_LOW_FRACTION, HYBRID_BUFFER_CRITICAL_FRACTION
    else:
        low, critical = sizing.energy_reserve_fraction, ELECTRIC_CRITICAL_TO_LOW * sizing.energy_reserve_fraction
    critical_v: float = loaded_min_voltage_v(bom.battery.chemistry, pack_series(bom.battery))
    return {"BATT_MONITOR": 4, "BATT_CAPACITY": int(round(capacity_mah)),
            "BATT_LOW_MAH": int(round(low * capacity_mah)), "BATT_CRT_MAH": int(round(critical * capacity_mah)),
            "BATT_LOW_VOLT": round(BATT_LOW_VOLT_MARGIN * critical_v, VOLT_DIGITS),
            "BATT_CRT_VOLT": round(critical_v, VOLT_DIGITS), "BATT_FS_VOLTSRC": BATT_FS_VOLTSRC_RAW,
            "BATT_FS_LOW_ACT": 1,  # RTL
            "BATT_FS_CRT_ACT": 4 if is_quadplane else 2}  # QLand / Land


def quadplane_battery_params(bom: SelectedBOM) -> ParamSet:
    """Q_M_BAT_VOLT_MAX / MIN: the lift motors' thrust voltage compensation spans the charged and the end-of-reserve
    loaded pack voltage."""
    series: int = pack_series(bom.battery)
    return {"Q_M_BAT_VOLT_MAX": round(series * charged_cell_voltage_v(bom.battery), VOLT_DIGITS),
            "Q_M_BAT_VOLT_MIN": round(loaded_min_voltage_v(bom.battery.chemistry, series), VOLT_DIGITS)}


def generate_params(model: FlightModel, sizing: SizingOutput, bom: SelectedBOM, gain_scale: float = 1.0) -> ParamSet:
    """Complete vehicle parameter set. gain_scale multiplies the rate P/I gains (SITL damping retry); the fixed-wing
    rate D is only ever scaled down."""
    if gain_scale <= 0:
        raise ParamGenerationError(f"gain_scale must be positive, got {gain_scale}")
    params: ParamSet = envelope_params(model) | fixed_wing_gains(model, gain_scale) | ruddervator_params(model)
    if model.is_quadplane:
        params |= quadplane_params(model, gain_scale) | quadplane_battery_params(bom)
    return params | battery_params(sizing, bom, model.is_quadplane) | avionics_params(sizing.avionics_set)


def hardware_notes(sizing: SizingOutput) -> tuple[str, ...]:
    """Builder-facing header lines of the parameter file (what the parameters cannot say)."""
    return avionics_comments(sizing.avionics_set)


def sitl_overrides() -> ParamSet:
    """Simulation-only settings layered on top of the vehicle file (never part of ardupilot.param)."""
    rc: ParamSet = {}
    for ch in range(1, 5):  # RC sticks and surface servos calibrated to the bridge's 1000-2000 us map
        trim: int = 1000 if ch == 3 else 1500
        rc |= {f"RC{ch}_MIN": 1000, f"RC{ch}_MAX": 2000, f"RC{ch}_TRIM": trim,
               f"SERVO{ch}_MIN": 1000, f"SERVO{ch}_MAX": 2000, f"SERVO{ch}_TRIM": trim}
    return rc | {
        "BATT_MONITOR": 0,  # the JSON physics backend reports no battery
        **sitl_avionics_overrides(),  # hardware ARSPD/GPS/CAN/serial/RC settings back to the SITL defaults
        "THR_FAILSAFE": 0, "RC_OVERRIDE_TIME": -1, "FS_GCS_ENABL": 0,
        "LOG_DISARMED": 0, "TKOFF_ALT": SITL_TAKEOFF_ALT_M,
        "GCS_PID_MASK": 3,  # stream roll+pitch PID_TUNING for the report
        "STAB_PITCH_DOWN": 0,  # FBWA stick maps exactly onto the pitch demand during the doublets
        "FLTMODE_CH": 16,  # park the RC mode switch on an unused channel; the GCS commands modes
        "STICK_MIXING": 0,  # the AUTO gust leg ignores the (centred) sticks: the response is the autopilot's alone
    }


def _format(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.6g}"


def write_param_file(params: Mapping[str, float], path: Path, header: Optional[str] = None) -> Path:
    """MAVProxy/SITL format ("NAME VALUE"), sorted for reproducible diffs."""
    bad: list[str] = [name for name, value in params.items() if not math.isfinite(value)]
    if bad:
        raise ParamGenerationError(f"non-finite parameter values: {bad}")
    lines: list[str] = [f"# {line}" for line in (header or "").splitlines()]
    lines += [f"{name} {_format(value)}" for name, value in sorted(params.items())]
    path.write_text("\n".join(lines) + "\n")
    return path


def read_param_file(path: Path) -> ParamSet:
    params: ParamSet = {}
    for raw in path.read_text().splitlines():
        line: str = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name, value = line.replace(",", " ").split()[:2]
        params[name] = float(value)
    return params
