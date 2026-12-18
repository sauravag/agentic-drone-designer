"""Bonded nested inserts placed in the built-up spar plan, and the wing capacity refusal (Task 6b).

`tubes.plan_spar` falls back to these when no plain stock tube carries a member (spec addendum, the insert model):
the insert roots, the telescoping step with inserts, `attach_inserts` (the placement rules), and the refusal that
carries the bending capacity multiplier. The insert maths is `spar_inserts`. Imports `tubes`; `tubes` imports this
module inside the functions that use it.

`sleeved_members` (Task 6c, user decision 2026-12-17, the EPP root only): the next member runs continuously from the
centreline through the old step, and the root tube is bonded over it as a sleeve, under the same credit, development
and bond rules as an insert. The built-up plan does not use it.
"""

import math
from dataclasses import dataclass, replace
from typing import Callable, Final, Literal, Optional, Sequence, TypeVar

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.fabrication.spar_inserts import (
    MAX_INSERTS_PER_MEMBER,
    SparInsert,
    bonded_section,
    development_length_m,
    insert_bond_length_m,
    insert_chain,
)
from src.tools.fabrication.tubes import (
    BISECTION_ITERATIONS,
    FIT_EPS_M,
    ROOT_SPAN_M,
    KitUnavailable,
    LoadCase,
    SparSegment,
    _nested_fits,
    _passes,
    _stations,
    all_refused,
    bending_stress_pa,
    depth_limit_m,
    refusal_rank,
    rollup_state,
    telescoping_members,
    torsion_stress_pa,
    unavailable_at,
)
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE


RefusalCause = Literal["strength", "torsion", "bond_length", "overlap_reach", "sleeve_reach", "socket",
                       "no_tube_fits"]
# How much a refusal says about the wing's capacity, to lead `tubes.all_refused`: a strength shortfall (with its
# multiplier) first, then the insert's or sleeve's own bond and reach, then an insert root's socket; a plain
# refusal is 0.
CAUSE_RANK: Final[dict[str, int]] = {"strength": 3, "torsion": 3, "no_tube_fits": 3, "bond_length": 2,
                                      "overlap_reach": 2, "sleeve_reach": 2, "socket": 1}
Built = TypeVar("Built")
MULTIPLIER_DECIMALS: Final[int] = 2  # a refusal's text prints the multiplier to this; at or below 1.00 none is quoted


class WingCapacityRefusal(KitUnavailable):
    """No stock tube, even with flush inserts, carries the wing at station `y_m`. `cause` says why; `od_m` is the tube
    the refusal names (None when none fits); `multiplier` is the bending capacity it still needs, for a strength
    refusal only (None otherwise)."""

    def __init__(self, message: str, *, y_m: float, cause: RefusalCause, od_m: Optional[float] = None,
                 multiplier: Optional[float] = None, needed_m: Optional[float] = None,
                 available_m: Optional[float] = None) -> None:
        super().__init__(message)
        self.y_m, self.cause, self.od_m, self.multiplier = y_m, cause, od_m, multiplier
        # a geometric refusal's own limit (bond, reach): what it needs against what it has, the figures its text names
        self.needed_m, self.available_m = needed_m, available_m

    @property
    def rank(self) -> int:
        return CAUSE_RANK[self.cause]

    @property
    def shortfall(self) -> Optional[float]:
        """needed / available of a geometric refusal (Task 6g's critic compares it across a root step); else None."""
        return shortfall_ratio(self.needed_m, self.available_m)

    def with_message(self, message: str) -> "WingCapacityRefusal":
        """The same refusal with a longer text (`all_refused`)."""
        return WingCapacityRefusal(message, y_m=self.y_m, cause=self.cause, od_m=self.od_m,
                                   multiplier=self.multiplier, needed_m=self.needed_m, available_m=self.available_m)

    def __reduce__(self) -> tuple:  # copy and pickle: the keyword-only attributes are not in `args`
        return _rebuilt_refusal, (str(self), self.y_m, self.cause, self.od_m, self.multiplier, self.needed_m,
                                  self.available_m), rollup_state(self)


def _rebuilt_refusal(message: str, y_m: float, cause: RefusalCause, od_m: Optional[float],
                     multiplier: Optional[float], needed_m: Optional[float] = None,
                     available_m: Optional[float] = None) -> WingCapacityRefusal:
    return WingCapacityRefusal(message, y_m=y_m, cause=cause, od_m=od_m, multiplier=multiplier, needed_m=needed_m,
                               available_m=available_m)


