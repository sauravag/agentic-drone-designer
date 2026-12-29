"""Flat-sided pods for the kit's tests: three Group 1 references as closed (tests/data/closed_designs/README.txt), each
put on the flat pod its contents need, with the joint its kit settles there. Only g1 gets that pod and a kit from the
app. The app gives g1_hand and g1_epp_hand round pods and builds them no kit (Task 16; `test_round_pod_no_kit`): these
fixtures put them on flat pods only to test the flat kit's own rules on a lighter, foam or V-tail aircraft."""

import dataclasses
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Final, Optional, Sequence
from unittest import mock

import build123d as bd

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.fabrication import epp_kit
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.joint_scene import strip_solid, trimmed_wrap
from src.tools.fabrication.kit import Kit, LinearStock, part_solid, tube_solid
from src.tools.fabrication.kit_pod import seat_low
from src.tools.fabrication.wing_joint import settled_joint
from src.tools.sizing.pod_contents import PodContents, pod_for
from src.tools.sizing.pod_record import joint_record_of, record_of, sized_pod
from src.tools.sizing.pod_shape import PodShape

S: Final[FabricationSettings] = DEFAULT_FABRICATION
CLOSED_DIR: Final[Path] = Path(__file__).parent / "data" / "closed_designs"
Box = tuple[float, float, float]


@dataclasses.dataclass(frozen=True)
class FlatCase:
    """A reference's flat pod (W x H x L), its wing stations (front, middle, back: where its wing box and the hatch over
    it stand on the full section, ahead of the tail boom's mount), the one these tests build it at (where the plan's
    first table expected its balance, by a rule of thumb; the code's own neutral point wants other places, see the
    plan) and its battery as `pod_contents` arranges it."""

    pod: PodShape
    stations: tuple[float, float, float]
    balanced: float
    battery_m: Optional[Box]  # None: the closed design's own pack group (`battery_box`), so it cannot go stale
    battery_is_ahead: bool  # of the wing's tubes


# The contents' own pods (Task 8a's table) but for: g1 114 mm wide, not 111.3, for the wiring hole of its rib WR-04;
# g1_epp_hand 102.3 mm high, not 102.1, for the avionics under its box; g1_hand 115.7 mm high, not 114.5, for the wood
# under its sleeve; g1_hand 780 mm long, not 687, for its balance (the plan's table). Task 13g: g1_vtail's flat pod went
# with it (a V-tail pusher has no wheels, and the flat pod is the wheeled one).
BAY_M: Final[Box] = (0.172, 0.051, 0.040)
FLAT_CASES: Final[dict[str, FlatCase]] = {
    "g1": FlatCase(PodShape.flat(0.1140, 0.1032, 0.687), (0.22, 0.40, 0.50), 0.36, None, False),
    "g1_epp_hand": FlatCase(PodShape.flat(0.1101, 0.1023, 0.643), (0.17, 0.30, 0.40), 0.40, (0.1496, 0.0751, 0.0791),
                            True),
    "g1_hand": FlatCase(PodShape.flat(0.1228, 0.1157, 0.780), (0.20, 0.30, 0.39), 0.38, (0.1737, 0.0869, 0.0913), True)}
# Task 13e, fix round 1 (ruling R2): the wing bolt now stands far enough behind the aft socket former for its own hatch,
# so on these two short pods the wing box reaches further aft; their back stations (0.43 and 0.44) and g1_epp_hand's
# balanced one (0.41) put it past the full section. The last stations where it stands on it: 0.40 and 0.39.


# The synthetic flat kits' own inputs for the hand-launched designs (tests/data/flat_kit_inputs/README.txt): pinned, as
# the app builds those designs no kit and their own closed records do not stay put
FLAT_KIT_INPUTS_DIR: Final[Path] = Path(__file__).parent / "data" / "flat_kit_inputs"
SYNTHETIC_CASES: Final[frozenset[str]] = frozenset({"g1_hand", "g1_epp_hand"})


