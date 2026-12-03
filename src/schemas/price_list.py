"""Price-list row models: one CSV row of `data/prices/<category>.csv`, validated field by field.

No dependencies beyond pydantic, the standard library and the leaf `src.schemas.assumptions`: must not import from
`src.tools`. The loader that reads the files and adds file/line context is `src.tools.cost.price_list`.
"""

import datetime as dt
import re
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal, Mapping, Optional, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from src.schemas.assumptions import Chemistry

PriceUnit = Literal["each", "pair", "set", "m", "m2", "sheet", "block", "kit"]  # "set": a blade/prop set (propellers.csv)
VatBasis = Literal["excl", "incl", "unknown"]  # whether the published price includes VAT (ruling C-3)
COMPARABLE_PREFIX: Final[str] = "cmp:"
DEFAULT_PRICE_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "data" / "prices"
USD: Final[str] = "USD"
USD_MATCH_TOLERANCE: Final[float] = 0.005  # half a cent: a USD row's price_original is its price_usd
HTTPS_PREFIX: Final[str] = "https://"
HTTP_PREFIXES: Final[tuple[str, str]] = (HTTPS_PREFIX, "http://")
FLOAT_TEXT: Final[re.Pattern[str]] = re.compile(r"-?\d+(\.\d+)?")  # no symbol, separator, exponent, nan/inf
INT_TEXT: Final[re.Pattern[str]] = re.compile(r"\d+")
DATE_TEXT: Final[re.Pattern[str]] = re.compile(r"\d{4}-\d{2}-\d{2}")
CURRENCY_TEXT: Final[re.Pattern[str]] = re.compile(r"[A-Z]{3}")
# Review M6: a row dated "today" by a researcher ahead of UTC (or a CI container behind it) must still load.
FUTURE_DATE_SLACK_DAYS: Final[int] = 1
COMPARABLE_KEY_PARTS: Final[int] = 3  # cmp:<category>:<slug>
# Attributes a comparable row must carry, by category (Task 2 table; electrical classes need different ones).
COMPARABLE_REQUIRED: Final[dict[str, tuple[str, ...]]] = {
    "motor": ("kv",),  # rated power is blank where the listing states none (never invented)
    "propeller": ("diameter_in", "pitch_in", "folding"),
    "esc": ("continuous_a", "max_voltage_v"),
    "cell": ("chemistry", "cell_format", "capacity_ah"),
    "pack_assembly": ("chemistry", "max_series", "continuous_a"),
    "generator": ("continuous_power_w", "fuel_type"),
    "payload": ("sensor_type",),  # mass is blank on a class row whose listing states none
    "datalink": ("rated_range_km",),
}
# Which file holds each comparable category (the category in `cmp:<category>:<slug>` must be one of these).
COMPARABLE_FILES: Final[Mapping[str, str]] = MappingProxyType({
    "motor": "motors.csv", "propeller": "propellers.csv", "esc": "escs.csv", "cell": "cells.csv",
    "pack_assembly": "pack_assembly.csv", "generator": "generators.csv", "payload": "payloads.csv",
    "datalink": "avionics.csv", "companion": "avionics.csv",
    "regulator": "electrical.csv", "dc_dc": "electrical.csv", "hv_connector": "electrical.csv",
    "current_sensor": "electrical.csv", "high_current_connector": "electrical.csv",
})


def latest_allowed_date() -> dt.date:
    """The latest date a retrieval or rate date may carry: today (UTC) plus the slack."""
    return dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=FUTURE_DATE_SLACK_DAYS)


def require_not_future(value: Optional[dt.date]) -> Optional[dt.date]:
    """Refuse a date after `latest_allowed_date()`; None passes."""
    if value is not None and value > latest_allowed_date():
        raise ValueError(f"{value} is in the future")
    return value


def require_url_prefix(value: str, prefixes: tuple[str, ...], field: str) -> str:
    """Refuse a URL that does not start with one of `prefixes`."""
    if not value.startswith(prefixes):
        raise ValueError(f"{field} must start with {' or '.join(sorted(prefixes))}")
    return value


def _base_type(annotation: Any) -> Any:
    """`Optional[float]` -> `float`; a plain annotation is returned unchanged."""
    args = [a for a in get_args(annotation) if a is not type(None)]
    return args[0] if len(args) == 1 and get_args(annotation) != args else annotation


