"""FPV quad part schemas (spec section 10): separate from the fixed-wing part types, which stay unchanged.

Every figure on a row names a dated https source: a source lists the field names it backs in `figures`, and the
row is refused if a set figure has no source or a source names a field that is not one of the row's figures.
"""

import datetime as dt
from typing import Annotated, ClassVar, Final, Iterable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.schemas.assumptions import Chemistry
from src.schemas.fpv_requirements import PROP_SIZES_IN
from src.schemas.price_list import HTTPS_PREFIX, require_not_future, require_url_prefix
from src.tools.database.catalog_variants import MAX_CELL_V
from src.tools.database.cell_voltages import LOADED_MIN_V_CELL
from src.units import INCH_TO_M

MAH_PER_AH: Final[float] = 1_000.0
# Schema bounds: they catch unit leaks (grams typed as kilograms); they are not design figures.
FPV_PART_MASS_LIMIT_KG: Final[float] = 2.0
MIN_BLADES: Final[int] = 2
MAX_BLADES: Final[int] = 4
# A propeller's size class is its diameter rounded half-up to a whole inch: class c holds [c - 0.5, c + 0.5) in,
# so an x.5 in propeller belongs to the class above (a definition, not a figure).
SIZE_CLASS_HALF_WIDTH_IN: Final[float] = 0.5
# A hub fits a shaft of its own bore diameter; the tolerance absorbs float noise only (not a fit allowance).
SHAFT_FIT_TOLERANCE_MM: Final[float] = 1e-6

StackMount = Literal["20x20", "25.5x25.5", "30.5x30.5"]
PositiveInt = Annotated[int, Field(gt=0)]

FROZEN_STRICT: Final[ConfigDict] = ConfigDict(frozen=True, extra="forbid")


class FpvSource(BaseModel):
    """One dated https page and the figures on a row that it backs."""

    model_config = FROZEN_STRICT

    url: str
    retrieved: dt.date
    figures: tuple[str, ...] = Field(min_length=1)
    note: Optional[str] = None

    @field_validator("url")
    @classmethod
    def _https(cls, value: str) -> str:
        return require_url_prefix(value, (HTTPS_PREFIX,), "url")

    @field_validator("retrieved")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        require_not_future(value)
        return value


def check_figures_sourced(model: BaseModel, figure_fields: Iterable[str]) -> None:
    """Raise ValueError unless every set figure is named by a source and every named figure is a figure field."""
    figures = tuple(figure_fields)
    named = {name for source in getattr(model, "sources") for name in source.figures}
    problems = [f"{name} has no source" for name in figures
                if getattr(model, name) is not None and name not in named]
    problems += [f"a source names {name!r}, which is not a figure of {type(model).__name__}"
                 for name in sorted(named - set(figures))]
    if problems:
        raise ValueError("; ".join(problems))


class SourcedRow(BaseModel):
    """A frozen row whose figures (every field not in NON_FIGURE_FIELDS) each name a source."""

    model_config = FROZEN_STRICT

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset({"sources"})

    sources: tuple[FpvSource, ...] = Field(min_length=1)

    @classmethod
    def figure_fields(cls) -> tuple[str, ...]:
        return tuple(name for name in cls.model_fields if name not in cls.NON_FIGURE_FIELDS)

    @model_validator(mode="after")
    def _figures_sourced(self) -> "SourcedRow":
        check_figures_sourced(self, self.figure_fields())
        return self


class FpvPart(SourcedRow):
    """A purchasable FPV part."""

    NON_FIGURE_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"id", "name", "vendor", "sources", "reference_price_usd"})

    id: Optional[int] = None
    name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    mass_kg: float = Field(gt=0.0, le=FPV_PART_MASS_LIMIT_KG)
    reference_price_usd: Optional[str] = None


class CellRangePart(FpvPart):
    """A part rated for a range of series cell counts."""

    cells_min: PositiveInt
    cells_max: PositiveInt

    @model_validator(mode="after")
    def _ordered_cells(self) -> "CellRangePart":
        if self.cells_min > self.cells_max:
            raise ValueError(f"cells_min {self.cells_min} is above cells_max {self.cells_max}")
        return self


class FpvMotor(CellRangePart):
    kv: float = Field(gt=0.0)
    rm_ohm: float = Field(gt=0.0)
    i0_a: float = Field(gt=0.0)
    max_current_a: float = Field(gt=0.0)
    max_power_w: Optional[float] = Field(default=None, gt=0.0)
    prop_sizes_in: tuple[PositiveInt, ...]  # the maker's recommended propeller sizes
    stator: str = Field(min_length=1)
    shaft_diameter_mm: float = Field(gt=0.0)
    mount_pattern: str = Field(min_length=1)


