"""Flutter in the wing and tail spar choices (Tasks 9 and 10): NACA TN 4197 Eq. 18 against AEP-83 UL.8's 1.22 V_D,
gated only inside the TN's calibrated range (panel AR 0.5-3, t/c 1-10 %). Where gated, the wing choice adds the balsa
D-box first, then takes a stiffer spar (the next root); when nothing closes it, the lightest spar is kept and its
flutter shortfall reported. A wing outside the range (every reference wing) is advisory: its choice is unchanged. A
gated tail takes the next stock tube that closes it (built-up) or the next root (EPP); when none does, its strength
tube is kept and the shortfall reported (Task 10)."""

import dataclasses
from typing import Callable, Iterator, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.schemas.state import SizingOutput
from src.schemas.structure import FlutterRecord
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication import spar_choice
from src.tools.fabrication.spar_choice import clear_spar_choice_cache, wing_spar_choice
from src.tools.fabrication import structure_checks
from src.tools.fabrication.structure_checks import flutter_altitude_m, tail_members_from_tubes
from src.tools.fabrication.tubes import KitUnavailable, SparPlan
from src.tools.fabrication import wing_stiffness
from src.tools.fabrication.tail_spars import tail_spar_tubes
from src.tools.fabrication.wing_stiffness import WingStiffness, stiffen_spar
from src.tools.sizing.epp_mass import wing_spar_inputs
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures import flutter as flutter_module
from src.tools.structures import spar_tube
from src.tools.structures.flutter import FlutterEstimate, PanelGeometry
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.tools.structures.spar_tube import TailPanelInputs, WingSparInputs, epp_tail_spar, epp_wing_spar
from tests.reference_designs import G1_ELECTRIC_FW
from tests.cad_helpers import fitted_layout
from tests.reference_designs import saved_g1_at_its_lever_end, saved_kit_design

SETTINGS = DEFAULT_FABRICATION
JUST_SHORT = 1.01  # a requirement 1 % above the estimate: the rung fails
JUST_MET = 0.99  # a requirement 1 % below it: the rung passes
OUT_OF_REACH = 2.0  # twice the estimate: nothing closes it
PANEL = PanelGeometry(length_m=0.3, mid_chord_m=0.2, thickness_ratio=0.08, taper_ratio=0.8)  # AR 1.5: gated


# ------------------------------------------------------------------------------- the flutter altitude ---
def test_sizing_records_the_service_ceiling():
    sizing = size_aircraft(G1_ELECTRIC_FW)
    assert sizing.service_ceiling_m == G1_ELECTRIC_FW.service_ceiling_m
    assert flutter_altitude_m(sizing) == G1_ELECTRIC_FW.service_ceiling_m


def test_old_records_without_a_ceiling_use_the_requirement_default():
    _, sizing, _ = saved_g1_at_its_lever_end()
    record = sizing.model_dump(mode="json")
    record.pop("service_ceiling_m", None)
    old = SizingOutput.model_validate(record)
    assert old.service_ceiling_m is None
    assert flutter_altitude_m(old) == default_service_ceiling_m() == 3000.0


# --------------------------------------------------------------- stiffen_spar's soft flutter requirement ---
def _estimate(passes: bool, gated: bool = True) -> FlutterEstimate:
    return FlutterEstimate(surface="wing", flutter_speed_ms=30.0 if passes else 20.0, required_ms=25.0, gated=gated,
                           panel=PANEL, gj_nm2=1.0, altitude_m=500.0)


def _report(reversal_ok: bool, flutter: Optional[FlutterEstimate]) -> WingStiffness:
    return WingStiffness(tip_deflection_m=0.01, tip_deflection_limit_m=0.05,
                         reversal_speed_ms=40.0 if reversal_ok else 30.0, reversal_required_ms=35.0, dbox=False,
                         flutter=flutter)


SPAR = SparPlan(segments=(), socket=None, joint_y_m=0.1, insertion_m=0.1, centre_moment_nm=0.0, pin=None)


def _flutter_from(threshold_m: float) -> Callable[[SparPlan, Optional[float]], WingStiffness]:
    """Reversal always passes; flutter (gated) passes only with a D-box of `threshold_m` or thicker."""
    def check(_: SparPlan, dbox_thickness_m: Optional[float]) -> WingStiffness:
        return _report(True, _estimate(dbox_thickness_m is not None and dbox_thickness_m >= threshold_m))
    return check


