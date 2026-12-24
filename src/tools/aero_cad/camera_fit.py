"""How far a camera outside the pod stands out of a flat-sided one, in words for the build sheet and the CAD record (SI,
aircraft frame). Nothing here moves the camera: `placed.chin_payload` puts it where it is.

No drag is booked for what stands out: sizing's and the CAD step's drag sums know the pod, the wing, the tails and the
booms, but no payload (`sizing.aero_model`). So the words say that too."""

from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.gear import GearGeometry
from src.units import MM_PER_M

SEEN_M: Final[float] = 0.0005  # less than this is not worth a word
NO_DRAG_TEXT: Final[str] = ("The drag of what stands out is not counted anywhere: speed and endurance are a little "
                            "optimistic")


@dataclass(frozen=True)
class CameraFit:
    """How far the camera stands out: over the pod's full top, under its belly, and out of the nose's own section at the
    camera's front, where the nose is thinnest (up, down and to each side). 0 where it does not."""

    over_top_m: float
    under_belly_m: float
    out_of_nose_m: tuple[float, float, float]
    ground_m: Optional[float] = None  # from its underside to the ground with the wheels down; None without wheels

    @property
    def hits_the_ground(self) -> bool:
        return self.ground_m is not None and self.ground_m <= 0.0


def _camera(components: Sequence[PlacedComponent]) -> Optional[PlacedComponent]:
    return next((c for c in components if c.name == PAYLOAD_NAME and not c.is_internal), None)


def camera_fit(components: Sequence[PlacedComponent], layout: AircraftLayout,
               gear: Optional[GearGeometry] = None) -> Optional[CameraFit]:
    """None for a round pod or without a camera outside the pod."""
    camera, pod = _camera(components), layout.pod
    if camera is None or pod.is_round:
        return None
    (_, y, z), (_, wide, high) = camera.center_m, camera.size_m
    top, low, side = z + 0.5 * high, z - 0.5 * high, abs(y) + 0.5 * wide
    nose, half = pod.min_section(camera.x_min, camera.x_max), pod.full_section.half_height_m
    has_wheels = gear is not None and gear.kind != "none"
    return CameraFit(max(0.0, top - half), max(0.0, -half - low),
                     (max(0.0, top - nose.half_height_m), max(0.0, -nose.half_height_m - low),
                      max(0.0, side - nose.half_width_m)),
                     gear.leg_height_m + low if gear is not None and has_wheels else None)


def camera_note(fit: Optional[CameraFit]) -> Optional[str]:
    """Every overhang in words; None when the camera does not stand out at all."""
    if fit is None:
        return None
    said = [f"{value * MM_PER_M:.1f} mm {where}" for value, where in (
        (fit.over_top_m, "above the pod's top"), (fit.under_belly_m, "below its belly")) if value > SEEN_M]
    up, down, side = fit.out_of_nose_m
    out = [f"{value * MM_PER_M:.0f} mm {where}" for value, where in (
        (up, "at the top"), (down, "at the bottom"), (side, "on each side")) if value > SEEN_M]
    if not said and not out:
        return None
    parts = [f"The camera stands {' and '.join(said)}"] if said else []
    if out:
        parts += [f"{'At its front it' if said else 'The camera'} stands out of the nose, which is thinner there, by "
                  f"{', '.join(out)}"]
    if fit.ground_m is not None:
        parts += [f"With the wheels down its underside is {fit.ground_m * MM_PER_M:.0f} mm above the ground"
                  if not fit.hits_the_ground else "With the wheels down it reaches the ground: do not fly this design"]
    return ". ".join((*parts, NO_DRAG_TEXT))
