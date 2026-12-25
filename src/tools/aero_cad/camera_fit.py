"""How far a camera outside the pod stands out of a flat-sided one, in words for the build sheet and the CAD record (SI,
aircraft frame). Nothing here moves the camera: `placed.chin_payload` puts it where it is.

The CAD step books drag for what stands out of a flat pod (`camera_open_m2`, `sizing.aero_model.CAMERA_DRAG_BASIS`).
Sizing books the same area (`sizing.pod_pass`). A round pod's camera has no drag of its own."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import HAND_LAUNCH, PAYLOAD_NAME, PlacedComponent
from src.tools.gear import GearGeometry, nose_leg_x_m
from src.tools.sizing.pod_shape import PodShape
from src.units import MM_PER_M

OPEN_LOOKS: Final[int] = 400  # slices of the camera's silhouette
SEEN_M: Final[float] = 0.0005  # less than this is not worth a word
CAMERA_GROUND_M: Final[float] = 0.040
CAMERA_GROUND_BASIS: Final[str] = "a design choice, controller's brief of 2026-12-24 (Task 11b): no source for it"
DRAG_TEXT: Final[str] = "The camera's drag is counted, by a stand-in: 0.30 of the area that stands out"



@dataclass(frozen=True)
class CameraFit:
    """How far the camera stands out: over the pod's full top, under its belly, and out of the nose's own section at the
    camera's front, where the nose is thinnest (up, down and to each side). 0 where it does not."""

    over_top_m: float
    under_belly_m: float
    out_of_nose_m: tuple[float, float, float]
    ground_m: Optional[float] = None  # from its underside to the ground with the wheels down; None without wheels
    leg_inside: bool = False  # the nose wheel's leg stands where the camera is

    @property
    def hits_the_ground(self) -> bool:
        return self.ground_m is not None and self.ground_m <= 0.0


def _camera(components: Sequence[PlacedComponent]) -> Optional[PlacedComponent]:
    return next((c for c in components if c.name == PAYLOAD_NAME and not c.is_internal), None)


def _leg_x_m(layout: AircraftLayout) -> float:
    """Where the nose wheel's leg comes out of the pod, in its middle (`gear.landing_gear`)."""
    return nose_leg_x_m(layout.pod)


def _meets_leg(camera: PlacedComponent, layout: AircraftLayout) -> bool:
    """The leg runs from the pod's underside to the ground through the camera's box."""
    x, (_, y, z), (_, wide, high) = _leg_x_m(layout), camera.center_m, camera.size_m
    return (camera.x_min < x < camera.x_max and abs(y) < 0.5 * wide
            and z - 0.5 * high < -layout.pod.section_at(x).half_height_m)


def nose_leg_fault(components: Sequence[PlacedComponent], layout: AircraftLayout, launch: str) -> Optional[str]:
    """Why a flat pod's kit with this camera cannot be built on wheels; None when it can. A hand-launched aircraft has
    none."""
    camera = _camera(components)
    if camera is None or layout.pod.is_round or launch == HAND_LAUNCH or not _meets_leg(camera, layout):
        return None
    return (f"Do not build or fly this kit: the nose wheel's leg, {_leg_x_m(layout) * MM_PER_M:.0f} mm from the nose, "
            f"stands inside the camera, which reaches from {camera.x_min * MM_PER_M:.0f} to "
            f"{camera.x_max * MM_PER_M:.0f} mm")


def low_camera_fault(camera: PlacedComponent, leg_height_m: float) -> Optional[str]:
    """Why a camera under a blunt nose must not fly on wheels that reach `leg_height_m` below the pod's axis."""
    ground_m = leg_height_m + camera.center_m[2] - 0.5 * camera.size_m[2]
    if ground_m >= CAMERA_GROUND_M - 1e-9:
        return None
    return (f"Do not build or fly this kit: with the wheels down the camera is {ground_m * MM_PER_M:.0f} mm above the "
            f"ground and needs {CAMERA_GROUND_M * MM_PER_M:.0f} mm")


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
    out = (max(0.0, top - nose.half_height_m), max(0.0, -nose.half_height_m - low), max(0.0, side - nose.half_width_m))
    is_full = pod.has_blunt_nose  # behind its nose: what hangs below the pod is said once
    return CameraFit(max(0.0, top - half), max(0.0, -half - low), (0.0, 0.0, 0.0) if is_full else out,
                     gear.leg_height_m + low if gear is not None and has_wheels else None,
                     has_wheels and _meets_leg(camera, layout))


def camera_open_m2(components: Sequence[PlacedComponent], layout: AircraftLayout) -> float:
    """How much of a camera outside a flat pod stands in the air stream: its silhouette from ahead, a box with a ball as
    wide as itself at the bottom, less the pod's own section where the camera starts. 0 in a round pod, whose drag never
    counted it."""
    camera = _camera(components)
    return 0.0 if camera is None else open_area_m2(camera.center_m, camera.size_m, layout.pod)


def open_area_m2(center_m: tuple[float, float, float], size_m: tuple[float, float, float], pod: PodShape) -> float:
    """`camera_open_m2` of a camera by its place and size; sizing asks for it on the pod it has just chosen."""
    if pod.is_round:
        return 0.0
    (x, y, z), (long, wide, high) = center_m, size_m
    radius, low = 0.5 * wide, z - 0.5 * high
    section, step = pod.section_at(x - 0.5 * long), high / OPEN_LOOKS
    open_m2 = 0.0
    for k in range(OPEN_LOOKS):
        at = low + (k + 0.5) * step
        below = max(low + radius - at, 0.0)
        half, hidden = math.sqrt(max(radius**2 - below**2, 0.0)), section.half_width_at(at)
        open_m2 += step * (max(half - y - hidden, 0.0) + max(half + y - hidden, 0.0))
    return open_m2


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
    if fit.leg_inside:
        parts += ["The nose wheel's leg stands inside it: do not fly this design"]
    return ". ".join((*parts, DRAG_TEXT))
