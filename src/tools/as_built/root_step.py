"""Start where the kit builds (pod and boom plan Task 13e, part 3): the closure takes the wing root's lever itself.

The flat g1 had no kit at the default root setting (1.00): the bonded insert in its 10 mm spar member needed 30.5 mm of
bond and found 30.0 mm at y = 0.206 m ("no stock tube fits the wing"); since the leg branch's merge it is the fuselage
socket that no stock tube can sleeve. The critic raised the root and ran the whole closure again. Now, when a flat
design's first pass cuts no kit and the spar plan alone at its root (the probe) is refused for a cause a thicker root
cures (ROOT_CURED_CAUSES: typed, Task 13i), the closure steps the root by the critic's own step
(`knobs.ROOT_THICKNESS_STEP`) up to its cap, before any kit pass, to the first thickness whose probe passes and whose
full pass is no longer refused so, and closes from there. A rule-only step: the user's and the LLM's knobs do not
change, the critic's own lever stays as it is, and the run's notes say what was stepped and why. Round designs keep
their results (the re-baseline, Task 17)."""

from typing import Callable, Final, Optional, TypeVar

from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_STEP
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE
from src.tools.fabrication.spar_insert_plan import CAPACITY_CAUSES, CapacityRecord

ROOT_DECIMALS: Final[int] = 6  # the stepped value as the critic would write it (no float noise from repeated sums)
State = TypeVar("State")
# The wing capacity causes a thicker root cures; the overwrap's gap between the wing-box plates is the pod width's
# lever (`kit_pod`, the critic's pod-width step), not the root's (Task 13i ruling).
ROOT_CURED_CAUSES: Final[frozenset[str]] = CAPACITY_CAUSES - {OVERWRAP_GAP_CAUSE}


def is_root_cured(record: Optional[CapacityRecord]) -> bool:
    """Whether a spar refusal's capacity record (`spar_insert_plan.refusal_capacity`) is one a thicker root cures."""
    return record is not None and record.cause in ROOT_CURED_CAUSES


def stepped_root(start: float, first_pass_at: Callable[[float], State],
                 record_of: Callable[[State], Optional[CapacityRecord]],
                 probe: Optional[Callable[[float], Optional[CapacityRecord]]] = None) -> Optional[tuple[float, State]]:
    """The first root thickness above `start`, by ROOT_THICKNESS_STEP up to ROOT_THICKNESS_CAP, whose first pass
    (`first_pass_at`) is no longer refused for a cause a thicker root cures (`is_root_cured` of `record_of`), with that
    pass; None when none is. `probe` (the spar plan alone at a root, seconds where a pass takes most of a minute:
    review minor 3 of Task 13e) passes over the roots it refuses so without a pass; a root it lets through gets the
    full pass, which decides."""
    root = start
    while root + ROOT_THICKNESS_STEP <= ROOT_THICKNESS_CAP + 10.0 ** -ROOT_DECIMALS:
        root = round(root + ROOT_THICKNESS_STEP, ROOT_DECIMALS)
        if probe is not None and is_root_cured(probe(root)):
            continue
        state = first_pass_at(root)
        if not is_root_cured(record_of(state)):
            return root, state
    return None


def root_note(was: float, now: float, refusal: str) -> str:
    """The run's note for a stepped root."""
    return (f"wing root: thickened from x{was:.2f} to x{now:.2f} before the first kit pass, for at x{was:.2f} the kit "
            f"says {refusal} (a rule-only step, as the critic's root lever)")
