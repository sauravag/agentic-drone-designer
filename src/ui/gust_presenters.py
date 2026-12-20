"""Display rows for the gust loads, the flutter estimates and the SITL gust cases (gust-flutter Task 16).

Shared by the report, the Streamlit tabs and the web API (re-exported by `presenters`). Every figure is read from the
record (`StructureChecks`, `GustCaseResult` with the limits it was judged against) or quoted from a cited constant;
nothing is recomputed. The gust-case characterisation is labelled as such and never as a limit (user ruling
2026-12-19: a case fails only on attitude or a stall still present at the end of the window).
"""
from typing import Any, Final, Mapping, Optional, Sequence

from src.agent.critic import FLUTTER_NO_FIX_RECORDED, flight_gust_gate, gates_as_dicts, outside_range
from src.schemas.fabrication import FabricationSettings
from src.schemas.state import CADArtifacts, FCSArtifacts, GustCaseResult, SizingOutput
from src.schemas.structure import FlutterRecord, GustLoadRecord, StructureChecks, TailGustRecord
from src.tools.flight_control.runtime import MAX_SETTLING_S
from src.tools.structures.gust_basis import (AEP83_EDITION, CROSSWIND_KT, FLUTTER_MARGIN_ON_VD, GUST_GRADIENT_CHORDS,
                                            GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS, TN4197_PANEL_AR_RANGE,
                                            TN4197_THICKNESS_RANGE)
from src.tools.structures.gust_loads import DOWNWASH_FACTOR, KGT_UPPER_BOUND, rating_warning
from src.units import PERCENT

FLIGHT_GUST_GATE: Final[str] = "flight_gust"
NO_FIGURE: Final[str] = "-"
_AR_MIN, _AR_MAX = TN4197_PANEL_AR_RANGE
_TC_MIN, _TC_MAX = TN4197_THICKNESS_RANGE

# The flagged estimates behind the gust and flutter table (the record's own notes add the tail GJ and the balancing
# load); each quotes the constant it describes.
STRUCTURE_ESTIMATES: Final[tuple[str, ...]] = (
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
    f"Gust velocities are {AEP83_EDITION} UL5.3 values, ±{GUST_UDE_AT_VC_MS:g} m/s at V_C and "
    f"±{GUST_UDE_AT_VCMAX_MS:g} m/s at V_Cmax (later editions are not public).",
)
GUST_CHARACTERISATION_NOTE: Final[str] = (
    "Characterisation, not limits (AEP-83 UL47.4: 'characterise' the gust response): the in-pulse alpha, the alpha "
    "peak after the pulse with its time above the stall alpha, and the track and altitude recovery times are reported "
    "only. A case fails only on bank or pitch outside the flown limits, or a stall still present at the end of the "
    f"window. The recovery reference is the SRS 4.4 settling time, {MAX_SETTLING_S:g} s. The vertical and lateral "
    f"gusts are {AEP83_EDITION} UL5.3's {GUST_UDE_AT_VC_MS:g} m/s 1-cosine gusts at V_C with a "
    f"{GUST_GRADIENT_CHORDS:g}-chord gradient (CS-VLA 333(c)); the {CROSSWIND_KT:g} kt crosswind is borrowed from "
    "CS-VLA 233(a) (no small-UAS value exists).")
CHARACTERISED: Final[str] = "(characterised)"
RECOVERY_REFERENCE: Final[str] = f"(characterised; {MAX_SETTLING_S:g} s reference, not gated)"
GUST_SUMMARY_CHECK: Final[str] = "Gust and crosswind cases (AUTO leg)"
GUST_SUMMARY_LIMIT: Final[str] = "bank and pitch within the flown limits; no stall at the end of the window"


# ------------------------------------------------------------------------------------------ structure rows ---
def _row(check: str, result: str, limit: str = "", status: str = "") -> dict[str, str]:
    return {"Check": check, "Result": result, "Limit": limit, "Status": status}


def _rating_row(gust_rating_ms: float) -> dict[str, str]:
    return _row("Gust rating (a limit on this design)", rating_warning(gust_rating_ms),
                f"AEP-83 Ed A UL5.3: {GUST_UDE_AT_VC_MS:g} m/s at V_C", "rated below the standard")


def _wing_gust_row(record: GustLoadRecord, n_limit: Optional[float]) -> dict[str, str]:
    """One wing gust case against the run's limit load factor; above it, the gust case sizes the spar
    (`tubes.wing_design_load_factor` takes the larger)."""
    status = "" if n_limit is None else "sizes the spar" if record.load_factor > n_limit else "within n_limit"
    return _row(f"Wing gust load factor at {record.case} (U {record.gust_ms:.1f} m/s, AEP-83 Ed A UL5.3)",
                f"n {record.load_factor:.2f} at {record.speed_ms:.1f} m/s EAS (K_g {record.alleviation:.2f}, "
                "CS-VLA 341)", "n_limit not recorded" if n_limit is None else f"n_limit {n_limit:g}", status)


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


