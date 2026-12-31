"""EPP block impact rules shared by sizing (mass) and the kit (spec 6.6; controller's calls, flagged estimates).

The energy method: a block absorbs sigma x (the foam volume it crushes) when it crushes at the block crush allowable
sigma, so the impact passes when E <= sigma x V_crushed, i.e. the mean crush stress E / V_crushed is at most sigma.
V_crushed is the integral of the contact area over the stroke (for a prismatic nose block, frontal area x stroke).
- Belly landing: E = 1/2 MTOW BELLY_SINK_MS^2 (BELLY_SINK_MS is the sourced 14 CFR 23.473(d) 7 ft/s floor,
  `fabrication.load_case_basis.LANDING_SINK_RATE_FLOOR_MS`, ruling K-26), stroke PAD_STROKE_FRACTION of the pad
  thickness, the pad's real contact patch (`belly_landing.pad_crushed_volume_m3`: a round pod's pad touches along a line
  first). A flat-sided pod lands on two short runners instead (`flat_landing`), at any attitude up to 7 degrees nose-up.
- Nose-in: E = 1/2 MTOW V^2 at the stall speed as a true airspeed at the take-off site (`nose_speed_ms`), stroke
  NOSE_STROKE_FRACTION of the block's length.

The settings' pad thickness and nose block length are MINIMUMS: each block is stepped up (`stepped_size`) until its
rule passes, to a named cap; nothing passing is the readable no-kit (the kit) or a booked block at the cap (sizing).
Sizing and the kit size the blocks with these same rules: sizing on its analytic pod (`sizing_nose_length_m`,
`sizing_pad_thickness_m`), the kit on its solids. Pure geometry: no CAD stack, so sizing can import it.
"""

import math
from functools import lru_cache
from typing import Callable, Final, Optional, Sequence

from src.tools.aero_cad.belly_landing import (BellyGeometry, Hole, Point, belly_landing_clearance,
                                              pad_crushed_volume_m3)
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures import flat_landing

BELLY_SINK_MS: Final[float] = LANDING_SINK_RATE_FLOOR_MS  # belly-landing sink speed at the MTOW (K-26)
# Crush strokes, ruling K-28 (pre-existing on master, value unchanged), cited 2026-12-10: Xing et al. measured the
# quasi-static densification strain of 45 and 60 kg/m3 EPP at 0.602-0.664 (Table 1, 12 mm/min, 15-75 mm specimens),
# so 0.5 sits below it: conservative (a shorter stroke gives a higher peak load). No source states a safe stroke
# fraction, and the strain was not measured at impact rates; 0.5 stays a design choice. The ARPRO 5150 datasheet
# (60 g/l: 340 / 475 / 1000 kPa at 25 / 50 / 75 % strain, ISO 844) gives stress at fixed strains only.
EPP_STROKE_SOURCE: Final[str] = "Xing et al., Polymers 15(9) 2059 (2023), Table 1, DOI 10.3390/polym15092059"
# Each fraction is below the quasi-static densification strain 0.60-0.66 of 45 and 60 kg/m3 EPP (EPP_STROKE_SOURCE):
# conservative.
PAD_STROKE_FRACTION: Final[float] = 0.5  # belly pad crush stroke, of its thickness
NOSE_STROKE_FRACTION: Final[float] = 0.5  # nose block crush stroke, of its length
PAD_THICKNESS_STEP_M: Final[float] = 0.0025  # belly pad thickness search step
PAD_MAX_THICKNESS_M: Final[float] = 0.040  # thickest belly pad the kit makes
NOSE_LENGTH_STEP_M: Final[float] = 0.005  # nose block length search step
NOSE_MAX_LENGTH_M: Final[float] = 0.150  # longest nose block (a pusher's nose cap; a tractor's bumper is also bounded
#                                          by the room ahead of the turret, under the motor mount)
BLOCK_WIDTH_FRACTION: Final[float] = 0.5  # belly pad and chin bumper width, of the pod's
STEP_EPS_M: Final[float] = 1e-9  # a cap that is a whole number of steps from the minimum is tried
# Sizing's pod estimate (it has no placed gimbal): the pad ends at the wing root trailing edge and runs forward for
# BELLY_PAD_LENGTH_FRACTION of the pod (the kit's runs from the gimbal bay, about the same).
BELLY_PAD_LENGTH_FRACTION: Final[float] = 0.5
PAD_SIZING_CACHE_SIZE: Final[int] = 1024  # memoised sizing pads: sizing revisits the same MTOW across its passes


