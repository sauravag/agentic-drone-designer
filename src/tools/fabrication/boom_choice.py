"""Which stock tube the centre tail boom is made of (SI), and how far it bends.

**The rule:** the lightest tube that passes every check of the boom, not the thickest that a share of the pod allows. The
tubes are tried from the lightest up:

- one too fat for the tail cone's mount, or too weak for the tail's bending and twist along the free boom (R26), is out
  before a kit is built with it;
- with each other one the caller builds the kit, and the kit's own reports judge the tube as cut: the root and both
  mounts, the wires' holes, the pod round them, and the boom at the holes for its tail (`boom_end`, `tail_hold`).

What no tube cures is left out (`is_the_tubes`): the tail's way to the ground, which the gear settles, and a panel's own
spar and pin. A kit refused for the same reason with every tube keeps that reason.

**How far it bends** is worked out and reported, not limited: no rule for a boom's stiffness was found (the pod shape
plan, decision 5). Flutter of the tail on its boom has an estimate of its own (`structures.boom_flutter`), which is not
sure enough to choose by.

`with_tube` writes the choice into the design; layout, sizing's kit model and kit read it from there. Sizing asks for no
choice before that plan's Task 13."""

import dataclasses
import math
from dataclasses import dataclass
from typing import Callable, Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import MIN_BOOM_DIAMETER_M, AircraftLayout
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.boom_mounts import boom_places, cone_rim_m
from src.tools.fabrication.boom_stiffness import RootStiffness
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_loads, tail_boom_push_n, tail_boom_ratio
from src.tools.fabrication.tubes import FIT_EPS_M, RATIO_EPS, KitUnavailable, lightest_first
from src.units import G0, MM_PER_M

TAIL_RULE: Final[str] = "the free boom bent and twisted by its tail"
WALL_CHECK: Final[str] = "the boom's wall pressed by "  # a panel's rod, but the tube's own wall
Failed = tuple[TubeStock, str]
BuildKit = Callable[[AircraftLayout], Kit]


class TailBoomRefusal(KitUnavailable):
    """No stock tube holds the tail: another pod does not help, a shorter arm does (the pod shape plan's Task 14)."""

    cause: Final[str] = "tail_boom"
    grows = None


@dataclass(frozen=True)
class BoomChoice:
    """The tube, its worst check with its ratio, and each lighter one with the reason why not."""

    tube: TubeStock
    ratio: float
    check: str
    failed: tuple[Failed, ...]


def boom_tubes(settings: FabricationSettings) -> tuple[TubeStock, ...]:
    """The stock tubes thick enough for a boom, the lightest first."""
    return tuple(lightest_first(t for t in settings.tubes if t.od_m >= MIN_BOOM_DIAMETER_M - FIT_EPS_M))


def on_tube(layout: AircraftLayout, tube: TubeStock) -> AircraftLayout:
    booms = tuple(dataclasses.replace(b, diameter_m=tube.od_m, bore_m=tube.id_m) for b in layout.tail_booms)
    return dataclasses.replace(layout, tail_booms=booms)


def with_tube(sizing: SizingOutput, tube: TubeStock) -> SizingOutput:
    return sizing.model_copy(update={"tail_boom_od_m": tube.od_m, "tail_boom_id_m": tube.id_m})


def is_the_tubes(check: str) -> bool:
    """Whether another tube changes this check of `Kit.boom` or `Kit.tail`."""
    is_of_a_panel = any(word in check for word in ("the spar ", "glue of TS-", "pin ", "TP-", "TS-", "edge strips"))
    return check.startswith(WALL_CHECK) or not (is_of_a_panel or check.startswith("the way of "))


def _size(tube: TubeStock) -> str:
    return f"{tube.od_m * MM_PER_M:g}x{tube.id_m * MM_PER_M:g} mm"


def _too_much(check: str, ratio: float) -> str:
    return f"{check}, {ratio:.2f} times its limit"


def _before_the_kit(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                    tip_mass: Optional[BoomTipMass], tube: TubeStock) -> Optional[str]:
    """Why no kit has to be built to see that the tube won't do."""
    places = boom_places(layout, settings)
    if places is not None and (rim := cone_rim_m(layout, places, settings)) < MIN_WEB_M:
        return f"the tail cone leaves {max(rim, 0.0) * MM_PER_M:.1f} mm of its mount round it"
    ratio = tail_boom_ratio(tube, sizing, layout, settings, tip_mass)
    return None if ratio <= 1.0 + RATIO_EPS else _too_much(TAIL_RULE, ratio)