def test_flutter_ok_is_true_without_an_estimate_or_outside_the_range():
    assert _report(True, None).flutter_ok
    assert _report(True, _estimate(passes=False, gated=False)).flutter_ok
    assert not _report(True, _estimate(passes=False)).flutter_ok
    assert _report(True, _estimate(passes=False)).passes  # `passes` stays the hard checks only


def test_stiffen_spar_with_flutter_required_takes_the_dbox_rung_that_closes_it():
    spar = stiffen_spar(SPAR, _flutter_from(0.002), SETTINGS, require_flutter=True)
    assert spar.dbox_thickness_m == 0.002 and spar.stiffness.flutter_ok


def test_stiffen_spar_without_the_flutter_requirement_keeps_the_bare_tube_and_its_estimate():
    spar = stiffen_spar(SPAR, _flutter_from(0.002), SETTINGS)
    assert spar.dbox_thickness_m is None
    assert spar.stiffness.flutter is not None and not spar.stiffness.flutter_ok


def test_stiffen_spar_refuses_a_flutter_no_rung_closes_naming_the_shortfall():
    with pytest.raises(KitUnavailable, match="flutter"):
        stiffen_spar(SPAR, _flutter_from(1.0), SETTINGS, require_flutter=True)


# -------------------------------------------------------------------------- the built-up wing (saved g1) ---
@pytest.fixture(scope="module")
def g1():
    """(sizing, layout, airfoil) of the saved g1 kit design. Master merge: the old saved g1 record (g1_custom since
    payload placement Task 11c) this family was calibrated on: the Raptor record at root x1.06 already takes a D-box,
    so "a gated short wing takes the D-box first" has no bare wing to start from there."""
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = fitted_layout(sizing, bom)
    return sizing, layout, load_airfoil(layout.airfoil)


def _clear_choice_memo_after() -> Iterator[None]:
    """After the test, whatever it passed or patched: no forced-flutter choice stays in the memo."""
    try:
        yield
    finally:
        clear_spar_choice_cache()


@pytest.fixture(autouse=True)
def _choice_memo_cleared_after_each_test() -> Iterator[None]:
    yield from _clear_choice_memo_after()


def _choice(g1, **kwargs) -> SparPlan:
    clear_spar_choice_cache()
    sizing, layout, airfoil = g1
    return wing_spar_choice(sizing, layout, airfoil, SETTINGS, **kwargs)


def _same_spar(a: SparPlan, b: SparPlan) -> bool:
    return (a.segments, a.socket, a.dbox_thickness_m, a.pin) == (b.segments, b.socket, b.dbox_thickness_m, b.pin)


def _force_wing_flutter(monkeypatch, requirement: Callable[[SparPlan, FlutterEstimate], float]) -> None:
    """Every wing estimate the choice makes is gated (the panel too), with the requirement `requirement(spar,
    estimate)`."""
    real = spar_choice.wing_flutter
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: True)

    def forced(spar: SparPlan, *args, **kwargs) -> FlutterEstimate:
        estimate = real(spar, *args, **kwargs)
        return dataclasses.replace(estimate, gated=True, required_ms=requirement(spar, estimate))
    monkeypatch.setattr(spar_choice, "wing_flutter", forced)


def test_an_out_of_range_wing_choice_is_unchanged_by_flutter(g1, monkeypatch):
    chosen = _choice(g1)
    estimate = chosen.stiffness.flutter
    assert estimate is not None and not estimate.gated and chosen.stiffness.flutter_ok  # advisory: AR 5.7
    assert _same_spar(chosen, _choice(g1, require_flutter=False))
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: False)
    assert _same_spar(chosen, _choice(g1))


def test_a_gated_short_wing_takes_the_dbox_first(g1, monkeypatch):
    base = _choice(g1)
    assert base.dbox_thickness_m is None
    _force_wing_flutter(monkeypatch, lambda spar, e: e.flutter_speed_ms
                        * (JUST_MET if spar.dbox_thickness_m is not None else JUST_SHORT))
    chosen = _choice(g1)
    assert chosen.dbox_thickness_m == min(SETTINGS.dbox_sheet_thickness_m)
    assert chosen.segments == base.segments  # the D-box before a stiffer spar
    assert chosen.stiffness.flutter.gated and chosen.stiffness.flutter.passes and chosen.stiffness.flutter_ok