def shortfall_ratio(needed_m: Optional[float], available_m: Optional[float]) -> Optional[float]:
    """needed / available, or None when either is missing (or nothing is available)."""
    if needed_m is None or available_m is None or available_m <= 0.0:
        return None
    return needed_m / available_m


# Every cause that says the wing spar cannot be built at the root (Task 6g's gate): the refusal causes above, the
# centreline overwrap that does not fit between the wing-box plates, and the R14 insertion (`tubes.InsertionRefusal`).
CAPACITY_CAUSES: Final[frozenset[str]] = frozenset({*CAUSE_RANK, OVERWRAP_GAP_CAUSE, "insertion"})


@dataclass(frozen=True)
class CapacityRecord:
    """What a wing spar refusal tells the critic (Task 6g): its cause, the bending multiplier of a strength refusal,
    and the needed / available ratio of a geometric one (None where the refusal names none)."""

    cause: str
    multiplier: Optional[float] = None
    shortfall: Optional[float] = None


def refusal_capacity(exc: BaseException) -> Optional[CapacityRecord]:
    """The capacity record of a kit or spar refusal; None when it is not a wing spar refusal (a wing bolt, a Group 3
    design...). The lead refusal's own record when its cause is a capacity cause; else, review M-4 (6f2), another
    root's overwrap gap (`tubes.all_refused` keeps each root's cause), then any other root's capacity cause."""
    lead = getattr(exc, "cause", None)
    if lead in CAPACITY_CAUSES:
        return CapacityRecord(lead, getattr(exc, "multiplier", None), getattr(exc, "shortfall", None))
    others = tuple(getattr(exc, "root_causes", ()))
    if OVERWRAP_GAP_CAUSE in others:
        return CapacityRecord(OVERWRAP_GAP_CAUSE)
    other = next((cause for cause in others if cause in CAPACITY_CAUSES), None)
    return None if other is None else CapacityRecord(other)


def segment_section_at(segment: SparSegment, y_m: float) -> TubeStock:
    """The section the strength check credits at y: the member bonded with its inserts up to their credit, else the
    plain tube (for a sleeve, the continuous tube through it, which carries alone beyond the credit)."""
    if segment.inserts and y_m <= segment.inserts[0].credited_to_m + FIT_EPS_M:
        return bonded_section(segment.tube, [insert.tube for insert in segment.inserts])
    if segment.sleeved:
        return segment.inserts[0].tube
    return segment.tube


def bending_multiplier_needed(section: TubeStock, cases: tuple[LoadCase, ...],
                              settings: FabricationSettings) -> float:
    """The bending capacity multiplier k the section needs to pass every case: the R25 interaction solved for the
    bending term, k = (sigma / sigma_allow) / sqrt(1 / FS^2 - (tau / tau_allow)^2), the largest over the cases.
    math.inf when torsion alone fails; equal to `tube_ratio` in pure bending."""
    worst = 0.0
    for moment, torque in cases:
        bending = abs(bending_stress_pa(section, moment)) / settings.sigma_allow_pa
        shear = torsion_stress_pa(section, torque) / settings.carbon_shear_allow_pa
        room = 1.0 / settings.safety_factor**2 - shear**2
        if room <= 0.0:
            return math.inf
        worst = max(worst, bending / math.sqrt(room))
    return worst


def _longest_chain(host: TubeStock, settings: FabricationSettings) -> tuple[TubeStock, ...]:
    """The host's longest flush insert chain, at most MAX_INSERTS_PER_MEMBER (empty for a rod or no flush stock)."""
    for count in range(MAX_INSERTS_PER_MEMBER, 0, -1):
        chain = insert_chain(host, count, settings)
        if chain is not None:
            return chain
    return ()


def _stack(host: TubeStock, chain: Sequence[TubeStock]) -> TubeStock:
    return bonded_section(host, chain) if chain else host


def _tube_text(tube: TubeStock, count: int) -> str:
    inserts = "" if count == 0 else f" with {count} bonded insert{'' if count == 1 else 's'}"
    return f"the {tube.od_m * 1e3:.0f} mm tube{inserts}"


