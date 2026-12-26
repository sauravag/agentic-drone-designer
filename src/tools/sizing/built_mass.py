"""A fixed built mass fed into sizing (kit-fix spec 5.2): the as-built ledger's items under sizing's breakdown keys,
and the built pod, which sets the fuselage drag (not sizing's own pod)."""

import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, Mapping, Optional

from src.schemas.propulsion import SetKey
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.wing_seat import WingJoint

# The empty-mass breakdown keys the as-built ledger can replace (`as_built.ledger.sizing_key`); "glue_hardware" is the
# kit's adhesive (K9), a key sizing's model breakdown does not have.
BUILT_KEYS: Final[tuple[str, ...]] = ("wing", "tail", "fuselage", "tail_boom", "lift_booms", "foam_blocks",
                                      "landing_gear", "glue_hardware", "wiring")


def _positive(name: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"built mass: {name} must be positive and finite, got {value!r}")


@dataclass(frozen=True)
class BuiltMass:
    """`items` (kg) replace those keys of sizing's breakdown; `pod` is the built pod, `pod_anchor_m` the
    width its growth cap is anchored on (the first pass's sized / COTS-fit pod)."""

    items: Mapping[str, float] = field(hash=False)
    pod: PodShape
    pod_anchor_m: float
    # The propulsion set a routed `wiring` item was routed for (a CAD ledger's): sizing books it only for that set, as
    # the wiring is gauged on that set's currents (gust-flutter diagnosis 2026-12-21). None: not tied to a set.
    wiring_set: Optional[SetKey] = None
    # The kit's wing joint, which sets the wing's height in a flat pod and that pod's least width. None: no flat kit.
    wing_joint: Optional[WingJoint] = None
    # The stock tube of the kit's tail boom, outside and inside (`fabrication.boom_choice`). None: no flat kit.
    tail_boom_tube_m: Optional[tuple[float, float]] = None
    # The least height a flat kit's wing box and what passes under it asked for, over the contents'. 0: it never did.
    least_pod_height_m: float = 0.0
    # What the closure's kit was weighed without (`closure_kit.NO_BAY_NOTE`), for the run's notes. None: nothing.
    kit_note: Optional[str] = field(default=None, compare=False)
    # The tail boom's tube a closure chose and on what (`closure_kit.TubeHold`), which later passes keep while it holds,
    # and whether this kit kept it rather than choosing afresh (the closure then checks the state it settles on).
    tube_hold: Optional[object] = field(default=None, compare=False)
    is_held: bool = field(default=False, compare=False)
    # Why a flat closure's kit was not ready after its pod search (None: it was ready), which the next pass does not
    # search again for (`closure_kit.flat_closure_kit`).
    kit_refusal: Optional[str] = field(default=None, compare=False)
    # The width cap of the pod search behind that refusal: a pass whose search may reach wider searches again.
    kit_search_cap_m: Optional[float] = field(default=None, compare=False)

    def __post_init__(self) -> None:
        unknown = sorted(set(self.items) - set(BUILT_KEYS))
        if unknown:
            raise ValueError(f"built mass: {unknown} are not built keys {BUILT_KEYS}")
        bad = {k: v for k, v in self.items.items() if not (math.isfinite(v) and v >= 0.0)}
        if bad:
            raise ValueError(f"built mass: items must be finite and non-negative, got {bad}")
        _positive("pod_anchor_m", self.pod_anchor_m)
        object.__setattr__(self, "items", MappingProxyType({k: float(v) for k, v in self.items.items()}))

    def __hash__(self) -> int:
        return hash((tuple(sorted(self.items.items())), self.pod, self.pod_anchor_m, self.wiring_set,
                     self.wing_joint, self.tail_boom_tube_m, self.least_pod_height_m))
