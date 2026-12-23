"""The EPP (foam wing) kit path (spec 6.5). `build_kit` dispatches here with one branch (ruling E2), so the built-up
path stays untouched.

Wing spar: exactly the spar sizing booked (its bonded inserts or root sleeve too: `build_kit.spar_tubes` cuts them,
`insert_notes` gives the build sheet's lines). Both build the selection's inputs with `epp_mass.wing_spar_inputs` from
the same numbers (the kit from the `SizingOutput`) and call the shared `structures.spar_tube.epp_wing_spar`: strength
with the aerodynamic torque (R24/R25, R30), the foam depth bound (telescoping down where a uniform tube does not fit
the outer panel) and the tube-alone stiffness checks (R43/R44). There is never a D-box on EPP; when no stock spar
passes, there is no kit, with the reason. The joint, insertion (R14) and anti-rotation pin (R31) are the kit's, as
for a built-up wing: the plywood root rib stays at the joint and carries the pin and bolt; it is the panel's only rib.
The selection runs at the kit pod's own joint (where the spar meets the skin of the pod as built, which the kit may
widen past sizing's diameter to fit the components): the same rule, the pod's real geometry.

Tail spars: exactly what sizing booked, `structures.spar_tube.epp_tail_spar` per panel from the `SizingOutput` (the
larger of R35 and the CS-VLA 425/443 tail gust, with the foam depth bound, telescoping), not the rib-based tail spar
sizing.

Foam checks (`foam_checks`, spec 6.6) run on the finished foam parts in `epp_foam`; a failure refuses the kit.

The blended root (`aero_cad.root_blend`, the user's 2026-12-17 lever order): the spar is selected on the blended foam
envelope (`kit_wing_spar_inputs` carries the scale), and the layout carries it to the geometry, so the foam panels are
lofted on the section of each station (`foam_parts`), the root rib is cut at the joint's section (`wing_parts`), and
sizing books the foam they hold (`epp_mass.epp_wing_foam_mass_kg`).

Foam surfaces (`foam_parts`): no ribs (bar the root rib), LE/TE stock, film or D-box; the wing's only ply parts are
the root rib, its pin boss and nut plates (the servo sits in a foam pocket, not on a plate), the tails' the fin
mount and the V-tail root block.
"""
import dataclasses
from typing import Final, Mapping, Optional, Sequence

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.requirements import EPP_WING
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout
from src.tools.fabrication import foam_checks, spar_inserts
from src.tools.fabrication.foam_parts import foam_blocks, foam_panels
from src.tools.fabrication.kit import FoamPart, KitPart, TubePart
from src.tools.fabrication.pin_station import place_pin
from src.tools.fabrication.structure_checks import flutter_altitude_m
from src.tools.fabrication.tubes import KitUnavailable, SparPlan, SparSegment
from src.tools.fabrication.wing_parts import SERVO_PLATE_LABELS, socket_axis_m
from src.tools.sizing.epp_mass import (BlockSizes, EppFoam, airfoil_thickness_ratio, epp_block_mass_kg, epp_block_sizes,
                                      sizing_pad_end_m, tail_panel_inputs, wing_spar_inputs)
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.layouts import TRACTOR_PROPELLER, layout_spec
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.wing_seat import wing_joint_y_m
from src.tools.structures.foam_impact import flat_runner_length_m, runner_line
from src.tools.structures.gust_loads import wing_gust_basis
from src.tools.structures.spar_tube import (WingSpar, WingSparInputs, epp_tail_search_text, epp_tail_spar,
                                            epp_wing_spar, spar_insert_notes, wing_spar_mass_kg)
from src.units import MM_PER_M

TailSparMembers = dict[str, tuple[SparSegment, ...]]  # each tail surface's panel spar members, by surface name
RERUN_HINT: Final[str] = "re-run it to build a kit"
JOINT_MATCH_TOL_M: Final[float] = 1e-6  # the kit's spar joint is sizing's within this
G_PER_KG: Final[float] = 1e3
BLOCK_MATCH_TOL_M: Final[float] = 1e-6  # a built block size is sizing's within this


def is_epp(sizing: SizingOutput) -> bool:
    return sizing.wing_material == EPP_WING


