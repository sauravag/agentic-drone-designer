"""EPP foam sizing: foam mass, the shared spar-tube selection, and the bare-foam drag factor (sizing + VSPAERO)."""

import importlib.util
import math
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.fabrication.tubes import load_cases, tube_ratio, wing_gust_torques
from src.tools.fabrication.wing_stiffness import wing_stiffness
from src.tools.sizing import aero_model
from src.tools.sizing.aero_model import (EPP_SURFACE_DRAG_FACTOR, MISC_DRAG_FACTOR, corner_drag_factor,
                                         parasite_drag_coefficient, surface_drag_factor, with_surface_drag_factor)
from src.tools.sizing.epp_mass import (FOAM_VOLUME_FACTOR, EppFoam, airfoil_thickness_ratio, epp_block_mass_kg,
                                       epp_surface_mass_kg, epp_tail_spar_mass_kg, epp_wing_spar_mass_kg,
                                       tail_panel_inputs, wing_spar_inputs)
from src.tools.sizing.errors import SizingDivergenceError
from src.tools.sizing.layouts import TAIL_AIRFOIL_NAME
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures.gust_loads import wing_gust_basis, wing_gust_cases
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.spar_tube import (SparTubeError, TailPanelInputs, epp_tail_spar, epp_wing_spar,
                                            spar_station_thickness_ratio, tail_flutter_panel, tail_spar_mass_kg)
from tests.reference_designs import G1_ELECTRIC_FW, G1_HAND_LAUNCH

SETTINGS = DEFAULT_FABRICATION
# A hand-launched mission light enough for the foam wing to close (the reference G1 hand launch does not, below).
LIGHT = {"payload_mass_kg": 0.5, "endurance_hours": 1.0}


def _req(material: str, **changes: Any) -> OperationalRequirements:
    return OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "wing_material": material, **changes})


@pytest.fixture(scope="module")
def built_up():
    return size_aircraft(_req("built_up", **LIGHT))


@pytest.fixture(scope="module")
def epp():
    return size_aircraft(_req(EPP_WING, **LIGHT))


def test_epp_wing_mass_is_foam_volume_times_density() -> None:
    mass = epp_surface_mass_kg(area_m2=0.5, mean_chord_m=0.2, thickness_ratio=0.09, density_kg_m3=45.0)
    assert mass == pytest.approx(FOAM_VOLUME_FACTOR * 0.09 * 0.2 * 0.5 * 45.0)
    assert mass == pytest.approx(0.68 * 0.09 * 0.1 * 45.0)  # 0.68 x t/c x chord x area x density


def test_epp_block_mass_is_pad_plus_nose_block() -> None:
    """The blocks are sized by the kit's impact rules (`foam_impact`) and massed at the block density; a heavier
    aircraft needs at least as much foam."""
    foam = EppFoam(45.0, 60.0, 0.09, 0.10, 18.0, 8.3, 12.0, wing_airfoil="sd7037", v_stall_takeoff_ms=8.3)
    mass = epp_block_mass_kg(2.0, PodShape.round_pod(0.114, 0.8), 0.55, foam)
    assert 0.0 < mass < 0.3
    denser = replace(foam, block_density_kg_m3=120.0)
    assert epp_block_mass_kg(2.0, PodShape.round_pod(0.114, 0.8), 0.55, denser) == pytest.approx(
        2.0 * mass)
    assert epp_block_mass_kg(4.0, PodShape.round_pod(0.114, 0.8), 0.55, foam) >= mass


def _wing_inputs(mtow: float = 7.1, span: float = 4.25, area: float = 1.5, v_cruise: float = 18.0,
                 airfoil: str = "naca4415"):
    """A G1-class wing; the 15 % section leaves room for a uniform tube to the tip (thin sections step down:
    tests/test_epp_stiffness.py)."""
    return wing_spar_inputs(mtow, area, span, span * span / area, PodShape.round_pod(0.114, 0.8), v_cruise, airfoil,
                            v_stall_ms=8.3, v_loiter_ms=12.0)


