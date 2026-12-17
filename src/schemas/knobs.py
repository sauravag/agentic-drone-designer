"""The sizing knobs the critic (and a designer's change set) may move: defaults and physical bounds.

A leaf module (no imports from src.tools / src.agent) so schemas can use it without import cycles."""

from typing import TYPE_CHECKING, Final, Mapping

if TYPE_CHECKING:
    from src.schemas.state import SizingOutput

DEFAULT_ASPECT_RATIO: Final[float] = 12.0
DEFAULT_TAIL_VOLUME_H: Final[float] = 0.50
DEFAULT_TAIL_VOLUME_V: Final[float] = 0.04
DEFAULT_FUSELAGE_LENGTH_FACTOR: Final[float] = 1.0
# Drag-area (m^2) booked on top of sizing's own parasite drag. Set only from a measured VSPAERO gap, never by the LLM.
CD0_CORRECTION_KEY: Final[str] = "cd0_correction_area_m2"
# The wing root's thickness scale (spec addendum, wing root capacity, lever 2): it multiplies the base section's
# thickness at the root, blended to the base section along the span (`aero_cad.root_blend`). Rule-only: the critic's
# wing-capacity rule moves it, never the LLM or the user (user decision 2026-12-17). Step and cap are a flagged call,
# not a sourced figure: the options-study probes on g1 (no inserts) found x1.04 at the joint, faded to the base
# section by y = 0.4 m, still refuses; x1.06 (t/c 9.2 -> ~9.75 %) builds; a shorter fade ending at y = 0.25 m needs
# x1.14, so the cap of 1.15 (five steps of 0.03) covers the worst probed case.
ROOT_THICKNESS_SCALE_KEY: Final[str] = "root_thickness_scale"
ROOT_THICKNESS_STEP: Final[float] = 0.03
ROOT_THICKNESS_CAP: Final[float] = 1.15
# The minimum pod width (diameter, m) sizing's pod is given (Task 6f2, ruling 2026-12-18). Rule-only: 6g's critic sets
# it for an EPP wing at the root-thickness cap whose centreline socket the narrow pod cannot give (a wider pod moves
# the joint outboard); never the LLM or the user. 0.0 is "no minimum" (every result unchanged). The upper bound is a
# validation range, not a design figure: 1 m is wider than any Group 1-2 pod.
MIN_POD_DIAMETER_KEY: Final[str] = "min_pod_diameter_m"
MIN_POD_DIAMETER_MAX_M: Final[float] = 1.0

OVERRIDE_BOUNDS: Final[dict[str, tuple[float, float]]] = {
    "aspect_ratio": (4.0, 25.0),
    "tail_volume_h": (0.3, 1.2),
    "tail_volume_v": (0.02, 0.10),
    "fuselage_length_factor": (0.6, 2.5),
    # end-of-mission energy reserve: battery SoC (electric) or fuel fraction (series hybrid); default by powertrain
    "reserve_fraction": (0.10, 0.40),
    CD0_CORRECTION_KEY: (0.0, 5.0),
    ROOT_THICKNESS_SCALE_KEY: (1.0, ROOT_THICKNESS_CAP),
    MIN_POD_DIAMETER_KEY: (0.0, MIN_POD_DIAMETER_MAX_M),
}
OVERRIDE_DEFAULTS: Final[dict[str, float]] = {
    "aspect_ratio": DEFAULT_ASPECT_RATIO,
    "tail_volume_h": DEFAULT_TAIL_VOLUME_H,
    "tail_volume_v": DEFAULT_TAIL_VOLUME_V,
    "fuselage_length_factor": DEFAULT_FUSELAGE_LENGTH_FACTOR,
    CD0_CORRECTION_KEY: 0.0,
    ROOT_THICKNESS_SCALE_KEY: 1.0,
    MIN_POD_DIAMETER_KEY: 0.0,
}


def cd0_buildup(sizing: "SizingOutput", overrides: Mapping[str, float]) -> float:
    """Sizing's own zero-lift drag, with any booked drag-area correction taken back out."""
    return sizing.cd0 - overrides.get(CD0_CORRECTION_KEY, 0.0) / sizing.wing_area_m2
