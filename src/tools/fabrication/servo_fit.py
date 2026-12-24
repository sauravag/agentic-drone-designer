"""How much room a micro servo needs between a tail panel's spar and the pin behind it (SI). It stands with its foot on
the root plate, its shaft outwards and its long side along the chord. `tail_joint` places the pin by it,
`control_servos` checks the parts as cut."""

import math
from typing import Final

SERVO_M: Final[tuple[float, float, float]] = (0.023, 0.0125, 0.024)  # long, thick, deep: without its ears
EAR_M: Final[float] = 0.0047  # each, beyond the body's ends
EAR_UP_M: Final[tuple[float, float]] = (0.016, 0.0185)  # above the foot
SPARE_M: Final[float] = 0.001  # on each side
SERVO_BASIS: Final[str] = (
    "stand-in, 2026-12-24: a 9 g micro servo as the one of the nose wheel (`nose_gear.SERVO_BASIS`): 23 mm long and 12.5 "
    "mm thick, 24 mm deep without its shaft. Its ears, 4.7 mm at each end and 16 to 18.5 mm above the foot, by the "
    "usual drawing of this size, 32 mm over both; no maker's page could be read")


def least_pin_m(spar_od_m: float, lean: float, out_m: float, pin_od_m: float) -> float:
    """How far behind the point where the spar crosses the boom's axis the pin has to stand, along the boom. The spar
    runs on past the plate, whose outer face is `out_m` from that axis, and moves back by `lean` for each metre; the pin
    ends right outside the plate, so the servo's rear ear passes over it."""
    edge = 0.5 * spar_od_m * math.hypot(1.0, lean)
    ups = [(0.0, 0.0), (SERVO_M[2], 0.0), *((up, EAR_M) for up in EAR_UP_M)]
    front = max(lean * (out_m + up) + ear for up, ear in ups)
    return front + edge + SPARE_M + SERVO_M[0] + SPARE_M + 0.5 * pin_od_m
