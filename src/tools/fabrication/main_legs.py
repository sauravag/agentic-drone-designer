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
from src.tools.sizing.layouts import layout_spec
from src.tools.tail_contact import (WEAR_STRIP, WEAR_STRIP_LONG_M, landing_touch_deg, strip_kg, strip_refusal_of,
                                     tail_point_of, tail_touch_note)
from src.tools.gear import (NOSE_LEG_TRAVEL_M, ROLL_CLEAR_DEG, TAXI_TURN_SHARE, GearGeometry, main_static_n,
                            overturn_deg, taxi_turn_g, tipping_side_g)
from src.units import MM_PER_M

LABEL: Final[str] = "main legs"
STRIP_LABEL: Final[str] = "tail wear strip"
SPARES_LABEL: Final[str] = "spare propellers"
VTAIL_PROP_NOTE: Final[str] = (
    "Propeller: on this V-tail it is a folding propeller, and in a landing it may touch the ground and break: the "
    "propeller is a consumable, so keep the two spares on the parts list. At take-off it is running and must not "
    "touch: do not rotate further than the sheet says")
SPARE_LEAF_LABEL: Final[str] = "spare leaf"
CAMERA_DOWN: Final[str] = "the camera's underside in a landing, the main legs at their give and the nose leg all in"
ROLLED: Final[str] = "the wing tip, rolled 5 degrees with the main legs at their give"


def _whole(kit: Kit, components: Sequence[PlacedComponent], settings: FabricationSettings) -> mp.MassProperties:
    """The packed aircraft's mass, centre of gravity and inertia."""
    items = [*kit_mass_items(kit, settings),
             *(mp.box_item(c.name, c.mass_kg, c.center_m, c.size_m) for c in components if c.mass_kg > 0.0)]
    return mp.combine([i for i in items if i.mass_kg > 0.0])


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
    static = main_static_n(gear, sizing.mtow_kg, x_cg_m)
    for name, ratio, case, push in ml.mount_rows(leaf, sizing.mtow_kg, static, layout.pod.width_m):
        found = TabCheck(name, settings.safety_factor * ratio, case, push)
        if name not in worst or found.ratio > worst[name].ratio:
            worst[name] = found
    checks = [TabCheck("the main legs' leaves bent", leaf.ratio, leaf.case, leaf.peak_n), *worst.values(),
              TabCheck(ROLLED, _roll_ratio(gear, layout, sizing.wingspan_m), ml.LANDING, leaf.peak_n)]
    camera_ratio = _camera_drop_ratio(gear, camera)
    checks += [] if camera_ratio is None else [TabCheck(CAMERA_DOWN, camera_ratio, ml.LANDING, leaf.peak_n)]
    return tuple(checks)


def _words(leaf: ml.MainLeaf, mtow_kg: float, pod_width_m: float) -> str:
    across, wide = ml.wheel_m(mtow_kg)
    thick, strip = ml.STRIPS_IN[leaf.strip]
    high = ml.beam_high_m(leaf, mtow_kg, pod_width_m)
    sheets = round(high / 0.003)
    return (f"main legs: Rock West Composites pultruded unidirectional carbon strip {thick:.3f} x {strip:.3f} in, "
            f"{leaf.strips} strips glued side by side a leg into a leaf {leaf.wide_m * MM_PER_M:.0f} mm wide and "
            f"{leaf.thick_m * MM_PER_M:.2f} mm thick, {(leaf.long_m + ml.CLAMP_M) * MM_PER_M:.0f} mm long, straight, "
            f"no bend and no hole; the edges facing the flight rounded with fine abrasive. A cross-beam of "
            f"{sheets} of the kit's plate sheets glued up, {pod_width_m * MM_PER_M:.0f} x "
            f"{(leaf.wide_m + 2.0 * ml.BEAM_MARGIN_M) * MM_PER_M:.0f} mm, slotted at each end to clamp a leaf's root "
            f"over {ml.CLAMP_M * MM_PER_M:.0f} mm at its angle. Two wheels about {across * MM_PER_M:.0f} x "
            f"{wide * MM_PER_M:.0f} mm with 5 mm hubs on M5 class 8.8 axle bolts in clamp-on blocks at the tips. "
            "Booked with the landing gear")


