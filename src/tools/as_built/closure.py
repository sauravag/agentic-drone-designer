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
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final, Generic, Mapping, Optional, Sequence, TypeVar

from pydantic import BaseModel

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.knobs import ALL_SERIES_COUNTS_KEY, BATTERY_CLASS_KG_KEY, MIN_POD_DIAMETER_KEY, ROOT_THICKNESS_SCALE_KEY
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.schemas.state import AS_BUILT_LEDGER_SOURCE, SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.payload_fit import exceeds, flown_pod_needed_m, needed_pod_m, pod_size_text
from src.tools.as_built.closed_design import (CAD_POD_RERUN_TOL_M, CAD_RERUN_TOL, CAD_UNCOMPARED_KEYS,  # noqa: F401
                                             ClosureState, StateKey, _kit_text, _pod_text, as_built_kg,
                                             describe_states,
                                             CYCLE_RESOLVED_KIT_SOURCE, GEAR_KEY, REPORT_NOTE_COUNT, ClosedDesign,
                                             _cad_result, _cap_result, cad_moved, cap_reason, needs_rerun,
                                             rerun_skipped)
from src.tools.as_built.ledger import kit_ledger
from src.tools.as_built.pack_pin import _pack_pin, _pinned_note, raised_pin  # noqa: F401
from src.tools.as_built.pass_memo import closure_scope, sized_once
from src.tools.as_built.quick_weight import record_weighing
from src.tools.parallel import pool_scope
from src.tools.as_built.root_step import is_root_cured, root_note, stepped_root
from src.tools.as_built.pod_growth import overwrap_pod_growth
from src.tools.database.matcher import select_bom
from src.tools.database.packs import PackPin
from src.tools.database.seed_data import CATALOG_VERSION, catalog_version, ensure_catalog
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.build_kit import KIT_GROUPS_REFUSAL, stiffened_spar_plan
from src.tools.fabrication.closure_kit import flat_closure_kit, forget_kits
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.kit_gate import (default_station_kit, default_station_layout,
                                            kit_eligible, settled_on)
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, POD_DIAMETER_TOLERANCE_M, kit_pod, pod_search_start_m
from src.tools.fabrication.spar_insert_plan import CapacityRecord, refusal_capacity
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.kit_structure import KitStructure
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.mass_model import pod_shell_kg
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pack_loop import SIZING_BUDGET
from src.tools.sizing.pod_record import built_pod_fields, joint_record_of, sized_pod
from src.tools.gear import cuts_nose_leg, kit_gear
from src.tools.propulsion.series_offer import class_text, offered_series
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
# Controller's call (plan Task 15): sizing -> BOM -> CAD re-runs at most once per CAD stage. Basis: one correction pass
# on the balanced station's kit (each re-run is another OpenVSP balance search), recorded at the re-baseline.
MAX_CAD_RERUNS: Final[int] = 1
# Later-queue A (ruling L-13): an EPP (foam) kit design's first pass sizes twice, plain and then on the kit-structure
# model (`_on_kit_model`); the closure budget counts this extra sizing for EPP designs (Tasks 12-13 review I1).
KIT_MODEL_RESIZES: Final[int] = 1
# K-60: the flag a CAD carries when the re-run would have lost the kit the first CAD built (the reason follows it)
CAD_KEPT_FLAG: Final[str] = "re-run lost the kit — first CAD kept"
# K-63: ... or when the re-run failed (a design error, or a file error saving or restoring the first CAD's files)
CAD_FAILED_FLAG: Final[str] = "re-run failed — first CAD kept"
# Final review I2 / K-71 (replaces K-62's keep-first): the re-size on the CAD ledger crossed the Group 2 line, so the
# re-sized design is reported in its own group with no kit; the flag says what is delivered (the reason follows it)
CAD_CAP_FLAG: Final[str] = ("re-sized on the CAD ledger past the Group 2 kit cap — the re-sized design is reported "
                            f"without a kit (structure: {AS_BUILT_LEDGER_SOURCE})")