def closed_design(case: str) -> tuple[SizingOutput, SelectedBOM]:
    folder = FLAT_KIT_INPUTS_DIR if case in SYNTHETIC_CASES else CLOSED_DIR

    def read(name: str) -> Any:
        return json.loads((folder / f"{case}_{name}.json").read_text(encoding="utf-8"))
    return SizingOutput.model_validate(read("sizing")), SelectedBOM.model_validate(read("bom"))


def on_pod(sizing: SizingOutput, pod: PodShape) -> SizingOutput:
    """`sizing` on a flat pod, without a joint of its own."""
    return sizing.model_copy(update={"pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m,
                                     "fuselage_length_m": pod.length_m, "wing_joint": None})


def battery_box(case: str) -> Box:
    """The pack group's box (pack and what rides on it) the flat case arranges: its own `battery_m`, or for g1 the
    closed design's own (Task 17a: g1's pinned 174 mm went stale when its pack changed; read, it follows the record)."""
    if FLAT_CASES[case].battery_m is not None:
        return FLAT_CASES[case].battery_m
    sizing, bom = closed_design(case)
    return components.sliders(sizing, bom)[0].size_m


def contents_design(case: str) -> tuple[SizingOutput, SelectedBOM]:
    """The closed design as sizing will hand it to the kit from Task 13 on: its pack and avionics bay arranged as
    `pod_contents.best_pod` picks them (`FlatCase.battery_m`, one lane), on the flat pod those contents need."""
    sizing, bom = closed_design(case)
    pack = bom.battery
    own = pack.length_m, pack.width_m, pack.height_m
    group = components.sliders(sizing, bom)[0].size_m  # the pack and what rides on it
    box = tuple(want - (grouped - side) for want, grouped, side in zip(battery_box(case), group, own))
    arranged = pack.model_copy(update=dict(zip(("length_m", "width_m", "height_m"), box)))
    held = sizing.model_copy(update={"battery_box_m": box, "avionics_lanes": 1, "built_pod_diameter_m": None,
                                     "built_pod_length_m": None, "kit_pod_anchor_m": None,
                                     "overwrap_pod_growth": None})  # those are the round kit's
    parts = bom.model_copy(update={"battery": arranged})
    battery, bay = (item.size_m for item in components.sliders(held, parts))
    return on_pod(held, pod_for(PodContents(battery, bay, None, None, 0.0), kit_built=True)), parts


def flat_design(sizing: SizingOutput, bom: SelectedBOM, pod: PodShape, station: float,
                settings: FabricationSettings = S) -> SizingOutput:
    """`sizing` on `pod` with the joint its kit settles there."""
    bare = on_pod(sizing, pod)
    layout = layout_from_sizing(bare, station, None, bom.cruise_propeller.diameter_m)
    return bare.model_copy(update={"wing_joint": joint_record_of(settled_joint(bare, layout, settings))})


def flat_layout(sizing: SizingOutput, bom: SelectedBOM, station: float) -> AircraftLayout:
    """The layout of a flat design (`flat_design`)."""
    assert not sized_pod(sizing).is_round
    return layout_from_sizing(sizing, station, None, bom.cruise_propeller.diameter_m)


@dataclasses.dataclass(frozen=True)
class FlatKit:
    sizing: SizingOutput
    layout: AircraftLayout
    components: tuple[PlacedComponent, ...]
    kit: Kit


def _slider(name: str, size: Box, x_m: float, pod: PodShape) -> PlacedComponent:
    return seat_low(PlacedComponent(name, "box", 0.5, size, (x_m, 0.0, 0.0)), pod, S)


