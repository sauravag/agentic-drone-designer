"""Display rows for the gust loads, the flutter estimates and the SITL gust cases (gust-flutter Task 16).

Shared by the report, the Streamlit tabs and the web API (re-exported by `presenters`). Every figure is read from the
record (`StructureChecks`, `GustCaseResult` with the limits it was judged against, `FCSArtifacts.gust_rating_flown_ms`)
or quoted from a cited constant; nothing is recomputed. The gust-case characterisation is labelled as such and never
as a limit (user ruling 2026-12-19: a case fails only on attitude or a stall still present at the end of the window).
A gust-rated design's gusts are cited as its rating (user ruling 2026-12-20: it flies its own rating).
"""
from typing import Final, Optional

from src.agent.critic_text import FLUTTER_NO_FIX_RECORDED, flight_gust_gate, outside_range
from src.schemas.fabrication import FabricationSettings
from src.schemas.state import CADArtifacts, FCSArtifacts, GustCaseResult, SizingOutput
from src.schemas.structure import FlutterRecord, GustLoadRecord, StructureChecks, TailGustRecord
from src.tools.flight_control.runtime import MAX_SETTLING_S
from src.tools.structures.gust_basis import (AEP83_EDITION, CROSSWIND_KT, FLUTTER_MARGIN_ON_VD, GUST_GRADIENT_CHORDS,
                                            GUST_LIFT_OVERSHOOT, GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS,
                                            TN4197_PANEL_AR_RANGE, TN4197_THICKNESS_RANGE)
from src.tools.structures.gust_loads import (DOWNWASH_FACTOR, GUST_RATING_CAVEAT, KGT_UPPER_BOUND, gust_velocities_ms,
                                             rating_warning)
from src.units import PERCENT

NO_FIGURE: Final[str] = "-"
NOT_RECORDED: Final[str] = "not recorded"
UL5_3: Final[str] = f"{AEP83_EDITION} UL5.3"
_AR_MIN, _AR_MAX = TN4197_PANEL_AR_RANGE
_TC_MIN, _TC_MAX = TN4197_THICKNESS_RANGE

# The flagged estimates behind the gust and flutter table (the record's own notes add the tail GJ and the balancing
# load); each quotes the constant it describes. `structure_estimates` adds the gust velocities' sentence.
_FIXED_ESTIMATES: Final[tuple[str, ...]] = (
    f"Flutter speeds are NACA TN 4197 (Martin, 1958) Eq. 18 estimates, a 'crude' bending-torsion criterion. Its Fig. 4 "
    f"is calibrated on missile-fin panels of aspect ratio {_AR_MIN:g}–{_AR_MAX:g} and t/c "
    f"{_TC_MIN * PERCENT:g}–{_TC_MAX * PERCENT:g} %; UAV wing panels usually lie above that range (the underlying "
    "Theodorsen-Garrick formula is for high-AR wings, but the empirical calibration is not). A surface outside the "
    "range is an advisory estimate and never fails the flutter gate.",
    f"The flutter requirement is {AEP83_EDITION} UL.8's margin of {FLUTTER_MARGIN_ON_VD:g} V_D, compared as true "
    "airspeed at the checked altitude.",
    f"The vertical tail's gust alleviation K_gt (CS-VLA 443) falls back to its upper bound {KGT_UPPER_BOUND:g} when no "
    "yaw radius of gyration can be estimated (conservative).",
    f"The horizontal tail's gust increment uses a downwash factor of {DOWNWASH_FACTOR:g} (1 - dε/dα): no downwash "
    "model exists (conservative).",
)
CHARACTERISED: Final[str] = "(characterised)"
RECOVERY_REFERENCE: Final[str] = f"(characterised; {MAX_SETTLING_S:g} s reference, not gated)"
GUST_SUMMARY_CHECK: Final[str] = "Gust and crosswind cases (AUTO leg)"
GUST_SUMMARY_LIMIT: Final[str] = "bank and pitch within the flown limits; no stall at the end of the window"
GATED_COLUMNS: Final[tuple[str, ...]] = ("Peak bank", "Pitch range", "Stall at window end")
CHARACTERISED_COLUMNS: Final[tuple[str, ...]] = (
    f"In-pulse max alpha {CHARACTERISED}", f"After the pulse {CHARACTERISED}", f"Track recovery {RECOVERY_REFERENCE}",
    f"Altitude recovery {RECOVERY_REFERENCE}")


