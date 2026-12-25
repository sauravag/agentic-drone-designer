"""The gust-rating fallback (Task 6 fix round 1, user decision A, 2026-12-18).

A design whose wing-capacity levers stop at a hard requirement limit is built with a gust rating: a V_C gust U at most
AEP-83 Ed A UL5.3's 15.2 m/s with which the design closes (sizes, builds its kit, stays within its mass limit);
V_Cmax's gust scales in the same proportion (`gust_loads.gust_velocities_ms`). The search on U:

- bounded below by GUST_RATING_FLOOR_MS, the standard's own lower gust value (7.6 m/s, at V_Cmax; a flagged call,
  not a sourced floor: below it the design is refused, as before the fallback);
- on a grid of GUST_RATING_RESOLUTION_MS (0.1 m/s, the standard's own precision: 15.2, 7.6), bisected between a
  closing and a refused grid value, so it returns a closing rating;
- at most MAX_RATING_EVALUATIONS closures: the two ends, then ceil(log2(grid steps)) bisections.

Closing is not always a single band in U (Task 17 finding, 2026-12-20): a smaller gust lightens the loads, but the
sizing can step to another pack or root (the light pusher closes at 11.3, 10.4 and 9.6 m/s, not at 11.4, 9.9 or 9.7),
so a closing grid value above the returned one can exist. User ruling 2026-12-20: keep the fast bisection, and
say so; every place that shows the rating carries `gust_loads.GUST_RATING_CAVEAT`.
"""

import math
from pathlib import Path
from typing import Callable, Final, Mapping, Optional

from src.schemas.assumptions import DesignAssumptions
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import GUST_RATING_KEY
from src.schemas.requirements import OperationalRequirements
from src.tools.aero_cad.cad_packer import CADPackingError
from src.tools.aero_cad.stability import AeroAnalysisError
from src.tools.as_built.closure import size_as_built
from src.tools.database.errors import GensetBookingMismatchError
from src.tools.database.matcher import ComponentNotFoundError
from src.tools.electrical.placement import IncompleteAvionicsError
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.flight_control.flight_model import FlightModelError
from src.tools.flight_control.param_generator import ParamGenerationError
from src.tools.flight_control.runtime import SitlValidationError
from src.tools.sizing.errors import SizingDivergenceError, SparTubeError
from src.tools.sizing.pod_contents import NoPackArrangementError
from src.tools.sizing.topology import GroupClassificationError
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS

GUST_RATING_FLOOR_MS: Final[float] = GUST_UDE_AT_VCMAX_MS
GUST_RATING_RESOLUTION_MS: Final[float] = 0.1
_GRID_STEPS: Final[int] = round((GUST_UDE_AT_VC_MS - GUST_RATING_FLOOR_MS) / GUST_RATING_RESOLUTION_MS)
MAX_RATING_EVALUATIONS: Final[int] = 2 + math.ceil(math.log2(_GRID_STEPS))
_GRID_DECIMALS: Final[int] = 1
# Every design error a trial rating can raise is "does not close", not a crash: `pipeline.DESIGN_ERRORS` (listed here
# because pipeline imports this package; tests/test_gust_rating.py pins the two together, PipelineError excepted: it
# lives in pipeline and nothing under size_as_built raises it) plus the sizing and kit refusals the search met first.
NOT_CLOSING_ERRORS: Final[tuple[type[Exception], ...]] = (
    SizingDivergenceError, SparTubeError, KitUnavailable, GroupClassificationError, ComponentNotFoundError,
    CADPackingError, AeroAnalysisError, FlightModelError, ParamGenerationError, SitlValidationError,
    IncompleteAvionicsError, GensetBookingMismatchError, NoPackArrangementError,
)


def _grid(k: int) -> float:
    return round(GUST_RATING_FLOOR_MS + k * GUST_RATING_RESOLUTION_MS, _GRID_DECIMALS)


def search_gust_rating(closes: Callable[[float], bool]) -> Optional[float]:
    """Returns a closing rating: a grid U in [floor, 15.2] m/s with `closes(U)`, found by bisecting between the floor
    (closes) and 15.2 (refused) until a closing value sits one grid step below a refused one. Not guaranteed to be
    the highest closing U when closing is not a single band (module docstring). The full standard's 15.2 m/s when
    the design closes there (no rating is needed; one closure), None when it does not close even at the floor (it
    stays refused)."""
    if closes(GUST_UDE_AT_VC_MS):
        return GUST_UDE_AT_VC_MS
    if not closes(GUST_RATING_FLOOR_MS):
        return None
    lo, hi = 0, _GRID_STEPS  # closes at lo, not at hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if closes(_grid(mid)):
            lo = mid
        else:
            hi = mid
    return _grid(lo)


def rating_closes(req: OperationalRequirements, overrides: Mapping[str, float], assumptions: DesignAssumptions,
                  settings: FabricationSettings, db_path: Path, limit_kg: Optional[float]) -> Callable[[float], bool]:
    """Whether the design closes at a rating U: `size_as_built` at `overrides` with the rating sizes, builds its kit,
    and stays within the hard mass limit `limit_kg` (None: no limit)."""
    def closes(rating_ms: float) -> bool:
        try:
            closed = size_as_built(req, {**overrides, GUST_RATING_KEY: rating_ms}, assumptions, settings, db_path)
        except NOT_CLOSING_ERRORS:
            return False
        within = limit_kg is None or closed.sizing.mtow_kg <= limit_kg
        return closed.built is not None and within
    return closes