def structure_rows(checks: StructureChecks, n_limit: Optional[float] = None,
                   gust_rating_ms: Optional[float] = None) -> list[dict[str, str]]:
    """Check / Result / Limit / Status: the gust rating (a gust-rated design), the wing gust cases against the run's
    `n_limit` (FabricationSettings; "not recorded" without it), each tail's gust load against R35, each surface's
    flutter estimate against 1.22 V_D, then the record's notes."""
    return [*([_rating_row(gust_rating_ms)] if gust_rating_ms is not None else []),
            *(_wing_gust_row(r, n_limit) for r in checks.wing_gust),
            *(_tail_gust_row(r) for r in checks.tail_gust),
            *(_flutter_row(r, checks.altitude_m) for r in checks.flutter),
            *(_row("Note", note) for note in checks.notes)]


def kit_structure_rows(cad: Optional[CADArtifacts], settings: FabricationSettings,
                       sizing: Optional[SizingOutput]) -> Optional[list[dict[str, str]]]:
    """`structure_rows` for a run (the Streamlit tab and the web API): its fabrication settings' n_limit and the
    design's gust rating; None without the checks (no kit, or a record saved before them)."""
    if cad is None or cad.structure_checks is None:
        return None
    return structure_rows(cad.structure_checks, settings.n_limit, sizing.gust_rating_ms if sizing else None)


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
    if settled is False:
        residual = "" if residual_m is None else f" (residual {residual_m:.2f} m)"
        return f"not settled in {time_s:.1f} s{residual}"
    return f"{time_s:.2f} s"


def _gust_figures(case: GustCaseResult) -> dict[str, str]:
    """The case's figures: the gated ones against the limits it carries, then the characterisation."""
    return {"Peak bank": _bank(case), "Pitch range": _pitch(case), "Stall at window end": _stall(case),
            f"In-pulse max alpha {CHARACTERISED}": f"{case.max_alpha_deg:.1f}°",
            f"After the pulse {CHARACTERISED}": _after_pulse(case),
            f"Track recovery {RECOVERY_REFERENCE}": _recovery(case.track_recovery_s, case.track_settled,
                                                             case.track_residual_m),
            f"Altitude recovery {RECOVERY_REFERENCE}": _recovery(case.altitude_recovery_s, case.altitude_settled,
                                                                case.altitude_residual_m)}


def _gust_row(case: GustCaseResult) -> dict[str, str]:
    """One plant x case; a case not flown or not scored shows its error and no figures (its metrics are zeros)."""
    figures = _gust_figures(case)
    if case.error is not None:
        figures = dict.fromkeys(figures, NO_FIGURE)
    gated, characterised = list(figures.items())[:3], list(figures.items())[3:]
    return {"Plant": case.plant, "Case": case.case, **dict(gated), "Pass": "yes" if case.passed else "no",
            **dict(characterised), "Note": case.error or case.detail or ""}


def gust_case_rows(fcs: FCSArtifacts) -> list[dict[str, str]]:
    """One row per plant x case of the shipped attempt; empty for a flight without the gust cases."""
    return [_gust_row(case) for case in fcs.gust_cases]


def gust_summary_row(fcs: FCSArtifacts) -> Optional[dict[str, str]]:
    """The SITL table's one gust row (`fcs_rows`); None when the gust cases were not flown."""
    if fcs.gust_passed is None:
        return None
    passed = sum(1 for case in fcs.gust_cases if case.passed)
    return {"Check": GUST_SUMMARY_CHECK, "Result": f"{passed} of {len(fcs.gust_cases)} passed",
            "Limit": GUST_SUMMARY_LIMIT, "Pass": "yes" if fcs.gust_passed else "no"}


# ---------------------------------------------------------------------------------------- the gate row ---
def gates_with_flight_gust(gates: Sequence[Mapping[str, Any]],
                           fcs: Optional[FCSArtifacts]) -> tuple[Mapping[str, Any], ...]:
    """The gates with the flight-gust row added when the record flew the gust cases and the gates lack it: the critic
    sees SITL only on a failure, so a passing run would otherwise show no row (Task 15 concern 1). Records without the
    gust cases come back unchanged."""
    gate = flight_gust_gate(fcs)
    if gate is None or any(g.get("name") == FLIGHT_GUST_GATE for g in gates):
        return tuple(gates)
    return (*gates, *gates_as_dicts([gate]))
