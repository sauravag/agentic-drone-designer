"""Task 11: the flutter critic gate (spec decision 2: gated only inside TN 4197's calibrated range, advisory outside
it) and the AEP-83 UL2.3 factor-of-safety warning (a warning, never a gate: the user sets the factor).

The structure choice already tries the flutter fixes (Tasks 9-10: the wing's D-box ladder, then a stiffer root; each
tail's stiffer stock tube), so the critic has no knob for a flutter shortfall: the gate fails with the shortfall and
what was tried, lists "flutter" as unfixable, and never moves the wing-capacity levers."""

import dataclasses

import pytest

from src.agent import critic, nodes
from src.agent.agent_schemas import Adjustment
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.structure import FlutterRecord, StructureChecks
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.spar_choice import wing_spar_choice
from src.tools.fabrication.spar_insert_plan import CAPACITY_CAUSES
from src.tools.fabrication.structure_checks import structure_checks, tail_members_from_tubes
from src.tools.fabrication.tail_spars import tail_spar_tubes
from src.tools.fabrication.wing_stiffness import FlutterFix, FlutterShortfall, fix_text
from src.tools.sizing.layouts import StaticMarginBand
from src.tools.structures.gust_basis import ULTIMATE_FOS_HAZARDOUS, default_service_ceiling_m, fos_warning
from tests.cad_helpers import fitted_layout
from tests.gate_fixtures import cad_artifacts
from tests.reference_designs import saved_kit_design

BAND = StaticMarginBand(0.05, 0.10, 0.15)
SM_KNOB = critic.TAILED_SM_KNOB
ALTITUDE_M = 3000.0  # the plan's worked detail text (Task 11 interface): "TAS at 3000 m"
# Figures of the plan's worked detail text (Task 11 interface), test inputs only: a gated htail at 41.2 m/s against
# 45.0 m/s, an advisory wing at 88.0 m/s against 45.0 m/s on a panel of AR 5.6.
HTAIL_FLUTTER_MS, REQUIRED_MS, WING_FLUTTER_MS, WING_PANEL_AR = 41.2, 45.0, 88.0, 5.6
GATED_AR, THICKNESS_RATIO = 2.0, 0.08  # inside TN 4197's 0.5-3 and 1-10 % (gust_basis.TN4197_*_RANGE)
SHORT_WING_MS = 30.0  # an advisory wing below its requirement (test input)


def _record(surface: str, flutter_ms: float, *, gated: bool, ar: float = GATED_AR, **update: object) -> FlutterRecord:
    fields = dict(surface=surface, flutter_speed_ms=flutter_ms, required_ms=REQUIRED_MS, gated=gated,
                  panel_aspect_ratio=ar, thickness_ratio=THICKNESS_RATIO, passed=flutter_ms >= REQUIRED_MS)
    return FlutterRecord(**{**fields, **update})


def _checks(*records: FlutterRecord) -> StructureChecks:
    return StructureChecks(altitude_m=ALTITUDE_M, wing_gust=(), tail_gust=(), flutter=records)


def _cad(*records: FlutterRecord):
    return cad_artifacts(structure_checks=_checks(*records))


ADVISORY_WING = _record("wing", WING_FLUTTER_MS, gated=False, ar=WING_PANEL_AR)
SHORT_HTAIL = _record("htail", HTAIL_FLUTTER_MS, gated=True)
CLOSED_VTAIL = _record("vtail", 50.0, gated=True)


# ------------------------------------------------------------------------------------------------- the gate ---
def test_no_kit_is_not_gated() -> None:
    gate = critic.flutter_gate(cad_artifacts())
    assert gate.name == "flutter" and gate.passed and not gate.gated
    assert critic.gate_status(gate) == "not gated"
    assert gate.detail == "not assessed (no laser-cut kit)" and gate.failed_cases == ()


def test_a_short_gated_tail_fails_with_its_shortfall() -> None:
    gate = critic.flutter_gate(_cad(ADVISORY_WING, SHORT_HTAIL, CLOSED_VTAIL))
    assert not gate.passed and gate.gated and critic.gate_status(gate) == "fail"
    assert gate.failed_cases == ("htail",)
    assert ("htail: flutter 41.2 m/s < 1.22 V_D 45.0 m/s (TAS at 3000 m), short by 3.8 m/s "
            "(NACA TN 4197 Eq. 18, estimate)") in gate.detail
    assert critic.TAIL_FLUTTER_TRIED in gate.detail  # what the tail spar choice tried
    assert "wing: 88.0 m/s vs 45.0 m/s" in gate.detail
    assert "advisory: panel AR 5.6 outside TN 4197's 0.5–3" in gate.detail
    assert "vtail: flutter 50.0 m/s >= 1.22 V_D 45.0 m/s" in gate.detail


def test_a_short_advisory_wing_does_not_fail() -> None:
    wing = _record("wing", SHORT_WING_MS, gated=False, ar=WING_PANEL_AR)
    gate = critic.flutter_gate(_cad(wing, CLOSED_VTAIL))
    assert gate.passed and gate.gated and gate.failed_cases == ()
    assert gate.warned  # an advisory estimate below 1.22 V_D is shown as a warning
    assert "wing: 30.0 m/s vs 45.0 m/s" in gate.detail and "advisory" in gate.detail and "short by" not in gate.detail


def test_an_advisory_wing_above_its_requirement_is_no_warning() -> None:
    gate = critic.flutter_gate(_cad(ADVISORY_WING, CLOSED_VTAIL))
    assert gate.passed and gate.gated and not gate.warned


def test_a_thickness_outside_the_range_is_named() -> None:
    wing = _record("wing", SHORT_WING_MS, gated=False, thickness_ratio=0.12)
    detail = critic.flutter_gate(_cad(wing)).detail
    assert "advisory: t/c 12.0 % outside TN 4197's 1–10 %" in detail


