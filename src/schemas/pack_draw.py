"""What a battery pack must give a mission (Task 13j): the draw segments it is sized on, the reserve and the peak. A
schema-level leaf, so sizing, the matcher and the closure can carry it on their records."""

import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.units import WH_TO_J

PositiveW = Annotated[float, Field(gt=0)]
NonNegativeJ = Annotated[float, Field(ge=0)]


class PackDraw(BaseModel):
    """`segments`: each mission segment's (average electrical power W, energy J) drawn from the pack, in flight order;
    the delivered-energy factor of each is taken at its own current (`delivered_energy.rated_wh_needed`). `reserve`:
    the share of the energy the pack DELIVERS that is kept unused (the 20 % landing reserve, or a hybrid buffer's SoC
    floor). `peak_power_w`: the installed peak the pack's current ceiling must carry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segments: tuple[tuple[PositiveW, NonNegativeJ], ...] = Field(..., min_length=1)
    reserve: float = Field(..., ge=0.0, lt=1.0)
    peak_power_w: PositiveW

    @model_validator(mode="after")
    def _finite(self) -> "PackDraw":
        values = [v for segment in self.segments for v in segment] + [self.peak_power_w]
        if not all(math.isfinite(v) for v in values) or self.energy_j <= 0.0:
            raise ValueError(f"a pack draw needs finite segments with some energy, got {self.segments!r}")
        return self

    @property
    def energy_j(self) -> float:
        """The energy the segments take, without the reserve."""
        return sum(energy for _, energy in self.segments)

    @property
    def delivered_j(self) -> float:
        """The energy the pack must deliver under load, the reserve included."""
        return self.energy_j / (1.0 - self.reserve)

    @property
    def delivered_wh(self) -> float:
        return self.delivered_j / WH_TO_J

    @property
    def highest_power_w(self) -> float:
        """The power the strings' current must carry: the peak, or a segment above it."""
        return max(self.peak_power_w, max(power for power, _ in self.segments))

    @classmethod
    def single(cls, power_w: float, energy_j: float, reserve: float) -> "PackDraw":
        """One segment at `power_w` (a hybrid buffer, sized on its peak deficit), the peak at the same power."""
        return cls(segments=((power_w, energy_j),), reserve=reserve, peak_power_w=power_w)
