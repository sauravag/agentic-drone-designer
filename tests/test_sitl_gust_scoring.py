"""Task 14: the gust cases in every SITL attempt and the shared gain-retune loop (spec 2026-12-16 gust-flutter).

User ruling 2026-12-19: a gust case fails only on safety, (a) attitude outside the flown limits or (b) a stall still
there at the end of the window; recovery and alpha overshoot are reported, never failed. The retune steps the gains
down on (a) or (b) and never on a case `error` (an unflown or unscoreable case: no retune fixes it).
"""

import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.state import FCSArtifacts, GustCaseResult
from src.tools.flight_control import flight_test as ft
from src.tools.flight_control import gust_flight as gf
from src.tools.flight_control import sitl_validator as sv
from src.tools.flight_control.runtime import MAX_SETTLING_S
from tests.test_flight_control import load_design
from tests.test_sitl_validation import _synthetic_log

# The flown limits: param_generator's ROLL_LIMIT_DEG 45, PTCH_LIM_MAX_DEG 20, PTCH_LIM_MIN_DEG -20 (Task 13 report);
# the stall alpha is G1's lift-table CL_max alpha (8.89 deg, Task 13 report).
LIMITS: Final[gf.GustLimits] = gf.GustLimits(roll_limit_deg=45.0, pitch_max_deg=20.0, pitch_min_deg=-20.0,
                                             stall_alpha_deg=8.89, recovery_s=MAX_SETTLING_S)
PLANTS: Final[tuple[str, ...]] = ("nominal", "hot", "sluggish")


def _gust(case: str = "vertical_gust", *, bank: float = 5.0, pitch: float = 8.0, min_pitch: float = -5.0,
          attitude: bool = False, stalled: bool = False, error: Optional[str] = None,
          recovery_s: float = 1.0, settled: bool = True) -> gf.GustCaseScore:
    return gf.GustCaseScore(
        case, passed=error is None and not attitude and not stalled, peak_bank_deg=bank, peak_pitch_deg=pitch,
        min_pitch_deg=min_pitch, attitude_limit_exceeded=attitude, stalled=stalled, max_alpha_deg=12.0,
        post_pulse_peak_alpha_deg=6.0, time_above_stall_s=0.0, track_recovery_s=recovery_s, track_settled=settled,
        track_residual_m=0.1, altitude_recovery_s=recovery_s, altitude_settled=settled, altitude_residual_m=0.1,
        error=error)


def _passing_three() -> tuple[gf.GustCaseScore, ...]:
    return tuple(_gust(case) for case in gf.GUST_CASES)


def _attempt_with(gust: tuple[gf.GustCaseScore, ...], roll_tau: float = 0.4, ringing: bool = False,
                  monkeypatch: Optional[pytest.MonkeyPatch] = None) -> sv.AttemptResult:
    """A scored plant whose doublets are `_synthetic_log`'s and whose gust cases are `gust`."""
    assert monkeypatch is not None
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: gust)
    return sv.score(_synthetic_log(ft, roll_tau, ringing=ringing), 1.0, LIMITS)


# ------------------------------------------------------------------------------------ scoring and combine ---
def test_a_failed_gust_case_fails_an_attempt_whose_steps_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    failing = (_gust("vertical_gust"), _gust("lateral_gust", bank=50.0, attitude=True), _gust("crosswind"))
    result = _attempt_with(failing, monkeypatch=monkeypatch)
    assert result.roll is not None and result.roll.passes(sv.MAX_OVERSHOOT, MAX_SETTLING_S, sv.MAX_STEADY_STATE_ERROR)
    assert not result.passed and result.gust == failing and result.gust_limits == LIMITS
    assert _attempt_with(_passing_three(), monkeypatch=monkeypatch).passed


def test_gusts_off_scores_only_the_doublets() -> None:
    result = sv.score(_synthetic_log(ft, 0.4), 1.0)
    assert result.passed and result.gust == () and result.gust_limits is None


