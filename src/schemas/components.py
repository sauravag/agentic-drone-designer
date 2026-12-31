"""COTS hardware schemas. Column names follow SRS §4.2; `capacity_wh` and `bsfc_kg_kwh` are
catalog (I/O-boundary) units and are exposed in SI via `capacity_j` / `bsfc_kg_per_j`."""

import math
from typing import Annotated, Any, Final, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ModelWrapValidatorHandler, computed_field, model_validator

from src.schemas.assumptions import Chemistry
from src.schemas.pack_draw import PackDraw
from src.schemas.requirements import CUBE_ORANGE_PLUS, CUSTOM_PAYLOAD, FlightControllerId
# SensorType is defined in requirements to avoid an import cycle; components.SensorType stays importable.
from src.schemas.requirements import SensorType  # noqa: F401  (re-exported)
from src.schemas.retired_payloads import retire_part_sensor
from src.units import KWH_TO_J, WH_TO_J

# Any length >= 3 m on a single component almost certainly means a mm/inch unit leak.
Length = Annotated[float, Field(gt=0, lt=3.0)]
Power = Annotated[float, Field(gt=0, le=250_000.0)]
Voltage = Annotated[float, Field(gt=0, le=1_000.0)]

MIN_SPECIFIC_ENERGY_WH_KG: float = 80.0
MAX_SPECIFIC_ENERGY_WH_KG: float = 500.0
# A pack built at exactly a limit (capacity / (capacity / specific energy)) can land a rounding error past it.
SPECIFIC_ENERGY_REL_TOL: float = 1e-9
MIN_VTOL_ROTORS: int = 4


