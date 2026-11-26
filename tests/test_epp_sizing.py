"""EPP foam sizing: foam mass, the carbon spar allowance, and the bare-foam drag factor (sizing + VSPAERO)."""

import importlib.util
import math
import sys
from typing import Any

import pytest

from src.tools.sizing import aero_model
from src.tools.sizing.aero_model import (EPP_SURFACE_DRAG_FACTOR, surface_drag_factor,
                                         with_surface_drag_factor)
from src.tools.sizing.epp_mass import (FOAM_VOLUME_FACTOR, airfoil_thickness_ratio, epp_block_mass_kg,
                                       epp_spar_allowance_kg, epp_surface_mass_kg)
from src.tools.sizing.mission_solver import size_aircraft
from src.ui.examples import G1_HAND_LAUNCH, G1_ELECTRIC_FW
from src.schemas.requirements import OperationalRequirements

BUILT_UP_STRUCTURE = {"wing", "tail", "fuselage", "tail_boom"}
LD_GATE_TOLERANCE = 0.15


def _epp_req() -> OperationalRequirements:
    return OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "wing_material": "epp"})


@pytest.fixture(scope="module")
def built_up():
    return size_aircraft(G1_HAND_LAUNCH)


@pytest.fixture(scope="module")
def epp():
    return size_aircraft(_epp_req())


def test_epp_wing_mass_is_foam_volume_times_density() -> None:
    mass = epp_surface_mass_kg(area_m2=0.5, mean_chord_m=0.2, thickness_ratio=0.09, density_kg_m3=45.0)
    assert mass == pytest.approx(FOAM_VOLUME_FACTOR * 0.09 * 0.2 * 0.5 * 45.0)
    assert mass == pytest.approx(0.68 * 0.09 * 0.1 * 45.0)  # 0.68 x t/c x chord x area x density


def test_epp_spar_allowance_scales_with_span_and_mtow() -> None:
    assert epp_spar_allowance_kg(2.0, 4.0) == pytest.approx(2.0 * epp_spar_allowance_kg(1.0, 4.0))
    assert epp_spar_allowance_kg(2.0, 8.0) == pytest.approx(2.0 * epp_spar_allowance_kg(2.0, 4.0))


def test_epp_block_mass_is_pad_plus_nose_block() -> None:
    mass = epp_block_mass_kg(0.8, 0.114, 60.0)
    assert 0.0 < mass < 0.2
    assert epp_block_mass_kg(0.8, 0.114, 120.0) == pytest.approx(2.0 * mass)


def test_epp_sizing_books_foam_wing_and_tail(epp: Any, built_up: Any) -> None:
    breakdown = epp.empty_mass_breakdown
    thickness = airfoil_thickness_ratio(epp.airfoil)
    foam = FOAM_VOLUME_FACTOR * thickness * epp.mean_chord_m * epp.wing_area_m2 * epp.epp_panel_density_kg_m3
    spar = epp_spar_allowance_kg(epp.wingspan_m, epp.mtow_kg)
    assert breakdown["wing"] == pytest.approx(foam + spar, rel=1e-9)
    assert breakdown["wing"] < built_up.empty_mass_breakdown["wing"]
    tail_foam = sum(epp_surface_mass_kg(t.area_m2, t.area_m2 / t.span_m, thickness, epp.epp_panel_density_kg_m3)
                    for t in epp.tail_surfaces)
    assert breakdown["tail"] == pytest.approx(tail_foam, rel=1e-9)  # no spar share on the tail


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


