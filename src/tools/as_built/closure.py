"""Host kit/mass closure at the default wing station (kit-fix spec 5.2, plan Task 14).

Every entry point (pipeline, agent nodes, evaluator and so the explorer) sizes through `size_as_built`, so each gets
the same MTOW. One pass, in a fixed order:
1. size (`size_aircraft`, on the previous pass's built mass) and select the BOM; on the first pass a kit-eligible
   EPP (foam) design is re-sized once on the kit-structure model (`sizing.kit_structure`: the kit's pod floor,
   plywood pod, R13 tail boom and glue) and its BOM re-selected, unless that sizing falls outside the kit's groups
   (later-queue A; EPP only, ruling L-13); a kit-model sizing that does not close raises (never hidden);
2. a design the kit does not cover (`kit_eligible`) stops there: structure "model estimate";
3. otherwise the pod (`kit_pod`, its growth cap anchored on the first pass's pod) and the kit at
   DEFAULT_WING_STATION (`default_station_kit`); its `kit_ledger` is the next built mass. A kit refusal means no kit,
   never an exception. The pod growth the centreline overwrap drove in the closed design's pod search, with its cost,
   is measured once and booked on the closed sizing (`pod_growth.overwrap_pod_growth`, Task 6f2; reporting only).
A flat-sided pod (`sizing.pod_pass`) goes through the same loop. Its kit (`closure_kit`) also gives the next pass the
wing's joint, the tail boom's tube and any height it added; one that is cut but not ready to build is booked too,
and a warning says why. The first pass is sized again at the width its joint needs (`_at_joint_width`).
The loop stops when the state (kit yes/no, pack, pod) repeats and the MTOW moved less than BUILT_LOOP_TOL. A cycle (an
earlier state repeated: kit/no-kit, or kit-only from a pack or pod alternation) resolves to the kit if any state's kit
builds at its own sized MTOW, else to no kit (spec 8, ruling K-57); a kit/no-kit cycle may come from the cap or from a
kit refusal at another mass (g1: on its lighter kit mass the smaller wing's wing-box bolt fails its edge distance). A loop still unsettled after MAX_BUILT_PASSES raises `SizingDivergenceError`
naming the states.

K7: the landing gear and the wiring stay sizing's own (its gear model and wiring estimate at its own MTOW): they are
left out of the built mass fed back into sizing and taken from the final sizing for the reported ledger.

The CAD re-run (plan Task 15): CAD balances the design at its own wing station and packs the kit around every placed
part, with the wiring routed. `needs_rerun` compares that CAD ledger's total and its pod with the host's; beyond
CAD_RERUN_TOL / CAD_POD_RERUN_TOL_M (K-61), `size_from_cad` re-sizes on the CAD ledger (routed wiring included, K7,
for the propulsion set it was routed for; the gear stays sizing's own; past the Group 2 kit cap the re-sized design
is reported without a kit, K-71) and the callers re-run BOM and CAD, at most MAX_CAD_RERUNS times. A cycle-resolved
kit skips the re-run, and a re-run that would lose the first CAD's kit keeps the first design and CAD (K-60, consistent
with K-57).
"""

import functools
import logging
import json
import math
from dataclasses import astuple, dataclass, field, replace
from pathlib import Path
from typing import Final, Generic, Mapping, Optional, Sequence, TypeVar

from pydantic import BaseModel

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import MIN_POD_DIAMETER_KEY
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import AS_BUILT_LEDGER_SOURCE, CADArtifacts, SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.payload_fit import exceeds, flown_pod_needed_m, needed_pod_m, pod_size_text
from src.tools.as_built.ledger import kit_ledger
from src.tools.as_built.pod_growth import overwrap_pod_growth
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import CATALOG_VERSION, catalog_version, ensure_catalog
from src.tools.fabrication.build_kit import KIT_GROUPS_REFUSAL
from src.tools.fabrication.closure_kit import flat_closure_kit, forget_kits
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.kit_gate import (POD_KEY_DECIMALS, default_station_kit, default_station_layout,
                                            kit_eligible, settled_on)
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, POD_DIAMETER_TOLERANCE_M, kit_pod, pod_search_start_m
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.kit_structure import KitStructure
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.mass_model import pod_shell_kg
from src.tools.sizing.mission_solver import WIRING_KEY, component_needs, size_aircraft
from src.tools.sizing.pack_loop import SIZING_BUDGET
from src.tools.sizing.pod_record import built_pod_fields, cad_pod, joint_record_of, sized_pod
from src.tools.gear import NOSE_LEG_SHARE, cuts_nose_leg
from src.tools.sizing.pod_pass import round_pod_reason
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.topology import GROUP2_UPPER_KG
from src.tools.sizing.wing_seat import least_pod_width_m
from src.units import MM_PER_M