def capacity_refusal(y_m: float, depth_m: float, cases: tuple[LoadCase, ...], settings: FabricationSettings, *,
                     among: Optional[Sequence[TubeStock]] = None,
                     binding: Optional[Callable[[TubeStock], Optional[KitUnavailable]]] = None) -> KitUnavailable:
    """The wing refusal at y for the deepest of `among` (default: every stock tube that fits `depth_m`) with its
    longest flush chain (at most MAX_INSERTS_PER_MEMBER); of several of that OD, the one needing least. A strength
    refusal quotes the bending capacity multiplier it still needs (`bending_multiplier_needed`); when torsion alone
    fails it says so; with no tube, the plain text. Ruling B2 (Task 6 fix round 1): a multiplier of 1 or less is
    never quoted, since that tube carries the bending (fix round 2: judged at the printed precision, so "×1.00" never
    shows); the refusal is then what `binding` gives for it (the check that really refuses it), else a strength
    refusal with no multiplier saying the bending is carried (a capacity cause, so the critic still reads it)."""
    plain = str(unavailable_at(y_m))
    fits = [t for t in (settings.tubes if among is None else among) if t.od_m <= depth_m + FIT_EPS_M]
    if not fits:
        return WingCapacityRefusal(plain, y_m=y_m, cause="no_tube_fits")
    deepest_od = max(t.od_m for t in fits)
    chains = [(t, _longest_chain(t, settings)) for t in fits if t.od_m >= deepest_od - FIT_EPS_M]
    needs = [(bending_multiplier_needed(_stack(t, c), cases, settings), len(c), t) for t, c in chains]
    multiplier, count, tube = min(needs, key=lambda need: need[0])
    if round(multiplier, MULTIPLIER_DECIMALS) <= 1.0:
        bound = None if binding is None else binding(tube)
        if bound is not None:
            return bound
        return WingCapacityRefusal(f"{plain} ({_tube_text(tube, count)} carries the bending here; another check "
                                   f"refuses it)", y_m=y_m, cause="strength", od_m=tube.od_m)
    if math.isinf(multiplier):
        return WingCapacityRefusal(f"{plain} ({_tube_text(tube, count)} fails in torsion alone)", y_m=y_m,
                                   cause="torsion", od_m=tube.od_m)
    text = f"{plain} ({_tube_text(tube, count)} needs ×{multiplier:.{MULTIPLIER_DECIMALS}f} its bending capacity)"
    return WingCapacityRefusal(text, y_m=y_m, cause="strength", od_m=tube.od_m, multiplier=multiplier)


def socket_refusal(socket: KitUnavailable, joint_m: float, root: TubeStock) -> WingCapacityRefusal:
    """An insert root's fuselage socket refusal (`tubes.plan_spar`), kept as a capacity refusal with no multiplier."""
    return WingCapacityRefusal(f"{socket} (the {root.od_m * 1e3:.0f} mm root carries bonded inserts)", y_m=joint_m,
                               cause="socket", od_m=root.od_m)


def _passing_chain(host: TubeStock, cases: tuple[LoadCase, ...],
                   settings: FabricationSettings) -> Optional[tuple[TubeStock, ...]]:
    """The fewest flush inserts (1, then up to MAX_INSERTS_PER_MEMBER) with which the host carries the cases; None
    when even the longest chain fails or the chain breaks first."""
    for count in range(1, MAX_INSERTS_PER_MEMBER + 1):
        chain = insert_chain(host, count, settings)
        if chain is None:
            return None
        if _passes(bonded_section(host, chain), cases, settings):
            return chain
    return None


def insert_root_groups(depth_m: float, cases: tuple[LoadCase, ...],
                       settings: FabricationSettings) -> tuple[tuple[TubeStock, ...], ...]:
    """The fallback roots by the fewest inserts they need: those carrying the cases with 1 flush insert, then those
    needing 2, each in OD order; empty groups left out. Used only when `root_candidates` is empty."""
    fits = [t for t in settings.tubes if t.od_m <= depth_m + FIT_EPS_M]
    chains = [(t, _passing_chain(t, cases, settings)) for t in fits]
    counts = range(1, MAX_INSERTS_PER_MEMBER + 1)
    groups = (tuple(t for t, c in chains if c is not None and len(c) == n) for n in counts)
    return tuple(group for group in groups if group)


def insert_roots(depth_m: float, cases: tuple[LoadCase, ...],
                 settings: FabricationSettings) -> tuple[TubeStock, ...]:
    """The stock tubes no wider than `depth_m` that carry the load cases with 1 flush insert, or, when none does,
    with 2, in OD order (the first of `insert_root_groups`)."""
    return next(iter(insert_root_groups(depth_m, cases, settings)), ())


