"""Sized MTOW vs the CAD's as-built mass (kit-fix spec 5.2; rulings K-57, K-64, K-65, K-70).

A kit-built design (the ledger's kit, or a cycle-resolved kit) agrees when the two are within MTOW_TOLERANCE (3 %,
reused), compared without the landing gear on both sides (K-66). Beyond it, a plain kit design is a failure (a closure
bug). A cycle-resolved kit has no self-consistent kit state, so its gap is disclosed as a WARNING, not blocking (K-64),
unless its kit as built is heavier than sized and the aircraft then breaks a mission limit at the as-built mass (stall
cap, hand-launch ceiling, kit cap, reserve: `limits.as_built_limit_failures`): that fails, naming the limit (K-70).
A design without a kit is not gated (its structure is sizing's own estimate), nor is a kit-sized design whose CAD
built no kit (final review M5: the kit its MTOW was sized on is not delivered; a design warning says so). The critic's
gate and the design warnings both read `as_built_agreement`. User-facing text carries no ruling IDs (final review M3).
"""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.components import SelectedBOM
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import NO_KIT_PREFIX, CADArtifacts, SizingOutput
from src.tools.as_built.closure import (CAD_POD_RERUN_TOL_M, CYCLE_RESOLVED_KIT_SOURCE, GEAR_KEY, KIT_SOURCE,
                                        MAX_CAD_RERUNS, MODEL_ESTIMATE)
from src.tools.as_built.limits import as_built_limit_failures
from src.tools.database.matcher import MTOW_TOLERANCE, check_mtow_convergence
from src.tools.sizing.pod_record import built_pod, cad_pod
from src.units import MM_PER_M, PERCENT

# Kit-fix spec 5.2: MTOW_TOLERANCE (3 %), reused, not a new constant
AGREEMENT_TOLERANCE: Final[float] = MTOW_TOLERANCE
KIT_BUILT_SOURCES: Final[frozenset[str]] = frozenset({KIT_SOURCE, CYCLE_RESOLVED_KIT_SOURCE})
CYCLE_WARNING_PREFIX: Final[str] = "WARNING (not blocking)"
LIMIT_FAILURE_PREFIX: Final[str] = "FAILED: the kit as built breaks a mission limit"
CYCLE_TEXT: Final[str] = "kit cycle: no kit state matches its own as-built mass, so the closest one is reported"
# User ruling 2026-12-21 (g1): a cycle-resolved kit is sized on the model's structure breakdown (K-57), said in words
MODEL_BREAKDOWN_TEXT: Final[str] = "sized on the model's structure breakdown, not on its own kit"
LIGHTER_TEXT: Final[str] = "lighter than sized: the mission limits hold"
LIMITS_HELD_TEXT: Final[str] = "within the mission limits at the as-built mass"
LIMITS_UNCHECKED_PREFIX: Final[str] = "limits not checked"  # re-review N5: never called a breach
WITHIN_BAND_TEXT: Final[str] = f"within ±{AGREEMENT_TOLERANCE * PERCENT:g} %; limits not re-checked"  # N6


@dataclass(frozen=True)
class Agreement:
    """`gated`: a kit-built design whose CAD built its kit; `within`: inside AGREEMENT_TOLERANCE; `cycle_resolved`: a
    cycle-resolved kit (K-57); `limit_failures`: what stops a heavier cycle-resolved kit being cleared at its as-built
    mass (K-70); `undelivered_kit`: a kit-sized design whose CAD built no kit (M5); `limits_checked`: False when a
    heavier cycle-resolved kit could not be re-checked against the limits (no requirements or parts list), so
    `limit_failures` names what is missing, not a breach (final review I1)."""

    gated: bool
    within: bool
    cycle_resolved: bool
    detail: str
    limit_failures: tuple[str, ...] = ()
    undelivered_kit: bool = False
    limits_checked: bool = True

    @property
    def blocks(self) -> bool:
        """A failure the run cannot converge with: a plain kit design outside the tolerance, or a cycle-resolved kit
        that breaks a mission limit at its heavier as-built mass."""
        return self.gated and not self.within and (not self.cycle_resolved or bool(self.limit_failures))

    @property
    def warning(self) -> Optional[str]:
        """The disclosed gap of a cycle-resolved kit outside the tolerance that blocks nothing (K-64), or a kit-sized
        design whose kit was not delivered (M5); else None."""
        disclosed = self.gated and not self.within and self.cycle_resolved and not self.blocks
        return self.detail if disclosed or self.undelivered_kit else None


def as_built_agreement(sizing: SizingOutput, cad: CADArtifacts, req: Optional[OperationalRequirements],
                       bom: Optional[SelectedBOM]) -> Agreement:
    """The agreement of `sizing` and `cad` (module docstring); `req` and `bom` re-check the limits of a heavier
    cycle-resolved kit (without either, that kit cannot be cleared). The detail quotes the gap once (review M2)."""
    source = sizing.structure_source
    if source not in KIT_BUILT_SOURCES:
        return Agreement(False, True, False, f"structure: {source or MODEL_ESTIMATE} (not gated: no kit)")
    if cad.kit_warning is not None and cad.kit_warning.startswith(NO_KIT_PREFIX):
        reason = cad.kit_warning.removeprefix(NO_KIT_PREFIX)
        return Agreement(False, True, False, f"structure: {source}; not gated (the CAD built no kit: {reason}); the "
                         "MTOW was sized on a kit that is not delivered", undelivered_kit=True)
    sized, built, basis = _compared(sizing, cad)
    within: bool = check_mtow_convergence(sized, built, AGREEMENT_TOLERANCE)
    gap: float = (built / sized - 1.0) * PERCENT
    tolerance: str = f"tolerance ±{AGREEMENT_TOLERANCE * PERCENT:g} %"
    cycle: bool = source == CYCLE_RESOLVED_KIT_SOURCE
    if within or not cycle:
        unchecked = f"; {WITHIN_BAND_TEXT}" if cycle and cad.as_built_mass_kg > sizing.mtow_kg else ""
        pod = "" if within else _pod_growth_text(sizing, cad)
        return Agreement(True, within, cycle,
                         f"structure: {source}; {basis}: {gap:+.1f} % ({tolerance}){unchecked}{pod}")
    failures, limits = _limits(sizing, cad, req, bom)
    # False only when a check was needed (a heavier kit) and could not run; a lighter kit needs none
    checked: bool = not failures or (req is not None and bom is not None)
    prefix = _prefix(failures, checked)
    detail = (f"structure: {source}; {prefix}: sized and built disagree by {gap:+.1f} % — {CYCLE_TEXT}, "
              f"{MODEL_BREAKDOWN_TEXT}; {basis}; {tolerance}; {limits}{_pod_growth_text(sizing, cad)}")
    return Agreement(True, within, cycle, detail, failures, limits_checked=checked)