# Controller's call (spec 6): passes agree when |dMTOW| / MTOW is below this; 1e-3 of MTOW is 30x inside the 3 %
# MTOW_TOLERANCE the as-built agreement gate uses, so a settled loop never moves a design across that gate.
BUILT_LOOP_TOL: Final[float] = 1e-3
# Controller's call (spec 6): the cap on closure passes. A kit design takes at least 2 (sized without its kit, then
# on it). Ruling L-14 (later-queue A, 2026-12-10): raised from 8 (the matched loop's slowest reference, g3, 8 matched
# passes, K-39) to 12 for a monotone, shrinking sequence still settling: g1_epp_hand on the kit-structure model climbed
# 3.460 -> 3.847 kg with each step about half the last and was still settling at pass 8. Since L-16 (EPP pod density
# 1.50 kg/m2) its first pass is 3.486 kg and it settles at 3.8614 kg in 11 passes (final review M6).
MAX_BUILT_PASSES: Final[int] = 12
# Final review I1/M1: a design without a kit then flies the pod it needs (`_fly_needed_pod`) in passes of its own, so a
# closure that used all MAX_BUILT_PASSES can still fly it. Controller's call: 6. Basis: g2, g2 with a hyperspectral
# Custom and g3 each settle in 3 of these passes (host closure, final fix wave), so 6 is twice the slowest.
POD_FLIGHT_PASSES: Final[int] = 6
CLOSURE_CACHE_SIZE: Final[int] = 256
logger = logging.getLogger(__name__)
MODEL_KEYS: Final[tuple[str, ...]] = ("landing_gear", "wiring")  # K7: sizing's own gear model and wiring estimate
# The user's "~30 kg" kit extension line (spec decision 2: the user's figure, not a sourced one). Not enabled (K-54:
# Task 11 skipped; the kit cap stays at the Group 2 line); reported as a margin only.
KIT_EXTENSION_LINE_KG: Final[float] = 30.0
MODEL_ESTIMATE: Final[str] = "model estimate"
NO_FLAT_KIT: Final[str] = "No kit: this design is sized on estimated masses, for its laser-cut kit can't be built"
FLAT_KIT_NOT_READY: Final[str] = "Kit not ready, seen with the wing at its default station"
KIT_SOURCE: Final[str] = "kit"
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
# Controller's call (plan Task 15): sizing -> BOM -> CAD re-runs at most once per CAD stage. Basis: one correction pass
# on the balanced station's kit (each re-run is another OpenVSP balance search), recorded at the re-baseline.
MAX_CAD_RERUNS: Final[int] = 1
# Later-queue A (ruling L-13): an EPP (foam) kit design's first pass sizes twice, plain and then on the kit-structure
# model (`_on_kit_model`); the closure budget counts this extra sizing for EPP designs (Tasks 12-13 review I1).
KIT_MODEL_RESIZES: Final[int] = 1
GEAR_KEY: Final[str] = "landing_gear"
CAD_UNCOMPARED_KEYS: Final[tuple[str, ...]] = (GEAR_KEY,)  # K7: sizing's own gear model, in the host and on re-run
# K-60: the flag a CAD carries when the re-run would have lost the kit the first CAD built (the reason follows it)
CAD_KEPT_FLAG: Final[str] = "re-run lost the kit — first CAD kept"
# K-63: ... or when the re-run failed (a design error, or a file error saving or restoring the first CAD's files)
CAD_FAILED_FLAG: Final[str] = "re-run failed — first CAD kept"
# Final review I2 / K-71 (replaces K-62's keep-first): the re-size on the CAD ledger crossed the Group 2 line, so the
# re-sized design is reported in its own group with no kit; the flag says what is delivered (the reason follows it)
CAD_CAP_FLAG: Final[str] = ("re-sized on the CAD ledger past the Group 2 kit cap — the re-sized design is reported "
                            f"without a kit (structure: {AS_BUILT_LEDGER_SOURCE})")
# The notes every closed design opens with (structure and pod, margins to the lines): the as-built report section
# states them (Task 16); the notes after them (cycle resolution, CAD re-run) are run warnings (review M3).
REPORT_NOTE_COUNT: Final[int] = 2
CYCLE_SKIP_FLAG: Final[str] = ("CAD re-run skipped: the kit is cycle-resolved (no kit state matches its own as-built "
                               "mass, so a re-size would re-enter the cycle); its sized vs built gap is left to the "
                               "agreement gate")

StateKey = tuple[bool, Optional[str], Optional[tuple[float, ...]]]
T = TypeVar("T")
ModelT = TypeVar("ModelT", bound=BaseModel)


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

    @property
    def warning_notes(self) -> tuple[str, ...]:
        """The notes after the structure and margin notes (REPORT_NOTE_COUNT): cycle resolution and CAD re-run."""
        return self.notes[REPORT_NOTE_COUNT:]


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


@dataclass(frozen=True)
class _Inputs:
    req: OperationalRequirements
    overrides: Mapping[str, float]
    assumptions: DesignAssumptions
    settings: FabricationSettings
    db_path: Path
    round_only: bool = False  # sized on the round pod: the flat design grew past Group 1 (`_close`)


@dataclass(frozen=True)
class _Keyed(Generic[T]):
    """A value hashed and compared by its JSON key only, so unhashable models can ride through `lru_cache`."""

    key: str
    value: T = field(compare=False, hash=False)


def _without(built: BuiltMass, keys: Sequence[str]) -> BuiltMass:
    items = {key: mass for key, mass in built.items.items() if key not in keys}
    return replace(built, items=items)


def _sizing_input(built: Optional[BuiltMass]) -> Optional[BuiltMass]:
    """The built mass sizing is given: without MODEL_KEYS, so the gear and wiring stay sizing's own (K7)."""
    return None if built is None else _without(built, MODEL_KEYS)