def belly_pad_cap_m(minimum_m: float) -> float:
    """The thickest belly pad the kit tries: PAD_MAX_THICKNESS_M, or the settings' minimum when that is thicker."""
    return max(PAD_MAX_THICKNESS_M, minimum_m)


def impact_energy_j(mass_kg: float, speed_ms: float) -> float:
    return 0.5 * mass_kg * speed_ms**2


def crush_stress_pa(energy_j: float, crushed_volume_m3: float) -> float:
    """The mean crush stress that absorbs `energy_j` over the crushed volume (compare with the crush allowable)."""
    return energy_j / crushed_volume_m3


def nose_speed_ms(v_stall_takeoff_ms: Optional[float], v_stall_ms: float) -> float:
    """The nose-in speed: the stall speed as a true airspeed at the take-off site; a record without it (legacy) uses
    the sea-level stall speed (the true airspeed at sea level)."""
    return v_stall_takeoff_ms if v_stall_takeoff_ms is not None else v_stall_ms


def stepped_size(minimum_m: float, step_m: float, cap_m: float, passes: Callable[[float], bool]) -> Optional[float]:
    """The first size that `passes` among `minimum_m`, then `step_m` steps up to `cap_m`, then `cap_m` itself when it
    is not a whole number of steps (the minimum is always tried, even above the cap); None when none does."""
    count = max(0, math.floor((cap_m - minimum_m) / step_m + STEP_EPS_M))
    sizes = [minimum_m + k * step_m for k in range(count + 1)]
    if cap_m > sizes[-1] + STEP_EPS_M:
        sizes.append(cap_m)
    return next((size for size in sizes if passes(size)), None)


def pad_width_m(pod: PodShape) -> float:
    """The belly pad's width, and a chin bumper's: BLOCK_WIDTH_FRACTION of the pod's. On a flat-sided pod never wider
    than the flat between its corners."""
    width: float = BLOCK_WIDTH_FRACTION * pod.width_m
    return width if pod.is_round else min(width, pod.width_m - 2.0 * pod.corner_radius_m)


def nose_frontal_area_m2(pod: PodShape, pad_thickness_m: float, is_pusher: bool) -> float:
    """Sizing's nose block section: a pusher's covers the pod nose down to the pad line, a disc on a round pod and the
    pod's own section grown by the pad's thickness on a flat-sided one; a tractor's chin bumper, as wide as the pad,
    goes from the axis down to the pad line (as the kit cuts them)."""
    reach = pod.height_m / 2.0 + pad_thickness_m
    if not is_pusher:
        return pad_width_m(pod) * reach
    return math.pi * reach**2 if pod.is_round else pod.full_section.inset(-pad_thickness_m).area_m2


def nose_reach_m(pod: PodShape, pad_thickness_m: float, least_m: float) -> float:
    """How far a nose block stands out from the pod: to the line of a round pod's pad. On a flat-sided pod only by the
    least thickness of a pad, so that a level landing comes down on the runners and not on the nose."""
    return pad_thickness_m if pod.is_round else least_m


def nose_passes(mass_kg: float, speed_ms: float, frontal_area_m2: float, length_m: float, allow_pa: float) -> bool:
    """A prismatic nose block of this frontal area and length absorbs the nose-in."""
    volume = frontal_area_m2 * NOSE_STROKE_FRACTION * length_m
    return crush_stress_pa(impact_energy_j(mass_kg, speed_ms), volume) <= allow_pa


def pad_crush_stress_pa(mass_kg: float, line: Sequence[Point], width_m: float, thickness_m: float,
                        holes: Sequence[Hole] = ()) -> float:
    """The belly landing's mean crush stress over the pad's crushed volume, net of `holes` (belly windows)."""
    volume = pad_crushed_volume_m3(line, width_m, PAD_STROKE_FRACTION * thickness_m, holes=holes)
    return crush_stress_pa(impact_energy_j(mass_kg, BELLY_SINK_MS), volume)


def sizing_nose_length_m(mass_kg: float, speed_ms: float, pod: PodShape, pad_thickness_m: float, is_pusher: bool,
                         minimum_m: float, allow_pa: float) -> float:
    """Sizing's nose block length: the stepped rule on the analytic section; the cap when nothing passes (the kit
    then refuses, naming the block)."""
    area = nose_frontal_area_m2(pod, pad_thickness_m, is_pusher)
    size = stepped_size(minimum_m, NOSE_LENGTH_STEP_M, NOSE_MAX_LENGTH_M,
                        lambda length: nose_passes(mass_kg, speed_ms, area, length, allow_pa))
    return NOSE_MAX_LENGTH_M if size is None else size


