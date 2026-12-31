"""Which series counts a battery is offered by default, by the aircraft's take-off weight (SI).

The user's rule (2026-12-25, verbatim): "Your proposal is fine but when two packs are close the app should pick the
lighter one." The proposal: up to 5 kg, 4S and 6S; 5 to 10 kg, 6S and 12S; over 10 kg, 12S. Other counts stay available
behind one rule-level setting (`knobs.ALL_SERIES_COUNTS_KEY`). Among the offered counts the matcher keeps its own rule:
the lightest hardware + pack as bought + wire, with no bias towards a "common" count. Flat-pod designs now; round ones
at the re-baseline (the pod and boom plan's Task 17)."""

import math
from typing import Final

SERIES_BY_WEIGHT: Final[tuple[tuple[float, tuple[int, ...]], ...]] = (
    (5.0, (4, 6)),
    (10.0, (6, 12)),
    (math.inf, (12,)),
)
SERIES_BY_WEIGHT_BASIS: Final[str] = (
    "the user's decision of 2026-12-25 on the battery survey of the same day (studies worktree, battery-survey.md): "
    "real aircraft of 2 to 5 kg fly 4S or 6S (X-UAV Talon, Volantex Ranger, 3DR X8 on 4S; HeeWing T2 Cruza on 6S), "
    "5 to 10 kg mostly 6S (MFE Striver, Foxtech Nimbus 6S5P, Foxtech Loong), the one above 10 kg 12S (MFE Fighter); "
    "none uses 2S, 5S or 7S. A weight on a line is in the lighter class (\"up to 5 kg\"). Battery aircraft only: a "
    "series hybrid's bus is set by its generator and its pack is a buffer, so it is offered every count (ruling R1, "
    "2026-12-26)")


def offered_series(take_off_kg: float) -> tuple[int, ...]:
    """The series counts offered by default to an aircraft of this take-off weight."""
    if not math.isfinite(take_off_kg) or take_off_kg <= 0.0:
        raise ValueError(f"take-off weight must be positive and finite, got {take_off_kg!r}")
    return next(series for upper_kg, series in SERIES_BY_WEIGHT if take_off_kg <= upper_kg)


def class_text(series: tuple[int, ...]) -> str:
    """'4S and 6S', for the run's notes."""
    names = [f"{count}S" for count in series]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