def _with_model_keys(built: BuiltMass, sizing: SizingOutput) -> BuiltMass:
    """The reported ledger: the kit items, with the gear and wiring of `sizing` (K7)."""
    model = {"landing_gear": sizing.empty_mass_breakdown["landing_gear"], "wiring": sizing.estimated_wiring_kg}
    return replace(built, items={**built.items, **model}, wiring_set=None)


def _anchor_m(sizing: SizingOutput, bom: SelectedBOM) -> float:
    """The first pass's sized / COTS-fit pod: what the pod growth cap is anchored on (spec 5.2). A flat pod is sized
    from its contents already."""
    if not sized_pod(sizing).is_round:
        return sized_pod(sizing).width_m
    return max(components.required_fuselage_diameter_m(sizing, bom), sized_pod(sizing).width_m)


def _kit_built(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float,
               settings: FabricationSettings,
               sized_on: Optional[BuiltMass] = None) -> tuple[Optional[BuiltMass], Optional[str]]:
    """(the built mass of the kit at the default station, None) or (None, why there is no kit)."""
    if not sized_pod(sizing).is_round:
        return _flat_kit_built(sizing, bom, anchor_m, settings, sized_on)
    found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
    try:
        kit = default_station_kit(sizing, bom, found.pod, settings)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return None, str(exc)
    layout = default_station_layout(sizing, bom, found.pod, settings)
    ledger = kit_ledger(kit, sizing.empty_mass_breakdown["landing_gear"], sizing.estimated_wiring_kg, settings)
    return BuiltMass(ledger, layout.pod, anchor_m), None


def _flat_kit_built(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float, settings: FabricationSettings,
                    sized_on: Optional[BuiltMass]) -> tuple[Optional[BuiltMass], Optional[str]]:
    """`_kit_built` for a flat pod: with the wing's joint and the tail boom's tube, which the next sizing takes over. A
    kit that is cut but not ready to build is booked too, with the reason: its masses are nearer the truth than the
    model's, and at the mass that it settles on it may be ready. The height that its wing box needed over the
    contents' is kept from pass to pass (`sized_on`): it follows the joint and the avionics, not the battery, so sizing
    can choose the battery's box by it. A width that the kit added is not handed on: a wider pod is heavier, asks the kit
    for more, and the two would climb together."""
    found = flat_closure_kit(sizing, bom, settings, anchor_m)
    if found.kit is None or found.tube is None:
        return None, found.refusal or "no kit was built"
    gear_kg = sizing.empty_mass_breakdown["landing_gear"]  # sized on a kit: the main legs already (`_with_built`)
    gear_kg *= 1.0 - NOSE_LEG_SHARE if sized_on is None and cuts_nose_leg(found.pod) else 1.0
    ledger = kit_ledger(found.kit, gear_kg, sizing.estimated_wiring_kg, settings)
    has_grown = found.pod.height_m > sized_pod(sizing).height_m + POD_DIAMETER_TOLERANCE_M
    least_m = found.pod.height_m if has_grown else 0.0 if sized_on is None else sized_on.least_pod_height_m
    return BuiltMass(ledger, found.pod, anchor_m, wing_joint=found.joint, least_pod_height_m=least_m,
                     tail_boom_tube_m=(found.tube.od_m, found.tube.id_m), kit_note=found.note), found.refusal


def _sized(inputs: _Inputs, sized_on: Optional[BuiltMass],
           kit: Optional[KitStructure] = None) -> tuple[SizingOutput, SelectedBOM]:
    """`req` sized (on `sized_on`, or on the kit-structure model `kit`) and its BOM."""
    sizing = size_aircraft(inputs.req, dict(inputs.overrides), inputs.assumptions, _sizing_input(sized_on), kit,
                           round_pod=inputs.round_only)
    return sizing, select_bom(inputs.db_path, component_needs(sizing, inputs.req), inputs.assumptions)


def _on_kit_model(inputs: _Inputs, sizing: SizingOutput, bom: SelectedBOM,
                  anchor_m: float) -> Optional[tuple[SizingOutput, SelectedBOM, float]]:
    """The first pass re-sized on the kit-structure model at the kit's pod floor (later-queue A), with its BOM and
    that floor; None when the re-sized design is past the kit's groups (the plain state then stands)."""
    pod_m = kit_pod(sizing, bom, inputs.settings, anchor_m=anchor_m).pod.width_m
    kit_sizing, kit_bom = _sized(inputs, None, KitStructure(inputs.settings, pod_m))
    return (kit_sizing, kit_bom, pod_m) if kit_eligible(kit_sizing) else None


def _at_joint_width(inputs: _Inputs, sizing: SizingOutput,
                    bom: SelectedBOM) -> Optional[tuple[SizingOutput, SelectedBOM]]:
    """A flat design's first pass sized again on a pod as wide as its wing joint needs, where the contents alone ask for
    less: another arrangement of the battery, or another pack, is then the lightest. None when they ask for as much, or
    when no joint settles (the kit's own refusal then says why)."""
    try:
        least_m = least_pod_width_m(settled_on(sizing, bom, sized_pod(sizing), inputs.settings))
    except (KitUnavailable, PusherBoomClearanceError):
        return None
    if least_m <= sized_pod(sizing).width_m:
        return None
    return _sized(replace(inputs, overrides={**inputs.overrides, MIN_POD_DIAMETER_KEY: least_m}), None)