def test_a_gated_wing_no_fix_reaches_keeps_the_lightest_and_reports(g1, monkeypatch):
    base = _choice(g1)
    tried: set[tuple[float, Optional[float]]] = set()

    def out_of_reach(spar: SparPlan, e: FlutterEstimate) -> float:
        tried.add((spar.segments[0].tube.od_m, spar.dbox_thickness_m))
        return e.flutter_speed_ms * OUT_OF_REACH
    _force_wing_flutter(monkeypatch, out_of_reach)
    chosen = _choice(g1)  # no KitUnavailable: a flutter shortfall is a critic gate, never a kit refusal
    root_od = base.segments[0].tube.od_m  # g1's 15.2 mm joint depth: the 14x12 root is the only one that builds
    assert {(root_od, t) for t in (None, *SETTINGS.dbox_sheet_thickness_m)} <= tried  # bare, then every rung
    assert _same_spar(chosen, base)
    estimate = chosen.stiffness.flutter
    assert estimate.gated and not estimate.passes and estimate.shortfall_ms > 0.0
    assert not chosen.stiffness.flutter_ok
    best = chosen.stiffness.flutter_best_fix  # fix round 1, Minor 3: the D-box was tried, and what it reached
    assert best is not None and best.dbox_thickness_m == max(SETTINGS.dbox_sheet_thickness_m)
    assert best.root == base.segments[0].tube and base.segments[0].tube in best.roots_tried
    assert best.estimate.flutter_speed_ms > estimate.flutter_speed_ms and not best.estimate.passes
    assert "D-box" in wing_stiffness.fix_text(best)


def test_a_gated_wing_a_fix_closes_records_no_best_fix(g1, monkeypatch):
    _force_wing_flutter(monkeypatch, lambda spar, e: e.flutter_speed_ms
                        * (JUST_MET if spar.dbox_thickness_m is not None else JUST_SHORT))
    assert _choice(g1).stiffness.flutter_best_fix is None


def test_a_forced_flutter_choice_is_not_left_in_the_memo_when_the_test_ends():
    teardown = _clear_choice_memo_after()
    next(teardown)
    spar_choice._CHOICE_CACHE["forced"] = object()
    with pytest.raises(StopIteration):
        next(teardown)
    assert not spar_choice._CHOICE_CACHE


# ------------------------------------------------------------------------------------------ the EPP wing ---
def _epp_wing():
    """A G1-class foam wing (7.1 kg, 4.25 m span, sd7037), as test_epp_stiffness builds it."""
    return wing_spar_inputs(7.1, 1.5, 4.25, 4.25 ** 2 / 1.5, PodShape.round_pod(0.114, 0.8), 18.0, "sd7037",
                            v_stall_ms=8.3, v_loiter_ms=12.0)


@pytest.fixture()
def epp():
    """`epp_wing_spar` on a fresh memo; the memo is cleared again after the test, even when it fails (fix round 1,
    Minor 4), so no monkeypatched selection outlives it."""
    def select(wing, **kwargs):
        epp_wing_spar.cache_clear()
        return epp_wing_spar(wing, SETTINGS, **kwargs)
    yield select
    epp_wing_spar.cache_clear()


def test_wing_spar_inputs_require_the_airfoil_name():
    """Fix round 1, Minor 2: no silent skip of the flutter estimate: the airfoil name is a required field."""
    fields = {k: v for k, v in dataclasses.asdict(_epp_wing()).items() if k != "airfoil_name"}
    with pytest.raises(TypeError, match="airfoil_name"):
        WingSparInputs(**fields)


def test_epp_wing_spar_carries_its_flutter_estimate_at_the_inputs_altitude(epp):
    wing = dataclasses.replace(_epp_wing(), altitude_m=1234.0)
    assert _epp_wing().altitude_m == default_service_ceiling_m()
    estimate = epp(wing).stiffness.flutter
    assert estimate is not None and estimate.altitude_m == 1234.0 and not estimate.gated


def _gate_epp_at(monkeypatch, required_ms: float) -> None:
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: True)
    monkeypatch.setattr(flutter_module, "required_flutter_speed_ms", lambda *_a: required_ms)


