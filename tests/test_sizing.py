"""Milestone 2 acceptance tests: DoD group/topology rules and the time-stepped mission solver."""

import dataclasses
import itertools
import logging
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing import mission_solver
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.sizing import aero_model, mass_model
from src.tools.sizing.aero_model import (air_properties, airfoil_polar, parasite_drag_coefficient, reynolds_number,
                                        select_airfoil)
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.units import G0
from src.tools.sizing.mission_solver import (
    SizingDivergenceError,
    component_needs,
    reserve_fraction,
    size_aircraft,
)
from src.tools.sizing.topology import classify_group, select_airframe, select_propulsion
from tests.reference_designs import (CASES, G1_ELECTRIC_FW, G2_ELECTRIC_VTOL, G3_HYBRID_VTOL, REQ_FAILED,
                                     saved_kit_design)

GROUP1_MAX_KG: float = 9.07
GROUP2_MAX_KG: float = 24.95
GROUP3_MAX_KG: float = 599.0



@pytest.fixture(scope="module")
def g1() -> SizingOutput:
    return size_aircraft(G1_ELECTRIC_FW)


@pytest.fixture(scope="module")
def g2() -> SizingOutput:
    return size_aircraft(G2_ELECTRIC_VTOL)


@pytest.fixture(scope="module")
def g3() -> SizingOutput:
    return size_aircraft(G3_HYBRID_VTOL)


@pytest.fixture(scope="module")
def g2_vtail() -> SizingOutput:
    return size_aircraft(CASES["g2_vtail"])


@pytest.fixture(scope="module")
def g1_hand() -> SizingOutput:
    return size_aircraft(CASES["g1_hand"])


@pytest.fixture(scope="module")
def g1_epp_hand() -> SizingOutput:
    return size_aircraft(CASES["g1_epp_hand"])


# -------------------------------------------------------------- topology ---


@pytest.mark.parametrize(
    ("mtow", "group"),
    [(2.0, 1), (9.069, 1), (9.07, 2), (24.94, 2), (24.95, 3), (598.9, 3)],
)
def test_classify_group_boundaries(mtow: float, group: int) -> None:
    assert classify_group(mtow) == group


@pytest.mark.parametrize("mtow", [599.0, 0.0, -1.0])
def test_classify_group_rejects_out_of_range(mtow: float) -> None:
    with pytest.raises(ValueError):
        classify_group(mtow)


@pytest.mark.parametrize(("runway", "expected"), [(False, "quadplane_vtol"), (True, "fixed_wing")])
def test_auto_airframe_follows_runway(runway: bool, expected: str) -> None:
    req = G1_ELECTRIC_FW.model_copy(update={"runway_available": runway})
    assert select_airframe(req) == expected


def test_explicit_airframe_is_respected() -> None:
    req = G1_ELECTRIC_FW.model_copy(update={"airframe_topology": "quadplane_vtol"})
    assert select_airframe(req) == "quadplane_vtol"


@pytest.mark.parametrize(
    ("mtow", "hours", "expected"),
    [(10.0, 3.0, "electric"), (15.0, 2.0, "series_hybrid"), (10.0, 3.1, "series_hybrid")],
)
def test_auto_propulsion_rule(mtow: float, hours: float, expected: str) -> None:
    req = G1_ELECTRIC_FW.model_copy(update={"endurance_hours": hours})
    assert select_propulsion(req, mtow) == expected


@pytest.mark.parametrize(
    ("reynolds", "airfoil"),
    [(1.5e5, "sd7037"), (3e5, "mh32"), (1e6, "mh32"), (1.01e6, "naca4415")],
)
def test_reynolds_matched_airfoil(reynolds: float, airfoil: str) -> None:
    assert select_airfoil(reynolds) == airfoil


# ------------------------------------------------- reference cases (M2) ---


def test_group1_electric_fixed_wing(g1: SizingOutput) -> None:
    assert g1.mtow_kg < GROUP1_MAX_KG
    assert (g1.dod_group, g1.propulsion_type, g1.airframe_topology) == (1, "electric", "fixed_wing")
    assert g1.fuel_mass_kg == 0.0 and g1.hover_power_w == 0.0


def test_g2_electric_quadplane_reports_its_group_truthfully(g2: SizingOutput) -> None:
    # Step 1 re-pick (spec §5.1): sized with the rounded pack (Li-ion 18650 high-drain 12S20P, 10.80 kg) G2 lands at
    # 25.11 kg (wiring estimate on the shared CG station, rulings K-11 and its follow-up), over the 24.95 kg Group 2
    # line, and reports Group 3 (was 24.82 kg, Group 2, on the continuous estimate)
    # Task 17b re-pin (battery model; pack choice): on the cell catalogue's Molicel INR-21700-P50B 12S10P (9.12 kg) G2
    # lands at 22.853 kg, under the Group 2 line, and reports Group 2 (was 25.107 kg on Li-ion 18650 high-drain 12S20P,
    # Group 3)
    assert g2.mtow_kg == pytest.approx(22.853, rel=1e-3)
    assert g2.mtow_kg < GROUP2_MAX_KG
    assert (g2.dod_group, g2.propulsion_type, g2.airframe_topology) == (2, "electric", "quadplane_vtol")
    assert g2.hover_power_w > g2.cruise_power_w  # hover is the peak electrical load


