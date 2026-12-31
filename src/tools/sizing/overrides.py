"""The sizing overrides (knobs) a run may set, checked against their bounds, and the gust rating one of them sets
(moved out of `mission_solver`, Task 13r)."""

import math
from typing import Optional

from src.schemas.knobs import GUST_RATING_KEY, OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS


def validate_overrides(overrides: dict[str, float]) -> dict[str, float]:
    for key, value in overrides.items():
        if key not in OVERRIDE_BOUNDS:
            raise ValueError(f"Unknown sizing override {key!r}; allowed: {sorted(OVERRIDE_BOUNDS)}")
        low, high = OVERRIDE_BOUNDS[key]
        if not (isinstance(value, (int, float)) and math.isfinite(value) and low <= value <= high):
            raise ValueError(f"Sizing override {key}={value!r} outside physical bounds [{low}, {high}]")
    return {**OVERRIDE_DEFAULTS, **{k: float(v) for k, v in overrides.items()}}


def gust_rating_ms(params: dict[str, float]) -> Optional[float]:
    """The design's gust rating (`knobs.GUST_RATING_KEY`; Task 6 decision A), or None for the full standard gust."""
    rating = params.get(GUST_RATING_KEY, 0.0)
    return rating if rating > 0.0 else None
