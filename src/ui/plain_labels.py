"""Plain words for the UI: the form's field labels, the words for every select whose values are identifiers, and the
one map of change labels the edit panel, the Closest fixes, the history and the option cards share (ruling U-16).
The report keeps `ChangeSet.describe`'s own labels (`src.schemas.changes.FIELD_LABELS`).
"""
from typing import Any, Final, get_args

from src.schemas.changes import FIELD_LABELS as REPORT_LABELS
from src.schemas.changes import RequirementChanges
from src.ui.form_choices import UNSTATED
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS, LAYOUT_LABELS, WING_MATERIAL_LABELS

AUTO: Final[str] = "auto"
FIELD_LABELS: Final[dict[str, str]] = {
    "mission_name": "Mission name",
    "group_constraint": "Size class (US DoD group)",
    "propulsion_type": "Propulsion",
    "battery_chemistry": "Battery chemistry",
    "airframe_topology": "Airframe",
    "airframe_layout": "Airframe layout",
    "payload_model": "Payload",
    "payload_sensor_type": "Sensor type (Custom payload)",
    "payload_mass_kg": "Payload mass (kg)",
    "payload_power_w": "Payload power (W)",
    "endurance_hours": "Endurance (h)",
    "combat_radius_km": "Range: radius from base (km)",
    "ground_antenna_height_m": "Ground antenna height (m)",
    "airspeed_sensor_fitted": "Airspeed sensor fitted",
    "cruise_speed_ms": "Cruise speed (m/s)",
    "service_ceiling_m": "Service ceiling (m)",
    "max_stall_speed_ms": "Max stall speed at take-off (m/s)",
    "design_wind_ms": "Design headwind (m/s)",
    "takeoff_altitude_m": "Take-off altitude (m)",
    "isa_temperature_offset_c": "Day temperature vs standard (°C)",
    "runway_available": "Runway available", "launch_method": "Launch",
    "wing_material": "Wing material",
    "hand_launch_max_mtow_kg": "Max take-off mass for a hand launch (kg)",
    "hand_launch_max_stall_speed_ms": "Max stall speed for a hand launch (m/s)",
    "flight_controller": "Flight controller",
    "companion_computer": "Jetson companion computer",
}
FLIGHT_CONTROLLER_NAMES: Final[dict[str, str]] = {
    CUBE_ORANGE_PLUS: "Cube Orange+", ARK_JETSON_PAB: "ARK Jetson PAB (Orin NX 16 GB)",
}
AIRFRAME_WORDS: Final[dict[str, str]] = {"fixed_wing": "fixed-wing", "quadplane_vtol": "quadplane"}
LAUNCH_WORDS: Final[dict[str, str]] = {"runway": "runway take-off", "hand": "hand launch",
                                       "vertical": "vertical take-off"}
PROPULSION_ASKED: Final[dict[str, str]] = {"electric": "electric", "series_hybrid": "series hybrid"}
CHEMISTRY_WORDS: Final[dict[str, str]] = {"li_ion": "Li-ion cells", "lipo": "LiPo", "lipo_hv": "high-voltage LiPo",
                                          "semi_solid": "semi-solid-state"}
# The mount each sensor type implies (src.schemas.payload_mount.SENSOR_MOUNTS), in words
SENSOR_TYPE_WORDS: Final[dict[str, str]] = {
    UNSTATED: "Not stated: inside the pod, looking down (default)",
    "eo": "EO camera (outside, chin turret)",
    "eo_ir": "EO/IR gimbal (outside, chin turret)",
    "sar": "SAR radar (inside)",
    "multispectral": "Multispectral imager (inside, belly window)",
    "hyperspectral": "Hyperspectral imager (inside, belly window)",
    "sigint": "SIGINT receiver (inside)",
    "comms_relay": "Communications relay (inside)",
}
# Plain words for every select whose values are identifiers (the form and the review / edit panels share them).
CHOICE_LABELS: Final[dict[str, dict[str, str]]] = {
    "airframe_layout": LAYOUT_LABELS, "wing_material": WING_MATERIAL_LABELS,
    "flight_controller": FLIGHT_CONTROLLER_NAMES, "payload_sensor_type": SENSOR_TYPE_WORDS,
    "propulsion_type": {AUTO: AUTO, **PROPULSION_ASKED},
    "battery_chemistry": {AUTO: AUTO, **CHEMISTRY_WORDS},
    "airframe_topology": {AUTO: AUTO, **AIRFRAME_WORDS},
    "launch_method": {AUTO: AUTO, **LAUNCH_WORDS},
}
# A change's field labels: the form's renamed label where the form has the field, else the change's own label
CHANGE_LABELS: Final[dict[str, str]] = {name: FIELD_LABELS.get(name, label) for name, label in REPORT_LABELS.items()}
# The size classes a change may set (the Literal of RequirementChanges.group_constraint)
GROUPS: Final[tuple[int, ...]] = get_args(next(
    arg for arg in get_args(RequirementChanges.model_fields["group_constraint"].annotation) if get_args(arg)))
# A change's values in plain words: the choice words, and the size class as "auto" / "Group n"
CHANGE_WORDS: Final[dict[str, dict[Any, str]]] = {
    **CHOICE_LABELS, "group_constraint": {None: AUTO, **{group: f"Group {group}" for group in GROUPS}},
    "battery_chemistry": {None: AUTO, **CHEMISTRY_WORDS},
}


def choice_label(field: str, value: Any) -> str:
    """A selectbox option as plain words (the form's own labels), falling back to the value."""
    if field == "group_constraint":
        return AUTO if value == AUTO else f"Group {value}"
    return str(CHOICE_LABELS.get(field, {}).get(value, value))
