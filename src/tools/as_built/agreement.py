"""Sized MTOW vs the CAD's as-built mass (kit-fix spec 5.2; rulings K-57, K-64, K-65).

A kit-built design (the ledger's kit, or a cycle-resolved kit) agrees when the two are within MTOW_TOLERANCE (3 %,
reused), compared without the landing gear on both sides (K-66). Beyond it, a plain kit design is a failure (a closure
bug), and a cycle-resolved kit is a WARNING (K-64): it has no self-consistent kit state, so the gap is disclosed, not
blocking. A design without a kit is not gated (its structure is sizing's own estimate). The critic's gate and the
design warnings both read `as_built_agreement`.
"""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.state import NO_KIT_PREFIX, CADArtifacts, SizingOutput
from src.tools.as_built.closure import CYCLE_RESOLVED_KIT_SOURCE, GEAR_KEY, KIT_SOURCE, MODEL_ESTIMATE
from src.tools.database.matcher import MTOW_TOLERANCE, check_mtow_convergence

# Kit-fix spec 5.2: MTOW_TOLERANCE (3 %), reused, not a new constant
AGREEMENT_TOLERANCE: Final[float] = MTOW_TOLERANCE
KIT_BUILT_SOURCES: Final[frozenset[str]] = frozenset({KIT_SOURCE, CYCLE_RESOLVED_KIT_SOURCE})
PERCENT: Final[float] = 100.0
CYCLE_WARNING_PREFIX: Final[str] = "WARNING (K-64, not blocking)"


@dataclass(frozen=True)
class Agreement:
    """`gated`: a kit-built design; `within`: inside AGREEMENT_TOLERANCE; `cycle_resolved`: a K-57 kit."""

    gated: bool
    within: bool
    cycle_resolved: bool
    detail: str

    @property
    def blocks(self) -> bool:
        """A failure the run cannot converge with: a plain kit design outside the tolerance."""
        return self.gated and not self.within and not self.cycle_resolved

    @property
    def warning(self) -> Optional[str]:
        """The disclosed gap of a cycle-resolved kit outside the tolerance (K-64), else None."""
        return self.detail if self.gated and not self.within and self.cycle_resolved else None


def as_built_agreement(sizing: SizingOutput, cad: CADArtifacts) -> Agreement:
    """The agreement of `sizing` and `cad` (module docstring); the detail quotes the gap once (review M2)."""
    source = sizing.structure_source
    if source not in KIT_BUILT_SOURCES:
        return Agreement(False, True, False, f"structure: {MODEL_ESTIMATE} (not gated: no kit)")
    sized, built, basis = _compared(sizing, cad)
    within: bool = check_mtow_convergence(sized, built, AGREEMENT_TOLERANCE)
    gap: float = (built / sized - 1.0) * PERCENT
    tolerance: str = f"tolerance ±{AGREEMENT_TOLERANCE * PERCENT:g} %"
    cycle: bool = source == CYCLE_RESOLVED_KIT_SOURCE
    if cycle and not within:
        figures = (f"{CYCLE_WARNING_PREFIX}: sized and built disagree by {gap:+.1f} % — kit cycle (K-57); {basis}; "
                   f"{tolerance}")
    else:
        figures = f"{basis}: {gap:+.1f} % ({tolerance})"
    return Agreement(True, within, cycle, f"structure: {source}; {figures}{_shell_note(cad)}")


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
    return sized, built, (f"{totals} in total, {sized:.3f} vs {built:.3f} kg without the landing gear (K-66: sizing "
                          f"{sizing_gear:.3f} kg, CAD {cad_gear:.3f} kg)")


def _shell_note(cad: CADArtifacts) -> str:
    """Why the as-built mass is not a kit's: the CAD built no kit, so it is the shell mass model's."""
    if not (cad.kit_warning or "").startswith(NO_KIT_PREFIX):
        return ""
    return f"; the CAD built no kit ({cad.kit_warning.removeprefix(NO_KIT_PREFIX)}): its mass is the shell mass model's"


__all__ = ["AGREEMENT_TOLERANCE", "Agreement", "CYCLE_WARNING_PREFIX", "KIT_BUILT_SOURCES", "as_built_agreement"]