def _note(leaf: ml.MainLeaf, gear: GearGeometry, angle_deg: float) -> str:
    return (f"Main legs: each leaf is the spring. Glue its strips side by side with epoxy, clamp its root in the "
            "cross-beam's slot with epoxy, and glue the beam inside the belly to both of the pod's sides; the leaves "
            "leave the pod through slots at its lower corners. Turn each so its width runs along the flight and its "
            f"{leaf.thick_m * MM_PER_M:.2f} mm edge faces forward. In a firm landing each wheel goes up about "
            f"{gear.main_give_m * MM_PER_M:.0f} mm and comes back; standing, about {leaf.sag_m * MM_PER_M:.0f} mm. "
            "A carbon leaf does not bend and stay bent: it snaps. If one is cracked or frayed, fit the "
            "spare leaf on the parts list. Taxiing: the aircraft tips over sideways at about "
            f"{tipping_side_g(angle_deg):.2f} g in a turn; keep autonomous taxi turns under "
            f"{taxi_turn_g(angle_deg):.2f} "
            f"g ({TAXI_TURN_SHARE:.0%} of it, a stand-in). Not checked: " + "; ".join(ml.MOUNT_NOT_CHECKED))


def _strip_part(contact: tuple[float, float], settings: FabricationSettings) -> BoughtPart:
    """The flush wear strip under the boom's end, its underside at `contact` (`tail_contact.WEAR_STRIP_BASIS`)."""
    thick, wide = ml.STRIPS_M[WEAR_STRIP]
    middle = (contact[0] - 0.5 * WEAR_STRIP_LONG_M, 0.0, contact[1] + 0.5 * thick)
    return BoughtPart(STRIP_LABEL, strip_kg(settings), middle, (WEAR_STRIP_LONG_M, wide, thick), (
        f"tail wear strip: one carbon strip of the leaves' stock, {thick * MM_PER_M:.2f} x {wide * MM_PER_M:.1f} mm, "
        f"{WEAR_STRIP_LONG_M * MM_PER_M:.0f} mm long, laid flat and epoxied under the boom along its middle line, "
        "ending at the boom's end; its ends and edges rounded with fine abrasive. It takes a light touch of the tail; "
        "when it is worn through, glue on a new one cut from the spare leaf"))


def _strip_notes(layout: AircraftLayout, gear: GearGeometry) -> list[str]:
    """The tail-first touch told to the user (`tail_contact.tail_touch_note`), or why there is no wear strip; none
    without a boom. Information, never a fault."""
    if layout.boom_end_point is None:
        return []
    refused = strip_refusal_of(layout)
    if refused is not None:
        return [f"Tail wear strip: none on this kit, because {refused}"]
    point = tail_point_of(layout, "runway")
    assert point is not None
    return [tail_touch_note(landing_touch_deg(gear, point))]


def with_main_legs(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` on a runway aircraft with its main legs on the shopping list, the report on them and their
    note; any other kit as it is."""
    if layout.pod.is_round or sizing.launch_method != "runway":
        return kit
    whole = _whole(kit, components, settings)
    x_cg, z_cg = whole.cg_m[0], whole.cg_m[2]
    gear = gear_of(sizing, layout, x_cg, z_cg)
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
                        (leaf.wide_m, 2.0 * abs(main.y_m), gear.leg_height_m),
                        _words(leaf, sizing.mtow_kg, layout.pod.width_m))
    angle = overturn_deg(gear.contacts, x_cg, gear.leg_height_m + z_cg)  # `gear._cg_height_m`
    extras, notes = [bought], [_note(leaf, gear, angle), *_strip_notes(layout, gear)]
    contact = tail_point_of(layout, sizing.launch_method)
    if contact is not None and strip_refusal_of(layout) is None:
        extras += [_strip_part(contact, settings)]
    extras += [BoughtPart(SPARE_LEAF_LABEL, 0.0, (main.x_m, 0.0, 0.0), (0.0, 0.0, 0.0),
                          "spare leaf: one more of the main legs' leaves, its strips glued as the others")]
    if layout_spec(sizing.airframe_layout).tail in ("v", "inverted_v"):  # `propulsion_loop.VTAIL_FOLDING_BASIS`
        extras += [BoughtPart(SPARES_LABEL, 0.0, (layout.propeller.x_m, 0.0, layout.propeller.z_m), (0.0, 0.0, 0.0),
                              "spare propellers: two more of the folding propeller on this list")]
        notes += [VTAIL_PROP_NOTE]
    return dataclasses.replace(kit, extras=(*kit.extras, *extras), main_legs=MountReport(found, tuple(faults)),
                               notes=(*notes, *kit.notes))
