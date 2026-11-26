"""The EPP (foam wing) kit path (spec 6.5). `build_kit` dispatches here with one branch (ruling E2), so the built-up
path stays untouched.

Wing spar: exactly the spar sizing booked. Both build the selection's inputs with `epp_mass.wing_spar_inputs` from
the same numbers (the kit from the `SizingOutput`) and call the shared `structures.spar_tube.epp_wing_spar`: strength
with the aerodynamic torque (R24/R25, R30), the foam depth bound (telescoping down where a uniform tube does not fit
the outer panel) and the tube-alone stiffness checks (R43/R44). There is never a D-box on EPP; when no stock spar
passes, there is no kit, with the reason. The joint, insertion (R14) and anti-rotation pin (R31) are the kit's, as
for a built-up wing: the plywood root rib stays at the joint and carries the pin and bolt; it is the panel's only rib.
"""
import dataclasses
from typing import Final

from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import EPP_WING
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import WING_Z_FRACTION, AircraftLayout, fuselage_radius_at
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.tubes import KitUnavailable, SparPlan, check_insertion, joint_y_m, pin_for_load
from src.tools.fabrication.wing_parts import PIN_CHORD_FRACTION, socket_axis_m
from src.tools.sizing.epp_mass import wing_spar_inputs
from src.tools.sizing.errors import SparTubeError
from src.tools.structures.spar_tube import MM_PER_M, WingSparInputs, epp_wing_spar, wing_spar_mass_kg

JOINT_MATCH_TOL_M: Final[float] = 1e-6  # sizing's spar joint and the layout's must be the same station


def is_epp(sizing: SizingOutput) -> bool:
    return sizing.wing_material == EPP_WING


def kit_wing_spar_inputs(sizing: SizingOutput, settings: FabricationSettings) -> WingSparInputs:
    """The spar-selection inputs of a sized design, built as sizing built them (so the selection is the same)."""
    if sizing.v_cruise_ms is None:
        raise KitUnavailable("the design has no cruise speed (it predates the wing stiffness checks); "
                             "re-run it to build a kit")
    return wing_spar_inputs(sizing.mtow_kg, sizing.wing_area_m2, sizing.wingspan_m, sizing.aspect_ratio,
                            sizing.fuselage_diameter_m, sizing.v_cruise_ms, sizing.airfoil,
                            v_stall_ms=sizing.v_stall_ms, v_loiter_ms=sizing.v_loiter_ms, settings=settings)


def layout_joint_y_m(layout: AircraftLayout) -> float:
    """Where the spar meets the skin at wing height in the layout (`build_kit.kit_spar_plan`'s joint)."""
    radius = fuselage_radius_at(layout, socket_axis_m(layout, 0.0)[0])
    return joint_y_m(radius, WING_Z_FRACTION * layout.fuselage_diameter_m)


def _checked_joint(wing: WingSparInputs, layout: AircraftLayout) -> None:
    joint = layout_joint_y_m(layout)
    if abs(wing.joint_y_m - joint) > JOINT_MATCH_TOL_M:
        raise KitUnavailable(f"EPP wing: the spar joint sizing booked (y = {wing.joint_y_m * MM_PER_M:.1f} mm) is "
                             f"not the layout's (y = {joint * MM_PER_M:.1f} mm): the pod is not at full width "
                             f"at the wing")


def epp_spar_plan(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> SparPlan:
    """The EPP wing spar plan: the shared selection's members and socket with the tube-alone stiffness report (no
    D-box), the R14 insertion check, the R31 pin at its chordwise arm from the spar, and the plywood root rib as the
    only rib station. Refused readably (`KitUnavailable`, naming the check) when no stock spar passes."""
    wing = kit_wing_spar_inputs(sizing, settings)
    _checked_joint(wing, layout)
    try:
        spar = epp_wing_spar(wing, settings)
    except SparTubeError as exc:
        raise KitUnavailable(f"EPP wing: {exc}") from exc
    check_insertion(wing.joint_y_m, spar.plan.segments[0].tube, settings)
    arm = (PIN_CHORD_FRACTION - SPAR_CHORD_STATION) * layout.wing.chord_at(wing.joint_y_m)
    pin = pin_for_load(spar.root_torque_nm / arm, settings)
    return dataclasses.replace(spar.plan, pin=pin, rib_stations_m=(wing.joint_y_m,))


def spar_mass_kg(spar: SparPlan, settings: FabricationSettings) -> float:
    """Carbon mass of the EPP wing spar as cut (both panels' members and sockets): what sizing books."""
    return wing_spar_mass_kg(spar, settings)
