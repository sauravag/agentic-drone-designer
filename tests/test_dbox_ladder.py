"""Kit stock for heavier wings: 6 and 8 mm rods and the balsa D-box sheet ladder (kit-fix Task 6)."""

import math
from typing import Callable, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.tools.aero_cad import components
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.build_kit import build_kit
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.kit_export import build_sheet_text, export_kit
from src.tools.fabrication.kit_mass import areal_density_kg_m2
from src.tools.fabrication.tubes import KitUnavailable, SparPlan
from src.tools.fabrication.wing_stiffness import WingStiffness, stiffen_spar
from tests.cad_helpers import fitted_layout, real_components

SPAR = SparPlan(segments=(), socket=None, joint_y_m=0.1, insertion_m=0.1, centre_moment_nm=0.0, pin=None)
STIFF_DEFLECTION_M = 0.04
DEFLECTION_LIMIT_M = 0.05
REVERSAL_REQUIRED_MS = 35.0
REVERSAL_PASS_MS = 40.0
REVERSAL_FAIL_MS = 30.0


def _report(passes: bool, dbox_thickness_m: Optional[float]) -> WingStiffness:
    return WingStiffness(tip_deflection_m=STIFF_DEFLECTION_M, tip_deflection_limit_m=DEFLECTION_LIMIT_M,
                         reversal_speed_ms=REVERSAL_PASS_MS if passes else REVERSAL_FAIL_MS,
                         reversal_required_ms=REVERSAL_REQUIRED_MS, dbox=dbox_thickness_m is not None)


def passes_from(threshold_m: float, calls: Optional[list[Optional[float]]] = None
                ) -> Callable[[SparPlan, Optional[float]], WingStiffness]:
    """A fake stiffness check: the bare spar reverses; a D-box of `threshold_m` or thicker cures it."""
    def check(_: SparPlan, dbox_thickness_m: Optional[float]) -> WingStiffness:
        if calls is not None:
            calls.append(dbox_thickness_m)
        return _report(dbox_thickness_m is not None and dbox_thickness_m >= threshold_m, dbox_thickness_m)
    return check


def build_matched_kit(designs: dict, case: str) -> Kit:
    """The kit of a matched-propulsion reference design (as `test_matched_reference_designs_build_no_kit...`)."""
    sizing, bom = designs[case]
    layout = fitted_layout(sizing, bom, with_propeller=sizing.airframe_layout != "pod_boom_tractor")
    placed = (*real_components(designs, case, layout), *components.vtol_motors(bom, layout))
    return build_kit(sizing, layout, load_airfoil(layout.airfoil), placed, DEFAULT_FABRICATION)


# ------------------------------------------------------------------------------------------ settings ---
def test_legacy_single_dbox_value_loads():
    s = FabricationSettings.model_validate({"dbox_sheet_thickness_m": 0.0015})
    assert s.dbox_sheet_thickness_m == (0.0015,)


def test_default_ladder_and_rods():
    assert DEFAULT_FABRICATION.dbox_sheet_thickness_m == (0.0015, 0.002, 0.0025, 0.003)
    assert {0.006, 0.008} <= set(DEFAULT_FABRICATION.rods_m)


def test_ladder_is_sorted_ascending():
    s = FabricationSettings(dbox_sheet_thickness_m=(0.003, 0.0015, 0.002))
    assert s.dbox_sheet_thickness_m == (0.0015, 0.002, 0.003)


@pytest.mark.parametrize("ladder", [(0.0,), (0.002, -0.001), (0.002, 0.002), ()])
def test_ladder_rejects_non_positive_duplicate_or_empty(ladder: tuple[float, ...]):
    with pytest.raises(ValueError):
        FabricationSettings(dbox_sheet_thickness_m=ladder)


@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_ladder_rejects_a_non_finite_sheet(value: float):
    with pytest.raises(ValueError, match="finite"):
        FabricationSettings(dbox_sheet_thickness_m=(0.002, value))


@pytest.mark.parametrize("value", [math.nan, math.inf])
def test_rods_reject_a_non_finite_diameter(value: float):
    with pytest.raises(ValueError, match="finite"):
        FabricationSettings(rods_m=(0.004, value))


def test_stiffen_spar_tries_an_unsorted_ladder_thinnest_first():
    calls: list[Optional[float]] = []
    unsorted = DEFAULT_FABRICATION.model_copy(update={"dbox_sheet_thickness_m": (0.003, 0.0015, 0.0025)})  # unvalidated
    with pytest.raises(KitUnavailable, match=r"even with the 3 mm balsa D-box"):
        stiffen_spar(SPAR, passes_from(0.004, calls), unsorted)
    assert calls == [None, 0.0015, 0.0025, 0.003]


def test_saved_settings_round_trip_the_ladder():
    s = FabricationSettings(dbox_sheet_thickness_m=(0.002, 0.003))
    assert FabricationSettings.model_validate_json(s.model_dump_json()) == s


# ----------------------------------------------------------------------------------- stiffen_spar ---
def test_stiffen_spar_takes_thinnest_passing_sheet():      # fake check passes from 2.5 mm
    plan = stiffen_spar(SPAR, passes_from(0.0025), DEFAULT_FABRICATION)
    assert plan.dbox_thickness_m == 0.0025


def test_stiffen_spar_tries_bare_then_each_sheet_ascending():
    calls: list[Optional[float]] = []
    stiffen_spar(SPAR, passes_from(0.0025, calls), DEFAULT_FABRICATION)
    assert calls == [None, 0.0015, 0.002, 0.0025]


def test_a_stiff_bare_spar_has_no_dbox():
    plan = stiffen_spar(SPAR, lambda _s, t: _report(True, t), DEFAULT_FABRICATION)
    assert plan.dbox_thickness_m is None and plan.dbox is False


def test_the_ladder_exhausted_names_the_thickest_sheet():
    with pytest.raises(KitUnavailable, match=r"even with the 3 mm balsa D-box"):
        stiffen_spar(SPAR, passes_from(0.004), DEFAULT_FABRICATION)


def test_spar_dbox_flag_follows_the_thickness():
    assert SPAR.dbox is False
    assert SparPlan(**{**SPAR.__dict__, "dbox_thickness_m": 0.002}).dbox is True


def test_dbox_areal_density_uses_the_chosen_sheet():
    s = DEFAULT_FABRICATION
    assert areal_density_kg_m2("dbox", s, 0.0025) == pytest.approx(0.0025 * s.stringer_density_kg_m3)
    assert areal_density_kg_m2("dbox", s) == 0.0


# ------------------------------------------------------------------------------- matched designs ---
def test_g1_hand_builds_with_a_ladder_dbox(designs):
    kit = build_matched_kit(designs, "g1_hand")
    assert kit.spar.dbox_thickness_m in DEFAULT_FABRICATION.dbox_sheet_thickness_m


def test_build_sheet_names_the_dbox_thickness(designs):
    kit = build_matched_kit(designs, "g1_hand")
    sheet = build_sheet_text(kit, DEFAULT_FABRICATION, {})
    assert f"D-box sheet: {kit.spar.dbox_thickness_m * 1e3:g} mm balsa" in sheet


def test_g1_hand_ladder_kit_nests_and_exports(designs, tmp_path):
    """K-32: a kit that builds must also cut. g1_hand takes the 3 mm sheet, whose inset ribs once failed the kerf."""
    kit = build_matched_kit(designs, "g1_hand")
    files = export_kit(kit, DEFAULT_FABRICATION, tmp_path)
    assert files.sheets and "WR-03" in files.parts_csv.read_text()