def _judged(kit: Kit) -> tuple[Optional[TabCheck], Optional[str]]:
    """(the worst of the tube's checks, why it won't do). Raises KitUnavailable for a report without checks: a part that
    is missing or loose hides what the boom has to carry."""
    reports = [report for report in (kit.boom, kit.tail) if report is not None]
    if not reports:
        return None, None  # a round pod's kit has only R26
    for report in reports:
        if not report.checks:
            raise KitUnavailable(report.fault or "nobody looked at what holds the tail boom", grows=None)
    rows = [check for report in reports for check in report.checks if is_the_tubes(check.name)]
    worst = max(rows, key=lambda check: check.ratio)
    return worst, None if worst.ratio <= 1.0 + RATIO_EPS else f"{_too_much(worst.name, worst.ratio)} in {worst.case}"


def tail_boom_choice(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                     tip_mass: Optional[BoomTipMass], build: BuildKit) -> BoomChoice:
    """The lightest stock tube that passes (module docstring). `build`: the kit on a layout, with everything in it that
    the caller knows of, because the masses behind the mounts and the aircraft's balance load the boom too."""
    if layout.tail_boom is None:
        raise ValueError("this design has no tail boom to choose a tube for")
    failed: list[Failed] = []
    refusals: list[KitUnavailable] = []
    built = 0
    for tube in boom_tubes(settings):
        on = on_tube(layout, tube)
        why = _before_the_kit(sizing, on, settings, tip_mass, tube)
        if why is None:
            built += 1
            try:
                worst, why = _judged(build(on))
            except KitUnavailable as refusal:
                refusals, why = [*refusals, refusal], str(refusal)
            if why is None:
                plain = tail_boom_ratio(tube, sizing, on, settings, tip_mass)
                if worst is None or worst.ratio < plain:
                    return BoomChoice(tube, plain, TAIL_RULE, tuple(failed))
                return BoomChoice(tube, worst.ratio, worst.name, tuple(failed))
        failed += [(tube, why)]
    if refusals and len(refusals) == built and len({str(refusal) for refusal in refusals}) == 1:
        raise refusals[0]  # the same words for every tube that a kit was built with: it is not about the tube
    raise _refusal(sizing, layout, settings, tip_mass, failed)


def _refusal(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
             tip_mass: Optional[BoomTipMass], failed: Sequence[Failed]) -> TailBoomRefusal:
    moment, torque = tail_boom_loads(sizing, layout, settings, tip_mass)
    tried = "; ".join(f"{_size(tube)}: {why}" for tube, why in failed)
    return TailBoomRefusal(
        f"no stock tube holds a tail {sizing.tail_arm_m / sizing.mean_chord_m:.2f} wing chords "
        f"({sizing.tail_arm_m * MM_PER_M:.0f} mm) behind the wing. It bends the boom with {moment:.1f} N·m at its root "
        f"and twists it with {torque:.1f} N·m. Tried: {tried or 'none, the stock has no tube for a boom'}")


def boom_tip_deflection_m(tube: TubeStock, sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                          tip_mass: Optional[BoomTipMass], root: Optional[RootStiffness] = None) -> float:
    """How far the boom's end moves across under the tail's greatest push (`tail_boom.tail_boom_push_n`, at the limit
    load, no factor) and a motor's weight at its end. `root`: what gives behind the wing (`boom_stiffness`), and where the
    free boom then starts; without it the boom is held rigidly at its front end."""
    boom = layout.tail_boom
    if boom is None:
        return 0.0
    held_m = boom.x_start_m if root is None else root.at_m
    bend = settings.carbon_modulus_pa * tube.second_moment_m4
    long = boom.x_end_m - held_m
    pushes = [(tail_boom_push_n(sizing, layout, settings), max(t.planform.x_ac_m for t in layout.tail_surfaces))]
    if tip_mass is not None:
        pushes += [(tip_mass.mass_kg * G0 * settings.n_limit, boom.x_end_m)]

    def moved_m(push_n: float, x_m: float) -> float:
        arm = min(max(x_m - held_m, 0.0), long)
        turned = 0.0 if root is None or math.isinf(root.bending_nm_rad) else push_n * arm / root.bending_nm_rad * long
        return push_n * arm**2 * (3.0 * long - arm) / (6.0 * bend) + turned
    return sum(moved_m(push, x) for push, x in pushes)
