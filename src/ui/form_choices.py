"""The form's choice lists (Streamlit-free, shared by the Streamlit form and the API)."""
from typing import Final

from src.schemas.requirements import ENABLED_LAYOUTS, LAYOUT_LABELS

AIRFRAMES: Final[tuple[str, ...]] = ("auto", "fixed_wing", "quadplane_vtol")
LAUNCHES: Final[tuple[str, ...]] = ("auto", "runway", "hand")
# Layouts built for at least one topology, in LAYOUT_LABELS order; validation explains a topology it lacks.
LAYOUTS: Final[tuple[str, ...]] = tuple(name for name in LAYOUT_LABELS
                                        if any(name == built for built, _ in ENABLED_LAYOUTS))
PROPULSION: Final[tuple[str, ...]] = ("auto", "electric", "series_hybrid")
GROUPS: Final[tuple[int | str, ...]] = ("auto", 1, 2, 3)