CYCLE_SKIP_FLAG: Final[str] = ("CAD re-run skipped: the kit is cycle-resolved (no kit state matches its own as-built "
                               "mass, so a re-size would re-enter the cycle); its sized vs built gap is left to the "
                               "agreement gate")

T = TypeVar("T")
ModelT = TypeVar("ModelT", bound=BaseModel)


@dataclass(frozen=True)
class _Inputs:
    req: OperationalRequirements
    overrides: Mapping[str, float]
    assumptions: DesignAssumptions
    settings: FabricationSettings
    db_path: Path
    round_only: bool = False  # sized on the round pod: the flat design grew past Group 1 (`_close`)
    pack_pin: Optional[PackPin] = None  # the pack a cycle of packs pinned (`_pack_pin`), which every pass sizes on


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


KitVerdict = tuple[Optional[BuiltMass], Optional[str], Optional[CapacityRecord]]  # built, refusal, its capacity


def _kit_built(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float,
               settings: FabricationSettings,
               sized_on: Optional[BuiltMass] = None) -> tuple[Optional[BuiltMass], Optional[str]]:
    """(the built mass of the kit at the default station, None) or (None, why there is no kit)."""
    built, refusal, _ = _kit_verdict(sizing, bom, anchor_m, settings, sized_on)
    return built, refusal


def _kit_verdict(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float, settings: FabricationSettings,
                 sized_on: Optional[BuiltMass] = None) -> KitVerdict:
    """`_kit_built` with the capacity record of a wing spar refusal that left it with no kit (`refusal_capacity`)."""
    if not sized_pod(sizing).is_round:
        return _flat_kit_built(sizing, bom, anchor_m, settings, sized_on)
    found = kit_pod(sizing, bom, settings, anchor_m=anchor_m)
    try:
        kit = default_station_kit(sizing, bom, found.pod, settings)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return None, str(exc), refusal_capacity(exc)
    layout = default_station_layout(sizing, bom, found.pod, settings)
    ledger = kit_ledger(kit, sizing.empty_mass_breakdown["landing_gear"], sizing.estimated_wiring_kg, settings)
    return BuiltMass(ledger, layout.pod, anchor_m), None, None


def _flat_kit_built(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float, settings: FabricationSettings,
                    sized_on: Optional[BuiltMass]) -> KitVerdict:
    """`_kit_built` for a flat pod: with the wing's joint and the tail boom's tube, which the next sizing takes over. A
    kit that is cut but not ready to build is booked too, with the reason: its masses are nearer the truth than the
    model's, and at the mass that it settles on it may be ready. The height that its wing box needed over the
    contents' is kept from pass to pass (`sized_on`): it follows the joint and the avionics, not the battery, so sizing
    can choose the battery's box by it. A width that the kit added is not handed on: a wider pod is heavier, asks the kit
    for more, and the two would climb together."""
    found = flat_closure_kit(sizing, bom, settings, anchor_m, None if sized_on is None else sized_on.tube_hold,
                             None if sized_on is None else sized_on.kit_refusal,
                             None if sized_on is None else sized_on.kit_search_cap_m)
    if found.kit is None or found.tube is None:
        return None, found.refusal or "no kit was built", found.capacity
    refusal = "; ".join(why for why in (found.refusal, found.note) if why) or None  # no bay: not ready (NO_BAY_NOTE)
    gear_kg = sizing.empty_mass_breakdown["landing_gear"]  # sized on a kit: the main legs already (`_with_built`)
    if sized_on is None and cuts_nose_leg(found.pod):  # the kit cuts its nose leg and books it
        gear_kg = kit_gear(sizing.empty_mass_breakdown)["landing_gear"]
    ledger = kit_ledger(found.kit, gear_kg, sizing.estimated_wiring_kg, settings)
    has_grown = found.pod.height_m > sized_pod(sizing).height_m + POD_DIAMETER_TOLERANCE_M
    least_m = found.pod.height_m if has_grown else 0.0 if sized_on is None else sized_on.least_pod_height_m
    built = BuiltMass(ledger, found.pod, anchor_m, wing_joint=found.joint, least_pod_height_m=least_m,
                      tail_boom_tube_m=(found.tube.od_m, found.tube.id_m), tube_hold=found.hold,
                      is_held=found.is_held, kit_refusal=found.refusal, kit_search_cap_m=found.search_cap_m)
    return built, refusal, None


