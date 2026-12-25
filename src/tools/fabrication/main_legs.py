"""The main wheels' legs of a flat pod that takes off from a runway, as the kit has them (Task 13f, Fix 2): the leaves
of `tools.main_leaf` on the gear of the packed aircraft, their strength, their mount into the belly, the clearances
at their give, the shopping list and the build sheet. Their mass is booked in the gear's item (`gear.gear_mass_kg`),
so the shopping list's line carries none."""

import dataclasses
import math
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools import main_leaf as ml
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PAYLOAD_NAME, PlacedComponent
from src.tools.fabrication.boom_loads import gear_of
from src.tools.fabrication.kit import BoughtPart, Kit
from src.tools.fabrication.kit_mass import kit_mass_items
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.gear import NOSE_LEG_TRAVEL_M, ROLL_CLEAR_DEG, GearGeometry
from src.units import G0, MM_PER_M

LABEL: Final[str] = "main legs"
CAMERA_DOWN: Final[str] = "the camera's underside in a landing, the main legs at their give and the nose leg all in"
ROLLED: Final[str] = "the wing tip, rolled 5 degrees with the main legs at their give"


def _x_cg_m(kit: Kit, components: Sequence[PlacedComponent], settings: FabricationSettings) -> float:
    items = [*kit_mass_items(kit, settings),
             *(mp.box_item(c.name, c.mass_kg, c.center_m, c.size_m) for c in components if c.mass_kg > 0.0)]
    return mp.combine([i for i in items if i.mass_kg > 0.0]).cg_m[0]


def _static_n(gear: GearGeometry, sizing: SizingOutput, x_cg_m: float) -> float:
    nose = next(c for c in gear.contacts if c.steerable)
    main = next(c for c in gear.contacts if not c.steerable)
    return 0.5 * sizing.mtow_kg * G0 * (x_cg_m - nose.x_m) / (main.x_m - nose.x_m)


def _camera_drop_ratio(gear: GearGeometry, camera: Optional[PlacedComponent]) -> Optional[float]:
    """How far the camera's front underside goes down in that landing over how high it stands; over 1 it touches."""
    if camera is None:
        return None
    nose = next(c for c in gear.contacts if c.steerable)
    main = next(c for c in gear.contacts if not c.steerable)
    share = (camera.x_min - nose.x_m) / (main.x_m - nose.x_m)
    drop = NOSE_LEG_TRAVEL_M * (1.0 - share) + gear.main_give_m * share
    high = gear.leg_height_m + camera.center_m[2] - 0.5 * camera.size_m[2]
    return math.inf if high <= 0.0 else drop / high


def _roll_ratio(gear: GearGeometry, layout: AircraftLayout, span_m: float) -> float:
    """ROLL_CLEAR_DEG over the roll at which a wing tip touches with the main legs at their give (the tip on the pod's
    top, the aircraft rolled about its middle line: `gear.ROLL_CLEAR_BASIS`)."""
    high = gear.leg_height_m - gear.main_give_m + 0.5 * layout.pod.height_m
    return math.inf if high <= 0.0 else ROLL_CLEAR_DEG / math.degrees(math.atan(high / (0.5 * span_m)))


