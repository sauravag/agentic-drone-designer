"""How much room a micro servo needs between a tail panel's spar and the pin behind it (SI). It stands with its foot on
the root plate, its shaft outwards and its long side along the chord. `tail_joint` places the pin by it,
`control_servos` checks the parts as cut."""

import math
from typing import Final

from src.tools.aero_cad.servo_record import SG92R

SERVO_M: Final[tuple[float, float, float]] = (SG92R.long_m, SG92R.thick_m, SG92R.high_m)  # long, thick, deep
EAR_M: Final[float] = SG92R.ear_m  # each, beyond the body's ends
EAR_UP_M: Final[tuple[float, float]] = (SG92R.ears_up_m, SG92R.ears_up_m + SG92R.ear_thick_m)  # above the foot
SPARE_M: Final[float] = 0.001  # on each side
SERVO_BASIS: Final[str] = (
    "the kit's one 9 g servo record (`aero_cad.servo_record.SG92R`), the same as the nose wheel's: its body, and its "
    "ears beyond both ends of it at their height above the foot. " + SG92R.basis)


def least_pin_m(spar_od_m: float, lean: float, out_m: float, pin_od_m: float) -> float:
    """How far behind the point where the spar crosses the boom's axis the pin has to stand, along the boom. The spar
    runs on past the plate, whose outer face is `out_m` from that axis, and moves back by `lean` for each metre; the pin
    ends right outside the plate, so the servo's rear ear passes over it."""
    edge = 0.5 * spar_od_m * math.hypot(1.0, lean)
    ups = [(0.0, 0.0), (SERVO_M[2], 0.0), *((up, EAR_M) for up in EAR_UP_M)]
    front = max(lean * (out_m + up) + ear for up, ear in ups)
    return front + edge + SPARE_M + SERVO_M[0] + SPARE_M + 0.5 * pin_od_m