def _sized(inputs: _Inputs, sized_on: Optional[BuiltMass],
           kit: Optional[KitStructure] = None) -> tuple[SizingOutput, SelectedBOM]:
    """`req` sized (on `sized_on`, or on the kit-structure model `kit`) and its BOM; on neither, once per closure
    (`pass_memo`: the root step repeats the first pass's and its probes' sizings)."""
    def sized() -> tuple[SizingOutput, SelectedBOM]:
        sizing = size_aircraft(inputs.req, dict(inputs.overrides), inputs.assumptions, _sizing_input(sized_on), kit,
                               round_pod=inputs.round_only, pack_pin=inputs.pack_pin)
        return sizing, select_bom(inputs.db_path, component_needs(sizing, inputs.req), inputs.assumptions)
    if sized_on is not None or kit is not None:
        return sized()
    return sized_once(f"{_cache_key(inputs)}|{inputs.round_only}|{inputs.pack_pin!r}", sized, _fresh)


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
    built, refusal, capacity = _kit_verdict(sizing, bom, anchor, inputs.settings, sized_on)
    record_weighing(sizing, built, sized_on is None)  # measured only (Task 13n step 5)
    cap = pod_search_start_m(sizing, bom, anchor) * MAX_POD_GROWTH
    return ClosureState(sizing, bom, sized_on, built, anchor, refusal, cap, kit_pod_m, capacity)


def margin_note(mtow_kg: float) -> str:
    """The margins of `mtow_kg` to the Group 2 line (the kit cap) and to the 30 kg line (the report states them)."""
    return (f"margins: {GROUP2_UPPER_KG - mtow_kg:+.3f} kg to the Group 2 line ({GROUP2_UPPER_KG:g} kg, the kit "
            f"cap); {KIT_EXTENSION_LINE_KG - mtow_kg:+.3f} kg to the {KIT_EXTENSION_LINE_KG:g} kg line (kits above "
            "the Group 2 line not enabled)")