def test_combine_fails_when_any_plant_fails_a_gust_case(monkeypatch: pytest.MonkeyPatch) -> None:
    good = _attempt_with(_passing_three(), monkeypatch=monkeypatch)
    bad = _attempt_with((_gust("vertical_gust", stalled=True), _gust("lateral_gust"), _gust("crosswind")),
                        monkeypatch=monkeypatch)
    combined = sv.combine(1.0, [sv.CaseScore("nominal", good), sv.CaseScore("hot", bad),
                                sv.CaseScore("sluggish", good)])
    assert not combined.passed and combined.governing_case == "hot"
    assert len(combined.gust) == 9 and combined.error is None
    assert sv.combine(1.0, [sv.CaseScore(p, good) for p in PLANTS]).passed


def test_a_gust_attitude_ratio_governs_the_severity(monkeypatch: pytest.MonkeyPatch) -> None:
    calm = _attempt_with(_passing_three(), monkeypatch=monkeypatch)
    banked = _attempt_with((_gust("lateral_gust", bank=40.5), _gust("vertical_gust"), _gust("crosswind")),
                           monkeypatch=monkeypatch)
    pitched_down = _attempt_with((_gust("vertical_gust", min_pitch=-19.0),), monkeypatch=monkeypatch)
    assert sv._case_severity(banked) == pytest.approx(max(sv._case_severity(calm), 40.5 / 45.0))
    assert sv._case_severity(pitched_down) == pytest.approx(max(sv._case_severity(calm), 19.0 / 20.0))


def test_slow_gust_recovery_is_reported_and_neither_fails_nor_retunes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ruling 2026-12-19: recovery is characterised, not gated, so it neither fails an attempt nor moves the gains,
    and it does not enter the severity (the brief's recovery / MAX_SETTLING_S ratio is gone with the gate)."""
    slow = _attempt_with((_gust("crosswind", recovery_s=6.0, settled=False),), monkeypatch=monkeypatch)
    calm = _attempt_with((_gust("crosswind"),), monkeypatch=monkeypatch)
    assert slow.passed
    assert sv._case_severity(slow) == pytest.approx(sv._case_severity(calm))


# ----------------------------------------------------------------------------------------------- retune ---
def test_a_gust_limit_failure_steps_the_gains_down(monkeypatch: pytest.MonkeyPatch) -> None:
    attitude = _attempt_with((_gust("lateral_gust", bank=50.0, attitude=True),), monkeypatch=monkeypatch)
    stall = _attempt_with((_gust("vertical_gust", stalled=True),), monkeypatch=monkeypatch)
    for result in (attitude, stall):
        assert sv.next_gain_scale(result, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)
        assert sv.next_gain_scale(result, 1 / 0.75, sv.DIRECTION_UP) is None  # the reversal stop is unchanged


def test_a_gust_limit_failure_outranks_a_slow_doublet(monkeypatch: pytest.MonkeyPatch) -> None:
    both = _attempt_with((_gust("vertical_gust", stalled=True),), roll_tau=2.0, monkeypatch=monkeypatch)
    assert both.roll is not None and both.roll.settling_s >= MAX_SETTLING_S
    assert sv.next_gain_scale(both, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)


def test_a_gust_case_error_alone_stops_the_retune(monkeypatch: pytest.MonkeyPatch) -> None:
    unflown = _attempt_with((_gust("vertical_gust", error="not flown: no position"),), monkeypatch=monkeypatch)
    assert not unflown.passed and unflown.error is None
    assert sv.next_gain_scale(unflown, 1.0, sv.DIRECTION_NONE) is None
    ringing = _attempt_with((_gust("vertical_gust", error="not flown"),), ringing=True, monkeypatch=monkeypatch)
    assert sv.next_gain_scale(ringing, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)


def test_a_gust_crash_on_one_plant_is_infinitely_severe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review Focus 4: a leg that crashed or timed out fails its cases with the error; the attempt is infinitely
    severe and fails, but the retune does not step on it (ruling: no retune fixes an unflown case)."""
    good = _attempt_with(_passing_three(), monkeypatch=monkeypatch)
    crashed = _attempt_with(gf.not_flown_scores("SitlFlightError: arduplane exited"), monkeypatch=monkeypatch)
    combined = sv.combine(1.0, [sv.CaseScore("nominal", good), sv.CaseScore("hot", crashed),
                                sv.CaseScore("sluggish", good)])
    assert math.isinf(sv._case_severity(crashed)) and combined.governing_case == "hot"
    assert math.isinf(sv._attempt_severity(combined)) and not combined.passed
    assert sv.next_gain_scale(combined, 1.0, sv.DIRECTION_NONE) is None


def _leg_errors_on(attempts_with_error: set[int], monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Patch `fly` so every plant of the listed attempts (1-based) loses its gust leg; every other leg passes."""
    flown: list[int] = []

    def fake_fly(model: Any, params: Any, work_dir: Path, config: Any) -> Any:
        number = int(next(p for p in (work_dir, *work_dir.parents) if p.name.startswith("attempt_")).name[8:])
        flown.append(number)
        log = _synthetic_log(ft, 0.4)
        if number in attempts_with_error:
            log.gust_leg_error = "SitlFlightError: the gust-leg mission upload timed out"
        return log

    def fake_score(log: Any, limits: Any) -> tuple[gf.GustCaseScore, ...]:
        return gf.not_flown_scores(log.gust_leg_error) if log.gust_leg_error else _passing_three()

    monkeypatch.setattr(sv, "fly", fake_fly)
    monkeypatch.setattr(sv, "score_gust_cases", fake_score)
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    return flown


def test_a_gust_error_only_attempt_is_flown_again_at_the_same_scale_and_can_pass(monkeypatch: pytest.MonkeyPatch,
                                                                                 tmp_path: Path) -> None:
    flown = _leg_errors_on({1}, monkeypatch)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                                     config=sv.SitlConfig(gust_cases=True))
    report = json.loads((tmp_path / "sitl_report.json").read_text())
    assert sv.GUST_ERROR_RETRIES == 1 and flown == [1, 1, 1, 2, 2, 2]
    assert [a["gain_scale"] for a in report["attempts"]] == [1.0, 1.0]
    assert fcs.passed and fcs.gust_passed is True and fcs.attempts == 2