def main_leg_checks(gear: GearGeometry, sizing: SizingOutput, layout: AircraftLayout, x_cg_m: float,
                    camera: Optional[PlacedComponent], settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """The leaves bent, their mount, and the clearances at their give, each at its worst case, the factor in the
    strength ratios; none without leaves."""
    leaf = gear.main_leaf
    if leaf is None:
        return ()
    worst: dict[str, TabCheck] = {}
    for name, ratio, case, push in ml.mount_rows(leaf, sizing.mtow_kg, _static_n(gear, sizing, x_cg_m)):
        found = TabCheck(name, settings.safety_factor * ratio, case, push)
        if name not in worst or found.ratio > worst[name].ratio:
            worst[name] = found
    checks = [TabCheck("the main legs' leaves bent", leaf.ratio, leaf.case, leaf.peak_n), *worst.values(),
              TabCheck(ROLLED, _roll_ratio(gear, layout, sizing.wingspan_m), ml.LANDING, leaf.peak_n)]
    camera_ratio = _camera_drop_ratio(gear, camera)
    checks += [] if camera_ratio is None else [TabCheck(CAMERA_DOWN, camera_ratio, ml.LANDING, leaf.peak_n)]
    return tuple(checks)


def _words(leaf: ml.MainLeaf, mtow_kg: float) -> str:
    across, wide = ml.wheel_m(mtow_kg)
    return (f"main legs: two leaves of 7075-T6 aluminium sheet {leaf.thick_m / 0.0254:.3f} in "
            f"({leaf.thick_m * MM_PER_M:.2f} mm) thick, each {leaf.long_m * MM_PER_M:.0f} mm from the bend to the "
            f"axle's hole with {ml.ROOT_FLAT_M * MM_PER_M:.0f} mm of root flat under the belly, "
            f"{leaf.root_m * MM_PER_M:.0f} mm wide at the bend, narrowed in a straight line to "
            f"{leaf.tip_m * MM_PER_M:.0f} mm at the axle; every edge rounded with a file; the bend at a radius of at "
            f"least five thicknesses. Two wheels about {across * MM_PER_M:.0f} x {wide * MM_PER_M:.0f} mm with 5 mm "
            f"hubs; six M5 bolts of class 8.8 with nuts and four fender washers {ml.WASHER_M * MM_PER_M:.0f} mm "
            f"across; two plates of the kit's plywood, {(leaf.root_m + 2.0 * ml.PLATE_M[0]) * MM_PER_M:.0f} x "
            f"{ml.PLATE_M[1] * MM_PER_M:.0f} mm, glued inside the belly over each root. Booked with the landing gear")


def _note(leaf: ml.MainLeaf, gear: GearGeometry) -> str:
    return (f"Main legs: each leaf is the spring. Bolt its root flat under the belly with two M5 bolts "
            f"{ml.BOLT_LEVER_M * MM_PER_M:.0f} mm in from the pod's lower edge, side by side along the pod, through "
            "the plate glued inside, washers under the nuts. Turn the leaf so its width runs along the flight and "
            f"its {leaf.thick_m * MM_PER_M:.2f} mm edge faces forward. In a firm landing each wheel goes up about "
            f"{gear.main_give_m * MM_PER_M:.0f} mm and comes back; standing, about {leaf.sag_m * MM_PER_M:.0f} mm. "
            "If a leaf stays bent after a landing, replace it. Not checked: " + "; ".join(ml.MOUNT_NOT_CHECKED))


def with_main_legs(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` on a runway aircraft with its main legs on the shopping list, the report on them and their
    note; any other kit as it is."""
    if layout.pod.is_round or sizing.launch_method != "runway":
        return kit
    x_cg = _x_cg_m(kit, components, settings)
    gear = gear_of(sizing, layout, x_cg)
    leaf = gear.main_leaf
    if leaf is None:
        return dataclasses.replace(kit, main_legs=MountReport((), (
            "Do not build or fly this kit: " + ("; ".join(gear.faults) or "its main legs could not be sized"),)))
    camera = next((c for c in components if c.name == PAYLOAD_NAME), None)
    found = main_leg_checks(gear, sizing, layout, x_cg, camera, settings)
    failing = sorted((c for c in found if c.ratio > 1.0), key=lambda c: -c.ratio)
    faults = [f"Do not build or fly this kit: {fault}" for fault in gear.faults]
    faults += [("Do not build or fly this kit: its main legs are too weak or too near the ground: " + "; ".join(
        f"{c.name}, {c.ratio:.2f} times its limit in {c.case}" for c in failing))] if failing else []
    main = next(c for c in gear.contacts if not c.steerable)
    bought = BoughtPart(LABEL, 0.0, (main.x_m, 0.0, -0.5 * gear.leg_height_m),
                        (leaf.root_m, 2.0 * abs(main.y_m), gear.leg_height_m), _words(leaf, sizing.mtow_kg))
    return dataclasses.replace(kit, extras=(*kit.extras, bought), main_legs=MountReport(found, tuple(faults)),
                               notes=(_note(leaf, gear), *kit.notes))