def test_group3_hybrid_quadplane(g3: SizingOutput) -> None:
    assert GROUP2_MAX_KG <= g3.mtow_kg < GROUP3_MAX_KG
    assert (g3.dod_group, g3.propulsion_type, g3.airframe_topology) == (3, "series_hybrid", "quadplane_vtol")
    assert g3.fuel_mass_kg > 0.0 and g3.battery_mass_kg > 0.0 and g3.generator_power_w > 0.0


# ----------------------------------------------------- physics invariants ---


@pytest.mark.parametrize("case", list(CASES))
def test_stall_constraint_and_geometry(case: str, request: pytest.FixtureRequest) -> None:
    s: SizingOutput = request.getfixturevalue(case)
    assert s.v_stall_ms <= CASES[case].max_stall_speed_ms + 1e-6
    assert s.wingspan_m == pytest.approx((s.wing_area_m2 * s.aspect_ratio) ** 0.5, rel=1e-6)
    assert s.mean_chord_m == pytest.approx(s.wing_area_m2 / s.wingspan_m, rel=1e-6)
    assert s.v_loiter_ms > s.v_stall_ms
    assert 8.0 < s.assumed_ld_cruise < 30.0  # plausible small-UAV L/D band


@pytest.mark.parametrize("case", list(CASES))
def test_sizing_records_the_lift_coefficients_its_ld_assumed(case: str, request: pytest.FixtureRequest) -> None:
    s: SizingOutput = request.getfixturevalue(case)
    rho, _ = air_properties(CASES[case].service_ceiling_m)
    weight: float = s.mtow_kg * G0
    assert s.cl_cruise == pytest.approx(weight / (0.5 * rho * CASES[case].cruise_speed_ms**2 * s.wing_area_m2))
    assert s.cl_loiter == pytest.approx(weight / (0.5 * rho * s.v_loiter_ms**2 * s.wing_area_m2))
    k: float = 1.0 / (math.pi * s.oswald_e * s.aspect_ratio)
    assert s.assumed_ld_cruise == pytest.approx(s.cl_cruise / (s.cd0 + k * s.cl_cruise**2))


@pytest.mark.parametrize("case", list(CASES))
def test_stall_speed_holds_with_independent_low_re_polar(case: str, request: pytest.FixtureRequest) -> None:
    """Re-derive CLmax at the sea-level stall Reynolds number (not cruise Re) and check Vstall."""
    s: SizingOutput = request.getfixturevalue(case)
    req = CASES[case]
    rho, mu = air_properties(0.0)
    re_stall: float = reynolds_number(rho, req.max_stall_speed_ms, s.mean_chord_m, mu)
    cl_max: float = airfoil_polar(s.airfoil, float(f"{re_stall:.2g}")).cl_max_3d
    v_stall: float = math.sqrt(2.0 * s.mtow_kg * G0 / (rho * s.wing_area_m2 * cl_max))
    assert v_stall <= req.max_stall_speed_ms * 1.02  # 2%: Re rounding to 2 significant figures


def test_wing_grows_when_cruise_at_altitude_would_stall() -> None:
    """Slow cruise at a high ceiling: wing must keep cruise >= 1.2 x local stall speed."""
    req = G1_ELECTRIC_FW.model_copy(update={"service_ceiling_m": 6000.0, "cruise_speed_ms": 15.0})
    s = size_aircraft(req)
    rho_c, _ = air_properties(req.service_ceiling_m)
    cl_cruise: float = 2.0 * s.mtow_kg * G0 / (rho_c * req.cruise_speed_ms**2 * s.wing_area_m2)
    assert cl_cruise <= s.cl_max / 1.2**2 * 1.05  # cruise polar CLmax >= stall polar CLmax
    assert s.v_stall_ms < req.max_stall_speed_ms  # the cruise constraint, not stall, sized the wing


def test_airfoil_flip_flop_falls_back_to_conservative_polar(monkeypatch: pytest.MonkeyPatch,
                                                            caplog: pytest.LogCaptureFixture) -> None:
    flip = itertools.cycle(["mh32", "sd7037"])  # the pack loop sizes more often than a fixed list would cover
    monkeypatch.setattr(mission_solver, "select_airfoil", lambda _re: next(flip))
    with caplog.at_level(logging.WARNING, logger=mission_solver.__name__):
        s = size_aircraft(G1_ELECTRIC_FW)
    assert "did not settle" in caplog.text
    lowest = min(airfoil_polar(n, 2e5).cl_max_3d for n in ("mh32", "sd7037"))
    assert s.cl_max <= lowest * 1.1


def test_electric_fallback_reason_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    req = G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 30.0})
    with caplog.at_level(logging.INFO, logger=mission_solver.__name__):
        try:
            size_aircraft(req)
        except SizingDivergenceError as exc:
            assert isinstance(exc.__cause__, SizingDivergenceError)  # electric failure is chained
    assert "electric sizing failed" in caplog.text


@pytest.mark.parametrize("case", list(CASES))
def test_mass_closure(case: str, request: pytest.FixtureRequest) -> None:
    s: SizingOutput = request.getfixturevalue(case)
    total: float = s.empty_mass_kg + s.payload_mass_kg + s.battery_mass_kg + s.fuel_mass_kg
    assert total == pytest.approx(s.mtow_kg, rel=1e-3)


