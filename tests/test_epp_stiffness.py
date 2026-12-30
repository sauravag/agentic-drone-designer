"""EPP spar: the shared selection fits the foam depth (stepping down where a uniform tube does not fit), passes
R43/R44 with the tube alone, and the kit's EPP spar is exactly what sizing booked. The built-up path is unchanged."""

import dataclasses
from typing import Any

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.schemas.requirements import EPP_WING, OperationalRequirements
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import layout_from_sizing
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.fabrication import epp_kit, spar_choice
from src.tools.fabrication.build_kit import stiffened_spar_plan
from src.tools.fabrication.tubes import (FIT_EPS_M, FOAM_CHANNEL_WALL_M, KitUnavailable, SparTorsion,
                                         aero_torque_nm, foam_channel_depth_m, load_cases, tube_ratio)
from src.tools.fabrication.wing_stiffness import wing_stiffness
from src.tools.sizing.epp_mass import airfoil_thickness_ratio, epp_surface_mass_kg, wing_spar_inputs
from src.tools.sizing import mass_model
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.structures import spar_tube
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.spar_tube import (SparTubeError, TailPanelInputs, WingSparInputs, epp_tail_spar,
                                            epp_wing_spar, foam_depth_at, spar_station_thickness_ratio,
                                            tail_flutter_panel)
from tests.reference_designs import G1_ELECTRIC_FW, G1_HAND_LAUNCH
from src.tools.sizing.pod_record import record_of
from src.tools.sizing.pod_shape import PodShape
from tests.cad_helpers import fitted_layout

SETTINGS = DEFAULT_FABRICATION
# The EPP example mission (user decision 2026-11-26; Task 7 names it): the G1 hand launch with 0.5 kg for 1 h.
LIGHT = {"payload_mass_kg": 0.5, "endurance_hours": 1.0}


def _g1_class_wing(airfoil: str = "sd7037", span: float = 4.25, area: float = 1.5) -> WingSparInputs:
    """The reviewer's worked example: 7.1 kg, 4.25 m, taper 0.5 (tip chord ~0.235 m, ~21 mm thick at the tip)."""
    return wing_spar_inputs(7.1, area, span, span * span / area, PodShape.round_pod(0.114, 0.8), 18.0, airfoil,
                            v_stall_ms=8.3, v_loiter_ms=12.0)


def _depth(wing: WingSparInputs):
    return foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, SETTINGS)


def _assert_fits_the_foam(segments: tuple, depth) -> None:
    for seg in segments:  # depth falls outboard: the outboard end of each member is its tightest station
        assert seg.tube.od_m <= depth(seg.y_end_m) + FIT_EPS_M, (seg, depth(seg.y_end_m))


def test_foam_channel_depth_reserves_two_foam_walls_and_the_fit_clearance() -> None:
    assert foam_channel_depth_m(0.020, SETTINGS) == pytest.approx(
        0.020 - 2.0 * FOAM_CHANNEL_WALL_M - SETTINGS.fit_clearance_m)


def test_spar_station_thickness_is_the_airfoil_thickness_at_the_quarter_chord() -> None:
    assert spar_station_thickness_ratio("naca0010") == pytest.approx(0.099, abs=0.002)
    assert spar_station_thickness_ratio("sd7037") <= airfoil_thickness_ratio("sd7037") + 1e-9


def test_epp_wing_spar_steps_down_where_a_uniform_tube_does_not_fit_the_foam() -> None:
    wing = _g1_class_wing()
    spar = epp_wing_spar(wing, SETTINGS)
    segments = spar.plan.segments
    assert len(segments) > 1  # 24/20 to the tip no longer fits the ~21 mm outer panel
    _assert_fits_the_foam(segments, _depth(wing))
    for inner, outer in zip(segments, segments[1:]):  # telescoping: each member slides inside the one inboard
        assert outer.tube.od_m <= inner.tube.id_m + FIT_EPS_M
        assert outer.y_start_m == pytest.approx(inner.y_end_m)
    report = wing_stiffness(spar.plan, None, None, wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.aspect_ratio,
                            wing.v_cruise_ms, SETTINGS)  # the stepped spar, tube alone
    assert report.passes and not spar.plan.dbox
    assert dataclasses.replace(spar.stiffness, flutter=None) == report  # plus its TN 4197 estimate (Task 9)
    assert spar.stiffness.flutter is not None and not spar.stiffness.flutter.gated  # panel AR > 3: advisory