def test_every_surface_advisory_is_not_gated_but_warns() -> None:
    gate = critic.flutter_gate(_cad(_record("wing", SHORT_WING_MS, gated=False, ar=WING_PANEL_AR)))
    assert gate.passed and not gate.gated and gate.warned


def test_a_short_gated_wing_names_the_best_fix_tried() -> None:
    wing = _record("wing", 28.0, gated=True, fix_tried="best fix tried: the 14x12 mm root with the 3 mm balsa D-box")
    gate = critic.flutter_gate(_cad(wing))
    assert not gate.passed and gate.failed_cases == ("wing",)
    assert "short by 17.0 m/s" in gate.detail and "best fix tried: the 14x12 mm root" in gate.detail


def test_an_unassessed_gated_tail_fails_with_its_reason() -> None:
    tail = _record("htail", 0.0, gated=True, note="the spar ends at 0.120 m, inboard of the 50 % station")
    gate = critic.flutter_gate(_cad(tail))
    assert not gate.passed and gate.failed_cases == ("htail",)
    assert "htail: not assessed (the spar ends at 0.120 m, inboard of the 50 % station)" in gate.detail


def test_evaluate_gates_appends_the_flutter_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    req, sizing, bom = saved_kit_design("g1")
    monkeypatch.setattr(critic, "_ld_gate", lambda *a, **k: critic.GateResult("lift_to_drag", True, "stub"))
    monkeypatch.setattr(critic, "agreement_gate",
                        lambda *a, **k: critic.GateResult("as_built_agreement", True, "stub"))
    gates = critic.evaluate_gates(req, sizing, bom, None, _cad(SHORT_HTAIL))  # type: ignore[arg-type]
    assert gates[-1].name == "flutter" and not gates[-1].passed


def test_the_gate_names_include_flutter_and_flight_gust() -> None:
    assert {"flutter", "flight_gust"} <= set(critic.GateName.__args__)  # type: ignore[attr-defined]


# --------------------------------------------------------------------------------------- the critic's fixes ---
def test_flutter_has_no_knob_fix_and_is_unfixable() -> None:
    cad = _cad(SHORT_HTAIL)
    gates = [critic.flutter_gate(cad)]
    assert critic._rule_fixes(gates, cad, None, BAND, SM_KNOB) == []
    assert "flutter" in critic.unfixable(gates, cad, None, band=BAND, sm_knob=SM_KNOB)


def test_flutter_never_moves_the_capacity_levers() -> None:
    gate = critic.flutter_gate(_cad(SHORT_HTAIL))
    assert not critic.is_capacity_failure(gate)
    assert FlutterShortfall.cause not in CAPACITY_CAUSES
    assert not critic._refused(Adjustment(knob="aspect_ratio", direction="increase", reason="x"), [gate])


# ------------------------------------------------------------------- the wing record carries what was tried ---
@pytest.fixture(scope="module")
def g1():
    _, sizing, bom = saved_kit_design("g1")
    layout = fitted_layout(sizing, bom)
    airfoil, tail_airfoil = load_airfoil(layout.airfoil), load_airfoil(TAIL_AIRFOIL_NAME)
    spar = wing_spar_choice(sizing, layout, airfoil, DEFAULT_FABRICATION)
    members = tail_members_from_tubes(layout, tail_spar_tubes(sizing, layout, tail_airfoil, DEFAULT_FABRICATION),
                                      tail_airfoil, DEFAULT_FABRICATION)
    return sizing, layout, airfoil, spar, members


def test_the_wing_record_carries_the_best_fix_tried(g1) -> None:
    sizing, layout, airfoil, spar, members = g1
    plain = structure_checks(sizing, layout, airfoil, spar, members, DEFAULT_FABRICATION, default_service_ceiling_m())
    assert plain.flutter[0].fix_tried is None  # g1's wing is advisory: no fix was tried
    assert "fix_tried" not in plain.flutter[0].model_dump(mode="json")  # records keep their old shape
    fix = FlutterFix(spar.segments[0].tube, 0.003, spar.stiffness.flutter, (spar.segments[0].tube,))
    tried = dataclasses.replace(spar, stiffness=dataclasses.replace(spar.stiffness, flutter_best_fix=fix))
    checks = structure_checks(sizing, layout, airfoil, tried, members, DEFAULT_FABRICATION,
                              default_service_ceiling_m())
    assert checks.flutter[0].fix_tried == fix_text(fix)
    assert all(r.fix_tried is None for r in checks.flutter[1:])


# --------------------------------------------------------------------------------- the UL2.3 safety factor ---
def test_a_low_safety_factor_is_a_warning_not_a_gate() -> None:
    low = DEFAULT_FABRICATION.model_copy(update={"safety_factor": 1.25})
    warnings = nodes.run_warnings({"converged": True, "fabrication": low})  # type: ignore[typeddict-item]
    assert fos_warning(1.25) in warnings and "UL2.3" in fos_warning(1.25)
    assert not any("UL2.3" in w for w in nodes.run_warnings({"converged": True,  # type: ignore[typeddict-item]
                                                             "fabrication": DEFAULT_FABRICATION}))
    assert DEFAULT_FABRICATION.safety_factor >= ULTIMATE_FOS_HAZARDOUS
    assert not any("safety" in name for name in critic.GateName.__args__)  # type: ignore[attr-defined]


def test_a_run_without_fabrication_settings_uses_the_default_and_warns_nothing() -> None:
    assert not any("UL2.3" in w for w in nodes.run_warnings({"converged": True}))  # type: ignore[typeddict-item]