def budget_note(kit_model: bool = False, pod_flight: bool = False, flat: bool = False) -> str:
    """The whole sizing budget (spec 5.1, final review M4): each closure pass, the kit-model re-size of an EPP design's
    first pass (`kit_model`, Tasks 12-13 review I1), the passes that fly a no-kit design's needed pod (`pod_flight`,
    final review M1) and the CAD re-size are one sizing, whose own budget the pack loop states (SIZING_BUDGET). A flat
    design's closure gets MAX_BUILT_PASSES more after a pin and after a held tube's failed check afresh (`_close`,
    review I3 of Task 13e); a round design's text stays as it was until the re-baseline."""
    resizes = KIT_MODEL_RESIZES if kit_model else 0
    pod_passes = POD_FLIGHT_PASSES if pod_flight else 0
    extra = 2 * MAX_BUILT_PASSES if flat else 0
    sizings = MAX_BUILT_PASSES + extra + resizes + pod_passes + MAX_CAD_RERUNS
    kit_term = f" + {resizes} kit-model re-size" if resizes else ""
    pod_term = f" + {pod_passes} pod-flight passes" if pod_passes else ""
    flat_term = (f" + {MAX_BUILT_PASSES} after a pin + {MAX_BUILT_PASSES} after a held tube's check afresh"
                 if flat else "")
    return (f"closure budget ({MAX_BUILT_PASSES} closure passes{flat_term}{kit_term}{pod_term} + {MAX_CAD_RERUNS} CAD "
            "re-size) x "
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


# The two refusals that state the length they need (`kit_pod._cured`, Task 13p): the nose's lap and the contents' row.
LENGTH_REASONS: Final[str] = (
    "the nose's cheeks must lap the crutch 40 mm past the camera to the first former, which stands with the wing, or "
    "the contents must stand end to end")


def _structure_note(state: ClosureState, built: Optional[BuiltMass], passes: int, pod_flight: bool = False) -> str:
    budget = budget_note(kit_model=_on_foam(state.sizing), pod_flight=pod_flight,
                         flat=not sized_pod(state.sizing).is_round)
    if built is None or state.pod_cap_m is None:
        return f"structure: {MODEL_ESTIMATE} (no kit: {state.refusal}); {passes} closure pass(es); {budget}"
    kit, made = ("kit built", "built") if state.refusal is None else ("kit cut but not ready", "cut")
    sized_m = sized_pod(state.sizing).length_m
    longer = (f"; pod lengthened {sized_m * MM_PER_M:.0f} -> {built.pod.length_m * MM_PER_M:.0f} mm by the kit's "
              f"checks: {LENGTH_REASONS}" if built.pod.length_m > sized_m + POD_DIAMETER_TOLERANCE_M else "")
    return (f"structure: {kit} at the default wing station; pod {built.pod_anchor_m * MM_PER_M:.1f} mm sized/COTS "
            f"-> {built.pod.width_m * MM_PER_M:.1f} mm {made} (cap {MAX_POD_GROWTH:g}x max(COTS-fit, anchor) = "
            f"{state.pod_cap_m * MM_PER_M:.1f} mm){longer}; {passes} closure pass(es); {budget}")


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
    notes = (_structure_note(state, reported, passes), margin_note(state.sizing.mtow_kg), *extra,
             *_no_flat_kit_note(state, reported))
    cap = None if reported is None else state.pod_cap_m
    return ClosedDesign(state.sizing.model_copy(update=update), state.bom, reported, passes, notes, cap,
                        refusal=state.refusal)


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


def _outcome(states: Sequence[ClosureState],
             passes: int) -> Optional[tuple[ClosedDesign, Optional[Sequence[ClosureState]]]]:
    """The closed design once the loop has settled or cycled, with the cycle it was resolved from (None when it
    settled), else None; `passes`: every pass the closure took (a pin starts `states` afresh)."""
    current = states[-1]
    if current.sized_on is None and current.next_built is None:  # no kit, sized without one: a re-size repeats it
        return _result(current, None, passes), None
    if len(states) > 1 and _repeats(states[-2], current) and states[-2].refusal == current.refusal:
        # settled: the previous pass repeats, its verdict and reasons too (review I1): its kit, with that verdict
        return _result(current, current.sized_on, passes), None
    cycle = _cycle(states)
    return None if cycle is None else (resolve_cycle(cycle, passes), cycle)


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
    return ClosedDesign(sizing.model_copy(update=update), bom, None, passes, notes, refusal=refusal)


def _past_group_1(inputs: _Inputs, state: ClosureState, number: int) -> Optional[str]:
    """Why a flat design must close on the round pod after all: it grew past what the flat pod's kit was checked for
    (`pod_pass.round_pod_reason` on the pass's own weight). Once round, a closure stays round."""
    if inputs.round_only or sized_pod(state.sizing).is_round:
        return None
    reason = round_pod_reason(inputs.req, state.sizing.mtow_kg)
    return None if reason is None else (f"round pod: with a flat one the closure reached {state.sizing.mtow_kg:.3f} "
                                        f"kg in pass {number}, past Group 1 ({reason})")


def _held_class(inputs: _Inputs, first_kg: float, state: ClosureState, number: int) -> Optional[tuple[_Inputs, str]]:
    """The battery rule's weight class is the closure's own weight (`series_offer`): once a flat pass weighs into
    another class than the closure's first pass, the closure starts again with that class held (`BATTERY_CLASS_KG_KEY`),
    as a design past Group 1 stays round. None while it has not, or for a round pod, a class already held or every
    count switched on."""
    over = inputs.overrides
    if (sized_pod(state.sizing).is_round or state.sizing.propulsion_type == "series_hybrid"
            or over.get(ALL_SERIES_COUNTS_KEY, 0.0) > 0.0
            or over.get(BATTERY_CLASS_KG_KEY, 0.0) > 0.0):
        return None
    was, now = offered_series(first_kg), offered_series(state.sizing.mtow_kg)
    if now == was:
        return None
    note = (f"battery: the closure reached {state.sizing.mtow_kg:.3f} kg in pass {number}, out of the {class_text(was)} "
            f"class of its first pass; the {class_text(now)} class is held from there on (series counts by take-off "
            "weight, the user's rule of 2026-12-25)")
    # a pin's series may lie outside the new class (review I4): the new class's closure picks afresh
    return replace(inputs, overrides={**over, BATTERY_CLASS_KG_KEY: state.sizing.mtow_kg}, pack_pin=None), note


def _restarted(inputs: _Inputs, first_kg: float, state: ClosureState, number: int) -> Optional[ClosedDesign]:
    """The closure started again under a rule the pass brought in: past Group 1 on the round pod, or with the battery
    class of its new weight held; None when the pass brought in neither."""
    turned = _past_group_1(inputs, state, number)
    if turned is not None:
        logger.warning("%s", turned)
        closed = _close(replace(inputs, round_only=True))
        return replace(closed, notes=(*closed.notes, turned))
    held = _held_class(inputs, first_kg, state, number)
    if held is None:
        return None
    logger.warning("%s", held[1])
    closed = _close(held[0])
    added = {BATTERY_CLASS_KG_KEY: held[0].overrides[BATTERY_CLASS_KG_KEY], **closed.rule_overrides}
    return replace(closed, notes=(*closed.notes, held[1]), rule_overrides=added)


def _closed_on(inputs: _Inputs, found: tuple[ClosedDesign, Optional[Sequence[ClosureState]]],
               states: Sequence[ClosureState], pin_note: Optional[str]) -> ClosedDesign:
    """The closed design with its pin and notes, the overwrap's growth, and a no-kit design flying its needed pod."""
    outcome, cycle = found
    pin = inputs.pack_pin
    pinned = () if pin is None or cycle is None else (_pinned_note(pin, cycle),)
    outcome = replace(outcome, notes=(*outcome.notes, *(() if pin_note is None else (pin_note,)), *pinned),
                      pack_pin=pin)
    outcome = _with_kit_model_note(_with_overwrap_growth(outcome, inputs), states[0])
    # An EPP design whose first pass was re-sized on the kit-structure model (a kit sizing that the kit then refused)
    # is left as it is: its sizing carries the kit model's structure, which a pod-only built mass would replace. No
    # reference design is both EPP, kit-refused and carrying a pod-growing payload.
    no_kit_on_model = outcome.built is None and states[0].kit_model_pod_m is None
    return _fly_needed_pod(inputs, outcome, states[-1].refusal) if no_kit_on_model else outcome


def _spar_refusal(inputs: _Inputs) -> Optional[CapacityRecord]:
    """The capacity record of the wing spar's refusal at the inputs' root (`refusal_capacity`; None when the spar
    plan passes or its refusal is not a capacity one), from the spar plan alone (`stiffened_spar_plan` at the default
    station on the pod the first pass sizes on: sizing's own, at its joint's width, `_at_joint_width`), without the pod
    search and the kit: what the root step probes each root with."""
    sizing, bom = _sized(inputs, None)
    sizing, bom = _at_joint_width(inputs, sizing, bom) or (sizing, bom)
    try:
        layout = default_station_layout(sizing, bom, sized_pod(sizing), inputs.settings)
        stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), inputs.settings)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return refusal_capacity(exc)
    return None