def test_a_gust_error_that_repeats_on_the_re_fly_ends_the_loop(monkeypatch: pytest.MonkeyPatch,
                                                               tmp_path: Path) -> None:
    flown = _leg_errors_on({1, 2, 3, 4}, monkeypatch)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                                     config=sv.SitlConfig(gust_cases=True))
    report = json.loads((tmp_path / "sitl_report.json").read_text())
    assert flown == [1, 1, 1, 2, 2, 2] and [a["gain_scale"] for a in report["attempts"]] == [1.0, 1.0]
    assert fcs.attempts == 2 and fcs.passed is False and fcs.gust_passed is False
    assert len(fcs.gust_cases) == 9
    assert all(c.error is not None and "mission upload timed out" in c.error for c in fcs.gust_cases)
    # M2: each plant's row says its gust leg failed, though its doublets were scored
    assert all(c.error is not None and "mission upload timed out" in c.error for c in fcs.perturbation_cases)
    assert all(c.roll_settling_s > 0.0 for c in fcs.perturbation_cases)
    header = (tmp_path / "ardupilot.param").read_text().splitlines()[:3]
    assert any("SITL test FAILED (gust cases)" in line for line in header)


def test_a_crashed_plant_lists_its_gust_cases_as_not_flown(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def crash(model: Any, params: Any, work_dir: Path, config: Any) -> Any:
        raise ft.SitlFlightError("arduplane exited with code -9")

    monkeypatch.setattr(sv, "fly", crash)
    model = sv.fcs_flight_model(*load_design("g1"), DEFAULT_ASSUMPTIONS)
    params = sv.pg.generate_params(model, load_design("g1")[1], load_design("g1")[2])
    result, log = sv._attempt(model, params, tmp_path, 1.0, sv.SitlConfig(gust_cases=True))
    assert log is None and result.error is not None
    assert [g.case for g in result.gust] == list(gf.GUST_CASES)
    assert all(not g.passed and "arduplane exited" in (g.error or "") for g in result.gust)
    off, _ = sv._attempt(model, params, tmp_path, 1.0, sv.SitlConfig())
    assert off.gust == ()


# ---------------------------------------------------------------------------------- the leg inside fly ---
class _FakeBridge:
    """JsonPhysicsBridge's surface `fly` uses: a context manager with `stats` and `trigger`."""
    instances: list["_FakeBridge"] = []

    def __init__(self, *args: Any) -> None:
        self.stats = SimpleNamespace(
            frames=10, frame_rate=25, errors=[], fatal=None, truth=[{"t_s": 1.0}, {"t_s": 2.0}, {"t_s": 3.0}],
            wind_starts=[("vertical_gust", 1.5, 0), ("vertical_gust", 2.5, 1)], truth_epoch_starts=[2])
        _FakeBridge.instances.append(self)

    def __enter__(self) -> "_FakeBridge":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None

    def trigger(self, event: Any) -> None:
        raise AssertionError("the fake flight never triggers")


def _patch_flight(monkeypatch: pytest.MonkeyPatch, seen: dict[str, Any]) -> None:
    def fake_test(pilot: Any, params: Any, is_quadplane: bool, climb: float, launch: str = "runway",
                  **kwargs: Any) -> ft.FlightLog:
        seen.update(kwargs)
        log = ft.FlightLog()
        if kwargs.get("trigger") is not None:
            log.wind_events.append(gf.WindEventRecord("vertical_gust", 40.0, None, 0.5))
        return log

    proc = SimpleNamespace(kill=lambda: None, wait=lambda timeout: 0, poll=lambda: None, pid=1)
    conn = SimpleNamespace(close=lambda: None)
    _FakeBridge.instances.clear()
    monkeypatch.setattr(sv, "JsonPhysicsBridge", _FakeBridge)
    monkeypatch.setattr(sv, "export_jsbsim", lambda model, folder: folder)
    monkeypatch.setattr(sv, "_launch", lambda config, work_dir: proc)
    monkeypatch.setattr(sv.mavutil, "mavlink_connection", lambda *args, **kwargs: conn)
    monkeypatch.setattr(sv, "fly_acceptance_test", fake_test)


def _g1_model() -> Any:
    return sv.fcs_flight_model(*load_design("g1"), DEFAULT_ASSUMPTIONS)


def test_fly_hands_the_leg_its_trigger_and_carries_the_bridge_record(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    _patch_flight(monkeypatch, seen)
    model = _g1_model()
    log = sv.fly(model, {}, tmp_path, sv.SitlConfig(gust_cases=True))
    bridge = _FakeBridge.instances[-1]
    assert seen["trigger"] == bridge.trigger
    assert seen["gust_facts"] == gf.GustFlightFacts(model.mean_chord_m, model.v_cruise_ms)
    assert log.truth == bridge.stats.truth and log.wind_starts == bridge.stats.wind_starts
    assert log.truth_epoch_starts == [2]
    assert log.wind_events[0].bridge_t_s == 2.5  # the final restart epoch's start, not the earlier one


def test_fly_with_gusts_off_flies_no_leg_and_copies_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: dict[str, Any] = {}
    _patch_flight(monkeypatch, seen)
    log = sv.fly(_g1_model(), {}, tmp_path, sv.SitlConfig())
    assert seen == {} and log.truth == [] and log.wind_starts == [] and log.truth_epoch_starts == []


def test_a_failed_gust_leg_keeps_the_doublets_and_names_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    pilot = SimpleNamespace(log=ft.FlightLog(), connect=lambda: None)
    for name in ("_take_off_fixed_wing", "_enter_cruise", "_hold_trim_in_fbwa", "_doublets"):
        monkeypatch.setattr(ft, name, lambda *args: None)

    def no_fix(*args: Any) -> None:
        raise ft.SitlFlightError("no position from ArduPilot (GLOBAL_POSITION_INT) to start the gust leg from")

    monkeypatch.setattr(gf, "fly_gust_leg", no_fix)
    log = ft.fly_acceptance_test(pilot, {}, False, 0.0, "runway",  # type: ignore[arg-type]
                                 trigger=lambda event: None, gust_facts=gf.GustFlightFacts(0.3, 18.0))
    assert log is pilot.log and log.gust_leg_error is not None and "no position" in log.gust_leg_error
    scores = gf.score_gust_cases(log, LIMITS)
    assert all(not s.passed and s.error == f"{gf.NOT_FLOWN}: {log.gust_leg_error}" for s in scores)


# ------------------------------------------------------------------------------------- the FCS record ---
def test_fcs_artifacts_list_every_plant_and_case(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sv, "fly", lambda model, params, work_dir, config: _synthetic_log(ft, 0.4))
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: _passing_three())
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                                     config=sv.SitlConfig(gust_cases=True))
    assert fcs.passed and fcs.gust_passed is True
    assert [(c.plant, c.case) for c in fcs.gust_cases] == [(p, c) for p in PLANTS for c in gf.GUST_CASES]
    report = json.loads((tmp_path / "sitl_report.json").read_text())
    rows = report["attempts"][0]["gust_cases"]
    assert [(r["plant"], r["case"]) for r in rows] == [(p, c) for p in PLANTS for c in gf.GUST_CASES]
    thresholds = report["gust_thresholds"]
    assert thresholds["recovery_s"] == MAX_SETTLING_S and thresholds["roll_limit_deg"] > 0.0
    assert "gust" not in report["attempts"][0]