def test_electric_reserve_is_twenty_percent(g2: SizingOutput) -> None:
    used: float = sum(p.energy_j for p in g2.phases)
    assert g2.energy_reserve_fraction == pytest.approx(0.20)
    assert g2.battery_energy_j * (1 - 0.20) >= used * 0.999


def test_quadplane_has_six_phases_fixed_wing_four(g1: SizingOutput, g2: SizingOutput) -> None:
    assert [p.name for p in g2.phases] == ["VTOL_Takeoff", "Climb", "Ingress", "Loiter", "Egress", "VTOL_Land"]
    assert [p.name for p in g1.phases] == ["Climb", "Ingress", "Loiter", "Egress"]


def test_hybrid_fuel_burn_lightens_aircraft(g3: SizingOutput) -> None:
    ingress, egress = g3.phases[2], g3.phases[4]
    assert ingress.fuel_burned_kg > 0
    assert egress.propulsive_power_w < ingress.propulsive_power_w  # same speed, lighter aircraft


def test_hybrid_generator_covers_cruise_with_margin(g3: SizingOutput) -> None:
    # Generator is sized on the first (heaviest) cruise step of Ingress.
    assert g3.generator_power_w >= 1.15 * g3.phases[2].total_power_w
    assert g3.generator_power_w == pytest.approx(1.15 * g3.phases[2].total_power_w, rel=0.03)


def test_auto_propulsion_switches_to_hybrid_for_long_endurance() -> None:
    req = G2_ELECTRIC_VTOL.model_copy(update={"propulsion_type": "auto", "endurance_hours": 8.0})
    assert size_aircraft(req).propulsion_type == "series_hybrid"


def test_solver_is_deterministic() -> None:
    assert size_aircraft(G1_ELECTRIC_FW) == size_aircraft(G1_ELECTRIC_FW)


def test_higher_aspect_ratio_override_improves_ld(g1: SizingOutput) -> None:
    hi_ar = size_aircraft(G1_ELECTRIC_FW, {"aspect_ratio": 16.0})
    assert hi_ar.aspect_ratio == 16.0
    assert hi_ar.assumed_ld_cruise > g1.assumed_ld_cruise


def test_unknown_override_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown sizing override"):
        size_aircraft(G1_ELECTRIC_FW, {"wing_magic": 2.0})


@pytest.mark.parametrize("bad", [0.0, -3.0, float("nan")])
def test_non_physical_override_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="aspect_ratio"):
        size_aircraft(G1_ELECTRIC_FW, {"aspect_ratio": bad})


def test_infeasible_mission_raises_divergence() -> None:
    req = G1_ELECTRIC_FW.model_copy(
        update={"payload_mass_kg": 150.0, "endurance_hours": 40.0, "propulsion_type": "electric"}
    )
    with pytest.raises(SizingDivergenceError):
        size_aircraft(req)


# ------------------------------------------------ hand-off to the matcher ---


@pytest.mark.parametrize("case", list(CASES))
def test_catalog_can_supply_every_reference_design(case: str, request: pytest.FixtureRequest, tmp_path: Path) -> None:
    s: SizingOutput = request.getfixturevalue(case)
    db: Path = seed_database(tmp_path / "catalog.db")
    bom = select_bom(db, component_needs(s, CASES[case]))
    assert (bom.vtol_motor is not None) == (s.airframe_topology == "quadplane_vtol")
    assert (bom.ice_generator is not None) == (s.propulsion_type == "series_hybrid")


# The NextVision NightHawk2-UZ's datasheet mass (payload_catalog; user decision 2026-12-10, later-queue Task 13: the
# Raptor mission does not close on the kit's real masses)
EPP_REFERENCE_PAYLOAD_KG = 0.32


def test_epp_reference_design_carries_the_nighthawk2_uz_at_its_datasheet_mass(g1_epp_hand: SizingOutput,
                                                                              tmp_path: Path) -> None:
    assert g1_epp_hand.wing_material == "epp" and g1_epp_hand.launch_method == "hand"
    assert g1_epp_hand.payload_mass_kg == EPP_REFERENCE_PAYLOAD_KG  # decision 4: the datasheet mass
    bom = select_bom(seed_database(tmp_path / "catalog.db"), component_needs(g1_epp_hand, CASES["g1_epp_hand"]))
    assert bom.payload.mass_kg == EPP_REFERENCE_PAYLOAD_KG and "NightHawk2-UZ" in bom.payload.name


def test_reserve_fraction_override_resizes_the_energy_store() -> None:
    """Critic knob (M5): a larger reserve means more fuel (hybrid) or battery (electric), and is reported."""
    from tests.reference_designs import G1_ELECTRIC_FW, G3_HYBRID_VTOL

    for req in (G1_ELECTRIC_FW, G3_HYBRID_VTOL):
        base, tight = size_aircraft(req), size_aircraft(req, {"reserve_fraction": 0.30})
        assert tight.energy_reserve_fraction == 0.30 and tight.mtow_kg > base.mtow_kg
        store = (lambda s: s.fuel_mass_kg) if base.propulsion_type == "series_hybrid" else (lambda s: s.battery_mass_kg)
        assert store(tight) > store(base)
    with pytest.raises(ValueError, match="reserve_fraction"):
        size_aircraft(G1_ELECTRIC_FW, {"reserve_fraction": 0.9})


