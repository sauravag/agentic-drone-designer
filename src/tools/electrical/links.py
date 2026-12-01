"""Radio links chosen by rated range and radio horizon (spec 7.2). Nothing here touches a database: callers pass
catalogue rows (`catalog_rows("telemetry_links")`, `catalog_rows("rc_receivers")`)."""
import math
from typing import Final, Iterable, TypeVar

from src.schemas.components import RcReceiver, TelemetryLink
from src.schemas.requirements import (ARK_JETSON_PAB, CUBE_ORANGE_PLUS, GROUND_ANTENNA_MAX_M,
                                      GROUND_ANTENNA_MIN_M, OperationalRequirements)
from src.tools.sizing.errors import SizingDivergenceError

LINK_RANGE_MARGIN: Final[float] = 1.25  # rated range must exceed the combat radius by this factor (controller's call)
RC_LOCAL_RANGE_KM: Final[float] = 2.0  # take-off and landing zone the RC receiver must cover (user decision)
HORIZON_KM_PER_SQRT_M: Final[float] = 4.12  # 4/3-earth radio horizon, d_km = 4.12 x (sqrt(h_gnd) + sqrt(h_air))
GROUND_ANTENNA_BOUNDS_M: Final[tuple[float, float]] = (GROUND_ANTENNA_MIN_M, GROUND_ANTENNA_MAX_M)
_Part = TypeVar("_Part", TelemetryLink, RcReceiver)
RC_PROTOCOLS_BIT_CRSF: Final[int] = 9  # RC_PROTOCOLS bit of CRSF (ELRS receivers talk it)
# RC_PROTOCOLS bits each flight controller's ArduPilot firmware accepts (both stacks run Plane with CRSF).
FC_RC_PROTOCOL_BITS: Final[dict[str, frozenset[int]]] = {
    CUBE_ORANGE_PLUS: frozenset({RC_PROTOCOLS_BIT_CRSF}),
    ARK_JETSON_PAB: frozenset({RC_PROTOCOLS_BIT_CRSF}),
}


class LinkError(SizingDivergenceError):
    """No radio link or receiver meets the mission; the message is user-facing."""


def radio_horizon_km(ground_m: float, aircraft_m: float) -> float:
    """Radio horizon in km between a ground antenna and an aircraft, both heights in metres above the ground station."""
    return HORIZON_KM_PER_SQRT_M * (math.sqrt(ground_m) + math.sqrt(aircraft_m))


def _check_horizon(req: OperationalRequirements) -> None:
    aircraft_m = req.service_ceiling_m - req.takeoff_altitude_m
    if aircraft_m <= 0:
        raise LinkError(f"The service ceiling {req.service_ceiling_m:g} m is not above the take-off altitude "
                        f"{req.takeoff_altitude_m:g} m, so the aircraft has no height for a radio horizon")
    horizon = radio_horizon_km(req.ground_antenna_height_m, aircraft_m)
    if req.combat_radius_km > horizon:
        raise LinkError(f"The {req.combat_radius_km:g} km combat radius is beyond the radio horizon of {horizon:.1f} km "
                        f"(ground antenna {req.ground_antenna_height_m:g} m, aircraft {aircraft_m:g} m above the "
                        f"ground station): raise the ground antenna, raise the service ceiling or shorten the radius")


def _lightest(parts: Iterable[_Part]) -> _Part:
    return min(parts, key=lambda p: (p.mass_kg, p.power_w if p.power_w is not None else math.inf, p.name))


def energy_draw_w(link: TelemetryLink) -> float:
    """The draw mission energy books: the typical figure where published, else the maximum (unknown: infinite)."""
    if link.typical_power_w is not None:
        return link.typical_power_w
    return link.power_w if link.power_w is not None else math.inf


def select_telemetry(req: OperationalRequirements, links: Iterable[TelemetryLink],
                     energy_kg_per_w: float = 0.0) -> TelemetryLink:
    """The link rated for LINK_RANGE_MARGIN x the combat radius with the least installed mass + energy-equivalent mass
    (ruling T3-9: `energy_kg_per_w` x `energy_draw_w`, the energy source the draw burns over the mission; 0 = the
    lightest). Ties: lower power, then name."""
    _check_horizon(req)
    needed_km = LINK_RANGE_MARGIN * req.combat_radius_km
    candidates = list(links)
    adequate = [link for link in candidates if link.rated_range_km >= needed_km]
    if not adequate:
        best = max(candidates, key=lambda link: link.rated_range_km, default=None)
        best_text = f"{best.name} ({best.rated_range_km:g} km)" if best else "none in the catalogue"
        raise LinkError(f"The {req.combat_radius_km:g} km combat radius needs a datalink rated for {needed_km:g} km "
                        f"({LINK_RANGE_MARGIN:g} x the radius); the best available is {best_text}")
    if energy_kg_per_w <= 0.0:
        return _lightest(adequate)
    return min(adequate, key=lambda link: (link.mass_kg + energy_kg_per_w * energy_draw_w(link),
                                           link.power_w if link.power_w is not None else math.inf, link.name))


def select_receiver(receivers: Iterable[RcReceiver], flight_controller: str) -> RcReceiver:
    """The lightest RC receiver the flight controller supports and that covers the local zone. A receiver without a
    rated range cannot be shown to cover it, so it is not eligible."""
    bits = FC_RC_PROTOCOL_BITS.get(flight_controller, frozenset())
    candidates = list(receivers)
    eligible = [r for r in candidates if r.rc_protocols_bit in bits
                and r.rated_range_km is not None and r.rated_range_km >= RC_LOCAL_RANGE_KM]
    if not eligible:
        unknown = [r.name for r in candidates if r.rc_protocols_bit in bits and r.rated_range_km is None]
        excluded = f"; excluded, range not published: {', '.join(unknown)}" if unknown else ""
        raise LinkError(f"No RC receiver with a rated range of at least {RC_LOCAL_RANGE_KM:g} km (the take-off and "
                        f"landing zone) that the {flight_controller} flight controller supports{excluded}")
    return _lightest(eligible)