def first_that_builds(candidates: Sequence[TubeStock], build: Callable[[TubeStock], Built], *,
                      none_fits: KitUnavailable) -> Built:
    """The first candidate whose `build` does not refuse; else the strongest refusal (`all_refused`), or `none_fits`
    with no candidates. `plan_spar` runs it over the insert roots, one-insert roots first (M3)."""
    refusals: list[tuple[TubeStock, KitUnavailable]] = []
    for candidate in candidates:
        try:
            return build(candidate)
        except KitUnavailable as exc:
            refusals.append((candidate, exc))
    if not refusals:
        raise none_fits
    raise all_refused(refusals)


def first_group_that_builds(groups: Sequence[Sequence[TubeStock]], run: Callable[[Sequence[TubeStock]], Built], *,
                            none_fits: KitUnavailable) -> Built:
    """`run` on each root group in turn (`_lightest_root`: the plain roots, or the one- then two-insert roots); the
    first result, else the strongest group refusal (`refusal_rank`, the first on a tie), or `none_fits`."""
    refused: list[KitUnavailable] = []
    for group in groups:
        try:
            return run(group)
        except KitUnavailable as exc:
            refused.append(exc)
    if not refused:
        raise none_fits
    raise max(refused, key=refusal_rank)


def step_down_with_inserts(current: TubeStock, depth_m: float, cases: tuple[LoadCase, ...],
                           settings: FabricationSettings) -> Optional[TubeStock]:
    """The deepest stock tube that slides inside `current`, fits the depth and carries the cases with flush inserts
    (`attach_inserts` then fits them)."""
    return next((t for t in _nested_fits(settings.tubes, current, depth_m, settings)
                 if _passing_chain(t, cases, settings) is not None), None)


def step_refusal(y_m: float, current: TubeStock, depth_m: float, cases: tuple[LoadCase, ...],
                 settings: FabricationSettings) -> WingCapacityRefusal:
    """The telescoping step's refusal: named by the deepest tube that nests in `current` (review M2)."""
    return capacity_refusal(y_m, depth_m, cases, settings,
                            among=_nested_fits(settings.tubes, current, depth_m, settings))


def _bond_length_m(cases: tuple[LoadCase, ...], host: TubeStock, chain: tuple[TubeStock, ...],
                   settings: FabricationSettings) -> float:
    return max(insert_bond_length_m(m, t, host, chain, settings) for m, t in cases)


def _development_m(cases: tuple[LoadCase, ...], host: TubeStock, chain: tuple[TubeStock, ...],
                   settings: FabricationSettings) -> float:
    return max(development_length_m(m, t, host, chain, settings) for m, t in cases)


def _plain_fails_to_m(segment: SparSegment, cases: Callable[[float], tuple[LoadCase, ...]],
                      settings: FabricationSettings) -> float:
    """y_alone: the outermost y in the member where its plain tube fails, by bisection (the ratio falls outboard).
    The passing end of the final bracket, so the credit covers every failing station; the member's end when the
    plain tube fails there too."""
    lo, hi = segment.y_start_m, segment.y_end_m
    if not _passes(segment.tube, cases(hi), settings):
        return hi
    for _ in range(BISECTION_ITERATIONS):
        mid = 0.5 * (lo + hi)
        if _passes(segment.tube, cases(mid), settings):
            hi = mid
        else:
            lo = mid
    return hi


def _carrying_chain(host: TubeStock, stations: Sequence[float], cases: Callable[[float], tuple[LoadCase, ...]],
                    settings: FabricationSettings) -> Optional[tuple[TubeStock, ...]]:
    """Rules 1 and 5: the fewest flush inserts whose bonded section passes at every credited station."""
    for count in range(1, MAX_INSERTS_PER_MEMBER + 1):
        chain = insert_chain(host, count, settings)
        if chain is None:
            return None
        section = bonded_section(host, chain)
        if all(_passes(section, cases(y), settings) for y in stations):
            return chain
    return None


def _strength_refusal(host: TubeStock, stations: Sequence[float], cases: Callable[[float], tuple[LoadCase, ...]],
                      settings: FabricationSettings) -> WingCapacityRefusal:
    """Rule 5 broken: at the first credited station the member's longest stack fails, its multiplier there."""
    section = _stack(host, _longest_chain(host, settings))
    y = next((y for y in stations if not _passes(section, cases(y), settings)), stations[0])
    return capacity_refusal(y, host.od_m, cases(y), settings, among=(host,))


