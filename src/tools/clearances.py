"""The gaps, wood margins and fuel-tank figures that decide whether a part fits the pod (SI).

A leaf module: it loads no CAD kernel, so sizing can use the same constants as the packer and the laser-cut kit. Their
old homes (`placed`, `components`, `tubes`, `formers`, `wing_retention`) still export them.
"""

from typing import Final

COMPONENT_GAP_M: Final[float] = 0.01
SHELL_FIT_FRACTION: Final[float] = 0.90  # usable share of the local section without a kit (frames, skin, wiring)

# Kit wood
MIN_WEB_M: Final[float] = 0.002  # wood left above and below the spar tube, and round every opening
FORMER_TAB_WIDTH_M: Final[float] = 0.006
FORMER_TAB_INSET_M: Final[float] = 0.003  # tab outer edge inboard of the former rim / crutch edge
TAB_ROOM_M: Final[float] = FORMER_TAB_INSET_M + FORMER_TAB_WIDTH_M + MIN_WEB_M  # crutch edge to an opening
BOLT_THREAD_MARGIN_M: Final[float] = 0.002  # thread left beyond the nut

# Conformal fuel tank
FUEL_DENSITY_KG_M3: Final[float] = 720.0  # gasoline / avgas
TANK_ULLAGE_FACTOR: Final[float] = 1.10
TANK_SECTION_FRACTION: Final[float] = 0.80  # of the pod's diameter (a flat pod's width and height)
