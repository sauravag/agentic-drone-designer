"""Which pod a sizing pass flies, and the flat one from what is inside it (SI). The only caller of `best_pod`.

**Who gets a flat pod** (`round_pod_reason`, the one owner of the rule): an aircraft that carries its camera outside,
sizes to Group 1 and either rolls on wheels off a runway or is a hand-launched pusher with its propeller at the tail
boom's end and an EPP wing (the owner's decision of 2026-12-31). Every other hand-launched aircraft lands on its belly
on the round pod. The flat pod's nose is blunt only on wheels (`gear.nose_camera_on_wheels`).

**One pass.** The contents (battery, avionics, an internal payload, a generator, fuel), the wing's joint, the tail
boom's tube and the two rates that rank the packs are worked out before a mass iteration and held through it, so that the
pod does not follow the trial weight (ruling H4). The solver works them out again from the settled result until the pod
repeats (`same_pod`). Before a pack is picked the battery's box is the energy's own (`packs.planning_*`); afterwards
every box that the pack's cells can be built in is tried.

**The kit's way back.** The joint, the tube and the least height come from the kit of the closure's previous pass
(`BuiltMass`). The first pass has none: its pod is as wide and as high as its contents ask."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Optional, Sequence

from src.schemas.components import Battery, Cell, Payload
from src.schemas.knobs import MIN_POD_DIAMETER_KEY, TAIL_ARM_CHORDS_KEY
from src.schemas.payload_catalog import payload_spec
from src.schemas.payload_mount import is_internal_mount, requirement_mount
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.clearances import FUEL_DENSITY_KG_M3
from src.tools.database.matcher import payload_class
from src.tools.database.packs import planning_energy_density_wh_l, planning_specific_energy_wh_kg
from src.tools.database.seed_data import catalog_rows, pack_box
from src.tools.electrical.avionics_boxes import module_rides_in_line
from src.tools.gear import has_wheels, nose_camera_on_wheels
from src.tools.sizing.aero_model import air_properties, reynolds_number
from src.tools.sizing.genset_mass import in_window_genset
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.mass_model import FlatPodSizes, pod_shell_areal_kg_m2
from src.tools.sizing.mission_profile import drag_area_kg_per_m2
from src.tools.sizing.pod_contents import (Box, NoPackArrangementError, PodOption, best_pod, pack_arrangements,
                                           pod_cost_kg, pod_for, pod_options)
from src.tools.sizing.pod_record import joint_record_of, record_of
from src.tools.sizing.pod_shape import PodShape
from src.tools.sizing.reserve import reserve_fraction
from src.tools.sizing.topology import GROUP1_UPPER_KG, GROUP2_UPPER_KG, resolved_launch_method
from src.tools.sizing.wing_seat import WingJoint, least_pod_width_m

if TYPE_CHECKING:  # mission_solver imports this module
    from src.tools.sizing.mission_solver import _Design, _Evaluation

MAX_POD_PASSES: Final[int] = 12
MAX_POD_PASSES_BASIS: Final[str] = (
    "2026-12-25: g1 and g1_vtail need 4 at most (tests/test_pod_switch.py); 12 as MAX_PACK_PASSES")
POD_PASS_TOL_M: Final[float] = 0.0002
POD_PASS_TOL_BASIS: Final[str] = (
    "under half of the kit pod search's 0.5 mm, so a settled pod is the same pod to it. Only a pass without a pack, "
    "whose battery grows with the energy, comes near it: with a pack the pod repeats exactly")
FLAT_LAUNCH: Final[str] = "runway"
BELLY_FLAT_PROPELLER: Final[str] = "pusher_boom_end"  # LayoutSpec.propeller of the belly lander with a flat pod


@dataclass(frozen=True)
class PodPass:
    """The pod of one mass iteration, with the arrangement it was sized for. `contents_width_m`: the width before the
    wing's joint asked for more. `camera_open_m2`: how much of a camera outside the pod stands in the air."""

    pod: PodShape
    option: PodOption
    contents_width_m: float
    tail_arm_chords: float
    joint: Optional[WingJoint] = None
    tail_boom_tube_m: Optional[tuple[float, float]] = None
    camera_open_m2: float = 0.0
    cost_kg: float = 0.0  # the pod's skin and the battery or fuel for its drag (`pod_contents.pod_cost_kg`)

    @property
    def sizes(self) -> FlatPodSizes:
        return FlatPodSizes(self.pod, self.tail_arm_chords, self.tail_boom_tube_m)


ROUND_FOR_BELLY: Final[str] = ("it lands on its belly, and a flat pod that lands on its belly is made only for a pusher "
                                "with its propeller at the end of the tail boom and an EPP wing")