class _Component(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: Optional[int] = None
    name: str = Field(..., min_length=1, max_length=120)
    mass_kg: float = Field(..., gt=0, le=200.0)


class CruiseMotor(_Component):
    max_power_w: Power
    continuous_power_w: Power
    kv: float = Field(..., gt=0, le=5_000.0)
    voltage_v: Voltage  # the winding's MAX rated voltage (rated cells x 4.2 V)
    diameter_m: Length
    length_m: Length
    # Equivalent-circuit constants (catalogue estimates); None on legacy rows, which matching skips.
    rm_ohm: Optional[float] = Field(None, gt=0, le=10.0)
    i0_a: Optional[float] = Field(None, gt=0, le=500.0)
    max_current_a: Optional[float] = Field(None, gt=0, le=2_000.0)

    @model_validator(mode="after")
    def _continuous_within_max(self) -> "CruiseMotor":
        if self.continuous_power_w > self.max_power_w:
            raise ValueError("continuous_power_w cannot exceed max_power_w")
        return self


class VtolMotor(_Component):
    max_thrust_n: float = Field(..., gt=0, le=20_000.0)
    max_power_w: Power
    voltage_v: Voltage  # the winding's MAX rated voltage (rated cells x 4.2 V)
    diameter_m: Length
    length_m: Length
    # Winding KV (catalogue estimate) and equivalent-circuit constants; None on legacy rows.
    kv: Optional[float] = Field(None, gt=0, le=5_000.0)
    rm_ohm: Optional[float] = Field(None, gt=0, le=10.0)
    i0_a: Optional[float] = Field(None, gt=0, le=500.0)
    max_current_a: Optional[float] = Field(None, gt=0, le=2_000.0)


class Esc(_Component):
    continuous_current_a: float = Field(..., gt=0, le=2_000.0)
    burst_current_a: float = Field(..., gt=0, le=3_000.0)
    max_voltage_v: Voltage
    efficiency: float = Field(..., ge=0.5, le=1.0)
    length_m: Length
    width_m: Length
    height_m: Length


class IceGenerator(_Component):
    continuous_power_w: Power
    bsfc_kg_kwh: float = Field(..., ge=0.2, le=1.5)
    fuel_type: Literal["gasoline", "jp8", "diesel"]
    length_m: Length
    width_m: Length
    height_m: Length
    # Regulated DC output voltage of a voltage variant; None on the legacy (unregulated) rows.
    output_voltage_v: Optional[Voltage] = None

    @property
    def bsfc_kg_per_j(self) -> float:
        return self.bsfc_kg_kwh / KWH_TO_J


def _check_specific_energy(capacity_wh: float, mass_kg: float, name: str) -> None:
    e_spec: float = capacity_wh / mass_kg
    slack: float = 1.0 + SPECIFIC_ENERGY_REL_TOL
    if not MIN_SPECIFIC_ENERGY_WH_KG / slack <= e_spec <= MAX_SPECIFIC_ENERGY_WH_KG * slack:
        raise ValueError(f"non-physical specific energy {e_spec:.0f} Wh/kg for {name}")


CellClass = Literal["energy", "power", "pack"]


class Cell(_Component):
    """One cell a pack is built from (Task 13j: no estimate rows). `cell_class` "energy" or "power": a maker's cell read
    from its datasheet (`pack_rules.CELL_CLASS_BASIS`); "pack": the per-cell share of a named maker's pack (its stated
    energy, mass and box over its cell count), so no pack overhead is added on top. `max_current_a` is the maker's
    maximum continuous discharge without a temperature cut-off where the sheet gives one (`current_basis` quotes it);
    the higher rating, with its condition, is `peak_current_a` and is not used for sizing. `tentative`: the source is a
    draft or tentative specification."""

    chemistry: Chemistry
    nominal_voltage_v: float = Field(..., gt=0, le=5.0)
    max_voltage_v: float = Field(..., gt=0, le=5.0)  # fully charged
    capacity_wh: float = Field(..., gt=0, le=2_000.0)
    max_current_a: float = Field(..., gt=0, le=1_000.0)  # max continuous discharge
    length_m: Length
    width_m: Length
    height_m: Length
    cell_class: CellClass
    maker: Optional[str] = Field(None, min_length=1, max_length=80)
    capacity_ah: Optional[float] = Field(None, gt=0, le=500.0)  # the rated capacity the source states
    capacity_basis: Optional[str] = Field(None, min_length=1, max_length=400)
    current_basis: Optional[str] = Field(None, min_length=1, max_length=400)
    peak_current_a: Optional[float] = Field(None, gt=0, le=2_000.0)
    peak_current_basis: Optional[str] = Field(None, min_length=1, max_length=400)
    mass_basis: Optional[str] = Field(None, min_length=1, max_length=400)
    source: Optional[str] = Field(None, min_length=1, max_length=400)
    source_revision: Optional[str] = Field(None, min_length=1, max_length=200)
    source_date: Optional[str] = Field(None, min_length=1, max_length=100)
    tentative: bool = False
    note: Optional[str] = Field(None, min_length=1, max_length=600)
    # Whether a small builder can buy it (`cells_catalog.AVAILABILITY`): "confirmed" where a seller lists it with a
    # price. The automatic choice takes only final-sheet, confirmed cells (`packs.offered_cells`).
    availability: Literal["confirmed", "unconfirmed"] = "unconfirmed"
    availability_source: Optional[str] = Field(None, min_length=1, max_length=600)
    # The rules borrowed from other cells for want of its own data (a silicon-anode cell), in words; None: none.
    rule_stand_ins: Optional[str] = Field(None, min_length=1, max_length=600)

    @model_validator(mode="after")
    def _physical(self) -> "Cell":
        if self.max_voltage_v <= self.nominal_voltage_v:
            raise ValueError(f"{self.name}: max voltage must exceed the nominal voltage")
        _check_specific_energy(self.capacity_wh, self.mass_kg, self.name)
        return self

    @property
    def rated_ah(self) -> float:
        """The maker's rated capacity (Ah); rated energy over nominal voltage where none is stated."""
        return self.capacity_ah if self.capacity_ah is not None else self.capacity_wh / self.nominal_voltage_v

    @property
    def is_pouch(self) -> bool:
        """A flat cell (thinner than it is wide); round cells are length x diameter x diameter."""
        return self.height_m < self.width_m


class Battery(_Component):
    chemistry: Chemistry
    capacity_wh: float = Field(..., gt=0, le=100_000.0)
    max_c_rate: float = Field(..., gt=0, le=100.0)
    voltage_v: Voltage
    length_m: Length
    width_m: Length
    height_m: Length
    # A pack built from cells (`build_pack`); None on the fixed catalogue packs and on legacy bom.json.
    cell_name: Optional[str] = Field(None, min_length=1, max_length=120)
    series: Optional[int] = Field(None, ge=1, le=1_000)
    parallel: Optional[int] = Field(None, ge=1, le=10_000)

    @model_validator(mode="after")
    def _physical_specific_energy(self) -> "Battery":
        _check_specific_energy(self.capacity_wh, self.mass_kg, self.name)
        return self

    @property
    def capacity_j(self) -> float:
        return self.capacity_wh * WH_TO_J

    @property
    def specific_energy_wh_kg(self) -> float:
        return self.capacity_wh / self.mass_kg

    @property
    def max_power_w(self) -> float:
        # A C-rate of 1 drains the full capacity in one hour, so P_max = E[Wh] * C.
        return self.capacity_wh * self.max_c_rate


class Propeller(_Component):
    diameter_m: float = Field(..., gt=0, le=2.5)
    pitch_m: float = Field(..., gt=0, le=2.0)
    max_power_w: Power
    application: Literal["cruise", "vtol"]
    is_folding: bool = False


PayloadMount = Literal["external", "internal", "internal_window"]


class _SupplyRange(BaseModel):
    """A bus-fed part's sourced input-voltage range (final review I1, ruling F-1); None where no source gives it. The
    connection table feeds the part straight from the pack only inside a known range, else from a regulated rail."""

    supply_min_v: Optional[float] = Field(default=None, gt=0, le=1_000.0)
    supply_max_v: Optional[float] = Field(default=None, gt=0, le=1_000.0)

    @model_validator(mode="after")
    def _ordered_range(self) -> "_SupplyRange":
        if self.supply_min_v is not None and self.supply_max_v is not None and self.supply_min_v > self.supply_max_v:
            raise ValueError("supply_min_v cannot exceed supply_max_v")
        return self


class Payload(_Component, _SupplyRange):
    # None only on a saved part whose sensor type left the catalogue (retired_payloads); it carries its mount
    sensor_type: Optional[SensorType]
    mount: Optional[PayloadMount] = None  # None: derived from sensor_type (payload_mount.mount_of)
    power_w: float = Field(..., ge=0, le=5_000.0)
    length_m: Length
    width_m: Length
    height_m: Length
    vendor: Optional[str] = None  # None: a generic sensor class (what Custom payloads are matched against)
    reference_price_usd: Optional[str] = None  # display only, researched 2026-11-18

    @model_validator(mode="before")
    @classmethod
    def _retired_sensor_as_unstated(cls, data: Any) -> Any:
        """A saved LiDAR row (removed 2026-12-17) loads with no sensor type, at the mount it was built with."""
        return retire_part_sensor(data)


class _Avionics(_Component):
    """Not a catalog lookup: built from DesignAssumptions; the price is reference text, never a design input."""

    # None: the vendor gives no figure; the power budget counts a named estimate (avionics_set.POWER_ESTIMATE_W)
    power_w: Optional[float] = Field(default=None, ge=0, le=1_000.0)
    reference_price_usd: str = Field(..., min_length=1, max_length=120)


class FlightController(_Avionics):
    pass


class CompanionComputer(_Avionics, _SupplyRange):
    pass


class _CataloguePart(_Component):
    """A researched avionics catalogue row. Every figure that no source gave stays None (never an invented value):
    `power_w` None = not documented; dimensions None = not documented. The price is display text, never an input."""

    vendor: Optional[str] = None
    power_w: Optional[float] = Field(default=None, ge=0, le=1_000.0)
    length_m: Optional[float] = Field(default=None, gt=0, lt=3.0)
    width_m: Optional[float] = Field(default=None, gt=0, lt=3.0)
    height_m: Optional[float] = Field(default=None, gt=0, lt=3.0)
    reference_price_usd: Optional[str] = Field(default=None, min_length=1, max_length=160)


class GpsUnit(_CataloguePart):
    ardupilot_gps_type: int = Field(..., ge=0, le=100)  # GPS1_TYPE (9 = DroneCAN)
    has_compass: bool
    can_protocol: str = Field(..., min_length=1, max_length=60)


class AirspeedSensor(_CataloguePart):
    ardupilot_arspd_type: int = Field(..., ge=0, le=100)  # ARSPD_TYPE
    bus: str = Field(..., min_length=1, max_length=40)  # "i2c" or "dronecan"
    mass_includes: Optional[str] = Field(default=None, min_length=1, max_length=160)  # what `mass_kg` covers
    # The same, structured (what sizing keys the like-for-like pitot/tubing allowance on): the sensor alone, the
    # sensor with its pitot tube (tubing not in the mass), the complete installed set, or not stated by the vendor.
    # Default "unstated": records written before the field load (every catalogue row states it).
    mass_covers: Literal["sensor", "sensor+pitot", "complete", "unstated"] = "unstated"
    pitot_length_m: Optional[float] = Field(default=None, gt=0, lt=3.0)  # None: not listed by the vendor
    pitot_diameter_m: Optional[float] = Field(default=None, gt=0, lt=1.0)


PowerInterface = Literal["analog", "i2c", "dronecan"]
# The monitor interface a BATT_MONITOR backend reads (Plane-4.7.2 AP_BattMonitor_Params.cpp): 4 analog V/I, 21 INA2XX
# over I2C, 8 DroneCAN-BatteryInfo. A record written before `PowerModule.interface` takes it from its BATT_MONITOR.
INTERFACE_BY_BATT_MONITOR: Final[dict[int, PowerInterface]] = {4: "analog", 21: "i2c", 8: "dronecan"}


class PowerModule(_CataloguePart):
    max_voltage_v: Voltage  # highest input voltage the module is rated for
    # Lowest input voltage the module is rated for (ruling K-21, sourced); None when no source states it (then no
    # lower bound is applied) and in records saved before the field
    min_voltage_v: Optional[Voltage] = None
    max_current_a: float = Field(..., gt=0, le=2_000.0)  # continuous, as shipped
    batt_monitor: int = Field(..., ge=0, le=100)  # BATT_MONITOR
    volt_mult: Optional[float] = Field(default=None, gt=0, le=1_000.0)  # BATT_VOLT_MULT (analog modules only)
    amp_per_volt: Optional[float] = Field(default=None, gt=0, le=10_000.0)  # BATT_AMP_PERVLT (analog modules only)
    interface: PowerInterface  # how the flight controller reads it (final review I2, ruling F-2)

    @model_validator(mode="before")
    @classmethod
    def _legacy_interface(cls, data: object) -> object:
        """A record saved before the field: the interface its BATT_MONITOR backend reads."""
        if isinstance(data, dict) and "interface" not in data and data.get("batt_monitor") in INTERFACE_BY_BATT_MONITOR:
            return {**data, "interface": INTERFACE_BY_BATT_MONITOR[data["batt_monitor"]]}
        return data


class RcReceiver(_CataloguePart):
    protocol: str = Field(..., min_length=1, max_length=40)
    rc_protocols_bit: int = Field(..., ge=0, le=31)  # bit number in RC_PROTOCOLS
    rated_range_km: Optional[float] = Field(default=None, gt=0, le=1_000.0)  # None: no vendor range figure found


class TelemetryLink(_CataloguePart, _SupplyRange):
    band: str = Field(..., min_length=1, max_length=120)
    rated_range_km: float = Field(..., gt=0, le=1_000.0)
    ground_unit_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    ground_mass_kg: Optional[float] = Field(default=None, gt=0, le=200.0)  # None: not documented separately
    serial_protocol: int = Field(..., ge=-1, le=100)  # SERIALn_PROTOCOL (2 = MAVLink 2)
    # False: no serial port (USB/RNDIS or Ethernet only), so no SERIALn_PROTOCOL is wired; `serial_protocol` then
    # names the MAVLink protocol carried over that link. Default True: records written before the field load.
    has_serial_port: bool = True
    power_basis: Optional[str] = Field(default=None, min_length=1, max_length=160)  # which published figure `power_w` is
    # Typical/average draw where the source gives one (mission energy uses it); None: only `power_w` is published.
    typical_power_w: Optional[float] = Field(default=None, ge=0, le=1_000.0)
    range_inferred: bool = False  # True: `rated_range_km` is not a published result for this exact unit/pair
    range_note: Optional[str] = Field(default=None, min_length=1, max_length=300)  # why, and what is unstated


class ComponentNeeds(BaseModel):
    """SI requirements emitted by the sizing engine and consumed by the matcher."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cruise_power_w: float = Field(..., gt=0)
    battery_energy_j: float = Field(..., gt=0)  # delivered under load, the reserve included
    battery_peak_power_w: float = Field(..., gt=0)
    # The draw sizing built the pack for (Task 13j); None only for needs not built from a sizing (`pack_draw` refuses).
    battery_draw: Optional[PackDraw] = None
    payload_mass_kg: float = Field(..., gt=0)
    payload_sensor_type: Optional[SensorType] = None
    payload_power_w: Optional[float] = Field(default=None, ge=0)
    # The power sizing booked for a Custom payload (its stated power, ruling K-17); None for a named model (booked at
    # its datasheet row) and in needs built before it
    payload_booked_power_w: Optional[float] = Field(default=None, ge=0)
    # The sensor type the user stated for a Custom payload (sets the booked part's sensor and mount); None for a named
    # model and when unstated. Distinct from `payload_sensor_type`, the class-match filter, which stays unset.
    payload_stated_sensor_type: Optional[SensorType] = None
    battery_chemistry: Optional[Chemistry] = None
    vtol_thrust_per_motor_n: Optional[float] = Field(default=None, gt=0)
    vtol_motor_count: int = Field(default=MIN_VTOL_ROTORS, ge=MIN_VTOL_ROTORS, le=8)
    generator_power_w: Optional[float] = Field(default=None, gt=0)
    # The genset mass sizing booked (ruling L-17: the BOM's own pick); select_bom refuses a different one. None for an
    # electric design and in needs built before it.
    generator_booked_kg: Optional[float] = Field(default=None, gt=0)
    flight_controller: FlightControllerId = CUBE_ORANGE_PLUS
    companion_computer: bool = False
    payload_model: str = CUSTOM_PAYLOAD  # a catalogue name is used as-is; Custom is matched by mass
    # The matched propulsion set (sizing's PropulsionMatch): the BOM takes these parts by name and builds the pack
    # from `cell_name` x `battery_series`. None only for needs built without a matched sizing.
    cruise_motor_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    cruise_propeller_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    cruise_esc_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vtol_motor_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vtol_propeller_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vtol_esc_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    cell_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    battery_series: Optional[int] = Field(default=None, ge=1, le=1_000)
    # The box (length, width, height) sizing arranged the pack in; None, and left out of a dump, for its default one.
    battery_box_m: Optional[tuple[Length, Length, Length]] = Field(default=None, exclude_if=lambda value: value is None)
    # The named avionics sizing chose (SizingOutput.avionics_set), taken by name. None for a record sized before
    # named avionics (or, for the airspeed sensor, when none is fitted).
    gps_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    airspeed_sensor_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    power_module_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    rc_receiver_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    telemetry_link_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    avionics_notes: tuple[str, ...] = ()

    @property
    def pack_draw(self) -> PackDraw:
        """The draw sizing built the pack for; ValueError for needs without one (no fallback: development mode)."""
        if self.battery_draw is None:
            raise ValueError("the needs carry no pack draw: size the design first (`SizingOutput.battery_draw`)")
        return self.battery_draw


HARDWARE_MASS_KEY: Final[str] = "total_hardware_mass_kg"  # SelectedBOM's computed field, written to bom.json
# A saved total must equal the recomputed one: the JSON float round trip, the same basis as fpv_state.AIR_MASS_REL_TOL.
HARDWARE_MASS_REL_TOL: Final[float] = 1e-9


class SelectedBOM(BaseModel):
    """Discrete COTS bill of materials. Serialises directly to bom.json."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cruise_motor: CruiseMotor
    cruise_propeller: Propeller
    battery: Battery
    payload: Payload  # the parts-list line: a named model's row, or the generic class a Custom payload is matched to
    # The payload as sized and built (ruling K-17): a Custom payload's class envelope at the stated mass and power.
    # None for a named model (booked at its row) and in bom.json written before it; `built_payload` resolves both.
    payload_booked: Optional[Payload] = None
    cruise_esc: Optional[Esc] = None  # None only in bom.json written before propulsion matching
    vtol_motor: Optional[VtolMotor] = None
    vtol_propeller: Optional[Propeller] = None
    vtol_esc: Optional[Esc] = None  # one per lift rotor; None without rotors or in pre-matching bom.json
    vtol_motor_count: int = 0
    ice_generator: Optional[IceGenerator] = None
    flight_controller: Optional[FlightController] = None  # None only in bom.json written before the avionics choice
    companion_computer: Optional[CompanionComputer] = None
    # The named avionics (None in bom.json written before them; airspeed None when no sensor is fitted). The datalink
    # is the air unit only. `avionics_notes`: selection notes and the parts budgeted at a power estimate.
    gps: Optional[GpsUnit] = None
    airspeed_sensor: Optional[AirspeedSensor] = None
    power_module: Optional[PowerModule] = None
    rc_receiver: Optional[RcReceiver] = None
    telemetry_link: Optional[TelemetryLink] = None
    avionics_notes: tuple[str, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def _saved_hardware_mass(cls, data: Any, handler: ModelWrapValidatorHandler["SelectedBOM"]) -> "SelectedBOM":
        """A saved bom.json carries the computed total: accept it only when it equals the recomputed value."""
        if not isinstance(data, dict) or HARDWARE_MASS_KEY not in data:
            return handler(data)
        saved = data[HARDWARE_MASS_KEY]
        bom = handler({k: v for k, v in data.items() if k != HARDWARE_MASS_KEY})
        if not isinstance(saved, (int, float)) or not math.isclose(
                saved, bom.total_hardware_mass_kg, rel_tol=HARDWARE_MASS_REL_TOL):
            raise ValueError(f"{HARDWARE_MASS_KEY} {saved!r} does not match the parts' "
                             f"{bom.total_hardware_mass_kg!r} kg")
        return bom

    @property
    def built_payload(self) -> Payload:
        """The payload the aircraft is built with (placed, wired and weighed): the booked part, else the line."""
        return self.payload_booked or self.payload

    @model_validator(mode="after")
    def _consistent_vtol_set(self) -> "SelectedBOM":
        # Either a complete lift system (motor + prop + >=4 rotors) or none at all.
        has_motor: bool = self.vtol_motor is not None
        has_prop: bool = self.vtol_propeller is not None
        complete: bool = has_motor and has_prop and self.vtol_motor_count >= MIN_VTOL_ROTORS
        absent: bool = not has_motor and not has_prop and self.vtol_motor_count == 0 and self.vtol_esc is None
        if not (complete or absent):
            raise ValueError(
                f"Inconsistent VTOL set: motor={has_motor}, propeller={has_prop}, esc={self.vtol_esc is not None}, "
                f"count={self.vtol_motor_count}; "
                f"need all three (count >= {MIN_VTOL_ROTORS}) or none (count == 0)"
            )
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_hardware_mass_kg(self) -> float:
        single: float = sum(
            part.mass_kg
            for part in (self.cruise_motor, self.cruise_propeller, self.cruise_esc, self.battery, self.built_payload,
                         self.ice_generator, self.flight_controller, self.companion_computer, self.gps,
                         self.airspeed_sensor, self.power_module, self.rc_receiver, self.telemetry_link)
            if part is not None
        )
        rotor_set: float = sum(p.mass_kg for p in (self.vtol_motor, self.vtol_propeller, self.vtol_esc)
                               if p is not None)
        return single + self.vtol_motor_count * rotor_set
