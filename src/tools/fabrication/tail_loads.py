"""What a tail panel's joint with a flat pod's boom has to carry beyond the panel's lift, and which spars it can be made
with (SI). `tail_spars` chooses by it, `tail_hold` checks the joint as cut."""

import math
from typing import Callable, Final

import numpy as np

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import TAIL_CONTROL_CHORD_FRACTION, TAIL_CONTROL_ETA, AircraftLayout, PlacedTailSurface
from src.tools.fabrication.foam_checks import DEFAULT_TAIL_DEFLECTION_RAD, TAIL_MAX_DEFLECTION_RAD
from src.tools.fabrication.tail_boom import tail_panel_load_n
from src.tools.fabrication.tubes import FIT_EPS_M, design_gust_cases, flight_dynamic_pressure_pa
from src.tools.fabrication.tail_parts import panel_planform
from src.tools.fabrication.wing_stiffness import flap_derivatives

SECTION_SLOPE: Final[float] = 2.0 * math.pi  # a thin section's lift for a radian, as `foam_checks` has it
STRIPS: Final[int] = 200
OFF_LINE_M: Final[float] = 0.010
OFF_LINE_BASIS: Final[str] = (
    "chosen, 2026-12-25: what a spar moves off its line at most so that all of them find a place in the boom and leave "
    "their servos room (`tail_joint`). A small tail far back needs the most: 9.1 mm on g1 with an arm of 5 chords")


def control_twist_nm(sizing: SizingOutput, surface: PlacedTailSurface, settings: FabricationSettings) -> float:
    """How hard one panel's control surface at its stop turns the panel, at the highest dynamic pressure the kit is
    checked at, by thin-aerofoil theory. The tail's section is symmetric: it has no moment of its own."""
    plan = panel_planform(surface)
    q = max([flight_dynamic_pressure_pa(sizing, settings), *(case.q_pa for case in design_gust_cases(sizing))])
    _, slope = flap_derivatives(TAIL_CONTROL_CHORD_FRACTION, SECTION_SLOPE)
    stop = TAIL_MAX_DEFLECTION_RAD.get(surface.control, DEFAULT_TAIL_DEFLECTION_RAD)
    a, b = (eta * plan.semi_span_m for eta in TAIL_CONTROL_ETA)
    chords = np.array([plan.chord_at(float(s)) for s in a + (b - a) * (np.arange(STRIPS) + 0.5) / STRIPS])
    return q * abs(slope) * stop * float(np.sum(chords**2)) * (b - a) / STRIPS


def glue_ratio(od_m: float, twist_nm: float, sheet_m: float, settings: FabricationSettings) -> float:
    """The glue round a spar in the root rib and its plate, `sheet_m` together, over what it or the plywood holds."""
    holds = min(settings.epoxy_lap_shear_pa, settings.ply_shear_allow_pa)
    return twist_nm / (0.5 * math.pi * od_m**2 * sheet_m) / holds


def can_be_joined(sizing: SizingOutput, layout: AircraftLayout, surface: PlacedTailSurface,
                  settings: FabricationSettings) -> Callable[[TubeStock], bool]:
    """Whether a stock tube or rod can be the panel's spar through the boom: thick enough for its glue in the root, and
    solid or with a stock rod for its bore. Any will do on a round pod."""
    if layout.pod.is_round or layout.tail_boom is None:
        return lambda tube: True
    twist = (control_twist_nm(sizing, surface, settings)
             + OFF_LINE_M * tail_panel_load_n(sizing, layout, surface, settings))
    sheet = settings.sheet_for("rib").thickness_m + settings.sheet_for("plate").thickness_m

    def accept(tube: TubeStock) -> bool:
        is_filled = tube.id_m <= 0.0 or any(abs(rod - tube.id_m) <= FIT_EPS_M for rod in settings.rods_m)
        return is_filled and settings.safety_factor * glue_ratio(tube.od_m, twist, sheet, settings) <= 1.0
    return accept
