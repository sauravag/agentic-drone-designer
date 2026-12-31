"""R35 tail spars for the built-up kit: each tail surface's one stock tube, sized at its panel's root.

Moved out of `wing_parts` (Task 10 fix round 1, a pure move): each surface takes the lightest stock tube or rod that
carries its root moment (`tail_spar_loads`), fits the root's usable depth and, where its panel is gated, closes its
TN 4197 flutter requirement (`structure_checks.tail_flutter_accept`); when none closes it, the lightest passing
strength (the shortfall is reported, never refused), and `tail_flutter_tried` says what that search tried for the
critic's flutter gate (Task 11 fix round 1). The ribs that carry it are `tail_parts.tail_ribs`.
"""

import math
from typing import Callable, Mapping, Optional

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import AirfoilShape, load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME, AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.structure import SPAR_CHORD_STATION
from src.tools.fabrication.structure_checks import tail_flutter_accept, tail_panel_geometry, tail_tube_flutter
from src.tools.fabrication.surface_holes import line_lean
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tail_loads import can_be_joined
from src.tools.fabrication.tubes import (KitUnavailable, elliptic_root_moment_nm, passing_stock, smallest_passing,
                                         tail_boom_tube)
from src.tools.fabrication.tail_parts import TailSpars, has_root_block, panel_planform, panel_start_m
from src.tools.fabrication.wing_parts import spar_depth_at
from src.tools.structures import flutter
from src.tools.structures.flutter import flutter_text
from src.units import MM_PER_M

__all__ = ["TailSparLoads", "TailSpars", "tail_flutter_tried", "tail_spar_loads", "tail_spar_tubes"]

TailSparLoads = Mapping[str, float]  # bending moment at each surface's panel spar root (N m), by surface name


def tail_spar_loads(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> TailSparLoads:
    """Each panel lifts its design load (`tail_panel_load_n`: the larger of R35's q_max S_panel CL_max and its gust
    load; half of a mirrored surface, all of a fin), elliptically along it; the spar's moment is taken where it
    starts (`panel_start_m`), or on a flat pod where the boom's wall holds it."""
    boom = layout.tail_boom
    is_through = boom is not None and not layout.pod.is_round

    def held_m(surface: PlacedTailSurface) -> float:
        return 0.5 * tail_boom_tube(boom, settings).od_m if is_through else panel_start_m(layout, surface, settings)

    def longer(surface: PlacedTailSurface) -> float:  # a spar that slants is bent by the way along it
        lean = line_lean(panel_planform(surface), load_airfoil(TAIL_AIRFOIL_NAME), SPAR_CHORD_STATION)
        return math.hypot(1.0, lean) if is_through else 1.0
    return {t.name: elliptic_root_moment_nm(tail_panel_load_n(sizing, layout, t, settings), t.planform.semi_span_m,
                                            held_m(t)) * longer(t)
            for t in layout.tail_surfaces}


def _surface_wording(surface: PlacedTailSurface) -> tuple[str, str]:
    """(surface, station) names for messages."""
    if not surface.planform.is_symmetric:
        return "fin", "height"
    return ("V-tail", "s") if has_root_block(surface) else ("horizontal tail", "y")


def _tail_spar_tube(surface: PlacedTailSurface, root_m: float, moment_nm: float, airfoil: AirfoilShape,
                    settings: FabricationSettings, flutter_ok: Callable[[TubeStock], bool]) -> TubeStock:
    """The lightest stock tube or rod that carries `moment_nm` at the root, fits the root's usable depth and closes
    the flutter requirement (`flutter_ok`); when none closes it, the lightest passing strength (the shortfall is
    reported by the structure checks, never refused)."""
    depth = _root_depth_m(surface, root_m, airfoil, settings)
    cases = ((moment_nm, 0.0),)
    tube = smallest_passing(cases, depth, settings, flutter_ok) or smallest_passing(cases, depth, settings)
    if tube is None:
        name, station = _surface_wording(surface)
        raise KitUnavailable(
            f"tail spar: no stock tube or rod carries the {name} load ({moment_nm:.1f} N·m) within its "
            f"{depth * 1e3:.1f} mm root depth at {station} = {root_m:.3f} m"
        )
    return tube


def _root_depth_m(surface: PlacedTailSurface, root_m: float, airfoil: AirfoilShape,
                  settings: FabricationSettings) -> float:
    return spar_depth_at(panel_planform(surface), airfoil, settings, root_doubler_m=None)(root_m)


def _stock_label(tube: TubeStock) -> str:
    od, bore = tube.od_m * MM_PER_M, tube.id_m * MM_PER_M
    return f"{od:g}x{bore:g} mm tube" if tube.id_m > 0.0 else f"{od:g} mm rod"


def tail_flutter_tried(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                       settings: FabricationSettings, surface_name: str) -> Optional[str]:
    """What `tail_spar_tubes`' flutter search tried on `surface_name`, when it ran (the panel is gated, decided on
    the same panel as `tail_flutter_accept`) and no tube closed it: every stock tube or rod that carries the load and
    fits the root depth, and the highest estimate among those that reach the
    50 % station. None when no search ran or one tube closed it."""
    surface = next(t for t in layout.tail_surfaces if t.name == surface_name)
    if not flutter.in_calibrated_range(tail_panel_geometry(layout, surface, airfoil, settings)):
        return None
    root_m = panel_start_m(layout, surface, settings)
    depth = _root_depth_m(surface, root_m, airfoil, settings)
    tried = passing_stock(((tail_spar_loads(sizing, layout, settings)[surface_name], 0.0),), depth, settings)
    estimates = [(t, tail_tube_flutter(sizing, layout, surface, t, airfoil, settings)) for t in tried]
    if not tried or any(e is not None and e.passes for _, e in estimates):
        return None
    assessed = [(t, e) for t, e in estimates if e is not None]
    if assessed:
        tube, best = max(assessed, key=lambda pair: pair[1].flutter_speed_ms)
        best_text = f"the highest estimate is {flutter_text(best)} with the {_stock_label(tube)}"
    else:
        best_text = "none runs out past the panel's 50 % station"
    return (f"the tail spar choice tried every stock tube or rod that carries its load and fits its "
            f"{depth * MM_PER_M:.1f} mm root depth ({', '.join(_stock_label(t) for t in tried)}); none closes it; "
            f"{best_text}")


def tail_spar_tubes(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape,
                    settings: FabricationSettings) -> TailSpars:
    """R35: each tail surface's panel spar, strength-sized at its root (`tail_spar_loads`) and, where its panel is
    gated, stiff enough for flutter (`structure_checks.tail_flutter_accept`, Task 10). A spar runs out to where the
    depth stops admitting it (`_tail_surface_ribs`); the moment falls outboard, so the root check covers it. On a flat
    pod the spar goes through the boom: it is bent where the boom's wall holds it, and its joint has to be possible
    (`tail_loads.can_be_joined`)."""
    loads = tail_spar_loads(sizing, layout, settings)

    def accept(surface: PlacedTailSurface) -> Callable[[TubeStock], bool]:
        flutter_ok = tail_flutter_accept(sizing, layout, surface, airfoil, settings)
        joined = can_be_joined(sizing, layout, surface, settings)
        return lambda tube: joined(tube) and flutter_ok(tube)
    return {t.name: _tail_spar_tube(t, panel_start_m(layout, t, settings), loads[t.name], airfoil, settings, accept(t))
            for t in layout.tail_surfaces}
