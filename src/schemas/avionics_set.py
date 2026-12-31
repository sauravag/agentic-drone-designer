"""The named avionics a design is sized with (spec 7.4): the flight-controller stack from the design assumptions plus
the catalogue GPS, airspeed sensor (when fitted), power module, RC receiver and the air unit of the datalink.

Mass and power are the sum of the parts. A part whose vendor publishes no draw (`power_w` None) is budgeted at a
named per-category estimate (ruling R3), labelled as such and never written back into the catalogue.
"""

from typing import Any, Final, Literal, NamedTuple, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.components import (AirspeedSensor, CompanionComputer, FlightController, GpsUnit, PowerModule,
                                    RcReceiver, TelemetryLink)
from src.schemas.requirements import FlightControllerId

ESTIMATE_LABEL: Final[str] = "estimate — vendor gives no figure"
# Ruling R3 (GPS, receiver, airspeed, power module) plus a flight controller without a published draw (ruling T3-4):
# the Cube Orange+ docs give only the rated input (2.5 A, 14 W incl. the peripheral outputs; docs.px4.io
# cubepilot_cube_orangeplus, retrieved 2026-12-01), not its own draw, so 2.5 W is the controller's estimate.
POWER_ESTIMATE_W: Final[dict[str, float]] = {
    "flight_controller": 2.5, "gps": 1.0, "receiver": 0.5, "airspeed": 0.1, "power_module": 0.0,
}
PowerModuleGap = Literal["low_bus", "hv_bus", "over_current"]  # why no catalogue power module fits the pack
LOW_BUS_NOTE: Final[str] = ("no catalogue power module is rated down to the {voltage:g} V loaded bus; builder supplies "
                            "voltage/current sensing (price not found)")
HV_BUS_NOTE: Final[str] = ("no COTS power module covers the {voltage:g} V bus; builder supplies HV voltage/current "
                           "sensing (price not found)")
# A module turned away by its minimum: a maker's volts are the maker's; a cell-count label is the maker's cells, with
# the tool's reading of them in volts (rebaseline fixes 2, review round 2 N1)
BELOW_MODULE_MINIMUM_NOTE: Final[str] = (
    "{module} is not used: its maker rates it from {minimum:.1f} V and the pack's end-of-reserve loaded voltage is "
    "{loaded:.1f} V")
BELOW_MODULE_CELLS_NOTE: Final[str] = (
    "{module} is not used: its maker rates it for {cells}S and above, read here as {minimum:.1f} V; the pack is "
    "{series}S at {loaded:.1f} V loaded")
BELOW_MODULE_CELLS_LOADED_NOTE: Final[str] = (  # the same, where the pack's cell count is not known
    "{module} is not used: its maker rates it for {cells}S and above, read here as {minimum:.1f} V; the pack's "
    "end-of-reserve loaded voltage is {loaded:.1f} V")
OVER_CURRENT_NOTE: Final[str] = ("no catalogue power module carries {current:.0f} A; builder supplies a "
                                 "higher-current sensor (e.g. hall-effect), price not found")
# The gap each note template reports: read only by `AvionicsSet._legacy_power_module_gap`, for a record saved before
# the field. Nothing else reads note text.
_GAP_BY_NOTE: Final[tuple[tuple[str, PowerModuleGap], ...]] = (
    (LOW_BUS_NOTE, "low_bus"), (HV_BUS_NOTE, "hv_bus"), (OVER_CURRENT_NOTE, "over_current"))
_Part = Union[FlightController, CompanionComputer, GpsUnit, AirspeedSensor, PowerModule, RcReceiver, TelemetryLink]


class PowerLine(NamedTuple):
    """One part's share of the avionics power budget."""

    role: str
    name: str
    power_w: float
    is_estimate: bool