def test_epp_wing_choice_applies_the_same_soft_requirement(epp, monkeypatch):
    wing = _epp_wing()
    base = epp(wing).plan
    base_speed = base.stiffness.flutter.flutter_speed_ms
    _gate_epp_at(monkeypatch, base_speed * JUST_SHORT)
    # The 50 % station's member is set by the foam depth there, whatever the root: no root closes it, so the
    # lightest is kept with the shortfall (no SparTubeError).
    kept = epp(wing).plan
    assert kept.segments == base.segments and kept.socket == base.socket
    assert kept.stiffness.flutter.gated and kept.stiffness.flutter.shortfall_ms > 0.0
    assert not kept.stiffness.flutter_ok
    best = kept.stiffness.flutter_best_fix  # fix round 1, Minor 3: every plain root was tried (no D-box on foam)
    assert best is not None and best.dbox_thickness_m is None and len(best.roots_tried) >= 2
    assert epp(wing, require_flutter=False).plan.segments == base.segments


def test_epp_roots_refused_only_for_flutter_skip_the_insert_fallback(epp, monkeypatch):
    """Fix round 1, Minor 1: plain roots that all fail only the gated flutter go straight to the selection without
    the requirement; the bonded-insert and sleeve fallback is never built for flutter."""
    wing = _epp_wing()
    base_speed = epp(wing).plan.stiffness.flutter.flutter_speed_ms
    _gate_epp_at(monkeypatch, base_speed * OUT_OF_REACH)
    calls: list[object] = []
    real = spar_tube._insert_spar

    def spy(search):
        calls.append(search)
        return real(search)
    monkeypatch.setattr(spar_tube, "_insert_spar", spy)
    epp(wing)
    assert calls == []


def test_a_gated_epp_wing_takes_a_stiffer_root_when_one_closes_it(epp, monkeypatch):
    """The next root is the spec's stiffer spar: a 4 kg G1-class wing's lightest root is 24x20; the 28x24 also
    builds. The requirement here passes on the larger root only."""
    wing = dataclasses.replace(_epp_wing(), mtow_kg=4.0)
    base = epp(wing).plan
    base_od = base.segments[0].tube.od_m
    real = spar_tube._wing_flutter

    def forced(plan: SparPlan, *args) -> FlutterEstimate:
        estimate = real(plan, *args)
        factor = JUST_MET if plan.segments[0].tube.od_m > base_od else JUST_SHORT
        return dataclasses.replace(estimate, gated=True, required_ms=estimate.flutter_speed_ms * factor)
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: True)
    monkeypatch.setattr(spar_tube, "_wing_flutter", forced)
    stiffer = epp(wing).plan
    assert stiffer.segments[0].tube.od_m > base_od and stiffer.stiffness.flutter_ok
    assert stiffer.stiffness.flutter_best_fix is None


# ------------------------------------------------------------------- the built-up tails (Task 10, saved g1) ---
TAIL_AIRFOIL = load_airfoil(TAIL_AIRFOIL_NAME)


def _stock_key(tube: TubeStock) -> tuple[float, float]:
    """K-35's order: mass per length, ties to the smaller OD."""
    return tube.area_m2, tube.od_m


def _strength_tubes(g1, monkeypatch) -> dict[str, TubeStock]:
    """Each surface's strength-only tube: every panel forced outside the calibrated range (advisory: no gate)."""
    sizing, layout, _ = g1
    with monkeypatch.context() as patch:
        patch.setattr(flutter_module, "in_calibrated_range", lambda _panel: False)
        return dict(tail_spar_tubes(sizing, layout, TAIL_AIRFOIL, SETTINGS))


def _force_tail_flutter(monkeypatch, factor: Callable[[str, TubeStock], float]) -> None:
    """Every tail estimate is gated, its requirement `factor(surface, member)` x its own flutter speed."""
    real = structure_checks.tail_flutter
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: True)

    def forced(layout, surface, members, *args, **kwargs) -> FlutterEstimate:
        estimate = real(layout, surface, members, *args, **kwargs)
        required = estimate.flutter_speed_ms * factor(surface.name, members[0].tube)
        return dataclasses.replace(estimate, gated=True, required_ms=required)
    monkeypatch.setattr(structure_checks, "tail_flutter", forced)


def _tail_records(g1, tubes) -> dict[str, FlutterRecord]:
    sizing, layout, airfoil = g1
    members = tail_members_from_tubes(layout, tubes, TAIL_AIRFOIL, SETTINGS)
    spar = wing_spar_choice(sizing, layout, airfoil, SETTINGS)
    checks = structure_checks.structure_checks(sizing, layout, airfoil, spar, members, SETTINGS,
                                               flutter_altitude_m(sizing))
    return {r.surface: r for r in checks.flutter}