def test_wing_spar_is_the_smallest_stock_tube_passing_strength_and_stiffness() -> None:
    wing = _wing_inputs()
    spar = epp_wing_spar(wing, SETTINGS)
    assert spar.stiffness.passes and not spar.stiffness.dbox
    (member,) = spar.plan.segments  # a uniform tube fits this thick wing
    # Task 17 (group (c) ruling): "fails strength" over the cases the spar choice loads, the gust cases included
    gusts = wing_gust_torques(wing_gust_cases(wing.gust_basis()), wing.mtow_kg, wing.semi_span_m, wing.chord_at,
                              SETTINGS)
    for tube in (t for t in SETTINGS.tubes if (t.od_m, t.area_m2) < (member.tube.od_m, member.tube.area_m2)):
        plan = replace(spar.plan, segments=(replace(member, tube=tube),))
        report = wing_stiffness(plan, None, None, wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.aspect_ratio,
                                wing.v_cruise_ms, SETTINGS)
        weak = tube_ratio(tube, load_cases(wing.mtow_kg, wing.semi_span_m, wing.joint_y_m, None, None, SETTINGS,
                                           gusts=gusts), SETTINGS) > 1.0
        assert weak or not report.passes  # every smaller tube fails strength or a stiffness check
    # the reviewer's pick was 24x20; Task 6 (Task 17 re-pin): the V_C gust cases took it to 28x24
    # (task17-logs/e/epp-sizing-probe.log); re-pinned (gust cap, cbee9ada: the up-gust capped by the wing's lift)
    # 28x24 -> 24x20
    assert (round(member.tube.od_m * 1e3), round(member.tube.id_m * 1e3)) == (24, 20)


def test_wing_spar_mass_is_the_shared_selection_as_cut() -> None:
    wing = _wing_inputs()
    spar = epp_wing_spar(wing, SETTINGS)
    assert epp_wing_spar_mass_kg(wing, SETTINGS) == pytest.approx(spar.mass_kg(SETTINGS))
    (member,) = spar.plan.segments
    both = 2.0 * member.tube.area_m2 * wing.semi_span_m * SETTINGS.carbon_density_kg_m3  # centreline to tip
    # about 0.9 kg for the 7 kg, 4.25 m wing on the reviewer's 24x20 (0.91 kg); Task 6 (Task 17 re-pin): 1.111 kg on
    # the gust-sized 28x24 (task17-logs/e/epp-sizing-probe.log); re-pinned (gust cap, cbee9ada) 1.1109 -> 0.9400 kg on
    # the 24x20 the capped gust leaves
    assert both == pytest.approx(0.939964521954066, rel=1e-6)
    assert spar.mass_kg(SETTINGS) > both  # plus the sockets


def test_wing_spar_refuses_when_no_stock_tube_is_stiff_enough() -> None:
    with pytest.raises(SparTubeError, match="too flexible.*aileron reversal"):
        epp_wing_spar(_wing_inputs(mtow=7.0, span=8.0, area=5.3), SETTINGS)


def _tail_panel(load_n: float) -> TailPanelInputs:
    return TailPanelInputs(load_n, 0.4, 0.2, 0.6, spar_station_thickness_ratio(TAIL_AIRFOIL_NAME), surface="htail",
                           panel=tail_flutter_panel(0.4, 0.2, 0.6, TAIL_AIRFOIL_NAME),
                           v_cruise_ms=G1_ELECTRIC_FW.cruise_speed_ms, altitude_m=default_service_ceiling_m())


def test_tail_spar_is_strength_sized_per_panel() -> None:
    light = epp_tail_spar(_tail_panel(5.0), SETTINGS)
    heavy = epp_tail_spar(_tail_panel(100.0), SETTINGS)
    assert heavy[0].tube.area_m2 >= light[0].tube.area_m2
    assert tail_spar_mass_kg(heavy, SETTINGS) >= tail_spar_mass_kg(light, SETTINGS)
    with pytest.raises(SparTubeError, match="tail panel load"):
        epp_tail_spar(_tail_panel(1e6), SETTINGS)