def test_epp_wing_spar_root_carries_bending_and_torsion() -> None:
    wing = _g1_class_wing()
    spar = epp_wing_spar(wing, SETTINGS)
    root = spar.plan.segments[0].tube

    def flight(y_m: float) -> float:
        return aero_torque_nm(wing.mtow_kg, wing.semi_span_m, wing.chord_at, wing.flight_q_pa, y_m, SETTINGS)

    torsion = SparTorsion(flight, hover_torque_nm=0.0, hover_thrust_n=0.0)  # the wing's aerodynamic torque (R30)
    cases = load_cases(wing.mtow_kg, wing.semi_span_m, wing.joint_y_m, None, torsion, SETTINGS)
    assert any(torque > 0.0 for _, torque in cases)
    assert tube_ratio(root, cases, SETTINGS) <= 1.0
    assert spar.root_torque_nm > 0.0  # the aero torque (R30) is in the strength case and sizes the kit's pin


def test_epp_wing_spar_keeps_a_uniform_tube_when_it_fits() -> None:
    wing = _g1_class_wing(airfoil="naca4415")  # 15 % thick: ~35 mm at the tip
    spar = epp_wing_spar(wing, SETTINGS)
    assert len(spar.plan.segments) == 1
    _assert_fits_the_foam(spar.plan.segments, _depth(wing))


def test_epp_wing_spar_mass_counts_the_cut_tubes_and_the_socket() -> None:
    wing = _g1_class_wing()
    spar = epp_wing_spar(wing, SETTINGS)
    segs, rho = spar.plan.segments, SETTINGS.carbon_density_kg_m3
    root = segs[0].tube.area_m2 * segs[0].y_end_m  # from the centreline, inside the socket
    outer = sum(s.tube.area_m2 * (s.y_end_m - s.y_start_m + SETTINGS.min_insertion_diameters * s.tube.od_m)
                for s in segs[1:])  # R18 overlap into the member inboard
    socket = spar.plan.socket.area_m2 * wing.joint_y_m
    assert spar.mass_kg(SETTINGS) == pytest.approx(2.0 * (root + outer + socket) * rho)


def test_epp_wing_spar_refuses_naming_the_check_when_nothing_fits_and_passes() -> None:
    with pytest.raises(SparTubeError, match="too flexible.*(aileron reversal|tip deflection)"):
        epp_wing_spar(_g1_class_wing(span=8.0, area=5.3), SETTINGS)


# K-36: a custom stock where a wider root is lighter: 27 x 24 mm (its 30 x 27 socket) beside the default 24 x 20 mm.
# Its spar (0.78 kg) is lighter than the 24 x 20 mm one (0.82 kg); both pass R43/R44 with the tube alone (probed on
# this branch). The joint sits between the two roots' R14 insertions (3 x 24 = 72 mm, 3 x 27 = 81 mm).
WIDE_LIGHT_STOCK = SETTINGS.model_copy(update={"tubes": tuple(sorted(
    (*SETTINGS.tubes, TubeStock(od_m=0.027, id_m=0.024), TubeStock(od_m=0.030, id_m=0.027)),
    key=lambda t: (t.od_m, t.id_m)))})
BETWEEN_INSERTIONS_JOINT_M = 0.075


@pytest.fixture()
def fresh_spar_cache():
    epp_wing_spar.cache_clear()
    yield
    epp_wing_spar.cache_clear()


def test_epp_spar_skips_a_root_whose_socket_cannot_be_made(monkeypatch: pytest.MonkeyPatch,
                                                           fresh_spar_cache: None) -> None:
    wing = _g1_class_wing()
    first = epp_wing_spar(wing, SETTINGS).plan.segments[0].tube
    real = spar_tube.pick_socket

    def no_socket_for_the_first(root: Any, moment_nm: float, settings: Any) -> Any:
        if root == first:
            raise KitUnavailable("no stock tube can sleeve it (test)")
        return real(root, moment_nm, settings)

    monkeypatch.setattr(spar_tube, "pick_socket", no_socket_for_the_first)
    epp_wing_spar.cache_clear()
    spar = epp_wing_spar(wing, SETTINGS)
    assert spar.plan.segments[0].tube != first and spar.plan.socket is not None


