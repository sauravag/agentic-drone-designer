"""BOM cost estimate records (spec §5): one line per BOM item, its sources, and the totals.

Never a figure without a source: a line either carries both figures, a basis and at least one price-list source ref,
or no figures at all ("no estimate"). No dependencies beyond pydantic and the standard library.
"""

import datetime as dt
from typing import Any, Final, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

CostBasis = Literal["exact", "comparables", "kit"]
CostGroup = Literal["propulsion", "energy", "avionics", "payload", "airframe", "wiring", "ground"]
CAUTION_FLAG_PREFIX: Final[str] = "price note: "  # the head of a cost flag naming a price-row caution
BASIS_NOTE: Final[str] = (
    "One aircraft, retail USD, excluding shipping, tax, labour, tooling, certification and spares; the ground kit is "
    "listed separately; the RC transmitter is the operator's own."
)


class PriceSource(BaseModel):
    """A price-list row a line was priced from; `ref` is `file:line` in data/prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    product: str = Field(min_length=1)
    price_usd: float = Field(gt=0)
    unit_qty: float = Field(gt=0)
    source_url: str = Field(min_length=1)
    retrieved: dt.date


class CostLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1)
    item: str = Field(min_length=1)
    group: CostGroup
    quantity: float = Field(gt=0)
    unit: str = Field(min_length=1)
    cost_low_usd: Optional[float] = Field(default=None, ge=0)
    cost_high_usd: Optional[float] = Field(default=None, ge=0)
    cost_basis: Optional[CostBasis] = None
    cost_sources: tuple[str, ...] = ()
    cost_flags: tuple[str, ...] = ()
    bom_field: Optional[str] = None
    # A source row warns the reader off its figure (rules.row_is_cautioned). The parts-list marker reads this field.
    price_caution: bool = False
    # Why an unpriced line has no estimate, in plain words (ruling L-1); None on a priced line and on records saved
    # before the field.
    no_estimate_reason: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _legacy_price_caution(cls, data: Any) -> Any:
        """A record saved before the field: derive it once from its flags (the only place flag text is read)."""
        if not isinstance(data, dict) or "price_caution" in data:
            return data
        flags = data.get("cost_flags") or ()
        return {**data, "price_caution": any(str(f).startswith(CAUTION_FLAG_PREFIX) for f in flags)}

    @model_validator(mode="after")
    def _figures_are_sourced(self) -> "CostLine":
        low, high = self.cost_low_usd, self.cost_high_usd
        if (low is None) != (high is None):
            raise ValueError("a line carries both cost figures or neither")
        if low is None or high is None:
            return self
        if low > high:
            raise ValueError(f"cost_low_usd {low} exceeds cost_high_usd {high}")
        if self.cost_basis is None:
            raise ValueError("a priced line needs a cost_basis")
        if not self.cost_sources:
            raise ValueError("a priced line needs at least one source")
        return self

    @property
    def is_priced(self) -> bool:
        return self.cost_low_usd is not None


class CostTotals(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    air_vehicle_low_usd: float = Field(ge=0)
    air_vehicle_high_usd: float = Field(ge=0)
    ground_kit_low_usd: float = Field(ge=0)
    ground_kit_high_usd: float = Field(ge=0)
    lines_not_priced: int = Field(ge=0)
    excludes_airframe: bool
    # Ground lines without a figure (ruling C-19): with no ground line at all the ground kit is "none"; with this
    # above 0 it is "no estimate", never $0. Those lines are also in `lines_not_priced`. Default: snapshots written
    # before the field load.
    ground_kit_not_priced: int = Field(default=0, ge=0)
    oldest_price: Optional[dt.date] = None
    newest_price: Optional[dt.date] = None

    @model_validator(mode="after")
    def _ordered(self) -> "CostTotals":
        if self.air_vehicle_low_usd > self.air_vehicle_high_usd or self.ground_kit_low_usd > self.ground_kit_high_usd:
            raise ValueError("a total's low figure exceeds its high figure")
        return self


class CostEstimate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    format_version: Literal[1] = 1
    lines: tuple[CostLine, ...]
    totals: CostTotals
    sources: tuple[PriceSource, ...]
    basis_note: str = BASIS_NOTE
    # Inputs the estimate could not read (ruling C-18): their lines say "not estimated" and each warning joins the
    # run warnings. Default: snapshots written before the field load.
    warnings: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _sources_resolve(self) -> "CostEstimate":
        known = {s.ref for s in self.sources}
        missing = sorted({ref for line in self.lines for ref in line.cost_sources} - known)
        if missing:
            raise ValueError(f"line source refs not in sources: {', '.join(missing)}")
        return self