def _on_foam(sizing: SizingOutput) -> bool:
    """The kit-structure model covers EPP (foam) designs only (ruling L-13)."""
    return sizing.wing_material == EPP_WING


def _pass(inputs: _Inputs, sized_on: Optional[BuiltMass], anchor_m: Optional[float]) -> ClosureState:
    """One closure pass (module docstring, steps 1-3); the first re-sizes a kit design on the kit-structure model."""
    sizing, bom = _sized(inputs, sized_on)
    if not kit_eligible(sizing):
        refusal = f"Group {sizing.dod_group}: {KIT_GROUPS_REFUSAL}"
        return ClosureState(sizing, bom, sized_on, None, anchor_m, refusal)
    if sized_on is None and not sized_pod(sizing).is_round:
        sizing, bom = _at_joint_width(inputs, sizing, bom) or (sizing, bom)
    anchor = _anchor_m(sizing, bom) if anchor_m is None else anchor_m
    kit_model = _on_kit_model(inputs, sizing, bom, anchor) if sized_on is None and _on_foam(sizing) else None
    kit_pod_m: Optional[float] = None
    if kit_model is not None:
        sizing, bom, kit_pod_m = kit_model
    built, refusal = _kit_built(sizing, bom, anchor, inputs.settings, sized_on)
    cap = pod_search_start_m(sizing, bom, anchor) * MAX_POD_GROWTH
    return ClosureState(sizing, bom, sized_on, built, anchor, refusal, cap, kit_pod_m)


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


def margin_note(mtow_kg: float) -> str:
    """The margins of `mtow_kg` to the Group 2 line (the kit cap) and to the 30 kg line (the report states them)."""
    return (f"margins: {GROUP2_UPPER_KG - mtow_kg:+.3f} kg to the Group 2 line ({GROUP2_UPPER_KG:g} kg, the kit "
            f"cap); {KIT_EXTENSION_LINE_KG - mtow_kg:+.3f} kg to the {KIT_EXTENSION_LINE_KG:g} kg line (kits above "
            "the Group 2 line not enabled)")


def budget_note(kit_model: bool = False, pod_flight: bool = False) -> str:
    """The whole sizing budget (spec 5.1, final review M4): each closure pass, the kit-model re-size of an EPP design's
    first pass (`kit_model`, Tasks 12-13 review I1), the passes that fly a no-kit design's needed pod (`pod_flight`,
    final review M1) and the CAD re-size are one sizing, whose own budget the pack loop states (SIZING_BUDGET)."""
    resizes = KIT_MODEL_RESIZES if kit_model else 0
    pod_passes = POD_FLIGHT_PASSES if pod_flight else 0
    sizings = MAX_BUILT_PASSES + resizes + pod_passes + MAX_CAD_RERUNS
    kit_term = f" + {resizes} kit-model re-size" if resizes else ""
    pod_term = f" + {pod_passes} pod-flight passes" if pod_passes else ""
    return (f"closure budget ({MAX_BUILT_PASSES} closure passes{kit_term}{pod_term} + {MAX_CAD_RERUNS} CAD re-size) x "
            f"{SIZING_BUDGET} sizings each = {sizings * SIZING_BUDGET} sizings")


def kit_model_note(pod_m: float) -> str:
    """What the structure note gains when the first pass was re-sized on the kit-structure model."""
    return f"first pass sized on the kit-structure model (pod {pod_m * MM_PER_M:.1f} mm)"


def _with_kit_model_note(closed: ClosedDesign, first: ClosureState) -> ClosedDesign:
    """`closed` with its structure note naming the kit-structure model the first pass was sized on (if it was)."""
    if first.kit_model_pod_m is None:
        return closed
    notes = (f"{closed.notes[0]}; {kit_model_note(first.kit_model_pod_m)}", *closed.notes[1:])
    return replace(closed, notes=notes)


def _structure_note(state: ClosureState, built: Optional[BuiltMass], passes: int, pod_flight: bool = False) -> str:
    budget = budget_note(kit_model=_on_foam(state.sizing), pod_flight=pod_flight)
    if built is None or state.pod_cap_m is None:
        return f"structure: {MODEL_ESTIMATE} (no kit: {state.refusal}); {passes} closure pass(es); {budget}"
    return (f"structure: kit built at the default wing station; pod {built.pod_anchor_m * MM_PER_M:.1f} mm sized/COTS "
            f"-> {built.pod.width_m * MM_PER_M:.1f} mm built (cap {MAX_POD_GROWTH:g}x max(COTS-fit, anchor) = "
            f"{state.pod_cap_m * MM_PER_M:.1f} mm); {passes} closure pass(es); {budget}")


def _kit_fields(built: BuiltMass) -> dict[str, object]:
    """The joint and the tube of a flat pod's kit, for a design that the closure settles on the kit built from it."""
    if built.wing_joint is None or built.tail_boom_tube_m is None:
        return {}
    od, bore = built.tail_boom_tube_m
    return {"wing_joint": joint_record_of(built.wing_joint), "tail_boom_od_m": od, "tail_boom_id_m": bore}


def _no_flat_kit_note(state: ClosureState, built: Optional[BuiltMass]) -> tuple[str, ...]:
    """The run's warning for a flat design whose kit is not ready to build, or that has none."""
    if sized_pod(state.sizing).is_round or state.refusal is None:
        return ()
    return (f"{NO_FLAT_KIT if built is None else FLAT_KIT_NOT_READY}: {state.refusal}",)


