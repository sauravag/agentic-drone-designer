"""Where the wing-capacity levers stand, and which one the critic moves next (Task 6g).

The user's lever order (decision 2026-12-17; lever 3 as ruled 2026-12-18): bonded inserts (automatic in the spar
code) -> a thicker root (`root_thickness_scale`, rule-only, +0.03 per step to its 1.15 cap) -> a wider pod (the kit pod
search widens it for the centreline overwrap by itself; for an EPP wing, the rule-only minimum pod width) -> aspect
ratio down -> refuse, with the cause and, for strength, the bending multiplier.

The critic honours "thicker root before wider pod": when the pod grew for the overwrap
(`SizingOutput.overwrap_pod_growth`) or the wing spar is refused, it steps the root first, and keeps a step only when
it reduces that growth or that shortfall (`step_helped`); otherwise the step is undone and the next lever runs. The
critic is stateless between passes, so each pass's reading is logged (`CapacityPlan.record`, in the critic log) and the
next pass compares against it. A design with neither growth nor a refusal logs nothing (its run is unchanged).
"""

from dataclasses import asdict, dataclass, replace
from typing import Any, Final, Literal, Mapping, Optional, Sequence

from src.schemas.knobs import (DEFAULT_ASPECT_RATIO, MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS, ROOT_THICKNESS_CAP,
                               ROOT_THICKNESS_SCALE_KEY)
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import CADArtifacts, SizingOutput, WingCapacityFailure
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, POD_DIAMETER_TOLERANCE_M
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE
from src.tools.sizing.pod_record import cad_pod, sized_pod
from src.tools.structures.gust_loads import rating_warning
from src.tools.sizing.topology import (GROUP1_UPPER_KG, GROUP2_UPPER_KG, GROUP3_UPPER_KG, hand_launch_limits,
                                       resolved_launch_method)

# The causes a wider pod relieves at an EPP root (ruling 2026-12-18; the carried items add the sleeve reach and the
# bond, which move outboard with the joint, and the R14 insertion, skin to centreline): the joint moves outboard on a
# wider pod. A strength shortfall is the aspect ratio's.
POD_CAUSES: Final[frozenset[str]] = frozenset({"socket", "overlap_reach", "sleeve_reach", "bond_length", "insertion"})
# A change in a multiplier or a needed / available ratio smaller than this is noise: the gate shows two decimals.
MEASURE_TOLERANCE: Final[float] = 0.005
GROWTH_TOLERANCE_M: Final[float] = POD_DIAMETER_TOLERANCE_M  # the pod search's own resolution
# The width step: the same x1.15 as the critic's other geometric steps (aspect ratio, fuselage length), a call, not a
# sourced figure; capped at the pod search's own MAX_POD_GROWTH over the first pod the run was refused on. That pod is
# the packed (kit search) pod, which already houses an internal payload (master merge: payload placement's COTS-fit
# start includes it), so, as in the search, the cap bounds only the widening beyond the payload's pod.
POD_WIDTH_STEP: Final[float] = 1.15
VALUE_TOLERANCE: Final[float] = 1e-9
Move = Literal["", "root", "pod_width", "aspect_ratio", "gust_rating", "restore"]
Verdict = Literal["", "kept", "undone"]
GROUP_LIMITS_KG: Final[dict[int, float]] = {1: GROUP1_UPPER_KG, 2: GROUP2_UPPER_KG, 3: GROUP3_UPPER_KG}
NO_GROUP_LIMIT: Final[int] = 3  # with no group asked for, ISR-Forge still designs nothing above Group 3


@dataclass(frozen=True)
class MassLimit:
    """A hard requirement limit on the design's mass: the hand-launch mass limit or the group's, e.g. "hand-launch"."""

    kg: float
    name: str


