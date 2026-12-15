"""Where a payload sits on the airframe: derived from its sensor type unless the row states a mount."""

from typing import Final, Optional

from src.schemas.components import Payload, PayloadMount
from src.schemas.payload_catalog import payload_spec
from src.schemas.requirements import OperationalRequirements, SensorType

# Optical sensors that need a view out: eo/eo_ir hang below the fuselage; lidar and the imagers look through a
# window in the floor. RF sensors need no optical window (radomes are a spec non-goal), so they sit inside.
SENSOR_MOUNTS: Final[dict[SensorType, PayloadMount]] = {
    "eo": "external",
    "eo_ir": "external",
    "lidar": "internal_window",
    "multispectral": "internal_window",
    "hyperspectral": "internal_window",
    "sar": "internal",
    "sigint": "internal",
    "comms_relay": "internal",
}
UNSTATED_CUSTOM_MOUNT: Final[PayloadMount] = "internal_window"  # Decision 2: an internal nadir box


def mount_of(payload: Payload) -> PayloadMount:
    """The payload's stated mount, else the one its sensor type implies."""
    return payload.mount or SENSOR_MOUNTS[payload.sensor_type]


def custom_mount(stated: Optional[SensorType]) -> PayloadMount:
    """The mount of a Custom payload from the sensor type the user stated (None: an internal nadir box)."""
    return UNSTATED_CUSTOM_MOUNT if stated is None else SENSOR_MOUNTS[stated]


def requirement_mount(req: OperationalRequirements) -> PayloadMount:
    """Where the requested payload sits: a named model by its catalogue row, Custom by the stated sensor type."""
    spec: Optional[Payload] = payload_spec(req.payload_model)
    return custom_mount(req.payload_sensor_type) if spec is None else mount_of(spec)


def is_internal_mount(mount: PayloadMount) -> bool:
    return mount != "external"


def mount_has_window(mount: PayloadMount) -> bool:
    return mount == "internal_window"
