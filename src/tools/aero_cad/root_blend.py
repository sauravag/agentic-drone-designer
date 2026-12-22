"""The blended wing root (spec addendum, "The blended root section"): a section thicker than the base airfoil at the
root, fading to the base section along the span. One law, read by sizing, the layout, the ribs, OpenVSP and the spar
depth envelopes (built-up and EPP), so every consumer sees the same wing.

This module imports nothing from `src.tools.sizing` (plan addendum, new files).
"""

import math
from functools import lru_cache
from typing import Final

import aerosandbox as asb
import numpy as np
from numpy.polynomial import Polynomial

from src.tools.aero_cad.airfoil_geometry import AirfoilShape

ROOT_HOLD_ETA: Final[float] = 0.10  # the root scale holds to here (eta = y / semi-span)
ROOT_FADE_END_ETA: Final[float] = 0.40  # ... and falls linearly to 1 here; 1 outboard
ROOT_BLEND_BASIS: Final[str] = (
    "a flagged call, not a sourced figure (spec addendum 2026-12-16, 'The blended root section'): the thickness "
    "scale is s_root for eta <= 0.10, falls linearly to 1 at eta = 0.40 and is 1 outboard; the joint of every "
    "reference design lies inside eta 0.10 (g1 ~0.06), and g1's fade ends at y = 0.40 m as in the options-study "
    "probe. The base section's thickness is scaled about its own camber line; the camber is kept.")
# Distinct (shape, scale) pairs a session meets: one per rib station of each blended wing, a few wings per run.
SCALED_SECTION_CACHE_SIZE: Final[int] = 512
TIP_ETA_TOLERANCE: Final[float] = 1e-9  # a station past the tip by float noise is the tip (`section_at`)


def check_root_scale(root_scale: float) -> None:
    """Raise ValueError unless `root_scale` is a finite root thickness scale of at least 1 (the one check the blend
    law and the sizing polar share)."""
    if not (math.isfinite(root_scale) and root_scale >= 1.0):
        raise ValueError(f"the root thickness scale must be a finite number >= 1, got {root_scale!r}")


def thickness_scale_at(eta: float, root_scale: float) -> float:
    """The section's thickness scale at span fraction `eta`: `root_scale` to ROOT_HOLD_ETA, linear to 1 at
    ROOT_FADE_END_ETA, 1 outboard. Exactly 1.0 everywhere when `root_scale` is 1."""
    check_root_scale(root_scale)
    if not 0.0 <= eta <= 1.0:  # also refuses NaN
        raise ValueError(f"the span fraction eta must lie in [0, 1], got {eta!r}")
    if eta <= ROOT_HOLD_ETA:
        return root_scale
    if eta >= ROOT_FADE_END_ETA:
        return 1.0
    fade: float = (ROOT_FADE_END_ETA - eta) / (ROOT_FADE_END_ETA - ROOT_HOLD_ETA)
    return 1.0 + (root_scale - 1.0) * fade