ROUND_FOR_BOOMS: Final[str] = "it has lift booms, and the flat pod's kit was never built with any"
ROUND_FOR_INSIDE: Final[str] = "its payload rides inside, and beside it the flat pod's kit has no place for the battery"
ROUND_FOR_GROUP: Final[str] = "it is past Group 1, and the flat pod's kit was checked in Group 1 only"


def lands_on_a_flat_belly(layout: str, wing_material: str) -> bool:
    """Whether a hand-launched aircraft of this layout and wing gets the flat pod (the owner's decision of 2026-12-31):
    a pusher with its propeller at the tail boom's end, behind the thrower's hand and off the ground, and an EPP wing.
    The nose tractor and a built-up wing keep the round pod."""
    return layout_spec(layout).propeller == BELLY_FLAT_PROPELLER and wing_material == EPP_WING


def round_pod_reason_for(launch: str, layout: str, wing_material: str, payload_inside: bool,
                         mtow_kg: float = 0.0) -> Optional[str]:
    """Why an aircraft with this launch, airframe layout, wing, payload and weight keeps a round pod; None when it gets
    a flat one (the one owner of the rule's sentences: the kit's round-pod refusal quotes them, Task 16)."""
    if not has_wheels(launch):  # a hand launch, which lands on its belly (`gear.has_wheels`)
        if not lands_on_a_flat_belly(layout, wing_material):
            return ROUND_FOR_BELLY
    elif launch != FLAT_LAUNCH:
        return ROUND_FOR_BOOMS
    if payload_inside:
        return ROUND_FOR_INSIDE
    if mtow_kg >= GROUP1_UPPER_KG:
        return ROUND_FOR_GROUP
    return None


def round_pod_reason(req: OperationalRequirements, mtow_kg: float = 0.0) -> Optional[str]:
    """Why this aircraft keeps a round pod; None when it gets a flat one. `mtow_kg`: what it sized to with one."""
    return round_pod_reason_for(resolved_launch_method(req), req.airframe_layout, req.wing_material,
                                is_internal_mount(requirement_mount(req)), mtow_kg)


def same_pod(a: Optional[PodPass], b: Optional[PodPass]) -> bool:
    """Whether two passes fly the same pod, arranged the same way; two round pods (None) always do."""
    if a is None or b is None:
        return a is b
    sides = ((p.width_m, p.height_m, p.length_m) for p in (a.pod, b.pod))
    return (a.option.avionics_lanes == b.option.avionics_lanes
            and all(abs(x - y) <= POD_PASS_TOL_M for x, y in zip(*sides))
            and all(abs(x - y) <= POD_PASS_TOL_M for x, y in zip(a.option.battery_box_m, b.option.battery_box_m)))


def _payload_row(req: OperationalRequirements) -> Payload:
    """The payload's row, whose box the parts list carries (`matcher.payload_part`: a Custom one by its mass alone)."""
    named = payload_spec(req.payload_model)
    if named is not None:
        return named
    stated = req.payload_sensor_type
    return payload_class(catalog_rows("payloads"), req.payload_mass_kg, None, None, stated is None, stated)


def _box_of(part: object) -> Box:
    return part.length_m, part.width_m, part.height_m  # type: ignore[attr-defined]


def _pack_boxes(design: "_Design", ev: "_Evaluation", pack: Optional[Battery]) -> tuple[tuple[Box, ...], Box]:
    """(the boxes the battery may have, its usual one)."""
    if pack is None:
        chemistry = design.hardware.cell_chemistry if design.hardware else design.req.pack_chemistry
        a = design.assumptions
        energy_wh = ev.storage.battery_mass_kg * planning_specific_energy_wh_kg(chemistry, a)
        sides = pack_box(energy_wh / (planning_energy_density_wh_l(chemistry, a) * 1000.0))
        return (sides,), sides
    usual, cell = _box_of(pack), next(c for c in catalog_rows("cells") if c.name == pack.cell_name)
    return pack_arrangements(cell, pack.series, pack.parallel, usual), usual


