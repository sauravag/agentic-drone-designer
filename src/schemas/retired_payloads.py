"""Payloads removed from the catalogue, and how saved records that name them still load.

User decision 2026-12-17: "Only the LiDAR should be removed. EO and EO/IR should be kept." A saved record that names
the LiDAR (as its payload model, a Custom payload's sensor type or a parts-list row) loads as a Custom payload with no
sensor type stated, the default internal nadir box (payload_mount.UNSTATED_CUSTOM_MOUNT, the mount the LiDAR had),
and the reader says so in LIDAR_REMOVED_NOTE.
"""

import re
from typing import Any, Final, Mapping, Optional

RETIRED_SENSOR_TYPES: Final[frozenset[str]] = frozenset({"lidar"})
RETIRED_PAYLOAD_MODELS: Final[frozenset[str]] = frozenset({"LiDAR mapping unit"})
# a payload a user names with this word (whole, any case) asks for the removed sensor: "LiDAR scanner", not "Solidar"
RETIRED_WORD: Final[re.Pattern[str]] = re.compile(r"\blidar\b", re.IGNORECASE)
# The mount a retired part was built with: what its sensor type implied (payload_mount kept the same value for an
# unstated Custom payload). Spelled out here because payload_mount imports components, which imports this module.
RETIRED_PART_MOUNT: Final[str] = "internal_window"
LIDAR_REMOVED_NOTE: Final[str] = (
    "The LiDAR was removed from the payload catalogue (user decision 2026-12-17), so it is read as a Custom payload "
    "with no sensor type stated: inside the pod, looking down through a belly window.")


def names_retired_payload(text: Optional[str]) -> bool:
    """A payload model or sensor word that asks for a removed payload (any case, e.g. 'LiDAR scanner')."""
    return isinstance(text, str) and RETIRED_WORD.search(text) is not None


def requirements_name_retired(data: Mapping[str, Any]) -> bool:
    """Saved requirements whose payload model or sensor type is a removed one."""
    return (data.get("payload_model") in RETIRED_PAYLOAD_MODELS
            or data.get("payload_sensor_type") in RETIRED_SENSOR_TYPES)


def retired_payload_note(data: Mapping[str, Any]) -> Optional[str]:
    """LIDAR_REMOVED_NOTE when the requirements (or a sheet's values) name a removed payload, else None."""
    return LIDAR_REMOVED_NOTE if requirements_name_retired(data) else None


def retire_requirement_payload(data: Any) -> Any:
    """Saved requirements with a removed payload as an unstated Custom at the saved mass and power."""
    if not isinstance(data, Mapping) or not requirements_name_retired(data):
        return data
    model: dict[str, Any] = ({"payload_model": "custom"} if data.get("payload_model") in RETIRED_PAYLOAD_MODELS
                             else {})
    return {**data, "payload_sensor_type": None, **model}


def retire_part_sensor(data: Any) -> Any:
    """A saved parts-list payload of a removed sensor type: no sensor type stated. Its mount stays as saved (a record
    from before payload placement has none, and the results row reads that as such, final review I3); with no sensor
    type, `payload_mount.mount_of` derives RETIRED_PART_MOUNT, the mount it was built with."""
    if not isinstance(data, Mapping) or data.get("sensor_type") not in RETIRED_SENSOR_TYPES:
        return data
    return {**data, "sensor_type": None}


def bom_names_retired(data: Any) -> bool:
    """A saved parts list whose payload line (or booked payload) is of a removed sensor type."""
    return isinstance(data, Mapping) and any(
        isinstance(part, Mapping) and part.get("sensor_type") in RETIRED_SENSOR_TYPES
        for part in (data.get("payload"), data.get("payload_booked")))