def pod_bottom(pod: PodShape) -> tuple[Point, ...]:
    """The belly's skin at the profile's breaks, the side view."""
    return tuple((x, -scale * pod.height_m / 2.0) for x, scale in pod.breaks)


def flat_runner_length_m(mass_kg: float, allow_pa: float) -> float:
    """The runners under a flat-sided pod: the shortest that stop it within the stroke of the thickest pad; the longest
    when none do (the thickness rule then fails, naming the pad)."""
    energy_j = impact_energy_j(mass_kg, BELLY_SINK_MS)
    length = flat_landing.runner_length_m(energy_j, allow_pa, PAD_STROKE_FRACTION * PAD_MAX_THICKNESS_M)
    return flat_landing.RUNNER_LENGTHS_M[1] if length is None else length


def runner_line(pod: PodShape, length_m: float, thickness_m: float) -> tuple[Point, Point]:
    """The runners' bottom line, side view: at the back end of the pod's full section, the lowest place nose-up."""
    end, depth = pod.constant_section_m[1], -(pod.height_m / 2.0 + thickness_m)
    return (end - length_m, depth), (end, depth)


def runner_crush_stress_pa(mass_kg: float, length_m: float, thickness_m: float) -> float:
    """The mean crush stress of the runners at the attitude that crushes the least foam within the stroke."""
    least_m3 = min(flat_landing.crushed_volume_m3(PAD_STROKE_FRACTION * thickness_m, length_m, a)
                   for a in flat_landing.ATTITUDES_DEG)
    return crush_stress_pa(impact_energy_j(mass_kg, BELLY_SINK_MS), least_m3)


def flat_peak_ms2(mass_kg: float, allow_pa: float) -> float:
    """The greatest deceleration of a flat-sided pod's belly landing, as if the aircraft were stiff."""
    length_m = flat_runner_length_m(mass_kg, allow_pa)
    return flat_landing.greatest_force_n(impact_energy_j(mass_kg, BELLY_SINK_MS), length_m) / mass_kg


def flat_pad_volume_m3(pod: PodShape, strip_length_m: float, runner_length_m: float, thickness_m: float) -> float:
    """The foam under a flat belly: the strip ahead and the two runners."""
    runners: float = flat_landing.RUNNERS * flat_landing.RUNNER_WIDTH_M * runner_length_m * thickness_m
    return strip_length_m * pad_width_m(pod) * flat_landing.STRIP_THICKNESS_M + runners


def _sizing_pad_passes(mass_kg: float, pod: PodShape, pad_end_m: float, thickness_m: float, allow_pa: float) -> bool:
    """Sizing's pad: flat under the pod's full section, aft end at `pad_end_m`; the energy rule and the crushed
    clearance of the pod skin aft of it. A flat-sided pod's runners only have to stop it: they stand where the pod is
    lowest."""
    if not pod.is_round:
        return runner_crush_stress_pa(mass_kg, flat_runner_length_m(mass_kg, allow_pa), thickness_m) <= allow_pa
    depth = -(pod.height_m / 2.0 + thickness_m)
    line = ((pad_end_m - BELLY_PAD_LENGTH_FRACTION * pod.length_m, depth), (pad_end_m, depth))
    if pad_crush_stress_pa(mass_kg, line, pad_width_m(pod), thickness_m) > allow_pa:
        return False
    aft = tuple(p for p in pod_bottom(pod) if p[0] > pad_end_m)
    geometry = BellyGeometry(pad=line, turret=(), tail=(), tail_booms=(), pod=aft, prop_tip=None, prop_folds=True)
    return belly_landing_clearance(geometry, crush_m=PAD_STROKE_FRACTION * thickness_m).pad_touches_first


@lru_cache(maxsize=PAD_SIZING_CACHE_SIZE)
def sizing_pad_thickness_m(mass_kg: float, pod: PodShape, pad_end_m: float, minimum_m: float,
                           allow_pa: float) -> float:
    """Sizing's belly pad thickness: the stepped rule on its estimated pad; the cap when nothing passes (memoised:
    plain numbers and a frozen pod in, a number out)."""
    size = stepped_size(minimum_m, PAD_THICKNESS_STEP_M, PAD_MAX_THICKNESS_M,
                        lambda t: _sizing_pad_passes(mass_kg, pod, pad_end_m, t, allow_pa))
    return PAD_MAX_THICKNESS_M if size is None else size
