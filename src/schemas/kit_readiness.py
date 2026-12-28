"""Whether a run's laser-cut kit may be built, from its CAD record: the one source for the run's warnings, the report
and both UIs, so that none of them shows a kit as ready while the side plates that carry its wing are too weak
(`side_plate_tabs`). It imports no tool and no CAD kernel, so every page can load it."""

from typing import Final, Optional

from src.schemas.state import CADArtifacts

NOT_READY_LABEL: Final[str] = "Kit not ready to build"
KIT_NOT_READY_KEY: Final[str] = "kit_not_ready"  # in run_summary.json, for the history rows, which open no CAD record
UNCHECKED_FAULT: Final[str] = (
    "Do not build this kit: it was saved before the check of the side plates' tabs, which carry the wing. Re-run the "
    "design to check them")
SEE_WARNINGS: Final[str] = "The warnings say more"


def trim_fault(cad: Optional[CADArtifacts]) -> Optional[str]:
    """Why the design cannot be trimmed in pitch (AVL's trims need more travel than a full pitch command gives), or
    None: trimmable, or AVL did not run. A real fault with or without a kit (Task 13m)."""
    shortfall = None if cad is None or cad.avl is None else cad.avl.trim_shortfall()
    return None if shortfall is None else f"Do not build or fly this design as drawn: {shortfall}"


def kit_fault(cad: Optional[CADArtifacts]) -> Optional[str]:
    """Why the run's kit must not be built as drawn, or None: no kit, or its side plates pass their checks and the
    aircraft can be trimmed in pitch."""
    if cad is None or (cad.kit_mass_kg is None and cad.kit_dir is None):
        return None
    plates = cad.side_plate_fault if cad.side_plates_checked else UNCHECKED_FAULT
    faults = [text for text in (plates, trim_fault(cad)) if text]
    return "; ".join(faults) or None


def kit_fault_headline(cad: Optional[CADArtifacts]) -> Optional[str]:
    """The fault for a headline: its first sentence, as the run's warnings have the rest. A run saved before the check
    has no such warning, so its fault stands whole."""
    fault = kit_fault(cad)
    if fault is None or fault == UNCHECKED_FAULT:
        return None if fault is None else f"{fault}."
    return f"{fault.split('. ')[0]}. {SEE_WARNINGS}."
