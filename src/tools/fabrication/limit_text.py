"""A value that breaks a limit, printed so it never reads as the limit, nor on the wrong side of it (ruling K-52):
"7.96 mm, under the 8 mm minimum", never "8.0 mm, under the 8 mm minimum"."""

from typing import Final

MAX_LIMIT_DECIMALS: Final[int] = 6  # a value this close to its limit is the limit to every practical purpose


def _beyond(a: float, b: float, under: bool) -> bool:
    return a < b if under else a > b


def limit_texts(value: float, limit: float, decimals: int = 1, limit_decimals: int = 0) -> tuple[str, str]:
    """(value, limit) as printed: each with its usual decimals, or more until the printed value lies on the same
    side of the printed limit as `value` does of `limit` (at most MAX_LIMIT_DECIMALS each)."""
    under = value < limit
    places = limit_decimals
    while places < MAX_LIMIT_DECIMALS and not _beyond(value, float(f"{limit:.{places}f}"), under):
        places += 1
    limit_text = f"{limit:.{places}f}"
    shown = decimals
    while shown < MAX_LIMIT_DECIMALS and not _beyond(float(f"{value:.{shown}f}"), float(limit_text), under):
        shown += 1
    return f"{value:.{shown}f}", limit_text