def test_a_run_with_gusts_off_records_no_gust_results(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sv, "fly", lambda model, params, work_dir, config: _synthetic_log(ft, 0.4))
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS)
    assert fcs.passed and fcs.gust_cases == () and fcs.gust_passed is None
    assert "gust_cases" not in fcs.model_dump() and "gust_passed" not in fcs.model_dump()
    report = json.loads((tmp_path / "sitl_report.json").read_text())
    assert report["gust_thresholds"] is None and report["attempts"][0]["gust_cases"] == []


def test_old_fcs_records_load_without_gust_fields() -> None:
    payload = {"param_path": "p", "sitl_report_path": "r", "passed": True, "roll_overshoot": 0.1,
               "pitch_overshoot": 0.1, "roll_settling_s": 1.0, "pitch_settling_s": 1.0,
               "max_transition_altitude_loss_m": 0.0}
    fcs = FCSArtifacts.model_validate(payload)
    assert fcs.gust_cases == () and fcs.gust_passed is None


def test_gust_case_result_round_trips() -> None:
    row = GustCaseResult(plant="hot", case="vertical_gust", peak_bank_deg=1.0, peak_pitch_deg=12.0,
                         min_pitch_deg=-11.0, max_alpha_deg=37.0, stalled=False, track_recovery_s=0.0,
                         altitude_recovery_s=6.0, passed=True)
    fcs = FCSArtifacts(param_path="p", sitl_report_path="r", passed=True, roll_overshoot=0.1, pitch_overshoot=0.1,
                       roll_settling_s=1.0, pitch_settling_s=1.0, max_transition_altitude_loss_m=0.0,
                       gust_cases=(row,), gust_passed=True)
    assert FCSArtifacts.model_validate_json(fcs.model_dump_json()) == fcs