@pytest.mark.parametrize("name", sorted(CASES))
def test_default_assumptions_reproduce_the_reference_designs(name: str) -> None:
    req = CASES[name]
    assert size_aircraft(req).mtow_kg == size_aircraft(req, None, DEFAULT_ASSUMPTIONS).mtow_kg


def test_c_rate_drives_electric_vtol_battery_mass() -> None:
    req = REQ_FAILED.model_copy(update={"endurance_hours": 1.0, "combat_radius_km": 20.0, "cruise_speed_ms": 22.0})
    base = size_aircraft(req)
    fast = size_aircraft(req, None, DesignAssumptions(liion_power_cell_max_c_rate=5))
    # 2026-11-25 matched-propulsion re-baseline: 46.7 -> 32.3 kg and 15.9 -> 16.7 kg (matched hover and climb
    # efficiencies replace the fixed 0.72 x 0.85 and 0.68; see docs/superpowers/plans/
    # 2026-11-24-propulsion-rebaseline-notes.md); 2026-12-02 electrical re-baseline: 32.3 -> 28.7 kg and
    # 16.7 -> 20.3 kg (named avionics and wiring; docs/superpowers/plans/2026-12-01-electrical-rebaseline-notes.md);
    # 2026-12-02 final-review fixes: 28.7 -> 31.3 kg (regulated rails of ruling F-1, M5's shared current basis; same
    # notes file), the 5C case unchanged within its band (20.4 kg)
    # Step 1 re-pick (spec §5.1): 31.3 -> 23.7 kg and 20.3 -> 20.8 kg. Sizing books the rounded catalogue pack, each
    # cell derated to the editable C-rate (ruling K-5), and the matcher ranks a current-limited chemistry at its
    # current-limited mass (ruling K-13): at 3C the Li-ion packs are power-limited, so the match moves to LiPo (LiPo
    # pouch 5Ah 25C 8S7P); at 5C a Li-ion 18650 high-drain 8S13P carries the peak.
    # K-38 matched at own mass: 23.658 -> 23.724 kg and 20.784 -> 20.822 kg (each design re-sized with the operating
    # points matched at its own MTOW; same packs)
    # Payload placement Phase A Task 5 (4197bd1): the untyped Custom payload is internal and wired from the constant
    # section, not the nose bay: 23.724 -> 23.701 kg and 20.822 -> 20.801 kg (lighter wiring; same packs)
    # Task 17b re-pin (battery model; pack choice): 23.701 -> 20.200 kg on Molicel INR-21700-P50B 8S7P (was LiPo pouch
    # 5Ah 25C 8S7P) and 20.801 -> 19.764 kg (Molicel INR-18650-P30B 12S7P at 5C)
    assert base.mtow_kg == pytest.approx(20.0300, rel=1e-3)
    assert base.battery_pack_name == "Molicel INR-21700-P50B 8S7P"
    assert fast.mtow_kg == pytest.approx(19.764, rel=1e-3)
    assert fast.mtow_kg < base.mtow_kg


def test_specific_energy_and_efficiency_change_the_design() -> None:
    req = REQ_FAILED.model_copy(update={"endurance_hours": 3.0, "combat_radius_km": 50.0, "cruise_speed_ms": 22.0})
    better = size_aircraft(req, None, DesignAssumptions(liion_power_cell_max_c_rate=5))  # Task 13j: no specific energy
    # 23.1 before the 2026-11-23 boom re-baseline, 21.9 before the 2026-11-25 matched-propulsion re-baseline, 26.3
    # before the 2026-12-02 electrical re-baseline
    # Task 17b re-pin (battery model; pack choice): 28.0 -> 52.2 kg on Molicel INR-21700-P50B 14S21P. That cell is not
    # power-limited at 3 h, so the C-rate no longer moves this design: the default one is the same (was more than twice
    # as heavy, 46.7 kg). Narrowed: a higher C-rate never makes it heavier.
    assert better.mtow_kg == pytest.approx(52.2, rel=0.03)
    assert size_aircraft(req).mtow_kg >= better.mtow_kg
    # 4 h closes on that cell now (158.5 kg); 5 h spirals (Task 17b, battery model; was 4 h)
    with pytest.raises(SizingDivergenceError):
        size_aircraft(req.model_copy(update={"endurance_hours": 5.0}))


def test_reserve_comes_from_assumptions_unless_overridden() -> None:
    a = DesignAssumptions(battery_reserve_fraction=0.30)
    assert reserve_fraction({}, "electric", a) == 0.30
    assert reserve_fraction({"reserve_fraction": 0.25}, "electric", a) == 0.25
    assert reserve_fraction({}, "series_hybrid", a) == 0.10