def _pod_growth_text(sizing: SizingOutput, cad: CADArtifacts) -> str:
    """User ruling 2026-12-21 (g1_vtail): when the CAD built a wider pod than the one sizing flew, say so with both
    widths, and, once the CAD re-run (K-61, at most MAX_CAD_RERUNS) was used, that nothing re-sizes on it."""
    has_built = cad.pod is not None or cad.built_pod_m is not None  # not an old record's plain diameter and length
    flown, built = built_pod(sizing), cad_pod(cad) if has_built else None
    if flown is None or built is None or built.width_m - flown.width_m <= CAD_POD_RERUN_TOL_M:
        return ""
    used = f"; {_reruns_used_text()}, so nothing re-sizes on that pod" if cad.cad_reruns >= MAX_CAD_RERUNS else ""
    return (f"; the CAD built a {built.width_m * MM_PER_M:.1f} mm pod, wider than the "
            f"{flown.width_m * MM_PER_M:.1f} mm pod sizing flew (the kit pod search widens with the design's "
            f"mass){used}")


def _reruns_used_text() -> str:
    """The used-up CAD re-runs in words, from MAX_CAD_RERUNS (review minor 2)."""
    if MAX_CAD_RERUNS == 1:
        return "the one CAD re-run allowed has been used"
    return f"all {MAX_CAD_RERUNS} CAD re-runs allowed have been used"


def _prefix(failures: tuple[str, ...], checked: bool) -> str:
    """The detail's verdict: a breach, limits that could not be checked (fail-safe, N5), or the non-blocking warning."""
    if not failures:
        return CYCLE_WARNING_PREFIX
    if not checked:
        return f"FAILED: {failures[0]}"
    return LIMIT_FAILURE_PREFIX


def _limits(sizing: SizingOutput, cad: CADArtifacts, req: Optional[OperationalRequirements],
            bom: Optional[SelectedBOM]) -> tuple[tuple[str, ...], str]:
    """(what stops the kit being cleared, the text). Re-checked only when the kit as built is heavier than sized
    (K-70: a lighter kit is the conservative side); without a parts list a heavier kit cannot be cleared.
    Controller's call: the as-built mass flown is the CAD's total (the aircraft's own mass, gear included)."""
    as_built = cad.as_built_mass_kg
    if as_built <= sizing.mtow_kg:
        return (), LIGHTER_TEXT
    missing = [name for name, value in (("requirements", req), ("parts list", bom)) if value is None]
    if req is None or bom is None:
        unchecked = f"{LIMITS_UNCHECKED_PREFIX}: {' and '.join(missing)}"
        return (unchecked,), "the kit as built is heavier than sized and could not be cleared"
    failures = as_built_limit_failures(req, sizing, bom, as_built)
    return failures, ("; ".join(failures) if failures else LIMITS_HELD_TEXT)


def _compared(sizing: SizingOutput, cad: CADArtifacts) -> tuple[float, float, str]:
    """(sized, as built, the figures' text) without the landing gear on both sides (K-66): the CAD's residual gear is
    `gear_mass_kg` at its own packed leg height, not sizing's own gear item (K7), so it would not cancel. A missing gear
    key is 0 on that side (a gearless design's ledger has none, review I1/M1). Without a CAD ledger (the shell model,
    older records) the CAD's gear is not separable and the totals are compared."""
    totals: str = f"sized {sizing.mtow_kg:.3f} kg vs built {cad.as_built_mass_kg:.3f} kg"
    if cad.as_built_ledger is None:
        return sizing.mtow_kg, cad.as_built_mass_kg, f"{totals} (gear not separable: no CAD ledger)"
    sizing_gear: float = sizing.empty_mass_breakdown.get(GEAR_KEY, 0.0)
    cad_gear: float = cad.as_built_ledger.get(GEAR_KEY, 0.0)
    if sizing_gear == 0.0 and cad_gear == 0.0:
        return sizing.mtow_kg, cad.as_built_mass_kg, f"{totals} (no landing gear on either side)"
    sized, built = sizing.mtow_kg - sizing_gear, cad.as_built_mass_kg - cad_gear
    return sized, built, (f"{totals} in total, {sized:.3f} vs {built:.3f} kg without the landing gear (each side's own "
                          f"gear model: sizing {sizing_gear:.3f} kg, CAD {cad_gear:.3f} kg)")


__all__ = ["AGREEMENT_TOLERANCE", "Agreement", "CYCLE_WARNING_PREFIX", "KIT_BUILT_SOURCES", "LIMIT_FAILURE_PREFIX",
           "LIMITS_UNCHECKED_PREFIX",
           "as_built_agreement"]