class AvionicsSet(BaseModel):
    """The avionics on the aircraft. `airspeed` is None when no sensor is fitted; `telemetry` is the air unit only
    (the ground unit is not on the aircraft). `notes` carry readable selection notes (e.g. ruling R2's HV bus)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    flight_controller: FlightController
    # Which controller stack (its power ports decide the module's interface and port, ruling F-2); None on a record
    # saved before the field.
    flight_controller_id: Optional[FlightControllerId] = None
    companion_computer: Optional[CompanionComputer] = None
    gps: GpsUnit
    airspeed: Optional[AirspeedSensor] = None
    # Pitot tube and tubing the airspeed row's mass leaves out, booked at an estimate (ruling T3-5).
    airspeed_allowance_kg: float = Field(default=0.0, ge=0.0, le=1.0)
    power_module: PowerModule
    receiver: RcReceiver
    telemetry: TelemetryLink
    notes: tuple[str, ...] = ()
    # True: no catalogue power module senses this pack (HV bus, or a current above every module): the builder supplies
    # the voltage/current sensing, so the parameter file cannot take its scale from the module.
    builder_supplied_sensing: bool = False
    # Why no catalogue module fits (None: one does). The structured form of the notes: presenters read this, not text.
    power_module_gap: Optional[PowerModuleGap] = None

    @model_validator(mode="before")
    @classmethod
    def _legacy_power_module_gap(cls, data: Any) -> Any:
        """A record saved before the field: derive the gap once from its notes' template heads."""
        if not isinstance(data, dict) or "power_module_gap" in data:
            return data
        notes = data.get("notes") or ()
        gap = next((g for template, g in _GAP_BY_NOTE for n in notes if str(n).startswith(template.split("{", 1)[0])),
                   None)
        return {**data, "power_module_gap": gap}

    def _parts(self) -> tuple[tuple[str, _Part], ...]:
        roles: tuple[tuple[str, Optional[_Part]], ...] = (
            ("flight_controller", self.flight_controller), ("companion_computer", self.companion_computer),
            ("gps", self.gps), ("airspeed", self.airspeed), ("power_module", self.power_module),
            ("receiver", self.receiver), ("telemetry", self.telemetry))
        return tuple((role, part) for role, part in roles if part is not None)

    def power_lines(self, typical: bool = False) -> tuple[PowerLine, ...]:
        """Each part's power: its published (maximum) figure, or the role's named estimate when it has none. With
        `typical`, a datalink's published typical draw replaces its maximum (ruling T3-9: mission energy)."""
        return tuple(self._line(role, part, typical) for role, part in self._parts())

    @staticmethod
    def _line(role: str, part: _Part, typical: bool) -> PowerLine:
        typical_w: Optional[float] = getattr(part, "typical_power_w", None) if typical else None
        if typical_w is not None:
            return PowerLine(role, part.name, typical_w, False)
        if part.power_w is None:
            return PowerLine(role, part.name, POWER_ESTIMATE_W[role], True)
        return PowerLine(role, part.name, part.power_w, False)

    @property
    def mass_kg(self) -> float:
        return sum(part.mass_kg for _, part in self._parts()) + self.airspeed_allowance_kg

    @property
    def power_w(self) -> float:
        """Maximum avionics draw (excludes the payload): what electrical sizing (bus current, wiring, power module)
        uses."""
        return sum(line.power_w for line in self.power_lines())

    @property
    def energy_power_w(self) -> float:
        """Whole-flight avionics draw for mission energy (excludes the payload): typical datalink draw where
        published (ruling T3-9), else as `power_w`."""
        return sum(line.power_w for line in self.power_lines(typical=True))

    @property
    def budget_notes(self) -> tuple[str, ...]:
        """The selection notes, then one line per part budgeted at an estimate (BOM- and report-visible)."""
        estimates: tuple[str, ...] = tuple(f"{line.name}: {line.power_w:g} W ({ESTIMATE_LABEL})"
                                           for line in self.power_lines() if line.is_estimate)
        allowance: tuple[str, ...] = (
            (f"{self.airspeed.name}: pitot tube and tubing +{self.airspeed_allowance_kg * 1000:.1f} g (estimate — the "
             f"vendor mass leaves them out)",) if self.airspeed is not None and self.airspeed_allowance_kg > 0 else ())
        return (*self.notes, *estimates, *allowance)