def _bond_refusal(y_m: float, host: TubeStock, needed_m: float, available_m: float) -> WingCapacityRefusal:
    text = (f"{unavailable_at(y_m)} (the bonded insert in the {host.od_m * 1e3:.0f} mm tube needs "
            f"{needed_m * 1e3:.1f} mm of bond; {available_m * 1e3:.1f} mm is available)")
    return WingCapacityRefusal(text, y_m=y_m, cause="bond_length", od_m=host.od_m, needed_m=needed_m,
                               available_m=available_m)


def _reach_refusal(y_m: float, host: TubeStock, reach_m: float, room_m: float, is_tip: bool) -> WingCapacityRefusal:
    limit = "the tip" if is_tip else "the next member's overlap"
    text = (f"{unavailable_at(y_m)} (the bonded insert in the {host.od_m * 1e3:.0f} mm tube needs "
            f"{reach_m * 1e3:.1f} mm of the member; {room_m * 1e3:.1f} mm is clear before {limit})")
    return WingCapacityRefusal(text, y_m=y_m, cause="overlap_reach", od_m=host.od_m, needed_m=reach_m,
                               available_m=room_m)


def _member_inserts(k: int, segments: Sequence[SparSegment], joint_m: float,
                    cases: Callable[[float], tuple[LoadCase, ...]],
                    settings: FabricationSettings) -> tuple[SparInsert, ...]:
    """Member k's inserts (`attach_inserts`): none when its plain tube passes at its inboard station."""
    segment = segments[k]
    host, y0 = segment.tube, segment.y_start_m
    if _passes(host, cases(y0), settings):
        return ()
    credited = _plain_fails_to_m(segment, cases, settings)
    stations = [y0, *(y for y in _stations(joint_m, segments[-1].y_end_m) if y0 < y < credited), credited]
    chain = _carrying_chain(host, stations, cases, settings)
    if chain is None:
        raise _strength_refusal(host, stations, cases, settings)
    overlap = settings.min_insertion_diameters * host.od_m  # R18: this member's overlap into the one inboard
    start, inboard_development = (ROOT_SPAN_M, joint_m - ROOT_SPAN_M) if k == 0 else (y0 - overlap, overlap)
    needed = _bond_length_m(cases(y0), host, chain, settings)
    if inboard_development < needed - FIT_EPS_M:  # rule 6
        raise _bond_refusal(y0, host, needed, inboard_development)
    end = credited + _development_m(cases(credited), host, chain, settings)
    is_tip = k + 1 == len(segments)
    limit = segment.y_end_m if is_tip else (segment.y_end_m
                                            - settings.min_insertion_diameters * segments[k + 1].tube.od_m)
    if end > limit + FIT_EPS_M:  # rule 7: clear of the next member's overlap in the same bore
        raise _reach_refusal(y0, host, end - y0, limit - y0, is_tip)
    return tuple(SparInsert(tube=tube, y_start_m=start, y_end_m=end, credited_to_m=credited) for tube in chain)


def attach_inserts(segments: Sequence[SparSegment], joint_m: float, cases: Callable[[float], tuple[LoadCase, ...]],
                   settings: FabricationSettings) -> tuple[SparSegment, ...]:
    """Bond flush inserts into each member whose plain tube fails at its inboard station (spec addendum, the insert
    model): the fewest (1, then 2) whose bonded section passes at every station they are credited at (rule 5),
    credited out to `_plain_fails_to_m` and running a development length (`development_length_m` there) beyond it.
    Inboard they start at the centreline for the root member (through the socket; developed over the joint distance)
    or at the member's R18 overlap start (developed over that overlap); that development must hold the bond the
    inboard station needs (rule 6), and the insert must end clear of the next member's overlap, or the tip (rule 7).
    Each broken rule refuses with its own cause (`WingCapacityRefusal`)."""
    return tuple(replace(segment, inserts=_member_inserts(k, segments, joint_m, cases, settings))
                 for k, segment in enumerate(segments))


def _sleeve_reach_refusal(y_m: float, sleeve: TubeStock, inner: TubeStock, end_m: float, foam_reach_m: float,
                          inner_end_m: float) -> WingCapacityRefusal:
    """The sleeve cannot reach `end_m`: names what binds, the foam's room for the sleeve's OD or, when it ends
    first, the continuous tube's own end."""
    if inner_end_m - FIT_EPS_M < foam_reach_m:
        limit = f"the continuous {inner.od_m * 1e3:.0f} mm tube ends at y = {inner_end_m * 1e3:.1f} mm"
    else:
        limit = f"the foam admits {sleeve.od_m * 1e3:.0f} mm only to y = {foam_reach_m * 1e3:.1f} mm"
    text = (f"the {sleeve.od_m * 1e3:.0f} mm sleeve has to reach y = {end_m * 1e3:.1f} mm for the continuous "
            f"{inner.od_m * 1e3:.0f} mm tube to carry alone; {limit}")
    return WingCapacityRefusal(text, y_m=y_m, cause="sleeve_reach", od_m=sleeve.od_m, needed_m=end_m,
                               available_m=min(foam_reach_m, inner_end_m))


