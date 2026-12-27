"""The closed design (`closure.ClosedDesign`) and the CAD re-run's pure parts: whether the CAD's ledger or pod moved
(K-61), whether a re-run is skipped (K-60), and the re-sized design's record (K-71). Moved out of `as_built.closure`
(pod and boom plan Task 13e) to keep that module under its line limit; `closure` re-exports every name."""

import math
from dataclasses import astuple, dataclass, field, replace
from typing import Final, Mapping, Optional, Sequence

from src.schemas.components import SelectedBOM
from src.units import MM_PER_M
from src.schemas.state import AS_BUILT_LEDGER_SOURCE, CADArtifacts, SizingOutput
from src.tools.aero_cad.payload_fit import pod_size_text
from src.tools.database.packs import PackPin
from src.tools.fabrication.build_kit import KIT_GROUPS_REFUSAL
from src.tools.fabrication.kit_gate import POD_KEY_DECIMALS
from src.tools.fabrication.kit_pod import POD_DIAMETER_TOLERANCE_M
from src.tools.fabrication.spar_insert_plan import CapacityRecord
from src.tools.gear import NOSE_LEG_KEY, cuts_nose_leg
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import WIRING_KEY
from src.tools.sizing.pod_record import built_pod_fields, cad_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.topology import GROUP2_UPPER_KG

# K-57: a kit/no-kit cycle resolved to the kit reports the resolving state's own sizing, whose breakdown is the model's
# (g1: the kit is built at the model's sized MTOW); consumers must not read its items as the kit's.
CYCLE_RESOLVED_KIT_SOURCE: Final[str] = "kit (cycle-resolved; model breakdown)"
# Controller's call (ruling K-61): CAD re-runs the closure when the total of its fed-back ledger (the gear excluded,
# CAD_UNCOMPARED_KEYS) differs from the host's by more than this fraction of MTOW; below it the MTOW change is within
# sizing's own resolution. Not per key: the routed wiring always differs from the estimate key by key.
CAD_RERUN_TOL: Final[float] = 0.005
# Controller's call (plan Task 15): ... or when the packed pod's diameter or length differs from the host's built pod by
# more than this. Basis: the kit pod search's own resolution (`kit_pod.POD_DIAMETER_TOLERANCE_M`, 0.5 mm); a smaller
# difference is the same pod to that search.
CAD_POD_RERUN_TOL_M: Final[float] = POD_DIAMETER_TOLERANCE_M
GEAR_KEY: Final[str] = "landing_gear"
CAD_UNCOMPARED_KEYS: Final[tuple[str, ...]] = (GEAR_KEY,)  # K7: sizing's own gear model, in the host and on re-run
# The notes every closed design opens with (structure and pod, margins to the lines): the as-built report section
# states them (Task 16); the notes after them (cycle resolution, CAD re-run) are run warnings (review M3).
REPORT_NOTE_COUNT: Final[int] = 2
@dataclass(frozen=True)
class ClosedDesign:
    """The closed design: the sizing (on `built`, or the model estimate when `built` is None), its BOM, the passes it
    took and its notes (structure source and pod, margins to the lines, any cycle resolution)."""

    sizing: SizingOutput
    bom: SelectedBOM
    built: Optional[BuiltMass]
    passes: int
    notes: tuple[str, ...]
    pod_cap_m: Optional[float] = None  # the effective pod cap, max(COTS-fit base, anchor) x MAX_POD_GROWTH
    # What the closure decided by rule and sized on (a held battery class, a stepped root: `knobs` keys), and the pack it
    # pinned; the CAD re-run sizes on them too (`closure.size_from_cad`).
    rule_overrides: Mapping[str, float] = field(default_factory=dict)
    pack_pin: Optional[PackPin] = None
    # Why its kit is not ready to build, or why it has none (the closure's state's own refusal); None: ready, or no
    # refusal recorded (a design not closed on a kit)
    refusal: Optional[str] = None

    @property
    def is_ready(self) -> bool:
        """The kit's own ready state: a kit is booked and nothing refuses it (Task 13i, item 4)."""
        return self.built is not None and self.refusal is None

    @property
    def warning_notes(self) -> tuple[str, ...]:
        """The notes after the structure and margin notes (REPORT_NOTE_COUNT): cycle resolution and CAD re-run."""
        return self.notes[REPORT_NOTE_COUNT:]


def needs_rerun(host: BuiltMass, ledger: Mapping[str, float], pod: PodShape, mtow_kg: float) -> bool:
    """The CAD ledger or pod moved (K-61): the ledger's total (the gear not compared, CAD_UNCOMPARED_KEYS) differs from
    the host's by more than CAD_RERUN_TOL x `mtow_kg`, or a side of the pod (a round one's diameter or length) by more
    than CAD_POD_RERUN_TOL_M."""
    def total(items: Mapping[str, float]) -> float:
        return math.fsum(mass for key, mass in items.items() if key not in CAD_UNCOMPARED_KEYS)

    mass_moved = abs(total(ledger) - total(host.items)) > CAD_RERUN_TOL * mtow_kg
    sides = ((p.width_m, p.height_m, p.length_m) for p in (pod, host.pod))
    return mass_moved or any(abs(cad - built) > CAD_POD_RERUN_TOL_M for cad, built in zip(*sides))