def test_drag_factor_multiplies_wing_and_tail_profile_drag_in_sizing(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    real = aero_model.parasite_drag_coefficient

    def spy(wing_area_m2, tail_area_m2, profile_cd, *rest):  # noqa: ANN001, ANN002, ANN202
        seen.append(profile_cd)
        return real(wing_area_m2, tail_area_m2, profile_cd, *rest)

    from src.tools.sizing import mission_solver
    monkeypatch.setattr(mission_solver, "parasite_drag_coefficient", spy)
    size_aircraft(G1_HAND_LAUNCH)
    built_up_cd = seen[-1]
    seen.clear()
    size_aircraft(_epp_req())
    assert seen[-1] == pytest.approx(EPP_SURFACE_DRAG_FACTOR * built_up_cd, rel=0.02)  # same airfoil and Re (+-rounding)


def test_surface_drag_factor_values() -> None:
    assert surface_drag_factor("epp") == EPP_SURFACE_DRAG_FACTOR == 1.15
    assert surface_drag_factor("built_up") == 1.0


def test_epp_sizing_cd0_exceeds_built_up(epp: Any, built_up: Any) -> None:
    assert epp.cd0 > built_up.cd0


def test_with_surface_drag_factor_scales_only_named_components() -> None:
    components = {"Wing": 0.010, "HTail": 0.002, "Fuselage": 0.020}
    total = sum(components.values())
    scaled = with_surface_drag_factor(total, components, ["Wing", "HTail"], 1.15)
    assert scaled == pytest.approx(total + 0.15 * 0.012)
    assert with_surface_drag_factor(total, components, ["Wing", "HTail"], 1.0) == total


class _FakeVsp:
    """Just enough OpenVSP for `parasite_cd0`: a ParasiteDrag result with per-component CD0. Any other attribute
    (OpenVSP's enum constants) reads as 0, so `openvsp_builder` imports without the Docker-only package."""

    def __init__(self) -> None:
        self.names = ["Wing", "HTail", "VTail", "Fuselage"]
        self.cds = [0.010, 0.002, 0.001, 0.020]

    def __getattr__(self, name: str) -> int:
        if name.isupper() or name.startswith("SET_"):
            return 0
        raise AttributeError(name)

    def SetAnalysisInputDefaults(self, *_: Any) -> None: ...  # noqa: N802
    def SetIntAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def SetDoubleAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def SetStringAnalysisInput(self, *_: Any) -> None: ...  # noqa: N802
    def ExecAnalysis(self, *_: Any) -> str: return "rid"  # noqa: N802
    def GetGeomName(self, gid: str) -> str: return gid  # noqa: N802
    def GetStringResults(self, rid: str, name: str) -> list[str]: return self.names  # noqa: N802

    def GetDoubleResults(self, rid: str, name: str) -> list[float]:  # noqa: N802
        return [sum(self.cds)] if name == "Total_CD_Total" else self.cds


def test_drag_factor_applied_in_vspaero_parasite_build_up(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeVsp()
    if importlib.util.find_spec("openvsp") is None:
        monkeypatch.setitem(sys.modules, "openvsp", fake)
        monkeypatch.delitem(sys.modules, "src.tools.aero_cad.openvsp_builder", raising=False)
    from src.tools.aero_cad import openvsp_builder as builder

    monkeypatch.setattr(builder, "vsp", fake)
    model = builder.VspModel(wing="Wing", tail_controls=(("elevator", "HTail"), ("rudder", "VTail")))
    cond = builder.FlightCondition(0.0, 20.0, 1.2, 0.06, 5e5, 0.0, 0.0)
    base = builder.parasite_cd0(model, cond)
    epp_cd0 = builder.parasite_cd0(model, cond, "epp")
    assert base == pytest.approx(0.033)
    # wing and both tails get the same 1.15; the fuselage is untouched
    assert epp_cd0 - base == pytest.approx(0.15 * (0.010 + 0.002 + 0.001))


def test_vspaero_parasite_refuses_a_result_without_the_wing_component(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeVsp()
    fake.names = ["Fuselage"]
    fake.cds = [0.020]
    if importlib.util.find_spec("openvsp") is None:
        monkeypatch.setitem(sys.modules, "openvsp", fake)
        monkeypatch.delitem(sys.modules, "src.tools.aero_cad.openvsp_builder", raising=False)
    from src.tools.aero_cad import openvsp_builder as builder
    from src.tools.aero_cad.stability import AeroAnalysisError

    monkeypatch.setattr(builder, "vsp", fake)
    model = builder.VspModel(wing="Wing", tail_controls=())
    cond = builder.FlightCondition(0.0, 20.0, 1.2, 0.06, 5e5, 0.0, 0.0)
    with pytest.raises(AeroAnalysisError, match="per-component"):
        builder.parasite_cd0(model, cond, "epp")


def test_ld_gate_compares_like_with_like_for_epp(epp: Any, built_up: Any) -> None:
    """Sizing's CD0 carries the same wing+tail factor VSPAERO applies, so the same-CL L/D shift of EPP vs built-up
    is the bare-foam penalty on the profile share only (not an extra 15 % on the whole drag)."""
    k = 1.0 / (math.pi * epp.oswald_e * epp.aspect_ratio)
    ld = lambda s: s.cl_cruise / (s.cd0 + k * s.cl_cruise**2)  # noqa: E731
    assert abs(ld(epp) / ld(built_up) - 1.0) < LD_GATE_TOLERANCE
