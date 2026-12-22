"""The SITL doublet-test rows (results against the SRS limits), Streamlit-free; `presenters` re-exports them."""

from typing import Final, Optional

from src.schemas.state import FCSArtifacts, PlantCaseResult
from src.tools.flight_control.runtime import (MAX_OVERSHOOT, MAX_SETTLING_S, MAX_STEADY_STATE_ERROR,
                                              MAX_TRANSITION_ALT_LOSS_M)
from src.ui.gust_presenters import gust_summary_row

WORST_PLANT_LABEL: Final[str] = ", worst plant"  # suffix for step rows that hold the worst over the plants
# BOM row label -> the avionics role whose named estimate (ruling R3) a part without a published draw counts at.


def fcs_rows(fcs: FCSArtifacts) -> list[dict[str, str]]:
    """SITL doublet-test results against the SRS limits; with perturbed plants the step rows are the worst plant."""
    worst: str = WORST_PLANT_LABEL if fcs.perturbation_cases else ""
    candidates: list[tuple[str, Optional[float], float, str]] = [
        (f"Roll overshoot{worst} (+15° step)", fcs.roll_overshoot, MAX_OVERSHOOT, "%"),
        (f"Roll settling time{worst}", fcs.roll_settling_s, MAX_SETTLING_S, "s"),
        (f"Roll steady offset{worst}", fcs.roll_steady_state_error, MAX_STEADY_STATE_ERROR, "%"),
        (f"Pitch overshoot{worst} (+10° step)", fcs.pitch_overshoot, MAX_OVERSHOOT, "%"),
        (f"Pitch settling time{worst}", fcs.pitch_settling_s, MAX_SETTLING_S, "s"),
        (f"Pitch steady offset{worst}", fcs.pitch_steady_state_error, MAX_STEADY_STATE_ERROR, "%"),
        ("Transition altitude loss", fcs.max_transition_altitude_loss_m, MAX_TRANSITION_ALT_LOSS_M, "m"),
    ]
    # a record saved before the steady offset was measured has no offset rows (not a 0 % that was never measured)
    entries: list[tuple[str, float, float, str]] = [(n, v, lim, u) for n, v, lim, u in candidates if v is not None]
    rows = [{"Check": name, "Result": format_measure(value, unit), "Limit": f"< {format_measure(limit, unit)}",
             "Pass": "yes" if value < limit else "no"} for name, value, limit, unit in entries]
    rows.append({"Check": "Rate-gain scale / attempts", "Result": f"{fcs.gain_scale:.3f} / {fcs.attempts}",
                 "Limit": "", "Pass": "yes" if fcs.passed else "no"})
    if fcs.perturbation_cases:
        names: str = ", ".join(c.case for c in fcs.perturbation_cases)
        rows.append({"Check": f"Worst case (of {names})", "Result": fcs.governing_case, "Limit": "",
                     "Pass": "yes" if fcs.passed else "no"})
        rows += [_plant_row(c) for c in fcs.perturbation_cases]
    gust = gust_summary_row(fcs)  # a record flown without the gust cases has none (gust-flutter Task 16)
    return rows if gust is None else [*rows, gust]


def _plant_row(case: PlantCaseResult) -> dict[str, str]:
    """One plant's roll/pitch result, gated on the same SRS limits as the nominal rows."""
    if case.error:
        return {"Check": f"Plant: {case.case}", "Result": f"crashed: {case.error}", "Limit": "", "Pass": "no"}
    passed: bool = (max(case.roll_overshoot, case.pitch_overshoot) < MAX_OVERSHOOT
                    and max(case.roll_settling_s, case.pitch_settling_s) < MAX_SETTLING_S
                    and max(case.roll_steady_state_error or 0.0, case.pitch_steady_state_error or 0.0)
                    < MAX_STEADY_STATE_ERROR)
    result: str = (f"roll {case.roll_overshoot:.0%} / {case.roll_settling_s:.1f} s, "
                   f"pitch {case.pitch_overshoot:.0%} / {case.pitch_settling_s:.1f} s")
    return {"Check": f"Plant: {case.case}", "Result": result, "Limit": "", "Pass": "yes" if passed else "no"}


def format_measure(value: float, unit: str) -> str:
    """A measured value with its unit: a fraction prints as a percentage (unit "%"), anything else to 2 decimals."""
    return f"{value:.0%}" if unit == "%" else f"{value:.2f} {unit}"
