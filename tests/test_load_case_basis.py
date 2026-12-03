"""Every figure the Step 2 load cases use has a dated primary source, or says it was not sourced and what was
searched (kit-fix spec 5.5, plan Task 5; rulings K5, K6)."""

import re

import numpy as np

from src.tools.fabrication.load_case_basis import (
    ANC18_BIRCH_FSWX_PSI,
    ANC18_BIRCH_FTUW_PSI,
    ANC18_BIRCH_FTUX_PSI,
    FT_TO_M,
    LANDING_SINK_RATE_MS,
    PLY_TENSILE_ALLOW_PSI,
    figures,
)
from src.tools.sizing.aero_model import VNE_TO_CRUISE

DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"
MIN_BASIS_LENGTH = 40
REQUIRED_FIGURES = frozenset({
    "LANDING_SINK_RATE_MS", "LANDING_LOAD_FACTOR", "LANDING_LOAD_FACTOR_FLOOR", "VNE_TO_CRUISE", "GUST_METHOD",
    "PIN_EDGE_DISTANCE_RATIO", "PLY_TENSILE_ALLOW_PA", "BATTERY_STRAP_ALLOW_N", "BATTERY_STRAPS_PER_PACK",
})
FAR_23_473_MIN_DESCENT_FPS = 7.0
ROUNDING_TOLERANCE = 0.01  # the allowable is the eq. 2:53 minimum rounded down to 2 significant figures


def test_every_new_figure_has_a_dated_source_or_says_why_not():
    for name, value, basis in figures():
        assert re.search(DATE_PATTERN, basis) and len(basis) > MIN_BASIS_LENGTH, name
        assert value is not None or "not sourced" in basis, name


def test_registry_covers_every_figure_the_task_names():
    assert {name for name, _, _ in figures()} == REQUIRED_FIGURES


def test_registry_names_are_unique():
    names = [name for name, _, _ in figures()]
    assert len(names) == len(set(names))


def test_landing_sink_rate_is_the_far_23_473_floor_in_si():
    assert LANDING_SINK_RATE_MS == FAR_23_473_MIN_DESCENT_FPS * FT_TO_M


def test_envelope_speed_entry_is_aero_models_constant_not_a_copy():
    entry = next(value for name, value, _ in figures() if name == "VNE_TO_CRUISE")
    assert entry == VNE_TO_CRUISE


def test_ply_tensile_allowable_is_the_anc18_eq_2_53_minimum_rounded_down():
    grain_angles = np.radians(np.linspace(0.0, 90.0, 901))
    cos, sin = np.cos(grain_angles), np.sin(grain_angles)
    strength_psi = 1.0 / np.sqrt((cos**2 / ANC18_BIRCH_FTUW_PSI) ** 2 + (sin**2 / ANC18_BIRCH_FTUX_PSI) ** 2
                                 + (sin * cos / ANC18_BIRCH_FSWX_PSI) ** 2)
    minimum_psi = float(strength_psi.min())
    assert PLY_TENSILE_ALLOW_PSI <= minimum_psi < PLY_TENSILE_ALLOW_PSI * (1.0 + ROUNDING_TOLERANCE)
