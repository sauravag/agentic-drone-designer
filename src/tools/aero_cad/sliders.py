"""The slider solver (moved out of `cad_packer`): battery and avionics bay slide along the pod until the static margin is
centred in the layout's band, in slots clear of every fixed part and, in a kit, of its structure (SRS 4.3)."""

from dataclasses import dataclass, replace
from typing import Final, Optional, Protocol, Sequence

import numpy as np
from scipy.optimize import minimize_scalar

from src.schemas.components import SelectedBOM
from src.schemas.fabrication import FabricationSettings
from src.schemas.state import AeroStabilityOutput, SizingOutput
from src.tools.aero_cad import components as parts
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.components import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.packing_errors import PackingSlotError
from src.tools.electrical import placement
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.kit_pod import fits_kit, seat_low
from src.tools.fabrication.kit_structure import Box3, clear_of_structure
from src.tools.sizing.layouts import StaticMarginBand

SLIDER_SCAN_POINTS: Final[int] = 400
TRAY_SCAN_POINTS: Final[int] = 80


@dataclass(frozen=True)
class _Balance:
    """Mass and x-moment of everything already placed, plus the SM reference."""

    static_mass: float
    static_moment: float
    x_np: float
    mac: float
    target: float  # static margin the sliders aim for

    def sm_error(self, extra_mass: float, extra_moment: float) -> float:
        x_cg: float = (self.static_moment + extra_moment) / (self.static_mass + extra_mass)
        return ((self.x_np - x_cg) / self.mac - self.target) ** 2


@dataclass(frozen=True)
class _KitRules:
    """Slot rules when the airframe is a kit: structure boxes to clear, former openings and crutch rails to fit
    (R23, R28)."""

    boxes: tuple[Box3, ...]
    settings: FabricationSettings


def _is_clear(item: PlacedComponent, obstacles: Sequence[PlacedComponent], layout: AircraftLayout,
              kit: Optional[_KitRules] = None) -> bool:
    """x-clear of every other component; with a kit, also clear of its structure and inside its former openings
    with crutch rails to spare (R28; this replaces the shell model's radial margin), else inside that margin."""
    gap = COMPONENT_GAP_M
    clear_x: bool = all(item.x_max + gap <= o.x_min or item.x_min >= o.x_max + gap for o in obstacles)
    if kit is None:
        return clear_x and parts.fits_section(item, layout)
    return clear_x and clear_of_structure(item, kit.boxes) and fits_kit(item, layout, kit.settings)


def _center_bounds(item: PlacedComponent, layout: AircraftLayout) -> tuple[float, float]:
    half: float = item.size_m[0] / 2
    lo, hi = COMPONENT_GAP_M + half, layout.fuselage_length_m - COMPONENT_GAP_M - half
    if hi <= lo:
        raise PackingSlotError(f"{item.name} ({item.size_m[0]:.2f} m) is longer than the fuselage")
    return lo, hi


def _clear_intervals(grid: np.ndarray, clear: np.ndarray) -> list[tuple[float, float]]:
    """Contiguous runs of free grid points as (first, last) positions."""
    intervals: list[tuple[float, float]] = []
    start: Optional[float] = None
    prev: float = float(grid[0])
    for x, ok in zip(grid, clear):
        if ok and start is None:
            start = float(x)
        if not ok and start is not None:
            intervals.append((start, prev))
            start = None
        prev = float(x)
    if start is not None:
        intervals.append((start, prev))
    return intervals


def _solve_slider(item: PlacedComponent, obstacles: Sequence[PlacedComponent], balance: _Balance,
                  layout: AircraftLayout, extra: tuple[float, float] = (0.0, 0.0),
                  kit: Optional[_KitRules] = None) -> float:
    """Centre x of `item` closest to the balance's target margin among free positions: scan for free intervals, then
    bounded Brent (`minimize_scalar`) inside each. `extra` = (mass, x-moment) of other placed sliders."""
    lo, hi = _center_bounds(item, layout)

    def err(x: float) -> float:
        return balance.sm_error(extra[0] + item.mass_kg, extra[1] + item.mass_kg * x)

    grid = np.linspace(lo, hi, SLIDER_SCAN_POINTS)
    free = np.array([_is_clear(item.at_x(float(x)), obstacles, layout, kit) for x in grid])
    intervals = _clear_intervals(grid, free)
    if not intervals:
        raise PackingSlotError(f"no free fuselage slot for the {item.name}")
    candidates = [a if b <= a else float(minimize_scalar(err, bounds=(a, b), method="bounded").x) for a, b in intervals]
    return min(candidates, key=err)