class PriceRow(BaseModel):
    """One price-list row. `source_file` and `line` are set by the loader."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_key: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    product: str = Field(min_length=1)
    price_usd: float = Field(gt=0)
    currency_original: str
    price_original: float = Field(gt=0)
    fx_date: Optional[dt.date] = None
    source_url: str
    retrieved: dt.date
    notes: str = ""
    unit: PriceUnit
    unit_qty: float = Field(gt=0)
    vat: VatBasis
    source_file: str = ""
    line: int = 0

    @field_validator("*", mode="before")
    @classmethod
    def _strict_text_forms(cls, value: Any, info: ValidationInfo) -> Any:
        """CSV text must be a plain number / ISO date: refuse '$1,234.00', '12,5', '1e3', '02/12/2026'."""
        field = cls.model_fields[info.field_name or ""]
        kind = _base_type(field.annotation)
        patterns: dict[Any, re.Pattern[str]] = {float: FLOAT_TEXT, int: INT_TEXT, dt.date: DATE_TEXT}
        pattern = patterns.get(kind)
        if pattern is None or not isinstance(value, str) or pattern.fullmatch(value):
            return value
        raise ValueError(f"{value!r} is not a plain {kind.__name__} (no symbol, separator or other format)")

    @field_validator("source_url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        return require_url_prefix(value, HTTP_PREFIXES, "source_url")

    @field_validator("currency_original")
    @classmethod
    def _currency_code(cls, value: str) -> str:
        if not CURRENCY_TEXT.fullmatch(value):
            raise ValueError("currency_original must be a 3-letter upper-case code")
        return value

    @field_validator("retrieved", "fx_date")
    @classmethod
    def _not_future(cls, value: Optional[dt.date]) -> Optional[dt.date]:
        return require_not_future(value)

    @model_validator(mode="after")
    def _currency_rules(self) -> "PriceRow":
        if self.currency_original == USD:
            if abs(self.price_original - self.price_usd) > USD_MATCH_TOLERANCE:
                raise ValueError("price_original must equal price_usd on a USD row")
        elif self.fx_date is None:
            raise ValueError("fx_date is required on a non-USD row (rate date; rate goes in notes)")
        return self

    @model_validator(mode="after")
    def _comparable_rules(self) -> "PriceRow":
        if not self.is_comparable:
            return self
        parts = self.item_key.split(":")
        if len(parts) < COMPARABLE_KEY_PARTS or not all(parts[1:]):
            raise ValueError("item_key of a comparable must be cmp:<category>:<slug>")
        if parts[1] not in COMPARABLE_FILES:
            raise ValueError(f"unknown comparable category '{parts[1]}' (known: {', '.join(COMPARABLE_FILES)})")
        home = COMPARABLE_FILES[parts[1]]
        if self.source_file and self.source_file != home:
            raise ValueError(f"comparable '{parts[1]}' belongs in {home}, not {self.source_file}")
        missing = [a for a in COMPARABLE_REQUIRED.get(parts[1], ()) if getattr(self, a, None) is None]
        if missing:
            raise ValueError(f"comparable '{parts[1]}' row needs {', '.join(missing)}")
        return self

    @property
    def unit_price_usd(self) -> float:
        return self.price_usd / self.unit_qty

    @property
    def is_comparable(self) -> bool:
        return self.item_key.startswith(COMPARABLE_PREFIX)

    @property
    def category(self) -> Optional[str]:
        return self.item_key.split(":")[1] if self.is_comparable and ":" in self.item_key[4:] else None

    @property
    def ref(self) -> str:
        return f"{self.source_file}:{self.line}"


class MotorPriceRow(PriceRow):
    stator_diameter_mm: Optional[float] = None
    stator_height_mm: Optional[float] = None
    kv: Optional[float] = None
    rated_power_w: Optional[float] = None


class PropellerPriceRow(PriceRow):
    diameter_in: Optional[float] = None
    pitch_in: Optional[float] = None
    folding: Optional[Literal["yes", "no"]] = None


class EscPriceRow(PriceRow):
    continuous_a: Optional[float] = None
    max_voltage_v: Optional[float] = None


class CellPriceRow(PriceRow):
    chemistry: Optional[str] = None
    cell_format: Optional[str] = None
    capacity_ah: Optional[float] = None


class PackAssemblyPriceRow(PriceRow):
    chemistry: Optional[str] = None
    max_series: Optional[int] = None
    continuous_a: Optional[float] = None  # the BMS/PCM's rated continuous discharge current


class PackPriceRow(PriceRow):
    """A complete FPV battery pack (`packs.csv`): the item_key is the FPV catalogue pack's name."""

    chemistry: Optional[Chemistry] = None
    series: Optional[int] = None
    capacity_mah: Optional[float] = None


class GeneratorPriceRow(PriceRow):
    continuous_power_w: Optional[float] = None
    fuel_type: Optional[str] = None


class PayloadPriceRow(PriceRow):
    sensor_type: Optional[str] = None
    mass_kg: Optional[float] = None


class AvionicsPriceRow(PriceRow):
    rated_range_km: Optional[float] = None


class ElectricalPriceRow(PriceRow):
    rated_w: Optional[float] = None
    max_input_v: Optional[float] = None
    rated_v: Optional[float] = None
    rated_a: Optional[float] = None


class MaterialPriceRow(PriceRow):
    sheet_width_mm: Optional[float] = None
    sheet_length_mm: Optional[float] = None
    thickness_mm: Optional[float] = None
    od_mm: Optional[float] = None
    id_mm: Optional[float] = None
    section_w_mm: Optional[float] = None
    section_h_mm: Optional[float] = None
    length_m: Optional[float] = None
    area_m2: Optional[float] = None
    volume_l: Optional[float] = None


PRICE_FILES: Final[Mapping[str, type[PriceRow]]] = MappingProxyType({
    "motors.csv": MotorPriceRow,
    "propellers.csv": PropellerPriceRow,
    "escs.csv": EscPriceRow,
    "cells.csv": CellPriceRow,
    "pack_assembly.csv": PackAssemblyPriceRow,
    "packs.csv": PackPriceRow,
    "generators.csv": GeneratorPriceRow,
    "payloads.csv": PayloadPriceRow,
    "avionics.csv": AvionicsPriceRow,
    "electrical.csv": ElectricalPriceRow,
    "materials.csv": MaterialPriceRow,
})
LOADER_FIELDS: Final[frozenset[str]] = frozenset({"source_file", "line"})


def price_columns(model: type[PriceRow]) -> tuple[str, ...]:
    """The CSV columns of a file: every model field except the two the loader sets."""
    return tuple(name for name in model.model_fields if name not in LOADER_FIELDS)
