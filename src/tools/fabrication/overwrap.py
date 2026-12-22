"""The centreline overwrap (R24/R29): wet-laid carbon cloth over the socket mitre, sized by bending and by its epoxy
lap, and fitted between the wing-box plates. Moved out of `tubes` (Task 6f2: tubes.py was near the 800-line rule).

When the wrap is longer than the clear width between the plates, the refusal is an `OverwrapGap` with the cause
`overwrap_gap` and both widths (Task 6f2, ruling 2026-12-18): the pod search widens the pod for it as before
(`kit_pod`), and the cause lets the pod growth it drives be reported and read by the critic.
"""

import math
from typing import Final

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.fabrication.tubes import (FIT_EPS_M, RATIO_EPS, WRAP_LAP_DIAMETERS, WRAP_SIDES, KitUnavailable,
                                         Overwrap, rollup_state)

OVERWRAP_GAP_CAUSE: Final[str] = "overwrap_gap"


class OverwrapGap(KitUnavailable):
    """The centreline overwrap does not fit between the wing-box plates: it is `needed_m` long and the plates (or their
    socket bosses) stand `available_m` apart. `cause` is OVERWRAP_GAP_CAUSE."""

    cause: Final[str] = OVERWRAP_GAP_CAUSE

    def __init__(self, message: str, *, needed_m: float, available_m: float) -> None:
        super().__init__(message)
        self.needed_m, self.available_m = needed_m, available_m

    @property
    def shortfall(self) -> float:
        """The gap the overwrap misses by, needed - available (m): Task 6's critic keeps a root step only if it shrinks
        (ruling B1, Task 6 fix round 1)."""
        return self.needed_m - self.available_m

    def with_message(self, message: str) -> "OverwrapGap":
        """The same refusal with a longer text (`tubes.all_refused`)."""
        return OverwrapGap(message, needed_m=self.needed_m, available_m=self.available_m)

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attributes are not in `args`
        return _rebuilt_gap, (str(self), self.needed_m, self.available_m), rollup_state(self)


def _rebuilt_gap(message: str, needed_m: float, available_m: float) -> OverwrapGap:
    return OverwrapGap(message, needed_m=needed_m, available_m=available_m)


def overwrap_stress_pa(moment_nm: float, socket_od_m: float, layers: int, layer_thickness_m: float) -> float:
    """Bending stress of the wrap alone, a thin tube of `layers` x thickness on the socket OD: M c / I_wrap."""
    outer = socket_od_m + 2.0 * layers * layer_thickness_m
    second = math.pi / 64.0 * (outer**4 - socket_od_m**4)
    return moment_nm * (outer / 2.0) / second


def overwrap_layers(moment_nm: float, socket: TubeStock, settings: FabricationSettings) -> int:
    """Fewest cloth layers (<= overwrap_max_layers) whose wrap carries the centreline moment within
    overwrap_allow_pa / safety_factor."""
    allow, t = settings.overwrap_allow_pa / settings.safety_factor, settings.overwrap_layer_thickness_m
    for n in range(1, settings.overwrap_max_layers + 1):
        if overwrap_stress_pa(moment_nm, socket.od_m, n, t) <= allow * (1.0 + RATIO_EPS):
            return n
    raise KitUnavailable(
        f"the centreline overwrap needs more than {settings.overwrap_max_layers} layers of {t * 1e3:.2f} mm cloth "
        f"to carry {moment_nm:.0f} N·m on the {socket.od_m * 1e3:.0f} mm socket"
    )


def size_overwrap(moment_nm: float, socket: TubeStock, plate_gap_m: float,
                  settings: FabricationSettings, *, fit: bool = True) -> Overwrap:
    """The centreline overwrap (R24): fewest layers by bending, lap per side max(2 OD, sigma n t FS / tau_epoxy),
    the whole wrap (2 laps) between the wing-box plates' inner faces (`OverwrapGap` when it is longer; `fit` False
    skips that check, for the pod search's overwrap-free counterfactual); mass pi (OD + n t) n t 2L rho."""
    n, t, od = overwrap_layers(moment_nm, socket, settings), settings.overwrap_layer_thickness_m, socket.od_m
    sigma = overwrap_stress_pa(moment_nm, od, n, t)
    lap = max(WRAP_LAP_DIAMETERS * od, sigma * n * t * settings.safety_factor / settings.epoxy_lap_shear_pa)
    if fit and WRAP_SIDES * lap > plate_gap_m + FIT_EPS_M:
        raise OverwrapGap(
            f"the centreline overwrap ({WRAP_SIDES * lap * 1e3:.0f} mm long) does not fit between the wing-box "
            f"plates ({plate_gap_m * 1e3:.0f} mm apart)", needed_m=WRAP_SIDES * lap, available_m=plate_gap_m
        )
    mass = math.pi * (od + n * t) * n * t * WRAP_SIDES * lap * settings.overwrap_density_kg_m3
    return Overwrap(layers=n, layer_thickness_m=t, lap_m=lap, od_m=od + 2.0 * n * t, mass_kg=mass)