def kit_wing_spar_inputs(sizing: SizingOutput, settings: FabricationSettings) -> WingSparInputs:
    """The spar-selection inputs of a sized design, built as sizing built them (so the selection is the same)."""
    if sizing.v_cruise_ms is None:
        raise KitUnavailable(f"the design has no cruise speed (it predates the wing stiffness checks); {RERUN_HINT}")
    return wing_spar_inputs(sizing.mtow_kg, sizing.wing_area_m2, sizing.wingspan_m, sizing.aspect_ratio,
                            sized_pod(sizing), sizing.v_cruise_ms, sizing.airfoil,
                            v_stall_ms=sizing.v_stall_ms, v_loiter_ms=sizing.v_loiter_ms, settings=settings,
                            root_thickness_scale=sizing.root_thickness_scale, gust_rating_ms=sizing.gust_rating_ms,
                            altitude_m=flutter_altitude_m(sizing))


def layout_joint_y_m(layout: AircraftLayout) -> float:
    """Where the spar leaves the pod in the layout (`wing_seat.wing_joint_y_m` at the socket's station): both kits'."""
    return wing_joint_y_m(layout.pod.section_at(socket_axis_m(layout, 0.0)[0]), layout.pod)


def layout_wing_spar(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings, *,
                     require_flutter: bool = True) -> WingSpar:
    """The EPP wing's spar at the layout's joint, before its pin has a station; it does not depend on the wing's
    height in a flat pod."""
    wing = dataclasses.replace(kit_wing_spar_inputs(sizing, settings), joint_y_m=layout_joint_y_m(layout),
                               pod_width_m=layout.pod.width_m)
    try:
        return epp_wing_spar(wing, settings, insertion=True, require_flutter=require_flutter)
    except SparTubeError as exc:
        raise KitUnavailable(f"EPP wing: {exc}") from exc


def epp_spar_plan(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings, *,
                  require_flutter: bool = True) -> SparPlan:
    """The EPP wing spar plan at the layout's joint: the shared selection's members and socket with the tube-alone
    stiffness report (no D-box), chosen among the roots that also pass the R14 insertion there (K-36), the R31 pin at
    the first chord station the root rib takes (K-40), and the plywood root rib as the only rib station. Refused
    readably (`KitUnavailable`, naming the check) when no stock spar passes. `require_flutter`: as
    `structures.spar_tube.epp_wing_spar` (a gated flutter shortfall takes a stiffer root, else is reported)."""
    spar = layout_wing_spar(sizing, layout, settings, require_flutter=require_flutter)
    plan = dataclasses.replace(spar.plan, rib_stations_m=(layout_joint_y_m(layout),))
    return place_pin(plan, spar.root_torque_nm, layout, load_airfoil(layout.airfoil), settings)  # K-40 station


def spar_mass_kg(spar: SparPlan, settings: FabricationSettings) -> float:
    """Carbon mass of the kit's EPP wing spar plan as cut (both panels' members and sockets). It equals what sizing
    booked when the kit's pod joint is sizing's; a widened pod moves the joint (`spar_note`)."""
    return wing_spar_mass_kg(spar, settings)


def insert_notes(spar: SparPlan, settings: FabricationSettings,
                 cut_lengths: Optional[spar_inserts.CutLengths] = None) -> tuple[str, ...]:
    """The EPP spar's build-sheet insert lines: the bonding lines (`spar_inserts.insert_notes`, at the kit's
    `cut_lengths`), then the spar's own notes (`spar_tube.spar_insert_notes`: the root's insertion, "(tight)" when it
    is, and each outer member's inserts). Empty without an insert or sleeve."""
    return spar_inserts.insert_notes(spar, cut_lengths=cut_lengths, spar_notes=spar_insert_notes(spar, settings))


def _stock_of(plan: SparPlan) -> tuple[object, ...]:
    """The tubes a spar plan cuts: its members, then its socket."""
    return (*(segment.tube for segment in plan.segments), plan.socket)


def _default_reselection(booked_wing: WingSparInputs, spar: SparPlan) -> Optional[str]:
    """Why the kit's spar is not the one sizing's rule selects at the kit's joint; None when they agree. The kit's
    settings may select other tubes than the defaults (or the default stock may build no spar there at all: custom
    stock at a widened pod's joint), or (review M6) the root sizing's rule takes there, which does not check the R14
    insertion, fails it, so the kit takes another."""
    at_joint_wing = dataclasses.replace(booked_wing, joint_y_m=spar.joint_y_m)
    try:
        at_joint = epp_wing_spar(at_joint_wing, DEFAULT_FABRICATION, insertion=True)
    except SparTubeError:
        return "selected with the kit's fabrication settings: the default stock builds no spar at this joint"
    if _stock_of(spar) != _stock_of(at_joint.plan):
        return "selected with the kit's fabrication settings, not the defaults sizing booked it with"
    if _stock_of(epp_wing_spar(at_joint_wing, DEFAULT_FABRICATION).plan) != _stock_of(spar):
        return "reselected: the root sizing's rule takes at this joint fails the R14 insertion there"
    return None


