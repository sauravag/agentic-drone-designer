"""Start where the kit builds (pod and boom plan Task 13e, part 3): the closure takes the wing root's lever itself.

The flat g1 has no kit at the default root setting (1.00): the bonded insert in its 10 mm spar member needs 30.5 mm of
bond and finds 30.0 mm at y = 0.206 m, so the kit says "no stock tube fits the wing", and the critic raised the root to
1.06 and ran the whole closure again. Now, when a flat design's first pass is refused for that reason, the closure
steps the root by the critic's own step (`knobs.ROOT_THICKNESS_STEP`) up to its cap, before any kit pass, to the first
thickness at which that refusal is gone, and closes from there. A rule-only step: the user's and the LLM's knobs do not
change, the critic's own lever stays as it is, and the run's notes say what was stepped and why. Round designs keep
their results (the re-baseline, Task 17)."""

from typing import Callable, Final, Optional, TypeVar

from src.schemas.knobs import ROOT_THICKNESS_CAP, ROOT_THICKNESS_STEP
from src.tools.fabrication.tubes import NO_WING_TUBE

ROOT_DECIMALS: Final[int] = 6  # the stepped value as the critic would write it (no float noise from repeated sums)
State = TypeVar("State")


def wing_tube_refused(refusal: Optional[str]) -> bool:
    """Whether a kit's refusal is the wing spar's: no stock tube fits the wing at some station."""
    return refusal is not None and NO_WING_TUBE in refusal


def stepped_root(start: float, first_pass_at: Callable[[float], State],
                 refusal_of: Callable[[State], Optional[str]],
                 probe: Optional[Callable[[float], Optional[str]]] = None) -> Optional[tuple[float, State]]:
    """The first root thickness above `start`, by ROOT_THICKNESS_STEP up to ROOT_THICKNESS_CAP, whose first pass
    (`first_pass_at`) is no longer refused for the wing's tube, with that pass; None when none is. `probe` (the spar
    plan alone at a root, seconds where a pass takes most of a minute: review minor 3 of Task 13e) passes over the
    roots it refuses for the wing's tube without a pass; a root it lets through gets the full pass, which decides."""
    root = start
    while root + ROOT_THICKNESS_STEP <= ROOT_THICKNESS_CAP + 10.0 ** -ROOT_DECIMALS:
        root = round(root + ROOT_THICKNESS_STEP, ROOT_DECIMALS)
        if probe is not None and wing_tube_refused(probe(root)):
            continue
        state = first_pass_at(root)
        if not wing_tube_refused(refusal_of(state)):
            return root, state
    return None


def root_note(was: float, now: float, refusal: str) -> str:
    """The run's note for a stepped root."""
    return (f"wing root: thickened from x{was:.2f} to x{now:.2f} before the first kit pass, for at x{was:.2f} the kit "
            f"says {refusal} (a rule-only step, as the critic's root lever)")
