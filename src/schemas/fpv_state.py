"""FPV sizing output (plan Task 11): a parallel type to SizingOutput (spec section 10.2), which is not loosened.

Every limit is reported with its basis ("sourced: <url> (<date>)" or "user-stated"); the notes state what is not
modelled (frame stand-in, wiring, ESC efficiency basis, the thrust-table gate, unpublished draws).
"""

from typing import Final, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.schemas.fpv_requirements import FpvProfile

# The mass breakdown's keys: motors and propellers are the four rotors' total; gps is 0 when none is fitted.
MASS_KEYS: Final[tuple[str, ...]] = ("frame", "motors", "propellers", "esc", "pack", "flight_controller", "gps",
                                     "receiver", "camera", "vtx", "antenna", "payload")


class FpvSizingOutput(BaseModel):
    """One sized FPV quad: the chosen part set at its own MTOW, its limits and their bases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    airframe_topology: Literal["fpv_quad"] = "fpv_quad"
    fpv_profile: FpvProfile
    prop_size_in: int
    mtow_kg: float = Field(gt=0.0)
    dod_group: Literal[1, 2, 3]
    mass_breakdown: dict[str, float]

    thrust_to_weight: float  # full throttle on the sagged pack
    thrust_to_weight_min: float
    thrust_to_weight_basis: str
    flight_time_min: float  # hover, after the battery reserve
    flight_time_min_required: Optional[float] = None
    flight_time_basis: Optional[str] = None
    weight_cap_kg: Optional[float] = None
    weight_cap_basis: Optional[str] = None

    hover_throttle: float
    hover_power_w: float  # four rotors' bus power in hover (ESC loss included), hotel load excluded
    hotel_power_w: float  # published draws + payload power
    full_throttle_current_a: float  # one motor, charged pack
    pack_current_a: float  # true battery current at full throttle, charged pack

    motor_name: str
    propeller_name: str
    esc_name: str
    pack_name: str
    flight_controller_name: str
    gps_name: Optional[str] = None
    receiver_name: str
    camera_name: str
    vtx_name: str
    antenna_name: str
    frame_stand_in_name: str

    notes: tuple[str, ...] = ()

    @field_validator("mass_breakdown")
    @classmethod
    def _mass_keys(cls, value: dict[str, float]) -> dict[str, float]:
        if set(value) != set(MASS_KEYS):
            raise ValueError(f"mass_breakdown keys must be {MASS_KEYS}, got {tuple(value)}")
        return value
