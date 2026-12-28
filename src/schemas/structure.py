"""Structure checks of the built airframe: wing gust load factors, tail gust loads and flutter margins (all SI).

Report records only: the gust maths lives in `src.tools.structures.gust_loads`, the TN 4197 flutter estimate in
`src.tools.structures.flutter`, and `src.tools.fabrication.structure_checks` assembles these. Must not import from
`src.tools`.
"""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

_RECORD_CONFIG = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class GustLoadRecord(BaseModel):
    """One CS-VLA 341 wing gust case: speed (EAS), gust velocity, up-gust load factor and the alleviation K_g."""

    model_config = _RECORD_CONFIG

    case: str = Field(description="Gust case label: 'V_C' or 'V_Cmax'.")
    speed_ms: float = Field(gt=0.0, description="Equivalent airspeed of the case (m/s).")
    gust_ms: float = Field(description="Derived gust velocity U_de (m/s).")
    load_factor: float = Field(description="Up-gust load factor n (CS-VLA 341).")
    alleviation: float = Field(ge=0.0, description="Gust alleviation factor K_g.")
    pratt_load_factor: Optional[float] = Field(
        default=None, description="The uncapped CS-VLA 341 (Pratt) n; above `load_factor` when the lift cap applied.")
    cl_needed: Optional[float] = Field(default=None, description="The CL the uncapped gust would need, n (M/S) g / q.")
    cl_max: Optional[float] = Field(default=None, description="The clean wing's CL_max the cap is taken on.")
    down_load_factor: Optional[float] = Field(
        default=None, description="The down-gust load factor (negative): 2 - the Pratt n, capped by the wing's CL_min.")
    cl_min: Optional[float] = Field(default=None, description="The negative maximum lift coefficient the down gust is "
                                                              "capped by (CS-22 22.331(d)(1)).")


class TailGustRecord(BaseModel):
    """One tail surface's panel load: the CS-VLA 425/443 gust increment against the R35 manoeuvre load."""

    model_config = _RECORD_CONFIG

    surface: str = Field(description="Tail surface name (layout).")
    gust_panel_load_n: float = Field(ge=0.0, description="Larger panel-normal gust load over the gust cases (N).")
    r35_panel_load_n: float = Field(ge=0.0, description="R35 panel load q_max S_panel CL_max (N).")
    governing: Literal["gust", "r35"] = Field(description="Which load is larger.")
    balancing_load_included: bool = Field(description="Whether a 1 g trim balancing load was added to the gust.")


class FlutterRecord(BaseModel):
    """One surface's NACA TN 4197 flutter speed against 1.22 V_D (both true airspeed at the checked altitude)."""

    model_config = _RECORD_CONFIG

    surface: str = Field(description="'wing' or the tail surface name.")
    flutter_speed_ms: float = Field(ge=0.0, description="TN 4197 Eq. 18 flutter speed (m/s TAS); 0 when the surface "
                                                        "could not be assessed (`note` says why).")
    required_ms: float = Field(gt=0.0, description="AEP-83 UL.8: 1.22 V_D as TAS at the altitude (m/s).")
    gated: bool = Field(description="True inside TN 4197's calibrated range; False: an advisory estimate.")
    panel_aspect_ratio: float = Field(gt=0.0, description="TN 4197 panel aspect ratio L / c(0.50).")
    thickness_ratio: float = Field(gt=0.0, description="Section thickness ratio t/c.")
    passed: bool = Field(description="Flutter speed at or above the requirement.")
    note: Optional[str] = Field(None, description="Why the surface was not assessed (it then counts as failing).")
    fix_tried: Optional[str] = Field(None, exclude_if=lambda value: value is None,
                                     description="A gated surface left short: what its structure choice actually "
                                                 "tried (the wing's best fix, `wing_stiffness.fix_text`; a tail's "
                                                 "tube search, or that none ran); omitted otherwise.")


class StructureChecks(BaseModel):
    """The built airframe's gust and flutter assessment at `altitude_m` (the flutter altitude)."""

    model_config = _RECORD_CONFIG

    altitude_m: float = Field(description="Altitude of the flutter estimate (m): the service ceiling.")
    wing_gust: tuple[GustLoadRecord, ...] = Field(description="Wing gust cases (V_C, V_Cmax).")
    tail_gust: tuple[TailGustRecord, ...] = Field(description="One record per tail surface.")
    flutter: tuple[FlutterRecord, ...] = Field(description="The wing, then each tail surface.")
    notes: tuple[str, ...] = Field((), description="Flagged assumptions behind the figures.")

    @property
    def flutter_shortfalls(self) -> tuple[FlutterRecord, ...]:
        """Gated flutter records that fail; advisory (ungated) ones never count."""
        return tuple(r for r in self.flutter if r.gated and not r.passed)
