"""The payload sizing books: a named model at its datasheet mass and power, a Custom payload at the generic
sensor class its requested mass rounds up to. Sizing and the parts list then carry the same part."""

from src.schemas.components import Payload
from src.schemas.payload_catalog import payload_spec
from src.schemas.requirements import OperationalRequirements
from src.tools.database.matcher import lightest_generic_payload
from src.tools.database.seed_data import catalog_rows

__all__ = ["booked_payload", "sizing_requirements"]


def booked_payload(req: OperationalRequirements) -> Payload:
    """The payload sizing books. A named model is its catalogue row unchanged (the designer's edited mass or power
    is not used); Custom is the lightest generic class at or above the requested mass, with no power cap and no
    sensor-type filter, exactly the rule the parts list applies. Raises ComponentNotFoundError when no class is
    that heavy."""
    spec: Payload | None = payload_spec(req.payload_model)
    if spec is not None:
        return spec
    return lightest_generic_payload(catalog_rows("payloads"), req.payload_mass_kg, None, None)


def sizing_requirements(req: OperationalRequirements, payload: Payload) -> OperationalRequirements:
    """`req` with the booked part's mass and power, which is what sizing designs with."""
    return req.model_copy(update={"payload_mass_kg": payload.mass_kg, "payload_power_w": payload.power_w})
