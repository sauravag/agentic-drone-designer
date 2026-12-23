"""Where the wing meets the pod: the height of the wing root and the span station of the spar's joint (SI, z up from the
pod's axis). Sizing, the layout and both kits read it here, so they agree.

A round pod keeps the wing passing through it: the root's chord line stands WING_Z_FRACTION of the diameter above the
axis, and the spar meets the skin where the round section is as wide as that. A flat-sided pod carries the wing on top,
in a saddle as wide as the pod: from the pod's top upwards the saddle's base plate, a web of wood, then the socket
tubes. The spar's axis is the middle of the sockets, so it must stand high enough for the fattest socket the root can
need. The spar tube lies inside the wing's section, so it is no thicker than the root; its socket is at most
SOCKET_OD_STEP_MAX_M wider. Where another stock needs a fatter one, the saddle has to refuse it (Task 8).

No CAD kernel is loaded here.
"""

import math
from typing import Final

from src.tools.clearances import MIN_WEB_M
from src.tools.sizing.layouts import WING_Z_FRACTION
from src.tools.sizing.pod_shape import PodSection, PodShape

SADDLE_BASE_M: Final[float] = 0.003
SADDLE_BASE_BASIS: Final[str] = (
    "controller's call, 2026-12-22: the saddle's base is one sheet of the kit's 3 mm birch ply; a stand-in until the "
    "saddle's own strength checks")
SOCKET_OD_STEP_MAX_M: Final[float] = 0.004
SOCKET_OD_STEP_BASIS: Final[str] = (
    "the default tube stock: the largest step in outside diameter from a root tube to a tube that sleeves it (2 mm "
    "walls); tests/test_wing_seat.py reads it from the stock")


def wing_z_root_m(pod: PodShape, root_thickness_m: float, camber_z_m: float) -> float:
    """Height of the wing root's chord line. `root_thickness_m` is the root section's greatest thickness and
    `camber_z_m` its mean line's height over the chord line at the spar; a round pod's wing height uses neither."""
    if pod.is_round:
        return WING_Z_FRACTION * pod.equivalent_diameter_m
    if not (math.isfinite(root_thickness_m) and root_thickness_m > 0.0 and math.isfinite(camber_z_m)):
        raise ValueError(f"the wing root needs a positive, finite thickness and a finite camber, got "
                         f"{root_thickness_m!r} and {camber_z_m!r} m")
    socket_radius_m: float = 0.5 * (root_thickness_m + SOCKET_OD_STEP_MAX_M)
    axis_m: float = 0.5 * pod.height_m + SADDLE_BASE_M + MIN_WEB_M + socket_radius_m
    return axis_m - camber_z_m


def wing_joint_y_m(section: PodSection, pod: PodShape) -> float:
    """Span station where the wing's spar leaves the pod: on a round pod where it meets the skin at the wing's height
    (0 where the section is lower than that), on a flat one the side of the saddle, which is the pod's side. `section`
    is the pod's at the spar."""
    if not pod.is_round:
        return section.half_width_m
    wing_z_m: float = WING_Z_FRACTION * pod.equivalent_diameter_m
    return math.sqrt(max(section.half_width_m**2 - wing_z_m**2, 0.0))
