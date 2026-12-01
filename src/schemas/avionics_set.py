"""The named avionics a design is sized with (spec 7.4): the flight-controller stack from the design assumptions plus
the catalogue GPS, airspeed sensor (when fitted), power module, RC receiver and the air unit of the datalink.

Mass and power are the sum of the parts. A part whose vendor publishes no draw (`power_w` None) is budgeted at a
named per-category estimate (ruling R3), labelled as such and never written back into the catalogue.
"""

from typing import Final, NamedTuple, Optional, Union

from pydantic import BaseModel, ConfigDict

from src.schemas.components import (AirspeedSensor, CompanionComputer, FlightController, GpsUnit, PowerModule,
                                    RcReceiver, TelemetryLink)

ESTIMATE_LABEL: Final[str] = "estimate — vendor gives no figure"
# Ruling R3 (GPS, receiver, airspeed, power module) plus the flight controller's own draw, which the retired 10 W
# allowance base used to cover (the Cube Orange+ publishes no figure; controller's estimate, flagged).
POWER_ESTIMATE_W: Final[dict[str, float]] = {
    "flight_controller": 2.5, "gps": 1.0, "receiver": 0.5, "airspeed": 0.1, "power_module": 0.0,
}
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
    companion_computer: Optional[CompanionComputer] = None
    gps: GpsUnit
    airspeed: Optional[AirspeedSensor] = None
    power_module: PowerModule
    receiver: RcReceiver
    telemetry: TelemetryLink
    notes: tuple[str, ...] = ()

    def _parts(self) -> tuple[tuple[str, _Part], ...]:
        roles: tuple[tuple[str, Optional[_Part]], ...] = (
            ("flight_controller", self.flight_controller), ("companion_computer", self.companion_computer),
            ("gps", self.gps), ("airspeed", self.airspeed), ("power_module", self.power_module),
            ("receiver", self.receiver), ("telemetry", self.telemetry))
        return tuple((role, part) for role, part in roles if part is not None)

    def power_lines(self) -> tuple[PowerLine, ...]:
        """Each part's power: its published figure, or the role's named estimate when it has none."""
        return tuple(PowerLine(role, part.name, POWER_ESTIMATE_W[role], True) if part.power_w is None
                     else PowerLine(role, part.name, part.power_w, False)
                     for role, part in self._parts())

    @property
    def mass_kg(self) -> float:
        return sum(part.mass_kg for _, part in self._parts())

    @property
    def power_w(self) -> float:
        """Whole-flight avionics draw (excludes the payload)."""
        return sum(line.power_w for line in self.power_lines())

    @property
    def budget_notes(self) -> tuple[str, ...]:
        """The selection notes, then one line per part budgeted at an estimate (BOM- and report-visible)."""
        estimates: tuple[str, ...] = tuple(f"{line.name}: {line.power_w:g} W ({ESTIMATE_LABEL})"
                                           for line in self.power_lines() if line.is_estimate)
        return (*self.notes, *estimates)