def _root_stepped(inputs: _Inputs, state: ClosureState) -> Optional[tuple[_Inputs, ClosureState, str]]:
    """A flat design's first pass that cut no kit, refused for a cause a thicker root cures (its typed record,
    `ClosureState.capacity`; Task 13p: not the spar probe at the start root, which stepped g1 for 51 s while its kit was
    refused by the nose), passed again at the first root thickness where that is gone (the probe skips roots the spar
    plan still refuses): the inputs with that root, its pass and the note; None otherwise."""
    if sized_pod(state.sizing).is_round or state.next_built is not None or not is_root_cured(state.capacity):
        return None
    was = state.sizing.root_thickness_scale

    def at(root: float) -> _Inputs:
        return replace(inputs, overrides={**inputs.overrides, ROOT_THICKNESS_SCALE_KEY: root})
    found = stepped_root(was, lambda root: _pass(at(root), None, None), lambda s: s.capacity,
                         probe=lambda root: _spar_refusal(at(root)))
    if found is None:
        return None
    root, first = found
    return at(root), first, root_note(was, root, state.refusal or "")


def _with_root(closed: ClosedDesign, stepped: Optional[tuple[_Inputs, ClosureState, str]]) -> ClosedDesign:
    """`closed` with the root its closure stepped to, in its rule settings and its notes."""
    if stepped is None:
        return closed
    root = stepped[0].overrides[ROOT_THICKNESS_SCALE_KEY]
    return replace(closed, notes=(*closed.notes, stepped[2]),
                   rule_overrides={ROOT_THICKNESS_SCALE_KEY: root, **closed.rule_overrides})