# ---------------------------------------------------------------------------------------- the product ---
def test_the_product_run_flies_the_gust_cases(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from src import pipeline
    seen: list[Any] = []
    monkeypatch.setattr(sv, "generate_and_verify_fcs", lambda *args, **kwargs: seen.append(kwargs) or "fcs")
    req, sizing, bom, aero, cad = load_design("g1")
    assert pipeline.run_sitl(req, sizing, bom, aero, cad, tmp_path, lambda _: None, DEFAULT_ASSUMPTIONS) == "fcs"
    assert seen[0]["config"].gust_cases is True
    assert sv.SitlConfig().gust_cases is False  # off by default: a flight that does not ask for gusts is unchanged


# ------------------------------------------------------------------------ fix round 1: limits, header, retune ---
def test_each_gust_result_carries_the_limits_it_was_judged_against(monkeypatch: pytest.MonkeyPatch,
                                                                   tmp_path: Path) -> None:
    monkeypatch.setattr(sv, "fly", lambda model, params, work_dir, config: _synthetic_log(ft, 0.4))
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: _passing_three())
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    fcs = sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                                     config=sv.SitlConfig(gust_cases=True))
    report = json.loads((tmp_path / "sitl_report.json").read_text())
    thresholds = report["gust_thresholds"]
    for row in fcs.gust_cases:
        assert (row.roll_limit_deg, row.pitch_max_deg, row.pitch_min_deg, row.stall_alpha_deg) == (
            thresholds["roll_limit_deg"], thresholds["pitch_max_deg"], thresholds["pitch_min_deg"],
            thresholds["stall_alpha_deg"])
    for row in report["attempts"][0]["gust_cases"]:
        assert row["roll_limit_deg"] == thresholds["roll_limit_deg"]
        assert row["stall_alpha_deg"] == thresholds["stall_alpha_deg"]