def _solve_battery_and_tray(battery: PlacedComponent, tray: PlacedComponent, obstacles: Sequence[PlacedComponent],
                            balance: _Balance, layout: AircraftLayout, kit: Optional[_KitRules] = None,
                            tray_cg_offset_m: float = 0.0,
                            battery_cg_offset_m: float = 0.0) -> tuple[PlacedComponent, PlacedComponent]:
    """Slide both independently: scan tray positions and, for each, solve the battery position. The tray's mass acts
    `tray_cg_offset_m` aft of its centre (the avionics bay's composite CG), the battery's `battery_cg_offset_m` (its
    group with an in-line power module)."""
    lo, hi = _center_bounds(tray, layout)
    best: Optional[tuple[float, PlacedComponent, PlacedComponent]] = None
    for x_tray in np.linspace(lo, hi, TRAY_SCAN_POINTS):
        placed_tray = tray.at_x(float(x_tray))
        if not _is_clear(placed_tray, obstacles, layout, kit):
            continue
        moment: float = tray.mass_kg * (float(x_tray) + tray_cg_offset_m) + battery.mass_kg * battery_cg_offset_m
        extra = (tray.mass_kg, moment)
        try:
            x_bat: float = _solve_slider(battery, [*obstacles, placed_tray], balance, layout, extra, kit)
        except PackingSlotError:
            continue
        error: float = balance.sm_error(extra[0] + battery.mass_kg, extra[1] + battery.mass_kg * x_bat)
        if best is None or error < best[0]:
            best = (error, battery.at_x(x_bat), placed_tray)
    if best is None:
        raise PackingSlotError(f"no free fuselage slots for the battery and {tray.name.replace('_', ' ')}")
    return best[1], best[2]


class Airframe(Protocol):
    """What the solver reads of the packer's airframe: its mass items, the structure in the way, and its kit."""

    @property
    def items(self) -> Sequence[mp.MassItem]: ...

    @property
    def boxes(self) -> tuple[Box3, ...]: ...

    @property
    def kit(self) -> Optional[Kit]: ...


def _sliders(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
             kit: Optional[_KitRules]) -> tuple[PlacedComponent, PlacedComponent]:
    """Battery and avionics bay on the axis, or seated as low as their former openings allow when the airframe is a
    kit."""
    battery, tray = parts.sliders(sizing, bom)
    if kit is None:
        return battery, tray
    return seat_low(battery, layout.pod, kit.settings), seat_low(tray, layout.pod, kit.settings)


def reaches_into_pod(item: PlacedComponent, layout: AircraftLayout) -> bool:
    """`item` stands within the pod's width and starts below its top (a GPS on its mast above the skin does not)."""
    _, y, z = item.center_m
    return abs(y) < layout.pod.width_m / 2 and z - item.size_m[2] / 2 < layout.pod.height_m / 2


def place_sliders(sizing: SizingOutput, bom: SelectedBOM, aero: AeroStabilityOutput, layout: AircraftLayout,
                   fixed: Sequence[PlacedComponent], airframe: Airframe, settings: FabricationSettings,
                   band: StaticMarginBand,
                   wiring: Sequence[mp.MassItem] = ()) -> tuple[PlacedComponent, PlacedComponent]:
    """Solve battery + bay for static margin against `airframe`'s mass, under its rules (kit or shell). Only fixed
    parts reaching into the pod's cross-section are slot obstacles (a GPS on its mast above the skin is not).
    `wiring`: routed runs held where an earlier solve routed them, replacing the estimate the bay carries."""
    static_items = [*airframe.items, *(c.mass_item() for c in fixed), *wiring]
    balance = _Balance(sum(i.mass_kg for i in static_items), sum(i.mass_kg * i.cg_m[0] for i in static_items),
                       aero.x_np_m, layout.wing.mac_m, band.target)
    booms = parts.boom_obstacles(layout)
    on_axis = [c for c in (*fixed, *booms) if reaches_into_pod(c, layout)]
    rules = None if airframe.kit is None else _KitRules(airframe.boxes, settings)
    bay = placement.avionics_bay(sizing, bom)
    battery, tray = _sliders(sizing, bom, layout, rules)
    offset: float = bay.cg_offset_m  # members at their own x (review M4)
    if wiring:  # the bay without its estimate: the members' moment about the centre is unchanged
        tray = replace(tray, mass_kg=tray.mass_kg - bay.wiring_kg)
        offset *= bay.envelope.mass_kg / tray.mass_kg
    return _solve_battery_and_tray(battery, tray, on_axis, balance, layout, rules, offset,
                                   placement.battery_group(sizing, bom).cg_offset_m)
