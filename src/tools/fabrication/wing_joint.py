"""The wing's joint settled on a flat pod: the sleeve, its wrap, the boss and the wood the sleeve needs over it (SI).

The height of the wing's tubes follows from their sleeve and from the wood over it (`sizing/wing_seat`), while the kit
chooses the spar, and with it the sleeve, on a wing at that height. `settled_joint` goes round that loop: it keeps the
larger figure of two rounds, and the tube stock is finite. Only the boss is always the last round's: it raises the tubes
by the wood it adds, so one that the plates no longer have may not count. A loop that does not end is refused.
"""

import dataclasses
from typing import Final

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.clearances import MIN_WEB_M
from src.tools.fabrication import epp_kit
from src.tools.fabrication.fuselage_parts import wing_box_mount
from src.tools.fabrication.overwrap import size_overwrap
from src.tools.fabrication.flat_wing_box import wood_over_m
from src.tools.fabrication.spar_choice import kit_spar_plan, wing_spar_choice
from src.tools.fabrication.tubes import WRAP_SIDES, KitUnavailable, SparPlan
from src.tools.fabrication.wing_box_bosses import SOCKET_BOSS_WIDTH_M
from src.tools.fabrication.wing_joint_loads import joint_cases
from src.tools.sizing.pod_record import joint_record_of
from src.tools.sizing.wing_seat import HOLE_ALLOWANCE_M, WingJoint, tube_depth_m
from src.units import MM_PER_M

MAX_ROUNDS: Final[int] = 10  # the references need 3 at most


def _joint_of(spar: SparPlan, wood_m: float, settings: FabricationSettings) -> WingJoint:
    """The joint of `spar`. A flat pod's side plates always have a boss: the fore tab's second sheet (`flat_box`)."""
    wrap = size_overwrap(spar.centre_moment_nm, spar.socket, 0.0, settings, fit=False)  # its fit sets the pod's width
    return WingJoint(socket_od_m=spar.socket.od_m, wrap_length_m=WRAP_SIDES * wrap.lap_m,
                     boss_m=settings.sheet_for("plate").thickness_m, wood_over_m=wood_m)


def _strength_spar(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> SparPlan:
    """The spar by its strength, which does not depend on the wing's height in a flat pod."""
    if epp_kit.is_epp(sizing):
        return epp_kit.layout_wing_spar(sizing, layout, settings).plan
    return kit_spar_plan(sizing, layout, load_airfoil(layout.airfoil), settings, strict_pin=False)


def seated_layout(sizing: SizingOutput, layout: AircraftLayout, joint: WingJoint) -> AircraftLayout:
    """`layout` with the wing, and what hangs on it, at the height `joint` gives."""
    return layout_from_sizing(sizing.model_copy(update={"wing_joint": joint_record_of(joint)}), layout.wing_station,
                              layout.pod, layout.propeller.diameter_m)


def _kit_joint(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> WingJoint:
    """The joint of the spar the kit chooses on `layout`, whose side plates give the wood over the sleeve."""
    spar = wing_spar_choice(sizing, layout, load_airfoil(layout.airfoil), settings, strict_pin=False,
                            fit_overwrap=False)
    mount = wing_box_mount(layout, spar, settings)
    _check_hole_allowance(mount.holes.socket.diameter_m - spar.socket.od_m, settings)
    return _joint_of(spar, wood_over_m(joint_cases(sizing, layout, spar, settings), mount, settings), settings)


def _check_hole_allowance(over_m: float, settings: FabricationSettings) -> None:
    """Refuses a sleeve's hole that is larger than the tubes' height counts with (`wing_seat.HOLE_ALLOWANCE_M`)."""
    if over_m > HOLE_ALLOWANCE_M:
        raise KitUnavailable(f"a fit clearance of {settings.fit_clearance_m * MM_PER_M:.2g} mm drills the sleeve's "
                             f"hole {over_m * MM_PER_M:.2f} mm over its tube; the height of the wing's tubes allows "
                             f"for {HOLE_ALLOWANCE_M * MM_PER_M:.1f} mm")


def _check_above_crutch(layout: AircraftLayout, joint: WingJoint, settings: FabricationSettings) -> None:
    """Refuses a pod too low for its joint before a spar is chosen on it: the choice would only name its last tube.
    `wing_box_mount` has the same rule on the plates as cut, `check_skirt_clears_crutch` on their bosses."""
    pod = layout.pod
    if pod.is_round:
        return
    # at the plates: without the dihedral's rise from the centreline
    axis_m = 0.5 * pod.height_m - tube_depth_m(pod, joint.socket_od_m, 0.0, joint.wood_over_m, joint.boss_m)
    under_m, part = (SOCKET_BOSS_WIDTH_M, "bosses") if joint.boss_m > 0.0 else (MIN_WEB_M, "plates")
    bottom_m = axis_m - 0.5 * (joint.socket_od_m + HOLE_ALLOWANCE_M) - under_m
    if bottom_m <= 0.5 * settings.sheet_for("crutch").thickness_m:
        raise KitUnavailable(f"the wing-box {part} would reach down to the crutch: a pod "
                             f"{pod.height_m * MM_PER_M:.0f} mm high has no room for the "
                             f"{joint.socket_od_m * MM_PER_M:.0f} mm sleeve of the wing's spar", grows="height")


def _next_joint(joint: WingJoint, found: WingJoint) -> WingJoint:
    """The larger of each size, with the boss of the round that was just `found` (module docstring). The wrap is so an
    upper bound over every round's spar, the strength-only one included, which the spar choice may pass over: the kit's
    choice depends on the pod's width, and a wrap taken from the last round alone sends the pod search between two
    answers (rb-faults (f): on g1 the bound is the 14 mm sleeve's 82.0 mm, five layers; on its 110 mm pod the kit cuts
    64.8 mm on a 16 mm sleeve with four)."""
    larger = WingJoint(*map(max, dataclasses.astuple(joint), dataclasses.astuple(found)))
    return dataclasses.replace(larger, boss_m=found.boss_m)


def settled_joint(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> WingJoint:
    """The joint of the kit's own spar on `layout`'s pod and station, with the wing at the height that joint gives. The
    wrap's fit between the plates is left to the caller: it sets the pod's width (`wing_seat.least_pod_width_m`). Its
    wrap length is the largest over its rounds' spars (`_next_joint`), not over every spar the kit may choose on the
    pod it gives; a narrower pod may also build with the kit's own fit-checked spar choice.
    `KitUnavailable` in words when no spar builds there, or when the tubes stand so low that the side plates reach the
    crutch."""
    joint = _joint_of(_strength_spar(sizing, layout, settings), MIN_WEB_M, settings)
    for _ in range(MAX_ROUNDS):
        _check_above_crutch(layout, joint, settings)
        following = _next_joint(joint, _kit_joint(sizing, seated_layout(sizing, layout, joint), settings))
        if following == joint:
            return joint
        joint = following
    raise KitUnavailable(f"the wing's joint does not settle in {MAX_ROUNDS} rounds; the last one: {joint}")