def spar_note(sizing: SizingOutput, spar: SparPlan, settings: FabricationSettings) -> tuple[str, ...]:
    """A build-sheet note when the kit's spar is not the one sizing booked (sizing selects it with
    DEFAULT_FABRICATION at its own pod's joint): the kit widened the pod, so the joint (and the selection run there)
    moved, or the kit's fabrication settings (stock, carbon, loads) select other tubes at the joint. None when
    neither."""
    booked_wing = kit_wing_spar_inputs(sizing, DEFAULT_FABRICATION)
    moved = abs(spar.joint_y_m - booked_wing.joint_y_m) > JOINT_MATCH_TOL_M
    reselection = _default_reselection(booked_wing, spar)
    if not moved and reselection is None:
        return ()
    causes = []
    if moved:
        causes.append(f"built at the kit pod's joint (y = {spar.joint_y_m * MM_PER_M:.1f} mm), not sizing's "
                      f"(y = {booked_wing.joint_y_m * MM_PER_M:.1f} mm): the pod was widened for the components")
    if reselection is not None:
        causes.append(reselection)
    booked_kg = epp_wing_spar(booked_wing, DEFAULT_FABRICATION).mass_kg(DEFAULT_FABRICATION)
    delta_g = (spar_mass_kg(spar, settings) - booked_kg) * G_PER_KG
    return (f"EPP wing spar {'; '.join(causes)}; the spar as cut is {delta_g:+.0f} g against what sizing booked",)


def booked_block_sizes(sizing: SizingOutput) -> BlockSizes:
    """The belly pad and nose block sizing booked (its analytic pod, the default block settings)."""
    pad_end = sizing_pad_end_m(sizing.fuselage_length_m, sizing.wing_area_m2, sizing.wingspan_m)
    return epp_block_sizes(sizing.mtow_kg, sized_pod(sizing), pad_end,
                           kit_epp_foam(sizing))


def _block_settings(settings: FabricationSettings) -> tuple[float, float, float]:
    return settings.epp_belly_pad_thickness_m, settings.epp_nose_block_length_m, settings.epp_block_crush_allow_pa


def booked_blocks_kg(sizing: SizingOutput) -> float:
    """What sizing booked for the belly pad and the nose block."""
    pad_end = sizing_pad_end_m(sizing.fuselage_length_m, sizing.wing_area_m2, sizing.wingspan_m)
    return epp_block_mass_kg(sizing.mtow_kg, sized_pod(sizing), pad_end, kit_epp_foam(sizing))


def block_note(sizing: SizingOutput, pad_m: float, nose_m: float, settings: FabricationSettings) -> tuple[str, ...]:
    """A build-sheet note when the blocks as built (`pad_m` thick, `nose_m` long) are not the sizes sizing booked:
    by the kit's block settings (minimums, crush allowable) when they are not the defaults, else by the kit pod's
    own geometry. None when both agree."""
    booked = booked_block_sizes(sizing)
    if (abs(pad_m - booked.pad_thickness_m) <= BLOCK_MATCH_TOL_M
            and abs(nose_m - booked.nose_length_m) <= BLOCK_MATCH_TOL_M):
        return ()
    by_settings = _block_settings(settings) != _block_settings(DEFAULT_FABRICATION)
    cause = "the kit's block settings" if by_settings else "the kit pod's own geometry"
    return (f"EPP foam blocks sized with {cause}: belly pad {pad_m * MM_PER_M:.1f} mm, nose block "
            f"{nose_m * MM_PER_M:.0f} mm as built, against {booked.pad_thickness_m * MM_PER_M:.1f} mm and "
            f"{booked.nose_length_m * MM_PER_M:.0f} mm in the foam_blocks mass sizing booked",)


def kit_epp_foam(sizing: SizingOutput) -> EppFoam:
    """The foam inputs sizing used, from its output (the densities it carries, the airfoils' t/c, its speeds, the
    root thickness scale of the wing spar's foam envelope and the flutter altitude, `flutter_altitude_m`)."""
    panel, block = sizing.epp_panel_density_kg_m3, sizing.epp_block_density_kg_m3
    if panel is None or block is None or sizing.v_cruise_ms is None:
        raise KitUnavailable(f"the EPP design does not carry the foam densities and speeds it was sized with; "
                             f"{RERUN_HINT}")
    return EppFoam(panel, block, airfoil_thickness_ratio(sizing.airfoil), airfoil_thickness_ratio(TAIL_AIRFOIL_NAME),
                   v_cruise_ms=sizing.v_cruise_ms, v_stall_ms=sizing.v_stall_ms, v_loiter_ms=sizing.v_loiter_ms,
                   wing_airfoil=sizing.airfoil, v_stall_takeoff_ms=sizing.v_stall_takeoff_ms,
                   is_pusher=layout_spec(sizing.airframe_layout).propeller != TRACTOR_PROPELLER,
                   root_thickness_scale=sizing.root_thickness_scale, service_ceiling_m=flutter_altitude_m(sizing))


