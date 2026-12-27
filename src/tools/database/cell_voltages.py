"""Per-cell loaded voltage floors: a leaf module with no database imports, so the FPV part schemas can read them
without pulling in the pack builder (which imports seed_data)."""

from typing import Final

# Lowest per-cell voltage under load at the end of the reserve (controller's call, spec 6.3): the climb and hover
# points are re-checked at this sagged bus voltage, and the pack's delivered energy runs down to it.
# Li-ion 3.0 V (Task 13j): the cut-off the delivered-energy factor F_CUTOFF_3V0 is taken at (pack_rules), so the energy
# sized and the voltage the motors are checked at end at the same point; neither counts the other's loss: the factor is
# energy left in the cell below 3.0 V, the floor is how far the bus sags while it still gives full thrust.
LI_ION_LOADED_MIN_V_CELL: Final[float] = 3.0
LI_ION_LOADED_MIN_BASIS: Final[str] = (
    "ArduPilot Mission Planner's initial-parameter formula, BATT_CRT_VOLT = (2.8 + 0.2) V per Li-ion cell (ArduPilot "
    "Discourse, 2022-10-18); PX4's battery guide gives 2.7 V as the real Li-ion minimum under load "
    "(pack-overhead.md, question 4)")
LIPO_LOADED_MIN_V_CELL: Final[float] = 3.5
LIPO_HV_LOADED_MIN_V_CELL: Final[float] = 3.2
LIPO_HV_LOADED_MIN_BASIS: Final[str] = "Tattu HV 22000 6S page: pack discharge cut-off 19.2 V, 3.2 V per cell"
SEMI_SOLID_LOADED_MIN_V_CELL: Final[float] = 2.95
SEMI_SOLID_LOADED_MIN_BASIS: Final[str] = (
    "the highest land-off voltage of the semi-solid rows entered (Grepow 330 Wh/kg series: 17.7 V for 6S, 2.95 V per "
    "cell; the 380 series 2.86 V, Tattu's 350 Wh/kg page 2.75 V), so every entered pack is above its maker's land-off")
LOADED_MIN_V_CELL: Final[dict[str, float]] = {"li_ion": LI_ION_LOADED_MIN_V_CELL, "lipo": LIPO_LOADED_MIN_V_CELL,
                                              "lipo_hv": LIPO_HV_LOADED_MIN_V_CELL,
                                              "semi_solid": SEMI_SOLID_LOADED_MIN_V_CELL}
