"""What sizing records from AeroSandbox (Task 13r): its balance estimate, which places sizing's centre of gravity (the
gear, the battery station; `tools/sizing/balance.py`). Sizing's own drag, CL_max, power and energy are not taken from
AeroSandbox.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SizingBalance(_Frozen):
    """Sizing's balance at the settled geometry, in mean aerodynamic chords (MAC) aft of the wing's aerodynamic centre
    at sizing's wing station: the neutral point (AeroSandbox's vortex lattice on the lifting surfaces plus the app's
    handbook pod term), the CG sizing placed the gear and the battery at (the target margin ahead of the neutral point
    its pass was sized on), and the static margin between the two."""

    np_aft_of_wing_ac_mac: float
    surfaces_np_aft_of_wing_ac_mac: float
    pod_cm_alpha_per_rad: float
    sized_on_np_aft_of_wing_ac_mac: float  # the neutral point the CG was placed from (`Geometry.np_aft_of_wing_ac_mac`)
    cg_aft_of_wing_ac_mac: float
    static_margin: float
    target_static_margin: float
    alpha_deg: float  # where the lattice ran: the cruise CL at the service ceiling
    source: Literal["asb_vlm"] = "asb_vlm"