def epp_tail_spars(sizing: SizingOutput, settings: FabricationSettings) -> TailSparMembers:
    """Each tail surface's panel spar members (stations from its root line), as sizing booked them; a readable
    no-kit naming the surface when no stock spar fits its foam."""
    foam = kit_epp_foam(sizing)  # refuses a record without a cruise speed, which the gust basis needs
    wing = wing_gust_basis(sizing)
    spars: TailSparMembers = {}
    for surface in sizing.tail_surfaces:
        try:
            spars[surface.name] = epp_tail_spar(tail_panel_inputs(surface, foam, wing, settings), settings)
        except SparTubeError as exc:
            raise KitUnavailable(f"EPP tail ({surface.name}): {exc}") from exc
    return spars


def epp_tail_flutter_tried(sizing: SizingOutput, settings: FabricationSettings,
                           members: Mapping[str, Sequence[SparSegment]], surface_name: str) -> str:
    """What `epp_tail_spars`' flutter search did for `surface_name` (`spar_tube.epp_tail_search_text`), on the panel
    inputs sizing chose its spar from."""
    surface = next(s for s in sizing.tail_surfaces if s.name == surface_name)
    inputs = tail_panel_inputs(surface, kit_epp_foam(sizing), wing_gust_basis(sizing), settings)
    return epp_tail_search_text(members[surface_name], inputs, settings)


def root_rib_parts(wing_parts: Sequence[KitPart]) -> tuple[KitPart, ...]:
    """The wing's ply parts on an EPP wing (its rib stations are the root rib's alone): the root rib, its pin boss
    and nut plates; the servo plates go (the servos sit in foam pockets)."""
    return tuple(p for p in wing_parts if p.label not in SERVO_PLATE_LABELS)


def runners_x_m(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> tuple[float, float]:
    """Where a flat pod's runners stand along the pod."""
    length = flat_runner_length_m(sizing.mtow_kg, settings.epp_block_crush_allow_pa)
    (start, _), (end, _) = runner_line(layout.pod, length, settings.epp_belly_pad_thickness_m)
    return start, end


def epp_foam(sizing: SizingOutput, layout: AircraftLayout, airfoils: tuple[AirfoilShape, AirfoilShape],
             spar: SparPlan, tail_members: Mapping[str, Sequence[SparSegment]], parts: Sequence[KitPart],
             tubes: Sequence[TubePart], components: Sequence[PlacedComponent],
             settings: FabricationSettings) -> tuple[tuple[FoamPart, ...], tuple[str, ...]]:
    """The foam parts of an EPP kit: panels and control surfaces at the panel density, nose block and belly pad at
    the block density (the densities sizing used), the pad thickness and nose length stepped up from the settings'
    minimums until their impact checks pass (`foam_checks.pad_thickness_m`, `foam_checks.nose_failure`). `airfoils`
    are the wing's and the tail's; `tail_members` the tail spars `epp_tail_spars` gave (the ones the kit placed). The
    foam checks (spec 6.6: channel crush, bonded length, belly pad and nose block energy, belly-landing clearance)
    run on them: the first failure is a readable no-kit. Returns the parts and the build-sheet notes (the tightest
    belly-landing margin, `foam_checks.belly_margin_note`, and `block_note`)."""
    foam = kit_epp_foam(sizing)
    panels = foam_panels(layout, *airfoils, spar, tail_members, parts, tubes, foam.panel_density_kg_m3, settings)
    hanging = foam_checks.hanging_behind(layout, parts, tubes, components, settings)
    thickness = foam_checks.pad_thickness_m(sizing, layout, components, settings, hanging)
    runners = None if layout.pod.is_round else runners_x_m(sizing, layout, settings)
    blocks = foam_blocks(layout, components, parts, tubes, foam.block_density_kg_m3, settings, thickness,
                         foam_checks.nose_failure(sizing, settings), runners)
    parts_out = (*panels, *blocks)
    report = foam_checks.check_foam(sizing, layout, spar, tail_members, parts_out, components, thickness, settings,
                                   hanging)
    notes = (foam_checks.belly_margin_note(report),
             *block_note(sizing, report.pad_thickness_m, report.nose_length_m, settings))
    return parts_out, notes