def _result(state: ClosureState, built: Optional[BuiltMass], passes: int, extra: tuple[str, ...] = (),
            source: str = KIT_SOURCE) -> ClosedDesign:
    """The closed design of `state` with `built` (None: the model estimate)."""
    reported = None if built is None else _with_model_keys(built, state.sizing)
    update: dict[str, object] = {"structure_source": MODEL_ESTIMATE if reported is None else source,
                                 "built_mass_passes": passes}
    if reported is not None:
        update |= {**built_pod_fields(reported.pod), "kit_pod_anchor_m": reported.pod_anchor_m, **_kit_fields(reported)}
    kit_note = () if built is None or built.kit_note is None else (built.kit_note,)
    notes = (_structure_note(state, reported, passes), margin_note(state.sizing.mtow_kg), *extra,
             *_no_flat_kit_note(state, reported), *kit_note)
    cap = None if reported is None else state.pod_cap_m
    return ClosedDesign(state.sizing.model_copy(update=update), state.bom, reported, passes, notes, cap)


def as_built_kg(state: ClosureState) -> float:
    """The state's sized MTOW with the items of the kit built from it in place of the ones it was sized with."""
    if state.next_built is None:
        raise ValueError("as-built mass: the state built no kit")
    breakdown = state.sizing.empty_mass_breakdown
    return state.sizing.mtow_kg + math.fsum(mass - breakdown.get(key, 0.0)
                                            for key, mass in state.next_built.items.items())


def _gap(state: ClosureState) -> float:
    return as_built_kg(state) / state.sizing.mtow_kg - 1.0


def _cycle_kind(states: Sequence[ClosureState]) -> str:
    return "kit/no-kit" if len({s.next_built is not None for s in states}) > 1 else "kit-only"


def resolve_cycle(states: Sequence[ClosureState], passes: Optional[int] = None) -> ClosedDesign:
    """A closure cycle (spec 8, ruling K-57): the kit if any state's kit builds at its own sized MTOW (`kit_eligible`:
    the cap compares the sized MTOW; the as-built mass is not checked against it), else no kit (the state sized
    without one). Of several building states, a ready kit before one that is cut but not ready (a flat pod's, booked
    with its `refusal`), then the one whose sized MTOW is closest to its as-built mass, then the heavier; its sizing
    is reported as is (CYCLE_RESOLVED_KIT_SOURCE). In the loop every kit state is eligible, so
    the no-kit branch is reached only by a period with no kit at all (callers' synthetic states). A note records
    which, with the states."""
    count = len(states) if passes is None else passes
    kind = _cycle_kind(states)
    building = [s for s in states if kit_eligible(s.sizing) and s.next_built is not None]
    if building:
        state = min(building, key=lambda s: (s.refusal is not None, abs(_gap(s)), -s.sizing.mtow_kg))
        kit = "its kit builds" if state.refusal is None else f"its kit is cut but not ready ({state.refusal})"
        note = (f"{kind} cycle resolved to the kit: {kit} at the sized {state.sizing.mtow_kg:.3f} kg, "
                f"as built {as_built_kg(state):.3f} kg ({_gap(state):+.1%}) ({describe_states(states)})")
        return _result(state, state.next_built, count, (note,), CYCLE_RESOLVED_KIT_SOURCE)
    model = next((s for s in states if s.sized_on is None), None)
    if model is None:
        raise SizingDivergenceError(f"{kind} cycle with no state sized without a kit: {describe_states(states)}")
    note = (f"{kind} cycle resolved to no kit: no state's kit builds at its own sized MTOW within the cap "
            f"({describe_states(states)})")
    return _result(model, None, count, (note,))


def _repeats(earlier: ClosureState, current: ClosureState) -> bool:
    moved = abs(current.sizing.mtow_kg - earlier.sizing.mtow_kg) / current.sizing.mtow_kg
    return moved < BUILT_LOOP_TOL and (earlier.key == current.key or _is_same_flat_kit(earlier, current))


def _is_same_flat_kit(a: ClosureState, b: ClosureState) -> bool:
    """The same pack and tail boom's tube, and a pod and a wing joint the same to the kit pod search's resolution: they
    follow the weight, so they never repeat to the last digit."""
    (_, pack_a, sides_a), (_, pack_b, sides_b) = a.key, b.key
    if a.next_built is None or b.next_built is None or a.next_built.pod.is_round or b.next_built.pod.is_round:
        return False
    same_tube = a.next_built.tail_boom_tube_m == b.next_built.tail_boom_tube_m
    return (pack_a == pack_b and same_tube and len(sides_a or ()) == len(sides_b or ())
            and all(abs(x - y) <= POD_DIAMETER_TOLERANCE_M for x, y in zip(sides_a or (), sides_b or ())))


def _cycle(states: Sequence[ClosureState]) -> Optional[Sequence[ClosureState]]:
    """One period of a cycle ending at the last state (an earlier, non-adjacent state with the same key and MTOW:
    kit/no-kit, or kit-only from a pack or pod alternation, review M5), or None."""
    start = next((i for i, s in enumerate(states[:-2]) if _repeats(s, states[-1])), None)
    return None if start is None else states[start:-1]