class FpvPropeller(FpvPart):
    family: str = Field(min_length=1)
    size_class_in: int = Field(ge=min(PROP_SIZES_IN), le=max(PROP_SIZES_IN))
    diameter_m: float = Field(gt=0.0)
    pitch_m: float = Field(gt=0.0)
    blades: int = Field(ge=MIN_BLADES, le=MAX_BLADES)
    hub_mount: str = Field(min_length=1)  # the maker's hub text, e.g. "5mm" or "2/1.5/2mm" (T-mount)
    hub_shaft_mm: float = Field(gt=0.0)  # the motor shaft diameter the hub fits (5.0 for M5, 1.5 for T-mount)

    @model_validator(mode="after")
    def _class_matches_diameter(self) -> "FpvPropeller":
        diameter_in = self.diameter_m / INCH_TO_M
        lower_in = self.size_class_in - SIZE_CLASS_HALF_WIDTH_IN
        if not lower_in <= diameter_in < self.size_class_in + SIZE_CLASS_HALF_WIDTH_IN:
            raise ValueError(f"a {diameter_in:.2f} in propeller is not in size class {self.size_class_in} in")
        return self


def hub_fits_shaft(propeller: FpvPropeller, motor: FpvMotor) -> bool:
    """True when the propeller's hub fits the motor's propeller shaft (ruling FR-15: M5 props on M5 shafts, T-mount
    props on T-mount shafts)."""
    return abs(propeller.hub_shaft_mm - motor.shaft_diameter_mm) <= SHAFT_FIT_TOLERANCE_MM


class FpvEsc(CellRangePart):
    continuous_current_a: float = Field(gt=0.0)  # per channel
    burst_current_a: Optional[float] = Field(default=None, gt=0.0)
    mount_pattern: StackMount


class FpvPack(FpvPart):
    chemistry: Chemistry
    series: PositiveInt
    capacity_mah: float = Field(gt=0.0)
    continuous_c: float = Field(gt=0.0)
    # The maker's burst rating and its duration, each only where the maker publishes it (ruling FR-30).
    burst_c: Optional[float] = Field(default=None, gt=0.0)
    burst_duration_s: Optional[float] = Field(default=None, gt=0.0)
    nominal_voltage_v: float = Field(gt=0.0)
    connector: str = Field(min_length=1)

    @model_validator(mode="after")
    def _burst_consistent(self) -> "FpvPack":
        if self.burst_duration_s is not None and self.burst_c is None:
            raise ValueError("burst_duration_s is set but burst_c is not")
        if self.burst_c is not None and self.burst_c < self.continuous_c:
            raise ValueError(f"burst_c {self.burst_c} is below continuous_c {self.continuous_c}")
        return self

    @property
    def max_burst_a(self) -> Optional[float]:
        """The burst current limit, or None unless the maker publishes both the burst rating and its duration (a
        burst of unstated length is not used, FR-30)."""
        if self.burst_c is None or self.burst_duration_s is None:
            return None
        return self.burst_c * self.capacity_mah / MAH_PER_AH

    @property
    def capacity_wh(self) -> float:
        return self.capacity_mah / MAH_PER_AH * self.nominal_voltage_v

    @property
    def max_continuous_a(self) -> float:
        return self.continuous_c * self.capacity_mah / MAH_PER_AH

    @property
    def charged_voltage_v(self) -> float:
        return self.series * MAX_CELL_V

    @property
    def sagged_voltage_v(self) -> float:
        return self.series * LOADED_MIN_V_CELL[self.chemistry]


class FpvFlightController(CellRangePart):
    mcu: Literal["F405", "H743"]
    ardupilot_board: str = Field(min_length=1)
    mount_pattern: StackMount
    has_analog_osd: bool
    power_w: Optional[float] = Field(default=None, gt=0.0)


class FpvGps(FpvPart):
    gnss: str = Field(min_length=1)
    has_compass: bool
    power_w: Optional[float] = Field(default=None, gt=0.0)

    @field_validator("has_compass")
    @classmethod
    def _needs_compass(cls, value: bool) -> bool:
        if not value:
            raise ValueError("an FPV GPS must carry a compass")
        return value


class FpvReceiver(FpvPart):
    protocol: Literal["ELRS"]
    band: str = Field(min_length=1)
    power_w: Optional[float] = Field(default=None, gt=0.0)


class FpvCamera(FpvPart):
    size_class: str = Field(min_length=1)
    power_w: Optional[float] = Field(default=None, gt=0.0)


class FpvVtx(FpvPart):
    power_levels_mw: tuple[PositiveInt, ...] = Field(min_length=1)
    max_level_power_w: Optional[float] = Field(default=None, gt=0.0)  # DC draw at the top power level
    antenna_connector: str = Field(min_length=1)
    mount_pattern: Optional[StackMount] = None


class FpvAntenna(FpvPart):
    connector: str = Field(min_length=1)


class FpvGoggles(FpvPart):
    receiver: str = Field(min_length=1)  # ground kit
