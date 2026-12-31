"""The quick weighing, measured only (Task 13n, step 5; the user's decision of 2026-12-28 is built in the READY task).

On every closure pass that builds a kit, `record_weighing` logs (DEBUG, logger `src.tools.as_built.quick_weight`,
the record in `extra["weighing"]`) the quick model's weight beside the built one, item by item, and what else the next
pass reads from the kit. The quick model is the sizing ledger's item masses (`SizingOutput.empty_mass_breakdown`), the
ones the pass was sized on: on a closure's first pass that is the parametric mass model, on a later pass the previous
kit's items. The loop does not use it: the kit is still built on every pass.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from src.schemas.state import SizingOutput
from src.tools.sizing.built_mass import BUILT_KEYS, BuiltMass

logger: logging.Logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Weighing:
    """One pass's kit: (item, quick kg, built kg) per built key, and what the next pass reads from the kit."""

    first_pass: bool
    items: tuple[tuple[str, float, float], ...]
    pod: tuple[float, float, bool]  # width, height, round
    wing_joint: Optional[object]
    tail_boom_tube_m: Optional[tuple[float, float]]
    least_pod_height_m: float
    kit_refusal: Optional[str]
    kit_search_cap_m: Optional[float]
    is_held: bool

    @property
    def quick_kg(self) -> float:
        return sum(quick for _, quick, _ in self.items)

    @property
    def built_kg(self) -> float:
        return sum(built for _, _, built in self.items)


def weighing(sizing: SizingOutput, built: BuiltMass, first_pass: bool) -> Weighing:
    ledger = sizing.empty_mass_breakdown
    items = tuple((key, float(ledger.get(key, 0.0)), float(built.items.get(key, 0.0))) for key in BUILT_KEYS
                  if key in built.items or key in ledger)
    return Weighing(first_pass, items, (built.pod.width_m, built.pod.height_m, built.pod.is_round), built.wing_joint,
                    built.tail_boom_tube_m, built.least_pod_height_m, built.kit_refusal, built.kit_search_cap_m,
                    built.is_held)


def record_weighing(sizing: SizingOutput, built: Optional[BuiltMass], first_pass: bool) -> None:
    """Log the pass's weighing (DEBUG) when it built a kit."""
    if built is None or not logger.isEnabledFor(logging.DEBUG):
        return
    found = weighing(sizing, built, first_pass)
    logger.debug("quick weight %.4f kg, built %.4f kg", found.quick_kg, found.built_kg, extra={"weighing": found})
