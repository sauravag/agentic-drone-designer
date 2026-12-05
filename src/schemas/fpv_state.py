"""FPV sizing output (plan Task 11) and parts list (plan Task 12): parallel types to SizingOutput and SelectedBOM
(spec section 10.2), which are not loosened. Both carry the `airframe_topology="fpv_quad"` record discriminator.

Every limit is reported with its basis ("sourced: <url> (<date>)" or "user-stated"); the notes state what is not
modelled (frame stand-in, wiring, ESC efficiency basis, the thrust-table gate, unpublished draws).
"""

import math
from typing import Any, Final, Literal, Optional

from pydantic import (BaseModel, ConfigDict, Field, ModelWrapValidatorHandler, computed_field, field_validator,
                      model_validator)

from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvEsc, FpvFlightController, FpvGoggles, FpvGps,
                                        FpvMotor, FpvPack, FpvPart, FpvPropeller, FpvReceiver, FpvVtx)
from src.schemas.fpv_references import CommercialFrame
from src.schemas.fpv_requirements import FpvProfile

# The mass breakdown's keys: motors and propellers are the four rotors' total; gps is 0 when none is fitted.
MASS_KEYS: Final[tuple[str, ...]] = ("frame", "motors", "propellers", "esc", "pack", "flight_controller", "gps",
                                     "receiver", "camera", "vtx", "antenna", "payload")
AIR_MASS_KEY: Final[str] = "air_mass_kg"  # FpvBOM's computed field, written to bom.json for readers
AIR_MASS_REL_TOL: Final[float] = 1e-9  # a saved air mass must equal the recomputed one (JSON float round trip)


class FpvSizingOutput(BaseModel):
    """One sized FPV quad: the chosen part set at its own MTOW, its limits and their bases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    airframe_topology: Literal["fpv_quad"] = "fpv_quad"
    fpv_profile: FpvProfile
    prop_size_in: int
    mtow_kg: float = Field(gt=0.0)
    dod_group: Literal[1, 2, 3]
    mass_breakdown: dict[str, float]

    thrust_to_weight: float  # full throttle on the sagged pack
    thrust_to_weight_min: float
    thrust_to_weight_basis: str
    flight_time_min: float  # hover, after the battery reserve
    flight_time_min_required: Optional[float] = None
    flight_time_basis: Optional[str] = None
    weight_cap_kg: Optional[float] = None
    weight_cap_basis: Optional[str] = None

    hover_throttle: float
    hover_power_w: float  # four rotors' bus power in hover (ESC loss included), hotel load excluded
    hotel_power_w: float  # published draws + payload power
    full_throttle_current_a: float  # one motor, charged pack, the worst of the stated site and sea-level ISA air
    pack_current_a: float  # true battery current at full throttle, charged pack, the worst of the same two airs

    motor_name: str
    propeller_name: str
    esc_name: str
    pack_name: str
    flight_controller_name: str
    gps_name: Optional[str] = None
    receiver_name: str
    camera_name: str
    vtx_name: str
    antenna_name: str
    frame_stand_in_name: str

    unpowered: tuple[str, ...] = ()  # parts whose draw is unpublished: left out of hotel power, never estimated
    left_out: tuple[str, ...] = ()  # other items not modelled (wiring; motor mass basis), never estimated
    notes: tuple[str, ...] = ()

    @field_validator("mass_breakdown")
    @classmethod
    def _mass_keys(cls, value: dict[str, float]) -> dict[str, float]:
        if set(value) != set(MASS_KEYS):
            raise ValueError(f"mass_breakdown keys must be {MASS_KEYS}, got {tuple(value)}")
        return value


class FpvBOM(BaseModel):
    """The FPV quad's parts list: the sized parts taken by name from the catalogue, plus the ground kit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    airframe_topology: Literal["fpv_quad"] = "fpv_quad"
    motor: FpvMotor
    motor_count: Literal[4] = 4  # one motor and one propeller per rotor
    propeller: FpvPropeller
    esc: FpvEsc  # a single 4-in-1
    pack: FpvPack
    flight_controller: FpvFlightController
    gps: Optional[FpvGps] = None
    receiver: FpvReceiver
    camera: FpvCamera
    vtx: FpvVtx
    antenna: FpvAntenna
    frame: CommercialFrame  # the phase-1 mass stand-in: not bought, not priced
    goggles: Optional[FpvGoggles] = None  # ground kit: not in the air mass
    notes: tuple[str, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def _saved_air_mass(cls, data: Any, handler: ModelWrapValidatorHandler["FpvBOM"]) -> "FpvBOM":
        """A saved bom.json carries the computed air mass: accept it only when it equals the recomputed value."""
        if not isinstance(data, dict) or AIR_MASS_KEY not in data:
            return handler(data)
        saved = data[AIR_MASS_KEY]
        bom = handler({k: v for k, v in data.items() if k != AIR_MASS_KEY})
        if not isinstance(saved, (int, float)) or not math.isclose(saved, bom.air_mass_kg, rel_tol=AIR_MASS_REL_TOL):
            raise ValueError(f"{AIR_MASS_KEY} {saved!r} does not match the parts' {bom.air_mass_kg!r} kg")
        return bom

    @property
    def electronics(self) -> tuple[FpvPart, ...]:
        """The flight controller, the GPS when fitted, the receiver, camera, VTX and antenna."""
        fitted: tuple[Optional[FpvPart], ...] = (self.flight_controller, self.gps, self.receiver, self.camera,
                                                 self.vtx, self.antenna)
        return tuple(p for p in fitted if p is not None)

    @property
    def parts_to_buy(self) -> tuple[FpvPart, ...]:
        """Every distinct part to buy, once each (the frame stand-in is not bought; the goggles are, as ground kit).
        How many of each: `buy_quantities`."""
        ground: tuple[FpvPart, ...] = () if self.goggles is None else (self.goggles,)
        return (self.motor, self.propeller, self.esc, self.pack) + self.electronics + ground

    @property
    def buy_quantities(self) -> tuple[tuple[FpvPart, int], ...]:
        """(part, count) in `parts_to_buy` order: one motor and one propeller per rotor, every other part once
        (review M-11, so a later cost step does not under-count; spare propellers are not counted)."""
        per_rotor: tuple[FpvPart, ...] = (self.motor, self.propeller)
        return tuple((part, self.motor_count if part in per_rotor else 1) for part in self.parts_to_buy)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def air_mass_kg(self) -> float:
        """What flies, payload aside: frame + rotors x (motor + propeller) + ESC + pack + electronics (wiring not
        modelled); the goggles stay on the ground."""
        rotors: float = self.motor_count * (self.motor.mass_kg + self.propeller.mass_kg)
        return (self.frame.mass_kg + rotors + self.esc.mass_kg + self.pack.mass_kg
                + sum(p.mass_kg for p in self.electronics))
