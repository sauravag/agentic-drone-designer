"""Sizing errors shared by the sizing loop and the propulsion matching (kept apart to avoid an import cycle)."""


class SizingDivergenceError(RuntimeError):
    """The mission cannot close with this powertrain/airframe (mass spiral or beyond Group 3)."""


class SparTubeError(Exception):
    """No stock tube gives a passing EPP spar; the message names the failing check (user-facing). Lives here so
    sizing can name it without importing the CAD-dependent spar selection (`structures.spar_tube`)."""
