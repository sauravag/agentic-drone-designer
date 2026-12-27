"""What a converged design asks of the COTS matcher (`component_needs`): its powers, energies and masses in SI, and
the part names sizing already chose (the matched set, the booked pack, the named avionics). Moved out of
`mission_solver` unchanged (Task 6e fix round 1); `mission_solver` re-exports `component_needs`."""

from typing import Optional

from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import ComponentNeeds
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import CUSTOM_PAYLOAD, OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.sizing.topology import VTOL_ROTOR_COUNT


def component_needs(sizing: SizingOutput, req: OperationalRequirements) -> ComponentNeeds:
    """Translate a converged design into SI hardware requirements for the COTS matcher."""
    is_quad: bool = sizing.airframe_topology == "quadplane_vtol"
    is_hybrid: bool = sizing.propulsion_type == "series_hybrid"
    match: Optional[PropulsionMatch] = sizing.propulsion_match
    return ComponentNeeds(
        cruise_power_w=sizing.cruise_motor_power_w,
        battery_energy_j=sizing.battery_energy_j,
        battery_peak_power_w=sizing.battery_peak_power_w,
        battery_draw=sizing.battery_draw,
        battery_chemistry=req.battery_chemistry or ("lipo" if is_hybrid else None),  # a hybrid buffer: LiPo
        battery_box_m=sizing.battery_box_m,
        payload_mass_kg=sizing.payload_mass_kg,  # the booked mass, so a Custom re-match is idempotent
        vtol_thrust_per_motor_n=sizing.vtol_thrust_per_motor_n if is_quad else None,
        vtol_motor_count=VTOL_ROTOR_COUNT,
        generator_power_w=sizing.generator_power_w if is_hybrid else None,
        generator_booked_kg=sizing.empty_mass_breakdown.get("generator") if is_hybrid else None,
        flight_controller=req.flight_controller,
        companion_computer=req.companion_computer,
        payload_model=req.payload_model,
        # A named model carries the designer's power; Custom keeps matching by mass alone, as before.
        payload_power_w=None if req.payload_model == CUSTOM_PAYLOAD else req.payload_power_w,
        payload_booked_power_w=req.payload_power_w if req.payload_model == CUSTOM_PAYLOAD else None,
        payload_stated_sensor_type=req.payload_sensor_type if req.payload_model == CUSTOM_PAYLOAD else None,
        **{**_matched_names(match, is_quad), **_pack_names(sizing)},  # the booked pack's cell wins
        **_avionics_names(sizing.avionics_set),
    )


def _pack_names(sizing: SizingOutput) -> dict[str, object]:
    """The cell and series of the pack sizing booked (kit-fix 5.1); a record sized before the pack loop keeps the
    match's (from `_matched_names`)."""
    if sizing.battery_cell_name is None or sizing.battery_series is None:
        return {}
    return {"cell_name": sizing.battery_cell_name, "battery_series": sizing.battery_series}


def _avionics_names(avionics: Optional[AvionicsSet]) -> dict[str, object]:
    """The ComponentNeeds names of the named avionics sizing chose (none for a record sized before them)."""
    if avionics is None:
        return {}
    return {"gps_name": avionics.gps.name, "airspeed_sensor_name": avionics.airspeed.name if avionics.airspeed else None,
            "power_module_name": avionics.power_module.name, "rc_receiver_name": avionics.receiver.name,
            "telemetry_link_name": avionics.telemetry.name, "avionics_notes": avionics.budget_notes}


def _matched_names(match: Optional[PropulsionMatch], is_quad: bool) -> dict[str, object]:
    """The ComponentNeeds part names of the matched set (none for a record sized before matching)."""
    if match is None:
        return {}
    lift: dict[str, object] = ({"vtol_motor_name": match.lift_motor, "vtol_propeller_name": match.lift_rotor,
                                "vtol_esc_name": match.lift_esc} if is_quad else {})
    return {"cruise_motor_name": match.cruise_motor, "cruise_propeller_name": match.cruise_propeller,
            "cruise_esc_name": match.cruise_esc, "cell_name": match.cell_name, "battery_series": match.series,
            **lift}