def test_epp_spar_skips_a_root_too_long_for_the_insertion(fresh_spar_cache: None) -> None:
    wing = dataclasses.replace(_g1_class_wing(), joint_y_m=BETWEEN_INSERTIONS_JOINT_M)
    root = epp_wing_spar(wing, WIDE_LIGHT_STOCK, insertion=True).plan.segments[0].tube
    assert (root.od_m, root.id_m) == (0.024, 0.020)  # the lighter 27 mm root needs 81 mm of insertion


def test_epp_spar_returns_the_lightest_passing_spar(fresh_spar_cache: None) -> None:
    wing = dataclasses.replace(_g1_class_wing(), joint_y_m=BETWEEN_INSERTIONS_JOINT_M)
    spar = epp_wing_spar(wing, WIDE_LIGHT_STOCK)
    # Task 6 (Task 17 re-pin; notes Task 6 table: "EPP lightest spar moves 27 -> 28 mm under the gust"): with the
    # V_C gust cases loaded the lightest passing spar's root was 28x24; re-pinned (gust cap, cbee9ada: the up-gust
    # capped by the wing's lift) 28x24 -> the custom 27x24 again
    assert (spar.plan.segments[0].tube.od_m, spar.plan.segments[0].tube.id_m) == (0.027, 0.024)


def test_epp_spar_reports_the_insertion_when_only_it_fails(fresh_spar_cache: None) -> None:
    wing = dataclasses.replace(_g1_class_wing(), joint_y_m=0.06)  # below 3 x every passing root's OD
    with pytest.raises(SparTubeError, match="spar insertion"):
        epp_wing_spar(wing, SETTINGS, insertion=True)


def test_epp_wing_spar_refuses_when_the_foam_is_too_thin_for_any_tube() -> None:
    thin = wing_spar_inputs(7.1, 0.05, 0.6, 7.2, PodShape.round_pod(0.114, 0.8), 18.0, "naca0010", v_stall_ms=8.3,
                            v_loiter_ms=12.0)
    with pytest.raises(SparTubeError, match="foam depth"):
        epp_wing_spar(thin, SETTINGS)


def _tail(load_n: float, semi: float = 0.36, root: float = 0.21) -> TailPanelInputs:
    return TailPanelInputs(load_n=load_n, semi_span_m=semi, root_chord_m=root, taper_ratio=0.6,
                           spar_thickness_ratio=spar_station_thickness_ratio("naca0010"), surface="htail",
                           panel=tail_flutter_panel(semi, root, 0.6, "naca0010"),
                           v_cruise_ms=G1_ELECTRIC_FW.cruise_speed_ms, altitude_m=default_service_ceiling_m())


def test_epp_tail_spar_fits_the_thin_tail_tip() -> None:
    panel = _tail(60.0)
    segments = epp_tail_spar(panel, SETTINGS)
    _assert_fits_the_foam(segments, foam_depth_at(panel.spar_thickness_ratio, panel.chord_at, SETTINGS))
    assert segments[0].y_start_m == 0.0 and segments[-1].y_end_m == pytest.approx(panel.semi_span_m)


def test_epp_tail_spar_refuses_readably_when_no_stock_fits_and_carries() -> None:
    with pytest.raises(SparTubeError, match="tail panel"):
        epp_tail_spar(_tail(1e6), SETTINGS)


# --------------------------------------------------------------------------------------------- kit ---
def _requirements(material: str) -> OperationalRequirements:
    return OperationalRequirements.model_validate({**G1_HAND_LAUNCH.model_dump(), "wing_material": material, **LIGHT})


def _sized(material: str) -> Any:
    return size_aircraft(_requirements(material))


@pytest.fixture(scope="module")
def epp_sizing() -> Any:
    return _sized(EPP_WING)


@pytest.fixture(scope="module")
def epp_layout(epp_sizing: Any, tmp_path_factory: pytest.TempPathFactory) -> Any:
    """The pod as built (ruling T4-4): the kit grows the example's pod past sizing's analytic one (at sizing's own pod
    the spar's insertion is 47 < 48 mm), so the kit tests run on the pod the pipeline builds."""
    db = tmp_path_factory.mktemp("db") / "catalog.db"
    seed_database(db)
    bom = select_bom(db, component_needs(epp_sizing, _requirements(EPP_WING)))
    return fitted_layout(epp_sizing, bom, with_propeller=True)


