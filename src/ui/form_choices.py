"""The form's choice lists (Streamlit-free, shared by the Streamlit form and the API)."""
from typing import Final, get_args

from src.schemas.requirements import ENABLED_LAYOUTS, LAYOUT_LABELS, SensorType

AIRFRAMES: Final[tuple[str, ...]] = ("auto", "fixed_wing", "quadplane_vtol")
LAUNCHES: Final[tuple[str, ...]] = ("auto", "runway", "hand")
# Layouts built for at least one topology, in LAYOUT_LABELS order; validation explains a topology it lacks.
LAYOUTS: Final[tuple[str, ...]] = tuple(name for name in LAYOUT_LABELS
                                        if any(name == built for built, _ in ENABLED_LAYOUTS))
PROPULSION: Final[tuple[str, ...]] = ("auto", "electric", "series_hybrid")
# auto: Li-ion or LiPo, the lighter (never high-voltage LiPo or semi-solid-state, which must be asked for)
BATTERY_CHEMISTRIES: Final[tuple[str, ...]] = ("auto", "li_ion", "lipo", "lipo_hv", "semi_solid")
GROUPS: Final[tuple[int | str, ...]] = ("auto", 1, 2, 3)
UNSTATED: Final[str] = "unstated"  # the sheet's word for no sensor type stated (the requirement stays None)
SENSOR_TYPES: Final[tuple[str, ...]] = (UNSTATED, *get_args(SensorType))
