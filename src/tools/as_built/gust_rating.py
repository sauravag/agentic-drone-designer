"""The gust-rating fallback (Task 6 fix round 1, user decision A, 2026-12-18).

A design whose wing-capacity levers stop at a hard requirement limit is built with a gust rating: the largest V_C gust
U at most AEP-83 Ed A UL5.3's 15.2 m/s with which the design closes (sizes, builds its kit, stays within its mass
limit); V_Cmax's gust scales in the same proportion (`gust_loads.gust_velocities_ms`). The search on U:

- bounded below by GUST_RATING_FLOOR_MS, the standard's own lower gust value (7.6 m/s, at V_Cmax; a flagged call,
  not a sourced floor: below it the design is refused, as before the fallback);
- on a grid of GUST_RATING_RESOLUTION_MS (0.1 m/s, the standard's own precision: 15.2, 7.6), bisected, which
  assumes that closing is monotone in U (a smaller gust only lightens the loads);
- at most MAX_RATING_EVALUATIONS closures: the two ends, then ceil(log2(grid steps)) bisections.
"""

import math
from pathlib import Path
from typing import Callable, Final, Mapping, Optional

from src.schemas.assumptions import DesignAssumptions
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import GUST_RATING_KEY
from src.schemas.requirements import OperationalRequirements
from src.tools.as_built.closure import size_as_built
from src.tools.fabrication.tubes import KitUnavailable
from src.tools.sizing.errors import SizingDivergenceError, SparTubeError
from src.tools.structures.gust_basis import GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS

GUST_RATING_FLOOR_MS: Final[float] = GUST_UDE_AT_VCMAX_MS
GUST_RATING_RESOLUTION_MS: Final[float] = 0.1
_GRID_STEPS: Final[int] = round((GUST_UDE_AT_VC_MS - GUST_RATING_FLOOR_MS) / GUST_RATING_RESOLUTION_MS)
MAX_RATING_EVALUATIONS: Final[int] = 2 + math.ceil(math.log2(_GRID_STEPS))
_GRID_DECIMALS: Final[int] = 1
RATING_WARNING_PREFIX: Final[str] = "rated to"


def rating_warning(rating_ms: float) -> str:
    """The gate's, the report's and the run warnings' wording (decision A)."""
    return f"{RATING_WARNING_PREFIX} {rating_ms:.1f} m/s gust, below STANAG 4703's {GUST_UDE_AT_VC_MS:g} m/s"


def _grid(k: int) -> float:
    return round(GUST_RATING_FLOOR_MS + k * GUST_RATING_RESOLUTION_MS, _GRID_DECIMALS)


def search_gust_rating(closes: Callable[[float], bool]) -> Optional[float]:
    """The largest grid U in [floor, 15.2] m/s with `closes(U)`; None when the design closes at the full standard (no
    rating is needed) or not even at the floor (the design stays refused)."""
    if closes(GUST_UDE_AT_VC_MS) or not closes(GUST_RATING_FLOOR_MS):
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
        except (SizingDivergenceError, SparTubeError, KitUnavailable):
            return False
        within = limit_kg is None or closed.sizing.mtow_kg <= limit_kg
        return closed.built is not None and within
    return closes
