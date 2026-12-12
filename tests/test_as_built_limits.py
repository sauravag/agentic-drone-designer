"""Final review I1 / ruling K-70: a cycle-resolved kit whose as-built mass is above its sized MTOW is re-checked
against the mission limits at the as-built mass (stall cap, hand-launch mass ceiling, kit cap, reserve gate); a
broken limit fails the agreement gate and names the limit. A lighter-than-sized gap stays a warning (K-64)."""

import math

from src import pipeline
from src.agent import critic
from src.schemas.components import SelectedBOM
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.as_built.agreement import as_built_agreement
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE
from src.tools.as_built.limits import as_built_limit_failures, energy_factor
from src.tools.sizing.reserve import RESERVE_MIN, installed_reserve, mission_energy_j, reserve_with_energy
from src.tools.sizing.topology import GROUP2_UPPER_KG, effective_max_stall_speed_ms, hand_launch_limits
from src.ui.examples import G1_HAND_LAUNCH
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW

HAND_CAP_MS: float = effective_max_stall_speed_ms(G1_HAND_LAUNCH)
# kit-fix re-baseline notes, Step 3: g1_epp_hand sized on the Raptor (test inputs; the example flies the NightHawk2-UZ
# since later-queue Task 13 and settles on its kit)
G1_EPP_SIZED_KG: float = 3.563
G1_EPP_BUILT_KG: float = 4.072  # ... and its kit as built (+14.3 %)
JUST_OUTSIDE_TOLERANCE: float = 1.035  # 3.5 % heavier: outside the 3 % agreement tolerance


def _cycle_sizing(mtow: float, **update: object) -> SizingOutput:
    """matched G1 relabelled as a cycle-resolved kit (a copy; the closure is not re-validated)."""
    fields: dict[str, object] = {"mtow_kg": mtow, "structure_source": CYCLE_RESOLVED_KIT_SOURCE,
                                 "built_mass_passes": 3}
    return matched_g1()[0].model_copy(update=fields | update)


def _bom() -> SelectedBOM:
    return matched_g1()[1]


def _cad(as_built: float) -> CADArtifacts:
    return CADArtifacts(oml_vsp3_path="a", oml_step_path="b", assembly_step_path="c", x_cg_m=0.3, static_margin=0.11,
                        collision_count=0, as_built_mass_kg=as_built, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0,
                        ixz_kgm2=0.0)


def _at_the_hand_cap(mtow: float) -> SizingOutput:
    """A cycle-resolved sizing whose wing stalls at the hand-launch cap at its sized MTOW (as a hand-launched design
    is sized)."""
    return _cycle_sizing(mtow, v_stall_takeoff_ms=HAND_CAP_MS)


# ---------------------------------------------------------------------------------------------- the limits ---
def test_a_heavier_hand_launched_wing_breaks_the_stall_cap() -> None:
    sizing = _at_the_hand_cap(G1_EPP_SIZED_KG)
    failures = as_built_limit_failures(G1_HAND_LAUNCH, sizing, _bom(), G1_EPP_BUILT_KG)
    stall = HAND_CAP_MS * math.sqrt(G1_EPP_BUILT_KG / G1_EPP_SIZED_KG)  # same wing and CLmax: v ~ sqrt(m)
    assert any("stall" in f and f"{stall:.2f} m/s" in f and f"{HAND_CAP_MS:.2f} m/s" in f for f in failures)


def test_the_hand_launch_mass_ceiling_is_rechecked() -> None:
    ceiling = hand_launch_limits(G1_HAND_LAUNCH).max_mtow_kg
    sizing = _cycle_sizing(ceiling - 0.5, v_stall_takeoff_ms=1.0)
    failures = as_built_limit_failures(G1_HAND_LAUNCH, sizing, _bom(), ceiling + 0.5)
    assert any("hand-launch mass" in f and f"{ceiling:g} kg" in f for f in failures)


def test_the_kit_cap_is_rechecked() -> None:
    sizing = _cycle_sizing(GROUP2_UPPER_KG - 1.0, v_stall_takeoff_ms=1.0)
    failures = as_built_limit_failures(G1_ELECTRIC_FW, sizing, _bom(), GROUP2_UPPER_KG + 1.0)
    assert any("Group 2" in f and "kit" in f for f in failures)


def test_the_reserve_gate_is_rechecked_at_the_as_built_energy() -> None:
    sizing, bom = _cycle_sizing(matched_g1()[0].mtow_kg, v_stall_takeoff_ms=1.0), _bom()
    assert reserve_with_energy(sizing, bom, mission_energy_j(sizing)) == installed_reserve(sizing, bom)
    ratio = 1.6  # far enough that the mission energy rises past the installed reserve
    assert reserve_with_energy(sizing, bom, energy_factor(sizing, ratio) * mission_energy_j(sizing)) < RESERVE_MIN
    failures = as_built_limit_failures(G1_ELECTRIC_FW, sizing, bom, ratio * sizing.mtow_kg)
    assert any("reserve" in f and f"min {RESERVE_MIN:.0%}" in f for f in failures)


