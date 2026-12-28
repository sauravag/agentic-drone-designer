"""Which stock tube the centre tail boom is made of (SI), and how far it bends.

**The rule:** the lightest tube that passes every check of the boom, not the thickest that a share of the pod allows:

- the wood left round it in the tail cone's mount, and the tail's bending and twist along the free boom (R26), both
  worked out before a kit is built with it;
- on the finished kit the checks that a tube enters (`TabCheck.by_tube`): the root and both mounts, the wires' holes,
  the pod round them, and the boom at the holes for its tail (`boom_end`, `tail_hold`);
- HANDLING_PUSH_N at the boom's end, as far as the tube decides it: with a long arm the cone's cover may hold less with
  every tube, which `BoomChoice.push_n` and the sheet then say.

**Few kits are built.** The caller's `build` may balance the whole aircraft each time. So the first kit is on the tube
that the layout has already, and tells how the lighter and the heavier ones would do (`tube_share`). A tube that would
fail by more than SURE is out without a kit; the one chosen is always built and judged on its own parts.

What no tube cures is left out: the tail's way to the ground, which the gear settles, and a panel's own spar and pin.
A kit refused for the same reason with every tube keeps that reason.

**How far it bends** is worked out and reported, not limited: no rule for a boom's stiffness was found (the pod shape
plan, decision 5). Nor does the estimate of its flutter (`structures.boom_flutter`) count; it is not sure enough.

`with_tube` writes the choice into the design; layout, sizing's kit model and kit read it from there. The closure asks for
it on each pass (`closure_kit`) and sizes the next one with it."""

import dataclasses
import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Final, Mapping, Optional, Sequence

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import MIN_BOOM_DIAMETER_M, AircraftLayout
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication.boom_loads import HANDLING_BASIS, HANDLING_PUSH_N  # noqa: F401  (re-exported)
from src.tools.fabrication.boom_mounts import RING_WIDTH_M, boom_places, cone_rim_m
from src.tools.fabrication.boom_stiffness import RootStiffness
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_loads, tail_boom_push_n, tail_boom_ratio
from src.tools.fabrication.tubes import FIT_EPS_M, RATIO_EPS, KitUnavailable, lightest_first, tail_boom_tube
from src.units import G0, MM_PER_M

TAIL_RULE: Final[str] = "the free boom bent and twisted by its tail"
SURE: Final[Mapping[str, float]] = MappingProxyType({"slope": 1.05, "stress": 1.05, "wall": 1.2, "part": 1.3})
SURE_BASIS: Final[str] = (
    "measured on g1 and g1_vtail, 2026-12-25: for the tubes beside the built one no figure comes out more than so much "
    "above the built kit's (tests/test_boom_choice.py), so none is ruled out that would pass. For softer tubes slope "
    "and stress come out up to a fifth too low, which only costs a kit")
Failed = tuple[TubeStock, str]
BuildKit = Callable[[AircraftLayout], Kit]


class TailBoomRefusal(KitUnavailable):
    """No stock tube holds the tail: another pod does not help, a shorter arm does (the pod shape plan's Task 14)."""

    cause: Final[str] = "tail_boom"
    grows = None


@dataclass(frozen=True)
class BoomChoice:
    """The tube, its worst check with its ratio, the push that its mounts hold at the boom's end, each lighter tube with
    the reason why not, and the kit built with the one chosen.

    **The tube passing does not make the kit ready.** Checks that no tube changes do not count here: a kit with a nose
    too weak or a servo without room gets its tube all the same. Ask `kit.side_plates.is_ready` for that."""

    tube: TubeStock
    ratio: float
    check: str
    push_n: float
    failed: tuple[Failed, ...]
    kit: Kit


def boom_tubes(settings: FabricationSettings) -> tuple[TubeStock, ...]:
    """The stock tubes thick enough for a boom, the lightest first."""
    return tuple(lightest_first(t for t in settings.tubes if t.od_m >= MIN_BOOM_DIAMETER_M - FIT_EPS_M))