def test_a_gated_short_tail_takes_the_next_stock_tube(g1, monkeypatch):
    strength = _strength_tubes(g1, monkeypatch)
    _force_tail_flutter(monkeypatch, lambda name, tube: JUST_SHORT if tube == strength[name] else JUST_MET)
    sizing, layout, _ = g1
    chosen = tail_spar_tubes(sizing, layout, TAIL_AIRFOIL, SETTINGS)
    records = _tail_records(g1, chosen)
    for surface in layout.tail_surfaces:
        name = surface.name
        assert _stock_key(chosen[name]) > _stock_key(strength[name]), name  # heavier stock, not a refusal
        assert records[name].gated and records[name].passed, name


def test_a_tail_no_tube_fixes_keeps_the_strength_tube_and_reports(g1, monkeypatch):
    strength = _strength_tubes(g1, monkeypatch)
    _force_tail_flutter(monkeypatch, lambda _name, _tube: OUT_OF_REACH)
    sizing, layout, _ = g1
    chosen = tail_spar_tubes(sizing, layout, TAIL_AIRFOIL, SETTINGS)  # no KitUnavailable: a critic gate
    assert dict(chosen) == strength
    records = _tail_records(g1, chosen)
    for surface in layout.tail_surfaces:
        record = records[surface.name]
        assert record.gated and not record.passed and record.flutter_speed_ms < record.required_ms


# ------------------------------------------------------------------------------------- the EPP tail spar ---
def _epp_tail(load_n: float = 20.0) -> TailPanelInputs:
    """A G1-class EPP horizontal-tail panel (0.30 m from its root line, 0.15 m root chord, taper 0.6)."""
    semi, root, taper = 0.30, 0.15, 0.6
    return TailPanelInputs(load_n=load_n, semi_span_m=semi, root_chord_m=root, taper_ratio=taper,
                           spar_thickness_ratio=spar_tube.spar_station_thickness_ratio(TAIL_AIRFOIL_NAME),
                           surface="htail", panel=spar_tube.tail_flutter_panel(semi, root, taper, TAIL_AIRFOIL_NAME),
                           v_cruise_ms=G1_ELECTRIC_FW.cruise_speed_ms, altitude_m=default_service_ceiling_m())


def test_epp_tail_inputs_carry_their_flutter_panel():
    panel = _epp_tail().panel
    assert panel.length_m == 0.30 and panel.taper_ratio == 0.6 and panel.thickness_ratio == 0.10
    assert panel.mid_chord_m == pytest.approx(0.15 * (1.0 - 0.5 * (1.0 - 0.6)))


def test_epp_tail_spar_applies_the_same_soft_requirement(monkeypatch):
    panel = _epp_tail()
    base = epp_tail_spar(panel, SETTINGS, require_flutter=False)
    estimate = spar_tube.epp_tail_flutter(base, panel, SETTINGS)
    assert estimate.surface == "htail" and estimate.altitude_m == panel.altitude_m
    _gate_epp_at(monkeypatch, estimate.flutter_speed_ms * OUT_OF_REACH)
    assert epp_tail_spar(panel, SETTINGS) == base  # no SparTubeError: the strength spar, with its shortfall
    assert not spar_tube.epp_tail_flutter(base, panel, SETTINGS).passes


def test_a_gated_epp_tail_takes_a_stiffer_root_when_one_closes_it(monkeypatch):
    panel = _epp_tail()
    base = epp_tail_spar(panel, SETTINGS, require_flutter=False)
    real = spar_tube.epp_tail_flutter

    def forced(segments, *args) -> FlutterEstimate:
        estimate = real(segments, *args)
        factor = JUST_MET if _stock_key(segments[0].tube) > _stock_key(base[0].tube) else JUST_SHORT
        return dataclasses.replace(estimate, gated=True, required_ms=estimate.flutter_speed_ms * factor)
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: True)
    monkeypatch.setattr(spar_tube, "epp_tail_flutter", forced)
    stiffer = epp_tail_spar(panel, SETTINGS)
    assert _stock_key(stiffer[0].tube) > _stock_key(base[0].tube)
    assert forced(stiffer, panel, SETTINGS).passes


def test_an_advisory_epp_tail_keeps_the_strength_spar(monkeypatch):
    panel = _epp_tail()
    base = epp_tail_spar(panel, SETTINGS, require_flutter=False)
    monkeypatch.setattr(flutter_module, "in_calibrated_range", lambda _panel: False)
    monkeypatch.setattr(flutter_module, "required_flutter_speed_ms", lambda *_a: 1e6)
    assert epp_tail_spar(panel, SETTINGS) == base
