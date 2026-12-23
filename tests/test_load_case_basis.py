"""Every figure the Step 2 load cases use has a dated primary source, or says it was not sourced (or is out of scope)
and what was searched (kit-fix spec 5.5, plan Task 5; rulings K5, K6, K-25 to K-27)."""

import re

import numpy as np
import pytest

from src.tools.fabrication import load_case_basis
from src.tools.fabrication.load_case_basis import (
    ANC18_BIRCH_FSWX_PSI,
    ANC18_BIRCH_FTUW_PSI,
    ANC18_BIRCH_FTUX_PSI,
    LANDING_LOAD_FACTOR_FLOOR,
    LANDING_SINK_RATE_FLOOR_MS,
    PLY_TENSILE_ALLOW_PSI,
    figures,
    landing_load_factor,
    landing_sink_rate_ms,
)
from src.tools.sizing.aero_model import VNE_TO_CRUISE
from src.tools.structures import gust_basis

DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"
MIN_BASIS_LENGTH = 40
REQUIRED_FIGURES = frozenset({
    "LANDING_SINK_RATE_FLOOR_MS", "LANDING_WING_LIFT_FRACTION", "GEAR_SHOCK_EFFICIENCY", "GEAR_STROKE_M",
    "LANDING_LOAD_FACTOR", "LANDING_LOAD_FACTOR_FLOOR", "VNE_TO_CRUISE", "GUST_DERIVED_VELOCITY_MS", "GUST_METHOD",
    "PIN_EDGE_DISTANCE_RATIO", "PLY_TENSILE_ALLOW_PA", "BATTERY_STRAP_ALLOW_N", "BATTERY_STRAPS_PER_PACK",
    "NYLON_BOLT_SHEAR_ALLOW_PA", "UNSYMMETRICAL_WING_LOAD_FRACTION", "GROUND_FRICTION_COEFFICIENT",
    "PLY_ROLLING_SHEAR_ALLOW_PA",
    "PLY_COMPRESSION_ALLOW_PA", "PLY_FACE_CRUSH_ALLOW_PA",
    "PLY_BENDING_RUPTURE_ALONG_GRAIN_PA", "PLY_BENDING_PROPORTIONAL_ALONG_GRAIN_PA",
}) | {name for name, _, _ in gust_basis.figures()}  # the gust cases' figures, appended (gust-flutter Task 7)
SEVEN_FPS_IN_MS = 2.1336  # 7 ft/s x 0.3048 m/ft, worked by hand
TEN_FPS_IN_MS = 3.048
PA_PER_PSF = 47.880259
ROUNDING_TOLERANCE = 0.01  # the allowable is the eq. 2:53 minimum rounded down to 2 significant figures


def test_every_new_figure_has_a_dated_source_or_says_why_not():
    # the appended gust_basis rows carry their clause and edition, checked in test_gust_basis
    own = figures()[:-len(gust_basis.figures())]
    assert figures()[len(own):] == gust_basis.figures()
    for name, value, basis in own:
        assert re.search(DATE_PATTERN, basis) and len(basis) > MIN_BASIS_LENGTH, name
        assert value is not None or "not sourced" in basis or "Out of scope" in basis, name


def test_registry_covers_every_figure_the_task_names():
    assert {name for name, _, _ in figures()} == REQUIRED_FIGURES


def test_registry_names_are_unique():
    names = [name for name, _, _ in figures()]
    assert len(names) == len(set(names))


def test_every_public_name_is_exported():
    public = {name for name in vars(load_case_basis) if name.isupper() and not name.startswith("_")}
    imported = {"G0", "VNE_TO_CRUISE"}
    assert public - imported <= set(load_case_basis.__all__)


def test_landing_sink_rate_floor_is_seven_feet_per_second():
    assert LANDING_SINK_RATE_FLOOR_MS == pytest.approx(SEVEN_FPS_IN_MS, abs=1e-12)


def test_landing_sink_rate_follows_far_23_473_d_between_its_limits():
    eight_fps_loading_pa = (8.0 / 4.4) ** 4 * PA_PER_PSF
    assert landing_sink_rate_ms(150.0) == pytest.approx(SEVEN_FPS_IN_MS)          # light UA: the floor
    assert landing_sink_rate_ms(eight_fps_loading_pa) == pytest.approx(8.0 * 0.3048)
    assert landing_sink_rate_ms(5000.0) == pytest.approx(TEN_FPS_IN_MS)           # heavy loading: the cap


def test_landing_sink_rate_rejects_a_non_positive_wing_loading():
    with pytest.raises(ValueError, match="wing loading"):
        landing_sink_rate_ms(0.0)


def test_landing_load_factor_is_the_aep83_energy_method_plus_two_thirds_lift():
    # h = 2.1336^2 / (2 x 9.80665) = 0.232100 m; n_j = (0.232100 + 0.05/3) / (0.5 x 0.05) = 9.95067; n = n_j + 2/3
    assert landing_load_factor(SEVEN_FPS_IN_MS, 0.05) == pytest.approx(10.6173, rel=1e-4)


def test_landing_load_factor_never_drops_below_the_2_67_floor():
    assert landing_load_factor(0.1, 1.0) == LANDING_LOAD_FACTOR_FLOOR


def test_landing_load_factor_rejects_a_zero_stroke():
    with pytest.raises(ValueError, match="positive"):
        landing_load_factor(SEVEN_FPS_IN_MS, 0.0)


def test_envelope_speed_entry_is_aero_models_constant_not_a_copy():
    entry = next(value for name, value, _ in figures() if name == "VNE_TO_CRUISE")
    assert entry is VNE_TO_CRUISE


def test_ply_tensile_allowable_is_the_anc18_eq_2_53_minimum_rounded_down():
    grain_angles = np.radians(np.linspace(0.0, 90.0, 901))
    cos, sin = np.cos(grain_angles), np.sin(grain_angles)
    strength_psi = 1.0 / np.sqrt((cos**2 / ANC18_BIRCH_FTUW_PSI) ** 2 + (sin**2 / ANC18_BIRCH_FTUX_PSI) ** 2
                                 + (sin * cos / ANC18_BIRCH_FSWX_PSI) ** 2)
    minimum_psi = float(strength_psi.min())
    assert PLY_TENSILE_ALLOW_PSI <= minimum_psi < PLY_TENSILE_ALLOW_PSI * (1.0 + ROUNDING_TOLERANCE)


def test_the_nylon_bolt_shear_allowable_is_the_sourced_wet_pa66_yield_over_root_3():
    """K-47: DuPont's Zytel 101 L yield stress at 50 % RH (ISO 527, 53 MPa), as shear by distortion energy."""
    from src.tools.fabrication.load_case_basis import (NYLON_BOLT_SHEAR_ALLOW_PA, NYLON_BOLT_SHEAR_ALLOW_PA_BASIS,
                                                       PA66_COND_YIELD_PA)
    assert PA66_COND_YIELD_PA == pytest.approx(53e6)
    assert NYLON_BOLT_SHEAR_ALLOW_PA == pytest.approx(53e6 / np.sqrt(3.0))
    for text in ("Yield stress 50 mm/min, 23", "DAM 5O0/0 RH", "83 53", "ZYTEL", "50 % RH", "sqrt(3)"):
        assert text in NYLON_BOLT_SHEAR_ALLOW_PA_BASIS, text