def on_tube(layout: AircraftLayout, tube: TubeStock) -> AircraftLayout:
    booms = tuple(dataclasses.replace(b, diameter_m=tube.od_m, bore_m=tube.id_m) for b in layout.tail_booms)
    return dataclasses.replace(layout, tail_booms=booms)


def with_tube(sizing: SizingOutput, tube: TubeStock) -> SizingOutput:
    return sizing.model_copy(update={"tail_boom_od_m": tube.od_m, "tail_boom_id_m": tube.id_m})


def tube_share(check: TabCheck, old: TubeStock, new: TubeStock) -> float:
    """What `check` would come to with the tube `new` over what it is with `old`, its loads the same."""
    def enters(tube: TubeStock) -> float:
        wall = 0.5 * (tube.od_m - tube.id_m)
        by = {"slope": 1.0 / (tube.second_moment_m4 * (tube.od_m + 2.0 * RING_WIDTH_M)),
              "stress": tube.od_m / tube.second_moment_m4, "wall": 1.0 / (wall * (tube.od_m - wall))}
        return by.get(check.by_tube or "", 1.0)
    return enters(new) / enters(old)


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


def _tubes_checks(kit: Kit) -> list[TabCheck]:
    """What the tube enters. Raises KitUnavailable for a report without checks: a part that is missing or loose hides
    what the boom has to carry."""
    reports = [report for report in (kit.boom, kit.tail) if report is not None]
    for report in reports:
        if not report.checks:
            raise KitUnavailable(report.fault or "nobody looked at what holds the tail boom", grows=None)
    return [check for report in reports for check in report.checks if check.by_tube is not None]


def _why_not(rows: Sequence[TabCheck], push_n: float) -> Optional[str]:
    """Why a tube with these checks won't do."""
    worst = max(rows, key=lambda check: check.ratio, default=None)
    if worst is not None and worst.ratio > 1.0 + RATIO_EPS:
        return f"{_too_much(worst.name, worst.ratio)} in {worst.case}"
    if push_n < HANDLING_PUSH_N:
        return (f"with it the mounts hold a push of only {push_n:.0f} N at the boom's end, {HANDLING_PUSH_N:.0f} asked "
                "for knocks in the hand and in transport")
    return None


def _worked_out(kit: Kit, old: TubeStock, new: TubeStock) -> Optional[str]:
    """Why `new` surely won't do, by the kit built with `old`; None when a kit has to show it."""
    def scaled(checks: Sequence[TabCheck]) -> list[TabCheck]:
        mine = [check for check in checks if check.by_tube is not None]
        return [dataclasses.replace(check, ratio=check.ratio * tube_share(check, old, new)) for check in mine]
    if kit.boom is None:
        return None
    rows, pushed = scaled(_tubes_checks(kit)), scaled(_decided_by_the_tube(kit.boom.end_checks))
    sure = [row for row in rows if row.ratio > SURE[row.by_tube or "part"]]
    push = _held_n(pushed)
    at_most = _held_n([dataclasses.replace(row, ratio=row.ratio / SURE[row.by_tube or "part"]) for row in pushed])
    why = _why_not(sure, math.inf) or (_why_not((), push) if at_most < HANDLING_PUSH_N else None)
    return None if why is None else f"{why} (worked out from the kit with {_size(old)})"


