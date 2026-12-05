"""FPV reference rows (spec section 10): commercial frames and builds, maker thrust tables and practice defaults.

Each row is a SourcedRow, so every figure on it names a dated https source (see `check_figures_sourced`).
"""

from typing import ClassVar, Final, Literal, Optional

from pydantic import Field

from src.schemas.fpv_components import FPV_PART_MASS_LIMIT_KG, SourcedRow
from src.schemas.fpv_requirements import PROP_SIZES_IN, FpvProfile
from src.schemas.requirements import HAND_LAUNCH_MTOW_CEILING_KG
from src.units import G0, G_TO_KG

MIN_PROP_SIZE_IN: Final[int] = min(PROP_SIZES_IN)
MAX_PROP_SIZE_IN: Final[int] = max(PROP_SIZES_IN)


class CommercialFrame(SourcedRow):
    """A frame on sale: its mass stands in for the airframe at that propeller size."""

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset({"id", "name", "vendor", "sources"})

    id: Optional[int] = None
    name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    prop_size_in: int = Field(ge=MIN_PROP_SIZE_IN, le=MAX_PROP_SIZE_IN)
    mass_kg: float = Field(gt=0.0, le=FPV_PART_MASS_LIMIT_KG)
    wheelbase_mm: Optional[float] = Field(default=None, gt=0.0)
    arm_thickness_mm: Optional[float] = Field(default=None, gt=0.0)


class CommercialBuild(SourcedRow):
    """A complete quad on sale, with its stated all-up weight."""

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset({"name", "vendor", "sources"})

    name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    category: Literal["freestyle", "long_range"]
    prop_size_in: int = Field(ge=MIN_PROP_SIZE_IN, le=MAX_PROP_SIZE_IN)
    all_up_weight_kg: float = Field(gt=0.0, le=HAND_LAUNCH_MTOW_CEILING_KG)  # Group 1 ceiling: catches gram leaks
    pack_name: Optional[str] = None


class ThrustTableRow(SourcedRow):
    """One line of a maker's static thrust table for a motor and propeller pair."""

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset({"motor_name", "propeller_name", "sources"})

    motor_name: str = Field(min_length=1)
    propeller_name: str = Field(min_length=1)
    voltage_v: Optional[float] = Field(default=None, gt=0.0)
    throttle: float = Field(gt=0.0, le=1.0)
    thrust_g: float = Field(gt=0.0)
    current_a: Optional[float] = Field(default=None, gt=0.0)
    rpm: Optional[float] = Field(default=None, gt=0.0)  # the maker's measured speed (ruling FR-27)

    @property
    def thrust_n(self) -> float:
        return self.thrust_g * G_TO_KG * G0


class PracticeDefault(SourcedRow):
    """A profile default for a requirement the user left unset, taken from published practice."""

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset({"profile", "field", "sources"})

    profile: FpvProfile
    field: Literal["thrust_to_weight_min", "flight_time_min"]
    value: float = Field(gt=0.0)
