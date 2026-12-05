"""Host kit/mass closure at the default wing station (kit-fix spec 5.2, plan Task 14).

Every entry point (pipeline, agent nodes, evaluator and so the explorer) sizes through `size_as_built`, so each gets
the same MTOW. One pass, in a fixed order:
1. size (`size_aircraft`, on the previous pass's built mass) and select the BOM;
2. a design the kit does not cover (`kit_eligible`) stops there: structure "model estimate";
3. otherwise the pod (`kit_fuselage_diameter_m`, its growth cap anchored on the first pass's pod) and the kit at
   DEFAULT_WING_STATION (`default_station_kit`); its `kit_ledger` is the next built mass. A kit refusal means no kit,
   never an exception.
The loop stops when the state (kit yes/no, pack, pod) repeats and the MTOW moved less than BUILT_LOOP_TOL. A kit/no-kit
cycle resolves to the kit if any state in it builds within the cap at its own sized MTOW, else to no kit (spec 8); the
cycle may come from the cap or from a kit refusal at another mass (g1: on its lighter kit mass the smaller wing's
wing-box bolt fails its edge distance). A loop still unsettled after MAX_BUILT_PASSES raises `SizingDivergenceError`
naming the states.

K7: the landing gear and the wiring stay sizing's own (its gear model and wiring estimate at its own MTOW): they are
left out of the built mass fed back into sizing and taken from the final sizing for the reported ledger.
"""

import functools
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Generic, Mapping, Optional, Sequence, TypeVar

from src.schemas.assumptions import DesignAssumptions
from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.as_built.ledger import kit_ledger
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import CATALOG_VERSION
from src.tools.fabrication.kit import KitUnavailable
from src.tools.fabrication.kit_gate import (DIAMETER_KEY_DECIMALS, default_station_kit, default_station_layout,
                                            kit_eligible)
from src.tools.fabrication.kit_pod import MAX_POD_GROWTH, kit_fuselage_diameter_m
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.layouts import PusherBoomClearanceError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.topology import GROUP2_UPPER_KG

# Controller's call (spec 6): passes agree when |dMTOW| / MTOW is below this; 1e-3 of MTOW is 30x inside the 3 %
# MTOW_TOLERANCE the as-built agreement gate uses, so a settled loop never moves a design across that gate.
BUILT_LOOP_TOL: Final[float] = 1e-3
# Controller's call (spec 6): the cap on closure passes, the budget the matched loop's slowest reference needs (g3,
# 8 matched passes, ruling K-39). A kit design takes at least 2 (sized without its kit, then on it).
MAX_BUILT_PASSES: Final[int] = 8
CLOSURE_CACHE_SIZE: Final[int] = 256
MODEL_KEYS: Final[tuple[str, ...]] = ("landing_gear", "wiring")  # K7: sizing's own gear model and wiring estimate
# The user's "~30 kg" kit extension line (spec decision 2: the user's figure, not a sourced one). Not enabled (K-54:
# Task 11 skipped; the kit cap stays at the Group 2 line); reported as a margin only.
KIT_EXTENSION_LINE_KG: Final[float] = 30.0
MODEL_ESTIMATE: Final[str] = "model estimate"
KIT_SOURCE: Final[str] = "kit"
M_TO_MM: Final[float] = 1e3

StateKey = tuple[bool, Optional[str], Optional[float]]
T = TypeVar("T")


@dataclass(frozen=True)
class ClosedDesign:
    """The closed design: the sizing (on `built`, or the model estimate when `built` is None), its BOM, the passes it
    took and its notes (structure source and pod, margins to the lines, any cycle resolution)."""

    sizing: SizingOutput
    bom: SelectedBOM
    built: Optional[BuiltMass]
    passes: int
    notes: tuple[str, ...]


