"""The requirements sheet's payload rules (payload placement, moved out of `presenters` unchanged at the gust-flutter
master merge to keep presenters under the UI module line limit): a named payload model drops a stated sensor type,
and the plain-language note that says so, and the payload caption. Dependency-free (no CAD stack); `presenters` re-exports them."""

from typing import Any, Final, Mapping, Optional

from src.schemas.requirements import CUSTOM_PAYLOAD
from src.schemas.retired_payloads import retired_payload_note
from src.ui.form_choices import UNSTATED

PAYLOAD_CAPTION: Final[str] = ("Masses and powers are datasheet values (typical power). NextVision masses are "
                                "probably the bare camera, so add your mount if it's separate.")
SENSOR_DROPPED_NOTE: Final[str] = ("The sensor type was ignored: a named payload brings its own sensor and mount. "
                                   "Choose Custom payload to set the sensor type yourself.")


def is_custom_sheet(values: Mapping[str, Any]) -> bool:
    """A sheet that omits the payload model gets the schema default (Custom)."""
    return values.get("payload_model", CUSTOM_PAYLOAD) == CUSTOM_PAYLOAD


def dropped_sensor_note(values: Mapping[str, Any]) -> Optional[str]:
    """The plain-language note when a stated sensor type is dropped because a named payload model is chosen."""
    stated: Any = values.get("payload_sensor_type")
    dropped = None if stated in (None, UNSTATED) or is_custom_sheet(values) else SENSOR_DROPPED_NOTE
    return retired_payload_note(values) or dropped  # the removed LiDAR: read as an unstated Custom payload