def _unheld(built: Optional[BuiltMass]) -> Optional[BuiltMass]:
    """`built` without the tube its closure held: the next pass chooses the tube afresh."""
    return None if built is None else replace(built, tube_hold=None)


def _same_kit(a: ClosureState, b: ClosureState) -> bool:
    """The same kit to the closure: kit or none alike, the same verdict and reasons, the same tube, a pod and joint the
    same to the pod search's resolution, and the same as-built mass within BUILT_LOOP_TOL."""
    if a.next_built is None or b.next_built is None:
        return a.next_built is b.next_built and a.refusal == b.refusal
    moved = abs(as_built_kg(a) - as_built_kg(b)) / as_built_kg(b)
    return a.refusal == b.refusal and moved < BUILT_LOOP_TOL and _is_same_flat_kit(a, b)


def _checked_afresh(state: ClosureState, settings: FabricationSettings) -> ClosureState:
    """`state` with its kit built again as without a held tube (the tube chosen afresh)."""
    built, refusal = _kit_built(state.sizing, state.bom, state.anchor_m or 0.0, settings, _unheld(state.sized_on))
    return replace(state, next_built=built, refusal=refusal)


def _close(inputs: _Inputs) -> ClosedDesign:
    """The closure loop (module docstring). A pass may bring in a rule that starts it again (`_restarted`). Packs that
    take turns are pinned whole (`_pack_pin`), with a budget of their own; a pinned run that still cycles is resolved as
    any cycle and says what still takes turns (`_pinned_note`)."""
    states: list[ClosureState] = []
    sized_on: Optional[BuiltMass] = None
    anchor_m: Optional[float] = None
    pin_note: Optional[str] = None
    first_kg: Optional[float] = None
    stepped: Optional[tuple[_Inputs, ClosureState, str]] = None
    is_holding = True  # the tube chosen once is kept (`closure_kit.TubeHold`) until a check afresh disagrees
    passes, budget = 0, MAX_BUILT_PASSES
    while passes < budget:
        state = _pass(inputs, sized_on if is_holding else _unheld(sized_on), anchor_m)
        passes += 1
        stepped = _root_stepped(inputs, state) if passes == 1 else stepped
        if passes == 1 and stepped is not None:
            logger.warning("%s", stepped[2])
            inputs, state = stepped[0], stepped[1]
        first_kg = state.sizing.mtow_kg if first_kg is None else first_kg
        restarted = _restarted(inputs, first_kg, state, passes)
        if restarted is not None:
            return _with_root(restarted, stepped)
        states.append(state)
        raised = raised_pin(inputs.pack_pin, state)
        if raised is not None:  # the pack only gains strings (fix round 2)
            pin_note = f"{pin_note}; raised to {raised[1]}S{raised[2]}P where a pinned pass needed a string more"
            logger.warning("%s", pin_note)
            inputs = replace(inputs, pack_pin=raised)
        cycle = _cycle(states)
        pinned = None if cycle is None or inputs.pack_pin is not None else _pack_pin(cycle)
        if pinned is not None:
            heavy, pin, pin_note = pinned
            logger.warning("%s", pin_note)
            inputs, states, budget = replace(inputs, pack_pin=pin), [], passes + MAX_BUILT_PASSES
            sized_on, anchor_m = heavy.next_built, heavy.anchor_m
            continue
        found = _outcome(states, passes)
        # a state settled on a held tube is checked afresh (only the last pass's own kit: review M2); a cycle of held
        # kits chooses the tube on every pass from there
        held = ([] if found is None else [s for s in (found[1] or states[-1:])
                                          if s.next_built is not None and s.next_built.is_held])
        if found is not None and held:  # checked afresh: settled, on the same kit; else the tube is chosen each pass
            afresh = _checked_afresh(state, inputs.settings) if found[1] is None else None
            if afresh is not None and _same_kit(state, afresh):  # the ledger it was sized on is the one reported
                return _with_root(_closed_on(inputs, (_result(afresh, afresh.sized_on, passes), None), states,
                                             pin_note), stepped)
            logger.info("a held tube's state did not hold when checked afresh: the tube is chosen on every pass")
            is_holding, budget, states = False, passes + MAX_BUILT_PASSES, []
            sized_on, anchor_m = (state.next_built, state.anchor_m) if afresh is None else (afresh.next_built,
                                                                                          afresh.anchor_m)
            continue
        if found is not None:
            return _with_root(_closed_on(inputs, found, states, pin_note), stepped)
        sized_on, anchor_m = state.next_built, state.anchor_m
    on_pin = "" if inputs.pack_pin is None else f" on the pinned pack ({pin_note})"
    raise SizingDivergenceError(f"the kit/mass closure did not settle in {passes} passes{on_pin} (MTOW within "
                                f"{BUILT_LOOP_TOL:g} and the same kit, pack and pod): {describe_states(states)}")