@dataclass(frozen=True)
class ClosureState:
    """One pass: `sizing` (sized on `sized_on`), its BOM, and the built mass of the kit built from it (`next_built`;
    None when the kit is refused or does not cover the design, `refusal` says why). `anchor_m` is the pod the growth
    cap is anchored on (frozen from the first pass)."""

    sizing: SizingOutput
    bom: SelectedBOM
    sized_on: Optional[BuiltMass]
    next_built: Optional[BuiltMass]
    anchor_m: Optional[float] = None
    refusal: Optional[str] = None

    @property
    def key(self) -> StateKey:
        """(kit yes/no, pack, pod rounded to DIAMETER_KEY_DECIMALS)."""
        pod = None if self.next_built is None else round(self.next_built.pod_diameter_m, DIAMETER_KEY_DECIMALS)
        return self.next_built is not None, self.sizing.battery_pack_name, pod


@dataclass(frozen=True)
class _Inputs:
    req: OperationalRequirements
    overrides: Mapping[str, float]
    assumptions: DesignAssumptions
    settings: FabricationSettings
    db_path: Path


@dataclass(frozen=True)
class _Keyed(Generic[T]):
    """A value hashed and compared by its JSON key only, so unhashable models can ride through `lru_cache`."""

    key: str
    value: T = field(compare=False, hash=False)


def _sizing_input(built: Optional[BuiltMass]) -> Optional[BuiltMass]:
    """The built mass sizing is given: without MODEL_KEYS, so the gear and wiring stay sizing's own (K7)."""
    if built is None:
        return None
    items = {key: mass for key, mass in built.items.items() if key not in MODEL_KEYS}
    return BuiltMass(items, built.pod_diameter_m, built.pod_length_m, built.pod_anchor_m)


def _with_model_keys(built: BuiltMass, sizing: SizingOutput) -> BuiltMass:
    """The reported ledger: the kit items, with the gear and wiring of `sizing` (K7)."""
    model = {"landing_gear": sizing.empty_mass_breakdown["landing_gear"], "wiring": sizing.estimated_wiring_kg}
    return BuiltMass({**built.items, **model}, built.pod_diameter_m, built.pod_length_m, built.pod_anchor_m)


def _anchor_m(sizing: SizingOutput, bom: SelectedBOM) -> float:
    """The first pass's sized / COTS-fit pod: what the pod growth cap is anchored on (spec 5.2)."""
    return max(components.required_fuselage_diameter_m(sizing, bom), sizing.fuselage_diameter_m)


def _kit_built(sizing: SizingOutput, bom: SelectedBOM, anchor_m: float,
               settings: FabricationSettings) -> tuple[Optional[BuiltMass], Optional[str]]:
    """(the built mass of the kit at the default station, None) or (None, the kit's refusal)."""
    diameter = kit_fuselage_diameter_m(sizing, bom, settings, anchor_m=anchor_m)
    try:
        kit = default_station_kit(sizing, bom, diameter, settings)
    except (KitUnavailable, PusherBoomClearanceError) as exc:
        return None, str(exc)
    layout = default_station_layout(sizing, bom, diameter)
    ledger = kit_ledger(kit, sizing.empty_mass_breakdown["landing_gear"], sizing.estimated_wiring_kg, settings)
    return BuiltMass(ledger, layout.fuselage_diameter_m, layout.fuselage_length_m, anchor_m), None


def _pass(inputs: _Inputs, sized_on: Optional[BuiltMass], anchor_m: Optional[float]) -> ClosureState:
    """One closure pass (module docstring, steps 1-3)."""
    sizing = size_aircraft(inputs.req, dict(inputs.overrides), inputs.assumptions, _sizing_input(sized_on))
    bom = select_bom(inputs.db_path, component_needs(sizing, inputs.req), inputs.assumptions)
    if not kit_eligible(sizing):
        refusal = f"Group {sizing.dod_group}: laser-cut construction covers Group 1–2 designs only (K-54)"
        return ClosureState(sizing, bom, sized_on, None, anchor_m, refusal)
    anchor = _anchor_m(sizing, bom) if anchor_m is None else anchor_m
    built, refusal = _kit_built(sizing, bom, anchor, inputs.settings)
    return ClosureState(sizing, bom, sized_on, built, anchor, refusal)


