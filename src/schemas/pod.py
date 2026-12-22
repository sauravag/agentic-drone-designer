"""The pod's shape as saved in a run (SI). `tools/sizing/pod_record.py` turns it into the `PodShape` the tools read."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveFinite = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class PodRecord(BaseModel):
    """The pod's full section (width, height, corner radius) and its length. A round pod has equal sides and a corner
    radius of half of them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width_m: PositiveFinite
    height_m: PositiveFinite
    corner_radius_m: PositiveFinite
    length_m: PositiveFinite

    @model_validator(mode="after")
    def _corner_fits_the_section(self) -> "PodRecord":
        if self.corner_radius_m > 0.5 * min(self.width_m, self.height_m):
            raise ValueError(f"corner radius {self.corner_radius_m} m is more than half the pod's smaller side "
                             f"({self.width_m} x {self.height_m} m)")
        return self