def _outcome(states: Sequence[ClosureState], passes: int) -> Optional[ClosedDesign]:
    """The closed design once the loop has settled or cycled, else None; `passes`: every pass the closure took (a pin
    starts `states` afresh)."""
    current = states[-1]
    if current.sized_on is None and current.next_built is None:  # no kit, sized without one: a re-size repeats it
        return _result(current, None, passes)
    if len(states) > 1 and _repeats(states[-2], current):  # settled: the previous pass repeats
        return _result(current, current.sized_on, passes)
    cycle = _cycle(states)
    return None if cycle is None else resolve_cycle(cycle, passes)


def _with_overwrap_growth(closed: ClosedDesign, inputs: _Inputs) -> ClosedDesign:
    """`closed` with the pod growth the overwrap drove in its kit pod search, measured once on the closed design (Task
    6f2, review M-5; reporting only: None, and the record unchanged, when it drove none or there is no kit)."""
    if closed.built is None:
        return closed
    growth = overwrap_pod_growth(closed.sizing, closed.bom, inputs.req, inputs.settings, closed.built)
    if growth is None:
        return closed
    return replace(closed, sizing=closed.sizing.model_copy(update={"overwrap_pod_growth": growth}))


def _pod_built(sizing: SizingOutput, pod: PodShape) -> BuiltMass:
    """A no-kit design's needed pod as a built mass: the model's pod shell at that size (the one item a no-kit
    design's built mass carries) and the pod, which sets the fuselage drag."""
    return BuiltMass({"fuselage": pod_shell_kg(sizing.mtow_kg, pod, kit_built=False)}, pod, pod.width_m)


def _fly_needed_pod(inputs: _Inputs, closed: ClosedDesign, refusal: Optional[str]) -> ClosedDesign:
    """Spec decision 4, final review I1, for a design without a kit: when the pod it needs (the larger of the pod an
    internal payload needs and the pod the other parts need) is larger than the sized pod, sizing flies and weighs
    that pod, as the kit closure does for a kit's pod. Re-sizes on it (drag and shell mass) until the pod and the MTOW
    repeat, each re-size checked (M1), within POD_FLIGHT_PASSES of its own (stated in the budget note); the design
    stays the model estimate (no kit, no built ledger). Unchanged when the sized pod houses everything.

    The pack is chosen on the pod's drag, so a smaller pod can bring back a pack that needs the larger one (g2 V-tail:
    16S17P needs 260 mm on the 278 mm pod, 12S13P needs 280 mm on the 260 mm pod). Each pass flies the pod the design
    needs; once a smaller pod was flown and the need grew back (a cycle), the larger pod is held so
    the cycle settles on it (the Task 12b ruling), and a note says so."""
    sizing, bom = closed.sizing, closed.bom
    pod = flown_pod_needed_m(sizing, bom)
    if pod is None:
        return closed
    passes, shrank, cycled = closed.passes, False, False
    for _ in range(POD_FLIGHT_PASSES):
        built = _pod_built(sizing, pod)
        new_sizing, new_bom = _sized(inputs, built)
        passes += 1
        needed = needed_pod_m(new_sizing, new_bom)
        cycled = cycled or (shrank and exceeds(needed, pod))
        target = pod.grown_to(needed) if cycled else needed
        moved = abs(new_sizing.mtow_kg - sizing.mtow_kg) / new_sizing.mtow_kg
        pod_moved = exceeds(target, pod) or exceeds(pod, target)
        sizing, bom = new_sizing, new_bom
        if moved < BUILT_LOOP_TOL and not pod_moved:
            return _pod_closed(closed, sizing, bom, built, passes, refusal, _larger_pod_notes(pod, needed))
        shrank = shrank or exceeds(pod, target)
        pod = target
    raise SizingDivergenceError(f"the needed-pod closure did not settle in {POD_FLIGHT_PASSES} pod-flight passes "
                                f"(MTOW within {BUILT_LOOP_TOL:g} and the same pod): last {sizing.mtow_kg:.3f} kg, pod "
                                f"{pod_size_text(pod, ' x ', 1)}")


def _larger_pod_notes(flown: PodShape, needed: PodShape) -> tuple[str, ...]:
    """The note when the settled design's parts need a smaller pod than the one flown (none when they need it)."""
    if not exceeds(flown, needed):
        return ()
    return (f"payload pod: sizing flies the larger pod, {pod_size_text(flown, ' x ')}, "
            f"where the settled design needs {pod_size_text(needed, ' x ')} (the pack is "
            "chosen on the pod's drag, and on the smaller pod it took a pack that needs the larger one: a cycle, "
            "settled on the larger pod)",)


def _pod_closed(closed: ClosedDesign, sizing: SizingOutput, bom: SelectedBOM, built: BuiltMass, passes: int,
                refusal: Optional[str], extra: tuple[str, ...] = ()) -> ClosedDesign:
    """The model-estimate design sized on the pod-only `built` mass (no kit, no built ledger)."""
    state = ClosureState(sizing, bom, built, None, None, refusal)
    update = {"structure_source": MODEL_ESTIMATE, "built_mass_passes": passes, "kit_pod_anchor_m": None}
    notes = (_structure_note(state, None, passes, pod_flight=True), margin_note(sizing.mtow_kg),
             *closed.notes[REPORT_NOTE_COUNT:], *extra)
    return ClosedDesign(sizing.model_copy(update=update), bom, None, passes, notes)