def _surfaces(coords: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """(upper, lower, leading-edge index) of a Selig loop: TE -> upper -> LE -> lower -> TE. The LE point (min x)
    belongs to both surfaces; each surface is returned LE -> TE (x rising) for interpolation."""
    le: int = int(np.argmin(coords[:, 0]))
    upper = coords[: le + 1][::-1]
    lower = coords[le:]
    return upper, lower, le


@lru_cache(maxsize=SCALED_SECTION_CACHE_SIZE)
def scaled_section(shape: AirfoilShape, scale: float) -> AirfoilShape:
    """`shape` with its local thickness scaled by `scale` about its camber line, at its own x stations. At each
    point the opposite surface is read at the point's x (linear interpolation; the repanelled surfaces do not share
    x stations), the camber is the mid-line of the two and the half-thickness their half-difference; the point
    moves to camber +/- scale x half-thickness. `shape` itself when `scale` is 1. Memoised."""
    if not (math.isfinite(scale) and scale > 0.0):
        raise ValueError(f"a section's thickness scale must be a finite positive number, got {scale!r}")
    if scale == 1.0:
        return shape
    coords = np.asarray(shape.coordinates, dtype=float)
    upper, lower, le = _surfaces(coords)
    x, z = coords[:, 0], coords[:, 1]
    on_upper = np.arange(len(coords)) <= le
    other = np.where(on_upper, np.interp(x, lower[:, 0], lower[:, 1]), np.interp(x, upper[:, 0], upper[:, 1]))
    camber = 0.5 * (z + other)
    scaled_z = camber + scale * (z - camber)
    name: str = f"{shape.name}_t{scale:.2f}"
    new_coords = tuple((float(xi), float(zi)) for xi, zi in zip(x, scaled_z))
    thickness: float = float(asb.Airfoil(name=name, coordinates=list(new_coords)).max_thickness())
    return AirfoilShape(name=name, coordinates=new_coords, thickness_ratio=thickness)


def section_at(shape: AirfoilShape, semi_span_m: float, y_m: float, root_scale: float) -> AirfoilShape:
    """The wing section at span station `y_m` (either panel): `shape` scaled by the blend law at |y| / semi-span. A
    station past the tip by float noise only (TIP_ETA_TOLERANCE; a station summed from the joint and the segments) is
    the tip (Task 6f2: g1_epp_hand at x1.15 on a 145.8 mm pod)."""
    if not (math.isfinite(semi_span_m) and semi_span_m > 0.0):
        raise ValueError(f"the semi-span must be a finite positive length, got {semi_span_m!r}")
    eta = abs(y_m) / semi_span_m
    if 1.0 < eta <= 1.0 + TIP_ETA_TOLERANCE:
        eta = 1.0
    return scaled_section(shape, thickness_scale_at(eta, root_scale))


def blend_span_weight(taper_ratio: float) -> float:
    """The blend's chord-weighted span fraction of a straight-tapered panel: the integral of w(eta) c(eta) over the
    integral of c(eta), with w = 1 to ROOT_HOLD_ETA falling linearly to 0 at ROOT_FADE_END_ETA, c = 1 + (taper - 1)
    eta. Closed form: with a = hold, L = fade end - hold and k = taper - 1, the numerator is
    a + k a^2 / 2 + (1 + k a) L / 2 + k L^2 / 6 and the denominator (1 + taper) / 2."""
    if not (math.isfinite(taper_ratio) and taper_ratio > 0.0):
        raise ValueError(f"the taper ratio must be a finite positive number, got {taper_ratio!r}")
    a: float = ROOT_HOLD_ETA
    fade: float = ROOT_FADE_END_ETA - ROOT_HOLD_ETA
    k: float = taper_ratio - 1.0
    numerator: float = a + k * a**2 / 2.0 + (1.0 + k * a) * fade / 2.0 + k * fade**2 / 6.0
    return numerator / ((1.0 + taper_ratio) / 2.0)


def blend_volume_weight(taper_ratio: float) -> float:
    """The blend's share of a straight-tapered panel's section-area integral: the integral of w(eta) c(eta)^2 over
    the integral of c(eta)^2 (w and c as `blend_span_weight`). A section's area is its thickness times its chord, and
    its thickness scales with the chord, so the foam volume a thicker root adds is (s_root - 1) times this share of
    the panel's volume. Exact polynomial integrals."""
    if not (math.isfinite(taper_ratio) and taper_ratio > 0.0):
        raise ValueError(f"the taper ratio must be a finite positive number, got {taper_ratio!r}")
    chord_sq = Polynomial([1.0, taper_ratio - 1.0]) ** 2
    fade = Polynomial([ROOT_FADE_END_ETA, -1.0]) / (ROOT_FADE_END_ETA - ROOT_HOLD_ETA)  # w on the fade, 1 -> 0

    def integral(poly: Polynomial, lo: float, hi: float) -> float:
        antiderivative = poly.integ()
        return float(antiderivative(hi) - antiderivative(lo))

    held: float = integral(chord_sq, 0.0, ROOT_HOLD_ETA)
    faded: float = integral(fade * chord_sq, ROOT_HOLD_ETA, ROOT_FADE_END_ETA)
    return (held + faded) / integral(chord_sq, 0.0, 1.0)