def _pod_text(state: ClosureState) -> str:
    built = state.next_built
    return "-" if built is None else f"{built.pod_diameter_m * M_TO_MM:.1f} mm"


def _kit_text(state: ClosureState) -> str:
    return "kit yes" if state.next_built is not None else f"kit no ({state.refusal})"


def describe_states(states: Sequence[ClosureState]) -> str:
    """One readable entry per pass: MTOW, kit yes/no (with the refusal), pack and pod."""
    return "; ".join(f"pass {i}: {s.sizing.mtow_kg:.3f} kg, {_kit_text(s)}, pack {s.sizing.battery_pack_name or '-'}, "
                     f"pod {_pod_text(s)}" for i, s in enumerate(states, 1))


def _margin_note(mtow_kg: float) -> str:
    return (f"margins: {GROUP2_UPPER_KG - mtow_kg:+.3f} kg to the Group 2 line ({GROUP2_UPPER_KG:g} kg, the kit cap, "
            f"K-54); {KIT_EXTENSION_LINE_KG - mtow_kg:+.3f} kg to the {KIT_EXTENSION_LINE_KG:g} kg line (kits above "
            "the Group 2 line not enabled, K-54)")


def _structure_note(state: ClosureState, built: Optional[BuiltMass], passes: int) -> str:
    if built is None:
        return f"structure: {MODEL_ESTIMATE} (no kit: {state.refusal}); {passes} closure pass(es)"
    cap = built.pod_anchor_m * MAX_POD_GROWTH
    return (f"structure: kit built at the default wing station; pod {built.pod_anchor_m * M_TO_MM:.1f} mm sized/COTS "
            f"-> {built.pod_diameter_m * M_TO_MM:.1f} mm built (cap {MAX_POD_GROWTH:g}x = {cap * M_TO_MM:.1f} mm); "
            f"{passes} closure pass(es)")


def _result(state: ClosureState, built: Optional[BuiltMass], passes: int, extra: tuple[str, ...] = ()) -> ClosedDesign:
    """The closed design of `state` with `built` (None: the model estimate)."""
    reported = None if built is None else _with_model_keys(built, state.sizing)
    update: dict[str, object] = {"structure_source": MODEL_ESTIMATE if reported is None else KIT_SOURCE,
                                 "built_mass_passes": passes}
    if reported is not None:
        update |= {"built_pod_diameter_m": reported.pod_diameter_m, "built_pod_length_m": reported.pod_length_m,
                   "kit_pod_anchor_m": reported.pod_anchor_m}
    notes = (_structure_note(state, reported, passes), _margin_note(state.sizing.mtow_kg), *extra)
    return ClosedDesign(state.sizing.model_copy(update=update), state.bom, reported, passes, notes)


def as_built_kg(state: ClosureState) -> float:
    """The state's sized MTOW with the items of the kit built from it in place of the ones it was sized with."""
    if state.next_built is None:
        raise ValueError("as-built mass: the state built no kit")
    breakdown = state.sizing.empty_mass_breakdown
    return state.sizing.mtow_kg + math.fsum(mass - breakdown.get(key, 0.0)
                                            for key, mass in state.next_built.items.items())


def _gap(state: ClosureState) -> float:
    return as_built_kg(state) / state.sizing.mtow_kg - 1.0


def resolve_cycle(states: Sequence[ClosureState], passes: Optional[int] = None) -> ClosedDesign:
    """A kit/no-kit cycle (spec 8): the kit if any state builds it within the cap at its own sized MTOW, else no kit
    (the state sized without one). Of several building states, the one whose sized MTOW is closest to its as-built
    mass (the agreement the as-built gate checks), then the heavier. A note records which, with the states."""
    count = len(states) if passes is None else passes
    building = [s for s in states if kit_eligible(s.sizing) and s.next_built is not None]
    if building:
        state = min(building, key=lambda s: (abs(_gap(s)), -s.sizing.mtow_kg))
        note = (f"kit/no-kit cycle resolved to the kit: its kit builds at the sized {state.sizing.mtow_kg:.3f} kg, "
                f"as built {as_built_kg(state):.3f} kg ({_gap(state):+.1%}) ({describe_states(states)})")
        return _result(state, state.next_built, count, (note,))
    model = next((s for s in states if s.sized_on is None), None)
    if model is None:
        raise SizingDivergenceError(f"kit/no-kit cycle with no state sized without a kit: {describe_states(states)}")
    note = ("kit/no-kit cycle resolved to no kit: no state builds the kit within the cap at its own sized MTOW "
            f"({describe_states(states)})")
    return _result(model, None, count, (note,))