def cad_moved(closed: ClosedDesign, cad: Optional[CADArtifacts]) -> bool:
    """`needs_rerun` for a closed design and its CAD: never for a host without a kit or a CAD without one (nothing to
    seed the re-sizing with), nor without a CAD."""
    pod = None if cad is None else cad_pod(cad)
    if closed.built is None or cad is None or cad.as_built_ledger is None or cad.built_pod_m is None or pod is None:
        return False
    return needs_rerun(closed.built, cad.as_built_ledger, pod, closed.sizing.mtow_kg)


def rerun_skipped(closed: ClosedDesign) -> bool:
    """K-60 (a): a cycle-resolved kit skips the CAD re-run (it has no kit fixed point; re-sizing re-enters its cycle)."""
    return closed.sizing.structure_source == CYCLE_RESOLVED_KIT_SOURCE


def _cad_result(host: ClosedDesign, sizing: SizingOutput, bom: SelectedBOM, cad: BuiltMass) -> ClosedDesign:
    """The re-sized design: the CAD ledger with sizing's own gear (K7), the host's structure source (a cycle-resolved
    kit keeps its label, M2), its pod cap, and one more pass."""
    # the wiring sizing booked: the routed wiring, or the re-sized set's own estimate when the set changed
    booked = {GEAR_KEY: sizing.empty_mass_breakdown[GEAR_KEY], WIRING_KEY: sizing.estimated_wiring_kg}
    # the booked wiring stands for the set sizing matched (the routed set when it held), so it carries that set
    match = sizing.propulsion_match
    wiring_set = cad.wiring_set if match is None else match.set_key
    reported = replace(cad, items={**cad.items, **booked}, wiring_set=wiring_set)
    passes = host.passes + 1
    update = {"structure_source": host.sizing.structure_source, "built_mass_passes": passes,
              **built_pod_fields(cad.pod), "kit_pod_anchor_m": cad.pod_anchor_m}
    if host.sizing.overwrap_pod_growth is not None:  # the host's kit pod search drove it (Task 6f2)
        update["overwrap_pod_growth"] = host.sizing.overwrap_pod_growth
    if cad.wiring_set is None or match is None or match.set_key == cad.wiring_set:
        wiring = "routed wiring"
    else:  # the routed wiring is the first set's (`BuiltMass.wiring_set`)
        wiring = (f"wiring estimate for its {match.series}S set (the routed wiring was gauged for the first CAD's "
                  f"{cad.wiring_set[0]}S set)")
    note = (f"CAD re-run: sized on the CAD ledger at the balanced wing station (its kit, {wiring} and pod "
            f"{pod_size_text(cad.pod, ' x ', 1)}): MTOW "
            f"{host.sizing.mtow_kg:.3f} -> {sizing.mtow_kg:.3f} kg")
    return ClosedDesign(sizing.model_copy(update=update), bom, reported, passes,
                        (*host.notes, note, *_moved_by_item(host.sizing, sizing)), host.pod_cap_m,
                        host.rule_overrides, host.pack_pin, host.refusal)


NOTE_ITEM_KG: Final[float] = 0.0005  # items that moved less than this are left out of the line (it prints grams)


def _moved_by_item(host: SizingOutput, resized: SizingOutput) -> tuple[str, ...]:
    """A plain line saying item by item why the re-size on the CAD ledger differs from the closure's sizing, when its
    MTOW moved by more than CAD_RERUN_TOL (Task 13b, item 2); none otherwise."""
    if abs(resized.mtow_kg - host.mtow_kg) <= CAD_RERUN_TOL * host.mtow_kg:
        return ()
    moves = [(resized.battery_mass_kg - host.battery_mass_kg, "battery",
              f" ({host.battery_pack_name} -> {resized.battery_pack_name})"
              if resized.battery_pack_name != host.battery_pack_name else "")]
    for key in sorted(set(host.empty_mass_breakdown) | set(resized.empty_mass_breakdown)):
        moved = resized.empty_mass_breakdown.get(key, 0.0) - host.empty_mass_breakdown.get(key, 0.0)
        moves.append((moved, key.replace("_", " "), ""))
    words = [f"{name} {1e3 * kg:+.0f} g{extra}" for kg, name, extra in sorted(moves, key=lambda m: -abs(m[0]))
             if abs(kg) >= NOTE_ITEM_KG]
    return (f"CAD re-size against the closure, by item: {', '.join(words)} (MTOW {host.mtow_kg:.3f} -> "
            f"{resized.mtow_kg:.3f} kg)",)


