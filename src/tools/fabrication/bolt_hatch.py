"""Where a flat pod's wing bolt may stand: far enough behind the aft socket former for its own hatch to reach it
(ruling R2 of the pod and boom plan's Task 13e, fix round 1).

With the battery behind the wing box the wing bolts get a hatch of their own (`hatch._over_the_bolts`), which starts
LEAST_LAP_M behind the former ahead of the bolt, for its nut strip. On g1_vtail that former was the aft socket former
F-03 and the bolt stood 4.1 mm behind its aft face: no opening was over the bolt, and the kit was not ready. The wing
box (`pin_station`'s K-45 search) therefore refuses a bolt station closer than F-03's aft face + LEAST_LAP_M + the
washer's radius + HATCH_CLEARANCE_M, and takes the next station that passes every check it runs (bearing, tear-out,
thread root under the pin's couple, the plates' edge distances, the pin's spacing). Round pods have no hatch: no rule.

The hatch's two figures live here, so that the wing box can read them without the hatch's own imports (`hatch`
imports them from here)."""

from typing import Final, Optional

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.fuselage_parts import mount_stations, wing_box_mount
from src.tools.fabrication.tubes import FIT_EPS_M, SparPlan
from src.units import MM_PER_M, PERCENT

HATCH_CLEARANCE_M: Final[float] = 0.002
LEAST_LAP_M: Final[float] = 0.0085  # an M3 clearance hole with 2.5 mm of plywood on either side


def least_bolt_x_m(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> float:
    """The foremost x a flat pod's wing bolt may stand at: the aft socket former's aft face, the nut strip's lap, the
    washer's radius and the hatch's clearance."""
    _, aft_m, _ = mount_stations(layout, spar)
    face_m = aft_m + settings.sheet_for("former").thickness_m
    return face_m + LEAST_LAP_M + 0.5 * spar.bolt.size.washer_diameter_m + HATCH_CLEARANCE_M


def bolt_hatch_reason(layout: AircraftLayout, spar: SparPlan, settings: FabricationSettings) -> Optional[str]:
    """Why the wing bolt at `spar.bolt`'s station stands too close behind the aft socket former for its hatch (None
    when it does not, or in a round pod)."""
    if layout.pod.is_round:
        return None
    least_m = least_bolt_x_m(layout, spar, settings)
    at_m = wing_box_mount(layout, spar, settings).holes.bolt.x_m
    if at_m >= least_m - FIT_EPS_M:
        return None
    face_m = least_m - LEAST_LAP_M - 0.5 * spar.bolt.size.washer_diameter_m - HATCH_CLEARANCE_M
    return (f"the wing bolt at {spar.bolt.chord_fraction * PERCENT:.1f} % chord stands "
            f"{(at_m - face_m) * MM_PER_M:.1f} mm behind the aft socket former's face, and its hatch needs "
            f"{(least_m - face_m) * MM_PER_M:.1f} mm (the nut strip's lap, the washer and the clearance)")