def _past_group_1(inputs: _Inputs, state: ClosureState, number: int) -> Optional[str]:
    """Why a flat design must close on the round pod after all: it grew past what the flat pod's kit was checked for
    (`pod_pass.round_pod_reason` on the pass's own weight). Once round, a closure stays round."""
    if inputs.round_only or sized_pod(state.sizing).is_round:
        return None
    reason = round_pod_reason(inputs.req, state.sizing.mtow_kg)
    return None if reason is None else (f"round pod: with a flat one the closure reached {state.sizing.mtow_kg:.3f} "
                                        f"kg in pass {number}, past Group 1 ({reason})")


def _pack_pin(cycle: Sequence[ClosureState]) -> Optional[tuple[ClosureState, tuple[str, int, int], str]]:
    """A kit-only cycle whose states differ in their pack alone (same series, kits that build or not alike): the state
    with the pack that holds the most energy (then the heavier), its pin and the note. As the pack loop inside one
    sizing (`pack_loop._cycle_choice`): that pack holds the energy at every mass of the cycle."""
    packs = {s.bom.battery.name: s.bom.battery for s in cycle if s.bom.battery is not None}
    is_pack_only = (len(packs) > 1 and all(s.next_built is not None for s in cycle)
                    and len({p.series for p in packs.values()}) == 1 and len({s.refusal is None for s in cycle}) == 1)
    if not is_pack_only:
        return None
    heavy = max(cycle, key=lambda s: (s.bom.battery.capacity_wh, s.bom.battery.mass_kg, s.bom.battery.name))
    pack = heavy.bom.battery
    names = " / ".join(sorted(packs))
    note = (f"battery packs took turns between closure passes ({names}); pinned the pack that holds the most energy, "
            f"{pack.name} ({pack.capacity_wh:.0f} Wh, {pack.mass_kg:.3f} kg), which holds it at every mass of the "
            "cycle, and sized on it")
    return heavy, (pack.cell_name, pack.series, pack.parallel), note


def _close(inputs: _Inputs) -> ClosedDesign:
    """The closure loop (module docstring). A cycle of packs alone is re-sized on the heavier pack (`_pack_pin`), with a
    budget of its own; when that does not settle, the cycle seen before the pin is resolved as any other."""
    states: list[ClosureState] = []
    sized_on: Optional[BuiltMass] = None
    anchor_m: Optional[float] = None
    pin: Optional[tuple[str, int, int]] = None
    before_pin: Optional[tuple[Sequence[ClosureState], str]] = None
    passes, budget = 0, MAX_BUILT_PASSES
    while passes < budget:
        state = _pass(inputs, sized_on, anchor_m)
        passes += 1
        turned = _past_group_1(inputs, state, len(states) + 1)
        if turned is not None:
            logger.warning("%s", turned)
            closed = _close(replace(inputs, round_only=True))
            return replace(closed, notes=(*closed.notes, turned))
        states.append(state)
        cycle = _cycle(states)
        pinned = None if cycle is None or pin is not None else _pack_pin(cycle)
        if pinned is not None:
            heavy, pin, note = pinned
            logger.warning("%s", note)
            before_pin, states, budget = (cycle, note), [], passes + MAX_BUILT_PASSES
            sized_on, anchor_m = replace(heavy.next_built, pack_pin=pin), heavy.anchor_m
            continue
        if cycle is not None and before_pin is not None:  # the pinned pack cycles too: the first cycle stands
            return _unpinned(inputs, before_pin, passes)
        outcome = _outcome(states, passes)
        if outcome is not None:
            outcome = replace(outcome, notes=(*outcome.notes, *(() if before_pin is None else (before_pin[1],))))
            outcome = _with_kit_model_note(_with_overwrap_growth(outcome, inputs), states[0])
            # An EPP design whose first pass was re-sized on the kit-structure model (a kit sizing that the kit then
            # refused) is left as it is: its sizing carries the kit model's structure, which a pod-only built mass
            # would replace. No reference design is both EPP, kit-refused and carrying a pod-growing payload.
            no_kit_on_model = outcome.built is None and states[0].kit_model_pod_m is None
            return _fly_needed_pod(inputs, outcome, state.refusal) if no_kit_on_model else outcome
        sized_on, anchor_m = state.next_built, state.anchor_m
        if pin is not None and sized_on is not None:
            sized_on = replace(sized_on, pack_pin=pin)
    if before_pin is not None:
        return _unpinned(inputs, before_pin, passes)
    raise SizingDivergenceError(f"the kit/mass closure did not settle in {MAX_BUILT_PASSES} passes (MTOW within "
                                f"{BUILT_LOOP_TOL:g} and the same kit, pack and pod): {describe_states(states)}")


def _unpinned(inputs: _Inputs, before_pin: tuple[Sequence[ClosureState], str], passes: int) -> ClosedDesign:
    """The cycle seen before the pack was pinned, resolved as any other, with why the pin did not settle it."""
    cycle, note = before_pin
    resolved = resolve_cycle(cycle, passes)
    said = f"{note}; that did not settle either, so the cycle before it stands"
    return _with_kit_model_note(_with_overwrap_growth(replace(resolved, notes=(*resolved.notes, said)), inputs),
                                cycle[0])


@functools.lru_cache(maxsize=CLOSURE_CACHE_SIZE)
def _closed(inputs: _Keyed[_Inputs], code_catalog_version: int) -> ClosedDesign:
    """`_close`, cached on the inputs' JSON (with the DB file's catalogue version) and the code's (spec 6). The kits
    the closure kept are let go when it ends (`closure_kit.forget_kits`)."""
    try:
        return _close(inputs.value)
    finally:
        forget_kits()