def hard_mass_limit(req: Optional[OperationalRequirements]) -> Optional[MassLimit]:
    """The tightest hard mass limit of `req` (6g review I1): the hand-launch mass limit of a hand launch, and the
    group asked for (Group 3 when none is); None without requirements. On a tie the hand launch names it."""
    if req is None:
        return None
    group = req.group_constraint or NO_GROUP_LIMIT
    limits = [MassLimit(GROUP_LIMITS_KG[group], f"Group {group}")]
    if resolved_launch_method(req) == "hand":
        limits.insert(0, MassLimit(hand_launch_limits(req).max_mtow_kg, "hand-launch"))
    return min(limits, key=lambda limit: limit.kg)


def pod_grew(growth_m: float) -> bool:
    """Whether the overwrap grew the pod: more than the pod search's own resolution (VALUE_TOLERANCE absorbs float
    noise at exactly that). The one predicate the gate and the reading share (6g review I5)."""
    return growth_m > GROWTH_TOLERANCE_M + VALUE_TOLERANCE


@dataclass(frozen=True)
class CapacityReading:
    """One pass's wing capacity: the levers' positions (root scale, aspect ratio, the EPP minimum pod width in force)
    and what the design gave there: a refusal (its cause, the strength multiplier, the needed / available ratio of a
    geometric one), the pod growth the overwrap drove, the pod the spar was selected at, and the MTOW and CD0 (None
    when the design did not size)."""

    root_scale: float
    aspect_ratio: float
    refused: bool = False
    multiplier: Optional[float] = None
    cause: Optional[str] = None
    shortfall: Optional[float] = None
    growth_m: float = 0.0
    pod_m: Optional[float] = None
    mtow_kg: Optional[float] = None
    cd0: Optional[float] = None
    epp: bool = False
    pod_width_m: float = 0.0
    diverged: bool = False  # the sizing's mass iteration diverged on the refused spar
    refused_at_kg: Optional[float] = None  # the mass the refused spar was selected for
    limit_kg: Optional[float] = None  # the hard requirement limit on the mass (`hard_mass_limit`), and its name
    limit_name: str = ""

    @property
    def grew(self) -> bool:
        return pod_grew(self.growth_m)

    @property
    def clean(self) -> bool:
        return not self.refused and not self.grew

    @property
    def mass_kg(self) -> Optional[float]:
        """The mass the design reached: the one the refused spar was selected for, else the sized MTOW."""
        return self.refused_at_kg if self.refused_at_kg is not None else self.mtow_kg

    @property
    def over_limit(self) -> bool:
        """The design went past its hard requirement limit (6g review I1)."""
        mass = self.mass_kg
        return self.limit_kg is not None and mass is not None and mass > self.limit_kg + VALUE_TOLERANCE

    @property
    def measure(self) -> Optional[float]:
        """The shortfall a root step must reduce: the bending multiplier, else the needed / available ratio (an
        overwrap gap: needed - available, m; ruling B1)."""
        return self.multiplier if self.multiplier is not None else self.shortfall


def reading_from_cad(sizing: SizingOutput, cad: CADArtifacts, overrides: Mapping[str, float],
                     limit: Optional[MassLimit] = None) -> CapacityReading:
    """The reading of a design that packed: the kit's wing spar refusal (`CADArtifacts.wing_capacity_*`) and the
    overwrap's pod growth. The pod is the packed one (the kit pod), else sizing's; `limit` the hard mass limit."""
    growth = sizing.overwrap_pod_growth
    refused = cad.wing_capacity_cause is not None or cad.wing_capacity_multiplier is not None
    return CapacityReading(
        root_scale=sizing.root_thickness_scale, aspect_ratio=sizing.aspect_ratio, refused=refused,
        multiplier=cad.wing_capacity_multiplier, cause=cad.wing_capacity_cause, shortfall=cad.wing_capacity_shortfall,
        growth_m=0.0 if growth is None else growth.growth_m,
        pod_m=(cad_pod(cad) or sized_pod(sizing)).width_m, mtow_kg=sizing.mtow_kg, cd0=sizing.cd0,
        epp=sizing.wing_material == EPP_WING, pod_width_m=overrides.get(MIN_POD_DIAMETER_KEY, 0.0),
        **_limit_fields(limit))


def _limit_fields(limit: Optional[MassLimit]) -> dict[str, Any]:
    return {} if limit is None else {"limit_kg": limit.kg, "limit_name": limit.name}


