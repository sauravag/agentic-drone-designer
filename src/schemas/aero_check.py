"""What sizing records from AeroSandbox (Task 13r): its balance estimate and its two cross-check notes.

The balance estimate places sizing's centre of gravity (the gear, the battery station); the cross-checks only inform
(`tools/sizing/balance.py`, `tools/sizing/aero_cross_check.py`). Sizing's own drag, CL_max, power and energy are not
taken from AeroSandbox.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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
    pod_width_m: float = 0.0  # the pod it ran on: the one the drag sees, built or kit-model (review of Task 13r, I2)
    wing_station: float = 0.30  # where it ran: `layouts.DEFAULT_WING_STATION`, or the CAD's on a CAD re-run (the
    # balance only: sizing's wing and gear stay at the default station)
    lattice_bias_mac: tuple[float, float] = (0.02, 0.06)  # `balance.LATTICE_BIAS_MAC`, stated, not subtracted
    lattice_bias_basis: str = ""
    source: Literal["asb_vlm"] = "asb_vlm"


class AeroCrossCheck(_Frozen):
    """AeroSandbox's figures beside sizing's, once at the settled design, and the notes they raise (never a gate)."""

    cd_sizing_cruise: float = Field(gt=0.0)
    cd_asb_cruise: float = Field(gt=0.0)
    cd_sizing_loiter: float = Field(gt=0.0)
    cd_asb_loiter: float = Field(gt=0.0)
    cl_max_sizing: float = Field(gt=0.0)
    cl_max_asb_wing: float = Field(gt=0.0)
    notes: tuple[str, ...] = ()


class AsbVlmRates(_Frozen):
    """The flight model's no-AVL rate terms (Task 13r): AeroSandbox's vortex lattice on the balanced layout, built
    and referenced as the AVL model is (`avl.stage.vlm_rates_record`), at the cruise point AVL would have trimmed (sea
    level, the as-built mass and CG), every control at zero. Per rad, body axes, rates non-dimensional on b / 2V and
    MAC / 2V."""

    alpha_deg: float
    cl: float
    cl_p: float
    cm_q: float
    cl_r: float
    cn_p: float
    cl_beta: float
    chordwise_panels: int = Field(ge=1)
    spanwise_panels: int = Field(ge=1)