@functools.lru_cache(maxsize=CLOSURE_CACHE_SIZE)
def _closed(inputs: _Keyed[_Inputs], code_catalog_version: int) -> ClosedDesign:
    """`_close`, cached on the inputs' JSON (with the DB file's catalogue version) and the code's (spec 6). The kits
    the closure kept are let go when it ends (`closure_kit.forget_kits`)."""
    try:
        with closure_scope(), pool_scope():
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
    # the rule's own settings that the host closed on (a held battery class, a stepped root)
    sizing = size_aircraft(req, {**dict(overrides or {}), **host.rule_overrides}, assumptions,
                           _without(cad, CAD_UNCOMPARED_KEYS), pack_pin=host.pack_pin)
    if not sized_pod(sizing).is_round and round_pod_reason(req, sizing.mtow_kg) is not None:  # as `_past_group_1`
        turned = (f"round pod: with a flat one the CAD re-run reached {sizing.mtow_kg:.3f} kg, past Group 1 "
                  f"({round_pod_reason(req, sizing.mtow_kg)})")
        logger.warning("%s", turned)
        closed = _close(_Inputs(req, {**dict(overrides or {}), **host.rule_overrides}, assumptions, settings, db_path,
                                round_only=True, pack_pin=host.pack_pin))  # what the host decided by rule (review M4)
        return replace(closed, notes=(*closed.notes, turned), rule_overrides={**host.rule_overrides,
                                                                              **closed.rule_overrides})
    bom = select_bom(db_path, component_needs(sizing, req), assumptions)
    if not kit_eligible(sizing):
        return _cap_result(host, sizing, bom)
    return _cad_result(host, sizing, bom, cad)

__all__ = ["AS_BUILT_LEDGER_SOURCE", "BUILT_LOOP_TOL", "CAD_CAP_FLAG", "CAD_FAILED_FLAG", "CAD_KEPT_FLAG",
           "CAD_POD_RERUN_TOL_M", "CAD_RERUN_TOL", "CYCLE_RESOLVED_KIT_SOURCE", "CYCLE_SKIP_FLAG", "MAX_BUILT_PASSES",
           "POD_FLIGHT_PASSES", "MAX_CAD_RERUNS", "ClosedDesign",
           "ClosureState", "as_built_kg", "cad_moved", "cap_reason", "describe_states", "margin_note", "needs_rerun",
           "rerun_skipped", "resolve_cycle", "size_as_built", "size_from_cad"]
