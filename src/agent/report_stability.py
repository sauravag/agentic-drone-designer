"""The design report's stability section (Task 13m): the flight model's derivatives with their sources, AVL's trim
travel and natural-motions notes, and the roll gain sensitivity. Plain markdown; every figure comes from the tools."""

from typing import Final, Optional

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, SizingOutput
from src.tools.aero_cad.stability import cruise_lift_coefficient
from src.tools.avl.model import AVL_POD_BASIS, MESH_BASIS
from src.tools.flight_control.aero_coefficients import (CL_DELTA_A_BASIS, CN_DELTA_A_BASIS, FORMULA_ESTIMATE_NOTE,
                                                        REFERENCE_CHORD_BASIS, AeroCoefficients, aero_coefficients,
                                                        estimate_note)
from src.tools.flight_control.stability_notes import (MIL_BASIS, natural_motions_note, roll_ff_note,
                                                      roll_sensitivity_lines, trim_travel_note)
from src.tools.sizing.aero_model import air_properties

SECTION_STABILITY: Final[str] = "Stability and control (flight model)"
NO_MOTIONS_WITHOUT_BOM: Final[str] = (
    "None worked out: this report has no parts list, and the natural motions need its cruise propeller for the slope "
    "of the thrust with speed")
DERIVATIVE_NAMES: Final[dict[str, str]] = {
    "cl_alpha": "CLα", "cm_alpha": "Cmα", "cl_q": "CLq", "cm_q": "Cmq", "cy_beta": "CYβ", "cl_beta": "Clβ",
    "cn_beta": "Cnβ", "cl_p": "Clp", "cl_r": "Clr", "cn_p": "Cnp", "cn_r": "Cnr", "cy_p": "CYp", "cy_r": "CYr",
    "cl_delta_a": "Clδa", "cn_delta_a": "Cnδa", "cm_delta_e": "Cmδe", "cn_delta_r": "Cnδr", "cy_delta_r": "CYδr",
    "cl_delta_r": "Clδr"}


def model_coefficients(sizing: SizingOutput, aero: AeroStabilityOutput, cad: CADArtifacts,
                       cruise_speed_ms: float) -> AeroCoefficients:
    """The flight model's coefficients as `build_flight_model` forms them (sea-level air, as-built mass)."""
    rho, _ = air_properties(0.0)
    cl = cruise_lift_coefficient(cad.as_built_mass_kg, rho, cruise_speed_ms, sizing.wing_area_m2)
    return aero_coefficients(sizing, aero, cad, cl)


def derivative_rows(coefficients: AeroCoefficients) -> list[dict[str, str]]:
    return [{"Derivative": symbol, "Value (per rad, body axes)": f"{getattr(coefficients, name):.4g}",
             "Source": coefficients.source_of(name) or "?"} for name, symbol in DERIVATIVE_NAMES.items()]


def _table(rows: list[dict[str, str]]) -> str:
    head = list(rows[0])
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(r[h] for h in head) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def stability_section(sizing: Optional[SizingOutput], aero: Optional[AeroStabilityOutput], cad: Optional[CADArtifacts],
                      fcs: Optional[FCSArtifacts], cruise_speed_ms: float, bom: Optional[SelectedBOM],
                      assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS) -> list[str]:
    if sizing is None or aero is None or cad is None:
        return []
    coefficients = model_coefficients(sizing, aero, cad, cruise_speed_ms)
    s = [f"## {SECTION_STABILITY}\n"]
    if cad.avl is None:
        s.append(f"{estimate_note(coefficients) or FORMULA_ESTIMATE_NOTE}.\n")
    else:
        avl = cad.avl
        s.append(f"AVL {avl.version} (Drela and Youngren, MIT) ran once after the CAD stage, on the balanced layout "
                 f"with the as-built mass, CG (height {avl.z_cg_m * 1000:.0f} mm above the pod axis) and inertias, "
                 f"trailing-leg forces on, in {avl.seconds:.1f} s. Mesh: {MESH_BASIS}. Pod: {AVL_POD_BASIS}.\n")
    s += [_table(derivative_rows(coefficients)), f"{CL_DELTA_A_BASIS}.\n", f"{CN_DELTA_A_BASIS}.\n",
          f"{REFERENCE_CHORD_BASIS}.\n"]
    if cad.avl is not None:
        motions = (NO_MOTIONS_WITHOUT_BOM + "." if bom is None
                   else natural_motions_note(sizing, aero, cad, bom, assumptions) or "")
        s += ["### Trim travel\n", trim_travel_note(cad.avl) + "\n", "### Natural motions\n", motions + "\n",
              f"Levels: {MIL_BASIS}.\n"]
    cut = None if fcs is None else roll_ff_note(fcs.roll_ff_factor)
    if fcs is not None and (fcs.roll_sensitivity is not None or cut):
        plants = () if fcs.roll_sensitivity is None else roll_sensitivity_lines(fcs.roll_sensitivity)
        lines = [*plants, *([cut] if cut else [])]
        s += ["### Roll gain sensitivity\n", "\n".join(f"- {line}" for line in lines)
              + "\n"]
    return s
