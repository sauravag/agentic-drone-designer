"""The `cost.json` snapshot (spec §5.5): priced once at the end of a run (after CAD when it ran), saved beside
`bom.json`, and never recomputed on load, so a later price-list edit does not change a saved design's cost.

A bad price list becomes a run warning and no `cost.json` (R10: the whole estimate would be invalid); an unreadable
input file (connection table, kit quantities) is a "not estimated" line plus a run warning, and `cost.json` is still
written (ruling C-18). Cost never fails a run.
"""

import json
import logging
from pathlib import Path
from typing import Final, Optional

from pydantic import ValidationError

from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.cost import CostEstimateError
from src.tools.cost.estimate import NO_CAD_REASON, estimate_cost
from src.tools.cost.price_list import PriceList, PriceListError, default_price_list

COST_FILE: Final = "cost.json"
PARTIAL_SUFFIX: Final[str] = ".partial"  # written first, then renamed: a failed write leaves no cost.json
WARNING_TEXT: Final[str] = "Cost not estimated: {error}"
WARNING_SEPARATOR: Final[str] = "; "

logger = logging.getLogger(__name__)


def _write_atomically(path: Path, estimate: CostEstimate) -> None:
    partial = path.with_name(path.name + PARTIAL_SUFFIX)
    try:
        partial.write_text(json.dumps(estimate.model_dump(mode="json"), indent=2), encoding="utf-8")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def price_run(out_dir: Path, req: OperationalRequirements, sizing: Optional[SizingOutput],
              bom: Optional[SelectedBOM], cad: Optional[CADArtifacts],
              prices: Optional[PriceList] = None,
              no_cad_reason: str = NO_CAD_REASON) -> tuple[Optional[CostEstimate], Optional[str]]:
    """Price the run and write `cost.json`: (estimate, its input warnings joined or None); (None, None) without a
    BOM; (None, warning) when the price list cannot be read or the snapshot cannot be written. A snapshot left by an
    earlier pricing of the same folder is removed first, so the folder never shows a cost this pricing did not
    produce."""
    path = out_dir / COST_FILE
    try:
        path.unlink(missing_ok=True)
        if bom is None or sizing is None:
            return None, None
        estimate = estimate_cost(req, sizing, bom, cad, prices if prices is not None else default_price_list(),
                                 no_cad_reason)
        _write_atomically(path, estimate)
    except (CostEstimateError, PriceListError, OSError) as error:
        logger.warning("[Tool] price_run %s: cost not estimated: %s", out_dir, error)
        return None, WARNING_TEXT.format(error=error)
    logger.info("[Tool] price_run %s -> %s", out_dir, path.name)
    return estimate, WARNING_SEPARATOR.join(estimate.warnings) or None


def load_cost(out_dir: Path) -> Optional[CostEstimate]:
    """The saved snapshot as written; None for a design saved before cost estimates (shown "not priced"). A file that
    exists but cannot be read is a CostEstimateError naming it."""
    path = out_dir / COST_FILE
    if not path.is_file():
        return None
    try:
        return CostEstimate.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError, ValueError) as error:
        raise CostEstimateError(f"{COST_FILE}: unreadable cost snapshot ({error})") from error
