"""Wind events for the SITL gust flight: CS-VLA 1-cosine discrete gusts and a steady crosswind.

The SITL flight drives ArduPilot from our exported JSBSim physics, so the wind goes into JSBSim's own atmosphere
(`sitl_bridge.JsonPhysicsBridge.trigger`), not ArduPilot's SIM_WIND. A gust is a uniform wind pulse in time: the
CS-VLA 333(c)(2) penetration distance of 25 mean chords (twice the 12.5 c gradient) is converted to a duration at
the airspeed. Directions are unit NED vectors the air moves toward (JSBSim's `atmosphere/wind-*-fps` convention).
Sources: `gust_basis.GUST_UDE_AT_VC_MS_BASIS`, `GUST_GRADIENT_CHORDS_BASIS`, `CROSSWIND_MS_BASIS`.
"""

import math
from dataclasses import dataclass
from typing import Final, Literal, Sequence, get_args

from src.tools.structures.gust_basis import CROSSWIND_MS, GUST_GRADIENT_CHORDS, GUST_UDE_AT_VC_MS

WindCase = Literal["vertical_gust", "lateral_gust", "crosswind"]
WIND_CASES: Final[tuple[WindCase, ...]] = get_args(WindCase)  # the flight order of `wind_events`
Vector3 = tuple[float, float, float]

UNIT_VECTOR_TOLERANCE: Final[float] = 1e-9
AIR_MOVING_UP_NED: Final[Vector3] = (0.0, 0.0, -1.0)  # NED: down is positive, so rising air is -down
RIGHT_OF_HEADING_DEG: Final[float] = 90.0  # the right of the leg is the heading plus a right angle


@dataclass(frozen=True)
class WindEvent:
    """One wind event: `peak_ms` along `direction_ned` (unit vector the air moves toward). A 1-cosine pulse lasting
    `duration_s`, or, when `duration_s == 0`, a steady wind from its onset."""

    case: WindCase
    peak_ms: float
    duration_s: float
    direction_ned: Vector3

    def __post_init__(self) -> None:
        if not math.isfinite(self.peak_ms) or not math.isfinite(self.duration_s) or self.duration_s < 0.0:
            raise ValueError(f"{self.case}: peak and duration must be finite, duration >= 0")
        if abs(math.hypot(*self.direction_ned) - 1.0) > UNIT_VECTOR_TOLERANCE:
            raise ValueError(f"{self.case}: direction {self.direction_ned} is not a unit vector")


def _require_positive(name: str, value: float) -> None:
    if not (math.isfinite(value) and value > 0.0):
        raise ValueError(f"{name} must be positive and finite, got {value}")


def gust_duration_s(mean_chord_m: float, airspeed_ms: float) -> float:
    """Time to fly through a CS-VLA 333(c)(2) gust: 2 x 12.5 c (25 c) at the airspeed."""
    _require_positive("mean chord", mean_chord_m)
    _require_positive("airspeed", airspeed_ms)
    return 2.0 * GUST_GRADIENT_CHORDS * mean_chord_m / airspeed_ms


def one_minus_cosine_ms(peak_ms: float, t_s: float, duration_s: float) -> float:
    """CS-VLA 333(c)(2) U = (U_de/2)(1 - cos(2 pi t/T)) within the pulse [0, T], with distance taken as time at the
    airspeed; 0 outside it."""
    _require_positive("pulse duration", duration_s)
    if not 0.0 <= t_s <= duration_s:
        return 0.0
    return 0.5 * peak_ms * (1.0 - math.cos(2.0 * math.pi * t_s / duration_s))


def _air_from_the_right(heading_deg: float) -> Vector3:
    """Unit NED vector of air blowing from the right of a leg flown on `heading_deg` (it moves toward the left)."""
    right_rad: float = math.radians(heading_deg + RIGHT_OF_HEADING_DEG)
    return (-math.cos(right_rad), -math.sin(right_rad), 0.0)


def wind_events(heading_deg: float, mean_chord_m: float, airspeed_ms: float,
                gust_ms: float = GUST_UDE_AT_VC_MS) -> tuple[WindEvent, WindEvent, WindEvent]:
    """The three cases in flight order: a vertical gust up and a lateral gust from the right of the leg (both
    `gust_ms`: U_de at V_C, AEP-83 UL5.3, or a gust-rated design's rating, user ruling 2026-12-20), then a steady
    crosswind from the right (CS-VLA 233(a) 10 kt, borrowed; never scaled by a rating)."""
    _require_positive("gust", gust_ms)
    duration: float = gust_duration_s(mean_chord_m, airspeed_ms)
    from_right: Vector3 = _air_from_the_right(heading_deg)
    return (WindEvent("vertical_gust", gust_ms, duration, AIR_MOVING_UP_NED),
            WindEvent("lateral_gust", gust_ms, duration, from_right),
            WindEvent("crosswind", CROSSWIND_MS, 0.0, from_right))


def _speed_ms(event: WindEvent, since_start_s: float) -> float:
    if event.duration_s == 0.0:
        return event.peak_ms if since_start_s >= 0.0 else 0.0
    return one_minus_cosine_ms(event.peak_ms, since_start_s, event.duration_s)


def wind_ned_ms(active: Sequence[tuple[WindEvent, float]], t_s: float) -> Vector3:
    """NED wind (m/s) at `t_s`: the sum over (event, start time) pairs."""
    total: list[float] = [0.0, 0.0, 0.0]
    for event, start_s in active:
        speed: float = _speed_ms(event, t_s - start_s)
        total = [axis + speed * component for axis, component in zip(total, event.direction_ned)]
    return total[0], total[1], total[2]