def _file_catalog_version(db_path: Path) -> Optional[int]:
    """The catalogue version stored in the DB file (None when there is no file yet)."""
    return catalog_version(db_path) if db_path.is_file() else None


def _cache_key(inputs: _Inputs) -> str:
    return json.dumps({"req": inputs.req.model_dump(mode="json"), "overrides": sorted(inputs.overrides.items()),
                       "assumptions": inputs.assumptions.model_dump(mode="json"),
                       "settings": inputs.settings.model_dump(mode="json"), "db_path": str(inputs.db_path),
                       "catalog_version": _file_catalog_version(inputs.db_path)}, sort_keys=True)


def _fresh(model: ModelT) -> ModelT:
    """An independent copy through JSON (`deepcopy` cannot copy the mapping proxies some nested models hold)."""
    return type(model).model_validate_json(model.model_dump_json(exclude=set(type(model).model_computed_fields)))


def _copy(closed: ClosedDesign) -> ClosedDesign:
    """A copy of a cached result whose models a caller may change without reaching the cache (review M4)."""
    return replace(closed, sizing=_fresh(closed.sizing), bom=_fresh(closed.bom))


class _SizeAsBuilt:
    """`size_as_built`: callable, with the cache's `cache_info` / `cache_clear`."""

    def __call__(self, req: OperationalRequirements, overrides: Optional[Mapping[str, float]],
                 assumptions: DesignAssumptions, settings: FabricationSettings, db_path: Path) -> ClosedDesign:
        """Size `req` closed on its as-built kit mass and pod (module docstring). Cached; deterministic."""
        ensure_catalog(db_path)  # a pre-current catalogue is rebuilt before the cache key reads its version
        inputs = _Inputs(req, dict(overrides or {}), assumptions, settings, db_path)
        return _copy(_closed(_Keyed(_cache_key(inputs), inputs), CATALOG_VERSION))

    @staticmethod
    def cache_info() -> "functools._CacheInfo":
        return _closed.cache_info()

    @staticmethod
    def cache_clear() -> None:
        _closed.cache_clear()


size_as_built: Final[_SizeAsBuilt] = _SizeAsBuilt()


# ------------------------------------------------------------------------------------ CAD re-run ---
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
    return ClosedDesign(sizing.model_copy(update=update), bom, reported, passes, (*host.notes, note), host.pod_cap_m)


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
    return ClosedDesign(sizing.model_copy(update=update), bom, None, passes, (*host.notes, note))


def size_from_cad(req: OperationalRequirements, overrides: Optional[Mapping[str, float]],
                  assumptions: DesignAssumptions, settings: FabricationSettings, db_path: Path,
                  cad_ledger: Mapping[str, float], pod: PodShape) -> ClosedDesign:
    """`req` sized on the CAD ledger and pod (module docstring): the host closure (cached) gives the pod anchor, frozen
    from its first pass. ValueError when the host built no kit (there is no kit ledger to replace). A re-sized design
    past the Group 2 kit cap is reported in its own group without a kit (K-71, `_cap_result`)."""
    host = size_as_built(req, overrides, assumptions, settings, db_path)
    if host.built is None:
        raise ValueError(f"CAD re-run: the host closure built no kit ({host.notes[0]})")
    routed_for = host.sizing.propulsion_match.set_key if host.sizing.propulsion_match is not None else None
    # the host's propulsion set, wing joint and tail boom's tube, which the CAD's kit was built with
    cad = replace(host.built, items=cad_ledger, pod=pod, wiring_set=routed_for)
    sizing = size_aircraft(req, dict(overrides or {}), assumptions, _without(cad, CAD_UNCOMPARED_KEYS))
    if not sized_pod(sizing).is_round and round_pod_reason(req, sizing.mtow_kg) is not None:  # as `_past_group_1`
        turned = (f"round pod: with a flat one the CAD re-run reached {sizing.mtow_kg:.3f} kg, past Group 1 "
                  f"({round_pod_reason(req, sizing.mtow_kg)})")
        logger.warning("%s", turned)
        closed = _close(_Inputs(req, dict(overrides or {}), assumptions, settings, db_path, round_only=True))
        return replace(closed, notes=(*closed.notes, turned))
    bom = select_bom(db_path, component_needs(sizing, req), assumptions)
    if not kit_eligible(sizing):
        return _cap_result(host, sizing, bom)
    return _cad_result(host, sizing, bom, cad)

__all__ = ["AS_BUILT_LEDGER_SOURCE", "BUILT_LOOP_TOL", "CAD_CAP_FLAG", "CAD_FAILED_FLAG", "CAD_KEPT_FLAG",
           "CAD_POD_RERUN_TOL_M", "CAD_RERUN_TOL", "CYCLE_RESOLVED_KIT_SOURCE", "CYCLE_SKIP_FLAG", "MAX_BUILT_PASSES",
           "POD_FLIGHT_PASSES", "MAX_CAD_RERUNS", "ClosedDesign",
           "ClosureState", "as_built_kg", "cad_moved", "cap_reason", "describe_states", "margin_note", "needs_rerun",
           "rerun_skipped", "resolve_cycle", "size_as_built", "size_from_cad"]
