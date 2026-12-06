"""The payload sizing books. A named catalogue model is booked at its datasheet mass and power; a Custom payload is
booked at exactly the mass and power the designer stated (the generic sensor class the parts list shows for it is a
size and power reference only and never changes sizing)."""

from typing import Optional

from src.schemas.components import Payload
from src.schemas.payload_catalog import payload_spec
from src.schemas.requirements import OperationalRequirements

__all__ = ["booked_payload", "sizing_requirements"]


def booked_payload(req: OperationalRequirements) -> Optional[Payload]:
    """The catalogue row a named model is booked at (the designer's edited mass or power is not used). None for
    Custom: its stated mass and power are booked as they are."""
    return payload_spec(req.payload_model)


def sizing_requirements(req: OperationalRequirements, payload: Optional[Payload]) -> OperationalRequirements:
    """`req` with the booked part's mass and power, which is what sizing designs with. Custom (None) is unchanged."""
    if payload is None:
        return req
    return req.model_copy(update={"payload_mass_kg": payload.mass_kg, "payload_power_w": payload.power_w})