def test_the_energy_factor_follows_the_drag_polar() -> None:
    """Cruise legs at fixed speed: parasite drag holds and induced drag goes with the weight squared; the other
    phases fly at a fixed lift coefficient (power ~ m^1.5). Hotel power does not move."""
    sizing = matched_g1()[0]
    assert energy_factor(sizing, 1.0) == 1.0
    assert 1.0 < energy_factor(sizing, 1.2) < 1.2**2


def test_no_limit_breaks_at_the_sized_mass() -> None:
    sizing = _at_the_hand_cap(G1_EPP_SIZED_KG)
    assert not [f for f in as_built_limit_failures(G1_HAND_LAUNCH, sizing, _bom(), G1_EPP_SIZED_KG) if "stall" in f]


# ------------------------------------------------------------------------------------------------ the gate ---
def test_a_heavier_cycle_resolved_kit_that_breaks_a_limit_fails_the_gate() -> None:
    sizing, cad = _at_the_hand_cap(G1_EPP_SIZED_KG), _cad(G1_EPP_BUILT_KG)
    gate = critic.agreement_gate(sizing, cad, G1_HAND_LAUNCH, _bom())
    assert not gate.passed and gate.gated
    assert "stall" in gate.detail and "hand-launch" in gate.detail and "+14.3 %" in gate.detail
    assert "WARNING" not in gate.detail  # not the disclosed non-blocking gap: a broken limit
    warnings = pipeline.design_warnings(sizing, None, cad, req=G1_HAND_LAUNCH, bom=_bom())
    shown = [w for w in warnings if w.startswith("As-built agreement:")]
    assert len(shown) == 1 and "FAILED" in shown[0] and "stall" in shown[0] and "WARNING" not in shown[0]


def test_the_gate_carries_the_broken_limits_as_a_structured_field() -> None:
    sizing, cad = _at_the_hand_cap(G1_EPP_SIZED_KG), _cad(G1_EPP_BUILT_KG)
    gate = critic.agreement_gate(sizing, cad, G1_HAND_LAUNCH, _bom())
    assert gate.limit_failures == as_built_limit_failures(G1_HAND_LAUNCH, sizing, _bom(), G1_EPP_BUILT_KG)
    assert critic.gates_as_dicts([gate])[0]["limit_failures"] == gate.limit_failures


def test_a_plain_kit_gap_carries_no_limit_failures() -> None:
    from tests.as_built_fixtures import agreement_gate, cad as stub_cad, kit_sizing
    assert agreement_gate(kit_sizing(mtow=10.0), stub_cad(as_built=10.4)).limit_failures == ()


def test_a_lighter_cycle_resolved_kit_stays_a_warning() -> None:
    sizing = _at_the_hand_cap(4.278)
    gate = critic.agreement_gate(sizing, _cad(4.144), G1_HAND_LAUNCH, _bom())
    assert gate.passed and "WARNING" in gate.detail and "-3.1 %" in gate.detail


def test_a_heavier_cycle_resolved_kit_within_every_limit_stays_a_warning() -> None:
    sizing = _cycle_sizing(matched_g1()[0].mtow_kg, v_stall_takeoff_ms=1.0)
    agreement = as_built_agreement(sizing, _cad(sizing.mtow_kg * JUST_OUTSIDE_TOLERANCE), G1_ELECTRIC_FW, _bom())
    assert not agreement.blocks and agreement.warning is not None
    assert "within the mission limits at the as-built mass" in agreement.detail


def test_a_heavier_cycle_resolved_kit_without_a_bom_cannot_be_cleared() -> None:
    sizing = _at_the_hand_cap(G1_EPP_SIZED_KG)
    agreement = as_built_agreement(sizing, _cad(G1_EPP_BUILT_KG), G1_HAND_LAUNCH, None)
    assert agreement.blocks and "limits not checked: parts list" in agreement.detail  # re-review N5


def test_unchecked_limits_are_a_structured_flag_on_the_agreement_and_the_gate() -> None:
    sizing, cad = _at_the_hand_cap(G1_EPP_SIZED_KG), _cad(G1_EPP_BUILT_KG)
    assert as_built_agreement(sizing, cad, G1_HAND_LAUNCH, None).limits_checked is False
    gate = critic.agreement_gate(sizing, cad, G1_HAND_LAUNCH, None)
    assert gate.limits_checked is False and critic.gates_as_dicts([gate])[0]["limits_checked"] is False


def test_checked_limits_carry_the_flag_set() -> None:
    sizing, cad = _at_the_hand_cap(G1_EPP_SIZED_KG), _cad(G1_EPP_BUILT_KG)
    assert critic.agreement_gate(sizing, cad, G1_HAND_LAUNCH, _bom()).limits_checked is True


def test_a_lighter_cycle_resolved_kit_needs_no_check_so_its_limits_count_as_checked() -> None:
    agreement = as_built_agreement(_at_the_hand_cap(4.278), _cad(4.144), None, None)
    assert agreement.limit_failures == () and agreement.limits_checked is True
