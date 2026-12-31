"""The pod's shape and the wing's joint in it as saved in a run (SI). `tools/sizing/pod_record.py` turns them into the
`PodShape` and the `WingJoint` the tools read."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveFinite = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NOSE_MOST_SHARE = 0.8  # of the length: the tail cone starts there (`pod_shape.POD_PROFILE`)
NonNegativeFinite = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class PodRecord(BaseModel):
    """The pod's full section (width, height, corner radius), its length and its nose. A round pod has equal sides and
    a corner radius of half of them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width_m: PositiveFinite
    height_m: PositiveFinite
    corner_radius_m: PositiveFinite
    length_m: PositiveFinite
    nose_length_m: NonNegativeFinite = 0.0  # of a blunt nose; 0 is a pointed one

    @model_validator(mode="after")
    def _corner_fits_the_section(self) -> "PodRecord":
        if self.corner_radius_m > 0.5 * min(self.width_m, self.height_m):
            raise ValueError(f"corner radius {self.corner_radius_m} m is more than half the pod's smaller side "
                             f"({self.width_m} x {self.height_m} m)")
        if self.nose_length_m >= NOSE_MOST_SHARE * self.length_m:
            raise ValueError(f"a blunt nose {self.nose_length_m} m long does not fit a pod of {self.length_m} m")
        return self


class WingJointRecord(BaseModel):
    """What the wing's joint asks of a flat pod (`tools/sizing/wing_seat.WingJoint`, which explains the fields)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    socket_od_m: PositiveFinite
    wrap_length_m: PositiveFinite
    boss_m: NonNegativeFinite
    wood_over_m: NonNegativeFinite