def structure_estimates(gust_rating_ms: Optional[float]) -> tuple[str, ...]:
    """The flagged estimates, ending with the gust velocities: AEP-83 UL5.3's, or a gust-rated design's rating with
    its V_Cmax gust scaled in the same proportion (`gust_velocities_ms`)."""
    if gust_rating_ms is None:
        gusts = (f"Gust velocities are {UL5_3} values, ±{GUST_UDE_AT_VC_MS:g} m/s at V_C and "
                 f"±{GUST_UDE_AT_VCMAX_MS:g} m/s at V_Cmax (later editions are not public).")
    else:
        at_vc, at_vcmax = gust_velocities_ms(gust_rating_ms)
        gusts = (f"Gust velocities are the design's gust rating, {at_vc:.1f} m/s at V_C, and {at_vcmax:.1f} m/s at "
                 f"V_Cmax, scaled in the same proportion from {UL5_3}'s {GUST_UDE_AT_VC_MS:g} / "
                 f"{GUST_UDE_AT_VCMAX_MS:g} m/s (later editions are not public). The rating is "
                 f"{GUST_RATING_CAVEAT}.")
    return (*_FIXED_ESTIMATES, gusts)


def rated_flight_text(fcs: Optional[FCSArtifacts]) -> Optional[str]:
    """E.g. "flown at its 9.1 m/s gust rating, not the standard's 15.2 m/s"; None when the standard's gust flew,
    including a rating that reads as the standard's own figure (it would say "15.2 m/s, not the standard's 15.2")."""
    if fcs is None or fcs.gust_rating_flown_ms is None:
        return None
    rating = f"{fcs.gust_rating_flown_ms:.1f}"
    if rating == f"{GUST_UDE_AT_VC_MS:.1f}":
        return None
    return f"flown at its {rating} m/s gust rating, not the standard's {GUST_UDE_AT_VC_MS:g} m/s"


def gust_flight_note(fcs: FCSArtifacts) -> str:
    """The note under the gust-case table: the characterisation is not a limit, and which gusts were flown."""
    rated = rated_flight_text(fcs)
    gusts = (f"{UL5_3}'s {GUST_UDE_AT_VC_MS:g} m/s" if rated is None
             else f"{fcs.gust_rating_flown_ms:.1f} m/s")
    flown = ("" if rated is None  # the aircraft, not the gusts, is rated
             else f", because the aircraft was {rated} ({GUST_RATING_CAVEAT})")
    return (f"Characterisation, not limits ({AEP83_EDITION} UL47.4: 'characterise' the gust response): the in-pulse "
            "alpha, the alpha peak after the pulse with its time above the stall alpha, and the track and altitude "
            "recovery times are reported only. A case fails only on bank or pitch outside the flown limits, or a "
            f"stall still present at the end of the window. The recovery reference is the SRS 4.4 settling time, "
            f"{MAX_SETTLING_S:g} s. The vertical and lateral gusts are {gusts} 1-cosine gusts at V_C with a "
            f"{GUST_GRADIENT_CHORDS:g}-chord gradient (CS-VLA 333(c)){flown}; the {CROSSWIND_KT:g} kt crosswind is "
            "borrowed from CS-VLA 233(a) (no small-UAS value exists) and is not scaled by a gust rating.")


# ------------------------------------------------------------------------------------------ structure rows ---
def _row(check: str, result: str, limit: str = "", status: str = "") -> dict[str, str]:
    return {"Check": check, "Result": result, "Limit": limit, "Status": status}


def _rating_row(gust_rating_ms: float) -> dict[str, str]:
    return _row("Gust rating (a limit on this design)", rating_warning(gust_rating_ms),
                f"{UL5_3}: {GUST_UDE_AT_VC_MS:g} m/s at V_C", "rated below the standard")


def _gust_source(record: GustLoadRecord, rated: bool) -> str:
    """Where the case's gust comes from: UL5.3, or on a rated design its rating (V_C) and the scaled V_Cmax gust."""
    if not rated:
        return UL5_3
    return "design gust rating" if record.case == "V_C" else f"rating-scaled from {UL5_3}"