def tail_boom_choice(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                     tip_mass: Optional[BoomTipMass], build: BuildKit,
                     ahead: Optional[Callable[[Sequence[TubeStock]], None]] = None) -> BoomChoice:
    """The lightest stock tube that passes (module docstring); the kit it comes with may not be ready for other reasons
    (`BoomChoice`). `build`: the kit on a layout, with everything in it that the caller knows of, because the masses
    behind the mounts and the aircraft's balance load the boom too. `ahead` (Task 13n): told every tube whose kit the
    choice may build, before it builds any, so the caller can build them in workers; `build` must then answer as it
    would have (the choice below is unchanged)."""
    if layout.tail_boom is None:
        raise ValueError("this design has no tail boom to choose a tube for")
    stock = boom_tubes(settings)
    out = {tube: _before_the_kit(sizing, on_tube(layout, tube), settings, tip_mass, tube) for tube in stock}
    fit = [tube for tube in stock if out[tube] is None]
    if ahead is not None and fit:
        ahead(fit)
    built: dict[TubeStock, Kit | KitUnavailable] = {}

    def kit_on(tube: TubeStock) -> Kit | KitUnavailable:
        if tube not in built:
            try:
                kit = build(on_tube(layout, tube))
                _tubes_checks(kit)
                built[tube] = kit
            except KitUnavailable as refusal:
                built[tube] = refusal
        return built[tube]
    start = _first(layout, settings, fit)
    failed: list[Failed] = []
    for tube in stock:
        why = out[tube]
        first = None if start is None or why is not None else kit_on(start)
        if isinstance(first, Kit) and tube != start:
            why = _worked_out(first, start, tube)
        if why is None:
            kit = kit_on(tube)
            why = str(kit) if isinstance(kit, KitUnavailable) else _why_not(_tubes_checks(kit), _tubes_push_n(kit))
            if why is None:
                ratio = tail_boom_ratio(tube, sizing, on_tube(layout, tube), settings, tip_mass)
                worst = max((TabCheck(TAIL_RULE, ratio, "", 0.0), *_tubes_checks(kit)), key=lambda check: check.ratio)
                return BoomChoice(tube, worst.ratio, worst.name, _push_n(kit), tuple(failed), kit)
        failed += [(tube, why)]
    refusals = [kit for kit in built.values() if isinstance(kit, KitUnavailable)]
    if refusals and len(refusals) == len(built) and len({str(refusal) for refusal in refusals}) == 1:
        raise refusals[0]  # the same words for every tube that a kit was built with: it is not about the tube
    raise _refusal(sizing, layout, settings, tip_mass, failed)


def held_choice(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings,
                tip_mass: Optional[BoomTipMass], build: BuildKit, tube: TubeStock) -> Optional[BoomChoice]:
    """The kit on `tube` alone, with what `tail_boom_choice` reports of it, when the tube still passes every check that
    the choice asks of it (`_before_the_kit`, the kit's checks that the tube enters, HANDLING_PUSH_N); None when it does
    not, and the whole choice has to be made again. Whether a lighter tube would pass now is not asked: the closure
    that holds a tube chooses it afresh on the state it settles on (`as_built.closure`)."""
    held = on_tube(layout, tube)
    if _before_the_kit(sizing, held, settings, tip_mass, tube) is not None:
        return None
    try:
        kit = build(held)
        checks = _tubes_checks(kit)
    except KitUnavailable:
        return None
    if _why_not(checks, _tubes_push_n(kit)) is not None:
        return None
    ratio = tail_boom_ratio(tube, sizing, held, settings, tip_mass)
    worst = max((TabCheck(TAIL_RULE, ratio, "", 0.0), *checks), key=lambda check: check.ratio)
    return BoomChoice(tube, worst.ratio, worst.name, _push_n(kit), (), kit)


def _first(layout: AircraftLayout, settings: FabricationSettings, fit: Sequence[TubeStock]) -> Optional[TubeStock]:
    """The tube to build the first kit with: the one the layout has, or the nearest of those that fit."""
    assert layout.tail_boom is not None
    has = tail_boom_tube(layout.tail_boom, settings)
    return min(fit, key=lambda tube: abs(tube.second_moment_m4 - has.second_moment_m4), default=None)


def _push_n(kit: Kit) -> float:
    return math.inf if kit.boom is None else kit.boom.end_push_n


def _decided_by_the_tube(checks: Sequence[TabCheck]) -> list[TabCheck]:
    return [check for check in checks if check.by_tube not in (None, "part")]


def _held_n(checks: Sequence[TabCheck]) -> float:
    """The push that passes all these `checks` of a push of 1 N."""
    worst = max((check.ratio for check in checks), default=0.0)
    return math.inf if worst <= 0.0 else 1.0 / worst


def _tubes_push_n(kit: Kit) -> float:
    return math.inf if kit.boom is None else _held_n(_decided_by_the_tube(kit.boom.end_checks))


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
    load, no factor) and a motor's weight at its end. `root`: what gives behind the wing (`boom_stiffness`), and where
    the free boom then starts; without it the boom is held rigidly at its front end."""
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