def reading_from_stage(failure: WingCapacityFailure, overrides: Mapping[str, float], epp: bool,
                       limit: Optional[MassLimit] = None) -> CapacityReading:
    """The reading of a stage that failed on the wing spar (an EPP sizing): the levers from the overrides (the design
    did not size, so it has no MTOW or CD0)."""
    return CapacityReading(
        root_scale=overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0),
        aspect_ratio=overrides.get("aspect_ratio", DEFAULT_ASPECT_RATIO), refused=True,
        multiplier=failure["multiplier"], cause=failure["cause"], shortfall=failure["shortfall"],
        pod_m=failure["pod_m"], epp=epp, pod_width_m=overrides.get(MIN_POD_DIAMETER_KEY, 0.0),
        diverged=failure.get("diverged", False), refused_at_kg=failure.get("refused_at_kg"), **_limit_fields(limit))


def levers_end_text(reading: CapacityReading) -> str:
    """Where the levers ended on a wing that stays refused (Task 6g ruling on concern 3), e.g. "mass spiral after root
    ×1.03, pod 163 mm, AR 4.00 (the spar is refused at 7.4 kg)"; past a hard requirement limit (6g review I1), e.g.
    "the levers ended: the wing reached 17.4 kg against the 9.07 kg hand-launch limit after root ×1.03, pod 171 mm,
    AR 9.07"."""
    pod_m = max(reading.pod_width_m, reading.pod_m or 0.0)
    pod = f", pod {pod_m * 1e3:.0f} mm" if pod_m > 0.0 else ""
    where = f"root ×{reading.root_scale:.2f}{pod}, AR {reading.aspect_ratio:.2f}"
    if reading.over_limit:
        return (f"the levers ended: the wing reached {reading.mass_kg:.1f} kg against the {reading.limit_kg:g} kg "
                f"{reading.limit_name} limit after {where}")
    head = "mass spiral" if reading.diverged else "refused"
    mass = "" if reading.refused_at_kg is None else f" (the spar is refused at {reading.refused_at_kg:.1f} kg)"
    return f"{head} after {where}{mass}"


def step_helped(before: CapacityReading, after: CapacityReading) -> bool:
    """Whether a root step reduced the growth or the shortfall (ruling 2026-12-18). A refusal that clears, a growth
    that shrinks, a multiplier or needed / available ratio of the same cause that falls: kept. A design refused after
    the step that built before it, a growth that does not shrink, a same-cause measure that does not fall: undone. A
    refusal whose cause changed (the binding limit moved) or that names no measure (a socket refusal) persists: kept,
    so the root goes on toward its cap (the user's lever order: the root to its cap before the pod)."""
    if not after.refused:
        return before.refused or after.growth_m < before.growth_m - GROWTH_TOLERANCE_M
    if not before.refused:
        return False
    if before.cause != after.cause or before.measure is None or after.measure is None:
        return True
    tolerance = GROWTH_TOLERANCE_M if after.cause == OVERWRAP_GAP_CAUSE else MEASURE_TOLERANCE  # a gap is in metres
    return after.measure < before.measure - tolerance


def step_cost(before: CapacityReading, after: CapacityReading) -> str:
    """What the root step cost (or saved): MTOW and CD0 before and after, as sizing gives them, like with like only
    (6g review I3). A refused kit is sized on the no-kit model (the analytic pod, the shell wing) and a kit that
    builds on the built kit pod, so when the step changes that basis no before -> after figure is given (on g1 the
    +14 % CD0 between them is the kit pod, not the root): only the new basis's own figures."""
    if after.mtow_kg is None or after.cd0 is None:
        return f"cost not known: the design does not size at root ×{after.root_scale:.2f}"
    if before.mtow_kg is None or before.cd0 is None:
        return (f"MTOW {after.mtow_kg:.3f} kg, CD0 {after.cd0:.5f} at root ×{after.root_scale:.2f} (the design did "
                f"not size at ×{before.root_scale:.2f})")
    if before.refused != after.refused:
        basis = "the no-kit model" if after.refused else "the kit"
        return (f"basis changed (kit now {'refused' if after.refused else 'builds'}): no like-for-like cost; on "
                f"{basis} at root ×{after.root_scale:.2f}, MTOW {after.mtow_kg:.3f} kg, CD0 {after.cd0:.5f}")
    return (f"MTOW {before.mtow_kg:.3f} → {after.mtow_kg:.3f} kg ({_percent(before.mtow_kg, after.mtow_kg)}), "
            f"CD0 {before.cd0:.5f} → {after.cd0:.5f} ({_percent(before.cd0, after.cd0)})")