def _n_limit_text(n_limit: Optional[float], recorded: bool) -> str:
    if n_limit is None:
        return "n_limit not recorded"
    return f"n_limit {n_limit:g}" + ("" if recorded else " (default; no fabrication settings recorded)")


LIFT_CAP_RULE: Final[str] = (f"cap {GUST_LIFT_OVERSHOOT:g} (V/V_S)² by the wing's lift, CS-22 Amdt 3 22.341(b), "
                              "with NACA Report 997's 25 % dynamic overshoot of maximum lift")
DOWN_CAP_RULE: Final[str] = (f"cap {GUST_LIFT_OVERSHOOT:g} CL_min q/(W/S) by the wing's negative lift, CS-22 Amdt 3 "
                             "22.331(d)(1)")


def _cap_text(record: GustLoadRecord) -> str:
    """What the lift cap did to the case (Task 13k): the uncapped Pratt n, the CL it would need against the wing's
    CL_max, and the rule; or that the Pratt n is within the cap."""
    pratt, needed, cl_max = record.pratt_load_factor, record.cl_needed, record.cl_max
    if pratt is None or needed is None or cl_max is None:
        return "CS-VLA 341"
    if pratt <= record.load_factor:
        return f"CS-VLA 341; within the {LIFT_CAP_RULE}"
    return (f"capped: the CS-VLA 341 n {pratt:.2f} would need CL {needed:.2f} against the wing's CL_max {cl_max:.2f}; "
            f"{LIFT_CAP_RULE}")


def _down_gust(record: GustLoadRecord) -> float:
    """The case's down gust as recorded (capped, fix round 1 of 13k); 2 - the Pratt n for a record without it."""
    if record.down_load_factor is not None:
        return record.down_load_factor
    return 2.0 - (record.pratt_load_factor if record.pratt_load_factor is not None else record.load_factor)


def _down_text(record: GustLoadRecord) -> str:
    """What the negative lift cap did to the down gust: the Pratt figure, the CL it would need against CL_min, and
    the rule; or that the Pratt figure is within the cap."""
    down, pratt, needed, cl_min = _down_gust(record), record.pratt_load_factor, record.cl_needed, record.cl_min
    if pratt is None or needed is None or cl_min is None or record.down_load_factor is None:
        return f"down gust n {down:.2f}"
    pratt_down = 2.0 - pratt
    if pratt_down >= down:
        return f"down gust n {down:.2f}, CS-VLA 341; within the {DOWN_CAP_RULE} (CL_min {cl_min:.2f})"
    return (f"down gust capped to n {down:.2f}: the CS-VLA 341 n {pratt_down:.2f} would need CL "
            f"{needed * pratt_down / pratt:.2f} against the wing's CL_min {cl_min:.2f}; {DOWN_CAP_RULE}")


def _wing_gust_row(record: GustLoadRecord, n_limit: Optional[float], recorded: bool, rated: bool) -> dict[str, str]:
    """One wing gust case (its up and down gust) against the run's limit load factor; when either is beyond it, the
    gust case sizes the spar (`tubes.wing_design_load_factor` takes the larger), as the governing row says."""
    larger = max(abs(n) for _, n in _gust_magnitudes(record))
    status = "" if n_limit is None else "sizes the spar" if larger > n_limit else "within n_limit"
    return _row(f"Wing gust load factor at {record.case} (U {record.gust_ms:.1f} m/s, {_gust_source(record, rated)})",
                f"n {record.load_factor:.2f} at {record.speed_ms:.1f} m/s EAS (K_g {record.alleviation:.2f}; "
                f"{_cap_text(record)}); {_down_text(record)}", _n_limit_text(n_limit, recorded), status)


def _gust_magnitudes(record: GustLoadRecord) -> tuple[tuple[str, float], ...]:
    """(name, n) of the case's up gust and down gust, both as recorded (capped)."""
    return ((f"{record.case} up gust", record.load_factor), (f"{record.case} down gust", _down_gust(record)))


