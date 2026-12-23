"""A number as text that keeps every digit a user could have typed, for a figure that is edited, compared or quoted back
(Streamlit-free)."""
from typing import Final

SIGNIFICANT_DIGITS: Final[int] = 12  # rounds away the float noise of mm <-> m and MPa <-> Pa conversions


def exact_text(value: float) -> str:
    return f"{value:.{SIGNIFICANT_DIGITS}g}"
