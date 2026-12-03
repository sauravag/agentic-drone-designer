"""BOM cost estimate: price list, pricing rules and the estimate itself (reported only; never changes sizing)."""


class CostEstimateError(RuntimeError):
    """A cost estimate could not be produced (bad price list, unreadable inputs)."""