def _governing_row(records: tuple[GustLoadRecord, ...], n_limit: Optional[float]) -> list[dict[str, str]]:
    """Which case governs the wing's bending: the manoeuvre n_limit, or the gust (up or down) of the largest
    magnitude (none without n_limit)."""
    if n_limit is None or not records:
        return []
    name, n = max((pair for r in records for pair in _gust_magnitudes(r)), key=lambda pair: abs(pair[1]))
    text = (f"manoeuvre n_limit {n_limit:g} governs the wing" if n_limit >= abs(n)
            else f"the {name}, n {n:.2f}, governs the wing")
    return [_row("Wing design load case", text, f"n_limit {n_limit:g}")]


def _tail_gust_row(record: TailGustRecord) -> dict[str, str]:
    balancing = "" if record.balancing_load_included else " (no balancing load)"
    governs = "gust governs" if record.governing == "gust" else "R35 governs"
    return _row(f"{record.surface} gust panel load vs R35 (governing)",
                f"gust {record.gust_panel_load_n:.1f} N{balancing}", f"R35 {record.r35_panel_load_n:.1f} N", governs)


def _flutter_result(record: FlutterRecord) -> str:
    """The estimate with its margin; an advisory one names the parameter outside TN 4197's range, a gated one left
    short what its structure choice tried."""
    if record.note is not None:
        text = f"not assessed ({record.note})"
    else:
        text = (f"{record.flutter_speed_ms:.1f} m/s TAS, margin "
                f"{record.flutter_speed_ms / record.required_ms:.2f}")
    if not record.gated:
        return f"{text} (advisory: {outside_range(record)})"
    return text if record.passed else f"{text}; {record.fix_tried or FLUTTER_NO_FIX_RECORDED}"


def _flutter_row(record: FlutterRecord, altitude_m: float) -> dict[str, str]:
    status = "advisory" if not record.gated else "pass" if record.passed else "fail"
    return _row(f"{record.surface}: Flutter speed (NACA TN 4197, estimate)", _flutter_result(record),
                f"≥ {FLUTTER_MARGIN_ON_VD:g} V_D = {record.required_ms:.1f} m/s TAS at {altitude_m:.0f} m", status)


def structure_rows(checks: StructureChecks, n_limit: Optional[float] = None, gust_rating_ms: Optional[float] = None,
                   n_limit_recorded: bool = True) -> list[dict[str, str]]:
    """Check / Result / Limit / Status: the gust rating (a gust-rated design), the wing gust cases against the run's
    `n_limit` (FabricationSettings; "not recorded" without it, labelled the default when the run recorded no
    settings), each tail's gust load against R35, each surface's flutter estimate against 1.22 V_D, then the notes."""
    rated = gust_rating_ms is not None
    return [*([_rating_row(gust_rating_ms)] if gust_rating_ms is not None else []),
            *(_wing_gust_row(r, n_limit, n_limit_recorded, rated) for r in checks.wing_gust),
            *_governing_row(checks.wing_gust, n_limit),
            *(_tail_gust_row(r) for r in checks.tail_gust),
            *(_flutter_row(r, checks.altitude_m) for r in checks.flutter),
            *(_row("Note", note) for note in checks.notes)]


def kit_structure_rows(cad: Optional[CADArtifacts], settings: FabricationSettings, sizing: Optional[SizingOutput],
                       settings_recorded: bool = True) -> Optional[list[dict[str, str]]]:
    """`structure_rows` for a run (the Streamlit tab and the web API): its fabrication settings' n_limit and the
    design's gust rating; None without the checks (no kit, or a record saved before them)."""
    if cad is None or cad.structure_checks is None:
        return None
    return structure_rows(cad.structure_checks, settings.n_limit, sizing.gust_rating_ms if sizing else None,
                          settings_recorded)


# ------------------------------------------------------------------------------------------ gust case rows ---
def _limited(text: str, limit: Optional[str]) -> str:
    return text if limit is None else f"{text} ({limit})"


def _bank(case: GustCaseResult) -> str:
    limit = None if case.roll_limit_deg is None else f"limit ±{case.roll_limit_deg:g}°"
    return _limited(f"{case.peak_bank_deg:.1f}°", limit)


