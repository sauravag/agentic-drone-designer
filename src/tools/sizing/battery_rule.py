"""The battery rule as one sizing pass applies it to a flat-pod design: which series counts the matcher is offered.

In order: a pack the closure pinned offers its own series count alone; the rule-level setting
(`knobs.ALL_SERIES_COUNTS_KEY`) offers every count; a weight class the closure holds (`knobs.BATTERY_CLASS_KG_KEY`) offers
that class's counts; else the class of the design's own take-off weight (`series_offer.offered_series`). A series
hybrid is offered every count (ruling R1, 2026-12-26: its bus is set by its generator, its pack is a buffer)."""

from typing import Mapping, Optional

from src.schemas.knobs import ALL_SERIES_COUNTS_KEY, BATTERY_CLASS_KG_KEY
from src.tools.database.packs import PackPin
from src.tools.propulsion.series_offer import offered_series


def offered_for(params: Mapping[str, float], pin: Optional[PackPin], mtow_kg: float,
                is_hybrid: bool = False) -> Optional[tuple[int, ...]]:
    """The series counts a flat design's matcher is offered (None: every count)."""
    if pin is not None:
        return (pin[1],)
    if is_hybrid or params.get(ALL_SERIES_COUNTS_KEY, 0.0) > 0.0:
        return None
    held_kg = params.get(BATTERY_CLASS_KG_KEY, 0.0)
    return offered_series(held_kg if held_kg > 0.0 else mtow_kg)
