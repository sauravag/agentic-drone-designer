"""FPV sizing limits (plan Task 11): the resolved T/W and flight-time requirements, the freestyle weight cap and the
commercial frame that stands in for the airframe at a prop size.

Every limit is a `Stated` value with its basis: a dated source ("sourced: <url> (<date>)") or "user-stated". A figure
no source gives is never filled in: the user is asked to state it (Review Focus 2). The freestyle cap and the frame
stand-in are each the upper median of the sourced comparables at the prop size (plan Global Constraints).
"""

from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence, TypeVar

from src.schemas.fpv_catalog.references import PRACTICE_INTERPRETATIONS, SIZES_WITHOUT_FRAME
from src.schemas.fpv_components import SourcedRow
from src.schemas.fpv_references import CommercialBuild, CommercialFrame
from src.schemas.fpv_requirements import FpvRequirements
from src.tools.database.fpv_seed import FpvCatalog
from src.tools.sizing.errors import SizingDivergenceError

__all__ = ["FLIGHT_TIME_FIELD", "FREESTYLE", "NO_FRAME_STAND_IN", "SCOUT", "TW_FIELD",
           "USER_STATED", "FpvSizeUnavailable", "FpvSizingError", "Stated", "frame_stand_in", "resolved_flight_time",
           "resolved_thrust_to_weight", "sourced_basis", "sourced_cap", "weight_cap"]

USER_STATED: Final[str] = "user-stated"
TW_FIELD: Final[str] = "thrust_to_weight_min"
FLIGHT_TIME_FIELD: Final[str] = "flight_time_min"
SCOUT: Final[str] = "scout"
FREESTYLE: Final[str] = "freestyle"
NO_FRAME_STAND_IN: Final[str] = "no sourced frame stand-in"

RowT = TypeVar("RowT", bound=SourcedRow)


class FpvSizingError(SizingDivergenceError):
    """The FPV requirements cannot be met, or a figure the sizing needs must be stated by the user (user-facing)."""


class FpvSizeUnavailable(FpvSizingError):
    """A prop size the catalogue cannot size at (ruling PF-9): `reason` names the research gap."""

    def __init__(self, size_in: int, reason: str) -> None:
        super().__init__(f"{size_in}-inch props: {reason}")
        self.size_in: int = size_in
        self.reason: str = reason


@dataclass(frozen=True)
class Stated:
    value: float
    basis: str  # "sourced: <url> (<date>)" or USER_STATED


def sourced_basis(row: SourcedRow, figure: str) -> str:
    """The basis of one figure on a sourced row: the first source that names it."""
    source = next(s for s in row.sources if figure in s.figures)
    return f"sourced: {source.url} ({source.retrieved.isoformat()})"


def _upper_median(rows: Sequence[RowT], key: Callable[[RowT], tuple[float, str]]) -> Optional[RowT]:
    """The row at index n // 2 of the rows sorted by `key` (the upper of the two middle rows for an even count)."""
    ordered = sorted(rows, key=key)
    return ordered[len(ordered) // 2] if ordered else None


def _missing_default(field: str, profile: str) -> FpvSizingError:
    return FpvSizingError(f"no sourced default for {field} ({profile}): state {field} in the requirements")


def _practice(catalog: FpvCatalog, profile: str, field: str) -> Optional[Stated]:
    row = next((p for p in catalog.practice if p.profile == profile and p.field == field), None)
    if row is None:
        return None
    reading: Optional[str] = PRACTICE_INTERPRETATIONS.get((profile, field))
    basis: str = sourced_basis(row, "value")
    return Stated(row.value, basis if reading is None else f"{basis}: {reading}")


def resolved_thrust_to_weight(req: FpvRequirements, catalog: FpvCatalog) -> Stated:
    """The user's T/W minimum, else the profile's sourced default; FpvSizingError when neither exists."""
    if req.thrust_to_weight_min is not None:
        return Stated(req.thrust_to_weight_min, USER_STATED)
    found = _practice(catalog, req.fpv_profile, TW_FIELD)
    if found is None:
        raise _missing_default(TW_FIELD, req.fpv_profile)
    return found


def resolved_flight_time(req: FpvRequirements, catalog: FpvCatalog) -> Optional[Stated]:
    """The user's flight time; for a scout (where it is required) else the sourced default, else FpvSizingError;
    for freestyle else None (no flight-time requirement)."""
    if req.flight_time_min is not None:
        return Stated(req.flight_time_min, USER_STATED)
    if req.fpv_profile != SCOUT:
        return None
    found = _practice(catalog, req.fpv_profile, FLIGHT_TIME_FIELD)
    if found is None:
        raise _missing_default(FLIGHT_TIME_FIELD, req.fpv_profile)
    return found


def _build_key(build: CommercialBuild) -> tuple[float, str]:
    return build.all_up_weight_kg, build.name


def sourced_cap(catalog: FpvCatalog, size_in: int) -> Optional[Stated]:
    """The upper median of the freestyle builds' all-up weights at `size_in`, or None without such builds."""
    builds = [b for b in catalog.builds if b.category == FREESTYLE and b.prop_size_in == size_in]
    median = _upper_median(builds, _build_key)
    return None if median is None else Stated(median.all_up_weight_kg, sourced_basis(median, "all_up_weight_kg"))


def weight_cap(req: FpvRequirements, catalog: FpvCatalog, size_in: int) -> Optional[Stated]:
    """Freestyle only: the user's cap (refused above the sourced cap), else the sourced cap; FpvSizingError when the
    size has neither (never an uncapped freestyle design, Review Focus 1 and 3). None for a scout."""
    if req.fpv_profile != FREESTYLE:
        return None
    sourced = sourced_cap(catalog, size_in)
    if req.weight_cap_kg is None:
        if sourced is None:
            raise FpvSizingError(f"no sourced freestyle weight cap for {size_in}-inch props: state weight_cap_kg")
        return sourced
    if sourced is not None and req.weight_cap_kg > sourced.value:
        raise FpvSizingError(f"weight_cap_kg {req.weight_cap_kg:g} kg is above the sourced {size_in}-inch cap "
                             f"{sourced.value:g} kg ({sourced.basis}): state a lower cap or none")
    return Stated(req.weight_cap_kg, USER_STATED)


def _frame_key(frame: CommercialFrame) -> tuple[float, str]:
    return frame.mass_kg, frame.name


def frame_stand_in(catalog: FpvCatalog, size_in: int) -> CommercialFrame:
    """The frame of upper-median mass at `size_in`; FpvSizeUnavailable for a size with no sourced frame (PF-9)."""
    frames = [] if size_in in SIZES_WITHOUT_FRAME else [f for f in catalog.frames if f.prop_size_in == size_in]
    median = _upper_median(frames, _frame_key)
    if median is None:
        raise FpvSizeUnavailable(size_in, NO_FRAME_STAND_IN)
    return median
