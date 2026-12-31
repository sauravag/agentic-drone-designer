"""Propulsion operating points produced by the propulsor model (spec 6.4)."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from src.schemas.assumptions import Chemistry
from src.schemas.pack_draw import PackDraw

PropulsorRole = Literal["cruise", "lift"]


class OperatingPoint(BaseModel):
    """One flight point solved for one propulsor. `prop_efficiency` is T V / P_shaft in forward flight and the
    figure of merit in hover (airspeed 0), times the installation factor in both. `sagged` echoes whether the
    bus voltage the point was solved at is the end-of-reserve loaded voltage."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    flight_point: str = Field(..., min_length=1, max_length=60)
    propulsor: PropulsorRole
    rpm: float = Field(..., gt=0)
    current_a: float = Field(..., gt=0)
    throttle: float = Field(..., gt=0, le=1.0)  # motor voltage / bus voltage (ESC duty)
    prop_efficiency: float = Field(..., gt=0)
    motor_efficiency: float = Field(..., gt=0, le=1.0)
    tip_mach: float = Field(..., gt=0)
    electrical_power_w: float = Field(..., gt=0)  # drawn from the bus, ESC loss included
    sagged: bool
    # The flight point's duration (s); None in records written before it was stored (readers then treat only the
    # installed-peak hover point as a transient).
    duration_s: Optional[float] = Field(None, ge=0)


SetKey = tuple[int, str, str, Optional[str], Optional[str]]


def _as_saved(match: "PropulsionMatch") -> dict[str, object]:
    """A match's fields as a saved record holds them (without the working `matched_draw`)."""
    return {name: value for name, value in match.__dict__.items() if name != "matched_draw"}


class PropulsionMatch(BaseModel):
    """The matched propulsion set (spec 6.4) with its operating points. `efficiencies` per flight point name:
    forward phases T V / P_electrical, hover phases ideal induced power / P_electrical (what sizing consumes).
    `propulsion_mass_kg` is the hardware only: cruise motor + propeller + ESC, plus lift motor + rotor + ESC per
    lift rotor."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cell_name: str = Field(..., min_length=1, max_length=120)
    series: int = Field(..., ge=1, le=1_000)
    cruise_motor: str = Field(..., min_length=1, max_length=120)
    cruise_propeller: str = Field(..., min_length=1, max_length=120)
    cruise_esc: str = Field(..., min_length=1, max_length=120)
    lift_motor: Optional[str] = Field(None, min_length=1, max_length=120)
    lift_rotor: Optional[str] = Field(None, min_length=1, max_length=120)
    lift_esc: Optional[str] = Field(None, min_length=1, max_length=120)
    operating_points: tuple[OperatingPoint, ...] = Field(..., min_length=1)
    efficiencies: Mapping[str, float]  # read-only view (a frozen model must not hand out a mutable dict)
    propulsion_mass_kg: float = Field(..., gt=0)
    notes: tuple[str, ...] = ()
    # The parts' own masses and diameters and the cell chemistry, so readers need no catalogue lookup by name.
    # None in records written before they were stored (readers then look the parts up by name).
    cruise_motor_kg: Optional[float] = Field(None, gt=0)
    cruise_propeller_kg: Optional[float] = Field(None, gt=0)
    cruise_esc_kg: Optional[float] = Field(None, gt=0)
    lift_motor_kg: Optional[float] = Field(None, gt=0)
    lift_rotor_kg: Optional[float] = Field(None, gt=0)
    lift_esc_kg: Optional[float] = Field(None, gt=0)
    cruise_propeller_diameter_m: Optional[float] = Field(None, gt=0)
    lift_rotor_diameter_m: Optional[float] = Field(None, gt=0)
    cell_chemistry: Optional[Chemistry] = None
    cruise_torque_bound_nm: Optional[float] = Field(None, gt=0, description=(
        "An upper bound on the cruise motor's driving torque on its shaft (N m): the greatest torque its "
        "propeller's table holds at any rpm up to the motor's no-load speed kv (V - i0 R) on a fully charged pack, kv "
        "as the catalogue gives it (no tolerance applied), at every airspeed from rest to the design's dive speed V_D, "
        "in the densest air of the matched points or ISA sea level (`propulsion.torque_bound`). The loaded motor never "
        "turns faster. The windmilling or braking torque (past zero thrust) is not bounded. None when not known: a "
        "record from before 2026-12-29, a motor without its winding's constants, or a no-load speed past the "
        "propeller's table (said in the notes); the kit then says the torque is not checked."))
    cruise_no_load_rpm: Optional[float] = Field(None, gt=0, description=(
        "The cruise motor's no-load speed on a fully charged pack, kv (V - i0 R) (rpm): the most it turns, the speed "
        "the torque bound runs to, and the propeller's spin in the kit's gyroscopic moment. None when not computed."))
    # The draw the set was matched on (`MatchContext.draw`): a matched pass prices its hotel load at it
    # (`sizing.hotel_price`). It travels with the record by value, so a copy of the set keeps it; it is a working
    # figure of the sizing, not part of the design: left out of what is saved and of equality (`__eq__`), as
    # `MatchContext.draw` is. A record loaded from JSON has none (a matched electric pass then refuses to price).
    matched_draw: Optional[PackDraw] = Field(None, exclude=True)

    def __eq__(self, other: object) -> bool:
        """Equal as saved records: every field but the working `matched_draw`."""
        if not isinstance(other, PropulsionMatch):
            return NotImplemented
        return _as_saved(self) == _as_saved(other)

    __hash__ = None  # type: ignore[assignment]  # not hashable (its efficiencies are a mapping view); eq is by value

    @field_validator("efficiencies", mode="after")
    @classmethod
    def _read_only(cls, value: Mapping[str, float]) -> Mapping[str, float]:
        return MappingProxyType(dict(value))

    @field_serializer("efficiencies")
    def _plain(self, value: Mapping[str, float]) -> dict[str, float]:
        return dict(value)

    @property
    def set_key(self) -> SetKey:
        """What "the set" means for the outer sizing loop's convergence: (S, cruise motor winding, cruise
        propeller, lift motor winding, lift rotor)."""
        return self.series, self.cruise_motor, self.cruise_propeller, self.lift_motor, self.lift_rotor