def _kit_plan(sizing: Any, layout: Any):
    return stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), SETTINGS)


def _booked_spar_inputs(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[WingSparInputs]]:
    """Size the EPP example, recording the wing spar inputs sizing's mass build-up selected the spar with."""
    calls: list[WingSparInputs] = []
    booked = mass_model.epp_wing_spar_mass_kg

    def record(wing: WingSparInputs, *args: Any, **kwargs: Any) -> float:
        calls.append(wing)
        return booked(wing, *args, **kwargs)

    monkeypatch.setattr(mass_model, "epp_wing_spar_mass_kg", record)
    return _sized(EPP_WING), calls


def test_kit_builds_the_spar_inputs_sizing_built(monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, calls = _booked_spar_inputs(monkeypatch)
    final = min(calls, key=lambda w: abs(w.mtow_kg - sizing.mtow_kg))  # the converged evaluation's
    kit = epp_kit.kit_wing_spar_inputs(sizing, SETTINGS)
    # sizing evaluates at its converged MTOW input, the output carries the MTOW out: equal to the solver's 1e-9
    for name in WingSparInputs.__dataclass_fields__:
        expected = getattr(final, name)
        if isinstance(expected, float):
            assert getattr(kit, name) == pytest.approx(expected, rel=1e-6), name
        else:  # the gust rating (None) and the airfoil name: approx takes numbers only
            assert getattr(kit, name) == expected, name
    ours, theirs = epp_wing_spar(kit, SETTINGS).plan, epp_wing_spar(final, SETTINGS).plan
    assert (ours.segments, ours.socket) == (theirs.segments, theirs.socket)  # the same tubes, stepped at the same y


def test_sizing_spar_chord_is_the_layout_wing_chord(epp_sizing: Any, epp_layout: Any) -> None:
    wing = epp_kit.kit_wing_spar_inputs(epp_sizing, SETTINGS)
    for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = fraction * epp_layout.wing.semi_span_m
        assert wing.chord_at(y) == pytest.approx(epp_layout.wing.chord_at(y), rel=1e-12)


def test_kit_epp_spar_runs_at_the_widened_pods_joint(epp_sizing: Any) -> None:
    """The kit widens the pod past sizing's diameter when the components need it: the spar is the same selection at
    the pod's own joint (where the spar meets its skin), not a refusal."""
    wide = layout_from_sizing(epp_sizing, 0.30, PodShape.round_pod(1.4 * epp_sizing.fuselage_diameter_m,
                                                                epp_sizing.fuselage_length_m))
    plan = _kit_plan(epp_sizing, wide)
    joint = epp_kit.layout_joint_y_m(wide)
    assert joint > epp_kit.kit_wing_spar_inputs(epp_sizing, SETTINGS).joint_y_m
    expected = epp_wing_spar(dataclasses.replace(epp_kit.kit_wing_spar_inputs(epp_sizing, SETTINGS), joint_y_m=joint),
                             SETTINGS)
    assert plan.joint_y_m == pytest.approx(joint) and plan.segments == expected.plan.segments
    assert plan.socket == expected.plan.socket


def test_a_flat_pods_spar_joint_is_at_its_width_as_sizing_books_it(epp_sizing: Any) -> None:
    """The spar leaves a flat pod through its side, at half the width (Task 6), for sizing's inputs and in the
    kit's layout alike: a joint elsewhere, and the build sheet would say the pod was widened when it was not."""
    pod = PodShape.flat(0.150, 0.100, epp_sizing.fuselage_length_m)  # wide enough for the spar insertion
    flat = epp_sizing.model_copy(update={"pod": record_of(pod), "fuselage_diameter_m": pod.equivalent_diameter_m})
    booked = epp_kit.kit_wing_spar_inputs(flat, SETTINGS)
    assert booked.joint_y_m == epp_kit.layout_joint_y_m(layout_from_sizing(flat, 0.30)) == 0.075
    assert epp_kit.spar_note(flat, epp_wing_spar(booked, SETTINGS, insertion=True).plan, SETTINGS) == ()


def test_kit_epp_spar_is_what_sizing_booked(epp_sizing: Any) -> None:
    """Sizing books the spar at its own pod's joint; the kit cuts the same selection at the built pod's joint (ruling
    T4-4), and the build-sheet note states the joint and the mass against what sizing booked. (Rewritten: the round
    kit's pod search that widened this example's pod is gone with the round kit, so the built pod here is sizing's
    widened 20 %, a kit pod wider than sizing's.)"""
    epp_layout = layout_from_sizing(epp_sizing, 0.30, PodShape.round_pod(1.2 * epp_sizing.fuselage_diameter_m,
                                                                      epp_sizing.fuselage_length_m))
    booked_wing = epp_kit.kit_wing_spar_inputs(epp_sizing, SETTINGS)
    booked = epp_wing_spar(booked_wing, SETTINGS)
    foam = epp_surface_mass_kg(epp_sizing.wing_area_m2, epp_sizing.mean_chord_m,
                               airfoil_thickness_ratio(epp_sizing.airfoil), epp_sizing.epp_panel_density_kg_m3)
    assert epp_sizing.empty_mass_breakdown["wing"] - foam == pytest.approx(booked.mass_kg(SETTINGS), rel=1e-6)
    kit = _kit_plan(epp_sizing, epp_layout)
    assert kit.joint_y_m == pytest.approx(epp_kit.layout_joint_y_m(epp_layout), abs=1e-6)  # the built pod's joint
    at_joint = epp_wing_spar(dataclasses.replace(booked_wing, joint_y_m=kit.joint_y_m), SETTINGS)
    assert kit.segments == at_joint.plan.segments and kit.socket == at_joint.plan.socket  # the same selection rule
    (note,) = epp_kit.spar_note(epp_sizing, kit, SETTINGS)
    delta_g = (epp_kit.spar_mass_kg(kit, SETTINGS) - booked.mass_kg(SETTINGS)) * 1000.0
    assert "kit pod's joint" in note and f"{delta_g:+.0f} g against what sizing booked" in note


def test_kit_epp_spar_passes_stiffness_with_the_tube_alone(epp_sizing: Any, epp_layout: Any) -> None:
    kit = _kit_plan(epp_sizing, epp_layout)
    assert kit.stiffness is not None and kit.stiffness.passes
    assert not kit.dbox and not kit.stiffness.dbox
    assert kit.rib_stations_m == (kit.joint_y_m,)  # only the plywood root rib (spec 6.5)


def test_kit_epp_never_uses_the_dbox(epp_sizing: Any, epp_layout: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_dbox(*_: Any, **__: Any) -> None:
        raise AssertionError("the EPP kit must not reach the D-box fallback")

    monkeypatch.setattr(spar_choice, "stiffen_spar", no_dbox)
    assert not _kit_plan(epp_sizing, epp_layout).dbox


def test_kit_epp_largest_tube_failing_is_a_readable_no_kit(epp_sizing: Any, epp_layout: Any) -> None:
    heavy = epp_sizing.model_copy(update={"mtow_kg": 60.0})
    with pytest.raises(KitUnavailable, match="EPP wing: .*(too flexible|carries|foam depth)"):
        _kit_plan(heavy, epp_layout)


@pytest.mark.parametrize("example", [G1_HAND_LAUNCH, G1_ELECTRIC_FW], ids=["g1_hand", "g1_electric"])
def test_built_up_spar_plan_never_takes_the_epp_path(example: OperationalRequirements,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """A built-up wing is planned as a built-up spar (ribs at the pitch along the span, never the EPP root rib only),
    or refused for a built-up reason, and never reaches the EPP spar selection."""
    sizing = size_aircraft(example)
    layout = layout_from_sizing(sizing)

    def not_epp(*_: Any, **__: Any) -> None:
        raise AssertionError("a built-up wing must not take the EPP spar path")

    monkeypatch.setattr(epp_kit, "epp_spar_plan", not_epp)
    try:
        plan = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), SETTINGS)
    except KitUnavailable as exc:
        assert not str(exc).startswith("EPP wing")
        return
    assert len(plan.rib_stations_m) > 1 and plan.stiffness is not None
