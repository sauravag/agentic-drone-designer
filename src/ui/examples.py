"""Example missions: presets for the web form and the reference designs used by the test suite."""

from typing import Final

from src.schemas.fpv_requirements import FpvRequirements
from src.schemas.requirements import OperationalRequirements

G1_ELECTRIC_FW: Final = OperationalRequirements(
    mission_name="G1 electric fixed-wing", payload_mass_kg=1.0, payload_power_w=15.0, endurance_hours=2.0,
    combat_radius_km=15.0, cruise_speed_ms=18.0, service_ceiling_m=500.0, max_stall_speed_ms=13.0,
    runway_available=True,
)
# SRS fixes payload (3 kg) and endurance (3 h); the remaining inputs describe a short-range mission.
# With a 20 km radius / 1000 m ceiling the same aircraft sizes to ~26 kg (Group 3).
G2_ELECTRIC_VTOL: Final = OperationalRequirements(
    mission_name="G2 electric quadplane", payload_mass_kg=3.0, payload_power_w=30.0, endurance_hours=3.0,
    combat_radius_km=10.0, cruise_speed_ms=22.0, service_ceiling_m=500.0, max_stall_speed_ms=16.0,
    runway_available=False, propulsion_type="electric",
)
G3_HYBRID_VTOL: Final = OperationalRequirements(
    mission_name="G3 hybrid quadplane", payload_mass_kg=20.0, payload_power_w=300.0, endurance_hours=12.0,
    combat_radius_km=150.0, cruise_speed_ms=40.0, service_ceiling_m=4000.0, max_stall_speed_ms=25.0,
    runway_available=False,
)

VTAIL_PUSHER: Final[str] = "single_boom_vtail_pusher"


def _variant(base: OperationalRequirements, **changes: object) -> OperationalRequirements:
    """`base` with `changes`, validated (model_copy would skip the layout and launch checks)."""
    return OperationalRequirements.model_validate({**base.model_dump(), **changes})


# The G1 and G2 missions flown on the single-boom V-tail pusher (fixed-wing off a runway; electric quadplane).
G1_VTAIL_PUSHER_FW: Final = _variant(G1_ELECTRIC_FW, mission_name="G1 V-tail pusher fixed-wing",
                                     airframe_layout=VTAIL_PUSHER)
G2_VTAIL_PUSHER_VTOL: Final = _variant(G2_ELECTRIC_VTOL, mission_name="G2 V-tail pusher quadplane",
                                       airframe_layout=VTAIL_PUSHER)
# The G1 mission thrown by hand: no runway and no VTOL. The hand launch caps the stall speed (topology.py), so the
# wing is larger than the runway G1's.
G1_HAND_LAUNCH: Final = _variant(G1_ELECTRIC_FW, mission_name="G1 hand-launched fixed-wing", runway_available=False,
                                 launch_method="hand")
# The hand launch with an EPP foam wing and tail on a carbon spar (spec 6.8). User decisions: the V-tail pusher (a
# tractor's chin bumper cannot pass the nose-in check with the motor at the nose) and a lighter mission, 0.5 kg for
# 1 h (the 1 kg / 2 h mission does not close with an honestly sized spar). The payload is a named catalogue EO/IR
# gimbal (NextVision Raptor, 0.64 kg datasheet, 85 mm wide): a named model carries the designer's 0.5 kg into the BOM,
# where a Custom 0.5 kg would be matched up to the next heavier generic sensor class (0.8 kg). The closer-mass SIYI
# UniPod MT11 (141.5 mm wide) is refused by the crutch side-rail check (R28) in this pod.
EPP_PAYLOAD_MODEL: Final[str] = "NextVision Raptor"
G1_EPP_HAND: Final = _variant(G1_HAND_LAUNCH, mission_name="G1 hand-launched EPP fixed-wing", wing_material="epp",
                              airframe_layout=VTAIL_PUSHER, payload_model=EPP_PAYLOAD_MODEL, payload_mass_kg=0.5,
                              endurance_hours=1.0)

EXAMPLE_MISSIONS: Final[dict[str, OperationalRequirements]] = {
    "G1 electric fixed-wing (reference)": G1_ELECTRIC_FW,
    "G2 electric quadplane (reference)": G2_ELECTRIC_VTOL,
    "G3 hybrid quadplane (reference, experimental)": G3_HYBRID_VTOL,
    "G1 V-tail pusher fixed-wing (reference)": G1_VTAIL_PUSHER_FW,
    "G2 V-tail pusher quadplane (reference)": G2_VTAIL_PUSHER_VTOL,
    "G1 hand-launched fixed-wing (reference)": G1_HAND_LAUNCH,
    "G1 hand-launched EPP fixed-wing (reference)": G1_EPP_HAND,
}

# The step-1 FPV reference (ruling FR-28: 7 in only; a 5-inch freestyle has no calibrated propeller). The scout's
# flight time has no sourced default, so 5.0 min is a reference-design input chosen by the controller, not a user
# decision (tests/reference_designs.py FPV_REFERENCE_BASIS);
# the thrust-to-weight minimum is the sourced scout default (3.0).
FPV_SCOUT_FLIGHT_TIME_MIN: Final[float] = 5.0
FPV7_SCOUT: Final = FpvRequirements(
    mission_name="FPV 7-inch scout", fpv_profile="scout", prop_size_in=7, flight_time_min=FPV_SCOUT_FLIGHT_TIME_MIN)