def test_slow_or_oscillating_fixed_point_now_converges(monkeypatch: pytest.MonkeyPatch) -> None:
    req = REQ_FAILED.model_copy(update={"endurance_hours": 1.0, "combat_radius_km": 20.0})  # 30 m/s: oscillated
    calls: list[tuple[float, float]] = []
    real_evaluate = mission_solver._evaluate

    def spy(mtow: float, design: object) -> object:
        ev = real_evaluate(mtow, design)  # type: ignore[arg-type]
        calls.append((mtow, ev.mtow_out))
        return ev

    monkeypatch.setattr(mission_solver, "_evaluate", spy)
    sizing = size_aircraft(req)
    assert 10.0 < sizing.mtow_kg < 150.0
    # The returned evaluation is a converged one, though not necessarily the last computed: a pack or propulsion cycle
    # reuses a stored evaluation (rulings K-6, K-10).
    converged = [(m_in, m_out) for m_in, m_out in calls if m_out == pytest.approx(sizing.mtow_kg, rel=1e-12)]
    assert converged and all(abs(m_out - m_in) <= 1e-6 * m_in for m_in, m_out in converged)


def test_genuine_spirals_still_raise() -> None:
    with pytest.raises(SizingDivergenceError, match="mass spiral"):
        size_aircraft(REQ_FAILED)


# --- synthetic maps exercising the damping and root-find fallback in isolation ---

def _fake_design() -> SimpleNamespace:
    # avionics mass 0: the seed (4 x (payload + avionics) + 1) stays 5 kg, as these maps were written for
    return SimpleNamespace(req=SimpleNamespace(payload_mass_kg=1.0), avionics=SimpleNamespace(mass_kg=0.0),
                           propulsion="electric", airframe="fixed_wing")


def _patch_map(monkeypatch: pytest.MonkeyPatch, f: Callable[[float], float]) -> None:
    monkeypatch.setattr(mission_solver, "_evaluate",
                        lambda mtow, design: SimpleNamespace(mtow_in=mtow, mtow_out=f(mtow)))


def test_is_oscillating_requires_a_full_alternating_window() -> None:
    window = mission_solver.OSCILLATION_WINDOW
    alternating = [1 if i % 2 == 0 else -1 for i in range(window)]
    assert mission_solver._is_oscillating(alternating)
    assert not mission_solver._is_oscillating(alternating[:-1])  # short window
    assert not mission_solver._is_oscillating([*alternating[:-1], alternating[-2]])  # one repeat
    assert not mission_solver._is_oscillating([1] * window)


def test_overshooting_map_halves_damping_then_converges(monkeypatch: pytest.MonkeyPatch) -> None:
    # f' = -4: the damping-0.5 iteration has slope -1.5 (alternating, diverging); 0.25 gives slope -0.25.
    _patch_map(monkeypatch, lambda m: 50.0 - 4.0 * m)
    real = mission_solver._is_oscillating
    detections: list[bool] = []
    monkeypatch.setattr(mission_solver, "_is_oscillating", lambda s: detections.append(real(s)) or detections[-1])
    monkeypatch.setattr(mission_solver, "_root_find", lambda *a: pytest.fail("fallback must not run"))
    ev = mission_solver._converge(_fake_design())  # type: ignore[arg-type]
    assert any(detections)
    assert ev.mtow_out == pytest.approx(10.0, rel=1e-6)


