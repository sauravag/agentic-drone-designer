"""A fixed built mass fed into sizing (kit-fix spec 5.2): the as-built ledger's items under sizing's breakdown keys,
and the built pod whose diameter and length set the fuselage drag (not sizing's geometry diameter)."""

import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, Mapping, Optional

from src.schemas.propulsion import SetKey

# The empty-mass breakdown keys the as-built ledger can replace (`as_built.ledger.sizing_key`); "glue_hardware" is the
# kit's adhesive (K9), a key sizing's model breakdown does not have.
BUILT_KEYS: Final[tuple[str, ...]] = ("wing", "tail", "fuselage", "tail_boom", "lift_booms", "foam_blocks",
                                      "landing_gear", "glue_hardware", "wiring")


def _positive(name: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"built mass: {name} must be positive and finite, got {value!r}")


@dataclass(frozen=True)
class BuiltMass:
    """`items` (kg) replace those keys of sizing's breakdown; `pod_diameter_m` / `pod_length_m` are the built pod's,
    `pod_anchor_m` the diameter its growth cap is anchored on (the first pass's sized / COTS-fit pod)."""

    items: Mapping[str, float] = field(hash=False)
    pod_diameter_m: float
    pod_length_m: float
    pod_anchor_m: float
    # The propulsion set a routed `wiring` item was routed for (a CAD ledger's): sizing books it only for that set, as
    # the wiring is gauged on that set's currents (gust-flutter diagnosis 2026-12-21). None: not tied to a set.
    wiring_set: Optional[SetKey] = None

    def __post_init__(self) -> None:
        unknown = sorted(set(self.items) - set(BUILT_KEYS))
        if unknown:
            raise ValueError(f"built mass: {unknown} are not built keys {BUILT_KEYS}")
        bad = {k: v for k, v in self.items.items() if not (math.isfinite(v) and v >= 0.0)}
        if bad:
            raise ValueError(f"built mass: items must be finite and non-negative, got {bad}")
        for name in ("pod_diameter_m", "pod_length_m", "pod_anchor_m"):
            _positive(name, getattr(self, name))
        object.__setattr__(self, "items", MappingProxyType({k: float(v) for k, v in self.items.items()}))

    def __hash__(self) -> int:
        return hash((tuple(sorted(self.items.items())), self.pod_diameter_m, self.pod_length_m, self.pod_anchor_m,
                     self.wiring_set))