def contents(case: str, sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout) -> tuple[PlacedComponent, ...]:
    """No camera (the packing of a flat pod is the plan's Task 11): the cruise motor, the avionics bay under the wing's
    tubes and the battery beside them, 5 mm clear of the sleeve or of three sheets of former."""
    flat, spar_x = FLAT_CASES[case], layout.wing.x_le_root_m + 0.25 * layout.wing.root_chord_m
    battery_m = battery_box(case)
    pod, half = layout.pod, 0.5 * battery_m[0]
    beside = spar_x - 0.036 - half if flat.battery_is_ahead else spar_x + 0.021 + half
    battery = _slider("battery", battery_m, beside, pod)
    gap = 0.5 * BAY_M[0] + half + 0.010
    bay = _slider("avionics_bay", BAY_M, beside + (gap if flat.battery_is_ahead else -gap), pod)
    return components.cruise_motor(bom, layout), battery, bay


@lru_cache(maxsize=None)
def flat_kit(case: str, station: Optional[float] = None, has_contents: bool = False,
             pod: Optional[PodShape] = None) -> FlatKit:
    """The reference's kit on its flat pod, where it is expected to balance unless told otherwise. Built once for all
    tests."""
    flat = FLAT_CASES[case]
    at = flat.balanced if station is None else station
    closed, bom = closed_design(case)
    sizing = flat_design(closed, bom, pod or flat.pod, at)
    layout = flat_layout(sizing, bom, at)
    placed = contents(case, sizing, bom, layout) if has_contents else ()
    # The foam blocks are fitted to the camera, which these kits do not have; `tests/test_flat_foam_blocks.py` has both.
    with mock.patch.object(epp_kit, "epp_foam", lambda *_: ((), ())):
        kit = build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, S)
    return FlatKit(sizing, layout, placed, kit)


def passes_but_for_its_boom(kit: Kit) -> bool:
    """Every check passes and nothing is stuck, but for what no flat pod of these fixtures cures: what holds the tail boom
    (`boom_end`) on the hand-launched pair, whose tails load it ten times as hard; the boom's end touching the ground
    too early on the fixtures' g1, whose wheels a pointed nose leaves short; that g1's motor, which stands off its plate
    (`motor_mount`); a foam tail that only butts on the boom (`tail_hold`); and the
    strips under a foam aircraft's trays in a belly landing (`tray_floor`). The two aircraft
    with wheels on their own pods are ready (`test_boom_end.py`)."""
    report = kit.side_plates
    if report is None or report.worst is None or kit.boom is None:
        return False
    fault = report.fault or ""
    is_off_its_plate = "its nose does not hold the motor. In this kit the motor stands" in fault
    strips = [c for c in (kit.mounts.checks if kit.mounts is not None else ()) if c.ratio > 1.0 + 1e-9]
    if any(not c.name.startswith("floor of ") or c.case != "a belly landing" for c in strips):
        return False
    return (report.worst.ratio <= 1.0 + 1e-9 and report.fault == report.mount_fault
            and fault.count("Do not build") == ((kit.boom.fault is not None) + (kit.tail.fault is not None)
                                                 + bool(strips) + is_off_its_plate))


def solids(built: FlatKit, prefixes: Sequence[str] = ()) -> dict[str, bd.Shape]:
    """Every solid of the kit inside or through the pod, by label: parts, tubes, the wrap's halves and the stringers;
    only those whose label starts with one of `prefixes`, when there are any."""
    kit = built.kit
    found: dict[str, bd.Shape] = {p.label: part_solid(p, S) for p in kit.parts}
    found.update({t.label: tube_solid(t) for t in kit.tubes})
    found.update({f"{t.label}.{n}": trimmed_wrap(t) for n, t in enumerate(kit.overwrap_halves())})
    found.update({s.label: strip_solid(s) for s in kit.linear if s.kind == "stringer"})
    return {k: v for k, v in found.items() if not prefixes or k.startswith(tuple(prefixes))}


def common_m3(a: bd.Shape, b: bd.Shape) -> float:
    """The volume two solids share."""
    box_a, box_b = a.bounding_box(), b.bounding_box()
    if not all(p < s and r < q for p, q, r, s in zip(box_a.min, box_a.max, box_b.min, box_b.max)):
        return 0.0
    shared = a.intersect(b)
    pieces = shared if isinstance(shared, list) else ([] if shared is None else [shared])
    return sum(piece.volume for piece in pieces)
