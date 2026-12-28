"""Review 13p-b, M1: in the CAD stage the kit's wing box and spar are checked at the as-built mass when it is above
sizing's take-off mass (they read `sizing.mtow_kg`: tubes.plate_loads), as the nose and strap rows already are."""

from src.tools.aero_cad.cad_packer import kit_sizing_at
from tests.reference_designs import saved_kit_design


def test_a_heavier_as_built_mass_is_what_the_kit_is_checked_at() -> None:
    _, sizing, _ = saved_kit_design("g1")
    heavier = sizing.mtow_kg * 1.01
    assert kit_sizing_at(sizing, heavier).mtow_kg == heavier
    assert kit_sizing_at(sizing, heavier).wing_area_m2 == sizing.wing_area_m2  # only the mass changes


def test_a_lighter_as_built_mass_keeps_sizing_s() -> None:
    _, sizing, _ = saved_kit_design("g1")
    assert kit_sizing_at(sizing, 0.99 * sizing.mtow_kg) is sizing
