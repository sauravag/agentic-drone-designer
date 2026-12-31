"""Belly windows for the laser-cut kit (frame convention: see `kit.py`).

The kit has no belly panel: an internal payload that looks out of the pod (`PlacedComponent.has_window`) does so
through parts that already exist.
- Its tray `P-<name>` is the window frame: the aperture is the component's x/y footprint less WINDOW_LEDGE_M each
  side, about the component centre, and the sensor rests on the ledge left round it (`fittings._tray`).
- A zero-mass view column `<name>_view` (not internal) runs under the aperture from the part's bottom face to
  VIEW_COLUMN_REACH_M below the skin plus the thickest belly pad (`pad_cap_m`), so the existing opening rules notch
  the lower half-formers and an EPP belly pad in its path is cut through. The pad's energy check counts the hole
  (`foam_checks.pad_result`).
- The fuselage cover loses the window: its area drops by the aperture's flat area. That flat projection is smaller
  than the curved patch the cut really removes, so the cover mass stays conservative.
- A stringer crossing the window (below the axis, its y at the window's mid-x within half_width + side/2) is split
  into `<label>a` (start to x0) and `<label>b` (x1 to end) along its straight segment; a piece with no length is
  left out (the window may start ahead of the first former after the firewall, where the stringers start), and a
  stringer wholly inside the window is dropped. A stringer over the top of the pod at the same |y| is not in the
  window's way and stays whole. Every rule measures y from the window's own centre `y_m` (the component's).
- The build sheet carries one note per window (`window_note`). Window mounting and the stringer load path round the
  cut are not checked.
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Sequence

from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication.kit import CoverSurface, LinearStock, Vec3
from src.tools.fabrication.tubes import MIN_WEB_M, KitUnavailable
from src.tools.structures.foam_impact import PAD_MAX_THICKNESS_M

__all__ = ["BellyWindow", "VIEW_COLUMN_SUFFIX", "WINDOW_LEDGE_M", "belly_windows", "cover_with_windows",
           "crossing_stringers", "pad_holes", "split_stringers", "view_columns", "window_aperture", "window_note"]

# Flagged design estimate (ledger ruling, Task 6): the frame's ledge the sensor rests on, each side, is the kit's own
# minimum web rule; no sourced mounting figure exists for it.
WINDOW_LEDGE_M: Final[float] = MIN_WEB_M
VIEW_COLUMN_SUFFIX: Final[str] = "_view"
WINDOW_LABEL_PREFIX: Final[str] = "BW-"
FUSELAGE_COVER_KIND: Final[str] = "fuselage"
MM_PER_M: Final[float] = 1000.0
VIEW_COLUMN_REACH_M: Final[float] = 0.005  # the column ends this far past the pad's outer face: a clean cut through


@dataclass(frozen=True)
class BellyWindow:
    """The aperture under a payload, aircraft x from `x0_m` to `x1_m`, y within +-`half_width_m` of `y_m` (the
    component's centre); the cover cut-out is the same rectangle."""

    label: str
    component: str
    x0_m: float
    x1_m: float
    half_width_m: float
    y_m: float = 0.0

    @property
    def area_m2(self) -> float:
        """Flat area of the aperture (m^2)."""
        return (self.x1_m - self.x0_m) * 2.0 * self.half_width_m


def window_aperture(c: PlacedComponent) -> tuple[float, float, float]:
    """(x0, x1, half-width) of the aperture under `c`: its footprint less WINDOW_LEDGE_M each side."""
    lx, ly, _ = c.size_m
    half_length, half_width = lx / 2.0 - WINDOW_LEDGE_M, ly / 2.0 - WINDOW_LEDGE_M
    if half_length <= 0.0 or half_width <= 0.0:
        raise KitUnavailable(f"P-{c.name}: the {c.name} is too small for a window frame with a "
                             f"{WINDOW_LEDGE_M * MM_PER_M:.0f} mm ledge")
    return c.center_m[0] - half_length, c.center_m[0] + half_length, half_width


def belly_windows(components: Sequence[PlacedComponent]) -> tuple[BellyWindow, ...]:
    """One window per part that looks out of the pod, labelled BW-1, BW-2, ... in component order."""
    viewers = [c for c in components if c.has_window]
    return tuple(BellyWindow(f"{WINDOW_LABEL_PREFIX}{k}", c.name, *window_aperture(c), y_m=c.center_m[1])
                 for k, c in enumerate(viewers, start=1))


def view_columns(components: Sequence[PlacedComponent], layout: AircraftLayout,
                 pad_cap_m: float = PAD_MAX_THICKNESS_M) -> tuple[PlacedComponent, ...]:
    """A zero-mass box `<name>_view` under each windowed part: the aperture's x and y, from the part's bottom face
    down to VIEW_COLUMN_REACH_M below the pod's underside plus `pad_cap_m`, the thickest belly pad the kit makes."""
    columns = []
    bottom = -(layout.pod.height_m / 2.0 + pad_cap_m + VIEW_COLUMN_REACH_M)
    for c in components:
        if not c.has_window:
            continue
        x0, x1, half_width = window_aperture(c)
        top = c.center_m[2] - c.size_m[2] / 2.0
        columns.append(PlacedComponent(f"{c.name}{VIEW_COLUMN_SUFFIX}", "box", 0.0,
                                       (x1 - x0, 2.0 * half_width, top - bottom),
                                       ((x0 + x1) / 2.0, c.center_m[1], (top + bottom) / 2.0), is_internal=False))
    return tuple(columns)


def cover_with_windows(covering: Sequence[CoverSurface], windows: Sequence[BellyWindow]) -> tuple[CoverSurface, ...]:
    """The covering with the fuselage cover's area less every window's flat area (the other covers unchanged)."""
    cut = sum(w.area_m2 for w in windows)
    if not cut:
        return tuple(covering)
    return tuple(dataclasses.replace(c, area_m2=c.area_m2 - cut) if c.kind == FUSELAGE_COVER_KIND else c
                 for c in covering)


def _point_at(s: LinearStock, x_m: float) -> Vec3:
    """The point of the stringer's straight segment at station x."""
    (xa, ya, za), (xb, yb, zb) = s.start_m, s.end_m
    f = (x_m - xa) / (xb - xa)
    return xa + f * (xb - xa), ya + f * (yb - ya), za + f * (zb - za)


def _crosses(s: LinearStock, w: BellyWindow, side_m: float, is_top: bool) -> bool:
    """The stringer passes under the payload, across the window: it reaches into the window's x range, and at the
    window's mid-x (or its own nearest end) it is below the axis within half_width + side/2 of the window's y. With
    `is_top` the opening is in the pod's top (`hatch`) and the stringer above the axis."""
    lo, hi = sorted((s.start_m[0], s.end_m[0]))
    if hi <= w.x0_m or lo >= w.x1_m:
        return False
    mid = min(max((w.x0_m + w.x1_m) / 2.0, lo), hi)
    _, y, z = _point_at(s, mid)
    return (z > 0.0 if is_top else z < 0.0) and abs(y - w.y_m) < w.half_width_m + side_m / 2.0


def _split(s: LinearStock, w: BellyWindow) -> tuple[LinearStock, ...]:
    """`<label>a` from the start to the window's x0 and `<label>b` from its x1 to the end (fore to aft along x),
    each only where the stringer reaches past that edge of the window."""
    pieces: list[LinearStock] = []
    if s.start_m[0] < w.x0_m:
        a = _point_at(s, w.x0_m)
        pieces.append(dataclasses.replace(s, label=f"{s.label}a", length_m=math.dist(s.start_m, a), end_m=a))
    if s.end_m[0] > w.x1_m:
        b = _point_at(s, w.x1_m)
        pieces.append(dataclasses.replace(s, label=f"{s.label}b", length_m=math.dist(b, s.end_m), start_m=b))
    return tuple(pieces)


def crossing_stringers(stringers: Sequence[LinearStock], window: BellyWindow, side_m: float) -> list[str]:
    """Labels of the stringers that cross `window` (and so are split there)."""
    return [s.label for s in stringers if _crosses(s, window, side_m, is_top=False)]


def split_stringers(stringers: Sequence[LinearStock], windows: Sequence[BellyWindow], side_m: float,
                    is_top: bool = False) -> list[LinearStock]:
    """The stringers, each one crossing a window replaced by its pieces fore and aft of it (module docstring); with
    `is_top` the windows are in the pod's top."""
    out = list(stringers)
    for w in windows:
        out = [piece for s in out for piece in (_split(s, w) if _crosses(s, w, side_m, is_top) else (s,))]
    return out


def pad_holes(windows: Sequence[BellyWindow]) -> tuple[tuple[float, float, float, float], ...]:
    """Each window as a hole through the belly pad, (x0, x1, y, half-width), for the pad's crushed volume."""
    return tuple((w.x0_m, w.x1_m, w.y_m, w.half_width_m) for w in windows)


def window_note(window: BellyWindow, split: Sequence[str]) -> str:
    """The build-sheet line for one window: the cut, its frame and the stringers that end at it (no closing full
    stop: the build sheet adds one to every note)."""
    w = window
    length, width = (w.x1_m - w.x0_m) * MM_PER_M, 2.0 * w.half_width_m * MM_PER_M
    x0, x1, ledge = w.x0_m * MM_PER_M, w.x1_m * MM_PER_M, WINDOW_LEDGE_M * MM_PER_M
    return (f"Belly window {w.label}: cut {length:.0f} x {width:.0f} mm in the fuselage cover under the {w.component} "
            f"(x = {x0:.0f}-{x1:.0f} mm); P-{w.component} is its frame ({ledge:.0f} mm ledge, an estimate); stringers "
            f"{', '.join(split) or 'none'} end at the window; window mounting and the stringer load path are not "
            f"checked")
