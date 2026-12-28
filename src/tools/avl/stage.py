"""The AVL step of the CAD stage: once, on the balanced layout, whether or not its kit is ready.

It needs only what every CAD stage produces, kit or no kit: the balanced layout (wing station, tail, pod), the packed
mass properties (mass, CG with its height, inertias), sizing's wing area, CL_max and cruise speed, and VSPAERO's CD0. It
runs in the flight model's air (sea level), as the SITL plant flies. Without the AVL binary (outside the Docker image)
it returns None and logs why; the flight model then says its rate and cross derivatives are formula estimates. Any
surprise in the AVL session itself raises `AvlRunError`: a design is never given a derivative AVL did not produce.
"""

import logging
import math
from pathlib import Path
from typing import Final, Optional

from src.schemas.aero_check import AsbVlmRates
from src.schemas.avl import AvlResult
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.aero_cad.asb_vlm import VLM_CHORDWISE_PANELS, VLM_SPANWISE_PANELS, VlmModel, vlm_rates_at_cl
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.mass_properties import MassProperties, body_inertia
from src.tools.aero_cad.stability import ReferenceGeometry, fuselage_cm_alpha_per_rad
from src.tools.aero_cad.tail_trim import tail_trim
from src.tools.avl.model import AvlInputs, AvlMass, is_v_tail
from src.tools.avl.run import AvlRunInputs, avl_available, run_avl, trim_requests
from src.tools.avl.session import AvlRunError
from src.tools.flight_control.control_channels import ELEVATOR_MAX_RAD, MIXING_GAIN, RUDDERVATOR_MAX_RAD
from src.tools.sizing.aero_model import air_properties

logger = logging.getLogger(__name__)

AVL_DIR: Final[str] = "avl"
FLIGHT_MODEL_ALTITUDE_M: Final[float] = 0.0  # the flight model's air (`flight_model.SITL_ALTITUDE_M`)
NOT_RUN_NOTE: Final[str] = "AVL has not run (it is installed only in the Docker image)"


def avl_inputs(sizing: SizingOutput, layout: AircraftLayout, aero: AeroStabilityOutput, mass: MassProperties,
               cruise_speed_ms: float) -> AvlRunInputs:
    ixx, iyy, izz, ixz = body_inertia(mass)
    trim = tail_trim(sizing, layout)
    wing = layout.wing
    ref = ReferenceGeometry(sizing.wing_area_m2, wing.mac_m, 2.0 * wing.semi_span_m, wing.x_ac_m)
    rho, _ = air_properties(FLIGHT_MODEL_ALTITUDE_M)
    model = AvlInputs(layout=layout, wing_area_m2=sizing.wing_area_m2, cd0=aero.cd0,
                      mass=AvlMass(mass.mass_kg, mass.cg_m[0], mass.cg_m[2], ixx, iyy, izz, ixz), rho_kgm3=rho,
                      tail_nose_down_deg=0.0 if trim is None else trim.nose_down_deg)
    return AvlRunInputs(model=model, cruise_speed_ms=cruise_speed_ms, cl_max=sizing.cl_max,
                        pod_cm_alpha_per_rad=fuselage_cm_alpha_per_rad(layout, ref),
                        pitch_travel_deg=pitch_travel_deg(is_v_tail(layout)))


def pitch_travel_deg(v_tail: bool) -> float:
    """What a full pitch command moves the pitch surface: the elevator's throw, or a ruddervator's throw times
    ArduPilot's V-tail mix (`control_channels`; the parameter file writes that mix)."""
    if v_tail:
        return math.degrees(MIXING_GAIN * RUDDERVATOR_MAX_RAD)
    return math.degrees(ELEVATOR_MAX_RAD)


def avl_after_cad(sizing: SizingOutput, layout: AircraftLayout, aero: AeroStabilityOutput, mass: MassProperties,
                  out_dir: Path) -> Optional[AvlResult]:
    """The design's AVL record, its files in `<out_dir>/avl/`; None without AVL (outside the Docker image). Inside it,
    a sizing record without a cruise speed raises `AvlRunError` (fix round 1): AVL is there and must run."""
    if not avl_available():
        logger.warning("[Tool] avl: %s; the flight model's rate and cross derivatives are formula estimates",
                       NOT_RUN_NOTE)
        return None
    if sizing.v_cruise_ms is None:
        raise AvlRunError("the sizing record has no cruise speed, so AVL cannot trim the cruise point")
    result = run_avl(avl_inputs(sizing, layout, aero, mass, sizing.v_cruise_ms), out_dir / AVL_DIR)
    logger.info("[Tool] avl: three trims in %.1f s", result.seconds)
    return result


def vlm_rates_record(inputs: AvlRunInputs) -> AsbVlmRates:
    """AeroSandbox's lattice on the AVL model's own inputs (`AsbVlmRates`): the layout's surfaces with the tail-trim
    incidence, the wing area, MAC and span, the as-built CG as the reference, at AVL's cruise point (its speed and the
    as-built CL in the flight model's air, `trim_requests`)."""
    m = inputs.model
    wing = m.layout.wing
    cruise = trim_requests(inputs)[0]
    model = VlmModel(wing=wing, tails=m.layout.tail_surfaces, wing_airfoil=m.layout.airfoil, sref_m2=m.wing_area_m2,
                     cref_m=wing.mac_m, bref_m=2.0 * wing.semi_span_m, x_ref_m=m.mass.x_cg_m, z_ref_m=m.mass.z_cg_m,
                     tail_nose_down_deg=m.tail_nose_down_deg)
    rates = vlm_rates_at_cl(model, cruise.speed_ms, FLIGHT_MODEL_ALTITUDE_M, cruise.cl)
    return AsbVlmRates(alpha_deg=rates.alpha_deg, cl=cruise.cl, cl_p=rates.cl_p, cm_q=rates.cm_q, cl_r=rates.cl_r,
                       cn_p=rates.cn_p, cl_beta=rates.cl_beta, chordwise_panels=VLM_CHORDWISE_PANELS,
                       spanwise_panels=VLM_SPANWISE_PANELS)


def vlm_after_cad(sizing: SizingOutput, layout: AircraftLayout, aero: AeroStabilityOutput,
                  mass: MassProperties) -> Optional[AsbVlmRates]:
    """Without AVL (outside the Docker image), the lattice's rate terms for the flight model (Task 13r); None when AVL
    is installed (it gives them) or the record has no cruise speed to fly them at."""
    if avl_available() or sizing.v_cruise_ms is None:
        return None
    record = vlm_rates_record(avl_inputs(sizing, layout, aero, mass, sizing.v_cruise_ms))
    logger.info("[Tool] asb_vlm: AVL absent; Cl_p, Cm_q, Cl_r, Cn_p and Cl_beta from AeroSandbox's lattice")
    return record