def _options(ev: "_Evaluation", pack: Optional[Battery]) -> tuple[tuple[PodOption, ...], tuple[PodOption, ...]]:
    """(every arrangement of the contents, the usual pack's own ones)."""
    design, req, match = ev.design, ev.design.req, ev.design.match
    payload = _box_of(_payload_row(req)) if is_internal_mount(requirement_mount(req)) else None
    window = design.hardware.bus_window_v if design.hardware else None
    genset = in_window_genset(ev.generator_power_w, window) if window and ev.generator_power_w > 0.0 else None
    in_line = match is not None and module_rides_in_line(match, design.avionics.power_module)
    fuel_m3 = ev.storage.fuel_mass_kg / FUEL_DENSITY_KG_M3
    boxes, usual = _pack_boxes(design, ev, pack)
    has_nose_camera = nose_camera_on_wheels(resolved_launch_method(req), payload is None)

    def of(pack_boxes: tuple[Box, ...]) -> tuple[PodOption, ...]:
        return pod_options(pack_boxes, design.avionics, in_line, payload, None if genset is None else _box_of(genset),
                           fuel_m3, has_nose_camera)
    return of(boxes), of((usual,))


def _camera_open_m2(req: OperationalRequirements, pod: PodShape) -> float:
    if is_internal_mount(requirement_mount(req)):
        return 0.0
    from src.tools.aero_cad.camera_fit import open_area_m2  # noqa: PLC0415 (lazy: the CAD stack, as `kit_structure`)
    from src.tools.aero_cad.placed import chin_centre_m  # noqa: PLC0415

    size = _box_of(_payload_row(req))
    return open_area_m2(chin_centre_m(pod, size), size, pod)


def pod_for_pass(ev: "_Evaluation", pack: Optional[Battery]) -> PodPass:
    """The pod for the next mass iteration round `pack` (None: the energy's own box), from `ev`, the settled result of
    the last one (its battery, fuel and weight). Raises NoPackArrangementError for a pack whose cells fit in no box of
    its volume."""
    design, params = ev.design, ev.design.params
    built = design.built
    joint, tube, high_m = ((None, None, 0.0) if built is None else
                           (built.wing_joint, built.tail_boom_tube_m, built.least_pod_height_m))
    options, usual = _options(ev, pack)
    chemistry = design.hardware.cell_chemistry if design.hardware else design.req.pack_chemistry
    _, viscosity = air_properties(design.req.service_ceiling_m, design.req.isa_temperature_offset_c)
    reynolds_per_m = reynolds_number(ev.aero.rho_cruise, design.req.cruise_speed_ms, 1.0, viscosity)
    reserve = reserve_fraction(params, design.propulsion, design.assumptions)
    drag_rate = drag_area_kg_per_m2(design.req, design.airframe, design.propulsion, reserve, design.assumptions,
                                    chemistry, ev.plan, design.efficiencies)
    least_m = params[MIN_POD_DIAMETER_KEY]
    width_m = max(least_m, 0.0 if joint is None else least_pod_width_m(joint))
    factor, is_kit = params["fuselage_length_factor"], ev.mtow_out < GROUP2_UPPER_KG
    shell_rate = pod_shell_areal_kg_m2(ev.mtow_out, kit_built=False)
    index, pod = best_pod([o.contents for o in options], [o.contents for o in usual], is_kit, factor, width_m,
                          reynolds_per_m, shell_rate, drag_rate, high_m)
    bare = pod_for(options[index].contents, is_kit, factor, least_m)
    return PodPass(pod, options[index], bare.width_m, params[TAIL_ARM_CHORDS_KEY], joint, tube,
                   _camera_open_m2(design.req, pod), pod_cost_kg(pod, reynolds_per_m, shell_rate, drag_rate))


def pack_for_pod(ev: "_Evaluation", packs: Sequence[tuple[Cell, Battery]]) -> Battery:
    """The pack that is lightest together with the pod it needs. The lightest pack alone may be a few long cells that no
    short pod holds. A pack that fits in no box is left out, unless none does (then its NoPackArrangementError)."""
    refused: list[NoPackArrangementError] = []
    found: list[tuple[float, str, Battery]] = []
    for cell, pack in packs:
        try:
            held = pod_for_pass(ev, pack)
            found.append((pack.mass_kg + held.cost_kg, cell.name, pack))
        except NoPackArrangementError as exc:
            refused.append(exc)
    if not found:
        raise refused[0]
    return min(found, key=lambda item: item[:2])[2]


def record_fields(held: Optional[PodPass]) -> dict[str, object]:
    """What a flat pod adds to the sizing record; nothing for a round one, whose record keeps its old form."""
    if held is None:
        return {}
    od, bore = held.tail_boom_tube_m or (None, None)
    return {"pod": record_of(held.pod), "contents_pod_width_m": held.contents_width_m,
            "battery_box_m": held.option.battery_box_m, "avionics_lanes": held.option.avionics_lanes,
            "tail_arm_chords": held.tail_arm_chords, "tail_boom_od_m": od, "tail_boom_id_m": bore,
            "wing_joint": None if held.joint is None else joint_record_of(held.joint)}