def test_a_gust_result_saved_without_limits_loads_and_dumps_without_them() -> None:
    row = GustCaseResult(plant="hot", case="crosswind", peak_bank_deg=1.0, peak_pitch_deg=3.0, min_pitch_deg=2.0,
                         max_alpha_deg=3.0, stalled=False, track_recovery_s=6.0, altitude_recovery_s=6.0, passed=True)
    assert row.roll_limit_deg is None and row.stall_alpha_deg is None and row.detail is None
    dumped = row.model_dump()
    assert "roll_limit_deg" not in dumped and "stall_alpha_deg" not in dumped and "detail" not in dumped


def test_the_param_header_names_what_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    req = load_design("g1")[0]
    gust_failed = _attempt_with((_gust("lateral_gust", bank=50.0, attitude=True),), monkeypatch=monkeypatch)
    doublets_failed = _attempt_with(_passing_three(), roll_tau=2.0, monkeypatch=monkeypatch)
    passed = _attempt_with(_passing_three(), monkeypatch=monkeypatch)
    gusts_off = sv.score(_synthetic_log(ft, 2.0), 1.0)
    assert "SITL test FAILED (gust cases)" in sv._param_header(req, gust_failed)
    assert "SITL test FAILED (doublets)" in sv._param_header(req, doublets_failed)
    assert "SITL test PASSED" in sv._param_header(req, passed)
    assert "SITL doublet test FAILED at" in sv._param_header(req, gusts_off)  # unchanged with gusts off


def test_a_doublet_crash_with_gusts_on_steps_the_gains_down() -> None:
    crash = sv.AttemptResult(gain_scale=1.0, passed=False, error="SitlFlightError: stall",
                             gust=gf.not_flown_scores("SitlFlightError: stall"), gust_limits=LIMITS)
    assert sv.next_gain_scale(crash, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)


def test_a_transition_loss_with_a_gust_error_steps_the_gains_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: gf.not_flown_scores("no position"))
    lossy = sv.score(_synthetic_log(ft, 0.4, transition_dip_m=20.0), 1.0, LIMITS)
    assert lossy.transition_alt_loss_m >= sv.MAX_TRANSITION_ALT_LOSS_M
    assert sv.next_gain_scale(lossy, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)


def test_a_cut_window_breach_steps_the_gains_down(monkeypatch: pytest.MonkeyPatch) -> None:
    cut = _gust("crosswind", bank=50.0, attitude=True)
    monkeypatch.setattr(sv, "score_gust_cases", lambda log, limits: (gf.replace(cut, detail="window cut short"),))
    result = sv.score(_synthetic_log(ft, 0.4), 1.0, LIMITS)
    assert sv.next_gain_scale(result, 1.0, sv.DIRECTION_NONE) == (pytest.approx(0.75), sv.DIRECTION_DOWN)


def test_a_gusts_off_report_has_no_gust_leg_error_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(sv, "fly", lambda model, params, work_dir, config: _synthetic_log(ft, 0.4))
    monkeypatch.setattr(sv, "sitl_available", lambda binary: True)
    sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS)
    attempt = json.loads((tmp_path / "sitl_report.json").read_text())["attempts"][0]
    assert "gust_leg_error" not in attempt
    assert all("gust_leg_error" not in c["result"] for c in attempt["cases"])


def test_a_gust_leg_error_is_kept_in_the_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _leg_errors_on({1, 2}, monkeypatch)
    sv.generate_and_verify_fcs(*load_design("g1"), tmp_path, DEFAULT_ASSUMPTIONS,
                               config=sv.SitlConfig(gust_cases=True))
    attempt = json.loads((tmp_path / "sitl_report.json").read_text())["attempts"][0]
    assert all("mission upload timed out" in c["result"]["gust_leg_error"] for c in attempt["cases"])