def cap_reason(sizing: SizingOutput) -> str:
    """Why a re-sized design gets no kit: its group, past the Group 2 line the kit covers."""
    return (f"the re-sized design is DoD Group {sizing.dod_group} (MTOW {sizing.mtow_kg:.3f} kg; Group 2 ends at "
            f"{GROUP2_UPPER_KG:g} kg): {KIT_GROUPS_REFUSAL}, so no kit")


def _cap_result(host: ClosedDesign, sizing: SizingOutput, bom: SelectedBOM) -> ClosedDesign:
    """K-71: the re-sized design past the Group 2 line, reported in its own group with no kit (structure:
    AS_BUILT_LEDGER_SOURCE, N1; no built pod), one pass more than the host."""
    passes = host.passes + 1
    update = {"structure_source": AS_BUILT_LEDGER_SOURCE, "built_mass_passes": passes, **built_pod_fields(None),
              "kit_pod_anchor_m": None}
    note = (f"CAD re-run: sized on the CAD ledger at the balanced wing station: MTOW {host.sizing.mtow_kg:.3f} -> "
            f"{sizing.mtow_kg:.3f} kg; {cap_reason(sizing)}: its masses are the kit ledger's, and no kit is delivered")
    return ClosedDesign(sizing.model_copy(update=update), bom, None, passes, (*host.notes, note), None,
                        host.rule_overrides, host.pack_pin, cap_reason(sizing))


StateKey = tuple[bool, Optional[str], Optional[tuple[float, ...]]]
@dataclass(frozen=True)
class ClosureState:
    """One pass: `sizing` (sized on `sized_on`), its BOM, and the built mass of the kit built from it (`next_built`;
    None when the kit is refused or does not cover the design; `refusal` says why, or why a flat pod's kit is not
    ready). `anchor_m` is the pod the growth cap is anchored on (frozen from the first pass)."""

    sizing: SizingOutput
    bom: SelectedBOM
    sized_on: Optional[BuiltMass]
    next_built: Optional[BuiltMass]
    anchor_m: Optional[float] = None
    refusal: Optional[str] = None
    pod_cap_m: Optional[float] = None  # the effective cap of the pod search that built `next_built`
    kit_model_pod_m: Optional[float] = None  # the pod floor the first pass was re-sized on (kit-structure model)
    # The capacity record of the refusal that left the pass with no kit (`spar_insert_plan.refusal_capacity`; None: a
    # kit was cut, or the refusal is not the wing spar's): what the root step reads of a full pass (`root_step`).
    capacity: Optional[CapacityRecord] = None

    @property
    def key(self) -> StateKey:
        """(kit yes/no, pack, pod rounded to POD_KEY_DECIMALS: a round one's diameter; a flat one's three sides, the
        wing's joint and the tail boom's tube, which the next sizing starts from)."""
        built = self.next_built
        if built is None:
            return False, self.sizing.battery_pack_name, None
        pod, sides = built.pod, (built.pod.width_m,)
        if not pod.is_round:
            joint = () if built.wing_joint is None else astuple(built.wing_joint)
            sides = (pod.width_m, pod.height_m, pod.length_m, *joint, *(built.tail_boom_tube_m or ()))
        return True, self.sizing.battery_pack_name, tuple(round(side, POD_KEY_DECIMALS) for side in sides)


def _pod_text(state: ClosureState) -> str:
    built = state.next_built
    return "-" if built is None else f"{built.pod.width_m * MM_PER_M:.1f} mm"


def _kit_text(state: ClosureState) -> str:
    if state.next_built is None:
        return f"kit no ({state.refusal})"
    return "kit yes" if state.refusal is None else f"kit yes, not ready ({state.refusal})"


def describe_states(states: Sequence[ClosureState]) -> str:
    """One readable entry per pass: MTOW, kit yes/no (with the refusal), pack and pod."""
    return "; ".join(f"pass {i}: {s.sizing.mtow_kg:.3f} kg, {_kit_text(s)}, pack {s.sizing.battery_pack_name or '-'}, "
                     f"pod {_pod_text(s)}" for i, s in enumerate(states, 1))


def as_built_kg(state: ClosureState) -> float:
    """The state's sized MTOW with the items of the kit built from it in place of the ones it was sized with. A kit
    that cuts its nose leg books its parts in its fuselage, so sizing's own nose leg (`gear.NOSE_LEG_KEY`, on a pass
    sized without a kit) is taken out too: the leg is counted once (Task 13i)."""
    if state.next_built is None:
        raise ValueError("as-built mass: the state built no kit")
    breakdown = state.sizing.empty_mass_breakdown
    nose_kg = breakdown.get(NOSE_LEG_KEY, 0.0) if cuts_nose_leg(state.next_built.pod) else 0.0
    return state.sizing.mtow_kg - nose_kg + math.fsum(mass - breakdown.get(key, 0.0)
                                                      for key, mass in state.next_built.items.items())