def _sleeve_bond_refusal(y_m: float, sleeve: TubeStock, inner: TubeStock, needed_m: float,
                         available_m: float) -> WingCapacityRefusal:
    text = (f"the bonded {sleeve.od_m * 1e3:.0f} mm sleeve needs {needed_m * 1e3:.1f} mm of bond over the continuous "
            f"{inner.od_m * 1e3:.0f} mm tube; the joint gives {available_m * 1e3:.1f} mm (skin to centreline)")
    return WingCapacityRefusal(text, y_m=y_m, cause="bond_length", od_m=sleeve.od_m, needed_m=needed_m,
                               available_m=available_m)


def sleeved_members(root: TubeStock, joint_m: float, semi_span_m: float, depth_at: Callable[[float], float],
                    cases: Callable[[float], tuple[LoadCase, ...]],
                    settings: FabricationSettings) -> tuple[SparSegment, ...]:
    """The EPP root as a sleeve (user decision 2026-12-17): the flush tube inside `root` runs continuously from the
    centreline through the old step, and `root` is bonded over it from the centreline as a sleeve.
    - Credit (as an insert's): the sleeve's section (root + the fewest flush chain, the continuous tube first)
      to the last station where the continuous tube alone fails (`_plain_fails_to_m`), checked at every credited
      station (rule 5).
    - Bond (rule 6): the joint distance develops the bond the joint needs (`insert_bond_length_m`).
    - Outboard: the sleeve runs one development length past the credit and must end where the foam still admits
      its OD and before the continuous tube's own end (both `depth_limit_m`), else a `sleeve_reach` refusal naming
      the limit that binds. There is no step overlap (rule 7 does not apply).
    - The continuous tube carries alone from the sleeve's end, checked there like any member start; it and the
      members outboard of it telescope (with insert steps) and take inserts by `attach_inserts`.
    Returns the sleeve (`sleeved`, its chain as inserts over its full length) and the members outboard."""
    first = insert_chain(root, 1, settings)
    if first is None:  # a rod or no flush stock: no tube to run through the sleeve
        raise capacity_refusal(joint_m, root.od_m, cases(joint_m), settings, among=(root,))
    inner = first[0]
    credited = _plain_fails_to_m(SparSegment(inner, joint_m, semi_span_m), cases, settings)
    stations = [joint_m, *(y for y in _stations(joint_m, semi_span_m) if joint_m < y < credited), credited]
    chain = _carrying_chain(root, stations, cases, settings)
    if chain is None:
        raise _strength_refusal(root, stations, cases, settings)
    needed = _bond_length_m(cases(joint_m), root, chain, settings)
    if joint_m - ROOT_SPAN_M < needed - FIT_EPS_M:  # rule 6
        raise _sleeve_bond_refusal(joint_m, root, inner, needed, joint_m - ROOT_SPAN_M)
    end = credited + _development_m(cases(credited), root, chain, settings)
    foam_reach = depth_limit_m(depth_at, root.od_m, joint_m, semi_span_m)
    inner_end = depth_limit_m(depth_at, inner.od_m, joint_m, semi_span_m)  # where telescoping steps the tube down
    if end > min(foam_reach, inner_end - FIT_EPS_M) + FIT_EPS_M:
        raise _sleeve_reach_refusal(joint_m, root, inner, end, foam_reach, inner_end)
    members = telescoping_members(inner, joint_m, semi_span_m, depth_at, cases, settings, with_inserts=True)
    if end > members[0].y_end_m - FIT_EPS_M:  # telescoping's own bisection of the same step, to its tolerance
        raise _sleeve_reach_refusal(joint_m, root, inner, end, foam_reach, members[0].y_end_m)
    sleeve = SparSegment(root, joint_m, end, tuple(SparInsert(tube=t, y_start_m=ROOT_SPAN_M, y_end_m=end,
                                                              credited_to_m=credited) for t in chain), sleeved=True)
    outboard = attach_inserts((replace(members[0], y_start_m=end), *members[1:]), joint_m, cases, settings)
    return (sleeve, *outboard)