def _spy_root_find(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    ran: list[bool] = []
    real = mission_solver._root_find
    monkeypatch.setattr(mission_solver, "_root_find", lambda *a: ran.append(True) or real(*a))
    return ran


def test_slow_contraction_uses_upward_bracket_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_map(monkeypatch, lambda m: m + 0.001 * (10.0 - m))  # fixed point 10 above the start, f' = 0.999
    ran = _spy_root_find(monkeypatch)
    ev = mission_solver._converge(_fake_design())  # type: ignore[arg-type]
    assert ran
    assert ev.mtow_out == pytest.approx(10.0, rel=1e-6)


def test_slow_contraction_uses_downward_bracket_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_map(monkeypatch, lambda m: m - 0.001 * (m - 3.0))  # fixed point 3 below the start
    ran = _spy_root_find(monkeypatch)
    ev = mission_solver._converge(_fake_design())  # type: ignore[arg-type]
    assert ran
    assert ev.mtow_out == pytest.approx(3.0, rel=1e-6)


def test_rootless_growing_map_raises_mass_spiral(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_map(monkeypatch, lambda m: m + 1.0)
    with pytest.raises(SizingDivergenceError, match="mass spiral"):
        mission_solver._converge(_fake_design())  # type: ignore[arg-type]


def test_rootless_shrinking_map_raises_mass_collapse(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_map(monkeypatch, lambda m: m * 0.999)
    with pytest.raises(SizingDivergenceError, match="mass collapse"):
        mission_solver._converge(_fake_design())  # type: ignore[arg-type]


@pytest.mark.parametrize("case", ["g1", "g2"])
def test_sizing_output_carries_the_requested_cruise_speed(case: str) -> None:
    assert size_aircraft(CASES[case]).v_cruise_ms == CASES[case].cruise_speed_ms


def test_vne_ratio_is_shared_from_the_aero_model() -> None:
    from src.tools.flight_control import flight_model
    from src.tools.sizing.aero_model import VNE_TO_CRUISE

    assert VNE_TO_CRUISE == 1.4 and flight_model.VNE_TO_CRUISE is VNE_TO_CRUISE


def test_hand_launch_over_group1_fails_sizing() -> None:
    req = OperationalRequirements.model_validate({**G2_ELECTRIC_VTOL.model_dump(), "airframe_topology": "fixed_wing",
                                                  "runway_available": False, "launch_method": "hand"})
    with pytest.raises(SizingDivergenceError, match=r"hand launch.*9\.07 kg"):  # G2 sizes to ~22 kg
        size_aircraft(req)


def test_hand_launched_g1_sizes_with_launch_recorded() -> None:
    req = OperationalRequirements.model_validate({**G1_ELECTRIC_FW.model_dump(), "runway_available": False,
                                                  "launch_method": "hand"})
    assert size_aircraft(req).launch_method == "hand"


@pytest.mark.parametrize(("req", "expected"), [(G1_ELECTRIC_FW, "runway"), (G2_ELECTRIC_VTOL, "vertical")])
def test_sizing_records_the_resolved_launch(req: OperationalRequirements, expected: str) -> None:
    assert size_aircraft(req).launch_method == expected


def test_sizing_records_gear_kind() -> None:
    hand = OperationalRequirements.model_validate({**G1_ELECTRIC_FW.model_dump(), "runway_available": False,
                                                   "launch_method": "hand"})
    hand_sizing = size_aircraft(hand)
    assert hand_sizing.gear_kind == "none" and hand_sizing.empty_mass_breakdown["landing_gear"] == 0.0
    runway = size_aircraft(G1_ELECTRIC_FW)
    assert runway.gear_kind == "tricycle" and runway.empty_mass_breakdown["landing_gear"] > 0.0


@pytest.mark.parametrize(("launch", "wrong_gear"), [("hand", "tricycle"), ("runway", "none"), ("vertical", "none")])
def test_gear_kind_must_match_the_launch_method(launch: str, wrong_gear: str) -> None:
    """gear_kind is kept so saved records load, but it cannot drift from launch_method: hand -> none, else tricycle."""
    record = size_aircraft(G1_ELECTRIC_FW).model_dump()
    with pytest.raises(ValueError, match="gear_kind"):
        SizingOutput.model_validate({**record, "launch_method": launch, "gear_kind": wrong_gear})
    legacy = {k: v for k, v in record.items() if k not in ("launch_method", "gear_kind")}
    assert SizingOutput.model_validate(legacy).gear_kind == "tricycle"  # pre-hand-launch record: runway, gear


# ------------------------------------------------- explicit booms and stopped-rotor drag (phase-2 re-baseline) ---

TUBE_WALL_KG_M2: float = 1.6  # 1 mm carbon wall at 1600 kg/m^3, the spec value the model must use
# The old lump QUADPLANE_DRAG_PENALTY sat inside the misc factor; lift booms + stopped rotors take its place, so G2's
# increment is 0.008 before the factor, i.e. MISC_DRAG_FACTOR * 0.008 in total CD0.
QUADPLANE_INCREMENT_BEFORE_MISC: float = 0.008


def _tube_mass_kg(count: int, length_m: float, diameter_m: float) -> float:
    return count * length_m * TUBE_WALL_KG_M2 * math.pi * diameter_m


def _geometry_of(s: SizingOutput) -> "mass_model.Geometry":
    """The sizing geometry, rebuilt from the output fields."""
    return mass_model.Geometry(
        wing_area_m2=s.wing_area_m2, aspect_ratio=s.aspect_ratio, wingspan_m=s.wingspan_m,
        mean_chord_m=s.mean_chord_m, pod=sized_pod(s),
        horizontal_tail_area_m2=s.horizontal_tail_area_m2, vertical_tail_area_m2=s.vertical_tail_area_m2,
        tail_arm_m=s.tail_arm_m, tail_surfaces=s.tail_surfaces, prop_reference_m=s.fuselage_diameter_m,
    )


def quadplane_drag_increment(s: SizingOutput, req: OperationalRequirements = G2_ELECTRIC_VTOL) -> float:
    """Total CD0 (misc factor included) with the lift booms and stopped rotors minus CD0 with neither (tail boom kept
    in both)."""
    booms = mass_model.sizing_booms(_geometry_of(s), layout_spec(s.airframe_layout), s.rotor_diameter_m)
    tail_only = mass_model.sizing_booms(_geometry_of(s), layout_spec(s.airframe_layout), 0.0)
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    common = dict(wing_area_m2=s.wing_area_m2, tail_area_m2=s.horizontal_tail_area_m2 + s.vertical_tail_area_m2,
                  profile_cd=0.01, pod=sized_pod(s),
                  fuselage_reynolds=reynolds_number(rho, req.cruise_speed_ms, s.fuselage_length_m, mu))
    with_rotors = parasite_drag_coefficient(**common, booms=booms, rotor_count=mission_solver.VTOL_ROTOR_COUNT,
                                            rotor_diameter_m=s.rotor_diameter_m)
    clean = parasite_drag_coefficient(**common, booms=tail_only, rotor_count=0, rotor_diameter_m=0.0)
    return with_rotors - clean


def test_tail_boom_is_an_explicit_tube(g1: SizingOutput) -> None:
    boom = layout_from_sizing(g1).tail_boom
    assert boom is not None
    assert g1.empty_mass_breakdown["tail_boom"] == pytest.approx(
        _tube_mass_kg(1, boom.length_m, boom.diameter_m), rel=1e-6)
    assert "lift_booms" not in g1.empty_mass_breakdown


def test_breakdown_sums_to_empty_mass(g1: SizingOutput, g2: SizingOutput) -> None:
    for s in (g1, g2):
        assert sum(s.empty_mass_breakdown.values()) == pytest.approx(s.empty_mass_kg, rel=1e-9)


def test_lift_booms_replace_boom_fraction(g2: SizingOutput) -> None:
    lift = layout_from_sizing(g2).vtol_booms
    assert g2.empty_mass_breakdown["lift_booms"] == pytest.approx(
        _tube_mass_kg(len(lift), lift[0].length_m, lift[0].diameter_m), rel=1e-6)
    assert not hasattr(mass_model, "BOOM_FRACTION")


def test_stopped_rotor_term_calibrated_on_g2(g2: SizingOutput) -> None:
    # post-factor comparison: what the old lump contributed to total CD0 (~0.0092), on the G2 the term was fitted to
    # (master df94b76: 0.603 m rotors). The matched G2's 0.711 m rotors add more (0.0102 at the 2026-11-25 re-baseline).
    old_lump_in_cd0 = aero_model.MISC_DRAG_FACTOR * QUADPLANE_INCREMENT_BEFORE_MISC
    _, calibration_g2, _ = saved_kit_design("g2")
    assert quadplane_drag_increment(calibration_g2) == pytest.approx(old_lump_in_cd0, abs=1e-4)
    assert g2.rotor_diameter_m > calibration_g2.rotor_diameter_m
    assert quadplane_drag_increment(g2) > quadplane_drag_increment(calibration_g2)
    assert not hasattr(aero_model, "QUADPLANE_DRAG_PENALTY")


def test_boom_drag_raises_cd0_by_the_tube_wetted_area() -> None:
    boom = mass_model.BoomSet(count=2, length_m=1.0, diameter_m=0.03, name="lift_booms")
    common = dict(wing_area_m2=1.0, tail_area_m2=0.2, profile_cd=0.01, pod=PodShape.round_pod(0.2, 1.5),
                  fuselage_reynolds=2e6)
    bare = parasite_drag_coefficient(**common, booms=(), rotor_count=0, rotor_diameter_m=0.0)
    with_boom = parasite_drag_coefficient(**common, booms=(boom,), rotor_count=0, rotor_diameter_m=0.0)
    form = aero_model.body_form_factor(boom.length_m / boom.diameter_m)  # pinned by test_body_form_factor_is_raymers
    reynolds = 2e6 * boom.length_m / 1.5  # same Re per metre as the fuselage, on the boom length
    expected = aero_model.MISC_DRAG_FACTOR * 2 * aero_model.turbulent_skin_friction(reynolds) * form * (
        math.pi * boom.diameter_m * boom.length_m)
    assert with_boom - bare == pytest.approx(expected, rel=1e-12)


def test_body_form_factor_is_raymers() -> None:
    """1 + 60 / f^3 + f / 400 (Raymer), pinned at fineness 10 and 33.3 (a typical lift boom)."""
    assert aero_model.body_form_factor(10.0) == pytest.approx(1.0 + 0.06 + 0.025, rel=1e-12)
    assert aero_model.body_form_factor(100.0 / 3.0) == pytest.approx(1.0 + 60.0 / (100.0 / 3.0) ** 3 + 1.0 / 12.0,
                                                                     rel=1e-12)


def test_fixed_wing_has_no_lift_booms(g1: SizingOutput) -> None:
    booms = mass_model.sizing_booms(_geometry_of(g1), layout_spec(g1.airframe_layout), 0.0)
    assert [b.name for b in booms] == ["tail_boom"]


def test_no_tail_boom_when_the_tail_sits_on_the_pod(g1: SizingOutput) -> None:
    geom = _geometry_of(g1)
    short_arm = tuple(s.model_copy(update={"arm_m": 0.2 * g1.fuselage_length_m}) for s in geom.tail_surfaces)
    booms = mass_model.sizing_booms(dataclasses.replace(geom, tail_surfaces=short_arm),
                                    layout_spec(g1.airframe_layout), 0.0)
    assert booms == ()


def test_hand_launched_g1_stalls_below_the_throw_speed_with_margin() -> None:
    """A thrown aircraft must stall at or below HAND_LAUNCH_SPEED / HAND_LAUNCH_STALL_MARGIN at the take-off site."""
    from src.tools.sizing.topology import HAND_LAUNCH_SPEED_MS, HAND_LAUNCH_STALL_MARGIN
    hand = OperationalRequirements.model_validate({**G1_ELECTRIC_FW.model_dump(), "runway_available": False,
                                                   "launch_method": "hand"})
    limit = HAND_LAUNCH_SPEED_MS / HAND_LAUNCH_STALL_MARGIN
    sized, runway = size_aircraft(hand), size_aircraft(G1_ELECTRIC_FW)
    assert sized.v_stall_takeoff_ms <= limit + 1e-6 and sized.v_stall_ms <= limit * 1.05
    assert runway.v_stall_ms > limit  # the runway G1 is unchanged (it stalls at max_stall_speed_ms)
    assert sized.wing_area_m2 > runway.wing_area_m2


# --------------------------------------- hand launch assumes 30 % laminar flow (phase 2, Task 9 fix round 2) ---
from src.tools.sizing.aero_model import profile_drag_cd  # noqa: E402
from src.tools.sizing.topology import HAND_LAUNCH_LAMINAR_FRACTION, surface_laminar_fraction  # noqa: E402


def test_only_a_hand_launch_assumes_a_laminar_fraction() -> None:
    assert HAND_LAUNCH_LAMINAR_FRACTION == 0.30
    assert surface_laminar_fraction("hand") == HAND_LAUNCH_LAMINAR_FRACTION
    assert surface_laminar_fraction("runway") is None and surface_laminar_fraction("vertical") is None


def test_profile_drag_is_free_transition_unless_a_laminar_fraction_is_given() -> None:
    free = airfoil_polar("mh32", 3.8e5).cd_min
    assert profile_drag_cd("mh32", 3.8e5, None) == free
    tripped = profile_drag_cd("mh32", 3.8e5, HAND_LAUNCH_LAMINAR_FRACTION)
    assert tripped > 1.4 * free  # transition forced at 30 % chord: most of the laminar bucket is gone


def _profile_cd_used(case: str, monkeypatch: pytest.MonkeyPatch) -> tuple[SizingOutput, float]:
    seen: list[float] = []
    real = mission_solver.parasite_drag_terms

    def spy(*args, **kwargs):  # (wing area, tail area, profile cd, ...; wing_profile_delta since Task 6e)
        seen.append(args[2])
        return real(*args, **kwargs)

    monkeypatch.setattr(mission_solver, "parasite_drag_terms", spy)  # Task 13r: the terms, then their sum
    return mission_solver.size_aircraft(CASES[case]), seen[-1]


def test_hand_launched_sizing_uses_the_30_percent_laminar_profile_drag(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, float, float]] = []
    real = mission_solver.profile_drag_cd

    def spy(name: str, reynolds: float, laminar_fraction: float) -> float:
        calls.append((name, reynolds, laminar_fraction))
        return real(name, reynolds, laminar_fraction)

    monkeypatch.setattr(mission_solver, "profile_drag_cd", spy)
    sizing, used = _profile_cd_used("g1_hand", monkeypatch)
    name, reynolds, fraction = calls[-1]  # the solver's own airfoil and Reynolds number on the final pass
    assert (name, fraction) == (sizing.airfoil, HAND_LAUNCH_LAMINAR_FRACTION)
    assert used == profile_drag_cd(name, reynolds, HAND_LAUNCH_LAMINAR_FRACTION)
    assert used > airfoil_polar(name, reynolds).cd_min


@pytest.mark.parametrize("case", ["g1", "g2", "g2_vtail"])
def test_runway_and_vertical_designs_keep_free_transition_profile_drag(case: str,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    """The tripped-profile path is never consulted: these designs size exactly as before (goldens unchanged)."""
    def tripped(*args):
        raise AssertionError(f"{case} must keep NeuralFoil's free-transition cd_min")

    monkeypatch.setattr(mission_solver, "profile_drag_cd", tripped)
    assert mission_solver.size_aircraft(CASES[case]).launch_method != "hand"


# ------------------------------------------------- the propeller limits stay with the weight, not the pod ---
def test_the_propeller_limit_does_not_follow_the_pod(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same design with a pod half as wide keeps its propeller limit; the minimum pod width still raises it."""
    seen: list = []
    real = mission_solver._match_context

    def spy(ev):  # noqa: ANN001, ANN202
        seen.append(ev)
        return real(ev)

    monkeypatch.setattr(mission_solver, "_match_context", spy)
    size_aircraft(G1_ELECTRIC_FW)
    ev, geom = seen[0], seen[0].aero.geom
    limit = real(ev).max_cruise_prop_diameter_m
    assert limit == 3.0 * mass_model.prop_reference_diameter_m(ev.mtow_in, 1.0, 0.0)
    slim = dataclasses.replace(geom, pod=PodShape.flat(0.5 * geom.pod.width_m, 0.08, geom.pod.length_m))
    slim_ev = dataclasses.replace(ev, aero=dataclasses.replace(ev.aero, geom=slim))
    assert real(slim_ev).max_cruise_prop_diameter_m == limit
    seen.clear()
    size_aircraft(G1_ELECTRIC_FW, {"min_pod_diameter_m": 0.2})
    assert {real(e).max_cruise_prop_diameter_m for e in seen} == {3.0 * 0.2}


def test_the_first_passs_propeller_estimate_does_not_follow_the_pod() -> None:
    spec = layout_spec("pod_boom_tractor")
    geom = mass_model.size_geometry(4.0, 0.5, 10.0, 0.5, 0.04, 1.0, spec)
    slim = dataclasses.replace(geom, pod=PodShape.flat(0.5 * geom.pod.width_m, 0.08, geom.pod.length_m))
    gear = mass_model.sizing_gear(slim, spec, "runway")
    diameter = mass_model.PROP_TO_FUSELAGE_DIAMETER_RATIO * mass_model.prop_reference_diameter_m(4.0, 1.0, 0.0)
    assert gear.base_leg_height_m == pytest.approx(1.25 * diameter / 2)
    unknown = dataclasses.replace(geom, prop_reference_m=None)
    with pytest.raises(ValueError, match="propeller"):
        mass_model.sizing_gear(unknown, spec, "runway")
    assert mass_model.sizing_gear(unknown, spec, "runway", 0.3).kind == "tricycle"  # a matched one needs no estimate