def _percent(before: float, after: float) -> str:
    return f"{(after / before - 1.0) * 100.0:+.1f} %"


# Why a compared root step is undone (`step_helped` False); a stage failure names its own (`plan_after_stage_failure`).
NO_REDUCTION_REASON: Final[str] = "it did not reduce the pod growth or the shortfall"
MOVE_WORDS: Final[dict[str, str]] = {"root": "a thicker root", "pod_width": "a wider pod (EPP minimum pod width)",
                                     "aspect_ratio": "a lower aspect ratio",
                                     "gust_rating": "a gust rating below the standard's",
                                     "restore": "the levers put back (that design closes at the standard's gust)"}


@dataclass(frozen=True)
class CapacityPlan:
    """This pass's wing-capacity decision: the verdict on the previous pass's root step, whether to undo it, the next
    lever (`move`), the EPP pod width it sets, the step's cost, and whether the capacity gate blocks convergence."""

    reading: CapacityReading
    verdict: Verdict = ""
    undo_root: bool = False
    move: Move = ""
    pod_width_m: Optional[float] = None
    cost: str = ""
    blocks: bool = False
    forecast_m: Optional[tuple[float, float]] = None  # the overwrap growth now and at the next root scale
    stopped: bool = False  # a lever step pushed the design past a hard requirement limit: no lever moves (review I1)
    undo_reason: str = NO_REDUCTION_REASON  # why an "undone" verdict undid the step (the summary says it)
    # Task 6 decision A: the levers stopped at a hard limit, so the design falls back to a gust rating (move
    # "gust_rating"), searched with the levers put back where the run's first capacity pass found them (`restore`)
    gust_rating_ms: Optional[float] = None
    restore: tuple[tuple[str, float], ...] = ()

    @property
    def growth_stays(self) -> bool:
        """The kit pod search forecast that a root step leaves the overwrap growth as it is."""
        return self.forecast_m is not None and not _shrinks(self.forecast_m)

    @property
    def lever(self) -> str:
        """The levers this pass moves, e.g. "root", "undo_root+aspect_ratio"; empty when none moves."""
        return "+".join([*(["undo_root"] if self.undo_root else []), *([self.move] if self.move else [])])

    def record(self) -> dict[str, Any]:
        """The critic log's record of this pass (the next pass reads it back)."""
        return {"reading": asdict(self.reading), "verdict": self.verdict, "lever": self.lever,
                "pod_width_m": self.pod_width_m, "cost": self.cost,
                "forecast_m": None if self.forecast_m is None else list(self.forecast_m), "stopped": self.stopped,
                "gust_rating_ms": self.gust_rating_ms}

    def summary(self) -> str:
        """One sentence for the critic log's summary."""
        parts: list[str] = []
        if self.stopped:
            parts.append(levers_end_text(self.reading))
        if self.verdict:
            done = "kept" if self.verdict == "kept" else f"undone: {self.undo_reason}"
            parts.append(f"the root step to ×{self.reading.root_scale:.2f} was {done} ({self.cost})")
        if self.growth_stays and self.reading.refused and self.move != "root":
            now, then = self.forecast_m  # type: ignore[misc]  # growth_stays: not None
            parts.append(f"the kit pod search forecasts the overwrap gap {now * 1e3:.1f} → {then * 1e3:.1f} mm at "
                         f"the next root step, so the root stays")
        elif self.growth_stays and not self.move:
            now, then = self.forecast_m  # type: ignore[misc]  # growth_stays: not None
            parts.append(f"the kit pod search forecasts the overwrap growth {now * 1e3:.1f} → {then * 1e3:.1f} mm at "
                         f"the next root step, so the root stays and the pod search's growth stands")
        if self.move == "gust_rating" and self.gust_rating_ms is not None:
            parts.append(f"fallback: {rating_warning(self.gust_rating_ms)}")
        elif self.move:
            parts.append(f"next lever: {MOVE_WORDS[self.move]}")
        return f"Wing capacity: {'; '.join(parts)}." if parts else ""