def test_epp_sizing_books_foam_wing_and_tail_with_their_spars(epp: Any) -> None:
    breakdown = epp.empty_mass_breakdown
    wing_t = airfoil_thickness_ratio(epp.airfoil)
    foam = FOAM_VOLUME_FACTOR * wing_t * epp.mean_chord_m * epp.wing_area_m2 * epp.epp_panel_density_kg_m3
    spar = epp_wing_spar_mass_kg(wing_spar_inputs(epp.mtow_kg, epp.wing_area_m2, epp.wingspan_m, epp.aspect_ratio,
                                                  sized_pod(epp), epp.v_cruise_ms, epp.airfoil,
                                                  v_stall_ms=epp.v_stall_ms, v_loiter_ms=epp.v_loiter_ms), SETTINGS)
    assert breakdown["wing"] == pytest.approx(foam + spar, rel=1e-6)
    tail_t = airfoil_thickness_ratio(TAIL_AIRFOIL_NAME)
    assert tail_t == pytest.approx(0.100, abs=0.002)  # the tail section is NACA 0010, not the wing's airfoil
    tail_foam = sum(epp_surface_mass_kg(t.area_m2, t.area_m2 / t.span_m, tail_t, epp.epp_panel_density_kg_m3)
                    for t in epp.tail_surfaces)
    assert breakdown["tail"] > tail_foam  # plus the tail spar tubes (strength-sized, R35 or the tail gust)


def test_epp_tail_spar_mass_is_positive_per_surface(epp: Any) -> None:
    foam = EppFoam(45.0, 60.0, 0.09, 0.10, 18.0, 8.3, 12.0, wing_airfoil="sd7037")
    assert all(epp_tail_spar_mass_kg(t, foam, wing_gust_basis(epp), SETTINGS) > 0.0 for t in epp.tail_surfaces)


def test_epp_tail_panel_inputs_follow_the_cad_tail_planform(epp: Any) -> None:
    foam = EppFoam(45.0, 60.0, 0.09, 0.10, 18.0, 8.3, 12.0, wing_airfoil="sd7037")
    for surface in epp.tail_surfaces:
        panel = tail_panel_inputs(surface, foam, wing_gust_basis(epp), SETTINGS)
        panels = 2 if surface.is_symmetric else 1
        mean = 0.5 * (panel.root_chord_m + panel.chord_at(panel.semi_span_m))
        assert mean * panel.semi_span_m * panels == pytest.approx(surface.area_m2)  # trapezoid of the right area
        assert panel.spar_thickness_ratio == pytest.approx(spar_station_thickness_ratio(TAIL_AIRFOIL_NAME))


def test_epp_mass_breakdown_has_no_film_rib_or_dbox_share(epp: Any, built_up: Any) -> None:
    extra = set(epp.empty_mass_breakdown) - set(built_up.empty_mass_breakdown)
    assert extra == {"foam_blocks"}
    assert not any(word in key for key in epp.empty_mass_breakdown for word in ("film", "rib", "dbox", "stringer"))
    assert set(built_up.empty_mass_breakdown) - set(epp.empty_mass_breakdown) == set()


def test_built_up_sizing_unchanged(built_up: Any) -> None:
    assert "foam_blocks" not in built_up.empty_mass_breakdown
    assert built_up.wing_material == "built_up"
    plain = size_aircraft(G1_ELECTRIC_FW)
    assert "foam_blocks" not in plain.empty_mass_breakdown


def test_reference_hand_launch_with_a_foam_wing_does_not_close_and_says_why() -> None:
    """The grounded spar (strength + stiffness + socket) leaves the 1 kg / 2 h G1 hand-launch mission with no MTOW
    root: a readable sizing error, not a crash and not a tuned coefficient."""
    with pytest.raises(SizingDivergenceError, match=r"EPP foam wing does not close within the 9\.07 kg "
                                                    r"hand-launch limit.*no stock spar works"):
        size_aircraft(_req(EPP_WING))


