"""The AVL record saved with a run: one AVL session after the CAD stage (`src.tools.avl`), all SI.

AVL (Athena Vortex Lattice 3.52, Drela and Youngren, MIT) runs on the lifting surfaces of the balanced layout with the
as-built mass, CG (height included) and inertias. Every derivative here is already in the app's frame and signs: body
axes about the as-built CG (x forward, z down, per radian, rates non-dimensional as pb/2V, qc/2V, rb/2V), rotated from
AVL's stability axes at the point's own trim angle, and control derivatives per radian of the app's command (aileron
positive right roll, elevator and each ruddervator panel trailing edge down, rudder trailing edge left). Must not import
from `src.tools`.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

_CONFIG = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

AvlPointName = Literal["cruise", "near_stall", "stall"]
# AVL's control variables: the tractor's three surfaces, or a V-tail's pitch (both trailing edges down) and yaw (right
# panel trailing edge down, left up) mixer variables, from which one panel alone is half their sum or difference.
AvlControlName = Literal["aileron", "elevator", "rudder", "rv_pitch", "rv_yaw"]
POINT_WORDS: dict[str, str] = {"cruise": "cruise", "near_stall": "1.1 V_S", "stall": "CL_max"}


class AvlControl(BaseModel):
    """Derivatives per radian of one AVL control variable (body axes, the app's command sign)."""

    model_config = _CONFIG

    name: AvlControlName
    cl: float = Field(description="Lift coefficient.")
    cy: float = Field(description="Side force coefficient.")
    cl_roll: float = Field(description="Rolling moment coefficient.")
    cm: float = Field(description="Pitching moment coefficient.")
    cn: float = Field(description="Yawing moment coefficient.")


class AvlPoint(BaseModel):
    """One trimmed level-flight point: alpha to CL = W / qS, aileron to no roll, pitch to no pitch, yaw to no yaw."""

    model_config = _CONFIG

    name: AvlPointName
    speed_ms: float = Field(gt=0.0)
    cl_trim: float = Field(description="The lift coefficient trimmed to, W / (q S).")
    alpha_deg: float = Field(description="Angle of the body x axis to the air at trim.")
    pitch_trim_deg: float = Field(description="Elevator, or each ruddervator panel, to trim (+ trailing edge down).")
    pitch_trim_with_pod_deg: float = Field(
        description="The same with the app's handbook pod moment (Nelson) added to AVL's surfaces.")
    aileron_trim_deg: float
    yaw_trim_deg: float
    cl_alpha: float
    cl_q: float
    cm_alpha: float
    cm_q: float
    cy_beta: float
    cl_beta: float
    cn_beta: float
    cy_p: float
    cy_r: float
    cl_p: float
    cl_r: float
    cn_p: float
    cn_r: float
    x_np_m: float = Field(description="AVL's neutral point of the lifting surfaces alone (no pod), aft of the nose.")
    controls: tuple[AvlControl, ...]

    def control(self, name: AvlControlName) -> Optional[AvlControl]:
        return next((c for c in self.controls if c.name == name), None)


class AvlApparentMass(BaseModel):
    """AVL's apparent (air) mass and inertia of the lifting surfaces, geometry axes (kg, kg m^2; Ixz = +sum m x z)."""

    model_config = _CONFIG

    mxx: float
    myy: float
    mzz: float
    ixx: float
    iyy: float
    izz: float
    ixz: float


class AvlResult(BaseModel):
    """What the one AVL session per design found, and how it was run."""

    model_config = _CONFIG

    version: str = Field(description="AVL's version as its banner prints it.")
    chordwise_vortices: int = Field(gt=0)
    spanwise_vortices: int = Field(gt=0, description="Spanwise vortices on one wing half; tails pro rata.")
    trailing_leg_forces: bool
    tail: Literal["conventional", "v"]
    z_cg_m: float = Field(description="The as-built CG height the run used (CAD axes, z up).")
    pod_cm_alpha_per_rad: float = Field(description="The app's handbook pod term added to the trims (Nelson).")
    pitch_travel_deg: float = Field(gt=0.0, description=(
        "What a full pitch command moves the pitch surface: the elevator's throw, or a ruddervator's through the "
        "V-tail mixer."))
    points: tuple[AvlPoint, ...]
    apparent_mass: AvlApparentMass
    seconds: float = Field(ge=0.0, description="Wall time of the AVL session.")

    def point(self, name: AvlPointName) -> AvlPoint:
        found = next((p for p in self.points if p.name == name), None)
        if found is None:
            raise KeyError(f"the AVL record has no {name!r} point; it has {[p.name for p in self.points]}")
        return found

    def trim_shortfall(self) -> Optional[str]:
        """Why the aircraft cannot be trimmed in pitch (the travel needed, with the pod's moment, exceeds what a full
        pitch command gives at some point), or None."""
        worst = max(self.points, key=lambda p: abs(p.pitch_trim_with_pod_deg))
        if abs(worst.pitch_trim_with_pod_deg) <= self.pitch_travel_deg:
            return None
        surface = "each ruddervator" if self.tail == "v" else "the elevator"
        return (f"it cannot be trimmed in pitch: at {POINT_WORDS[worst.name]} ({worst.speed_ms:.1f} m/s) "
                f"{surface} needs {worst.pitch_trim_with_pod_deg:+.1f} deg and a full pitch command gives "
                f"{self.pitch_travel_deg:.0f} deg (AVL with the pod's moment)")
