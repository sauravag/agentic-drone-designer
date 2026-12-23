"""The boxes of the named avionics and how they stand together in the pod: numbers only, no CAD kernel, so sizing's
pod (`sizing.pod_contents`) and the packer's parts (`electrical.placement`) come from the same arithmetic.

A dimension the vendor does not publish (None in the catalogue) takes the role's ENVELOPE_M estimate (never written
to the catalogue; the parts list does not mark which boxes are estimates).
"""

from dataclasses import dataclass
from typing import Final, Optional, Protocol, Sequence

from src.schemas.components import CompanionComputer, FlightController, PowerModule, RcReceiver, TelemetryLink
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import ARK_JETSON_PAB
from src.tools.clearances import COMPONENT_GAP_M
from src.tools.database.matcher import AVIONICS_REFERENCE
from src.tools.electrical.run_set import bus

Size3 = tuple[float, float, float]  # (length, width, height)
NamedBox = tuple[str, float, Size3]  # (name, mass kg, size)

# Envelope estimates for a role whose row gives no size (never written to the catalogue).
ARK_STACK_ROLE: Final[str] = "ark_stack"
ENVELOPE_M: Final[dict[str, Size3]] = {
    "flight_controller": (0.095, 0.045, 0.040),  # Cube Orange+ standing on its ADS-B carrier board
    ARK_STACK_ROLE: (0.110, 0.080, 0.045),  # ARK Jetson PAB carrier + ARKV6X + Jetson Orin NX + heatsink
    "companion_computer": (0.100, 0.080, 0.040),  # a separate Jetson Orin NX on its carrier with heatsink
    "gps": (0.068, 0.068, 0.016),  # a round GNSS puck (the catalogue's Here3 size)
    "power_module": (0.050, 0.035, 0.012),
    "rc_receiver": (0.020, 0.015, 0.010),
    "telemetry": (0.090, 0.090, 0.040),  # an amplifier-class air unit: e.g. a radio stacked on a Boost amplifier
}
BAY_ROLES: Final[tuple[str, ...]] = ("flight_controller", "companion_computer", "power_module", "rc_receiver",
                                     "telemetry")


class Sized(Protocol):
    """A catalogue row with optional published dimensions."""

    @property
    def length_m(self) -> Optional[float]: ...

    @property
    def width_m(self) -> Optional[float]: ...

    @property
    def height_m(self) -> Optional[float]: ...


@dataclass(frozen=True)
class BayLayout:
    """The bay's envelope size and each box with its centre about the envelope's."""

    size_m: Size3
    placed: tuple[tuple[NamedBox, Size3], ...]


def part_size(part: Optional[Sized], role: str) -> Size3:
    """(length, width, height): the row's own figures, a missing one (or a row with no dimensions) from the role's
    envelope estimate."""
    envelope: Size3 = ENVELOPE_M[role]
    if part is None:
        return envelope
    given = (part.length_m, part.width_m, part.height_m)
    return (given[0] or envelope[0], given[1] or envelope[1], given[2] or envelope[2])


def module_rides_in_line(match: PropulsionMatch, module: PowerModule) -> bool:
    """Ruling T5-5: the power module rides in-line at the battery when the matched pack is within its rating."""
    return bus(match).charged_v <= module.max_voltage_v


def battery_group_size(battery: Size3, in_line_module: Optional[PowerModule]) -> Size3:
    """The battery slider's envelope: the battery alone, or with the in-line power module COMPONENT_GAP_M above it."""
    if in_line_module is None:
        return battery
    module: Size3 = part_size(in_line_module, BAY_ROLES[2])
    return (max(battery[0], module[0]), max(battery[1], module[1]), battery[2] + COMPONENT_GAP_M + module[2])


def bay_boxes(flight_controller: Optional[FlightController], companion: Optional[CompanionComputer],
              power_module: Optional[PowerModule], receiver: Optional[RcReceiver],
              telemetry: Optional[TelemetryLink]) -> list[NamedBox]:
    """(name, mass, size) of each bay member present, fore to aft (pass no power module when it is in-line at the
    battery). The flight controller and companion rows carry no dimensions (envelope estimates)."""
    boxes: list[NamedBox] = []
    if flight_controller is not None:
        is_ark: bool = flight_controller.name == AVIONICS_REFERENCE[ARK_JETSON_PAB]
        boxes.append((BAY_ROLES[0], flight_controller.mass_kg,
                      part_size(None, ARK_STACK_ROLE if is_ark else BAY_ROLES[0])))
    if companion is not None:
        boxes.append((BAY_ROLES[1], companion.mass_kg, part_size(None, BAY_ROLES[1])))
    for name, part in zip(BAY_ROLES[2:], (power_module, receiver, telemetry)):
        if part is not None:
            boxes.append((name, part.mass_kg, part_size(part, name)))
    return boxes


def _two_lanes(boxes: Sequence[NamedBox]) -> list[list[NamedBox]]:
    """Two side-by-side lanes along x: longest box first, each into the lane that is shorter so far."""
    lanes: list[list[NamedBox]] = [[], []]
    for box in sorted(boxes, key=lambda b: -b[2][0]):
        min(lanes, key=lambda lane: sum(b[2][0] + COMPONENT_GAP_M for b in lane)).append(box)
    return [lane for lane in lanes if lane]


def _arrange(lanes: Sequence[Sequence[NamedBox]]) -> BayLayout:
    """Boxes laid in `lanes`: each end to end along x from the bay front, lanes side by side in y, all on the floor."""
    lane_lengths = [sum(b[2][0] for b in lane) + COMPONENT_GAP_M * (len(lane) - 1) for lane in lanes]
    lane_widths = [max(b[2][1] for b in lane) for lane in lanes]
    length, height = max(lane_lengths), max(b[2][2] for lane in lanes for b in lane)
    width: float = sum(lane_widths) + COMPONENT_GAP_M * (len(lanes) - 1)
    placed: list[tuple[NamedBox, Size3]] = []
    y_edge: float = -width / 2.0
    for lane, lane_width in zip(lanes, lane_widths):
        x: float = -length / 2.0
        for box in lane:
            size: Size3 = box[2]
            placed.append((box, (x + size[0] / 2.0, y_edge + lane_width / 2.0, (size[2] - height) / 2.0)))
            x += size[0] + COMPONENT_GAP_M
        y_edge += lane_width + COMPONENT_GAP_M
    return BayLayout((length, width, height), tuple(placed))


def bay_layouts(boxes: Sequence[NamedBox]) -> tuple[BayLayout, BayLayout]:
    """The bay end to end in one lane, and in two side-by-side lanes."""
    return _arrange([boxes]), _arrange(_two_lanes(boxes))