def _reading_of(record: Mapping[str, Any]) -> CapacityReading:
    return CapacityReading(**record["reading"])


def _shrinks(forecast_m: tuple[float, float]) -> bool:
    return forecast_m[1] < forecast_m[0] - GROWTH_TOLERANCE_M


def _records(history: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [entry["wing_capacity"] for entry in history if "wing_capacity" in entry]


def root_spent(history: Sequence[Mapping[str, Any]]) -> bool:
    """A root step was undone since the run's last aspect-ratio step, so the root lever steps no further (nor is a step
    forecast) until the next one. Ruling (Task 6 fix round 1, g1_hand): every AR step re-opens the root lever, gated
    by the forecast at the new AR, so the root still comes before the next AR step at each state."""
    spent = False
    for record in _records(history):
        lever = str(record.get("lever", ""))
        if record.get("verdict") == "undone":
            spent = True
        if "aspect_ratio" in lever.split("+"):
            spent = False
    return spent


def restored_levers(history: Sequence[Mapping[str, Any]], overrides: Mapping[str, float]) -> dict[str, float]:
    """`overrides` with the capacity levers (root, EPP pod width, aspect ratio) put back where the run's first capacity
    pass found them (Task 6 decision A: the gust rating is searched from the design the user asked for, not the one
    the levers pushed past its limit)."""
    records = _records(history)
    if not records:
        return dict(overrides)
    first = _reading_of(records[0])
    return {**overrides, ROOT_THICKNESS_SCALE_KEY: first.root_scale, MIN_POD_DIAMETER_KEY: first.pod_width_m,
            "aspect_ratio": first.aspect_ratio}


def _restore_pairs(restored: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
    return tuple((key, restored[key]) for key in (ROOT_THICKNESS_SCALE_KEY, MIN_POD_DIAMETER_KEY, "aspect_ratio")
                 if key in restored)


def with_gust_rating(plan: CapacityPlan, rating_ms: float, restored: Mapping[str, float]) -> CapacityPlan:
    """The stopped plan's fallback: the gust rating, and the levers to put back (`restored_levers`)."""
    return replace(plan, move="gust_rating", gust_rating_ms=rating_ms, restore=_restore_pairs(restored))


def with_levers_restored(plan: CapacityPlan, restored: Mapping[str, float]) -> CapacityPlan:
    """The stopped plan when the restored design closes at the full standard gust (review, fix round 2): the levers go
    back (`restored_levers`), no rating is given, and the stop is lifted."""
    return replace(plan, move="restore", stopped=False, restore=_restore_pairs(restored))


def rating_searched(history: Sequence[Mapping[str, Any]]) -> bool:
    """The run already fell back once (a gust rating or a restore): the search runs once per run."""
    return any(str(record.get("lever", "")).split("+")[-1] in ("gust_rating", "restore")
               for record in _records(history))


def plan_after_stage_failure(history: Sequence[Mapping[str, Any]], overrides: Mapping[str, float], stage: str,
                             kind: str, epp: bool) -> Optional[CapacityPlan]:
    """The verdict on a root step the previous pass took when a stage then failed for a reason other than the wing
    spar (6g review minor 2): the design no longer sizes or packs at the new root, so the step is undone, and logged
    so; None when the previous pass took no root step (nothing to judge)."""
    previous = history[-1].get("wing_capacity") if history else None
    if previous is None or previous.get("lever") != "root":
        return None
    reading = CapacityReading(root_scale=overrides.get(ROOT_THICKNESS_SCALE_KEY, 1.0),
                              aspect_ratio=overrides.get("aspect_ratio", DEFAULT_ASPECT_RATIO), refused=True, epp=epp,
                              pod_width_m=overrides.get(MIN_POD_DIAMETER_KEY, 0.0))
    cost = f"cost not known: the {stage} stage failed ({kind}) at root ×{reading.root_scale:.2f}"
    return CapacityPlan(reading, "undone", True, cost=cost, blocks=True,
                        undo_reason=f"the {stage} stage then failed ({kind})")


def plan_capacity(reading: CapacityReading, history: Sequence[Mapping[str, Any]],
                  growth_forecast: Optional[tuple[float, float]] = None) -> CapacityPlan:
    """The decision for this pass from its reading and the critic log so far (`history`, oldest first): the verdict
    on a root step the previous pass took, then the levers in the user's order. For an overwrap growth on a kit that
    builds, `growth_forecast` (the kit pod search's growth now and at the next root scale) decides the step before it
    is taken (ruling on 6g concern 1); without one, the step is tried and compared. A refused wing is always tried."""
    records = _records(history)
    previous = history[-1].get("wing_capacity") if history else None
    verdict: Verdict = ""
    cost = ""
    if previous is not None and previous.get("lever") == "root":
        before = _reading_of(previous)
        verdict = "kept" if step_helped(before, reading) else "undone"
        cost = step_cost(before, reading)
    undo = verdict == "undone"
    spent = undo or root_spent(history)
    root_open = not spent and reading.root_scale < ROOT_THICKNESS_CAP - VALUE_TOLERANCE
    if reading.clean:
        return CapacityPlan(reading, verdict, undo, cost=cost, blocks=undo)
    if reading.over_limit and any(r.get("lever") for r in records):
        # a lever step pushed sizing past a hard requirement limit: the levers stop at once (ruling, 6g review I1)
        return CapacityPlan(reading, cost=cost, blocks=True, stopped=True)
    if reading.refused and reading.cause == OVERWRAP_GAP_CAUSE and growth_forecast is not None:
        # ruling B1 (Task 6 fix round 1): the overwrap gap is forecast like the growth; a step it leaves is not taken
        root_open = root_open and _shrinks(growth_forecast)
    if not reading.refused:  # the overwrap's growth: the root first, when it helps; else the pod search's growth stands
        step = root_open and (growth_forecast is None or _shrinks(growth_forecast))
        move: Move = "root" if step else ""
        return CapacityPlan(reading, verdict, undo, move, cost=cost, blocks=undo or step, forecast_m=growth_forecast)
    first_pod = next((_reading_of(r).pod_m for r in records if _reading_of(r).pod_m is not None), reading.pod_m)
    move, width = _next_lever(reading, root_open, first_pod)
    return CapacityPlan(reading, verdict, undo, move, width, cost, blocks=True, forecast_m=growth_forecast)


def _next_lever(reading: CapacityReading, root_open: bool,
                first_pod_m: Optional[float]) -> tuple[Move, Optional[float]]:
    """A refused wing's next lever: the root while it can step, then (an EPP wing refused at the root for a cause the
    pod relieves) the pod width, then the aspect ratio while above its bound; ("", None) when none is left."""
    if root_open:
        return "root", None
    width = _pod_width_m(reading, first_pod_m)
    if width is not None:
        return "pod_width", width
    if reading.aspect_ratio > OVERRIDE_BOUNDS["aspect_ratio"][0] + VALUE_TOLERANCE:
        return "aspect_ratio", None
    return "", None


def _pod_width_m(reading: CapacityReading, first_pod_m: Optional[float]) -> Optional[float]:
    """The EPP minimum pod width one step wider than the pod the spar was refused on (POD_WIDTH_STEP), within
    MAX_POD_GROWTH of the first pod the run was refused on; None when the lever does not apply or is used up."""
    if not reading.epp or reading.cause not in POD_CAUSES or reading.pod_m is None or first_pod_m is None:
        return None
    base = max(reading.pod_m, reading.pod_width_m)
    limit = first_pod_m * MAX_POD_GROWTH
    if base >= limit - GROWTH_TOLERANCE_M:
        return None
    return min(base * POD_WIDTH_STEP, limit)
