"""Per-cell loaded voltage floors: a leaf module with no database imports, so the FPV part schemas can read them
without pulling in the pack builder (which imports seed_data)."""

from typing import Final

# Lowest per-cell voltage under load at the end of the reserve (controller's call, spec 6.3): the climb and hover
# points are re-checked at this sagged bus voltage.
LI_ION_LOADED_MIN_V_CELL: Final[float] = 3.3
LIPO_LOADED_MIN_V_CELL: Final[float] = 3.5
LOADED_MIN_V_CELL: Final[dict[str, float]] = {"li_ion": LI_ION_LOADED_MIN_V_CELL, "lipo": LIPO_LOADED_MIN_V_CELL}
