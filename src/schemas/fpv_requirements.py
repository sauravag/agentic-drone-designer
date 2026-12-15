"""FPV quad requirements: a parallel type to OperationalRequirements (spec section 10.2), which is not loosened.

`airframe_topology="fpv_quad"` is the record discriminator: `load_requirements` routes such a record here and every
other record to OperationalRequirements, so designs saved before the FPV phase load unchanged.
"""

from typing import Any, Final, Literal, Mapping, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.requirements import (HAND_LAUNCH_MTOW_CEILING_KG, ISA_OFFSET_MAX_C, ISA_OFFSET_MIN_C,
                                      MAX_TAKEOFF_ALTITUDE_M, MISSION_NAME_MAX_CHARS,
                                      OperationalRequirements)

FPV_QUAD: Final[str] = "fpv_quad"
FpvProfile = Literal["scout", "freestyle"]
PROP_SIZES_IN: Final[tuple[int, ...]] = (3, 4, 5, 6, 7)
PropSizeChoice = Union[Literal[3, 4, 5, 6, 7], Literal["auto"]]

# Schema bounds: they catch unit leaks (grams for kg, seconds for minutes); they are not design figures.
FPV_PAYLOAD_LIMIT_KG: Final[float] = 2.0
FPV_PAYLOAD_POWER_LIMIT_W: Final[float] = 100.0
FPV_TW_LIMIT: Final[float] = 20.0
FPV_FLIGHT_TIME_LIMIT_MIN: Final[float] = 60.0
MIN_THRUST_TO_WEIGHT: Final[float] = 1.0  # a quad must out-thrust its weight to hover (no existing T/W floor)

SCOUT_NEEDS_GPS: Final[str] = "a scout needs GPS to return home on radio loss"
WEIGHT_CAP_IS_FREESTYLE: Final[str] = "weight_cap_kg is a freestyle limit"
# The CLI `--spec` and the design agent take FPV from step 4 (spec section 8); until then they refuse it with this.
FPV_NOT_IN_AGENT: Final[str] = ("FPV quad designs are not in the design agent or the CLI yet (step 4: cost, report, "
                                "UI and agent). Step 1 runs them through the design pipeline only "
                                "(src.pipeline.run_design), to a sizing and a parts list.")


class FpvRequirements(BaseModel):
    """User requirements for an FPV quadcopter. Absent figures (None) take the profile's sourced defaults later."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mission_name: str = Field(..., min_length=1, max_length=MISSION_NAME_MAX_CHARS)
    airframe_topology: Literal["fpv_quad"] = "fpv_quad"
    fpv_profile: FpvProfile
    prop_size_in: PropSizeChoice = "auto"
    flight_time_min: Optional[float] = Field(default=None, gt=0.0, le=FPV_FLIGHT_TIME_LIMIT_MIN)
    thrust_to_weight_min: Optional[float] = Field(default=None, gt=MIN_THRUST_TO_WEIGHT, le=FPV_TW_LIMIT)
    # The Group 1 ceiling: an FPV quad never leaves Group 1.
    weight_cap_kg: Optional[float] = Field(default=None, gt=0.0, le=HAND_LAUNCH_MTOW_CEILING_KG)
    gps_fitted: Optional[bool] = None  # None: fitted on a scout, not on a freestyle quad (see resolved_gps)
    payload_mass_kg: float = Field(default=0.0, ge=0.0, le=FPV_PAYLOAD_LIMIT_KG)
    payload_power_w: float = Field(default=0.0, ge=0.0, le=FPV_PAYLOAD_POWER_LIMIT_W)
    # Take-off site, with the same bounds as OperationalRequirements.
    takeoff_altitude_m: float = Field(default=0.0, ge=0.0, le=MAX_TAKEOFF_ALTITUDE_M)
    isa_temperature_offset_c: float = Field(default=0.0, ge=ISA_OFFSET_MIN_C, le=ISA_OFFSET_MAX_C)

    @property
    def resolved_gps(self) -> bool:
        """Whether a GPS is fitted: the user's choice, else yes for a scout and no for freestyle."""
        if self.gps_fitted is not None:
            return self.gps_fitted
        return self.fpv_profile == "scout"

    @model_validator(mode="after")
    def _profile_rules(self) -> "FpvRequirements":
        if self.fpv_profile == "scout" and self.gps_fitted is False:
            raise ValueError(SCOUT_NEEDS_GPS)
        if self.fpv_profile == "scout" and self.weight_cap_kg is not None:
            raise ValueError(WEIGHT_CAP_IS_FREESTYLE)
        return self


Requirements = Union[OperationalRequirements, FpvRequirements]


def load_requirements(data: Mapping[str, Any]) -> Requirements:
    """Validate a saved or parsed requirements record, routed on its `airframe_topology` discriminator."""
    if data.get("airframe_topology") == FPV_QUAD:
        return FpvRequirements.model_validate(data)
    return OperationalRequirements.model_validate(data)