def test_drag_factor_multiplies_wing_and_tail_profile_drag_in_sizing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    real = aero_model.parasite_drag_terms

    def spy(wing_area_m2, tail_area_m2, profile_cd, *rest, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN202
        seen.append(profile_cd)
        return real(wing_area_m2, tail_area_m2, profile_cd, *rest, **kwargs)  # wing_profile_delta since Task 6e

    from src.tools.sizing import mission_solver
    raw: list[float] = []
    real_profile = mission_solver.profile_drag_cd

    def raw_spy(*args):  # noqa: ANN002, ANN202
        raw.append(real_profile(*args))
        return raw[-1]

    monkeypatch.setattr(mission_solver, "parasite_drag_terms", spy)  # Task 13r: the terms, then their sum
    monkeypatch.setattr(mission_solver, "profile_drag_cd", raw_spy)
    size_aircraft(_req("built_up", **LIGHT))
    assert seen[-1] == pytest.approx(raw[-1])  # built-up: the profile drag as computed
    seen.clear()
    raw.clear()
    size_aircraft(_req(EPP_WING, **LIGHT))
    # within the same evaluation (same airfoil and Re), not across two designs whose chords differ (Task 3 fix
    # round 2: the re-sized designs' Re differ by more than the old 2 % cross-design tolerance allowed)
    assert seen[-1] == pytest.approx(EPP_SURFACE_DRAG_FACTOR * raw[-1])


def test_surface_drag_factor_values() -> None:
    assert surface_drag_factor(EPP_WING) == EPP_SURFACE_DRAG_FACTOR == 1.15
    assert surface_drag_factor("built_up") == 1.0


def test_sizing_cd0_delta_is_the_factor_on_the_lifting_surface_profile_term() -> None:
    """cd0 = MISC x (profile_cd x (S + S_tail) / S + fuselage + booms + rotors): the 1.15 changes only the first
    term, by 0.15 x profile_cd x (S + S_tail) / S x MISC, and leaves the pod and booms alone."""
    profile, wing, tail = 0.0085, 1.5, 0.5
    pod = PodShape.round_pod(0.114, 0.9)
    base = parasite_drag_coefficient(wing, tail, profile, pod, 1.0e6, [], 0, 0.0)
    foam = parasite_drag_coefficient(wing, tail, profile * surface_drag_factor(EPP_WING), pod, 1.0e6, [], 0, 0.0)
    assert foam - base == pytest.approx(MISC_DRAG_FACTOR * 0.15 * profile * (wing + tail) / wing)


def test_with_surface_drag_factor_scales_only_named_components() -> None:
    components = {"Wing": 0.010, "HTail": 0.002, "Fuselage": 0.020}
    total = sum(components.values())
    scaled = with_surface_drag_factor(total, components, ["Wing", "HTail"], 1.15)
    assert scaled == pytest.approx(total + 0.15 * 0.012)
    assert with_surface_drag_factor(total, components, ["Wing", "HTail"], 1.0) == total


class _FakeVsp:
    """Just enough OpenVSP for `parasite_cd0`, shaped like the real G1 ParasiteDrag result (verified in Docker:
    `Comp_ID` / `Comp_CD` rows per OML component, `Total_CD_Total` their sum). It asserts the keys requested. Any
    other attribute (OpenVSP's enum constants) reads as 0, so `openvsp_builder` imports without the package."""

    IDS = ["F1", "W1", "H1", "V1", "B1"]  # fuselage, wing, h-tail, v-tail, tail boom

    def __init__(self, cds: list[float] | None = None, total: float | None = None) -> None:
        self.cds = [0.0042, 0.0121, 0.0020, 0.0018, 0.0005] if cds is None else cds
        self.total = sum(self.cds) if total is None else total

    def __getattr__(self, name: str) -> int:
        if name.isupper() or name.startswith("SET_"):
            return 0
        raise AttributeError(name)

    def SetAnalysisInputDefaults(self, *_: Any) -> None: ...  # noqa: N802
    def SetIntAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def SetDoubleAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def SetStringAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def ExecAnalysis(self, *_: Any) -> str: return "rid"  # noqa: N802

    def GetStringResults(self, rid: str, name: str) -> list[str]:  # noqa: N802
        assert name == "Comp_ID", name
        return self.IDS[: len(self.cds)]

    def GetDoubleResults(self, rid: str, name: str) -> list[float]:  # noqa: N802
        assert name in ("Total_CD_Total", "Comp_CD"), name
        return [self.total] if name == "Total_CD_Total" else self.cds


def _builder(monkeypatch: pytest.MonkeyPatch, fake: _FakeVsp):
    if importlib.util.find_spec("openvsp") is None:
        monkeypatch.setitem(sys.modules, "openvsp", fake)
        monkeypatch.delitem(sys.modules, "src.tools.aero_cad.openvsp_builder", raising=False)
    from src.tools.aero_cad import openvsp_builder as builder

    monkeypatch.setattr(builder, "vsp", fake)
    model = builder.VspModel(wing="W1", tail_controls=(("elevator", "HTail"), ("rudder", "VTail")),
                             tail_ids=("H1", "V1"), fuselage="F1")
    return builder, model, builder.FlightCondition(0.0, 20.0, 1.2, 0.06, 5e5, 0.0, 0.0)


def test_drag_factor_applied_in_vspaero_parasite_build_up(monkeypatch: pytest.MonkeyPatch) -> None:
    builder, model, cond = _builder(monkeypatch, _FakeVsp())
    base = builder.parasite_cd0(model, cond)
    foam = builder.parasite_cd0(model, cond, EPP_WING)
    assert base == pytest.approx(0.0206)
    # the wing and both tails get the same 1.15 (rows matched by geom ID); the pod and boom are untouched
    assert foam - base == pytest.approx(0.15 * (0.0121 + 0.0020 + 0.0018))


def test_parasite_drag_carries_the_corner_factor_on_the_fuselage_only(monkeypatch: pytest.MonkeyPatch) -> None:
    builder, model, cond = _builder(monkeypatch, _FakeVsp())
    base = builder.parasite_cd0(model, cond)
    assert builder.parasite_cd0(model, cond, pod_factor=1.0) == base  # a round pod: to the last bit
    assert builder.parasite_cd0(model, cond, pod_factor=1.04) - base == pytest.approx(0.04 * 0.0042)
    both = builder.parasite_cd0(model, cond, EPP_WING, pod_factor=1.04)
    assert both - base == pytest.approx(0.15 * (0.0121 + 0.0020 + 0.0018) + 0.04 * 0.0042)


def test_a_corner_factor_without_a_fuselage_row_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    builder, model, cond = _builder(monkeypatch, _FakeVsp())
    with pytest.raises(builder.AeroAnalysisError, match="no CD0 row"):
        builder.parasite_cd0(replace(model, fuselage="F9"), cond, pod_factor=1.04)


@pytest.mark.parametrize("pod", [PodShape.round_pod(0.12, 0.68), PodShape.flat(0.116, 0.097, 0.68)])
def test_the_analysis_gives_the_openvsp_drag_the_pods_own_corner_factor(
        pod: PodShape, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The factor sizing uses (`corner_drag_factor`), so the L/D gate compares like with like."""
    builder, model, cond = _builder(monkeypatch, _FakeVsp())
    given: list[float] = []
    monkeypatch.setattr(builder, "build_model", lambda *_: model)
    monkeypatch.setattr(builder, "export_oml", lambda *_: (Path("oml.vsp3"), Path("oml.step")))
    monkeypatch.setattr(builder, "flight_condition", lambda *_: cond)
    monkeypatch.setattr(builder, "run_vspaero", lambda *_: (None, None))
    monkeypatch.setattr(builder, "ensure_whole_oml", lambda *_: "")
    monkeypatch.setattr(builder, "derive_stability", lambda *_: None)
    monkeypatch.setattr(builder, "parasite_cd0", lambda *_, pod_factor: given.append(pod_factor) or 0.02)
    # the landing gear's drag, counted since ef32340c, reads the whole layout: stubbed as the other collaborators are
    monkeypatch.setattr(builder, "layout_gear_drag_m2", lambda *_: 0.0)
    layout = SimpleNamespace(pod=pod, wing_station=0.3)
    sizing = SimpleNamespace(launch_method="runway", wing_material=EPP_WING, cl_cruise=0.5, wing_area_m2=0.5)
    builder.analyse_layout(layout, sizing, 0.0, tmp_path)
    assert given == [corner_drag_factor(pod)]


def test_vspaero_parasite_refuses_a_result_without_the_wing_row(monkeypatch: pytest.MonkeyPatch) -> None:
    builder, model, cond = _builder(monkeypatch, _FakeVsp(cds=[0.0042]))
    with pytest.raises(builder.AeroAnalysisError, match="no CD0 row"):
        builder.parasite_cd0(model, cond, EPP_WING)


def test_vspaero_parasite_refuses_components_that_do_not_add_up(monkeypatch: pytest.MonkeyPatch) -> None:
    builder, model, cond = _builder(monkeypatch, _FakeVsp(total=0.03))
    with pytest.raises(builder.AeroAnalysisError, match="does not add up"):
        builder.parasite_cd0(model, cond, EPP_WING)