def _settled(previous: ClosureState, current: ClosureState) -> bool:
    moved = abs(current.sizing.mtow_kg - previous.sizing.mtow_kg) / current.sizing.mtow_kg
    return previous.key == current.key and moved < BUILT_LOOP_TOL


def _cycle(states: Sequence[ClosureState]) -> Optional[Sequence[ClosureState]]:
    """One period of a kit/no-kit cycle ending at the last state, or None."""
    last = states[-1].key
    start = next((i for i, s in enumerate(states[:-2]) if s.key == last), None)
    if start is None:
        return None
    period = states[start:-1]
    return period if len({s.next_built is not None for s in period}) > 1 else None


def _outcome(states: Sequence[ClosureState]) -> Optional[ClosedDesign]:
    """The closed design once the loop has settled or cycled, else None."""
    current = states[-1]
    if current.sized_on is None and current.next_built is None:  # no kit, sized without one: a re-size repeats it
        return _result(current, None, len(states))
    if len(states) > 1 and _settled(states[-2], current):
        return _result(current, current.sized_on, len(states))
    cycle = _cycle(states)
    return None if cycle is None else resolve_cycle(cycle, len(states))


def _close(inputs: _Inputs) -> ClosedDesign:
    states: list[ClosureState] = []
    sized_on: Optional[BuiltMass] = None
    anchor_m: Optional[float] = None
    for _ in range(MAX_BUILT_PASSES):
        state = _pass(inputs, sized_on, anchor_m)
        states.append(state)
        outcome = _outcome(states)
        if outcome is not None:
            return outcome
        sized_on, anchor_m = state.next_built, state.anchor_m
    raise SizingDivergenceError(f"the kit/mass closure did not settle in {MAX_BUILT_PASSES} passes (MTOW within "
                                f"{BUILT_LOOP_TOL:g} and the same kit, pack and pod): {describe_states(states)}")


@functools.lru_cache(maxsize=CLOSURE_CACHE_SIZE)
def _closed(inputs: _Keyed[_Inputs], catalog_version: str) -> ClosedDesign:
    """`_close`, cached on the inputs' JSON and the catalogue version (spec 6)."""
    return _close(inputs.value)


def _cache_key(inputs: _Inputs) -> str:
    return json.dumps([inputs.req.model_dump(mode="json"), sorted(inputs.overrides.items()),
                       inputs.assumptions.model_dump(mode="json"), inputs.settings.model_dump(mode="json"),
                       str(inputs.db_path)], sort_keys=True)


class _SizeAsBuilt:
    """`size_as_built`: callable, with the cache's `cache_info` / `cache_clear`."""

    def __call__(self, req: OperationalRequirements, overrides: Optional[Mapping[str, float]],
                 assumptions: DesignAssumptions, settings: FabricationSettings, db_path: Path) -> ClosedDesign:
        """Size `req` closed on its as-built kit mass and pod (module docstring). Cached; deterministic."""
        inputs = _Inputs(req, dict(overrides or {}), assumptions, settings, db_path)
        return _closed(_Keyed(_cache_key(inputs), inputs), CATALOG_VERSION)

    @staticmethod
    def cache_info() -> "functools._CacheInfo":
        return _closed.cache_info()

    @staticmethod
    def cache_clear() -> None:
        _closed.cache_clear()


size_as_built: Final[_SizeAsBuilt] = _SizeAsBuilt()

__all__ = ["BUILT_LOOP_TOL", "MAX_BUILT_PASSES", "ClosedDesign", "ClosureState", "as_built_kg", "describe_states",
           "resolve_cycle", "size_as_built"]