def _pitch(case: GustCaseResult) -> str:
    limit = (None if case.pitch_min_deg is None or case.pitch_max_deg is None
             else f"limits {case.pitch_min_deg:g}° to {case.pitch_max_deg:g}°")
    return _limited(f"{case.min_pitch_deg:.1f}° to {case.peak_pitch_deg:.1f}°", limit)


def _stall(case: GustCaseResult) -> str:
    limit = None if case.stall_alpha_deg is None else f"stall alpha {case.stall_alpha_deg:.2f}°"
    return _limited("yes" if case.stalled else "no", limit)


def _after_pulse(case: GustCaseResult) -> str:
    if case.post_pulse_peak_alpha_deg is None or case.time_above_stall_s is None:
        return NO_FIGURE
    return f"alpha peak {case.post_pulse_peak_alpha_deg:.1f}°, {case.time_above_stall_s:.2f} s above stall"


def _recovery(time_s: float, settled: Optional[bool], residual_m: Optional[float]) -> str:
    """The recovery time when it settled; a record saved without the settled flag cannot tell a time from the window
    sentinel (STEP_HOLD_S when it never settled), so it reads "not recorded"."""
    if settled is None:
        return NOT_RECORDED
    if not settled:
        residual = "" if residual_m is None else f" (residual {residual_m:.2f} m)"
        return f"not settled in {time_s:.1f} s{residual}"
    return f"{time_s:.2f} s"


def _gated_figures(case: GustCaseResult) -> dict[str, str]:
    """The figures the case is judged on, each against the limit it carries (`GATED_COLUMNS`)."""
    return dict(zip(GATED_COLUMNS, (_bank(case), _pitch(case), _stall(case))))


def _characterised_figures(case: GustCaseResult) -> dict[str, str]:
    """The figures reported only (`CHARACTERISED_COLUMNS`)."""
    return dict(zip(CHARACTERISED_COLUMNS, (
        f"{case.max_alpha_deg:.1f}°", _after_pulse(case),
        _recovery(case.track_recovery_s, case.track_settled, case.track_residual_m),
        _recovery(case.altitude_recovery_s, case.altitude_settled, case.altitude_residual_m))))


def _gust_row(case: GustCaseResult) -> dict[str, str]:
    """One plant x case; a case not flown or not scored shows its error and no figures (its metrics are zeros)."""
    gated, characterised = _gated_figures(case), _characterised_figures(case)
    if case.error is not None:
        gated, characterised = dict.fromkeys(gated, NO_FIGURE), dict.fromkeys(characterised, NO_FIGURE)
    return {"Plant": case.plant, "Case": case.case, **gated, "Pass": "yes" if case.passed else "no",
            **characterised, "Note": case.error or case.detail or ""}


def gust_case_rows(fcs: FCSArtifacts) -> list[dict[str, str]]:
    """One row per plant x case of the shipped attempt; empty for a flight without the gust cases."""
    return [_gust_row(case) for case in fcs.gust_cases]


def gust_summary_row(fcs: FCSArtifacts) -> Optional[dict[str, str]]:
    """The SITL table's one gust row (`fcs_rows`), saying when a gust-rated design flew its rating; None when the gust
    cases were not flown."""
    if fcs.gust_passed is None:
        return None
    passed = sum(1 for case in fcs.gust_cases if case.passed)
    rated = rated_flight_text(fcs)
    return {"Check": GUST_SUMMARY_CHECK,
            "Result": f"{passed} of {len(fcs.gust_cases)} passed"
            + ("" if rated is None else f" ({rated}; {GUST_RATING_CAVEAT})"),
            "Limit": GUST_SUMMARY_LIMIT, "Pass": "yes" if fcs.gust_passed else "no"}


def flight_gust_suffix(fcs: Optional[FCSArtifacts]) -> str:
    """The flight-gust gate (`FLIGHT_CHECKS`) as part of the simulated flight: the failed cases, or that they were
    flown. Empty for a flight without the gust cases (gusts off, or a record saved before them). Moved unchanged from
    `results_summary._gust_note` (third master merge: results_summary under the UI line limit)."""
    gate = flight_gust_gate(fcs)
    if gate is None:
        return ""
    return " (gust and crosswind cases included)" if gate.passed else f" (gust cases: {', '.join(gate.failed_cases)})"
